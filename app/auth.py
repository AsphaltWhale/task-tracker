"""Аутентификация: setup/register/login/logout/me/password (ТЗ §3.6)."""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from . import security, schemas
from .config import REGISTRATION_CODE
from .db import get_session
from .models import User

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def get_current_user(request: Request, db: Session = Depends(get_session)) -> User:
    uid = security.current_user_id(request)
    if uid is None:
        raise HTTPException(status_code=401, detail="Не авторизован")
    user = db.get(User, uid)
    if user is None:
        raise HTTPException(status_code=401, detail="Не авторизован")
    return user


def users_count(db: Session) -> int:
    return db.query(User).count()


@router.post("/register")
def register(body: schemas.RegisterRequest, response: Response, db: Session = Depends(get_session)):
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
def change_password(body: schemas.PasswordChange, user: User = Depends(get_current_user),
                    db: Session = Depends(get_session)):
    if not security.verify_password(body.old_password, user.password_hash):
        raise HTTPException(status_code=401, detail="Неверный текущий пароль")
    user.password_hash = security.hash_password(body.new_password)
    db.commit()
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
