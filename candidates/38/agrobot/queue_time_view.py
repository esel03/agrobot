"""Отображение временных отметок одного задания без пересчёта сроков."""

from collections.abc import Mapping
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


_FIELDS = (
    ('next_check_at', 'Проверить задание'),
    ('checked_at', 'Проверено'),
    ('dial_not_before', 'Набор не ранее'),
)


def _required_text(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError('Ожидается непустая строка')
    return value


def _local_time(value: object, zone: ZoneInfo) -> str:
    if not isinstance(value, datetime):
        raise ValueError('Ожидается отметка времени UTC')
    try:
        if value.utcoffset() != timedelta(0):
            raise ValueError
        return value.astimezone(zone).isoformat()
    except (NotImplementedError, OverflowError, TypeError, ValueError):
        raise ValueError('Некорректная отметка времени UTC') from None


def build_queue_time_view(
    snapshot: Mapping[str, object], *, job_id: str, timezone: str
) -> dict[str, object]:
    """Вернуть план, факт и границу набора из независимых полей снимка."""
    if not isinstance(snapshot, Mapping):
        raise ValueError('Ожидается снимок задания')
    if _required_text(job_id) != _required_text(snapshot.get('job_id')):
        raise ValueError('Задание не совпадает')
    reason = _required_text(snapshot.get('reason'))
    missing = snapshot.get('missing_reasons')
    if not isinstance(missing, dict):
        raise ValueError('Ожидается словарь причин отсутствия отметок')

    _required_text(timezone)
    try:
        zone = ZoneInfo(timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise ValueError('Некорректная часовая зона') from None

    result: dict[str, object] = {'job_id': job_id, 'reason': reason, 'timezone': timezone}
    for key, label in _FIELDS:
        if key not in snapshot:
            raise ValueError('Неполный снимок задания')
        stamp = snapshot[key]
        if stamp is None:
            value = None
            absence = _required_text(missing.get(key))
        else:
            value = _local_time(stamp, zone)
            absence = None
        result[key] = {'label': label, 'value': value, 'reason': absence}
    return result
