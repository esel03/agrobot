"""Сверка доказательств одной внешней операции без повторного вызова."""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Intent:
    source: str
    idempotency_key: str
    call_id: str
    tool_call_ids: tuple[str, ...]
    resource: str
    input_fingerprint: str


@dataclass(frozen=True)
class Evidence:
    source: str
    idempotency_key: str
    call_id: str
    tool_call_id: str
    resource: str
    input_fingerprint: str
    status: str
    external_id: str | None
    http_status: int | None = None


@dataclass(frozen=True)
class Decision:
    state: str
    external_id: str | None
    duplicates: int
    rejected: int
    late: bool


def _nonblank(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_intent(intent: Intent) -> set[str]:
    if not isinstance(intent, Intent):
        raise ValueError('Expected Intent')
    fields = (intent.source, intent.idempotency_key, intent.call_id,
              intent.resource, intent.input_fingerprint)
    if not all(map(_nonblank, fields)):
        raise ValueError('Intent identifiers must be nonblank strings')
    ids = intent.tool_call_ids
    if not isinstance(ids, tuple) or not ids or not all(map(_nonblank, ids)):
        raise ValueError('Expected a nonempty tuple of nonblank tool call IDs')
    allowed = set(ids)
    if len(allowed) != len(ids):
        raise ValueError('Duplicate tool call ID')
    return allowed


def reconcile(intent: Intent, evidence: Iterable[Evidence], *, call_ended: bool = False) -> Decision:
    allowed = _validate_intent(intent)
    confirmed: set[str] = set()
    duplicates = rejected = 0
    for row in evidence:
        if (row.source != intent.source
                or row.idempotency_key != intent.idempotency_key
                or row.call_id != intent.call_id
                or not isinstance(row.tool_call_id, str)
                or row.tool_call_id not in allowed
                or row.resource != intent.resource
                or row.input_fingerprint != intent.input_fingerprint):
            rejected += 1
            continue

        code = row.http_status
        if code is not None and not (isinstance(code, int) and 200 <= code < 300):
            continue
        external_id = row.external_id
        if row.status != 'completed' or external_id is None or not _nonblank(external_id):
            continue
        if external_id in confirmed:
            duplicates += 1
        else:
            confirmed.add(external_id)

    if not confirmed:
        return Decision('unknown', None, duplicates, rejected, False)
    if len(confirmed) > 1:
        return Decision('conflict', None, duplicates, rejected, False)
    return Decision('confirmed', next(iter(confirmed)), duplicates, rejected, call_ended)
