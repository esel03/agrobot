"""R-085: срок от отправки. R-086: однократное решение о связке."""

import unittest


class ReadDeadlineTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.read_deadlines import ReadDeadline, WAIT_PHRASE
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.read_deadlines':
                raise
            self.fail('Отсутствует модуль agrobot/read_deadlines.py')
        self.timer = ReadDeadline
        self.phrase = WAIT_PHRASE

    def assert_status(self, timer, call_id, deadline, state, prompted):
        self.assertEqual(timer.tool_call_id, call_id)
        self.assertEqual(timer.deadline_ms, deadline)
        self.assertEqual(timer.state, state)
        self.assertIs(timer.prompt_emitted, prompted)

    def test_r086_threshold_and_single_prompt(self):
        self.assertEqual(self.phrase, 'Секунду, уточню информацию')
        timer = self.timer('a', 5000)
        self.assert_status(timer, 'a', 8000, 'pending', False)
        for now, expected, prompted in (
            (5999, (), False), (6000, (), False), (6001, ('prompt',), True),
            (6001, (), True), (7000, (), True),
        ):
            self.assertEqual(timer.advance(now), expected)
            self.assert_status(timer, 'a', 8000, 'pending', prompted)

    def test_r086_deferred_prompt(self):
        timer = self.timer('a', 0)
        self.assertEqual(timer.advance(1100, speaking=True), ())
        self.assert_status(timer, 'a', 3000, 'pending', False)
        self.assertEqual(timer.advance(1200, active=False), ())
        self.assert_status(timer, 'a', 3000, 'pending', False)
        self.assertEqual(timer.advance(1300), ('prompt',))
        self.assert_status(timer, 'a', 3000, 'pending', True)

    def test_r085_r086_first_terminal_event_wins(self):
        for event, state, times in (
            ('response', 'completed', (0, 1000, 1100, 1500, 2999)),
            ('cancel', 'cancelled', (0, 1100, 2999)),
        ):
            for now in times:
                with self.subTest(event=event, now=now):
                    timer = self.timer('a', 0)
                    self.assertEqual(timer.advance(now, event=event), (state,))
                    self.assert_status(timer, 'a', 3000, state, False)
                    other = 'cancel' if event == 'response' else 'response'
                    for at, later in ((now, other), (now, event), (2999, 'tick'),
                                      (3000, 'tick'), (3100, 'response')):
                        self.assertEqual(timer.advance(at, event=later), ())
                        self.assert_status(timer, 'a', 3000, state, False)

    def test_r085_deadline_precedes_every_event(self):
        for event in ('response', 'cancel', 'tick'):
            for now in (3000, 3001):
                with self.subTest(event=event, now=now):
                    timer = self.timer('a', 0)
                    self.assertEqual(timer.advance(now, event=event), ('timeout',))
                    self.assert_status(timer, 'a', 3000, 'timed_out', False)
                    for later in ('response', 'cancel', 'tick'):
                        self.assertEqual(timer.advance(now, event=later), ())
                        self.assert_status(timer, 'a', 3000, 'timed_out', False)

    def test_r085_r086_prompt_does_not_restart_timer(self):
        for now, event, result, state in (
            (2999, 'response', 'completed', 'completed'),
            (2999, 'cancel', 'cancelled', 'cancelled'),
            (3000, 'tick', 'timeout', 'timed_out'),
            (3000, 'response', 'timeout', 'timed_out'),
        ):
            with self.subTest(now=now, event=event):
                timer = self.timer('a', 0)
                self.assertEqual(timer.advance(1001), ('prompt',))
                self.assert_status(timer, 'a', 3000, 'pending', True)
                self.assertEqual(timer.advance(now, event=event), (result,))
                self.assertEqual(timer.advance(3001, event='response'), ())
                self.assert_status(timer, 'a', 3000, state, True)

    def test_r085_r086_independent_calls(self):
        first = self.timer('a', 100)
        second = self.timer('b', 600)
        self.assertEqual(first.advance(1101), ('prompt',))
        self.assertEqual(second.advance(1101), ())
        self.assertEqual(first.advance(1200, event='cancel'), ('cancelled',))
        self.assert_status(second, 'b', 3600, 'pending', False)
        self.assertEqual(second.advance(1601), ('prompt',))
        self.assertEqual(second.advance(3100), ())
        self.assertEqual(second.advance(3600), ('timeout',))
        self.assert_status(second, 'b', 3600, 'timed_out', True)
        self.assert_status(first, 'a', 3100, 'cancelled', True)

    def test_r085_custom_timeout_and_blocked_speech(self):
        for duration in (1, 800, 1001, 1800, 3000):
            for flags in ({}, {'speaking': True}, {'active': False}):
                with self.subTest(duration=duration, flags=flags):
                    timer = self.timer('a', 200, timeout_ms=duration)
                    end = 200 + duration
                    self.assertEqual(timer.advance(end - 1, speaking=True), ())
                    self.assert_status(timer, 'a', end, 'pending', False)
                    self.assertEqual(timer.advance(end, **flags), ('timeout',))
                    self.assert_status(timer, 'a', end, 'timed_out', False)

    def test_r085_invalid_constructor(self):
        for field, values in (
            ('tool_call_id', ('', None, 1)),
            ('sent_ms', (-1, 1.5, True, '0', None)),
            ('timeout_ms', (-1, 0, 3001, 1.5, True, '800', None)),
        ):
            for value in values:
                with self.subTest(field=field, value=value):
                    args = {'tool_call_id': 'a', 'sent_ms': 0, field: value}
                    with self.assertRaises(ValueError):
                        self.timer(**args)

    def test_r085_r086_invalid_input_is_atomic(self):
        for now, flags in (
            (-1, {}), (99, {}), (1099, {'event': 'cancel'}),
            (1200.5, {}), ('1200', {}), (None, {}),
            (3100, {'event': 'unknown'}), (1300, {'event': None}),
            (1300, {'active': 1}), (1300, {'speaking': 'no'}),
        ):
            with self.subTest(now=now, flags=flags):
                timer = self.timer('a', 100)
                self.assertEqual(timer.advance(1100), ())
                with self.assertRaises(ValueError):
                    timer.advance(now, **flags)
                self.assert_status(timer, 'a', 3100, 'pending', False)
                with self.assertRaises(ValueError):
                    timer.advance(1099)
                self.assertEqual(timer.advance(1101), ('prompt',))
                self.assertEqual(timer.advance(3100), ('timeout',))

    def test_r085_clock_starts_at_send_and_survives_completion(self):
        timer = self.timer('a', 100)
        with self.assertRaises(ValueError):
            timer.advance(99)
        self.assert_status(timer, 'a', 3100, 'pending', False)
        self.assertEqual(timer.advance(100, event='response'), ('completed',))
        for now, event in ((99, 'tick'), (101, 'unknown')):
            with self.subTest(now=now, event=event):
                with self.assertRaises(ValueError):
                    timer.advance(now, event=event)
                self.assert_status(timer, 'a', 3100, 'completed', False)

    def test_r085_r086_read_only_properties(self):
        for name, value in (('tool_call_id', 'b'), ('deadline_ms', 1),
                            ('state', 'completed'), ('prompt_emitted', True)):
            with self.subTest(name=name):
                timer = self.timer('a', 0)
                with self.assertRaises(AttributeError):
                    setattr(timer, name, value)
                self.assert_status(timer, 'a', 3000, 'pending', False)
