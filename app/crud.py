"""CRUD задач + автологирование истории (ТЗ §3.1, §3.4) + архивация."""
import json
from datetime import timedelta

from sqlalchemy.orm import Session, selectinload

from . import recurrence, search, timeutil
from .config import ARCHIVE_AFTER_DAYS
from .models import Comment, HistoryEntry, Task, User

SORTABLE = {"created_at", "due_date", "title", "priority"}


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
    n = q.update({Task.archived_at: timeutil.now()}, synchronize_session=False)
    db.commit()
    return n


def list_tasks(db: Session, *, search_q: str | None = None, status: str | None = None,
               priority: str | None = None, overdue: bool | None = None, sort: str = "created_at", order: str = "desc",
               limit: int = 50, offset: int = 0, include_archived: bool = False,
               user: User | None = None):
    archive_stale_done(db)
    q = db.query(Task)
    if not include_archived:
        q = q.filter(Task.archived_at.is_(None))
    if status:
        q = q.filter(Task.status == status)
    if priority:
        q = q.filter(Task.priority == priority)
    q = q.order_by(Task.id)
    tasks = q.all()
    if search_q:
        tasks = [t for t in tasks if search.matches(t, search_q)]
    if overdue is not None:
        tasks = [t for t in tasks if is_overdue(t) == overdue]
    # сортировка (пустые значения — в конец)
    if sort in SORTABLE:
        reverse = order == "desc"
        if sort == "priority":
            rank = {"high": 0, "medium": 1, "low": 2, None: 3}
            tasks.sort(key=lambda t: rank.get(t.priority, 3), reverse=reverse)
        elif sort == "due_date":
            tasks.sort(key=lambda t: (t.due_date is None, t.due_date), reverse=reverse)
        elif sort == "title":
            tasks.sort(key=lambda t: t.title.casefold(), reverse=reverse)
        else:
            tasks.sort(key=lambda t: t.created_at, reverse=reverse)
    total = len(tasks)
    page = tasks[offset:offset + limit]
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


def delete_task(db: Session, task: Task, *, actor: User) -> None:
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
