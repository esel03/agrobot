"""R-061, M-37: идентичность attempt_finished по срезу PRD v4.1:311–314."""

import unittest
from copy import deepcopy
from enum import StrEnum
from pathlib import Path


def packet():
    return {
        'attempt_id': 'A17',
        'event_id': 'E17',
        'payload': {
            'line_id': 'L17',
            'started_at': '2026-12-17T14:00:00Z',
            'ended_at': '2026-12-17T14:02:00Z',
            'technical_status': 'answered',
            'end_reason': 'remote_hangup',
            'recording_ref': 'REC17',
            'transcript_ref': 'TR17',
            'delivery_ref': 'DL17',
            'tool_refs': ['TC17'],
            'last_turn': {'id': 'U9', 'revision': 1, 'needs_review': False},
            'facts': [{
                'card_version': 5, 'table_key': 'offers', 'item_id': 'B',
                'field': 'price', 'value': 13000, 'unit': '₽/т',
                'source': 'TR17:U7+U8', 'question': None,
                'evidence': ['U7', 'U8'], 'transport': {'retry': 1},
            }],
            'operations': [{
                'id': 'TC17', 'key': 'K17', 'status': 'unknown',
                'external_id': None, 'consent': 'U9',
            }],
        },
        'transport': {'delivered_at': '2026-12-17T14:02:01Z', 'retry': 1},
    }


