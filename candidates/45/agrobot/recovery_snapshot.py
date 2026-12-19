"""Диагностика двух снимков одной остановленной очереди без штатных переходов."""

from dataclasses import dataclass


def _check_ids(*values: str) -> None:
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise ValueError('Identifiers and phone must be nonempty strings')


def _check_version(version: int) -> None:
    if type(version) is not int or version <= 0:
        raise ValueError('Version must be a positive integer')


@dataclass(frozen=True)
class Plan:
    owner_id: str
    phone: str
    campaign_id: str
    contact_id: str
    job_id: str
    plan_version: int

    def __post_init__(self):
        _check_ids(self.owner_id, self.phone, self.campaign_id, self.contact_id, self.job_id)
        _check_version(self.plan_version)

    def _resource(self):
        return self.owner_id, self.campaign_id, self.contact_id

    def _binding(self):
        return (self.phone, self.job_id), self.plan_version


@dataclass(frozen=True)
class Claim:
    owner_id: str
    phone: str
    campaign_id: str
    job_id: str
    claim_version: int
    outcome: str

    def __post_init__(self):
        _check_ids(self.owner_id, self.phone, self.campaign_id, self.job_id)
        _check_version(self.claim_version)
        if not isinstance(self.outcome, str) or self.outcome not in ('confirmed', 'unknown'):
            raise ValueError('Invalid claim outcome')

    def _resource(self):
        return self.owner_id, self.phone

    def _binding(self):
        return (self.campaign_id, self.job_id), self.claim_version


@dataclass(frozen=True)
class Snapshot:
    plans: tuple[Plan, ...]
    claims: tuple[Claim, ...]
    bans: frozenset[tuple[str, str]]

    def __post_init__(self):
        for rows, record in ((self.plans, Plan), (self.claims, Claim)):
            if not isinstance(rows, tuple) or not all(isinstance(r, record) for r in rows):
                raise ValueError(f'Expected a tuple of {record.__name__} records')
        if not isinstance(self.bans, frozenset):
            raise ValueError('Expected a frozenset of bans')
        for pair in self.bans:
            if not isinstance(pair, tuple) or len(pair) != 2:
                raise ValueError('Expected an owner and phone pair')
            _check_ids(*pair)


@dataclass(frozen=True, order=True)
class Finding:
    code: str
    owner_id: str
    phone: str
    campaign_id: str
    job_id: str


def _finding(code: str, row: Plan | Claim) -> Finding:
    return Finding(code, row.owner_id, row.phone, row.campaign_id, row.job_id)


def _groups(rows):
    groups = {}
    for row in rows:
        groups.setdefault(row._resource(), []).append(row)
    return groups


def _compare_rows(before, after, kind, bans):
    left, right = _groups(before), _groups(after)
    for groups in (left, right):
        for rows in groups.values():
            for row in rows:
                if len(rows) > 1:
                    yield _finding('duplicate_' + kind, row)
                if (row.owner_id, row.phone) in bans:
                    yield _finding('banned', row)
                if isinstance(row, Claim) and row.outcome == 'unknown':
                    yield _finding('unknown', row)

    for key in left.keys() - right.keys():
        for row in left[key]:
            yield _finding('missing_' + kind, row)
    for key in right.keys() - left.keys():
        for row in right[key]:
            yield _finding('added_' + kind, row)

    for key in left.keys() & right.keys():
        # Сопоставляем версии вместе с держателями: у дублей версии могут поменяться местами.
        old = {row._binding() for row in left[key]}
        new = {row._binding() for row in right[key]}
        changed = old ^ new
        if not changed:
            continue
        identities = {identity for identity, _ in old} ^ {identity for identity, _ in new}
        versions = {v for _, v in old} ^ {v for _, v in new}
        for row in left[key] + right[key]:
            identity, version = row._binding()
            if identity in identities:
                yield _finding('identity_conflict', row)
            if version in versions or (identity not in identities and (identity, version) in changed):
                yield _finding('version_conflict', row)


def compare_snapshots(before: Snapshot, after: Snapshot) -> tuple[Finding, ...]:
    """Пустой отчёт не означает разрешения на возобновление работы."""
    if not isinstance(before, Snapshot) or not isinstance(after, Snapshot):
        raise ValueError('Expected two snapshots')
    bans = before.bans | after.bans
    findings = {Finding('lost_ban', owner, phone, '', '') for owner, phone in before.bans - after.bans}
    findings.update(_compare_rows(before.plans, after.plans, 'plan', bans))
    findings.update(_compare_rows(before.claims, after.claims, 'claim', bans))
    return tuple(sorted(findings))
