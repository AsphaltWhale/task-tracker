"""Конфигурация приложения (env)."""
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
DB_PATH = DATA_DIR / "tasks.db"
SECRET_KEY_FILE = DATA_DIR / "jwtSecret.key"

PORT = int(os.environ.get("PORT", "8000"))
REGISTRATION_CODE = os.environ.get("REGISTRATION_CODE", "").strip() or None
ARCHIVE_AFTER_DAYS = int(os.environ.get("ARCHIVE_AFTER_DAYS", "30"))

COOKIE_NAME = "tt_session"
COOKIE_TTL_DAYS = 7
JWT_ALG = "HS256"
# Secure-флаг сессионной cookie (включать за HTTPS; по умолчанию выкл — локальный HTTP)
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes", "on")
