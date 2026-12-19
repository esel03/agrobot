"""AC-MP-18: independent analysis of preselected latency measurements."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Measurement:
    ms: int
    error_ms: int = 0

    def __post_init__(self) -> None:
        for value in (self.ms, self.error_ms):
            if type(value) is not int or value < 0:
                raise ValueError('Ожидается целое неотрицательное число миллисекунд')


@dataclass(frozen=True)
class Reply:
    id: str
    latency: Measurement | None
    missed: bool = False


@dataclass(frozen=True)
class Interruption:
    id: str
    stops: Mapping[str, Measurement | None]
    clears: Mapping[str, Measurement | None]
    tail: Measurement | None = None
    missed: bool = False


@dataclass(frozen=True)
class SeriesReport:
    status: str
    n: int
    rank: int | None
    p90_ms: int | None
    target_count: int
    target_percent: float | None
    missed_ids: tuple[str, ...]
    lost_ids: tuple[str, ...]
    max_stop_ms: int | None
    max_clear_ms: int | None
    reasons: tuple[str, ...]


def _validate_value(record: Reply | Interruption, value: Measurement | None) -> None:
    if value is not None:
        if not isinstance(value, Measurement):
            raise ValueError(f'{record.id}: неверный тип замера')
        if record.missed:
            raise ValueError(f'{record.id}: системный пропуск с замером')


def analyze_series(replies: Sequence[Reply], interruptions: Sequence[Interruption]) -> SeriesReport:
    seen = set()
    missed = []
    lost = set()
    violations = []
    gaps = []

    def check_limit(label: str, low_ms: int, high_ms: int, limit_ms: int) -> None:
        if low_ms > limit_ms:
            violations.append(f'{label}: превышено {limit_ms} мс')
        elif high_ms > limit_ms:
            gaps.append(f'{label}: погрешность пересекает порог {limit_ms} мс')

    for records, kind in ((replies, Reply), (interruptions, Interruption)):
        for record in records:
            if not isinstance(record, kind) or not isinstance(record.id, str):
                raise ValueError('Неверная запись серии')
            if record.id in seen:
                raise ValueError(f'Повтор ID: {record.id}')
            seen.add(record.id)
            if not isinstance(record.missed, bool):
                raise ValueError(f'{record.id}: неверный признак пропуска')
            if record.missed:
                missed.append(record.id)
                violations.append(f'{record.id}: системный пропуск')

    if seen and len(interruptions) != 10:
        gaps.append(f'Перебиваний: {len(interruptions)}, требуется 10')

    latencies = []
    for reply in replies:
        _validate_value(reply, reply.latency)
        if reply.latency is not None:
            latencies.append(reply.latency)
        elif not reply.missed:
            lost.add(reply.id)
            gaps.append(f'{reply.id}: нет замера ответа')

    n = len(latencies)
    if seen and n != 30:
        gaps.append(f'Измеренных ответов: {n}, требуется 30')
    target_count = sum(m.ms <= 1500 for m in latencies)
    rank = p90_ms = None
    if n:
        rank = (9 * n + 9) // 10
        # Uncertainty can change which observation occupies the percentile rank.
        p90_ms = sorted(m.ms for m in latencies)[rank - 1]
        low = sorted(m.ms - m.error_ms for m in latencies)[rank - 1]
        high = sorted(m.ms + m.error_ms for m in latencies)[rank - 1]
        check_limit('P90', low, high, 2000)

    stop_times = []
    clear_times = []
    for event in interruptions:
        _validate_value(event, event.tail)
        for label, values, times in (('остановка', event.stops, stop_times),
                                     ('очистка', event.clears, clear_times)):
            if not isinstance(values, Mapping):
                raise ValueError(f'{event.id}: требуется карта замеров')
            if not values and not event.missed:
                lost.add(event.id)
                gaps.append(f'{event.id}: {label} не подтверждена')
            for key, value in values.items():
                if not isinstance(key, str):
                    raise ValueError(f'{event.id}: неверный ID источника')
                _validate_value(event, value)
                source = f'{event.id}: {label} {key}'
                if value is None:
                    if not event.missed:
                        lost.add(event.id)
                        gaps.append(f'{source}: нет замера')
                    continue
                times.append(value.ms)
                check_limit(source, value.ms - value.error_ms, value.ms + value.error_ms, 500)

    if not seen:
        status = 'не запускалось'
    elif violations:
        status = 'нарушение'
    elif gaps:
        status = 'не подтверждено'
    else:
        status = 'пройдено'
    return SeriesReport(
        status=status, n=n, rank=rank, p90_ms=p90_ms,
        target_count=target_count, target_percent=100 * target_count / n if n else None,
        missed_ids=tuple(sorted(missed)), lost_ids=tuple(sorted(lost)),
        max_stop_ms=max(stop_times, default=None), max_clear_ms=max(clear_times, default=None),
        reasons=tuple(sorted(violations) + sorted(gaps)),
    )


def analyze_matrix(
    series: Mapping[tuple[str, str], tuple[Sequence[Reply], Sequence[Interruption]]],
) -> dict[tuple[str, str], SeriesReport]:
    keys = tuple((path, mode) for path in ('Т', 'Л')
                 for mode in ('single', 'same', 'split', 'managers'))
    for key in series:
        if key not in keys:
            raise ValueError(f'Неизвестная ячейка: {key!r}')
    return {key: analyze_series(*series.get(key, ((), ()))) for key in keys}
