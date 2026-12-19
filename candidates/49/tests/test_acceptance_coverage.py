"""M-47: independent evidence for each acceptance variant."""

import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError, fields
from itertools import combinations


A = ('M-47', 'dual', 'manager-A')
B = ('M-47', 'dual', 'manager-B')
REV = 'build-2'


class AcceptanceCoverageTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.acceptance_coverage import (
                CoverageReport, Evidence, Expectation, reconcile_coverage,
            )
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.acceptance_coverage':
                raise
            self.fail('M-47: отсутствует agrobot/acceptance_coverage.py')
        self.report = CoverageReport
        self.evidence = Evidence
        self.expect = Expectation
        self.reconcile = reconcile_coverage

    def proof(self, key=A, proof_id='p1', mode='live', outcome='passed', revision=REV):
        return self.evidence(*key, revision, mode, outcome, proof_id)

    def check(self, expected, records, *, covered=(), missing=(), wrong_revision=(),
              conflicts=(), simulated=(), unsuccessful=(), unexpected=()):
        wanted = self.report(covered, missing, wrong_revision, conflicts,
                             simulated, unsuccessful, unexpected)
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                step = -1 if reverse else 1
                registry = list(expected[::step])
                proofs = list(records[::step])
                before = deepcopy((registry, proofs))
                actual = self.reconcile(REV, registry, proofs)
                self.assertEqual(actual, wanted)
                self.assertEqual((registry, proofs), before)

    def test_public_frozen_records(self):
        cases = (
            (self.expect(*A, True), 'requirement probe variant live_required'),
            (self.proof(), 'requirement probe variant revision mode outcome proof_id'),
            (self.report((), (), (), (), (), (), ()),
             'covered missing wrong_revision conflicts simulated unsuccessful unexpected'),
        )
        for record, names in cases:
            with self.subTest(record=type(record).__name__):
                self.assertEqual([f.name for f in fields(record)], names.split())
                for name in names.split():
                    with self.assertRaises(FrozenInstanceError):
                        setattr(record, name, getattr(record, name))

    def test_live_and_identical_repeats(self):
        for n in (1, 3):
            with self.subTest(count=n):
                self.check([self.expect(*A, True) for _ in range(n)],
                           [self.proof() for _ in range(n)], covered=(A,))

    def test_two_conversations_do_not_prove_two_managers(self):
        registry = [self.expect(*k, True) for k in (B, A)]
        for n in (1, 2):
            with self.subTest(conversations=n):
                self.check(registry, [self.proof(A, str(i)) for i in range(n)],
                           covered=(A,), missing=(B,))
        self.check(registry, [self.proof(B), self.proof(A)], covered=(A, B))
        self.check(registry, [], missing=(A, B))

    def test_each_key_component_is_exact(self):
        for index in range(3):
            with self.subTest(component=index):
                other = list(A)
                other[index] = other[index].swapcase()
                other = tuple(other)
                self.check([self.expect(*A, True)], [self.proof(other)],
                           missing=(A,), unexpected=(other,))

    def test_revision_partition(self):
        registry = [self.expect(*A, True)]
        for outcome in ('passed', 'failed', 'blocked'):
            with self.subTest(outcome=outcome):
                old = self.proof(revision='build-1', outcome=outcome)
                self.check(registry, [old], wrong_revision=(A,), missing=(A,))
                self.check(registry, [old, self.proof()], covered=(A,), wrong_revision=(A,))
        self.check(registry, [self.proof(revision='old', mode='simulated'),
                              self.proof(outcome='failed')],
                   wrong_revision=(A,), unsuccessful=(A,))

    def test_outcome_conflicts(self):
        for left, right in combinations(('passed', 'failed', 'blocked'), 2):
            for second_id in ('p1', 'p2'):
                with self.subTest(left=left, right=right, second_id=second_id):
                    self.check([self.expect(*k, True) for k in (A, B)],
                               [self.proof(outcome=left), self.proof(A, second_id, outcome=right),
                                self.proof(B)], conflicts=(A,), unsuccessful=(A,), covered=(B,))

    def test_mode_and_proof_identity(self):
        for live in (False, True):
            registry = [self.expect(*A, live)]
            diagnostic = (A,) if live else ()
            imitation = self.proof(mode='simulated')
            with self.subTest(live=live, case='simulation only'):
                self.check(registry, [imitation], simulated=diagnostic,
                           covered=() if live else (A,))
            with self.subTest(live=live, case='separate proofs'):
                self.check(registry, [imitation, self.proof(proof_id='p2')],
                           simulated=diagnostic, covered=(A,))
            with self.subTest(live=live, case='reused proof'):
                self.check(registry, [imitation, self.proof()],
                           simulated=diagnostic, conflicts=(A,))

    def test_unsuccessful_and_overlapping_diagnostics(self):
        for outcome in ('failed', 'blocked'):
            for mode in ('live', 'simulated'):
                for add_pass in (False, True):
                    with self.subTest(outcome=outcome, mode=mode, add_pass=add_pass):
                        records = [self.proof(A, 'bad', mode, outcome), self.proof(B)]
                        if add_pass:
                            records.append(self.proof())
                        self.check([self.expect(*k, True) for k in (A, B)], records,
                                   covered=(B,), unsuccessful=(A,),
                                   conflicts=(A,) if add_pass else (),
                                   simulated=(A,) if mode == 'simulated' else ())

    def test_empty_and_unexpected(self):
        self.check([], [])
        self.check([], [self.proof(B), self.proof(A, revision='old'),
                        self.proof(B, mode='simulated', outcome='blocked')], unexpected=(A, B))

    def test_one_shot_inputs_sorted_unique_diagnostics(self):
        registry = (self.expect(*k, True) for k in (B, A, B))
        records = (p for k in (B, A, B) for p in (
            self.proof(k, revision='old'), self.proof(k),
            self.proof(k, 'p2', 'simulated', 'failed')))
        both = (A, B)
        self.assertEqual(self.reconcile(REV, registry, records),
                         self.report((), (), both, both, both, both, ()))

    def test_contradictory_expectations(self):
        for first in (False, True):
            with self.subTest(first=first), self.assertRaises(ValueError):
                self.reconcile(REV, [self.expect(*A, first), self.expect(*A, not first)], [])
        self.check([self.expect(*A, False)], [self.proof(mode='simulated')], covered=(A,))

    def test_invalid_revision(self):
        for value in ('', None, 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.reconcile(value, [], [])

    def test_invalid_record_fields(self):
        invalid = ('', None, 1)
        cases = (
            (self.expect, (*A, True), [invalid] * 3 + [(None, 1, 'false')]),
            (self.evidence, (*B, 'old', 'live', 'passed', 'id'),
             [invalid] * 4 + [invalid + ('LIVE',), invalid + ('pass',), invalid]),
        )
        for constructor, base, errors in cases:
            for i, values in enumerate(errors):
                for value in values:
                    with self.subTest(record=constructor.__name__, field=i, value=value):
                        registry = [self.expect(*A, True)]
                        proofs = [self.proof()]
                        target = registry if constructor is self.expect else proofs
                        with self.assertRaises(ValueError):
                            target.append(constructor(*base[:i], value, *base[i + 1:]))
                            self.reconcile(REV, registry, proofs)
