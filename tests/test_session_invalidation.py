"""Инвалидация сессий при смене/сбросе пароля: User.token_version растёт,
старые cookie (с прежним tv) перестают действовать. Совместимость: токены,
выданные до миграции (без поля tv), считаются версии 0 и работают."""
from app.config import COOKIE_NAME


def _cookie(client):
    return client.cookies.get(COOKIE_NAME)


def _client_with_cookie(make_client, value):
    c = make_client()
    c.cookies.set(COOKIE_NAME, value)
    return c


def test_change_password_invalidates_old_cookies(make_client, register, pw):
    a = make_client(); register(a, "root", pw("root"))
    old_cookie = _cookie(a)
    # вторая сессия (другое устройство)
    b = make_client()
    assert b.post("/api/v1/auth/login",
                  json={"username": "root", "password": pw("root")}).status_code == 200
    # смена пароля из b: b остаётся в сессии (cookie перевыпущена с новым tv)
    r = b.put("/api/v1/auth/password",
              json={"old_password": pw("root"), "new_password": pw("new")})
    assert r.status_code == 200
    assert b.get("/api/v1/auth/me").status_code == 200
    # cookie, выданные до смены пароля, недействительны (API и UI)
    assert a.get("/api/v1/auth/me").status_code == 401
    stale = _client_with_cookie(make_client, old_cookie)
    assert stale.get("/api/v1/auth/me").status_code == 401
    r = stale.get("/", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/login"
    # вход: старый пароль не работает, новый — работает
    assert make_client().post("/api/v1/auth/login",
                              json={"username": "root", "password": pw("root")}).status_code == 401
    assert make_client().post("/api/v1/auth/login",
                              json={"username": "root", "password": pw("new")}).status_code == 200


def test_admin_reset_password_invalidates_sessions(make_client, register, pw):
    a = make_client(); register(a, "root")
    uid = a.post("/api/v1/admin/users",
                 json={"username": "vasya", "password": pw("vasya")}).json()["id"]
    v = make_client()
    assert v.post("/api/v1/auth/login",
                  json={"username": "vasya", "password": pw("vasya")}).status_code == 200
    assert v.get("/api/v1/auth/me").status_code == 200
    # админ сбрасывает пароль
    assert a.post(f"/api/v1/admin/users/{uid}/reset-password",
                  json={"password": pw("reset")}).status_code == 200
    # сессия vasya инвалидирована
    assert v.get("/api/v1/auth/me").status_code == 401
    # сессия админа не затронута
    assert a.get("/api/v1/auth/me").status_code == 200
    # вход с новым паролем работает
    v2 = make_client()
    assert v2.post("/api/v1/auth/login",
                   json={"username": "vasya", "password": pw("reset")}).status_code == 200


def test_legacy_token_without_tv_still_valid(make_client, register, pw):
    """Токен, выданный до введения tv (без поля), для пользователя с token_version=0 — валиден."""
    import time
    import jwt as pyjwt
    from app import security
    from app.config import JWT_ALG

    a = make_client(); register(a, "root", pw("root"))
    uid = a.get("/api/v1/auth/me").json()["id"]
    now = int(time.time())
    legacy = pyjwt.encode(
        {"sub": str(uid), "username": "root", "iat": now, "exp": now + 3600},
        security.get_secret_key(), algorithm=JWT_ALG,
    )
    stale = _client_with_cookie(make_client, legacy)
    assert stale.get("/api/v1/auth/me").status_code == 200
