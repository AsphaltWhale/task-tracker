"""Аутентификация: setup/register/login/logout/me/password (ТЗ §3.6)."""
import threading

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from . import security, schemas
from .config import REGISTRATION_CODE
from .db import get_session
from .models import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

# Серилизуем регистрации: проверка «первый ли пользователь» + вставка не атомарны,
# и два одновременных register на пустой БД теоретически дали бы двух админов.
# Сервер однопроцессный (uvicorn без --workers), поэтому блокировки потока достаточно.
_register_lock = threading.Lock()


def get_current_user(request: Request, db: Session = Depends(get_session)) -> User:
    session = security.current_session(request)
    if session is None:
        raise HTTPException(status_code=401, detail="Не авторизован")
    uid, tv = session
    user = db.get(User, uid)
    # tv из токена должен совпадать с текущей версией сессий пользователя:
    # смена/сброс пароля инвалидирует все ранее выданные cookie
    if user is None or tv != (user.token_version or 0):
        raise HTTPException(status_code=401, detail="Не авторизован")
    return user


def users_count(db: Session) -> int:
    return db.query(User).count()


@router.post("/register")
def register(body: schemas.RegisterRequest, response: Response, db: Session = Depends(get_session)):
    with _register_lock:
        # Если пользователей ещё нет — это setup-регистрация первого пользователя
        if users_count(db) > 0:
            if REGISTRATION_CODE and body.code != REGISTRATION_CODE:
                raise HTTPException(status_code=403, detail="Неверный код регистрации")
        if db.query(User).filter(User.username == body.username).first():
            raise HTTPException(status_code=409, detail="Username уже занят")
        # Первый пользователь, зарегистрированный при первом запуске, — админ (ТЗ §3.6, смена плана 2026-12-13)
        is_first = users_count(db) == 0
        user = User(username=body.username, password_hash=security.hash_password(body.password),
                    is_admin=is_first)
        db.add(user)
        db.commit()
    security.set_session_cookie(response, user.id, user.username)
    return {"ok": True, "username": user.username}


@router.post("/login")
def login(body: schemas.LoginRequest, response: Response, db: Session = Depends(get_session)):
    user = db.query(User).filter(User.username == body.username).first()
    if not user or not security.verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверный username или пароль")
    security.set_session_cookie(response, user.id, user.username)
    return {"ok": True, "username": user.username}


@router.post("/logout")
def logout(response: Response):
    security.clear_session_cookie(response)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "username": user.username,
            "is_admin": user.is_admin, "can_manage_users": user.can_manage_users}


@router.put("/password")
def change_password(body: schemas.PasswordChange, response: Response,
                    user: User = Depends(get_current_user),
                    db: Session = Depends(get_session)):
    if not security.verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверный текущий пароль")
    user.password_hash = security.hash_password(body.new_password)
    # инвалидируем JWT, выданные до смены пароля (другие устройства/браузеры);
    # текущую сессию продлеваем новым токеном, чтобы пользователь не разлогинился
    user.token_version = (user.token_version or 0) + 1
    db.commit()
    security.set_session_cookie(response, user.id, user.username, user.token_version)
    return {"ok": True}


def require_admin(user: User = Depends(get_current_user)) -> User:
    """Только админ (ТЗ §6: /api/v1/admin/*)."""
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Недостаточно прав: требуется админ")
    return user


def require_user_manager(user: User = Depends(get_current_user)) -> User:
    """Админ или пользователь с доп. правом «управление пользователями» (ТЗ §3.6)."""
    if not (user.is_admin or user.can_manage_users):
        raise HTTPException(status_code=403, detail="Недостаточно прав")
    return user
