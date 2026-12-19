"""Validate and resolve evidence within a single supplied timeline."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    attempt_id: str
    direction: str
    duration_ms: int


@dataclass(frozen=True)
class Utterance:
    attempt_id: str
    turn_id: str
    revision: int
    direction: str
    start_ms: int
    end_ms: int
    text: str


@dataclass(frozen=True)
class ToolCall:
    attempt_id: str
    tool_call_id: str
    start_ms: int
    end_ms: int
    status: str


@dataclass(frozen=True)
class QuoteRef:
    attempt_id: str
    turn_id: str
    revision: int
    direction: str
    start_ms: int
    end_ms: int


@dataclass(frozen=True)
class ToolRef:
    attempt_id: str
    tool_call_id: str


@dataclass(frozen=True)
class Timeline:
    tracks: tuple[Track, ...]
    utterances: tuple[Utterance, ...]
    tools: tuple[ToolCall, ...]


def _strings(*values: str) -> None:
    if any(not isinstance(value, str) or not value for value in values):
        raise ValueError('Expected nonempty string')


def _numbers(*values: int) -> None:
    if any(type(value) is not int or value < 0 for value in values):
        raise ValueError('Expected nonnegative integer')


def _track_key(record: Track | Utterance | QuoteRef) -> tuple[str, str]:
    _strings(record.attempt_id, record.direction)
    if record.direction not in ('inbound', 'outbound'):
        raise ValueError('Invalid direction')
    return record.attempt_id, record.direction


def _quote_key(record: Utterance | QuoteRef) -> tuple[str, str, int, str]:
    attempt, direction = _track_key(record)
    _strings(record.turn_id)
    _numbers(record.revision, record.start_ms, record.end_ms)
    if record.start_ms >= record.end_ms:
        raise ValueError('Invalid audio interval')
    return attempt, record.turn_id, record.revision, direction


def _tool_key(record: ToolCall | ToolRef) -> tuple[str, str]:
    _strings(record.attempt_id, record.tool_call_id)
    return record.attempt_id, record.tool_call_id


def _index(snapshot: Timeline):
    if not isinstance(snapshot, Timeline) or not all(
        isinstance(items, tuple) for items in (snapshot.tracks, snapshot.utterances, snapshot.tools)
    ):
        raise ValueError('Invalid timeline')

    tracks = {}
    for track in snapshot.tracks:
        if not isinstance(track, Track):
            raise ValueError('Invalid track')
        key = _track_key(track)
        _numbers(track.duration_ms)
        if key in tracks:
            raise ValueError('Duplicate track')
        tracks[key] = track

    utterances = {}
    for line in snapshot.utterances:
        if not isinstance(line, Utterance):
            raise ValueError('Invalid utterance')
        key = _quote_key(line)
        _strings(line.text)
        track = tracks.get((line.attempt_id, line.direction))
        if track is None or line.end_ms > track.duration_ms:
            raise ValueError('Missing or insufficient track')
        if key in utterances:
            raise ValueError('Duplicate utterance')
        utterances[key] = line

    tools = {}
    for call in snapshot.tools:
        if not isinstance(call, ToolCall):
            raise ValueError('Invalid tool call')
        key = _tool_key(call)
        _strings(call.status)
        _numbers(call.start_ms, call.end_ms)
        if call.start_ms > call.end_ms:
            raise ValueError('Invalid tool interval')
        if key in tools:
            raise ValueError('Duplicate tool call')
        tools[key] = call
    return utterances, tools


def validate_timeline(snapshot: Timeline) -> None:
    _index(snapshot)


def resolve_source(snapshot: Timeline, ref: QuoteRef | ToolRef) -> Utterance | ToolCall:
    utterances, tools = _index(snapshot)
    if isinstance(ref, QuoteRef):
        line = utterances.get(_quote_key(ref))
        if line is None:
            raise LookupError('Utterance not found')
        if ref.start_ms < line.start_ms or ref.end_ms > line.end_ms:
            raise ValueError('Quote outside utterance')
        return line
    if isinstance(ref, ToolRef):
        call = tools.get(_tool_key(ref))
        if call is None:
            raise LookupError('Tool call not found')
        return call
    raise ValueError('Invalid reference')
