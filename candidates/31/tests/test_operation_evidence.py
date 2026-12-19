"""Маршрут 31: R-084, M-23, M-26. Только синтетические доказательства."""

import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError, fields, replace
from itertools import permutations


class OperationEvidenceTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.operation_evidence import Decision, Evidence, Intent, reconcile
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.operation_evidence':
                raise
            self.fail('До DEV отсутствует agrobot/operation_evidence.py')
        self.reconcile = reconcile
        self.Decision = Decision
        self.intent = Intent('source', 'K1', 'C1', ('T1', 'T2'), 'slot', 'fp1')
        self.x = Evidence('source', 'K1', 'C1', 'T1', 'slot', 'fp1', 'completed', 'X')

    def check_result(self, actual, state, external_id=None, duplicates=0, rejected=0, late=False):
        self.assertIsInstance(actual, self.Decision)
        self.assertEqual(actual.state, state)
        self.assertEqual(actual.external_id, external_id)
        self.assertIs(type(actual.duplicates), int)
        self.assertIs(type(actual.rejected), int)
        self.assertEqual((actual.duplicates, actual.rejected), (duplicates, rejected))
        self.assertIs(actual.late, late)

    def test_frozen_records(self):
        for record in (self.intent, self.x, self.Decision('unknown', None, 0, 0, False)):
            for field in fields(record):
                with self.subTest(record=type(record).__name__, field=field.name):
                    with self.assertRaises(FrozenInstanceError):
                        setattr(record, field.name, getattr(record, field.name))

    def test_invalid_intent(self):
        invalid = [(name, value) for name in ('source', 'idempotency_key', 'call_id',
                                              'resource', 'input_fingerprint')
                   for value in ('', ' \t')]
        invalid.extend(('tool_call_ids', ids) for ids in (
            (), ('T1', ''), (' ', 'T2'), ('T1', 'T2', 'T1')))
        for name, value in invalid:
            with self.subTest(field=name, value=value), self.assertRaises(ValueError):
                self.reconcile(replace(self.intent, **{name: value}), [])

    def test_01_completed(self):
        for code in (None, 200, 201, 299):
            with self.subTest(http=code):
                row = replace(self.x, http_status=code)
                self.check_result(self.reconcile(self.intent, [row]), 'confirmed', 'X')

    def test_02_insufficient_evidence(self):
        cases = [None, dict(status='timeout', external_id=None), dict(status='pending'),
                 dict(status='failed'), dict(status='Completed')]
        cases.extend(dict(http_status=200, external_id=value) for value in (None, '', ' \t\n', 42))
        cases.extend(dict(http_status=code) for code in (199, 300, 409, 500))
        for changes in cases:
            with self.subTest(changes=changes):
                rows = [] if changes is None else [replace(self.x, **changes)]
                self.check_result(self.reconcile(self.intent, rows), 'unknown')

    def test_03_strict_binding(self):
        for name, value in (('source', 'Source'), ('idempotency_key', 'C1'),
                            ('call_id', 'K1'), ('tool_call_id', 'T'), ('tool_call_id', 'K1'),
                            ('resource', 'slot '), ('input_fingerprint', 'fp2')):
            with self.subTest(field=name, value=value):
                row = replace(self.x, **{name: value})
                self.check_result(self.reconcile(self.intent, [row]), 'unknown', rejected=1)

    def test_04_retries(self):
        for value in ('X', 'Y'):
            retry = replace(self.x, tool_call_id='T2', external_id=value)
            for rows in permutations((self.x, retry)):
                with self.subTest(value=value, first=rows[0].tool_call_id):
                    result = self.reconcile(self.intent, rows)
                    if value == 'X':
                        self.check_result(result, 'confirmed', 'X', duplicates=1)
                    else:
                        self.check_result(result, 'conflict')

    def test_05_isolated_calls(self):
        other = replace(self.intent, call_id='C2', idempotency_key='K2', tool_call_ids=('T3',))
        y = replace(self.x, call_id='C2', idempotency_key='K2', tool_call_id='T3', external_id='Y')
        for rows in permutations((y, self.x)):
            for intent, value in ((self.intent, 'X'), (other, 'Y')):
                with self.subTest(first=rows[0].call_id, call=intent.call_id):
                    self.check_result(self.reconcile(intent, rows), 'confirmed', value, rejected=1)

    def test_06_late_confirmation(self):
        timeout = replace(self.x, status='timeout', external_id=None)
        self.check_result(self.reconcile(self.intent, [timeout], call_ended=True), 'unknown')
        for ended in (True, False):
            for rows in permutations((timeout, self.x)):
                with self.subTest(ended=ended, first=rows[0].status):
                    result = self.reconcile(self.intent, rows, call_ended=ended)
                    self.check_result(result, 'confirmed', 'X', late=ended)

    def test_07_order_replay_and_no_state(self):
        rows = [self.x, replace(self.x, tool_call_id='T2'),
                replace(self.x, external_id='Y', http_status=409),
                replace(self.x, source='other', external_id='Z')]
        before = deepcopy((self.intent, rows))
        for order in permutations(range(len(rows))):
            with self.subTest(order=order):
                stream = (rows[i] for i in order)
                result = self.reconcile(self.intent, stream)
                self.check_result(result, 'confirmed', 'X', duplicates=1, rejected=1)
        for attempt in range(2):
            with self.subTest(attempt=attempt):
                self.check_result(self.reconcile(self.intent, rows), 'confirmed', 'X', 1, 1)
                self.assertEqual((self.intent, rows), before)
                self.check_result(self.reconcile(self.intent, []), 'unknown')

    def test_07_conflict_counts_entire_stream(self):
        y = replace(self.x, external_id='Y')
        rows = [self.x, y, y, self.x, y, replace(self.x, call_id='C2'),
                replace(self.x, status='pending', resource='other')]
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                result = self.reconcile(self.intent, rows[::-1] if reverse else rows, call_ended=True)
                self.check_result(result, 'conflict', duplicates=3, rejected=2)
