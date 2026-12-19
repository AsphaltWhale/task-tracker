"""Точка входа FastAPI: REST API + встроенный веб-UI (ТЗ §2, §4)."""
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from . import crud, security
from .auth import get_current_user, router as auth_router
from .config import PORT
from .db import SessionLocal, get_session, init_db
from .models import User
from .routers import admin as admin_router, export as export_router, tasks as tasks_router

# Зона времени: TZ из окружения или Asia/Yekaterinburg по умолчанию — см. timeutil.

_DIR = os.path.dirname(os.path.abspath(__file__))
templates = Jinja2Templates(directory=os.path.join(_DIR, "templates"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Task Tracker", version="0.6.1", lifespan=lifespan)

app.include_router(auth_router)
app.include_router(tasks_router.router)
app.include_router(export_router.router)
app.include_router(admin_router.router)

app.mount("/static", StaticFiles(directory=os.path.join(_DIR, "static")), name="static")


@app.get("/api/v1/health")
@app.get("/health", include_in_schema=False)
def health():
    """Health-check (ТЗ §6): используется Docker HEALTHCHECK."""
    return {"status": "ok"}


# ---------- UI-страницы ----------

def _page_user(request: Request, db: Session) -> User | None:
    """Пользователь UI-страницы по cookie; None — не авторизован (в т.ч. cookie устарел)."""
    session = security.current_session(request)
    if session is None:
        return None
    uid, tv = session
    user = db.get(User, uid)
    if user is None or tv != (user.token_version or 0):
        return None
    return user


def _auth_redirect(db: Session) -> RedirectResponse:
    has_users = db.query(User).count() > 0
    return RedirectResponse(url="/login" if has_users else "/setup", status_code=302)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, db: Session = Depends(get_session)):
    if _page_user(request, db) is not None:
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request, "login.html")


@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request, db: Session = Depends(get_session)):
    if db.query(User).count() == 0:
        return RedirectResponse(url="/setup", status_code=302)
    if _page_user(request, db) is not None:
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request, "register.html")


@app.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request, db: Session = Depends(get_session)):
    if db.query(User).count() > 0:
        return RedirectResponse(url="/login", status_code=302)
    return templates.TemplateResponse(request, "setup.html")


@app.get("/", response_class=HTMLResponse)
def index(request: Request, db: Session = Depends(get_session)):
    user = _page_user(request, db)
    if user is None:
        return _auth_redirect(db)
    return templates.TemplateResponse(request, "index.html", {
        "username": user.username,
        "is_manager": user.is_admin or user.can_manage_users,
    })


@app.get("/tasks/{task_id}", response_class=HTMLResponse)
def task_page(request: Request, task_id: int, db: Session = Depends(get_session)):
    user = _page_user(request, db)
    if user is None:
        return _auth_redirect(db)
    task = crud.get_task(db, task_id)
    if task is None:
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request, "task.html", {
        "username": user.username, "task_id": task_id,
        "is_manager": user.is_admin or user.can_manage_users,
    })


@app.get("/admin", response_class=HTMLResponse)
def admin_page(request: Request, db: Session = Depends(get_session)):
    """Интерфейс админа: пользователи и доп. права (ТЗ §3.6, смена плана 2026-12-13)."""
    user = _page_user(request, db)
    if user is None:
        return _auth_redirect(db)
    if not (user.is_admin or user.can_manage_users):
        return RedirectResponse(url="/", status_code=302)
    return templates.TemplateResponse(request, "admin.html", {
        "username": user.username,
        "is_admin": user.is_admin,
        "is_manager": True,
    })


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=PORT)