class TestFinishIdentity(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.finish_identity import FinishIdentity, compare_finish
        except ModuleNotFoundError as exc:
            target = Path(__file__).parents[1] / 'agrobot' / 'finish_identity.py'
            if exc.name != 'agrobot.finish_identity' or target.exists():
                raise
            self.fail('До DEV отсутствует agrobot/finish_identity.py')
        self.identity = FinishIdentity
        self.compare = compare_finish

    def check_pair(self, left, right, expected):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                pair = deepcopy((right, left) if reverse else (left, right))
                before = deepcopy(pair)
                try:
                    if expected is ValueError:
                        with self.assertRaises(ValueError):
                            self.compare(*pair)
                    else:
                        self.assertIs(self.compare(*pair), expected)
                finally:
                    self.assertEqual(pair, before)

    def test_public_enum(self):
        self.assertTrue(issubclass(self.identity, StrEnum))
        names = ('DUPLICATE', 'CHANGED_INPUT', 'SECOND_EVENT_ID', 'DIFFERENT_ATTEMPT')
        self.assertEqual({k: v.value for k, v in self.identity.__members__.items()},
                         {name: name for name in names})

    def test_01_r061_duplicate(self):
        for case in ('copy', 'reordered', 'empty_payload'):
            with self.subTest(case=case):
                left, right = packet(), packet()
                if case == 'reordered':
                    right = dict(reversed(right.items()))
                    body = right['payload'] = dict(reversed(right['payload'].items()))
                    body['facts'][0] = dict(reversed(body['facts'][0].items()))
                elif case == 'empty_payload':
                    for item in (left, right):
                        item['payload'] = {}
                        del item['transport']
                self.check_pair(left, right, self.identity.DUPLICATE)

    def test_02_r061_delivery_only(self):
        for key, value in (('delivered_at', '2026-12-18T00:00:00Z'), ('retry', 2),
                           ('trace', [{'id': None}]), ('absent', None)):
            with self.subTest(key=key):
                right = packet()
                if key == 'absent':
                    del right['transport']
                else:
                    right['transport'][key] = value
                self.check_pair(packet(), right, self.identity.DUPLICATE)

    def test_03_r061_semantic_fields(self):
        for key, value in (('started_at', '2026-12-17T14:00:01Z'),
                           ('ended_at', '2026-12-17T14:02:01Z'),
                           ('delivery_ref', 'DL18'), ('recording_ref', 'REC18'),
                           ('transcript_ref', 'TR18'), ('source', 'TR17:U7')):
            with self.subTest(key=key):
                right = packet()
                body = right['payload']
                target = body['facts'][0] if key == 'source' else body
                target[key] = value
                self.check_pair(packet(), right, self.identity.CHANGED_INPUT)

    def test_04_m37_operation_at_hangup(self):
        for changes in ({'status': 'confirmed'}, {'external_id': 'X17'},
                        {'status': 'confirmed', 'external_id': 'X17'}):
            with self.subTest(changes=changes):
                late = packet()
                late['payload']['operations'][0].update(changes)
                self.check_pair(packet(), late, self.identity.CHANGED_INPUT)

    def test_05_m37_last_turn(self):
        for key, value in (('revision', 2), ('needs_review', True)):
            with self.subTest(key=key):
                right = packet()
                right['payload']['last_turn'][key] = value
                self.check_pair(packet(), right, self.identity.CHANGED_INPUT)

    def test_06_r061_m37_second_event(self):
        for changed in (False, True):
            with self.subTest(changed=changed):
                right = packet()
                right['event_id'] = 'E18'
                if changed:
                    right['payload']['last_turn']['revision'] = 2
                self.check_pair(packet(), right, self.identity.SECOND_EVENT_ID)

    def test_07_r061_attempt_first(self):
        for event in ('E17', 'E18'):
            for changed in (False, True):
                with self.subTest(event=event, changed=changed):
                    right = packet()
                    right.update(attempt_id='A18', event_id=event)
                    if changed:
                        right['payload'] = {}
                    self.check_pair(packet(), right, self.identity.DIFFERENT_ATTEMPT)

    def test_08_r061_recursive_json(self):
        for key, value in (('optional', None), ('transport', {'retry': 2}),
                           ('transport', {'retry': True}), ('value', 13000.0),
                           ('value', '13000'), ('evidence', ['U8', 'U7']),
                           ('evidence', ['U7', 'U8', 'U8'])):
            with self.subTest(key=key, value=value):
                right = packet()
                right['payload']['facts'][0][key] = value
                self.check_pair(packet(), right, self.identity.CHANGED_INPUT)

    def check_invalid(self, bad):
        for case in ('same', 'repeat', 'other_event', 'other_attempt'):
            with self.subTest(case=case):
                other = packet()
                if case == 'repeat':
                    other = deepcopy(bad)
                elif case == 'other_event':
                    other['event_id'] = 'E18'
                elif case == 'other_attempt':
                    other.update(attempt_id='A18', event_id='E18')
                self.check_pair(other, bad, ValueError)

    def test_09_r061_m37_envelope(self):
        for bad in (None, [], 'packet'):
            with self.subTest(envelope=bad):
                self.check_invalid(bad)
        for key in ('attempt_id', 'event_id', 'payload'):
            with self.subTest(missing=key):
                bad = packet()
                del bad[key]
                self.check_invalid(bad)
        for key, values in (
            ('attempt_id', ('', None, 17, True)), ('event_id', ('', None, 17, True)),
            ('payload', (None, [], 'body')), ('transport', (None, [], 'trace')),
            ('unknown', (None,)),
        ):
            for value in values:
                with self.subTest(key=key, value=value):
                    bad = packet()
                    bad[key] = value
                    self.check_invalid(bad)

    def test_09_r061_m37_non_json(self):
        for key in ('payload', 'transport'):
            for value in (float('nan'), float('inf'), -float('inf'), b'x',
                          (1, 2), {1}, {1: 'non-string key'}):
                with self.subTest(key=key, value=value):
                    bad = packet()
                    bad[key]['nested'] = [{'x': value}]
                    self.check_invalid(bad)

    def test_10_r061_m37_replay_after_conflict(self):
        for second in (False, True):
            with self.subTest(second=second):
                accepted, conflict, replay = packet(), packet(), packet()
                if second:
                    conflict['event_id'] = 'E18'
                    expected = self.identity.SECOND_EVENT_ID
                else:
                    conflict['payload']['operations'][0]['external_id'] = 'X17'
                    expected = self.identity.CHANGED_INPUT
                packets = (accepted, conflict, replay)
                before = deepcopy(packets)
                for incoming, result in ((replay, self.identity.DUPLICATE),
                                         (conflict, expected), (replay, self.identity.DUPLICATE),
                                         (conflict, expected)):
                    self.assertIs(self.compare(accepted, incoming), result)
                    self.assertEqual(packets, before)
