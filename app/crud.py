"""CRUD задач + автологирование истории (ТЗ §3.1, §3.4) + архивация."""
import json
from datetime import timedelta

from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session, selectinload

from . import recurrence, timeutil
from .config import ARCHIVE_AFTER_DAYS
from .models import Comment, HistoryEntry, Task, User


def log_change(db: Session, task_id: int, field: str, old, new, actor: str) -> None:
    db.add(HistoryEntry(task_id=task_id, field=field,
                        old_value=_sv(old), new_value=_sv(new), changed_by=actor))


def _sv(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return str(v)


def is_overdue(task: Task, today=None) -> bool:
    """due_date — последний день; просрочка со следующего дня (ТЗ §3.1)."""
    if task.due_date is None or task.status == "done":
        return False
    t = today if today is not None else timeutil.today()
    return t > task.due_date


def archive_stale_done(db: Session) -> int:
    """Скрыть завершённые старше ARCHIVE_AFTER_DAYS (0 = выкл.). Данные и история сохраняются."""
    if ARCHIVE_AFTER_DAYS <= 0:
        return 0
    cutoff = timeutil.now() - timedelta(days=ARCHIVE_AFTER_DAYS)
    q = (db.query(Task)
         .filter(Task.status == "done", Task.archived_at.is_(None), Task.completed_at <= cutoff))
    if not q.first():
        # нечего архивировать — не делаем UPDATE+commit на каждом чтении (list_tasks вызывает это часто)
        return 0
    n = q.update({Task.archived_at: timeutil.now()}, synchronize_session=False)
    db.commit()
    return n


def list_tasks(db: Session, *, search_q: str | None = None, status: str | None = None,
               priority: str | None = None, overdue: bool | None = None, sort: str = "created_at", order: str = "desc",
               limit: int = 50, offset: int = 0, include_archived: bool = False):
    """Фильтрация и сортировка — на стороне SQL (эталон семантики: search.matches, is_overdue).

    Пустые значения при сортировке: в конец при asc, в начало при desc (стабильно,
    тай-брейк — id по возрастанию). Семантика эквивалентна прежней Python-версии.
    """
    archive_stale_done(db)
    q = db.query(Task)
    if not include_archived:
        q = q.filter(Task.archived_at.is_(None))
    if status:
        q = q.filter(Task.status == status)
    if priority:
        q = q.filter(Task.priority == priority)
    if search_q:
        # casefold-UDF (db.py): регистронезависимая подстрока в title/description, кириллица-safe
        cq = search_q.casefold()
        q = q.filter(or_(func.instr(func.casefold(Task.title), cq) > 0,
                         func.instr(func.casefold(Task.description), cq) > 0))
    if overdue is not None:
        today = timeutil.today()
        if overdue:
            q = q.filter(and_(Task.due_date.isnot(None), Task.status != "done", Task.due_date < today))
        else:
            q = q.filter(or_(Task.due_date.is_(None), Task.status == "done", Task.due_date >= today))
    # сортировка
    reverse = order == "desc"
    if sort == "priority":
        key = case((Task.priority == "high", 0), (Task.priority == "medium", 1),
                   (Task.priority == "low", 2), else_=3)
        q = q.order_by(key.desc() if reverse else key.asc(), Task.id)
    elif sort == "due_date":
        nulls_flag = case((Task.due_date.is_(None), 1), else_=0)
        col = Task.due_date.desc() if reverse else Task.due_date.asc()
        q = q.order_by(nulls_flag.desc() if reverse else nulls_flag.asc(), col, Task.id)
    elif sort == "title":
        key = func.casefold(Task.title)
        q = q.order_by(key.desc() if reverse else key.asc(), Task.id)
    elif sort == "created_at":
        col = Task.created_at.desc() if reverse else Task.created_at.asc()
        q = q.order_by(col, Task.id)
    else:
        q = q.order_by(Task.id)
    total = q.count()
    page = q.offset(offset).limit(limit).all()
    return page, total


def get_task(db: Session, task_id: int, *, include_archived: bool = True) -> Task | None:
    task = (db.query(Task)
            .options(selectinload(Task.comments).selectinload(Comment.author),
                     selectinload(Task.history))
            .filter(Task.id == task_id)
            .first())
    if task and not include_archived and task.archived_at is not None:
        return None
    return task


def create_task(db: Session, *, author: User, title: str, description: str | None = None,
                due_date=None, priority: str | None = None, recurrence_rule=None,
                status: str = "new", generated_from_task_id: int | None = None) -> Task:
    rec = json.dumps(recurrence_rule, ensure_ascii=False) if isinstance(recurrence_rule, dict) else recurrence_rule
    task = Task(title=title, description=description, status=status, due_date=due_date,
                priority=priority, recurrence=rec, author_id=author.id,
                generated_from_task_id=generated_from_task_id)
    db.add(task)
    db.flush()
    log_change(db, task.id, "created", None, title, author.username)
    db.commit()
    return task


FIELD_LABELS = {
    "title": "Название", "description": "Описание", "status": "Статус",
    "due_date": "Срок", "priority": "Приоритет", "recurrence": "Повторение",
}


def update_task(db: Session, task: Task, *, actor: User, fields: dict) -> Task:
    """Частичное обновление с логированием каждого изменённого поля.

    fields: title/description/status/due_date/priority/recurrence (+ None = очистить).
    Статусные переходы запускают повторение (done) / отмену (из done).
    """
    old_status = task.status
    for name, value in fields.items():
        if name not in FIELD_LABELS:
            continue
        old = getattr(task, name)
        if name == "recurrence" and isinstance(value, dict):
            value = json.dumps(value, ensure_ascii=False)
        if _sv(old) == _sv(value):
            continue
        setattr(task, name, value)
        log_change(db, task.id, name, old, value, actor.username)

    if task.status == "done" and old_status != "done":
        task.completed_at = timeutil.now()
        log_change(db, task.id, "completed_at", None, task.completed_at, actor.username)
        recurrence.on_complete(db, task)
    elif old_status == "done" and task.status != "done":
        task.completed_at = None
        log_change(db, task.id, "completed_at", "done", None, actor.username)
        recurrence.on_revert_from_done(db, task)

    task.updated_at = timeutil.now()
    db.commit()
    return task


def delete_task(db: Session, task: Task) -> None:
    # экземпляры не удаляются; связь обнуляется (ON DELETE SET NULL)
    db.query(Task).filter(Task.generated_from_task_id == task.id).update(
        {Task.generated_from_task_id: None}, synchronize_session=False)
    db.delete(task)
    db.commit()


def add_comment(db: Session, task: Task, *, author: User, text: str) -> Comment:
    c = Comment(task_id=task.id, author_id=author.id, text=text)
    db.add(c)
    db.commit()
    return c
