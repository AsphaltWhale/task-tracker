"""Экспорт/импорт JSON и CSV (ТЗ §3.5)."""
import csv
import io
import json
from datetime import date, datetime

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import Comment, Task, User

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


def import_data(db: Session, *, content: str, fmt: str, fallback_author: User) -> dict:
    """Создать задачи из JSON/CSV. Дубликаты (по точному title) пропускаются."""
    created = 0
    skipped_duplicates: list[str] = []
    skipped_invalid: list[str] = []
    author_fallback: list[str] = []

    existing = {t.title for t in db.query(Task).all()}

    rows: list[dict] = []
    if fmt == "json":
        data = json.loads(content)
        rows = data.get("tasks", data if isinstance(data, list) else [])
    elif fmt == "csv":
        reader = csv.DictReader(io.StringIO(content))
        rows = list(reader)
    else:
        raise HTTPException(status_code=400, detail="Поддерживаются только JSON и CSV")

    for row in rows:
        try:
            title = (row.get("title") or "").strip()
            if not title:
                skipped_invalid.append(f"row #{len(rows)}: пустой title")
                continue
            if title in existing:
                skipped_duplicates.append(title)
                continue
            author, fb = _resolve_author(db, row.get("author"), fallback_author)
            if fb:
                author_fallback.append(title)
            every = row.get("recurrence_every_days")
            rec = json.dumps({"every_days": int(every)}) if every not in (None, "") else None
            task = Task(
                title=title,
                description=row.get("description") or None,
                status=row.get("status") or "new",
                due_date=_parse_date(row.get("due_date")),
                priority=row.get("priority") or None,
                recurrence=rec,
                author_id=author.id,
            )
            db.add(task)
            existing.add(title)
            created += 1
        except Exception as e:  # noqa: BLE001
            skipped_invalid.append(f"row: {e}")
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
