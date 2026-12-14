"""bcrypt-хеши и JWT в httpOnly-cookie (ТЗ §2 п.9, §3.6)."""
from . import timeutil
import jwt
from fastapi import Request, Response
from passlib.context import CryptContext

from .config import COOKIE_NAME, COOKIE_SECURE, COOKIE_TTL_DAYS, JWT_ALG, SECRET_KEY_FILE

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# Кеш секретного ключа: файл читается один раз за процесс (иначе — чтение диска
# на каждый запрос). Сбрасывается только повторным импортом модуля (тесты).
_secret_key_cache = None  # type: str | None


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return pwd_context.verify(password, hashed)
    except ValueError:
        return False


def get_secret_key() -> str:
    global _secret_key_cache
    if _secret_key_cache is None:
        _secret_key_cache = SECRET_KEY_FILE.read_text(encoding="utf-8").strip()
    return _secret_key_cache


def create_token(user_id: int, username: str) -> str:
    payload = {
        "sub": str(user_id),
        "username": username,
        "iat": int(timeutil.now().timestamp()),
        "exp": int(timeutil.now().timestamp()) + COOKIE_TTL_DAYS * 86400,
    }
    return jwt.encode(payload, get_secret_key(), algorithm=JWT_ALG)


def decode_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, get_secret_key(), algorithms=[JWT_ALG])
    except jwt.PyJWTError:
        return None


def set_session_cookie(response: Response, user_id: int, username: str) -> None:
    response.set_cookie(
        key=COOKIE_NAME,
        value=create_token(user_id, username),
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=COOKIE_TTL_DAYS * 86400,
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE_NAME)


def current_user_id(request: Request) -> int | None:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        return None
    payload = decode_token(token)
    if not payload:
        return None
    try:
        return int(payload["sub"])
    except (KeyError, TypeError, ValueError):
        return None
