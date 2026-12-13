"""Pydantic-схемы + валидация бизнес-правил (ТЗ §3.1, §6)."""
import json
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

USERNAME_RE = r"^[a-zA-Z0-9_.-]{3,32}$"


def _username_or_empty(v):
    """ORM-relationship (User) → username; строки и None проходят как есть."""
    if v is None:
        return ""
    if isinstance(v, str):
        return v
    return getattr(v, "username", "")
STATUSES = ("new", "in_progress", "done")
PRIORITIES = ("low", "medium", "high")


def validate_fields(due_date, priority, recurrence):
    """Взаимоисключаемость due_date/priority; повторение требует due_date.

    Бросает ValueError с внятным сообщением (роутер превращает в 422).
    """
    if due_date is not None and priority is not None:
        raise ValueError("Поля due_date и priority взаимоисключающие: задайте либо срок, либо приоритет.")
    if recurrence is not None:
        if due_date is None:
            raise ValueError("Повторяющаяся задача обязана иметь due_date (срок задаёт шаг цикла).")
        if priority is not None:
            raise ValueError("Связка «приоритет + повторение» невозможна.")
        try:
            rule = json.loads(recurrence) if isinstance(recurrence, str) else recurrence
        except (TypeError, ValueError):
            raise ValueError("recurrence должен быть JSON-объектом вида {\"every_days\": N}.")
        if not isinstance(rule, dict) or set(rule.keys()) != {"every_days"}:
            raise ValueError("Правило повторения: ровно одно поле every_days.")
        n = rule.get("every_days")
        if not isinstance(n, int) or isinstance(n, bool) or n < 1:
            raise ValueError("every_days должен быть целым ≥ 1.")


class TaskCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=500)
    description: str | None = None
    due_date: date | None = None
    priority: Literal["low", "medium", "high"] | None = None
    recurrence: dict | str | None = None
    status: Literal["new", "in_progress"] = "new"

    @model_validator(mode="after")
    def _check(self):
        rec = json.dumps(self.recurrence) if isinstance(self.recurrence, dict) else self.recurrence
        validate_fields(self.due_date, self.priority, rec)
        return self


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=500)
    description: str | None = None
    status: Literal["new", "in_progress", "done"] | None = None
    due_date: date | None = None
    priority: Literal["low", "medium", "high"] | None = None
    recurrence: dict | str | None = None
    # None в PATCH означает «очистить поле» для due_date/priority/recurrence
    clear_due_date: bool = False
    clear_priority: bool = False
    clear_recurrence: bool = False


class TaskRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str | None
    status: str
    due_date: date | None
    priority: str | None
    recurrence: str | None
    author: str
    generated_from_task_id: int | None
    archived_at: datetime | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    overdue: bool = False

    @field_validator("author", mode="before")
    @classmethod
    def _author_name(cls, v):
        return _username_or_empty(v)


class TaskDetail(TaskRead):
    comments: list["CommentRead"] = []
    history: list["HistoryRead"] = []


class CommentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1)


class CommentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    text: str
    author: str
    created_at: datetime

    @field_validator("author", mode="before")
    @classmethod
    def _author_name(cls, v):
        return _username_or_empty(v)


class HistoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    field: str
    old_value: str | None
    new_value: str | None
    changed_by: str
    created_at: datetime


class SetupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=32, pattern=USERNAME_RE)
    password: str = Field(min_length=8)


class RegisterRequest(SetupRequest):
    code: str | None = None


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str
    password: str


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    old_password: str
    new_password: str = Field(min_length=8)


class ImportReport(BaseModel):
    created: int = 0
    skipped_duplicates: list[str] = []
    skipped_invalid: list[str] = []
    author_fallback: list[str] = []


class AdminUserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    is_admin: bool = False
    can_manage_users: bool = False
    created_at: datetime


class UserCreateAdmin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=3, max_length=32, pattern=USERNAME_RE)
    password: str = Field(min_length=8)


class UserPatchAdmin(BaseModel):
    model_config = ConfigDict(extra="forbid")
    can_manage_users: bool


class PasswordResetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=8)


TaskDetail.model_rebuild()
