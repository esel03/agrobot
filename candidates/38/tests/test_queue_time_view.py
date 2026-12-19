"""R-120, M-16, N-15: представление одного задания, без расчёта допуска."""
import unittest
from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from types import MappingProxyType


ZONE = 'Europe/Moscow'
FIELDS = ('next_check_at', 'checked_at', 'dial_not_before')
JOB = 'job-A-413'
REASON = 'Ожидание-413'
PENDING = 'Проверка ещё не выполнена'


def at(hour, minute):
    return datetime(2026, 1, 1, hour, minute, tzinfo=UTC)


def snapshot():
    return dict(job_id=JOB, reason=REASON, next_check_at=at(9, 15),
                checked_at=at(9, 17), dial_not_before=at(10, 5),
                missing_reasons={}, private='hidden-719')


def expected():
    return {
        'job_id': JOB, 'reason': REASON, 'timezone': ZONE,
        'next_check_at': {'label': 'Проверить задание', 'reason': None,
                          'value': '2026-01-01T12:15:00+03:00'},
        'checked_at': {'label': 'Проверено', 'reason': None,
                       'value': '2026-01-01T12:17:00+03:00'},
        'dial_not_before': {'label': 'Набор не ранее', 'reason': None,
                            'value': '2026-01-01T13:05:00+03:00'},
    }


class QueueTimeViewTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.queue_time_view import build_queue_time_view
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.queue_time_view':
                raise
            self.fail('До DEV отсутствует agrobot/queue_time_view.py')
        self.build = build_queue_time_view

    def view(self, data, want, job=JOB, zone=ZONE):
        before = deepcopy(dict(data))
        result = self.build(data, job_id=job, timezone=zone)
        self.assertEqual(dict(data), before)
        self.assertIsInstance(result, dict)
        self.assertEqual(result, want)
        for field in FIELDS:
            self.assertIsInstance(result[field], dict)
        self.assertEqual(len({id(result[key]) for key in FIELDS}), 3)
        return result

    def reject(self, data, job=JOB, zone=ZONE):
        # Сохраняем сами datetime: копия абстрактного tzinfo не сравнима по UTC.
        before = {k: v if isinstance(v, datetime) else deepcopy(v) for k, v in data.items()}
        with self.assertRaises(ValueError) as caught:
            self.build(data, job_id=job, timezone=zone)
        self.assertEqual(data, before)
        for marker in (JOB, 'job-B-528', REASON, 'hidden-719', PENDING,
                       '2026-01-01', '2026, 1, 1', 'invalid-719'):
            self.assertNotIn(marker, str(caught.exception))

    def test_before_check_3_15_60(self):
        data = snapshot()
        data.update(checked_at=None, missing_reasons={'checked_at': PENDING})
        want = expected()
        want['checked_at'].update(value=None, reason=PENDING)
        self.view(MappingProxyType(data), want)

    def test_late_check_3_15_60_in_either_order(self):
        for first in (True, False):
            with self.subTest(pending_first=first):
                for pending in (first, not first):
                    data, want = snapshot(), expected()
                    if pending:
                        data.update(checked_at=None, missing_reasons={'checked_at': PENDING})
                        want['checked_at'].update(value=None, reason=PENDING)
                    self.view(data, want)

    def test_equal_but_separate_5_7_30(self):
        data, want = snapshot(), expected()
        data.update(next_check_at=at(9, 7), checked_at=at(9, 7), dial_not_before=at(9, 35))
        want['next_check_at']['value'] = '2026-01-01T12:07:00+03:00'
        want['checked_at']['value'] = '2026-01-01T12:07:00+03:00'
        want['dial_not_before']['value'] = '2026-01-01T12:35:00+03:00'
        self.view(data, want)

    def test_unknown_deadlines_and_independent_reasons(self):
        reasons = ('Нет назначения', PENDING, 'Срок неизвестен: нужна сверка')
        for absent in [(key,) for key in FIELDS] + [FIELDS]:
            with self.subTest(absent=absent):
                data, want = snapshot(), expected()
                for key, reason in zip(FIELDS, reasons):
                    if key in absent:
                        data[key] = None
                        data['missing_reasons'][key] = reason
                        want[key].update(value=None, reason=reason)
                self.view(data, want)

    def test_other_job_rejected_then_isolated(self):
        job = 'job-B-528'
        self.reject(snapshot(), job)
        data, want = snapshot(), expected()
        data.update(job_id=job, reason='Сверка Б', checked_at=at(9, 22))
        want.update(job_id=job, reason='Сверка Б')
        want['checked_at']['value'] = '2026-01-01T12:22:00+03:00'
        result = self.view(data, want, job)
        self.view(snapshot(), expected())
        self.assertEqual(result, want)
        self.view(data, want, job)

    def test_local_midnight_and_precision(self):
        data, want = snapshot(), expected()
        data['checked_at'] = at(21, 0).replace(second=1, microsecond=123456)
        want['checked_at']['value'] = '2026-01-02T00:00:01.123456+03:00'
        self.view(data, want)
        want['timezone'] = 'UTC'
        for key, value in zip(FIELDS, ('09:15:00', '21:00:01.123456', '10:05:00')):
            want[key]['value'] = '2026-01-01T' + value + '+00:00'
        self.view(data, want, zone='UTC')

    def test_invalid_zones(self):
        for zone in ('Unknown/invalid-719', '', ' ', None, 42, '../UTC'):
            with self.subTest(zone=zone):
                self.reject(snapshot(), zone=zone)

    def test_invalid_times(self):
        for key in FIELDS:
            for bad in (datetime(2026, 1, 1), 'invalid-719', 0, False,
                        datetime.max.replace(tzinfo=UTC),
                        at(9, 0).replace(tzinfo=timezone(timedelta(hours=3))),
                        at(9, 0).replace(tzinfo=timezone(-timedelta(minutes=1)))):
                with self.subTest(field=key, bad=bad):
                    data = snapshot()
                    data[key] = bad
                    self.reject(data)

    def test_missing_required_keys(self):
        for key in (*FIELDS, 'job_id', 'reason', 'missing_reasons'):
            with self.subTest(key=key):
                data = snapshot()
                del data[key]
                self.reject(data)
                self.view(snapshot(), expected())

    def test_invalid_identifiers_and_reason(self):
        for key in ('request', 'job_id', 'both', 'reason'):
            for bad in ('', '  ', None, 42):
                with self.subTest(key=key, bad=bad):
                    data = snapshot()
                    if key != 'request':
                        data['job_id' if key == 'both' else key] = bad
                    self.reject(data, bad if key in ('request', 'both') else JOB)

    def test_none_without_own_reason(self):
        for key in FIELDS:
            for reasons in ({}, {'other': PENDING}, {key: ''}, {key: '  '},
                            {key: None}, {key: 42}):
                with self.subTest(field=key, reasons=reasons):
                    data = snapshot()
                    data[key] = None
                    data['missing_reasons'] = reasons
                    self.reject(data)
                    self.view(snapshot(), expected())

    def test_invalid_missing_reasons_container(self):
        for bad in (None, [], 'invalid-719', 42):
            with self.subTest(bad=bad):
                data = snapshot()
                data['missing_reasons'] = bad
                self.reject(data)

    def test_repeat_without_aliases_or_input_changes(self):
        data = snapshot()
        first = self.view(data, expected())
        second = self.view(data, expected())
        self.assertIsNot(first, second)
        for key in FIELDS:
            self.assertIsNot(first[key], second[key])
            first[key]['value'] = None
        first['reason'] = 'Изменено'
        self.assertEqual(second, expected())
        self.assertEqual(data, snapshot())
        self.view(data, expected())

    def test_invalid_tzinfo_error(self):
        """QA101, M-16: invalid-tzinfo-error — нейтральный отказ и повтор."""
        for key in FIELDS:
            with self.subTest(field=key):
                data = snapshot()
                data[key] = datetime(2026, 1, 1, tzinfo=tzinfo())
                self.reject(data)
                self.view(snapshot(), expected())
