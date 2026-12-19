"""ВРЕМЕННЫЙ диагностический тест (удалить после выяснения причины 401 на ubuntu)."""


def test_diag_cookie_chain(fresh_app, pw):
    app = fresh_app()
    from fastapi.testclient import TestClient
    from app import security

    c = TestClient(app)
    r = c.post("/api/v1/auth/register", json={"username": "diag", "password": pw("diag")})
    print("1) REGISTER:", r.status_code)
    print("2) SET-COOKIE:", r.headers.get("set-cookie"))
    print("3) CLIENT COOKIES:", dict(c.cookies))

    tok = c.cookies.get("tt_session")
    print("4) STORED TOKEN:", tok)
    if tok:
        try:
            print("5) DECODED:", security.decode_token(tok))
        except Exception as e:
            print("5) DECODE ERROR:", repr(e))
        print("6) SECRET:", security.get_secret_key()[:8], "...")

    me = c.get("/api/v1/auth/me")
    print("7) ME:", me.status_code, me.text)
    print("8) ME REQUEST COOKIE HEADER:", me.request.headers.get("cookie"))

    # явная cookie в заголовке — обходим cookie-jar клиента
    if tok:
        me2 = c.get("/api/v1/auth/me", headers={"Cookie": f"tt_session={tok}"})
        print("9) ME EXPLICIT COOKIE:", me2.status_code, me2.text)

    # что видит БД
    from app.db import SessionLocal
    from app.models import User
    db = SessionLocal()
    u = db.query(User).first()
    print("10) DB USER:", u.id, u.username, "token_version =", repr(u.token_version))
    db.close()

    import sys
    print("11) PLATFORM:", sys.platform, "PY:", sys.version)
    assert False, "DIAGNOSTIC RUN"
