"""list_tasks: SQL-фильтрация/сортировка эквивалентна прежней Python-реализации.

плюс: кеш секретного ключа и secure-флаг сессионной cookie.
"""
from datetime import timedelta


def _reference(tasks, *, search_q=None, status=None, priority=None, overdue=None,
               sort="created_at", order="desc", limit=50, offset=0, include_archived=False):
    """Эталон — точная копия Python-реализации list_tasks до переноса в SQL."""
    from app import crud, search
    items = [t for t in tasks if include_archived or t.archived_at is None]
    if status:
        items = [t for t in items if t.status == status]
    if priority:
        items = [t for t in items if t.priority == priority]
    items = sorted(items, key=lambda t: t.id)
    if search_q:
        items = [t for t in items if search.matches(t, search_q)]
    if overdue is not None:
        items = [t for t in items if crud.is_overdue(t) == overdue]
    if sort in ("created_at", "due_date", "title", "priority"):
        reverse = order == "desc"
        if sort == "priority":
            rank = {"high": 0, "medium": 1, "low": 2, None: 3}
            items.sort(key=lambda t: rank.get(t.priority, 3), reverse=reverse)
        elif sort == "due_date":
            items.sort(key=lambda t: (t.due_date is None, t.due_date), reverse=reverse)
        elif sort == "title":
            items.sort(key=lambda t: t.title.casefold(), reverse=reverse)
        else:
            items.sort(key=lambda t: t.created_at, reverse=reverse)
    total = len(items)
    return [t.id for t in items[offset:offset + limit]], total


def _seed(db, user):
    """Детерминированный набор: регистры/ЁЁ, сроки, приоритеты, архив, дубли created_at."""
    from app import timeutil
    from app.models import Task
    now = timeutil.now()
    today = timeutil.today()
    past = today - timedelta(days=3)
    future = today + timedelta(days=2)
    rows = [
        # title, description, status, due_date, priority, created_offset_min, archived
        ("Отчёт по продажам", "ежемесячный", "new", None, "high", 0, False),
        ("отчёт по продажам", None, "new", None, None, 0, False),      # кей-тай с первой (created_at)
        ("ОТЧЁТ ПО ПРОДАЖАМ", "отчёт в верхнем регистре", "in_progress", None, None, 5, False),
        ("Ёлка", "украшение", "new", past, None, 10, False),           # просрочена
        ("ёлка", None, "done", today - timedelta(days=10), None, 15, False),  # done → не просрочена
        ("Task Alpha", "alpha task", "new", future, "low", 20, False),
        ("task beta", None, "in_progress", None, "medium", 25, False),
        ("Гарантия", "ключевое слово garant внутри", "new", today, None, 30, False),  # срок сегодня
        ("Без срока", None, "new", None, None, 35, False),
        ("Заметка", "текст заметки", "done", None, None, 40, False),
        ("Архивная старая", None, "done", None, None, 45, True),
        ("Архивная срочная", None, "new", past, "high", 50, True),
        ("Альфа-тест", "проверка кириллицы", "new", None, "high", 55, False),
        ("Бета-тест", None, "in_progress", future, None, 60, False),
        ("Gamma", "greek letters", "new", None, "medium", 65, False),
    ]
    for i, (title, desc, status, due, pri, offset_min, archived) in enumerate(rows):
        created = now - timedelta(minutes=offset_min)
        db.add(Task(title=title, description=desc, status=status, due_date=due, priority=pri,
                    author_id=user.id, created_at=created, updated_at=created,
                    completed_at=now - timedelta(hours=1) if status == "done" else None,
                    archived_at=now - timedelta(days=1) if archived else None))
    db.commit()


SORTS = [("created_at", "desc"), ("created_at", "asc"),
         ("due_date", "asc"), ("due_date", "desc"),
         ("title", "asc"), ("title", "desc"),
         ("priority", "asc"), ("priority", "desc")]
SEARCHES = [None, "отчёт", "ОТЧЁТ", "ёлка", "alpha", "гарант", "zzz"]
OVERDUES = [None, True, False]
PAGES = [(50, 0), (7, 0), (7, 3), (100, 200)]


def test_sql_list_tasks_matches_python_reference(fresh_app):
    app = fresh_app()  # пере-импорт app.* с чистой БД
    from app import crud
    from app.db import SessionLocal
    from app.models import User

    db = SessionLocal()
    user = User(username="root", password_hash="x")
    db.add(user)
    db.flush()
    _seed(db, user)
    tasks_all = db.query(crud.Task).order_by(crud.Task.id).all()
    assert len(tasks_all) == 15

    combos = 0
    for include_archived in (False, True):
        for sort, order in SORTS:
            for q in SEARCHES:
                for od in OVERDUES:
                    for limit, offset in PAGES:
                        kw = dict(search_q=q, overdue=od, sort=sort, order=order,
                                  limit=limit, offset=offset, include_archived=include_archived)
                        ref_ids, ref_total = _reference(tasks_all, **kw)
                        page, total = crud.list_tasks(db, **kw)
                        ctx = f"{kw}"
                        assert [t.id for t in page] == ref_ids, f"ids != reference: {ctx}"
                        assert total == ref_total, f"total != reference: {ctx}"
                        combos += 1
    # фильтры status/priority (равенство — тривиальны, но проверяем вместе с пагинацией)
    for status in (None, "new", "in_progress", "done"):
        for priority in (None, "low", "medium", "high"):
            kw = dict(status=status, priority=priority, sort="title", order="asc", limit=10, offset=0)
            ref_ids, ref_total = _reference(tasks_all, **kw)
            page, total = crud.list_tasks(db, **kw)
            assert [t.id for t in page] == ref_ids and total == ref_total, f"{kw}"
            combos += 1
    assert combos == 2 * 8 * 7 * 3 * 4 + 16


def test_secret_key_cached_per_process(fresh_app, pw):
    """Ключ читается один раз: подмена файла не ломает активные cookie до «рестарта»."""
    app = fresh_app()
    from app import security
    from app.config import SECRET_KEY_FILE
    from fastapi.testclient import TestClient

    c = TestClient(app)
    r = c.post("/api/v1/auth/register", json={"username": "root", "password": pw("root")})
    assert r.status_code == 200
    assert c.get("/api/v1/auth/me").status_code == 200
    # подменяем файл ключа — кеш продолжает отдавать старый, сессия жива
    SECRET_KEY_FILE.write_text("podmenennyj-klyuch-dlya-testa-32b", encoding="utf-8")
    assert c.get("/api/v1/auth/me").status_code == 200
    # после «рестарта» (сброс кеша) старая cookie невалидна
    security._secret_key_cache = None
    assert c.get("/api/v1/auth/me").status_code == 401


def _cookie_attrs(response):
    sc = response.headers.get("set-cookie", "")
    return {p.strip().lower() for p in sc.split(";")[1:]}


def test_secure_cookie_flag_off_by_default(fresh_app, pw):
    app = fresh_app()
    from fastapi.testclient import TestClient
    c = TestClient(app)
    r = c.post("/api/v1/auth/register", json={"username": "root", "password": pw("root")})
    assert r.status_code == 200
    attrs = _cookie_attrs(r)
    assert "secure" not in attrs
    assert "httponly" in attrs


def test_secure_cookie_flag_on(fresh_app, pw):
    app = fresh_app({"COOKIE_SECURE": "1"})
    from fastapi.testclient import TestClient
    c = TestClient(app)
    r = c.post("/api/v1/auth/register", json={"username": "root", "password": pw("root")})
    assert r.status_code == 200
    attrs = _cookie_attrs(r)
    assert "secure" in attrs
    assert "httponly" in attrs