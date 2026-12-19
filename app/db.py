"""Engine/session, WAL-режим, инициализация схемы."""
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from .config import DB_PATH, DATA_DIR, SECRET_KEY_FILE
from .models import Base


def _casefold_udf(s):
    """SQLite-функция casefold(x): полная юникод-нормализация (lower() SQLite — только ASCII)."""
    return s.casefold() if isinstance(s, str) else s


def _connect_wal(dbapi_conn, _rec):
    dbapi_conn.create_function("casefold", 1, _casefold_udf, deterministic=True)
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.execute("PRAGMA synchronous=NORMAL")
    cur.close()


engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
    pool_pre_ping=True,
)
event.listen(engine, "connect", _connect_wal)

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _ensure_user_columns() -> None:
    """Лёгкая миграция: добавить новые колонки User в уже существующую БД (без Alembic, ТЗ §7)."""
    from sqlalchemy import text
    with engine.begin() as conn:
        cols = {row[1] for row in conn.execute(text("PRAGMA table_info(users)"))}
        migrations = {
            "is_admin": "BOOLEAN NOT NULL DEFAULT 0",
            "can_manage_users": "BOOLEAN NOT NULL DEFAULT 0",
            # версия сессий: инвалидация JWT при смене/сбросе пароля
            "token_version": "INTEGER NOT NULL DEFAULT 0",
        }
        for col, ddl in migrations.items():
            if col not in cols:
                conn.execute(text(f"ALTER TABLE users ADD COLUMN {col} {ddl}"))


def init_db() -> None:
    """Создать каталог данных, секрет JWT и таблицы (в v1 миграций нет)."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(engine)
    _ensure_user_columns()
    if not SECRET_KEY_FILE.exists():
        import secrets
        SECRET_KEY_FILE.write_text(secrets.token_hex(32), encoding="utf-8")


def get_session():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
