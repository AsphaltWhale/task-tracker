"""Регистронезависимый поиск (кириллица-safe): lower() SQLite — только ASCII,
поэтому нормализация на стороне Python (ТЗ §5)."""


def matches(task, query: str) -> bool:
    if not query:
        return True
    q = query.casefold()
    title = (task.title or "").casefold()
    desc = (task.description or "").casefold()
    return q in title or q in desc
