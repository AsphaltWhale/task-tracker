"""Роли (смена плана 2026-12-13): первый пользователь — админ;
остальные — полная доска, но без управления пользователями;
доп. право «управление пользователями» включает админ в интерфейсе /admin."""


def test_first_user_is_admin(make_client, register):
    c = make_client()
    register(c, "root")
    me = c.get("/api/v1/auth/me").json()
    assert me["username"] == "root"
    assert me["is_admin"] is True
    assert me["can_manage_users"] is False


def test_second_user_is_plain_with_full_board(make_client, register, pw):
    a = make_client(); register(a, "root")
    u = make_client(); register(u, "vasya")
    me = u.get("/api/v1/auth/me").json()
    assert me["is_admin"] is False and me["can_manage_users"] is False
    # полная доска: CRUD задач доступен
    t = u.post("/api/v1/tasks", json={"title": "Задача", "priority": "high"})
    assert t.status_code == 201
    tid = t.json()["id"]
    assert u.patch(f"/api/v1/tasks/{tid}", json={"status": "in_progress"}).status_code == 200
    assert u.delete(f"/api/v1/tasks/{tid}").status_code == 204
    # управление пользователями — недоступно
    assert u.get("/api/v1/admin/users").status_code == 403
    assert u.post("/api/v1/admin/users",
                  json={"username": "vasya2", "password": pw("vasya2")}).status_code == 403


def test_admin_user_management(make_client, register, pw):
    a = make_client(); register(a, "root")
    r = a.post("/api/v1/admin/users", json={"username": "vasya", "password": pw("vasya")})
    assert r.status_code == 201
    uid = r.json()["id"]
    assert r.json()["is_admin"] is False
    # дубликат username → 409
    assert a.post("/api/v1/admin/users",
                  json={"username": "vasya", "password": pw("vasya")}).status_code == 409
    # выдача доп. права
    r = a.patch(f"/api/v1/admin/users/{uid}", json={"can_manage_users": True})
    assert r.status_code == 200 and r.json()["can_manage_users"] is True
    # снятие права с себя → 400
    admin_id = a.get("/api/v1/auth/me").json()["id"]
    assert a.patch(f"/api/v1/admin/users/{admin_id}",
                   json={"can_manage_users": False}).status_code == 400


def test_granted_manager(make_client, register, pw):
    a = make_client(); register(a, "root")
    uid = a.post("/api/v1/admin/users",
                 json={"username": "vasya", "password": pw("vasya")}).json()["id"]
    a.patch(f"/api/v1/admin/users/{uid}", json={"can_manage_users": True})
    register(make_client(), "petya")

    v = make_client()
    assert v.post("/api/v1/auth/login",
                  json={"username": "vasya", "password": pw("vasya")}).status_code == 200
    users = v.get("/api/v1/admin/users").json()["users"]
    assert {u["username"] for u in users} == {"root", "vasya", "petya"}
    # создавать пользователей нельзя
    assert v.post("/api/v1/admin/users",
                  json={"username": "zhenya", "password": pw("zhenya")}).status_code == 403
    # пароль админа сбросить нельзя
    root = next(u for u in users if u["username"] == "root")
    assert v.post(f"/api/v1/admin/users/{root['id']}/reset-password",
                  json={"password": pw("newroot")}).status_code == 403
    # пароль обычного пользователя — можно
    petya = next(u for u in users if u["username"] == "petya")
    assert v.post(f"/api/v1/admin/users/{petya['id']}/reset-password",
                  json={"password": pw("reset")}).status_code == 200
    p = make_client()
    assert p.post("/api/v1/auth/login",
                  json={"username": "petya", "password": pw("reset")}).status_code == 200


def test_unauthenticated_and_page_redirects(make_client, register):
    c = make_client()
    assert c.get("/api/v1/tasks").status_code == 401
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/setup"
    register(c, "root")
    anon = make_client()
    r = anon.get("/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/login"
    assert anon.get("/admin", follow_redirects=False).headers["location"] == "/login"


def test_login_wrong_password_and_duplicate_username(make_client, register, pw):
    c = make_client(); register(c, "root")
    anon = make_client()
    assert anon.post("/api/v1/auth/login",
                     json={"username": "root", "password": pw("wrong")}).status_code == 401
    c2 = make_client()
    assert c2.post("/api/v1/auth/register",
                   json={"username": "root", "password": pw("root2")}).status_code == 409