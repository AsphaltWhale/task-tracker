"""REST API задач (ТЗ §3.1–§3.4)."""
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import crud, schemas
from ..auth import get_current_user
from ..db import get_session
from ..models import Task, User

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


def _read(t: Task) -> schemas.TaskRead:
    # model_validate уже разрешает author (User → username) через валидатор схемы;
    # overdue — вычисляемое поле, добавляем его и пере-собираем модель
    d = schemas.TaskRead.model_validate(t).model_dump()
    d["overdue"] = crud.is_overdue(t)
    return schemas.TaskRead(**d)


def _detail(t: Task) -> schemas.TaskDetail:
    base = _read(t).model_dump()
    return schemas.TaskDetail(
        **base,
        comments=[schemas.CommentRead.model_validate(c) for c in t.comments],
        history=[schemas.HistoryRead.model_validate(h) for h in t.history],
    )


def _validate_patch(task: Task, body: schemas.TaskUpdate):
    """Проверка взаимоисключаемости ИТОГОВОГО состояния после слияния с текущими полями.

    Поле, отсутствующее в PATCH-теле, остаётся как есть; явный null в теле означает
    «очистить». Проверяем именно merged-состояние: иначе PATCH {priority} на задаче
    с due_date создал бы состояние, нарушающее взаимоисключаемость (ТЗ §3.1).
    """
    fs = body.model_fields_set

    def merged(name: str, clear_flag: bool):
        if clear_flag:
            return None
        if name in fs:  # поле передано явно (в т.ч. null = «очистить»)
            return getattr(body, name)
        return getattr(task, name)

    due = merged("due_date", body.clear_due_date)
    pri = merged("priority", body.clear_priority)
    rec = merged("recurrence", body.clear_recurrence)
    if isinstance(rec, dict):
        rec = json.dumps(rec, ensure_ascii=False)
    try:
        schemas.validate_fields(due, pri, rec)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.get("")
def list_tasks(
    search: str | None = Query(None, description="Подстрока в названии/описании"),
    status: str | None = Query(None, pattern="^(new|in_progress|done)$"),
    priority: str | None = Query(None, pattern="^(low|medium|high)$"),
    overdue: bool | None = None,
    sort: str = Query("created_at", pattern="^(created_at|due_date|title|priority)$"),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    include_archived: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_session),
):
    tasks, total = crud.list_tasks(
        db, search_q=search, status=status, priority=priority, overdue=overdue, sort=sort, order=order,
        limit=limit, offset=offset, include_archived=include_archived)
    return {"total": total, "tasks": [_read(t) for t in tasks]}


@router.post("", status_code=201)
def create_task(body: schemas.TaskCreate, user: User = Depends(get_current_user),
                db: Session = Depends(get_session)):
    rec = body.recurrence
    if isinstance(rec, dict):
        rec = json.dumps(rec, ensure_ascii=False)
    task = crud.create_task(db, author=user, title=body.title, description=body.description,
                            due_date=body.due_date, priority=body.priority,
                            recurrence_rule=rec, status=body.status)
    return _detail(task)


@router.get("/{task_id}")
def get_task(task_id: int, user: User = Depends(get_current_user),
             db: Session = Depends(get_session)):
    task = crud.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return _detail(task)


@router.patch("/{task_id}")
def update_task(task_id: int, body: schemas.TaskUpdate, user: User = Depends(get_current_user),
                db: Session = Depends(get_session)):
    task = crud.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    _validate_patch(task, body)
    fields = body.model_dump(exclude_unset=True, exclude={"clear_due_date", "clear_priority", "clear_recurrence"})
    if body.clear_due_date:
        fields["due_date"] = None
    if body.clear_priority:
        fields["priority"] = None
    if body.clear_recurrence:
        fields["recurrence"] = None
    if isinstance(fields.get("recurrence"), dict):
        fields["recurrence"] = json.dumps(fields["recurrence"], ensure_ascii=False)
    crud.update_task(db, task, actor=user, fields=fields)
    return _detail(crud.get_task(db, task_id))


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, user: User = Depends(get_current_user),
                db: Session = Depends(get_session)):
    task = crud.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    crud.delete_task(db, task)


@router.post("/{task_id}/complete")
def complete_task(task_id: int, user: User = Depends(get_current_user),
                  db: Session = Depends(get_session)):
    """Отметить задачу выполненной (ТЗ §6); при повторении создаёт новый экземпляр."""
    task = crud.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    if task.status != "done":
        crud.update_task(db, task, actor=user, fields={"status": "done"})
    return _detail(crud.get_task(db, task_id))


@router.post("/{task_id}/comments", status_code=201)
def add_comment(task_id: int, body: schemas.CommentCreate, user: User = Depends(get_current_user),
                db: Session = Depends(get_session)):
    task = crud.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    c = crud.add_comment(db, task, author=user, text=body.text)
    return schemas.CommentRead.model_validate(c)


@router.get("/{task_id}/history")
def get_history(task_id: int, user: User = Depends(get_current_user),
                db: Session = Depends(get_session)):
    task = crud.get_task(db, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Задача не найдена")
    return [schemas.HistoryRead.model_validate(h) for h in task.history]
