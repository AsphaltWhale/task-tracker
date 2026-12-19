"""Task Tracker — Windows-лаунчер с иконкой в системном трее.

Запускает FastAPI-сервер (uvicorn) в фоновом потоке и показывает иконку в трее.
Правый клик по иконке открывает меню:

  * Task Tracker — сервер: <состояние>   (заголовок, не кликабелен)
  * Открыть в браузере
  * Остановить сервер / Запустить сервер
  * Перезапустить сервер
  * Выход — остановить сервер и закрыть лаунчер

Порт по умолчанию 8010 (8000 может быть занят другим сервисом).
По умолчанию сервер слушает 0.0.0.0 — доступен и из локальной сети
(http://<IP-машины>:8010). Настройки — файл ``tasktracker.ini`` рядом с exe:

    [server]
    host = 0.0.0.0          ; 127.0.0.1 — только с этой машины
    port = 8010
    open_browser = 1        ; 0 — не открывать браузер при старте

Переменные окружения (имеют приоритет над ini):
    TASKTRACKER_PORT, TASKTRACKER_HOST, TASKTRACKER_DATA_DIR, TASKTRACKER_NO_BROWSER=1

Данные (SQLite, ключ JWT) при упакованном запуске хранятся в
``%LOCALAPPDATA%\\TaskTracker\\data``, логи — в ``%LOCALAPPDATA%\\TaskTracker\\logs``.
"""
from __future__ import annotations

import configparser
import ctypes
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

APP_TITLE = "Task Tracker"
INSTANCE_MUTEX = "Local\\TaskTracker.SingleInstance"
HEALTH_TIMEOUT = 30.0

log = logging.getLogger("launcher")


# ---------------------------------------------------------------- paths/config

def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _bundle_dir() -> Path:
    """Каталог, где лежат упакованные данные (templates/static/ico)."""
    if _frozen():
        return Path(getattr(sys, "_MEIPASS", str(Path(sys.executable).resolve().parent)))
    return Path(__file__).resolve().parent


def _install_dir() -> Path:
    return Path(sys.executable).resolve().parent if _frozen() else Path(__file__).resolve().parent


def _runtime_base() -> Path:
    """Базовый каталог для данных и логов."""
    if _frozen():
        local = os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))
        return Path(local) / "TaskTracker"
    return Path(__file__).resolve().parent.parent  # корень репозитория (dev-запуск)


def data_dir(base: Path) -> Path:
    env = os.environ.get("TASKTRACKER_DATA_DIR")
    if env:
        return Path(env)
    if _frozen():
        return base / "data"
    return Path(__file__).resolve().parent.parent / "data"


def load_config() -> dict:
    cfg = {"host": "0.0.0.0", "port": 8010, "open_browser": True}
    ini = _install_dir() / "tasktracker.ini"
    if ini.is_file():
        cp = configparser.ConfigParser()
        try:
            cp.read(ini, encoding="utf-8")
            if cp.has_option("server", "host"):
                cfg["host"] = cp.get("server", "host")
            if cp.has_option("server", "port"):
                cfg["port"] = cp.getint("server", "port")
            if cp.has_option("server", "open_browser"):
                cfg["open_browser"] = cp.getboolean("server", "open_browser")
        except Exception:
            log.warning("Не удалось прочитать tasktracker.ini", exc_info=True)
    if os.environ.get("TASKTRACKER_HOST"):
        cfg["host"] = os.environ["TASKTRACKER_HOST"]
    if os.environ.get("TASKTRACKER_PORT"):
        try:
            cfg["port"] = int(os.environ["TASKTRACKER_PORT"])
        except ValueError:
            log.warning("TASKTRACKER_PORT не число: %s", os.environ["TASKTRACKER_PORT"])
    if os.environ.get("TASKTRACKER_NO_BROWSER", "").strip().lower() in ("1", "true", "yes", "on"):
        cfg["open_browser"] = False
    return cfg


# ------------------------------------------------------------------ logging

