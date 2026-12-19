"""ВРЕМЕННЫЙ диагностический тест (удалить после выяснения причины 401 на ubuntu)."""
import time


def test_diag_cookie_chain(fresh_app, pw):
    app = fresh_app()
    from fastapi.testclient import TestClient
    from app import security, timeutil
    from app.config import JWT_ALG, SECRET_KEY_FILE
    import jwt as pyjwt

    c = TestClient(app)
    r = c.post("/api/v1/auth/register", json={"username": "diag", "password": pw("diag")})
    print("1) REGISTER:", r.status_code)
    print("2) SET-COOKIE:", r.headers.get("set-cookie"))
    print("3) CLIENT COOKIES:", dict(c.cookies))

    tok = c.cookies.get("tt_session")
    print("4) STORED TOKEN:", tok)
    if tok:
        secret = security.get_secret_key()
        print("5) CACHED SECRET: len=%d head=%s" % (len(secret), secret[:8]))
        print("5b) FILE SECRET:  len=%d head=%s"
              % (len(SECRET_KEY_FILE.read_text(encoding="utf-8").strip()),
                 SECRET_KEY_FILE.read_text(encoding="utf-8").strip()[:8]))
        claims = {}
        try:
            claims = pyjwt.decode(tok, options={"verify_signature": False})
            print("5d) CLAIMS NOVERIFY:", claims)
        except Exception as e:
            print("5d) CLAIMS FAIL:", repr(e))
        try:
            payload = pyjwt.decode(tok, secret, algorithms=[JWT_ALG])
            print("5c) DIRECT DECODE OK:", payload)
        except Exception as e:
            print("5c) DIRECT DECODE FAIL:", repr(e))
        now_epoch = time.time()
        print("5e) NOW EPOCH:", now_epoch, "| exp - now =", claims.get("exp", 0) - now_epoch)
        print("5f) TIMEUTIL NOW:", timeutil.now(), "ts:", timeutil.now().timestamp())

        # свежесозданный токен — декодируется ли он тем же ключом прямо сейчас
        tok2 = security.create_token(1, "diag")
        print("5g) FRESH TOKEN DECODE:", security.decode_token(tok2))
        print("5h) FRESH == STORED SIGNATURE BASE:", tok2.split(".")[0] == tok.split(".")[0])

    me = c.get("/api/v1/auth/me")
    print("7) ME:", me.status_code, me.text)

    from app.db import SessionLocal
    from app.models import User
    db = SessionLocal()
    u = db.query(User).first()
    print("10) DB USER:", u.id, u.username, "token_version =", repr(u.token_version))
    db.close()

    import sys
    print("11) PLATFORM:", sys.platform, "PY:", sys.version)
    assert False, "DIAGNOSTIC RUN"
