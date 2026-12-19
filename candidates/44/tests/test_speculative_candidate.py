"""ADR-003: приватный кандидат (V-20), поддержка partial (V-24)."""

import unittest
from dataclasses import FrozenInstanceError, astuple, fields, replace


class SpeculativeCandidateTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.speculative_candidate import Hypothesis, State, step
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.speculative_candidate':
                raise
            self.fail('Отсутствует модуль agrobot/speculative_candidate.py')

        self.State = State
        self.step = step
        self.h = Hypothesis(
            meaning='поставка', negated=False, numbers=('20',), units=('т',),
            address='склад А', rights=('чтение',), question='сколько?', generation=7,
        )
        self.empty = State(enabled=True, partial_supported=True)

    def transition(self, state, event, expected, candidate=None, hypothesis=None, **options):
        before = astuple(state)
        incoming = astuple(hypothesis) if hypothesis is not None else None
        target = (state.enabled, state.partial_supported,
                  astuple(candidate) if candidate is not None else None)
        result = self.step(state, event, hypothesis, **options)
        self.assertEqual(astuple(state), before)
        if hypothesis is not None:
            self.assertEqual(astuple(hypothesis), incoming)
        self.assertIsInstance(result, tuple)
        new, status = result
        self.assertEqual(status, expected)
        self.assertIsInstance(new, self.State)
        self.assertEqual(astuple(new), target)
        self.assertEqual(new.candidate, candidate)
        return new

    def test_v20_frozen_public_values(self):
        for obj, names in (
            (self.h, ('meaning', 'negated', 'numbers', 'units', 'address', 'rights',
                      'question', 'generation')),
            (self.empty, ('enabled', 'partial_supported', 'candidate')),
        ):
            with self.subTest(value=type(obj).__name__):
                self.assertEqual(tuple(f.name for f in fields(obj)), names)
                with self.assertRaises(FrozenInstanceError):
                    setattr(obj, names[0], getattr(obj, names[0]))

    def test_v20_v24_disabled_or_finals_only(self):
        self.assertEqual(astuple(self.State()), (False, False, None))
        for state in (self.State(), self.State(True, False), self.State(False, True)):
            with self.subTest(state=state):
                new = self.transition(state, 'partial', 'ignored', hypothesis=self.h, stable=True)
                self.transition(new, 'final', 'ignored', hypothesis=replace(self.h))

    def test_v20_v24_lost_permission_clears_slot(self):
        for enabled, supported in ((False, True), (True, False), (False, False)):
            for event in ('partial', 'final', 'cancel', 'live'):
                with self.subTest(enabled=enabled, supported=supported, event=event):
                    state = self.State(enabled, supported, replace(self.h))
                    h = replace(self.h) if event in ('partial', 'final') else None
                    cleared = self.transition(state, event, 'discarded', hypothesis=h, stable=True)
                    restored = replace(cleared, enabled=True, partial_supported=True)
                    self.transition(restored, 'final', 'ignored', hypothesis=self.h)

    def test_v20_v24_only_stable_partial_creates(self):
        new = self.transition(self.empty, 'partial', 'ignored', hypothesis=self.h)
        self.transition(new, 'partial', 'created', self.h, self.h, stable=True)

    def test_v20_equal_partial_retains_one_candidate(self):
        for stable in (True, False):
            with self.subTest(stable=stable):
                state = self.State(True, True, replace(self.h))
                self.transition(state, 'partial', 'retained', self.h, replace(self.h), stable=stable)

    def test_v20_final_before_creation_and_single_use_after(self):
        state = self.transition(self.empty, 'final', 'ignored', hypothesis=self.h)
        state = self.transition(state, 'partial', 'created', self.h, self.h, stable=True)
        state = self.transition(state, 'final', 'eligible', hypothesis=replace(self.h))
        self.transition(state, 'final', 'ignored', hypothesis=replace(self.h))

    def test_v20_each_difference_discards_without_replacement(self):
        changes = {
            'meaning': 'возврат', 'negated': True, 'numbers': ('2',), 'units': ('кг',),
            'address': 'склад Б', 'rights': ('запись',), 'question': 'куда?', 'generation': 8,
        }
        for field, value in changes.items():
            for event, stable in (('partial', True), ('partial', False), ('final', False)):
                with self.subTest(field=field, event=event, stable=stable):
                    old = replace(self.h)
                    changed = replace(old, **{field: value})
                    state = self.State(True, True, old)
                    new = self.transition(state, event, 'discarded', hypothesis=changed, stable=stable)
                    new = self.transition(new, 'final', 'ignored', hypothesis=old)
                    self.transition(new, 'partial', 'created', changed, changed, stable=True)

    def test_v20_cancel_and_live_before_or_after_final(self):
        for event in ('cancel', 'live'):
            for final_first in (True, False):
                with self.subTest(event=event, final_first=final_first):
                    state = self.State(True, True, replace(self.h))
                    if final_first:
                        state = self.transition(state, 'final', 'eligible', hypothesis=self.h)
                    state = self.transition(state, event, 'ignored' if final_first else 'discarded')
                    state = self.transition(state, event, 'ignored')
                    self.transition(state, 'final', 'ignored', hypothesis=self.h)

    def test_v20_independent_turns(self):
        other = replace(self.h, generation=9, numbers=('12',))
        first = self.transition(self.empty, 'partial', 'created', self.h, self.h, stable=True)
        second = self.transition(self.State(True, True), 'partial', 'created', other, other, stable=True)
        snapshot = astuple(second)
        cleared = self.transition(first, 'cancel', 'discarded')
        self.assertEqual(astuple(second), snapshot)
        self.transition(cleared, 'final', 'ignored', hypothesis=self.h)
        self.transition(second, 'final', 'eligible', hypothesis=replace(other))

    def test_v20_v24_invalid_events_and_missing_hypotheses(self):
        for enabled, supported in ((False, False), (True, False), (True, True)):
            for event in ('partial', 'final', 'unknown'):
                with self.subTest(enabled=enabled, supported=supported, event=event):
                    state = self.State(enabled, supported, replace(self.h))
                    before = astuple(state)
                    with self.assertRaises(ValueError):
                        if event == 'unknown':
                            self.step(state, event, replace(self.h))
                        else:
                            self.step(state, event)
                    self.assertEqual(astuple(state), before)
