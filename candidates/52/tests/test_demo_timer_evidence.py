"""N-20, R-129: экран 2 и независимый журнал НТ4, опыты E21."""

from copy import deepcopy
from itertools import product
import unittest


# Минуты, срок МСК/UTC, граница МСК/UTC, общая пауза МСК/UTC, секунда до границы UTC.
E21 = {
    'standard': ((3, 15, 60), '12:15', '09:15', '13:05', '10:05', '12:08', '09:08', '10:04:59'),
    'changed': ((5, 7, 30), '12:07', '09:07', '12:35', '09:35', '12:10', '09:10', '09:34:59'),
}
SCENARIOS = (*E21, 'banned')
IDENTITY = dict(job_id='job-B', conflict_id='conflict-B', plan_version=4, settings_version=7)
CODES = set('invalid_input identity settings deadline check boundary decision cancellation early_dial duplicate order'.split())
DATE = '2026-04-14'


def local(clock):
    return f'{DATE}T{clock}:00+03:00'


def utc(clock):
    return f'{DATE}T{clock}:00Z'


def event(kind, at, **fields):
    return dict(IDENTITY, kind=kind, at=at, **fields)


def sample(scenario):
    banned = scenario == 'banned'
    minutes, due, due_z, bound, bound_z, *_ = E21['standard' if banned else scenario]
    screen = dict(IDENTITY, minutes=list(minutes), zone='Europe/Moscow',
                  next_check_at=local(due), checked_at=None if banned else local(due),
                  dial_not_before=None if banned else local(bound),
                  reason=None if banned else 'wait', limiter=None if banned else 'cross_campaign',
                  job_active=not banned, timer_active=False)
    events = [event('conflict', utc('09:00'), minutes=list(minutes), next_check_at=utc(due_z))]
    if banned:
        events.extend([event('ban', utc('09:06')), event('cancelled', utc('09:06'))])
    else:
        events.append(event('checked', utc(due_z), next_check_at=utc(due_z),
                            dial_not_before=utc(bound_z), reason='wait', limiter='cross_campaign'))
    return screen, events


class TimerEvidenceTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.demo_timer_evidence import compare_timer_evidence
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.demo_timer_evidence':
                raise
            self.fail('До DEV отсутствует agrobot/demo_timer_evidence.py')
        self.compare = compare_timer_evidence

    def result(self, scenario, screen, events):
        args = scenario, screen, events
        before = deepcopy(args)
        codes = self.compare(*args)
        self.assertEqual(args, before)
        self.assertIsInstance(codes, tuple)
        self.assertEqual(codes, tuple(sorted(set(codes))))
        self.assertLessEqual(set(codes), CODES)
        self.assertEqual(self.compare(*args), codes)
        self.assertEqual(args, before)
        return codes

    def test_01_standard(self):
        self.assertEqual(self.result('standard', *sample('standard')), ())

    def test_02_changed(self):
        self.assertEqual(self.result('changed', *sample('changed')), ())

    def test_03_no_checked_event(self):
        for name in E21:
            with self.subTest(name=name):
                screen, events = sample(name)
                self.assertIn('check', self.result(name, screen, events[:1]))

    def test_03_missing_check_null(self):
        for name, journal, mode in product(E21, ('own', 'foreign', 'none'), ('null', 'absent')):
            with self.subTest(name=name, journal=journal, mode=mode):
                screen, events = sample(name)
                screen['checked_at'] = None
                if mode == 'absent':
                    del screen['checked_at']
                if journal == 'none':
                    events.pop()
                elif journal == 'foreign':
                    events[1]['job_id'] = 'other'
                self.assertIn('check', self.result(name, screen, events))

    def test_04_actual_not_assignment(self):
        for name, target in product(E21, ('screen', 'journal', 'both')):
            with self.subTest(name=name, target=target):
                screen, events = sample(name)
                if target != 'journal':
                    screen['checked_at'] = screen['checked_at'].replace(':00+', ':01+')
                if target != 'screen':
                    events[1]['at'] = events[1]['at'].replace(':00Z', ':01Z')
                self.assertIn('check', self.result(name, screen, events))

    def test_04_deadline(self):
        for name, target in product(E21, ('screen', 'conflict', 'checked', 'all')):
            with self.subTest(name=name, target=target):
                screen, events = sample(name)
                for key, row in zip(('screen', 'conflict', 'checked'), (screen, *events)):
                    if target in (key, 'all'):
                        row['next_check_at'] = local('12:16') if key == 'screen' else utc('09:16')
                self.assertIn('deadline', self.result(name, screen, events))

    def test_05_pause_not_boundary(self):
        for name, target in product(E21, ('screen', 'journal', 'both')):
            with self.subTest(name=name, target=target):
                screen, events = sample(name)
                if target != 'journal':
                    screen['dial_not_before'] = local(E21[name][5])
                if target != 'screen':
                    events[1]['dial_not_before'] = utc(E21[name][6])
                self.assertIn('boundary', self.result(name, screen, events))

    def test_06_dial_threshold(self):
        for name, early in product(E21, (True, False)):
            with self.subTest(name=name, early=early):
                screen, events = sample(name)
                at = f'{DATE}T{E21[name][7]}Z' if early else utc(E21[name][4])
                events.append(event('dial', at))
                self.assertEqual('early_dial' in self.result(name, screen, events), early)

    def test_07_banned(self):
        self.assertEqual(self.result('banned', *sample('banned')), ())

    def test_07_immediate_cancellation(self):
        for case in ('ban', 'cancelled', 'silent', 'late', 'foreign', 'timer_active', 'job_active', 'checked', 'dial'):
            with self.subTest(case=case):
                screen, events = sample('banned')
                if case in ('ban', 'cancelled', 'silent'):
                    events = [e for e in events if e['kind'] == 'conflict' or case not in ('silent', e['kind'])]
                elif case == 'late':
                    events[-1]['at'] = f'{DATE}T09:06:01Z'
                elif case == 'foreign':
                    events[-1]['job_id'] = 'other'
                elif case == 'checked':
                    events.append(sample('standard')[1][1])
                elif case == 'dial':
                    events.append(event('dial', utc('10:05')))
                else:
                    screen[case] = True
                self.assertIn('cancellation', self.result('banned', screen, events))

    def test_08_foreign_job(self):
        for name, position in product(E21, ('only', 'before', 'after')):
            with self.subTest(name=name, position=position):
                screen, events = sample(name)
                other = dict(events[1], job_id='other', reason='unrelated')
                if position == 'only':
                    events[1] = other
                    self.assertIn('check', self.result(name, screen, events))
                else:
                    events.insert(1 if position == 'before' else 2, other)
                    events.append(dict(event('dial', utc('09:20')), job_id='other'))
                    self.assertEqual(self.result(name, screen, events), ())

    def test_08_identity(self):
        for name, key, index in product(SCENARIOS, ('conflict_id', 'plan_version', 'settings_version'), (0, 1, 2)):
            with self.subTest(name=name, key=key, index=index):
                screen, events = sample(name)
                (screen, *events)[index][key] = 'other' if key == 'conflict_id' else 99
                self.assertIn('identity', self.result(name, screen, events))

    def test_08_duplicate(self):
        for name, kind in product(E21, ('conflict', 'checked', 'contradictory')):
            with self.subTest(name=name, kind=kind):
                screen, events = sample(name)
                index = 0 if kind == 'conflict' else 1
                extra = deepcopy(events[index])
                if kind == 'contradictory':
                    extra['limiter'] = 'different'
                events.insert(index + 1, extra)
                self.assertIn('duplicate', self.result(name, screen, events))

    def test_08_order(self):
        for name in SCENARIOS:
            with self.subTest(name=name):
                screen, events = sample(name)
                events[-2:] = reversed(events[-2:])
                self.assertIn('order', self.result(name, screen, events))

    def test_settings(self):
        for name, target, i in product(SCENARIOS, ('screen', 'journal', 'both'), range(3)):
            with self.subTest(name=name, target=target, i=i):
                screen, events = sample(name)
                if target != 'journal':
                    screen['minutes'][i] += 1
                if target != 'screen':
                    events[0]['minutes'][i] += 1
                self.assertIn('settings', self.result(name, screen, events))

    def test_decision(self):
        for name, key in product(E21, ('reason', 'limiter', 'timer_active', 'job_active')):
            with self.subTest(name=name, key=key):
                screen, events = sample(name)
                screen[key] = not screen[key] if key.endswith('_active') else 'different'
                self.assertIn('decision', self.result(name, screen, events))

    def test_09_time_zones(self):
        for name, case in product(SCENARIOS, ('naive_screen', 'naive_log', 'zone', 'offset', 'log_offset')):
            with self.subTest(name=name, case=case):
                screen, events = sample(name)
                if case == 'naive_screen':
                    screen['next_check_at'] = screen['next_check_at'][:-6]
                elif case == 'naive_log':
                    events[0]['at'] = events[0]['at'][:-1]
                elif case == 'zone':
                    screen['zone'] = 'Europe/Paris'
                elif case == 'offset':
                    screen['next_check_at'] = events[0]['next_check_at']
                else:
                    events[0]['at'] = local('12:00')
                self.assertIn('invalid_input', self.result(name, screen, events))

    def test_invalid_input(self):
        screen, events = sample('standard')
        for name, view, log in [('unknown', screen, events), ('standard', None, events),
                                ('standard', screen, {}), ('standard', screen, [None]),
                                ('standard', screen, events + [event('unknown', utc('10:00'))])]:
            with self.subTest(name=name, view=type(view), log=type(log), first=bool(log and log[0])):
                self.assertIn('invalid_input', self.result(name, view, log))

    def test_required_fields(self):
        for index, row in enumerate((sample('standard')[0], *sample('standard')[1])):
            for key, value in product(row, (None, ' ')):
                with self.subTest(index=index, key=key, value=value):
                    screen, events = sample('standard')
                    (screen, *events)[index][key] = value
                    self.assertTrue(self.result('standard', screen, events))

    def test_fractional_seconds(self):
        for name, case in product(E21, ('screen', 'journal', 'both', 'boundary', 'before', 'equal', 'zero')):
            with self.subTest(name=name, case=case):
                screen, events = sample(name)
                if case in ('screen', 'both', 'zero'):
                    fraction = '.000000000' if case == 'zero' else '.000000001'
                    screen['checked_at'] = screen['checked_at'].replace('+', fraction + '+')
                if case in ('journal', 'both'):
                    events[1]['at'] = events[1]['at'].replace('Z', '.000000001Z')
                if case == 'boundary':
                    events[1]['dial_not_before'] = events[1]['dial_not_before'].replace('Z', '.000000001Z')
                if case in ('before', 'equal'):
                    at = f'{DATE}T{E21[name][7]}.999999999Z' if case == 'before' else utc(E21[name][4]).replace('Z', '.000000000Z')
                    events.append(event('dial', at))
                codes = self.result(name, screen, events)
                if case == 'equal':
                    self.assertNotIn('early_dial', codes)
                elif case == 'zero':
                    self.assertEqual(codes, ())
                else:
                    self.assertIn({'boundary': 'boundary', 'before': 'early_dial'}.get(case, 'check'), codes)

    def test_missing_check_null_incomplete_screen(self):
        fields = ('dial_not_before', 'reason', 'limiter', 'next_check_at')
        for name, key, remove, foreign in product(E21, fields, (True, False), (True, False)):
            with self.subTest(name=name, key=key, remove=remove, foreign=foreign):
                screen, events = sample(name)
                checked = events.pop()
                if foreign:
                    events.append(dict(checked, job_id='other'))
                screen['checked_at'] = None
                if remove:
                    del screen[key]
                else:
                    screen[key] = None
                codes = self.result(name, screen, events)
                self.assertLessEqual({'check', 'invalid_input'}, set(codes))

    def test_iso_week_date(self):
        valid = (DATE, '20260414', '2026-W16-2', '2026W162')
        invalid = ('2026-W54-2', '2026-W16-9', '2026W542', '2026W169')
        pairs = [*product(valid, repeat=2), *product(invalid, [DATE]), *product([DATE], invalid)]
        for name, view_date, log_date in product(SCENARIOS, valid, valid):
            with self.subTest(name=name, view_date=view_date, log_date=log_date):
                self.check_dates(name, view_date, log_date, True)
        for name, (view_date, log_date) in product(SCENARIOS, pairs):
            if view_date in invalid or log_date in invalid:
                with self.subTest(name=name, view_date=view_date, log_date=log_date):
                    self.check_dates(name, view_date, log_date, False)

    def check_dates(self, name, view_date, log_date, valid):
        screen, events = sample(name)
        for row in (screen, *events):
            for key, value in row.items():
                if isinstance(value, str) and value.startswith(DATE):
                    row[key] = value.replace(DATE, view_date if row is screen else log_date)
        codes = self.result(name, screen, events)
        if valid:
            self.assertEqual(codes, ())
        else:
            self.assertIn('invalid_input', codes)


class JournalZoneTests(unittest.TestCase):
    setUp = TimerEvidenceTests.setUp
    result = TimerEvidenceTests.result

    def test_journal_zone_alias(self):
        for scenario, shared in product(SCENARIOS, (False, True)):
            with self.subTest(scenario=scenario, shared=shared):
                screen, events = sample(scenario)
                screen.update(kind='conflict', at=local('12:00'))
                events[0] = screen if shared else deepcopy(screen)
                codes = self.result(scenario, screen, events)
                self.assertEqual(events[0] is screen, shared)
                self.assertIn('invalid_input', codes)
