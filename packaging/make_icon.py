"""Генерация иконок tasktracker.ico / tasktracker-off.ico для Task Tracker.

Запуск:  python packaging/make_icon.py
Требует Pillow (только для сборки, в бандл не попадает).
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
ICO_SIZES = [16, 20, 24, 32, 48, 64, 128, 256]
OUT_DIR = Path(__file__).resolve().parent


def make_icon(base: tuple[int, int, int], check: tuple[int, int, int] = (255, 255, 255)) -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    radius = int(SIZE * 0.22)
    d.rounded_rectangle([0, 0, SIZE - 1, SIZE - 1], radius=radius, fill=base + (255,))
    w = int(SIZE * 0.13)
    pts = [
        (int(SIZE * 0.26), int(SIZE * 0.52)),
        (int(SIZE * 0.44), int(SIZE * 0.70)),
        (int(SIZE * 0.76), int(SIZE * 0.32)),
    ]
    d.line(pts, fill=check + (255,), width=w, joint="curve")
    for px, py in (pts[0], pts[-1]):
        d.ellipse([px - w // 2, py - w // 2, px + w // 2, py + w // 2], fill=check + (255,))
    return img


def save(img: Image.Image, name: str) -> Path:
    path = OUT_DIR / name
    img.save(path, format="ICO", sizes=[(s, s) for s in ICO_SIZES])
    print(f"written {path}")
    return path


if __name__ == "__main__":
    save(make_icon((37, 99, 235)), "tasktracker.ico")        # синий — сервер запущен
    save(make_icon((107, 114, 128)), "tasktracker-off.ico")  # серый — остановлен