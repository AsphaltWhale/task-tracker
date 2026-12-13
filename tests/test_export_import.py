"""Экспорт/импорт (критерий приёмки 10 — round-trip): JSON и CSV, авторизация, ошибки."""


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