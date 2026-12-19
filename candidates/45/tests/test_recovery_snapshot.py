"""ROUTE 45: сравнение снимков остановленной очереди, без восстановления."""

import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
from pathlib import Path


class RecoverySnapshotTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.recovery_snapshot import (
                Claim, Finding, Plan, Snapshot, compare_snapshots,
            )
        except ModuleNotFoundError as exc:
            module = Path(__file__).resolve().parents[1] / 'agrobot/recovery_snapshot.py'
            if exc.name == 'agrobot.recovery_snapshot' and not module.exists():
                self.fail('До DEV отсутствует agrobot/recovery_snapshot.py')
            raise
        self.S = Snapshot
        self.F = Finding
        self.compare = compare_snapshots
        self.p = Plan('a', '+70000000001', 'c1', 'k', 'j1', 7)
        self.c = Claim('a', self.p.phone, 'c1', 'j1', 7, 'confirmed')
        self.other = '+70000000002'
        self.ban = frozenset({('a', self.p.phone)})

    def snap(self, *rows, bans=frozenset()):
        return self.S(tuple(r for r in rows if isinstance(r, type(self.p))),
                      tuple(r for r in rows if isinstance(r, type(self.c))), bans)

    def finding(self, code, row):
        return self.F(code, row.owner_id, row.phone, row.campaign_id, row.job_id)

    def test_independent_resources(self):
        # 01 R-137, 03 N-03 N-14
        p, c = self.p, self.c
        rows = (p, replace(p, campaign_id='c2', job_id='j2'),
                replace(p, contact_id='k2', job_id='j3', plan_version=1),
                replace(p, owner_id='b'), c, replace(c, owner_id='b'),
                replace(c, phone=self.other, job_id='j4', claim_version=1))
        for group in ((), (p,), rows):
            with self.subTest(group=group):
                self.assertEqual(self.compare(self.snap(*group), self.snap(*reversed(group))), ())

    def test_duplicates_before_indexing(self):
        # 02 R-137, 03 N-03 N-14: выбор представителя конфликта не задан.
        for code, row, variants in (
            ('duplicate_plan', self.p, (self.p, replace(self.p, job_id='j2'),
                                        replace(self.p, phone=self.other))),
            ('duplicate_claim', self.c, (self.c, replace(self.c, job_id='j2'),
                                         replace(self.c, campaign_id='c2', job_id='j2'))),
        ):
            neighbor = replace(row, owner_id='b')
            single = self.snap(row, neighbor)
            for second in variants:
                for first in (True, False):
                    with self.subTest(code=code, second=second, before=first):
                        reports = []
                        for pair in ((row, second), (second, row)):
                            double = self.snap(*pair, neighbor)
                            args = (double, single) if first else (single, double)
                            result = self.compare(*args)
                            reports.append(result)
                            hits = [f for f in result if f.code == code]
                            self.assertTrue(hits)
                            self.assertTrue(set(hits) <= {self.finding(code, r) for r in pair})
                            self.assertTrue(all(f.owner_id == 'a' for f in result))
                            if row == second:
                                self.assertEqual(result, (self.finding(code, row),))
                        self.assertEqual(*reports)

    def test_version_conflict(self):
        # 04 N-03 N-14 R-137
        for row, field in ((self.p, 'plan_version'), (self.c, 'claim_version')):
            for value in (6, 8):
                with self.subTest(field=field, version=value):
                    changed = replace(row, **{field: value})
                    self.assertEqual(self.compare(self.snap(row), self.snap(changed)),
                                     (self.finding('version_conflict', row),))

    def test_identity_conflict(self):
        # 04: не приписывать смену связей соседнему ресурсу.
        for row, field, value, version in (
            (self.p, 'job_id', 'j2', 'plan_version'),
            (self.p, 'phone', self.other, 'plan_version'),
            (self.c, 'campaign_id', 'c2', 'claim_version'),
            (self.c, 'job_id', 'j2', 'claim_version'),
        ):
            for v in (7, 8):
                changed = replace(row, **{field: value, version: v})
                for left, right in ((row, changed), (changed, row)):
                    with self.subTest(field=field, left=left, right=right):
                        codes = {'identity_conflict'}
                        if v != 7:
                            codes.add('version_conflict')
                        result = self.compare(self.snap(left), self.snap(right))
                        self.assertEqual({f.code for f in result}, codes)
                        self.assertLessEqual(set(result), {self.finding(code, r)
                                                          for code in codes for r in (left, right)})

    def test_missing_and_added(self):
        # 05 R-137 N-03
        neighbor = replace(self.c, owner_id='b')
        for row, kind, changes in (
            (self.p, 'plan', ({}, {'contact_id': 'k2'}, {'campaign_id': 'c2'}, {'owner_id': 'z'})),
            (self.c, 'claim', ({}, {'phone': self.other}, {'owner_id': 'z'})),
        ):
            for change in changes:
                other = replace(row, **change) if change else None
                for left, right in ((row, other), (other, row)):
                    with self.subTest(left=left, right=right):
                        a = self.snap(neighbor, left) if left else self.snap(neighbor)
                        b = self.snap(neighbor, right) if right else self.snap(neighbor)
                        expected = []
                        if right:
                            expected.append(self.finding('added_' + kind, right))
                        if left:
                            expected.append(self.finding('missing_' + kind, left))
                        self.assertEqual(self.compare(a, b), tuple(expected))

    def test_bans(self):
        # 06 N-03 N-14
        p2 = replace(self.p, campaign_id='c2', job_id='j2')
        rows = (self.p, p2, self.c, replace(self.c, owner_id='b'),
                replace(self.p, owner_id='b'), replace(self.c, phone=self.other))
        clear, banned = self.snap(*rows), self.snap(*rows, bans=self.ban)
        hits = (self.finding('banned', self.p), self.finding('banned', p2))
        lost = (self.F('lost_ban', 'a', self.p.phone, '', ''),)
        for a, b, expected in (
            (clear, banned, hits), (banned, clear, hits + lost), (banned, banned, hits),
            (self.snap(bans=self.ban), self.snap(), lost),
            (self.snap(self.c), self.snap(bans=self.ban),
             (hits[0], self.finding('missing_claim', self.c))),
            (self.snap(bans=self.ban), self.snap(self.c),
             (self.finding('added_claim', self.c), hits[0], *lost)),
        ):
            with self.subTest(before=a, after=b):
                self.assertEqual(self.compare(a, b), expected)

    def test_unknown(self):
        # 07 R-137 N-14
        u = replace(self.c, outcome='unknown')
        unknown = self.finding('unknown', u)
        for other in (u, self.c, replace(self.c, claim_version=8)):
            for a, b in ((u, other), (other, u)):
                with self.subTest(before=a, after=b):
                    if other.claim_version == 7:
                        self.assertEqual(self.compare(self.snap(a), self.snap(b)), (unknown,))
                    else:
                        expected = (self.finding('banned', u), unknown,
                                    self.finding('version_conflict', u))
                        self.assertEqual(self.compare(self.snap(a, bans=self.ban),
                                                      self.snap(b, bans=self.ban)), expected)

    def test_repeat_order_and_purity(self):
        # 08 R-137: порядок по всем пяти полям, общий Finding плана и захвата.
        p = self.p
        plans = (p, replace(p, contact_id='x', job_id='j2'),
                 replace(p, campaign_id='c2', job_id='j0'),
                 replace(p, phone=self.other, campaign_id='c0'), replace(p, owner_id='b'))
        claims = (replace(self.c, outcome='unknown'), replace(self.c, owner_id='b'))
        bans = frozenset((r.owner_id, r.phone) for r in plans)
        expected = tuple(self.finding('banned', r) for r in plans) + (self.finding('unknown', self.c),)
        for ps in (plans, plans[::-1]):
            for cs in (claims, claims[::-1]):
                with self.subTest(plans=ps, claims=cs):
                    args = (self.S(ps, cs, bans), self.S(ps[::-1], cs[::-1], bans))
                    original = deepcopy(args)
                    for _ in range(2):
                        self.assertEqual(self.compare(*args), expected)
                        self.assertEqual(args, original)

    def test_immutable_records(self):
        for obj, names in (
            (self.p, 'owner_id phone campaign_id contact_id job_id plan_version'),
            (self.c, 'owner_id phone campaign_id job_id claim_version outcome'),
            (self.snap(), 'plans claims bans'),
            (self.finding('unknown', self.c), 'code owner_id phone campaign_id job_id'),
        ):
            with self.subTest(record=type(obj).__name__):
                self.assertTrue(is_dataclass(obj))
                self.assertEqual([f.name for f in fields(obj)], names.split())
                for field in fields(obj):
                    with self.assertRaises(FrozenInstanceError):
                        setattr(obj, field.name, getattr(obj, field.name))

    def test_invalid_records(self):
        # 08: ValueError допустим при создании или при сравнении.
        for row in (self.p, self.c):
            for field in fields(row):
                bad = ('', None, 1)
                if field.name.endswith('_version'):
                    bad = (0, -1, True, 1.0, '7', None)
                elif field.name == 'outcome':
                    bad = ('', 'pending', 'Confirmed', None, 1)
                for value in bad:
                    for first in (True, False):
                        with self.subTest(row=row, field=field.name, value=value, before=first):
                            good = self.snap(row)
                            with self.assertRaises(ValueError):
                                invalid = self.snap(replace(row, **{field.name: value}))
                                self.compare(invalid, good) if first else self.compare(good, invalid)

    def test_invalid_snapshots(self):
        for name, values in (
            ('plans', ([], None, (self.c,), (None,))),
            ('claims', ([], None, (self.p,), (None,))),
            ('bans', (set(), (), None, frozenset({'ab'}), frozenset({('a',)}),
                      frozenset({('a', 'b', 'c')}), frozenset({('', self.p.phone)}),
                      frozenset({('a', '')}), frozenset({(1, self.p.phone)}),
                      frozenset({('a', 1)}))),
            ('snapshot', (None, (), {})),
        ):
            for value in values:
                for first in (True, False):
                    with self.subTest(field=name, value=value, before=first):
                        good = self.snap()
                        with self.assertRaises(ValueError):
                            invalid = value if name == 'snapshot' else replace(good, **{name: value})
                            self.compare(invalid, good) if first else self.compare(good, invalid)
