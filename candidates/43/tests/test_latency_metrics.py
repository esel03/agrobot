"""AC-MP-18: synthetic series only, no clock or call state."""

import unittest
from copy import deepcopy
from dataclasses import is_dataclass, replace
from random import Random


PASS = 'пройдено'
FAIL = 'нарушение'
UNKNOWN = 'не подтверждено'
EMPTY = 'не запускалось'
KEYS = tuple((path, mode) for path in ('Т', 'Л')
             for mode in ('single', 'same', 'split', 'managers'))


class LatencyMetricsTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.latency_metrics import (
                Interruption, Measurement, Reply, SeriesReport,
                analyze_matrix, analyze_series,
            )
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.latency_metrics':
                raise
            self.fail('До DEV отсутствует agrobot/latency_metrics.py')
        self.M, self.R, self.I = Measurement, Reply, Interruption
        self.Report = SeriesReport
        self.series, self.matrix = analyze_series, analyze_matrix

    def sample(self, n=30, k=10, ms=1800):
        replies = [self.R(f'r{i}', self.M(ms)) for i in range(n)]
        events = [self.I(f'i{i}', {'llm': self.M(300), 'tts': self.M(320)},
                         {'local': self.M(400), 'gateway': self.M(420)})
                  for i in range(k)]
        return replies, events

    def check_status(self, report, expected):
        self.assertIsInstance(report, self.Report)
        self.assertEqual(report.status, expected)
        if expected in (UNKNOWN, FAIL):
            self.assertTrue(report.reasons)

    def test_p90_boundary(self):
        # M-45, R-077
        for count, status, p90 in ((27, PASS, 2000), (26, FAIL, 2001)):
            with self.subTest(count=count):
                r, e = self.sample(ms=2000)
                for i in range(30 - count):
                    r[i] = replace(r[i], latency=self.M(2001))
                out = self.series(r, e)
                self.check_status(out, status)
                self.assertEqual((out.n, out.rank, out.p90_ms), (30, 27, p90))
                self.assertEqual((out.target_count, out.target_percent), (0, 0))
                self.assertFalse(out.missed_ids)
                self.assertFalse(out.lost_ids)

    def test_target_is_informational(self):
        # R-149
        for n, count, rank, status in ((2, 1, 2, UNKNOWN), (30, 1, 27, PASS),
                                       (30, 30, 27, PASS), (30, 0, 27, PASS)):
            with self.subTest(n=n, count=count):
                r, e = self.sample(n=n, ms=1501)
                for i in range(count):
                    r[i] = replace(r[i], latency=self.M(1500))
                out = self.series(r, e)
                self.check_status(out, status)
                self.assertEqual((out.n, out.rank, out.target_count), (n, rank, count))
                self.assertAlmostEqual(out.target_percent, 100 * count / n)

    def test_every_task_and_buffer(self):
        # R-079, R-080, M-46
        for field, key in (('stops', 'llm'), ('stops', 'tts'),
                           ('clears', 'local'), ('clears', 'gateway')):
            for ms, error, status in ((499, 1, PASS), (500, 0, PASS),
                                      (500, 1, UNKNOWN), (501, 1, UNKNOWN),
                                      (501, 0, FAIL), (502, 1, FAIL)):
                with self.subTest(field=field, key=key, ms=ms, error=error):
                    r, e = self.sample()
                    getattr(e[7], field)[key] = self.M(ms, error)
                    out = self.series(r, e)
                    self.check_status(out, status)
                    self.assertEqual(out.max_stop_ms, ms if field == 'stops' else 320)
                    self.assertEqual(out.max_clear_ms, ms if field == 'clears' else 420)

    def test_all_equal_limit_and_diagnostic_tail(self):
        r, e = self.sample(ms=0)
        for i, event in enumerate(e):
            e[i] = self.I(event.id, dict.fromkeys(event.stops, self.M(500)),
                          dict.fromkeys(event.clears, self.M(500)), self.M(9000, 100))
        out = self.series(r, e)
        self.check_status(out, PASS)
        self.assertEqual((out.p90_ms, out.max_stop_ms, out.max_clear_ms), (0, 500, 500))

    def test_p90_independent_interval_ranks(self):
        # R-077, M-46: the uncertain observation can move across rank 27.
        for index, ms, error, p90, status in (
                (26, 1999, 1, 1999, PASS), (26, 2000, 1, 2000, UNKNOWN),
                (26, 2001, 1, 2001, UNKNOWN), (26, 2002, 1, 2002, FAIL),
                (0, 1900, 200, 2000, UNKNOWN), (27, 2100, 200, 2000, PASS),
                (27, 2100, 50, 2000, PASS), (27, 2200, 300, 2100, UNKNOWN)):
            with self.subTest(index=index, ms=ms, error=error):
                r, e = self.sample(ms=1000)
                for i in range(26, 30):
                    r[i] = replace(r[i], latency=self.M(2000 if i == 26 else 3000))
                if p90 == 2100:
                    r[26] = replace(r[26], latency=self.M(2100))
                r[index] = replace(r[index], latency=self.M(ms, error))
                out = self.series(r, e)
                self.check_status(out, status)
                self.assertEqual((out.rank, out.p90_ms), (27, p90))

    def test_exact_sample_sizes(self):
        # M-45, M-46
        for n, k, rank in ((29, 10, 27), (31, 10, 28), (30, 9, 27),
                           (30, 11, 27), (30, 0, 27), (0, 10, None), (0, 0, None)):
            with self.subTest(n=n, k=k):
                out = self.series(*self.sample(n, k))
                self.check_status(out, UNKNOWN if n or k else EMPTY)
                self.assertEqual((out.n, out.rank), (n, rank))
                self.assertEqual(out.p90_ms, 1800 if n else None)
                self.assertEqual(out.target_percent, 0 if n else None)

    def test_missing_interruption_evidence(self):
        for field, key in (('stops', None), ('clears', None), ('stops', 'tts'),
                           ('clears', 'gateway'), ('clears', 'local')):
            with self.subTest(field=field, key=key):
                r, e = self.sample()
                values = getattr(e[4], field)
                if key is None:
                    values.clear()
                else:
                    values[key] = None
                out = self.series(r, e)
                self.check_status(out, UNKNOWN)
                self.assertFalse(out.missed_ids)
                if key is not None:
                    self.assertCountEqual(out.lost_ids, ['i4'])

    def test_reply_loss_and_system_misses(self):
        for kind in ('lost', 'reply', 'interruption'):
            with self.subTest(kind=kind):
                r, e = self.sample(ms=1500)
                if kind == 'interruption':
                    e[2] = self.I('i2', {}, {}, missed=True)
                else:
                    r[2] = self.R('r2', None, missed=kind == 'reply')
                out = self.series(r, e)
                self.check_status(out, UNKNOWN if kind == 'lost' else FAIL)
                n = 30 if kind == 'interruption' else 29
                self.assertEqual((out.n, out.target_count, out.target_percent), (n, n, 100))
                self.assertCountEqual(out.lost_ids, ['r2'] if kind == 'lost' else [])
                expected = {'lost': [], 'reply': ['r2'], 'interruption': ['i2']}
                self.assertCountEqual(out.missed_ids, expected[kind])

    def test_violation_overrides_incomplete_evidence(self):
        for cause in ('p90', 'stop', 'clear', 'miss'):
            for reverse in (False, True):
                with self.subTest(cause=cause, reverse=reverse):
                    r, e = self.sample(ms=2001 if cause == 'p90' else 1500)
                    r[0] = self.R('r0', None)
                    e[0].stops['tts'] = None
                    e[1].clears['local'] = self.M(500, 1)
                    if cause == 'stop':
                        e[0].stops['llm'] = self.M(501)
                    elif cause == 'clear':
                        e[9].clears['gateway'] = self.M(501)
                    elif cause == 'miss':
                        r[9] = self.R('r9', None, missed=True)
                    if reverse:
                        r.reverse()
                        e.reverse()
                    out = self.series(r, e)
                    self.check_status(out, FAIL)
                    self.assertCountEqual(out.lost_ids, ['r0', 'i0'])
                    self.assertCountEqual(out.missed_ids, ['r9'] if cause == 'miss' else [])

    def test_invalid_numbers(self):
        for field in ('ms', 'error_ms'):
            for value in (-1, 1.5, True, '10', None):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    r, e = self.sample()
                    args = {'ms': 10, 'error_ms': 0, field: value}
                    r[0] = self.R('r0', self.M(**args))
                    self.series(r, e)

    def test_duplicate_ids(self):
        for kind in ('reply', 'interruption', 'cross'):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                r, e = self.sample()
                if kind == 'reply':
                    r[-1] = r[0]
                else:
                    e[-1] = replace(e[-1], id=e[0].id if kind == 'interruption' else r[0].id)
                self.series(r, e)

    def test_missed_with_measurements_is_contradictory(self):
        for kind in ('reply', 'interruption'):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                r, e = self.sample()
                records = r if kind == 'reply' else e
                records[0] = replace(records[0], missed=True)
                self.series(r, e)

    def test_frozen_records_and_pure_series(self):
        r, e = self.sample()
        r[0] = self.R('r0', self.M(2001))
        before = deepcopy((r, e))
        out = self.series(r, e)
        self.assertEqual((r, e), before)
        self.assertEqual(out, self.series(tuple(r), tuple(e)))
        for item in (r[0].latency, r[0], e[0], out):
            with self.subTest(record=type(item).__name__):
                self.assertTrue(is_dataclass(item))
                self.assertTrue(type(item).__dataclass_params__.frozen)

    def test_matrix_shuffled_320_and_independent_repeat(self):
        # M-45, M-46: same local IDs in different cells, different results.
        rng = Random(43)
        data = {}
        bad = ('Л', 'split')
        for i, key in enumerate(KEYS):
            r, e = self.sample(ms=1600 + i)
            r[0] = self.R('r0', self.M(1500))
            e[3].clears['gateway'] = self.M(501 if key == bad else 430 + i)
            rng.shuffle(r)
            rng.shuffle(e)
            data[key] = r, e
        before = deepcopy(data)
        original = self.matrix(data)
        self.assertEqual(data, before)
        self.assertIsInstance(original, dict)
        self.assertEqual(set(original), set(KEYS))
        saved = deepcopy(original)
        permuted = {key: (r[::-1], e[::-1]) for key, (r, e) in reversed(data.items())}
        self.assertEqual(self.matrix(permuted), saved)
        repeat = self.matrix({bad: self.sample()})
        self.check_status(repeat[bad], PASS)
        self.assertEqual(original, saved)
        for i, key in enumerate(KEYS):
            with self.subTest(key=key):
                out = original[key]
                self.check_status(out, FAIL if key == bad else PASS)
                self.assertEqual((out.n, out.rank, out.p90_ms, out.target_count),
                                 (30, 27, 1600 + i, 1))
                self.assertEqual(out.max_clear_ms, 501 if key == bad else 430 + i)
                if key != bad:
                    self.check_status(repeat[key], EMPTY)

    def test_matrix_missing_routes(self):
        for path in (None, 'Т', 'Л'):
            with self.subTest(path=path):
                data = {key: self.sample() for key in KEYS if key[0] == path}
                result = self.matrix(data)
                self.assertEqual(set(result), set(KEYS))
                for key in KEYS:
                    out = result[key]
                    self.check_status(out, PASS if key in data else EMPTY)
                    if key not in data:
                        self.assertEqual((out.n, out.p90_ms, out.target_percent), (0, None, None))

    def test_matrix_unknown_key(self):
        for key in (('T', 'single'), ('Л', 'unknown'), ('Т',), ('same', 'Т')):
            with self.subTest(key=key):
                data = {KEYS[0]: self.sample(), key: self.sample()}
                before = deepcopy(data)
                with self.assertRaises(ValueError):
                    self.matrix(data)
                self.assertEqual(data, before)
