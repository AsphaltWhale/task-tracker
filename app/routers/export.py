"""Экспорт/импорт JSON и CSV (ТЗ §3.3, §6): GET /api/v1/export?format=…, POST /api/v1/import."""
from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.orm import Session

from .. import export_import
from ..auth import get_current_user
from ..db import get_session
from ..models import User

router = APIRouter(prefix="/api/v1", tags=["export"])

# Защита от случайных/чужих больших файлов: импорт читаем в память целиком
MAX_IMPORT_BYTES = 50 * 1024 * 1024
_CHUNK = 1024 * 1024


async def _read_limited(file: UploadFile) -> bytes:
    chunks: list[bytes] = []
    total = 0
    while chunk := await file.read(_CHUNK):
        total += len(chunk)
        if total > MAX_IMPORT_BYTES:
            raise HTTPException(status_code=413,
                                detail=f"Файл больше {MAX_IMPORT_BYTES // (1024 * 1024)} МБ")
        chunks.append(chunk)
    return b"".join(chunks)


@router.get("/export")
def export(format: str = Query("json", pattern="^(json|csv)$"),
           user: User = Depends(get_current_user),
           db: Session = Depends(get_session)):
    if format == "json":
        content = export_import.export_json(db)
        return Response(content=content, media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="tasks.json"'})
    content = export_import.export_csv(db)
    return PlainTextResponse(content, media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="tasks.csv"'})


@router.post("/import")
async def import_data(format: str = Query("json", pattern="^(json|csv)$"),
                      file: UploadFile = File(...),
                      user: User = Depends(get_current_user),
                      db: Session = Depends(get_session)):
    try:
        content = (await _read_limited(file)).decode("utf-8-sig")
        report = export_import.import_data(db, content=content, fmt=format, fallback_author=user)
    except UnicodeDecodeError:
        raise HTTPException(status_code=400, detail="Ошибка импорта: файл не в кодировке UTF-8")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Ошибка импорта: {e}")
    return report
