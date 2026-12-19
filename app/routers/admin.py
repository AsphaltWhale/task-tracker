"""Админ-API: управление пользователями и доп. правами (ТЗ §3.6, §6 — смена плана 2026-12-13)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import schemas, security
from ..auth import require_admin, require_user_manager
from ..db import get_session
from ..models import User

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


def _out(u: User) -> schemas.AdminUserOut:
    return schemas.AdminUserOut.model_validate(u)


@router.get("/users")
def list_users(user: User = Depends(require_user_manager),
               db: Session = Depends(get_session)):
    users = db.query(User).order_by(User.id).all()
    return {"users": [_out(u) for u in users]}


@router.post("/users", status_code=201)
def create_user(body: schemas.UserCreateAdmin,
                user: User = Depends(require_admin),
                db: Session = Depends(get_session)):
    if db.query(User).filter(User.username == body.username).first():
        raise HTTPException(status_code=409, detail="Username уже занят")
    u = User(username=body.username, password_hash=security.hash_password(body.password))
    db.add(u)
    db.commit()
    db.refresh(u)
    return _out(u)


@router.patch("/users/{user_id}")
def patch_user(user_id: int, body: schemas.UserPatchAdmin,
               user: User = Depends(require_admin),
               db: Session = Depends(get_session)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if target.id == user.id and not body.can_manage_users:
        raise HTTPException(status_code=400, detail="Нельзя снять право с себя")
    target.can_manage_users = body.can_manage_users
    db.commit()
    db.refresh(target)
    return _out(target)


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, body: schemas.PasswordResetIn,
                   user: User = Depends(require_user_manager),
                   db: Session = Depends(get_session)):
    target = db.get(User, user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Пользователь не найден")
    if target.is_admin and not user.is_admin:
        raise HTTPException(status_code=403, detail="Сбросить пароль админа может только админ")
    target.password_hash = security.hash_password(body.password)
    # инвалидируем все сессии сброшенного пользователя (старые cookie перестают действовать)
    target.token_version = (target.token_version or 0) + 1
    db.commit()
    return {"ok": True}
