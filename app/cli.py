"""CLI-команды администратора: сброс пароля.

Использование:
    docker exec task-tracker python -m app.cli reset-password <username>
"""
import sys

from . import security
from .db import SessionLocal, init_db
from .models import User


def reset_password(username: str) -> int:
    init_db()
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        if not user:
            print(f"Пользователь '{username}' не найден.", file=sys.stderr)
            return 1
        import secrets
        import string
        alphabet = string.ascii_letters + string.digits
        new_password = "".join(secrets.choice(alphabet) for _ in range(12))
        user.password_hash = security.hash_password(new_password)
        # инвалидируем сессии пользователя тем же механизмом, что и API-сброс пароля
        user.token_version = (user.token_version or 0) + 1
        db.commit()
        print(f"Пароль для '{username}' сброшен. Новый пароль: {new_password}")
        print("Сохраните его — повторный показ невозможен.")
        return 0
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) == 2 and argv[0] == "reset-password":
        return reset_password(argv[1])
    print("Использование: python -m app.cli reset-password <username>", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
