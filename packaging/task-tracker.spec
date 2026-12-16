# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec: Task Tracker (сервер + трей-иконка), onedir, windowed.

Сборка из корня репозитория:
    .venv-build/Scripts/pyinstaller.exe packaging/task-tracker.spec --noconfirm
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
sys.path.insert(0, ROOT)

from PyInstaller.utils.hooks import collect_submodules  # noqa: E402

APP = "app"

app_submodules = collect_submodules(APP)

hiddenimports = [
    *app_submodules,
    # uvicorn динамически подгружает эти модули
    "uvicorn.lifespan.on",
    "uvicorn.lifespan.off",
    "uvicorn.loops.asyncio",
    "uvicorn.protocols.http.h11_impl",
    # passlib динамически импортирует обработчик bcrypt
    "passlib.handlers.bcrypt",
    "bcrypt",
]

a = Analysis(
    [os.path.join(SPECPATH, "launcher.py")],
    pathex=[ROOT],
    binaries=[],
    datas=[
        (os.path.join(ROOT, "app", "templates"), "app/templates"),
        (os.path.join(ROOT, "app", "static"), "app/static"),
        (os.path.join(SPECPATH, "tasktracker.ico"), "."),
        (os.path.join(SPECPATH, "tasktracker-off.ico"), "."),
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas", "PyQt5", "PySide6"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="TaskTracker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,  # windowed: без консоли
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(SPECPATH, "tasktracker.ico"),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="TaskTracker",
)