"""API задач: CRUD, фильтры, валидация, комментарии, история (критерии приёмки 4–9)."""


def test_crud_and_404(make_client, register):
    c = make_client(); register(c, "root")
    r = c.post("/api/v1/tasks", json={"title": "Первая задача", "description": "подробности", "priority": "high"})
    assert r.status_code == 201
    t = r.json()
    assert t["status"] == "new" and t["priority"] == "high" and t["author"] == "root"
    tid = t["id"]
    assert c.get(f"/api/v1/tasks/{tid}").status_code == 200
    assert c.get("/api/v1/tasks/9999").status_code == 404
    assert c.patch(f"/api/v1/tasks/{tid}", json={"title": "Обновлено"}).status_code == 200
    assert c.delete(f"/api/v1/tasks/{tid}").status_code == 204
    assert c.get(f"/api/v1/tasks/{tid}").status_code == 404


def test_validation_422(make_client, register):
    c = make_client(); register(c, "root")
    # due_date и priority взаимоисключающие
    assert c.post("/api/v1/tasks", json={"title": "X", "due_date": "2026-12-31", "priority": "high"}).status_code == 422
    # невалидный priority
    assert c.post("/api/v1/tasks", json={"title": "X", "priority": "urgent"}).status_code == 422
    # повторение без due_date
    assert c.post("/api/v1/tasks", json={"title": "X", "recurrence": {"every_days": 2}}).status_code == 422
    # пустой title
    assert c.post("/api/v1/tasks", json={"title": ""}).status_code == 422


def test_search_cyrillic_case_insensitive(make_client, register):
    c = make_client(); register(c, "root")
    c.post("/api/v1/tasks", json={"title": "Отчёт по продажам"})
    c.post("/api/v1/tasks", json={"title": "Обычная задача"})
    r = c.get("/api/v1/tasks", params={"search": "отчёт"})
    assert r.status_code == 200
    titles = [t["title"] for t in r.json()["tasks"]]
    assert "Отчёт по продажам" in titles
    assert "Обычная задача" not in titles


def test_filters_priority_status_sort_pagination(make_client, register):
    c = make_client(); register(c, "root")
    c.post("/api/v1/tasks", json={"title": "Высокая", "priority": "high"})
    c.post("/api/v1/tasks", json={"title": "Низкая", "priority": "low"})
    c.post("/api/v1/tasks", json={"title": "Обычная"})
    r = c.get("/api/v1/tasks", params={"priority": "high"})
    assert [t["title"] for t in r.json()["tasks"]] == ["Высокая"]
    assert c.get("/api/v1/tasks", params={"status": "new"}).json()["total"] == 3
    # сортировка по title asc
    titles = [t["title"] for t in c.get("/api/v1/tasks", params={"sort": "title", "order": "asc"}).json()["tasks"]]
    assert titles == sorted(titles)
    # limit/offset
    r = c.get("/api/v1/tasks", params={"limit": 2, "offset": 2})
    assert len(r.json()["tasks"]) == 1 and r.json()["total"] == 3


def test_complete_sets_done_and_history(make_client, register):
    c = make_client(); register(c, "root")
    tid = c.post("/api/v1/tasks", json={"title": "Задача", "priority": "medium"}).json()["id"]
    r = c.post(f"/api/v1/tasks/{tid}/complete")
    assert r.status_code == 200
    assert r.json()["status"] == "done" and r.json()["completed_at"]
    # история изменений
    h = r.json()["history"]
    assert isinstance(h, list) and len(h) >= 1
    assert any(e["changed_by"] == "root" for e in h)


def test_comments(make_client, register):
    c = make_client(); register(c, "root")
    tid = c.post("/api/v1/tasks", json={"title": "Задача"}).json()["id"]
    r = c.post(f"/api/v1/tasks/{tid}/comments", json={"text": "Комментарий"})
    assert r.status_code == 201
    detail = c.get(f"/api/v1/tasks/{tid}").json()
    assert any(cm["text"] == "Комментарий" and cm["author"] == "root" for cm in detail["comments"])