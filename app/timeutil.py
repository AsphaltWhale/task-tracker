"""Единая точка «часов» — тесты подменяют эти функции (критерий приёмки 7)."""
import os
from datetime import date, datetime, timedelta, timezone

# Зона сервера: TZ из окружения (Docker: ENV TZ), по умолчанию Asia/Yekaterinburg.
# Читаем при импорте и используем zoneinfo — os.environ["TZ"] в рантайме на
# Windows/Linux не влияет на datetime.now() без tzset(), поэтому прежний
# os.environ.setdefault в main.py был неэффективен.
try:
    from zoneinfo import ZoneInfo
    try:
        _TZ = ZoneInfo(os.environ.get("TZ") or "Asia/Yekaterinburg")
    except Exception:  # нет базы IANA (например, Windows без tzdata)
        _TZ = None
except ImportError:  # pragma: no cover
    _TZ = None

# Запасной вариант без базы IANA: Екатеринбург — UTC+5 (без DST).
_FALLBACK_TZ = timezone(timedelta(hours=5))


def now() -> datetime:
    """Текущее время сервера в зоне TZ; naive (без смещения), без микросекунд."""
    return datetime.now(_TZ or _FALLBACK_TZ).replace(microsecond=0, tzinfo=None)


def now_epoch() -> int:
    """Абсолютное UNIX-время (UTC-epoch) — для JWT-claims и подобных нужд.

    now() возвращает «стеночное» время зоны приложения (для дат и дедлайнов);
    у naive-даты .timestamp() трактует время как СИСТЕМНУЮ локальную зону,
    поэтому на сервере с системной TZ, отличной от зоны приложения,
    now().timestamp() даёт сдвиг (iat уходил в будущее — PyJWT отклонял токены).
    У aware-даты .timestamp() всегда абсолютное время, независимо от системной TZ.
    """
    return int(datetime.now(_TZ or _FALLBACK_TZ).timestamp())


def today() -> date:
    return now().date()
