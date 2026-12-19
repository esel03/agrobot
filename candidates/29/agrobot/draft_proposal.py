"""Classify a background suggestion without changing the draft."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Address:
    request_id: str
    attempt_id: str
    session_id: str
    turn_id: str
    revision: int
    lot_id: str
    field: str
    draft_version: int

    def __post_init__(self) -> None:
        identifiers = (self.request_id, self.attempt_id, self.session_id,
                       self.turn_id, self.lot_id, self.field)
        if any(type(item) is not str or not item for item in identifiers):
            raise ValueError('Address identifiers and field must be nonempty strings')
        for number in (self.revision, self.draft_version):
            if type(number) is not int or number < 0:
                raise ValueError('Revision and draft version must be nonnegative integers')


@dataclass(frozen=True)
class Request:
    address: Address
    fragment: str
    value_type: type[str] | type[int] | type[bool]

    def __post_init__(self) -> None:
        if type(self.fragment) is not str or self.value_type not in (str, int, bool):
            raise ValueError('Expected a text fragment and value type str, int or bool')


@dataclass(frozen=True)
class Proposal:
    address: Address
    value: str | int | bool
    source_start: int
    source_end: int
    quote: str

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Proposal):
            return NotImplemented
        # A seen entry with True must not suppress 1 (likewise for offsets).
        return (
            self.address == other.address
            and type(self.value) is type(other.value) and self.value == other.value
            and type(self.source_start) is type(other.source_start)
            and self.source_start == other.source_start
            and type(self.source_end) is type(other.source_end)
            and self.source_end == other.source_end
            and self.quote == other.quote
        )


@dataclass(frozen=True)
class Snapshot:
    address: Address
    current_value: str | int | bool | None
    confirmed: bool
    ended: bool
    seen: frozenset[Proposal]

    def __post_init__(self) -> None:
        if not isinstance(self.seen, frozenset):
            raise TypeError('Expected a frozenset of processed proposals')


def classify_proposal(request: Request, proposal: Proposal, snapshot: Snapshot) -> str:
    original = request.address
    current = snapshot.address
    if (
        proposal.address != original
        or current.attempt_id != original.attempt_id
        or current.session_id != original.session_id
        or current.lot_id != original.lot_id
        or current.field != original.field
    ):
        return 'foreign'

    start, end = proposal.source_start, proposal.source_end
    if (
        type(proposal.value) is not request.value_type
        or type(start) is not int
        or type(end) is not int
        or not 0 <= start < end <= len(request.fragment)
        or type(proposal.quote) is not str
        or proposal.quote != request.fragment[start:end]
    ):
        return 'invalid'

    if proposal in snapshot.seen:
        return 'duplicate'
    if snapshot.ended:
        return 'ended'
    if current != original:
        return 'stale'
    if snapshot.confirmed and (
        type(snapshot.current_value) is not type(proposal.value)
        or snapshot.current_value != proposal.value
    ):
        return 'conflict'
    return 'eligible'
