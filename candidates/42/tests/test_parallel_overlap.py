"""M-44: содержательная речь обеих сессий в общем окне (PRD v4.1:173)."""

import unittest
from dataclasses import FrozenInstanceError, fields, is_dataclass


class TestParallelOverlap(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.parallel_overlap import (
                OverlapResult, Segment, Session, check_overlap,
            )
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.parallel_overlap':
                raise
            self.fail('M-44: отсутствует agrobot/parallel_overlap.py')
        self.Session = Session
        self.Segment = Segment
        self.Result = OverlapResult
        self.check = check_overlap
        self.a = Session('A', 10, 40)
        self.b = Session('B', 20, 50)
        self.sa = Segment('A', 21, 25, 'speech')
        self.sb = Segment('B', 30, 35, 'speech')

    def assert_result(self, result, window, speaking, passed):
        self.assertIsInstance(result, self.Result)
        self.assertEqual(result.window, window)
        if window is not None:
            self.assertIsInstance(result.window, tuple)
            for tick in result.window:
                self.assertIs(type(tick), int)
        self.assertIsInstance(result.speaking, frozenset)
        self.assertEqual(result.speaking, speaking)
        self.assertIs(result.passed, passed)

    def test_01_alternating_speech_one_shot(self):
        segments = (item for item in (self.sa, self.sb))
        result = self.check(self.a, self.b, segments)
        self.assert_result(result, (20, 40), {'A', 'B'}, True)

    def test_02_no_common_window(self):
        for answered in (40, 41):
            with self.subTest(answered=answered):
                b = self.Session('B', answered, 50)
                result = self.check(self.a, b, [self.sa, self.sb])
                self.assert_result(result, None, set(), False)

    def test_03_non_speech(self):
        for kind in ('ringing', 'silence', 'noise'):
            with self.subTest(kind=kind):
                segments = [self.sa, self.Segment('B', 30, 35, kind)]
                self.assert_result(self.check(self.a, self.b, segments),
                                   (20, 40), {'A'}, False)

    def test_04_outside_window(self):
        for end_a, start_b in ((20, 40), (19, 41)):
            with self.subTest(end_a=end_a, start_b=start_b):
                segments = [self.Segment('A', 15, end_a, 'speech'),
                            self.Segment('B', start_b, 45, 'speech')]
                self.assert_result(self.check(self.a, self.b, segments),
                                   (20, 40), set(), False)

    def test_05_positive_intersection(self):
        for left, right in (((15, 21), (39, 45)), ((20, 40), (20, 40)),
                            ((10, 40), (20, 50))):
            with self.subTest(left=left, right=right):
                segments = [self.Segment('A', *left, 'speech'),
                            self.Segment('B', *right, 'speech')]
                self.assert_result(self.check(self.a, self.b, segments),
                                   (20, 40), {'A', 'B'}, True)

    def test_06_only_distinct_target_ids_count(self):
        for replacement in ('C', 'A'):
            with self.subTest(replacement=replacement):
                segments = [self.sa, self.Segment(replacement, 30, 35, 'speech')]
                self.assert_result(self.check(self.a, self.b, segments),
                                   (20, 40), {'A'}, False)

    def test_07_order_duplicates_and_isolation(self):
        for first, second in ((self.a, self.b), (self.b, self.a)):
            for pair in ((self.sa, self.sb), (self.sb, self.sa)):
                with self.subTest(first=first, pair=pair):
                    segments = list(pair) * 2
                    result = self.check(first, second, segments)
                    self.assert_result(result, (20, 40), {'A', 'B'}, True)
                    self.assertEqual(segments, list(pair) * 2)
                    self.assert_result(self.check(first, second, []),
                                       (20, 40), set(), False)
                    self.assert_result(self.check(first, second, [self.sb]),
                                       (20, 40), {'B'}, False)
                    self.assert_result(result, (20, 40), {'A', 'B'}, True)

    def test_08_invalid_ids(self):
        with self.subTest(duplicate=True), self.assertRaises(ValueError):
            self.check(self.a, self.Session('A', 20, 50), [self.sa, self.sb])
        for bad in ('', None, 1, []):
            for target in ('first', 'second', 'segment'):
                with self.subTest(target=target, bad=bad), self.assertRaises(ValueError):
                    a = self.Session(bad, 10, 40) if target == 'first' else self.a
                    b = self.Session(bad, 20, 50) if target == 'second' else self.b
                    sid = bad if target == 'segment' else 'A'
                    self.check(a, b, [self.Segment(sid, 21, 25, 'speech'), self.sb])

    def test_08_invalid_intervals_and_types(self):
        intervals = [(5, 5), (6, 5)]
        for bad in (True, False, 1.0, '1', None):
            intervals.extend(((bad, 30), (-1, bad)))
        for start, end in intervals:
            for target in ('first', 'second', 'segment'):
                with self.subTest(target=target, start=start, end=end), self.assertRaises(ValueError):
                    if target == 'segment':
                        segment = self.Segment('A', start, end, 'speech')
                        self.check(self.a, self.b, [segment, self.sb])
                    elif target == 'first':
                        self.check(self.Session('A', start, end), self.b, [])
                    else:
                        self.check(self.a, self.Session('B', start, end), [])

    def test_08_invalid_kind_even_after_decisive_input(self):
        for kind in ('unknown', 'Speech', '', None, 1, []):
            for sid, answer in (('A', 20), ('C', 20), ('B', 40)):
                with self.subTest(kind=kind, sid=sid, answer=answer), self.assertRaises(ValueError):
                    b = self.Session('B', answer, 50)
                    tail = self.Segment(sid, 22, 23, kind)
                    self.check(self.a, b, iter([self.sa, self.sb, tail]))

    def test_single_tick_nested_window(self):
        outer = self.Session('outer', -5, 4)
        inner = self.Session('inner', -1, 0)
        segments = [self.Segment('inner', -1, 0, 'speech'),
                    self.Segment('outer', -3, 2, 'speech'),
                    self.Segment('other', -1, 0, 'speech')]
        self.assert_result(self.check(outer, inner, segments),
                           (-1, 0), {'outer', 'inner'}, True)

    def test_frozen_dataclasses(self):
        result = self.Result((20, 40), frozenset({'A'}), False)
        for item, names in ((self.a, ('session_id', 'answered', 'ended')),
                            (self.sa, ('session_id', 'start', 'end', 'kind')),
                            (result, ('window', 'speaking', 'passed'))):
            with self.subTest(record=type(item).__name__):
                self.assertTrue(is_dataclass(item))
                self.assertEqual(tuple(field.name for field in fields(item)), names)
                for name in names:
                    with self.subTest(field=name), self.assertRaises(FrozenInstanceError):
                        setattr(item, name, getattr(item, name))
