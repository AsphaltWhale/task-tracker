"""Временные метки JWT: абсолютный epoch не зависит от системной TZ.

Регресс 401 на CI (2026-12-19): iat считался как timeutil.now().timestamp() —
у naive-даты .timestamp() трактует время как СИСТЕМНУЮ локальную зону.
На сервере с системной TZ, отличной от зоны приложения (CI: UTC против
Asia/Yekaterinburg), iat уходил в будущее, PyJWT бросал ImmatureSignatureError
и каждый аутентифицированный запрос получал 401.
"""
import time

import pytest
from zoneinfo import ZoneInfo

ZONES = ["UTC", "Asia/Yekaterinburg", "America/New_York", "Pacific/Kiritimati"]


@pytest.mark.parametrize("tzname", ZONES)
def test_now_epoch_absolute_in_any_tz(monkeypatch, tzname):
    """now_epoch() — абсолютное время вне зависимости от зоны приложения."""
    from app import timeutil
    monkeypatch.setattr(timeutil, "_TZ", ZoneInfo(tzname))
    assert abs(timeutil.now_epoch() - time.time()) <= 2


@pytest.mark.parametrize("tzname", ["UTC", "Pacific/Kiritimati"])
def test_session_works_when_app_tz_differs_from_system(fresh_app, pw, monkeypatch, tzname):
    """Зона приложения впереди системной: при старом расчёте iat уходил в будущее
    (до +14 ч у Kiritimati), токен отклонялся — любая сессия сразу получала 401."""
    app = fresh_app()
    from app import timeutil
    monkeypatch.setattr(timeutil, "_TZ", ZoneInfo(tzname))
    from fastapi.testclient import TestClient
    c = TestClient(app)
    r = c.post("/api/v1/auth/register", json={"username": "root", "password": pw("root")})
    assert r.status_code == 200, r.text
    assert c.get("/api/v1/auth/me").status_code == 200
