"""V-03, V-04: сверка синтетических свидетельств без сетевых вызовов."""

import unittest
from dataclasses import FrozenInstanceError, fields
from itertools import product
from types import MappingProxyType


def trace(**changes):
    return dict({
        'probe_id': 'probe-z731', 'mode': 'CLOUD_SYNTHETIC', 'purpose': 'plan',
        'provider': 'DeepSeek', 'filter_version': 'filter-x842',
        'export_allowed': True, 'synthetic_verified': True, 'filter_result': 'pass',
        'stub': False, 'sent': True, 'response_checked': True,
    }, **changes)


def counter(sends=1, probe_id='probe-z731'):
    return {'probe_id': probe_id, 'sends': sends}


class CloudProbeEvidenceTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.cloud_probe_evidence import ProbeAssessment, assess_cloud_probe
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.cloud_probe_evidence':
                raise
            self.fail('До DEV отсутствует agrobot/cloud_probe_evidence.py')
        self.assess = assess_cloud_probe
        self.result_type = ProbeAssessment

    def check(self, journal, meter, expected, *markers):
        original = journal.copy(), None if meter is None else meter.copy()
        for attempt in range(2):
            result = self.assess(journal, meter)
            self.assertEqual((journal, meter), original)
            for current, saved in zip((journal, meter), original):
                if current is not None:
                    for key in saved:
                        self.assertIs(type(current[key]), type(saved[key]))
            self.assertIsInstance(result, self.result_type)
            self.assertIs(type(result.status), str)
            self.assertEqual(result.status, expected)
            self.assertIs(type(result.reasons), tuple)
            if expected in ('INVALID', 'BLOCKED'):
                self.assertTrue(result.reasons)
            for code in result.reasons:
                self.assertIs(type(code), str)
                self.assertTrue(code.strip())
                for marker in ('probe-z731', 'filter-x842', *markers):
                    self.assertNotIn(marker.casefold(), code.casefold())
            if attempt == 0:
                first = result.status, result.reasons
            else:
                self.assertEqual((result.status, result.reasons), first)
        return result

    def check_zero_only(self, expected, **labels):
        for sent, checked, sends in product((False, True), (False, True), (0, 1)):
            with self.subTest(sent=sent, checked=checked, sends=sends):
                journal = trace(sent=sent, response_checked=checked, **labels)
                status = 'INVALID' if sent or checked or sends else expected
                self.check(journal, counter(sends), status)

    def test_01_local_stub_is_offline_only_at_zero(self):
        self.check_zero_only('OFFLINE', mode='LOCAL_ONLY', stub=True)

    def test_02_verified_deepseek_purposes(self):
        for purpose in ('plan', 'check', 'clarify'):
            with self.subTest(purpose=purpose):
                result = self.check(MappingProxyType(trace(purpose=purpose)),
                                    MappingProxyType(counter()), 'SYNTHETIC')
                self.assertEqual({f.name for f in fields(result)}, {'status', 'reasons'})
                for name in ('status', 'reasons'):
                    with self.assertRaises(FrozenInstanceError):
                        setattr(result, name, getattr(result, name))

    def test_03_independent_export_blocks(self):
        for labels in ({'export_allowed': False}, {'synthetic_verified': False},
                       {'filter_result': 'deny'}, {'filter_result': 'error'},
                       {'filter_result': 'unknown'}):
            with self.subTest(**labels):
                self.check_zero_only('BLOCKED', **labels)

    def test_04_filtered_lacks_separate_approval(self):
        self.check_zero_only('BLOCKED', mode='CLOUD_FILTERED')

    def test_05_incomplete_or_conflicting_evidence(self):
        for labels, count in (({}, 1), ({'mode': 'LOCAL_ONLY', 'stub': True}, 0),
                              ({'export_allowed': False}, 0), ({'mode': 'CLOUD_FILTERED'}, 0)):
            base = trace(sent=bool(count), response_checked=bool(count), **labels)
            for meter in (None, {}, {'sends': count}, {'probe_id': 'probe-z731'},
                          counter(count, 'foreign-k913'), counter(count, 7),
                          counter(-1), counter(2), counter(None), counter(str(count)),
                          counter(float(count)), counter(bool(count)), counter(1 - count)):
                with self.subTest(labels=labels, meter=meter):
                    self.check(base.copy(), meter, 'INVALID', 'foreign-k913')
            for field, value in base.items():
                with self.subTest(labels=labels, missing=field):
                    partial = base.copy()
                    del partial[field]
                    self.check(partial, counter(count), 'INVALID')
                for bad in ((None, int(value), str(value)) if type(value) is bool
                            else (None, 7, '', '  ')):
                    with self.subTest(labels=labels, field=field, bad=bad):
                        meter = counter(count, bad) if field == 'probe_id' else counter(count)
                        self.check({**base, field: bad}, meter, 'INVALID')
        for sent, checked, sends in product((False, True), (False, True), (0, 1)):
            if not (sent and checked and sends == 1):
                with self.subTest(sent=sent, checked=checked, sends=sends):
                    self.check(trace(sent=sent, response_checked=checked), counter(sends), 'INVALID')

    def test_06_false_success_and_stable_redacted_codes(self):
        for labels in ({'stub': True}, {'response_checked': False}):
            with self.subTest(**labels):
                self.check(trace(**labels), counter(), 'INVALID')
        for field in ('provider', 'mode', 'purpose', 'filter_result'):
            with self.subTest(field=field):
                codes = []
                for marker in ('SentinelA921', 'SentinelB843'):
                    journal = trace(probe_id='id' + marker, filter_version='v' + marker,
                                    **{field: marker})
                    meter = counter(1, 'id' + marker)
                    codes.append(self.check(journal, meter, 'INVALID', marker).reasons)
                self.assertEqual(codes[0], codes[1])
        self.check(trace(), counter(), 'SYNTHETIC')
