"""Экспорт/импорт JSON и CSV (ТЗ §3.5).

Импорт создаёт задачи (дубликаты по точному title пропускаются); каждая строка
валидируется теми же правилами, что и API (ТЗ §3.1) — невалидные строки идут
в skipped_invalid отчёта, а не в базу.
"""
import csv
import io
import json
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from . import crud, schemas, timeutil
from .models import Task, User

CSV_COLUMNS = ["id", "title", "description", "status", "due_date", "priority",
               "recurrence_every_days", "author", "created_at", "updated_at", "completed_at"]


def _task_to_dict(t: Task) -> dict:
    return {
        "id": t.id, "title": t.title, "description": t.description, "status": t.status,
        "due_date": t.due_date.isoformat() if t.due_date else None,
        "priority": t.priority,
        "recurrence_every_days": _every_days(t.recurrence),
        "author": t.author.username if t.author else None,
        "created_at": t.created_at.isoformat(), "updated_at": t.updated_at.isoformat(),
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
    }


def _every_days(rec) -> int | None:
    if not rec:
        return None
    try:
        return int(json.loads(rec).get("every_days"))
    except (ValueError, TypeError, AttributeError):
        return None


def export_json(db: Session) -> str:
    tasks = [_task_to_dict(t) for t in db.query(Task).order_by(Task.id).all()]
    return json.dumps({"tasks": tasks}, ensure_ascii=False, indent=2)


def export_csv(db: Session) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    w.writeheader()
    for t in db.query(Task).order_by(Task.id).all():
        row = _task_to_dict(t)
        w.writerow({k: ("" if row[k] is None else row[k]) for k in CSV_COLUMNS})
    return buf.getvalue()


def _resolve_author(db: Session, name: str | None, fallback: User) -> tuple[User | None, bool]:
    """Автор по username; если нет — импортившийся (флаг fallback)."""
    if name:
        u = db.query(User).filter(User.username == name).first()
        if u:
            return u, False
    return fallback, True


def _validate_row(row: dict) -> tuple[str, str | None, str | None, str | None, str, datetime | None]:
    """Валидация строки импорта по правилам API (ТЗ §3.1). Бросает ValueError."""
    if not isinstance(row, dict):
        raise ValueError("строка должна быть JSON-объектом")
    title = (row.get("title") or "").strip()
    if not title:
        raise ValueError("пустой title")
    status = row.get("status") or "new"
    if status not in schemas.STATUSES:
        raise ValueError(f"недопустимый статус: {status!r}")
    due_date = _parse_date(row.get("due_date"))
    priority = row.get("priority") or None
    if priority and priority not in schemas.PRIORITIES:
        raise ValueError(f"недопустимый приоритет: {priority!r}")
    every = row.get("recurrence_every_days")
    rec = None
    if every not in (None, ""):
        if isinstance(every, bool):
            raise ValueError(f"recurrence_every_days должен быть целым ≥ 1: {every!r}")
        if isinstance(every, float) and not every.is_integer():
            raise ValueError(f"recurrence_every_days должен быть целым ≥ 1: {every!r}")
        try:
            n = int(every)
        except (TypeError, ValueError):
            raise ValueError(f"recurrence_every_days должен быть целым ≥ 1: {every!r}")
        if n < 1:
            raise ValueError(f"recurrence_every_days должен быть ≥ 1: {n}")
        rec = json.dumps({"every_days": n}, ensure_ascii=False)
    completed_at = _parse_datetime(row.get("completed_at"))
    schemas.validate_fields(due_date, priority, rec)
    return title, due_date, priority, rec, status, completed_at


def import_data(db: Session, *, content: str, fmt: str, fallback_author: User) -> dict:
    """Создать задачи из JSON/CSV. Дубликаты (по точному title) пропускаются."""
    created = 0
    skipped_duplicates: list[str] = []
    skipped_invalid: list[str] = []
    author_fallback: list[str] = []

    existing = {row[0] for row in db.query(Task.title).all()}

    rows: list = []
    if fmt == "json":
        data = json.loads(content)
        if isinstance(data, list):
            rows = data  # «голый» массив задач
        elif isinstance(data, dict):
            tasks = data.get("tasks", [])
            if not isinstance(tasks, list):
                raise ValueError("поле «tasks» должно быть списком")
            rows = tasks
        else:
            raise ValueError('JSON-импорт: ожидается объект {"tasks": [...]} или массив задач')
    elif fmt == "csv":
        reader = csv.DictReader(io.StringIO(content))
        rows = list(reader)
    else:
        raise HTTPException(status_code=400, detail="Поддерживаются только JSON и CSV")

    for i, row in enumerate(rows, start=1):
        try:
            title, due_date, priority, rec, status, completed_at = _validate_row(row)
        except ValueError as e:
            skipped_invalid.append(f"row #{i}: {e}")
            continue
        if title in existing:
            skipped_duplicates.append(title)
            continue
        author, fb = _resolve_author(db, row.get("author"), fallback_author)
        if fb:
            author_fallback.append(title)
        if status == "done":
            # без completed_at задача никогда не попала бы в автоархив;
            # при импорте без даты считаем завершённой «сейчас»
            completed_at = completed_at or timeutil.now()
        else:
            completed_at = None
        task = Task(
            title=title,
            description=row.get("description") or None,
            status=status,
            due_date=due_date,
            priority=priority,
            recurrence=rec,
            completed_at=completed_at,
            author_id=author.id,
        )
        db.add(task)
        db.flush()  # нужен id для записи в историю
        crud.log_change(db, task.id, "created", None, title, fallback_author.username)
        existing.add(title)
        created += 1
    db.commit()
    return {
        "created": created,
        "skipped_duplicates": skipped_duplicates,
        "skipped_invalid": skipped_invalid,
        "author_fallback": author_fallback,
    }


def _parse_date(v):
    if not v:
        return None
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v))


def _parse_datetime(v):
    if not v:
        return None
    if isinstance(v, datetime):
        return v
    return datetime.fromisoformat(str(v))
