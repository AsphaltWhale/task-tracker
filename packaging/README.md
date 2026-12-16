# Сборка Windows-инсталлятора Task Tracker

Требования: Python 3.12+, [NSIS 3](https://nsis.sourceforge.io/) (`makensis` в PATH
или по пути `C:\Program Files (x86)\NSIS\makensis.exe`).

## Сборка

```bash
# 1. Сборочное окружение (из корня репозитория)
uv venv .venv-build --python 3.12
uv pip install --python .venv-build/Scripts/python.exe \
    -e ".[dev]" pyinstaller pystray pillow

# 2. Иконки
.venv-build/Scripts/python.exe packaging/make_icon.py

# 3. EXE (PyInstaller, onedir, windowed)
.venv-build/Scripts/pyinstaller.exe packaging/task-tracker.spec \
    --noconfirm --distpath dist --workpath build

# 4. Инсталлятор (NSIS)
cd packaging && mkdir -p output
"/c/Program Files (x86)/NSIS/makensis.exe" installer.nsi
# результат: packaging/output/TaskTracker-Setup-<версия>.exe
```

Версия задаётся в трёх местах (держать синхронно): `pyproject.toml`,
`app/main.py` (FastAPI `version=`), `packaging/installer.nsi` (`APPVERSION`).

**Важно:** `installer.nsi` должен быть в кодировке **UTF-8 с BOM** — иначе
makensis прочитает его как ANSI и вся кириллица (названия компонентов,
строк интерфейса) в инсталляторе превратится в кракозябры.

## Что входит в инсталлятор

- `dist/TaskTracker/` — программа (трей-лаунчер + сервер в одном exe);
- ярлык на рабочем столе и в «Пуске» (опционально), автозапуск при входе
  (опционально, по умолчанию включён);
- запись в «Программы и компоненты» и деинсталлятор.

Данные пользователя (`%LOCALAPPDATA%\TaskTracker`) при удалении сохраняются.

## Настройки

`tasktracker.ini` рядом с `TaskTracker.exe`:

```ini
[server]
host = 0.0.0.0        ; слушать все интерфейсы (доступ из локальной сети);
                      ; 127.0.0.1 — только с этой машины
port = 8010
open_browser = 1   ; 0 — не открывать браузер при старте
```

Переменные окружения `TASKTRACKER_PORT`, `TASKTRACKER_HOST`,
`TASKTRACKER_DATA_DIR`, `TASKTRACKER_NO_BROWSER=1` имеют приоритет над ini.