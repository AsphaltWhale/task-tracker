"""Эталонная семантика регистронезависимого поиска (ТЗ §5).

SQL-фильтр в crud.list_tasks повторяет эту семантику через casefold-UDF (db.py):
lower() SQLite — только ASCII, поэтому нормализация полная (Python casefold).
Модуль служит эталонной реализацией для теста эквивалентности.
"""


def matches(task, query: str) -> bool:
    if not query:
        return True
    q = query.casefold()
    title = (task.title or "").casefold()
    desc = (task.description or "").casefold()
    return q in title or q in desc
