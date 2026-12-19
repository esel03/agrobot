"""Идентификатор описи исходников и срок конкурсной поставки."""

import json
from collections.abc import Iterable
from datetime import datetime, timedelta
from hashlib import sha256
from string import hexdigits


def build_identity(entries: Iterable[tuple[str, str]]) -> str:
    """Вычислить SHA-256 канонической описи без изменения входа."""
    try:
        records = iter(entries)
    except TypeError as exc:
        raise ValueError('Ожидается опись исходников') from exc

    manifest = {}
    for entry in records:
        if not isinstance(entry, tuple) or len(entry) != 2:
            raise ValueError('Ожидается пара пути и SHA-256')
        path, digest = entry
        if (
            not isinstance(path, str)
            or '\\' in path
            or '\x00' in path
            or any(part in ('', '.', '..') for part in path.split('/'))
        ):
            raise ValueError('Недопустимый относительный путь')
        if path in manifest:
            raise ValueError('Повтор пути в описи')
        if (
            not isinstance(digest, str)
            or len(digest) != 64
            or any(char not in hexdigits for char in digest)
        ):
            raise ValueError('Неверный SHA-256')
        manifest[path] = digest.lower()

    if not manifest:
        raise ValueError('Пустая опись')
    canonical = json.dumps(sorted(manifest.items()), ensure_ascii=False, separators=(',', ':'))
    return sha256(canonical.encode('utf-8')).hexdigest()


def delivery_window(started_at: datetime | None, submitted_at: datetime | None) -> str:
    """Оценить интервал между переданными метками в UTC."""
    if started_at is None or submitted_at is None:
        return 'missing'
    if not isinstance(started_at, datetime) or not isinstance(submitted_at, datetime):
        return 'invalid'
    try:
        start_offset = started_at.utcoffset()
        end_offset = submitted_at.utcoffset()
    except (TypeError, ValueError, OverflowError, NotImplementedError):
        return 'invalid'
    if start_offset is None or end_offset is None:
        return 'invalid'

    # Учитываем смену смещения даже при общем объекте tzinfo.
    local_delta = submitted_at.replace(tzinfo=None) - started_at.replace(tzinfo=None)
    elapsed = local_delta - (end_offset - start_offset)
    if elapsed < timedelta(0):
        return 'invalid'
    return 'within' if elapsed <= timedelta(hours=72) else 'late'
