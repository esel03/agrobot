"""Reconcile acceptance evidence independently for each exact variant."""

from collections.abc import Iterable
from dataclasses import dataclass

_Key = tuple[str, str, str]
_Keys = tuple[_Key, ...]


@dataclass(frozen=True)
class Expectation:
    requirement: str
    probe: str
    variant: str
    live_required: bool


@dataclass(frozen=True)
class Evidence:
    requirement: str
    probe: str
    variant: str
    revision: str
    mode: str
    outcome: str
    proof_id: str


@dataclass(frozen=True)
class CoverageReport:
    covered: _Keys
    missing: _Keys
    wrong_revision: _Keys
    conflicts: _Keys
    simulated: _Keys
    unsuccessful: _Keys
    unexpected: _Keys


def _identifier(value: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError('Expected a non-empty string identifier')
    return value


def _key(record: Expectation | Evidence) -> _Key:
    return (_identifier(record.requirement), _identifier(record.probe),
            _identifier(record.variant))


def reconcile_coverage(
    revision: str, expected: Iterable[Expectation], evidence: Iterable[Evidence],
) -> CoverageReport:
    """Validate all records, then assess only expected proofs of this revision."""
    _identifier(revision)
    try:
        expected = iter(expected)
        evidence = iter(evidence)
    except TypeError as exc:
        raise ValueError('Expected iterable inputs') from exc

    live_required: dict[_Key, bool] = {}
    for item in expected:
        if not isinstance(item, Expectation) or not isinstance(item.live_required, bool):
            raise ValueError('Expected an Expectation with a boolean live_required')
        key = _key(item)
        if key in live_required and live_required[key] != item.live_required:
            raise ValueError(f'Contradictory expectations for {key}')
        live_required[key] = item.live_required

    current: dict[_Key, set[Evidence]] = {}
    unexpected: set[_Key] = set()
    wrong_revision: set[_Key] = set()
    for proof in evidence:
        if not isinstance(proof, Evidence):
            raise ValueError('Expected an Evidence record')
        key = _key(proof)
        _identifier(proof.revision)
        _identifier(proof.proof_id)
        if _identifier(proof.mode) not in ('live', 'simulated'):
            raise ValueError('Invalid evidence mode')
        if _identifier(proof.outcome) not in ('passed', 'failed', 'blocked'):
            raise ValueError('Invalid evidence outcome')
        if key not in live_required:
            unexpected.add(key)
        elif proof.revision != revision:
            wrong_revision.add(key)
        else:
            current.setdefault(key, set()).add(proof)

    covered, conflicts, simulated, unsuccessful = [], [], [], []
    for key in sorted(current):
        proofs = current[key]
        outcomes = {p.outcome for p in proofs}
        modes = {p.mode for p in proofs}
        proof_ids = {p.proof_id for p in proofs}
        if live_required[key] and 'simulated' in modes:
            simulated.append(key)
        if outcomes - {'passed'}:
            unsuccessful.append(key)
        # After exact deduplication a repeated ID means different records.
        if len(proof_ids) != len(proofs) or len(outcomes) > 1:
            conflicts.append(key)
        elif 'passed' in outcomes and (not live_required[key] or 'live' in modes):
            covered.append(key)

    return CoverageReport(
        covered=tuple(covered),
        missing=tuple(sorted(live_required.keys() - current.keys())),
        wrong_revision=tuple(sorted(wrong_revision)),
        conflicts=tuple(conflicts),
        simulated=tuple(simulated),
        unsuccessful=tuple(unsuccessful),
        unexpected=tuple(sorted(unexpected)),
    )
