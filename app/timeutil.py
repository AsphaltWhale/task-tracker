"""Единая точка «часов» — тесты подменяют эти функции (критерий приёмки 7)."""
from datetime import date, datetime


def now() -> datetime:
    """Текущее время сервера ( TZ env, по умолчанию Asia/Yekaterinburg )."""
    return datetime.now().replace(microsecond=0)


def today() -> date:
    return now().date()
