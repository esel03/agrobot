import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError, fields, is_dataclass
from pathlib import Path


class ClarificationCountTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.clarification_count import (
                ClarificationCount, ClarificationEvent, count_clarifications,
            )
        except ModuleNotFoundError as exc:
            module = Path(__file__).parent.parent / 'agrobot' / 'clarification_count.py'
            if exc.name != 'agrobot.clarification_count' or module.exists():
                raise
            self.fail('До DEV отсутствует agrobot/clarification_count.py')
        self.Event = ClarificationEvent
        self.Count = ClarificationCount
        self.calculate = count_clarifications

    def event(self, qid, outcome='failed', kind='retry', position='offers/P2', field='vat'):
        return self.Event(question_id=qid, position=position, field=field,
                          kind=kind, outcome=outcome)

    def check_count(self, events, count, reached, position='offers/P2', field='vat'):
        result = self.calculate(events, position=position, field=field)
        self.assertIsInstance(result, self.Count)
        self.assertIs(type(result.count), int)
        self.assertEqual(result.count, count)
        self.assertIs(result.threshold_reached, reached)

    def test_r094_01_02_empty_and_initial(self):
        for outcome in (None, 'failed', 'interrupted', 'pending', 'answered'):
            with self.subTest(outcome=outcome):
                events = [] if outcome is None else [self.event('I', outcome, 'initial')]
                self.check_count(events, 0, False)

    def test_r094_m13_03_07_unfinished_or_answered_retry(self):
        for outcome in ('interrupted', 'pending', 'answered'):
            for previous, reached in ((0, False), (1, False), (2, True)):
                with self.subTest(outcome=outcome, previous=previous):
                    events = [self.event(f'Q{i}') for i in range(previous)]
                    events.append(self.event('next', outcome))
                    self.check_count(events, previous, reached)

    def test_r094_04_unique_question_threshold(self):
        for ids, count, reached in (
            (('Q1', 'Q1'), 1, False),
            (('Q1', 'Q1', 'Q2'), 2, True),
            (('Q2', 'Q1', 'Q2'), 2, True),
        ):
            with self.subTest(ids=ids):
                self.check_count([self.event(q) for q in ids], count, reached)

    def test_r094_05_pending_and_failed_same_question(self):
        for outcomes in (('pending', 'failed'), ('failed', 'pending')):
            with self.subTest(outcomes=outcomes):
                self.check_count([self.event('Q1', o) for o in outcomes], 1, False)

    def test_m13_06_exact_address(self):
        neighbors = (('offers/P1', 'vat'), ('offers/P2', 'price'),
                     ('requests/P2', 'vat'), ('offers/P20', 'vat'),
                     ('offers/P2', 'vat_rate'), ('offers/P2', 'VAT'))
        for position, field in neighbors:
            with self.subTest(position=position, field=field):
                events = [self.event(f'Q{i}', position=p, field=f)
                          for i, (p, f) in enumerate(neighbors)]
                self.check_count(events, 0, False)
                self.check_count(events, 1, False, position, field)
                events.extend([self.event('A'), self.event('B')])
                self.check_count(events, 2, True)
                self.check_count(events, 1, False, position, field)

    def test_r094_08_uncapped_replay_and_snapshot_isolation(self):
        for copies in (1, 2):
            with self.subTest(copies=copies):
                events = [self.event(q) for q in ('Q3', 'Q1', 'Q2') * copies]
                before = deepcopy(events)
                self.check_count(events, 3, True)
                self.assertEqual(events, before)
                self.check_count([], 0, False)
                self.check_count(events, 3, True)
                self.assertEqual(events, before)
                self.check_count((e for e in events), 3, True)
                self.assertEqual(events, before)

    def test_contract_frozen_dataclasses(self):
        for value, names in (
            (self.event('Q1'), ('question_id', 'position', 'field', 'kind', 'outcome')),
            (self.Count(count=1, threshold_reached=False), ('count', 'threshold_reached')),
        ):
            with self.subTest(record=type(value).__name__):
                self.assertTrue(is_dataclass(value))
                self.assertEqual(tuple(f.name for f in fields(value)), names)
                for name in names:
                    with self.assertRaises(FrozenInstanceError):
                        setattr(value, name, getattr(value, name))
