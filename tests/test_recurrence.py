"""Повторяющиеся задачи (критерий приёмки 7): следующий экземпляр при завершении,
удаление нетронутого экземпляра при revert, защита от дублей."""


def _mk_recurring(c, title, due, days):
    r = c.post("/api/v1/tasks", json={"title": title, "due_date": due, "recurrence": {"every_days": days}})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_complete_creates_next_instance(make_client, register):
    c = make_client(); register(c, "root")
    tid = _mk_recurring(c, "Еженедельный отчёт", "2026-12-14", 7)
    r = c.post(f"/api/v1/tasks/{tid}/complete")
    assert r.status_code == 200
    tasks = c.get("/api/v1/tasks", params={"limit": 200}).json()["tasks"]
    inst = [t for t in tasks if t["generated_from_task_id"] == tid]
    assert len(inst) == 1
    assert inst[0]["status"] == "new"
    assert inst[0]["due_date"] == "2026-12-21"
    assert inst[0]["author"] == "root"  # автор — исходный автор (решение 2026-12-13)
    assert inst[0]["priority"] is None  # повторение ⇒ без приоритета


def test_revert_removes_untouched_generated(make_client, register):
    c = make_client(); register(c, "root")
    tid = _mk_recurring(c, "Ежедневная", "2026-12-13", 1)
    c.post(f"/api/v1/tasks/{tid}/complete")
    # revert из done
    assert c.patch(f"/api/v1/tasks/{tid}", json={"status": "in_progress"}).status_code == 200
    tasks = c.get("/api/v1/tasks", params={"limit": 200}).json()["tasks"]
    assert [t for t in tasks if t["generated_from_task_id"] == tid] == []


def test_double_complete_no_duplicate_instance(make_client, register):
    c = make_client(); register(c, "root")
    tid = _mk_recurring(c, "X", "2026-12-13", 1)
    c.post(f"/api/v1/tasks/{tid}/complete")
    c.post(f"/api/v1/tasks/{tid}/complete")
    tasks = c.get("/api/v1/tasks", params={"limit": 200}).json()["tasks"]
    assert len([t for t in tasks if t["generated_from_task_id"] == tid]) == 1


def test_revert_keeps_instance_edited_same_second(make_client, register):
    """Регресс: экземпляр, отредактированный в ту же секунду (updated_at == created_at),
    не удаляется при revert — правку видно в истории, а не по таймстампам."""
    c = make_client(); register(c, "root")
    tid = _mk_recurring(c, "Ежедневная", "2026-12-13", 1)
    c.post(f"/api/v1/tasks/{tid}/complete")
    tasks = c.get("/api/v1/tasks", params={"limit": 200}).json()["tasks"]
    inst = [t for t in tasks if t["generated_from_task_id"] == tid][0]
    # правка поля, не меняющего title/description/status (в тестах — та же секунда)
    assert c.patch(f"/api/v1/tasks/{inst['id']}",
                   json={"due_date": "2026-12-25"}).status_code == 200
    # revert из done: экземпляр тронут — удалять нельзя
    assert c.patch(f"/api/v1/tasks/{tid}", json={"status": "in_progress"}).status_code == 200
    tasks = c.get("/api/v1/tasks", params={"limit": 200}).json()["tasks"]
    assert len([t for t in tasks if t["generated_from_task_id"] == tid]) == 1