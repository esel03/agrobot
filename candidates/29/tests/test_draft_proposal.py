"""ROUTE 29: классификация синтетических предложений без записи в черновик."""

import unittest
from copy import deepcopy
from dataclasses import FrozenInstanceError, fields, is_dataclass, replace
from importlib.util import find_spec


class DraftProposalTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.draft_proposal import (
                Address, Proposal, Request, Snapshot, classify_proposal,
            )
        except ModuleNotFoundError as exc:
            if (exc.name != 'agrobot.draft_proposal'
                    or find_spec('agrobot.draft_proposal') is not None):
                raise
            self.fail('До DEV отсутствует модуль agrobot/draft_proposal.py')

        self.classify = classify_proposal
        self.address = Address('r1', 'a1', 's1', 't1', 0, 'lot1', 'price', 0)
        self.request = Request(self.address, 'Цена 120', int)
        self.proposal = Proposal(self.address, 120, len('Цена '), len('Цена 120'), '120')
        self.snapshot = Snapshot(self.address, None, False, False, frozenset())

    def check_code(self, expected, request, proposal, snapshot):
        inputs = request, proposal, snapshot
        before = deepcopy(inputs)
        for _ in range(2):
            result = self.classify(*inputs)
            self.assertEqual(inputs, before)
            self.assertIs(type(result), str)
            self.assertEqual(result, expected)

    def test_01_frozen_inputs(self):
        for obj in (self.address, self.request, self.proposal, self.snapshot):
            with self.subTest(model=type(obj).__name__):
                self.assertTrue(is_dataclass(obj))
                for field in fields(obj):
                    with self.assertRaises(FrozenInstanceError):
                        setattr(obj, field.name, getattr(obj, field.name))

    def test_01_eligible_exact_source_v10_v11(self):
        for fragment, start, end, quote, value in (
            ('Цена 120', len('Цена '), len('Цена 120'), '120', 120),
            ('Ячмень тут', 0, len('Ячмень'), 'Ячмень', 'Ячмень'),
            ('Нет', 0, len('Нет'), 'Нет', False),
            ('За 0 руб.', 3, 4, '0', 0),
        ):
            with self.subTest(fragment=fragment):
                request = replace(self.request, fragment=fragment, value_type=type(value))
                proposal = replace(self.proposal, address=replace(self.address), value=value,
                                   source_start=start, source_end=end, quote=quote)
                self.check_code('eligible', request, proposal, self.snapshot)

    def test_02_foreign_proposal_v11_m26(self):
        for key, other in dict(request_id='r2', attempt_id='a2', session_id='s2',
                               turn_id='t2', revision=1, lot_id='lot2', field='crop',
                               draft_version=1).items():
            with self.subTest(key=key):
                address = replace(self.address, **{key: other})
                proposal = replace(self.proposal, address=address)
                self.check_code('foreign', self.request, proposal, self.snapshot)

    def test_03_invalid_source_v10_v11(self):
        end = len(self.request.fragment)
        for start, stop, quote in (
            (5, end, '121'), (0, 4, 'цена'), (0, 4, 'Цена '), (5, end, ''),
            (5, 5, ''), (6, 5, '1'), (-3, end, '120'), (0, -1, 'Цена 12'),
            (5, end + 1, '120'), (end + 1, end + 2, '0'), (0, 3, '120'),
            (5.0, end, '120'), (5, None, '120'),
        ):
            with self.subTest(start=start, stop=stop, quote=quote):
                proposal = replace(self.proposal, source_start=start, source_end=stop,
                                   quote=quote)
                self.check_code('invalid', self.request, proposal, self.snapshot)

    def test_03_invalid_type_v10_v11(self):
        for expected, value in ((int, True), (int, '120'), (int, 120.0), (int, None),
                                (bool, 1), (bool, 'да'), (str, 120), (str, False)):
            with self.subTest(expected=expected, value=repr(value)):
                request = replace(self.request, value_type=expected)
                proposal = replace(self.proposal, value=value)
                self.check_code('invalid', request, proposal, self.snapshot)

    def test_04_duplicate_by_content_v11(self):
        request = replace(self.request, fragment='120 и 120')
        first = replace(self.proposal, source_start=0, source_end=3)
        snapshot = replace(self.snapshot, seen=frozenset({first}))
        for change, code in (({}, 'duplicate'), ({'value': 121}, 'eligible'),
                             ({'source_start': 6, 'source_end': 9}, 'eligible'),
                             ({'address': replace(self.address, revision=1)}, 'eligible')):
            with self.subTest(change=change):
                seen = replace(first, **change)
                self.assertIsNot(first, seen)
                self.check_code(code, request, first, replace(snapshot, seen=frozenset({seen})))

    def test_05_stale_in_both_orders_v11(self):
        for key, other in dict(request_id='r2', turn_id='t2', revision=1,
                               draft_version=1).items():
            for newest_first in (True, False):
                with self.subTest(key=key, newest_first=newest_first):
                    address = replace(self.address, **{key: other})
                    snapshot = replace(self.snapshot, address=address, current_value=100)
                    latest = replace(self.request, address=address, fragment='Цена 100')
                    answer = replace(self.proposal, address=address, value=100, quote='100')
                    events = [('stale', self.request, self.proposal), ('eligible', latest, answer)]
                    if newest_first:
                        events.reverse()
                    for code, request, proposal in events:
                        self.check_code(code, request, proposal, snapshot)
                        snapshot = replace(snapshot, seen=snapshot.seen | {proposal})

    def test_06_confirmed_conflict_v11(self):
        for current, confirmed, value, code in (
            (100, True, 120, 'conflict'), (100, True, 100, 'eligible'),
            (100, False, 120, 'eligible'), (True, True, 1, 'conflict'),
            (0, True, False, 'conflict'), ('120', True, 120, 'conflict'),
        ):
            with self.subTest(current=current, confirmed=confirmed, value=value):
                text = str(value)
                request = replace(self.request, fragment=text, value_type=type(value))
                proposal = replace(self.proposal, value=value, source_start=0,
                                   source_end=len(text), quote=text)
                snapshot = replace(self.snapshot, current_value=current, confirmed=confirmed)
                self.check_code(code, request, proposal, snapshot)

    def test_07_ended_isolated_m26(self):
        other = replace(self.address, attempt_id='a2')
        parallel = (replace(self.request, address=other), replace(self.proposal, address=other),
                    replace(self.snapshot, address=other))
        self.check_code('eligible', *parallel)
        self.check_code('eligible', self.request, self.proposal, self.snapshot)
        ended = replace(self.snapshot, ended=True)
        self.check_code('ended', self.request, self.proposal, ended)
        self.check_code('eligible', *parallel)
        self.check_code('foreign', parallel[0], parallel[1], ended)
        for key, value in dict(attempt_id='a2', session_id='s2', lot_id='lot2', field='crop').items():
            with self.subTest(key=key):
                address = replace(self.address, **{key: value})
                self.check_code('foreign', self.request, self.proposal,
                                replace(self.snapshot, address=address))

    def test_08_priority_v11_m26(self):
        proposal = self.proposal
        invalid = replace(proposal, quote='121')
        foreign = replace(invalid, address=replace(self.address, request_id='r2'))
        stale = replace(self.snapshot, address=replace(self.address, revision=1),
                        confirmed=True, current_value=100)
        ended = replace(stale, ended=True)
        for code, answer, snapshot in (
            ('foreign', foreign, replace(ended, seen=frozenset({foreign}))),
            ('foreign', proposal, replace(stale, address=replace(stale.address, lot_id='lot2'))),
            ('invalid', invalid, replace(ended, seen=frozenset({invalid}))),
            ('duplicate', proposal, replace(ended, seen=frozenset({replace(proposal)}))),
            ('ended', proposal, ended), ('stale', proposal, stale),
        ):
            with self.subTest(code=code, answer=answer):
                self.check_code(code, self.request, answer, snapshot)
