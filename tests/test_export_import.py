"""Экспорт/импорт (критерий приёмки 10 — round-trip): JSON и CSV, авторизация, ошибки."""
import json


def _seed(c):
    c.post("/api/v1/tasks", json={"title": "Задача А", "description": "описание", "priority": "high"})
    c.post("/api/v1/tasks", json={"title": "Задача Б", "due_date": "2026-12-31"})
    c.post("/api/v1/tasks", json={"title": "Задача В", "due_date": "2026-12-20", "recurrence": {"every_days": 3}})


def _delete_all(c):
    for t in c.get("/api/v1/tasks", params={"limit": 200}).json()["tasks"]:
        assert c.delete(f"/api/v1/tasks/{t['id']}").status_code == 204


def test_export_json_and_csv(make_client, register):
    c = make_client(); register(c, "root")
    _seed(c)
    r = c.get("/api/v1/export", params={"format": "json"})
    assert r.status_code == 200
    assert "attachment" in r.headers.get("content-disposition", "")
    data = r.json()
    tasks = data["tasks"] if isinstance(data, dict) else data
    assert len(tasks) == 3
    r = c.get("/api/v1/export", params={"format": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "Задача А" in r.text


def test_export_requires_auth(make_client, register):
    c = make_client()
    assert c.get("/api/v1/export", params={"format": "json"}).status_code == 401
    register(c, "root")
    # невалидный формат → 422 (валидация Query-параметра; аутентификация уже пройдена)
    assert c.get("/api/v1/export", params={"format": "xml"}).status_code == 422


def test_roundtrip_json(make_client, register):
    c = make_client(); register(c, "root")
    _seed(c)
    exported = c.get("/api/v1/export", params={"format": "json"}).text
    _delete_all(c)
    r = c.post("/api/v1/import", params={"format": "json"},
               files={"file": ("tasks.json", exported, "application/json")})
    assert r.status_code == 200, r.text
    report = r.json()
    assert report["created"] == 3
    assert report["skipped_duplicates"] == []
    # повторный импорт → все дубликаты
    r = c.post("/api/v1/import", params={"format": "json"},
               files={"file": ("tasks.json", exported, "application/json")})
    assert r.status_code == 200
    assert r.json()["created"] == 0
    assert len(r.json()["skipped_duplicates"]) == 3


def test_roundtrip_csv(make_client, register):
    c = make_client(); register(c, "root")
    _seed(c)
    exported = c.get("/api/v1/export", params={"format": "csv"}).text
    _delete_all(c)
    r = c.post("/api/v1/import", params={"format": "csv"},
               files={"file": ("tasks.csv", exported, "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 3


def test_import_invalid_json_400(make_client, register):
    c = make_client(); register(c, "root")
    r = c.post("/api/v1/import", params={"format": "json"},
               files={"file": ("bad.json", "{not json", "application/json")})
    assert r.status_code == 400
    assert "detail" in r.json()


def test_import_validates_rows(make_client, register):
    """Строки импорта проверяются теми же правилами, что и API (ТЗ §3.1)."""
    c = make_client(); register(c, "root")
    content = json.dumps({"tasks": [
        {"title": "Норма", "status": "new"},
        {"title": "Мусорный статус", "status": "archived"},
        {"title": "Мусорный приоритет", "priority": "urgent"},
        {"title": "Срок и приоритет", "due_date": "2026-12-31", "priority": "high"},
        {"title": "Повтор без срока", "recurrence_every_days": 3},
    ]}, ensure_ascii=False)
    r = c.post("/api/v1/import", params={"format": "json"},
               files={"file": ("t.json", content, "application/json")})
    assert r.status_code == 200, r.text
    report = r.json()
    assert report["created"] == 1
    assert len(report["skipped_invalid"]) == 4
    # номера строк в отчёте — реальные индексы проблемных строк
    assert any("row #2" in s for s in report["skipped_invalid"])
    assert any("row #5" in s for s in report["skipped_invalid"])
    titles = [t["title"] for t in c.get("/api/v1/tasks").json()["tasks"]]
    assert titles == ["Норма"]


def test_import_logs_history(make_client, register):
    """Импортированная задача попадает в историю (как при обычном создании)."""
    c = make_client(); register(c, "root")
    content = json.dumps({"tasks": [{"title": "Из импорта"}]}, ensure_ascii=False)
    r = c.post("/api/v1/import", params={"format": "json"},
               files={"file": ("t.json", content, "application/json")})
    assert r.status_code == 200
    tid = c.get("/api/v1/tasks").json()["tasks"][0]["id"]
    h = c.get(f"/api/v1/tasks/{tid}/history").json()
    assert any(e["field"] == "created" and e["changed_by"] == "root" for e in h)


def test_import_bare_json_array(make_client, register):
    """Регресс: «голый» массив задач (без обёртки {"tasks": …}) импортируется, а не 500."""
    c = make_client(); register(c, "root")
    content = json.dumps([{"title": "Из массива"}, {"title": "Ещё одна"}], ensure_ascii=False)
    r = c.post("/api/v1/import", params={"format": "json"},
               files={"file": ("t.json", content, "application/json")})
    assert r.status_code == 200, r.text
    assert r.json()["created"] == 2


def test_import_bad_json_top_level_400(make_client, register):
    """Регресс: JSON-скаляр/структура не-объект и не-массив → 400, а не 500."""
    c = make_client(); register(c, "root")
    for bad in ("5", '"строка"', '{"tasks": 42}'):
        r = c.post("/api/v1/import", params={"format": "json"},
                   files={"file": ("t.json", bad, "application/json")})
        assert r.status_code == 400, f"{bad} -> {r.status_code}"
        assert "detail" in r.json()


def test_import_non_dict_rows_skipped_not_500(make_client, register):
    """Регресс: не-словарные элементы массива идут в skipped_invalid с номером строки."""
    c = make_client(); register(c, "root")
    content = json.dumps({"tasks": ["просто строка", 42, {"title": "Норма"}]})
    r = c.post("/api/v1/import", params={"format": "json"},
               files={"file": ("t.json", content, "application/json")})
    assert r.status_code == 200, r.text
    report = r.json()
    assert report["created"] == 1
    assert len(report["skipped_invalid"]) == 2
    assert any("row #1" in s for s in report["skipped_invalid"])
    assert any("row #2" in s for s in report["skipped_invalid"])


def test_import_done_task_keeps_completed_at(make_client, register):
    """Регресс: done-задача при импорте сохраняет completed_at (round-trip с экспортом)."""
    c = make_client(); register(c, "root")
    content = json.dumps({"tasks": [
        {"title": "Done с датой", "status": "done", "completed_at": "2026-12-02T10:00:00"},
        {"title": "Done без даты", "status": "done"},
    ]}, ensure_ascii=False)
    r = c.post("/api/v1/import", params={"format": "json"},
               files={"file": ("t.json", content, "application/json")})
    assert r.status_code == 200, r.text
    tasks = {t["title"]: t for t in c.get("/api/v1/tasks?include_archived=true").json()["tasks"]}
    assert tasks["Done с датой"]["completed_at"].startswith("2026-12-02T10:00:00")
    # без даты completed_at подставляется (иначе задача никогда не архивировалась бы)
    assert tasks["Done без даты"]["completed_at"]


def test_import_rejects_float_every_days(make_client, register):
    """Регресс: дробный every_days (2.5) отклоняется, а не молча усекается до 2."""
    c = make_client(); register(c, "root")
    content = json.dumps({"tasks": [
        {"title": "Дробный", "due_date": "2026-12-31", "recurrence_every_days": 2.5},
        {"title": "Целый float", "due_date": "2026-12-31", "recurrence_every_days": 3.0},
    ]})
    r = c.post("/api/v1/import", params={"format": "json"},
               files={"file": ("t.json", content, "application/json")})
    assert r.status_code == 200, r.text
    report = r.json()
    assert report["created"] == 1  # только «Целый float» (3.0 → 3)
    assert len(report["skipped_invalid"]) == 1
    assert "row #1" in report["skipped_invalid"][0]