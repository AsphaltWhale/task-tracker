"""Повторяющиеся задачи (ТЗ §3.2).

- При завершении повторяющейся задачи создаётся следующий экземпляр:
  статус new, due_date = старый + N дней, правило копируется,
  автор — исходный автор, generated_from_task_id → id исходной.
- При revert из done нетронутый авто-экземпляр удаляется (actor=system в истории).
"""
import json
from datetime import timedelta

from sqlalchemy.orm import Session

from . import timeutil
from .models import Task

SYSTEM = "system"


def _recurrence_days(task: Task) -> int | None:
    if not task.recurrence:
        return None
    try:
        rule = json.loads(task.recurrence)
        n = rule.get("every_days")
        return int(n) if isinstance(n, int) and n >= 1 else None
    except (ValueError, TypeError, AttributeError):
        return None


def find_generated_instance(db: Session, source_id: int) -> Task | None:
    """Свежий авто-экземпляр задачи-источника (статус new, сгенерирован из source_id)."""
    return (
        db.query(Task)
        .filter(
            Task.generated_from_task_id == source_id,
            Task.status == "new",
            Task.archived_at.is_(None),
        )
        .order_by(Task.id.desc())
        .first()
    )


def on_complete(db: Session, task: Task) -> Task | None:
    """Создать следующий экземпляр, если задача повторяющаяся. Возвращает экземпляр или None."""
    days = _recurrence_days(task)
    if days is None or task.due_date is None:
        return None
    # защита от повторного завершения: экземпляр уже есть
    if find_generated_instance(db, task.id) is not None:
        return None
    instance = Task(
        title=task.title,
        description=task.description,
        status="new",
        due_date=task.due_date + timedelta(days=days),
        priority=None,  # взаимоисключаемость: повторение ⇒ без приоритета
        recurrence=task.recurrence,
        author_id=task.author_id,  # исходный автор (согласовано 2026-12-13)
        generated_from_task_id=task.id,
    )
    db.add(instance)
    db.flush()
    _log(db, task.id, "recurrence", None, f"создан следующий экземпляр (id={instance.id}, через {days} дн.)")
    return instance


def on_revert_from_done(db: Session, task: Task) -> bool:
    """Удалить нетронутый авто-экземпляр при отмене выполнения. True — если удалили."""
    instance = find_generated_instance(db, task.id)
    if instance is None:
        return False
    # «нетронутый»: не менялся (history появляется при любой правке полей —
    # это надёжнее сравнения updated_at == created_at, которое ломается при
    # правке в ту же секунду из-за точности до секунды), без комментариев,
    # title/description совпадают с исходной задачей
    untouched = (
        instance.updated_at == instance.created_at
        and not instance.comments
        and not instance.history
        and instance.description == task.description
        and instance.title == task.title
    )
    if not untouched:
        return False
    db.delete(instance)
    db.flush()
    _log(db, task.id, "recurrence", f"экземпляр id={instance.id}", "удалён при отмене выполнения")
    return True


def _log(db: Session, task_id: int, field: str, old, new) -> None:
    from .models import HistoryEntry
    db.add(HistoryEntry(task_id=task_id, field=field,
                        old_value=None if old is None else str(old),
                        new_value=None if new is None else str(new),
                        changed_by=SYSTEM))