LOG_PATH: Path | None = None


def setup_logging(base: Path) -> None:
    global LOG_PATH
    log_dir = base / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    LOG_PATH = log_dir / "launcher.log"
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    fh = logging.handlers.RotatingFileHandler(
        LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    fh.setFormatter(fmt)
    root.addHandler(fh)
    # uvicorn пишет в лог-файл, а не в никуда
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        lg = logging.getLogger(name)
        lg.handlers.clear()
        lg.propagate = True


# ------------------------------------------------------------ error handling

def _message_box(text: str, title: str = APP_TITLE) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
    except Exception:
        pass


_shown_fatal = False


def fatal(message: str, exc: BaseException | None = None) -> None:
    global _shown_fatal
    if exc is not None:
        log.error("Фатальная ошибка", exc_info=exc)
    else:
        log.error("Фатальная ошибка: %s", message)
    if not _shown_fatal:
        _shown_fatal = True
        hint = f"\n\nПодробности — в журнале:\n{LOG_PATH}" if LOG_PATH else ""
        _message_box(f"{APP_TITLE}: {message}{hint}")


def install_error_hooks() -> None:
    def _hook(exc_type, exc_value, exc_tb):
        fatal("внутренняя ошибка (см. лог)", (exc_type, exc_value, exc_tb))

    sys.excepthook = _hook
    threading.excepthook = lambda a: _hook(a.exc_type, a.exc_value, a.exc_traceback)


# ----------------------------------------------------------- single instance

def ensure_single_instance() -> bool:
    """True — это первый экземпляр. Mutex держим, пока жив процесс."""
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    handle = k32.CreateMutexW(None, False, INSTANCE_MUTEX)
    if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        return False
    globals()["_mutex_handle"] = handle
    return True


# ---------------------------------------------------------------------- server

def _client_host(host: str) -> str:
    """Адрес для подключения с этой же машины: 0.0.0.0 — не адрес, а флаг
    «слушать все интерфейсы»; для health-проверки и браузера берём loopback."""
    return "127.0.0.1" if host in ("0.0.0.0", "::", "*") else host


def _health_ok(host: str, port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=0.5) as resp:
            return resp.status == 200
    except Exception:
        return False


class ServerThread:
    """Обёртка над uvicorn.Server, работающим в отдельном потоке."""

    def __init__(self):
        self._t = threading.Thread(target=self._run, daemon=True, name="tt-server")
        self.server = None
        self.error: BaseException | None = None
        self._done = threading.Event()
        self._host = ""
        self._port = 0

    def _run(self) -> None:
        try:
            import uvicorn
            from app.main import app  # noqa: PLC0415  (ленивый импорт: env уже выставлен)

            config = uvicorn.Config(
                app,
                host=self._host,
                port=self._port,
                log_level="info",
                log_config=None,
                access_log=False,
            )
            self.server = uvicorn.Server(config)
            self.server.run()
        except BaseException as exc:  # noqa: BLE001
            self.error = exc
        finally:
            self._done.set()

    def start(self, host: str, port: int) -> None:
        self._host, self._port = host, port
        self._t.start()

    @property
    def alive(self) -> bool:
        return self._t.is_alive() and self.error is None and not self._done.is_set()

    def wait_ready(self, timeout: float = HEALTH_TIMEOUT) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.error is not None:
                return False
            if _health_ok(_client_host(self._host), self._port):
                return True
            if self._done.is_set():
                return False  # поток умер без ошибки — сервер не поднялся
            time.sleep(0.25)
        return False

    def stop(self, timeout: float = 10.0) -> None:
        if self.server is not None:
            self.server.should_exit = True
        self._t.join(timeout)
        if self._t.is_alive() and self.server is not None:
            log.warning("Сервер не остановился за %.0f с", timeout)


# ------------------------------------------------------------------ tray app

STATE_LABELS = {
    "stopped": "Сервер: остановлен",
    "starting": "Сервер: запускается…",
    "running": "Сервер: запущен",
    "stopping": "Сервер: останавливается…",
    "error": "Сервер: ошибка",
}


def _icon_path(name: str = "tasktracker.ico") -> str:
    return str(_bundle_dir() / name)


def _load_icon(name: str = "tasktracker.ico"):
    """pystray принимает только PIL Image, не путь к файлу."""
    from PIL import Image

    return Image.open(_icon_path(name))


def set_state(app: "TrayApp", state: str) -> None:
    app.state = state
    app._refresh()


class TrayApp:
    def __init__(self, cfg: dict, base: Path, data: Path):
        self.cfg = cfg
        self.base = base
        self.data = data
        self.thread: ServerThread | None = None
        self.state = "stopped"
        self.icon = None

    @property
    def url(self) -> str:
        return f"http://{_client_host(self.cfg['host'])}:{self.cfg['port']}"

    # -- состояние / меню

    def _refresh(self) -> None:
        if self.icon is None:
            return
        try:
            name = (
                "tasktracker-off.ico"
                if self.state in ("stopped", "error")
                else "tasktracker.ico"
            )
            self.icon.icon = _load_icon(name)
            self.icon.title = f"{APP_TITLE} — {STATE_LABELS.get(self.state, self.state)}"
            self.icon.menu = self._build_menu()
            self.icon.update_menu()
        except Exception:
            log.warning("Не удалось обновить трей-иконку", exc_info=True)

    def _build_menu(self):
        import pystray

        running = self.state in ("running", "starting")
        header = pystray.MenuItem(STATE_LABELS.get(self.state, self.state), None, enabled=False)
        menu_items = [
            header,
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Открыть в браузере", self._on_open,
                             enabled=self.state == "running"),
            pystray.MenuItem(
                "Остановить сервер" if running else "Запустить сервер",
                self._on_toggle,
                enabled=self.state not in ("stopping",),
            ),
            pystray.MenuItem("Перезапустить сервер", self._on_restart,
                             enabled=self.state not in ("starting", "stopping")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Выход", self._on_exit),
        ]
        return pystray.Menu(*menu_items)

    def _notify(self, text: str) -> None:
        try:
            if self.icon is not None:
                self.icon.notify(text, APP_TITLE)
        except Exception:
            log.debug("notify не сработал", exc_info=True)

    # -- действия

    def _on_open(self, icon, item) -> None:
        webbrowser.open(self.url)

    def _on_toggle(self, icon, item) -> None:
        if self.state in ("running", "starting"):
            self.stop_server()
        else:
            self.start_server()

    def _on_restart(self, icon, item) -> None:
        threading.Thread(target=self._restart, daemon=True).start()

    def _on_exit(self, icon, item) -> None:
        self.stop_server()
        icon.stop()

    def _restart(self) -> None:
        self.stop_server()
        time.sleep(0.3)
        self.start_server()

    def start_server(self) -> None:
        if self.thread is not None and self.thread.alive:
            if self.state in ("running", "starting"):
                return  # сервер уже работает
            # поток жив, но сервер не отвечает (состояние error/stopped):
            # гасим старый поток, иначе пункт меню «Запустить сервер» бездействовал бы
            self.thread.stop(timeout=5)
            time.sleep(0.3)
        host, port = self.cfg["host"], self.cfg["port"]
        # быстрая проверка, не занят ли порт
        probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            probe.bind((host, port))
            port_free = True
        except OSError:
            port_free = False
        finally:
            probe.close()
        if not port_free:
            set_state(self, "error")
            self._notify(
                f"Порт {port} занят другой программой. "
                "Укажите другой порт в tasktracker.ini и перезапустите."
            )
            return
        self.thread = ServerThread()
        self.thread.start(host, port)
        set_state(self, "starting")
        threading.Thread(target=self._watch, daemon=True).start()

    def _mark_running(self) -> None:
        """Перевести состояние в «running» и открыть браузер (если включено)."""
        set_state(self, "running")
        if self.cfg["open_browser"]:
            time.sleep(0.4)  # даём uvicorn завершить старт
            webbrowser.open(self.url)

    def _watch(self) -> None:
        thread = self.thread
        assert thread is not None
        host, port = _client_host(thread._host), thread._port
        if thread.wait_ready(timeout=HEALTH_TIMEOUT):
            self._mark_running()
        elif thread.error is not None:
            set_state(self, "error")
            self._notify(f"Сервер не запустился: {thread.error}")
            return
        else:
            # wait_ready истёк, но поток жив — сервер может стартовать медленно
            # (антивирус, медленный диск). Не сдаёмся: ждём ещё окно и поднимаем
            # состояние в «running», как только health-check зелёет.
            set_state(self, "starting")
            deadline = time.monotonic() + HEALTH_TIMEOUT
            while thread.alive and time.monotonic() < deadline:
                if _health_ok(host, port):
                    self._mark_running()
                    break
                time.sleep(0.5)
            else:
                if thread.alive:
                    set_state(self, "error")
                    self._notify("Сервер не ответил на health-check — см. журнал launcher.log")
                else:
                    set_state(self, "stopped")
                    self._notify("Сервер не смог запуститься — см. журнал launcher.log")
                return
        # сервер запущен — наблюдаем за живостью, пока он не остановится
        while thread.alive:
            time.sleep(0.5)
        if self.state == "running":
            set_state(self, "stopped")
            self._notify("Сервер неожиданно остановился")

    def stop_server(self) -> None:
        if self.thread is None or not self.thread.alive:
            if self.state != "error":
                set_state(self, "stopped")
            return
        set_state(self, "stopping")
        threading.Thread(target=self._do_stop, daemon=True).start()

    def _do_stop(self) -> None:
        thread = self.thread
        if thread is None:
            return
        thread.stop(timeout=10)
        if self.state == "stopping":
            set_state(self, "stopped")


# --------------------------------------------------------------------- main

def main() -> int:
    if sys.platform != "win32":
        print("Лаунчер рассчитан на Windows.", file=sys.stderr)
        return 1
    # в windowed-режиме PyInstaller stdout/stderr могут быть None
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")  # noqa: SIM115

    cfg = load_config()
    base = _runtime_base()
    data = data_dir(base)

    if not ensure_single_instance():
        _message_box(
            "Task Tracker уже запущен.\n\nЗначок программы — в системном трее "
            "(нажмите стрелку «Show hidden icons» на панели задач)."
        )
        return 0

    setup_logging(base)
    install_error_hooks()
    log.info("=== Task Tracker launcher start (frozen=%s) ===", _frozen())
    log.info("Каталог данных: %s", data)
    log.info(
        "Сервер слушает %s:%s; адрес с этой машины: %s",
        cfg["host"],
        cfg["port"],
        f"http://{_client_host(cfg['host'])}:{cfg['port']}",
    )

    data.mkdir(parents=True, exist_ok=True)
    os.environ["DATA_DIR"] = str(data)
    os.environ.setdefault("PORT", str(cfg["port"]))

    tray = TrayApp(cfg, base, data)
    tray.start_server()

    try:
        import pystray

        icon = pystray.Icon(
            "task-tracker",
            icon=_load_icon(),
            title=f"{APP_TITLE} — {STATE_LABELS['starting']}",
            menu=tray._build_menu(),
        )
        tray.icon = icon
        tray._refresh()
        icon.run()
        log.info("Трей-лаунчер остановлен")
    except ImportError:
        log.warning("pystray недоступен — работаю без иконки в трее")
        while tray.thread is not None and tray.thread.alive:
            time.sleep(1)
    except Exception as exc:
        fatal("не удалось запустить иконку в трее", exc)
        # headless-режим: сервер продолжает работать, процесс живёт, пока жив сервер
        while tray.thread is not None and tray.thread.alive:
            time.sleep(1)
    finally:
        tray.stop_server()
    return 0


if __name__ == "__main__":
    sys.exit(main())