"""M-25, V-23: адресация по переданному снимку, без управления выводом."""

import unittest
from dataclasses import FrozenInstanceError, astuple, is_dataclass


A = ('s1', 7, 'r1', 3)
B = ('s2', 7, 'r1', 3)
NEXT = ('s1', 7, 'r1', 4)


class InterruptionTargetTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.interruption_target import (
                PlaybackKey, TargetDecision, accepts_event, resolve_interruption,
            )
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.interruption_target':
                raise
            self.fail('До DEV отсутствует agrobot/interruption_target.py')
        self.key = PlaybackKey
        self.decision = TargetDecision
        self.resolve = resolve_interruption
        self.accepts = accepts_event

    def check_event(self, active, event, reason, accepts_first=False):
        before = None if active is None else astuple(active)
        incoming = astuple(event)
        if accepts_first:
            accepted = self.accepts(active, event)
        result = self.resolve(active, event)
        if not accepts_first:
            accepted = self.accepts(active, event)
        self.assertIsInstance(result, self.decision)
        self.assertEqual(result.reason, reason)
        self.assertIs(result.target, active if reason == 'match' else None)
        self.assertIs(accepted, reason == 'match')
        self.assertEqual(astuple(event), incoming)
        if active is not None:
            self.assertEqual(astuple(active), before)

    def test_match_and_zero_boundary(self):
        for values in (A, ('01', 0, '02', 0)):
            with self.subTest(values=values):
                active = self.key(*values)
                self.assertEqual(astuple(active), values)
                self.check_event(active, self.key(*values), 'match')
                self.check_event(active, active, 'match', accepts_first=True)

    def test_rejection_and_first_applicable_reason(self):
        cases = {
            'no_active': (A, B),
            'foreign_session': (B, ('s2', 6, 'r1', 3), ('s2', 8, 'r2', 4),
                                ('S1', 7, 'r1', 3), ('s1 ', 7, 'r1', 3)),
            'wrong_turn': (('s1', 6, 'r1', 3), ('s1', 8, 'r1', 3),
                           ('s1', 6, 'r2', 2), ('s1', 8, 'r2', 4)),
            'wrong_response': (('s1', 7, 'r2', 3), ('s1', 7, 'R1', 3),
                               ('s1', 7, 'r1 ', 3), ('s1', 7, 'r2', 2),
                               ('s1', 7, 'r2', 4)),
            'stale_epoch': (('s1', 7, 'r1', 2), ('s1', 7, 'r1', 0)),
            'future_epoch': (NEXT, ('s1', 7, 'r1', 9)),
        }
        for reason, events in cases.items():
            for values in events:
                for first in (False, True):
                    with self.subTest(reason=reason, event=values, accepts_first=first):
                        active = None if reason == 'no_active' else self.key(*A)
                        self.check_event(active, self.key(*values), reason, first)

    def test_m25_independent_sessions_in_both_orders(self):
        for left, right in ((A, B), (B, A)):
            for own_first in (True, False):
                with self.subTest(session=left[0], own_first=own_first):
                    own, other = self.key(*left), self.key(*right)
                    event = self.key(*left)
                    calls = ((own, 'match'), (other, 'foreign_session'))
                    for active, reason in calls if own_first else reversed(calls):
                        self.check_event(active, event, reason)
                    self.check_event(other, self.key(*right), 'match')
                    self.check_event(own, event, 'match')

    def test_v23_repeat_switch_and_restore_snapshot(self):
        for new_first in (False, True):
            with self.subTest(new_first=new_first):
                old, current = self.key(*A), self.key(*NEXT)
                late, fresh = self.key(*A), self.key(*NEXT)
                self.check_event(old, late, 'match')
                self.check_event(old, late, 'match')
                self.check_event(old, fresh, 'future_epoch')
                if new_first:
                    self.check_event(current, fresh, 'match')
                for kind in ('cancel', 'end', 'permission', 'frame', 'notification'):
                    with self.subTest(kind=kind):
                        self.check_event(current, late, 'stale_epoch')
                self.check_event(current, fresh, 'match')
                self.check_event(None, fresh, 'no_active')
                self.check_event(old, late, 'match')
                self.check_event(current, fresh, 'match')

    def test_frozen_dataclasses(self):
        key = self.key(*A)
        decision = self.decision(target=key, reason='match')
        self.assertIs(decision.target, key)
        self.assertEqual(decision.reason, 'match')
        for obj, names in ((key, ('session_id', 'turn_id', 'response_id', 'playback_epoch')),
                           (decision, ('target', 'reason'))):
            self.assertTrue(is_dataclass(obj))
            for name in names:
                with self.subTest(field=name):
                    with self.assertRaises(FrozenInstanceError):
                        setattr(obj, name, getattr(obj, name))

    def test_invalid_key_raises_value_error(self):
        identifiers = ('', None, 1, True, b'id')
        numbers = (-1, False, True, 0.0, 1.5, '7', None)
        for index, invalid in enumerate((identifiers, numbers, identifiers, numbers)):
            for value in invalid:
                with self.subTest(index=index, value=value):
                    fields = list(A)
                    fields[index] = value
                    with self.assertRaises(ValueError):
                        self.key(*fields)
