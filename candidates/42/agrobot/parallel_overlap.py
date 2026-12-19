"""M-44: проверка разметки речи на общей целочисленной шкале времени."""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Session:
    session_id: str
    answered: int
    ended: int


@dataclass(frozen=True)
class Segment:
    session_id: str
    start: int
    end: int
    kind: str


@dataclass(frozen=True)
class OverlapResult:
    window: tuple[int, int] | None
    speaking: frozenset[str]
    passed: bool


def _validate_interval(session_id: str, start: int, end: int) -> None:
    if not isinstance(session_id, str) or not session_id:
        raise ValueError('session_id must be a non-empty string')
    if type(start) is not int or type(end) is not int or start >= end:
        raise ValueError('expected integer ticks with start < end')


def check_overlap(
    first: Session, second: Session, segments: Iterable[Segment],
) -> OverlapResult:
    """Проверить наличие речи каждой сессии в общем полуоткрытом окне."""
    for session in (first, second):
        if not isinstance(session, Session):
            raise ValueError('expected a Session')
        _validate_interval(session.session_id, session.answered, session.ended)
    if first.session_id == second.session_id:
        raise ValueError('session IDs must differ')

    lower = max(first.answered, second.answered)
    upper = min(first.ended, second.ended)
    window = (lower, upper) if lower < upper else None
    targets = {first.session_id, second.session_id}
    speaking = set()

    try:
        stream = iter(segments)
    except TypeError as exc:
        raise ValueError('expected an iterable of segments') from exc

    # Проверяем весь поток, даже если окна нет или оба голоса уже найдены.
    for segment in stream:
        if not isinstance(segment, Segment):
            raise ValueError('expected a Segment')
        _validate_interval(segment.session_id, segment.start, segment.end)
        if not isinstance(segment.kind, str) or segment.kind not in (
            'speech', 'ringing', 'silence', 'noise',
        ):
            raise ValueError('unknown segment kind')
        if (
            segment.kind == 'speech'
            and segment.session_id in targets
            and max(segment.start, lower) < min(segment.end, upper)
        ):
            speaking.add(segment.session_id)

    return OverlapResult(window, frozenset(speaking), speaking == targets)
