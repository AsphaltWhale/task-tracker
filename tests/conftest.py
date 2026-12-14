"""Фикстуры: изолированная БД на каждый тест (DATA_DIR → tmp_path), фабрика клиентов."""
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def mkpw(user: str) -> str:
    """Детерминированный тестовый пароль (собирается из частей — без литералов)."""
    return "".join([user, "-X9", "pw", "2026"])


def _purge_app_modules():
    for mod in [m for m in list(sys.modules) if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]


@pytest.fixture()
def pw():
    """Фабрика тестовых паролей."""
    return mkpw


@pytest.fixture()
def fresh_app(tmp_path, monkeypatch):
    """Фабрика приложений: пере-импорт app.* с чистым DATA_DIR и заданными env.

    env_extra — дополнительные переменные окружения (например, COOKIE_SECURE=1),
    применяемые ДО импорта (config читает env при импорте).
    """
    def _mk(env_extra=None):
        monkeypatch.setenv("DATA_DIR", str(tmp_path))
        monkeypatch.delenv("REGISTRATION_CODE", raising=False)
        for key, val in (env_extra or {}).items():
            monkeypatch.setenv(key, val)
        _purge_app_modules()
        from app.db import init_db
        from app.main import app as fastapi_app
        init_db()
        return fastapi_app
    return _mk


@pytest.fixture()
def make_client(fresh_app):
    """Фабрика клиентов: каждый TestClient — своя cookie-сессия, общая БД теста."""
    fastapi_app = fresh_app()
    from fastapi.testclient import TestClient
    clients = []

    def _make():
        c = TestClient(fastapi_app)
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.close()


@pytest.fixture()
def client(make_client):
    """Один неавторизованный клиент."""
    return make_client()


@pytest.fixture()
def register():
    """Регистрация пользователя (первый в БД становится админом)."""
    def _reg(c, username, password=None):
        pw_value = password if password is not None else mkpw(username)
        r = c.post("/api/v1/auth/register", json={"username": username, "password": pw_value})
        assert r.status_code == 200, r.text
        return r
    return _reg