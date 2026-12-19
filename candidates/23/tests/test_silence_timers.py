"""R-072: тишина после вопроса. R-073: отдельный машинный участок."""

import unittest


class SilenceTimersTests(unittest.TestCase):
    reasons = ('hangup_silence', 'hangup_machine')

    def setUp(self):
        try:
            from agrobot.silence_timers import SilenceTimers
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.silence_timers':
                raise
            self.fail('До DEV отсутствует модуль agrobot/silence_timers.py')
        self.factory = SilenceTimers

    def arm(self, timer, reason, start=0):
        if reason == 'hangup_silence':
            self.assertIsNone(timer.handle('question_delivered', start))
        else:
            self.assertIsNone(timer.handle('machine_confirmed', start, segment_start_ms=start))

    def test_01_silence_from_delivered_question(self):
        timer = self.factory()
        self.assertIsNone(timer.handle('answered', 0))
        self.assertIsNone(timer.handle('tick', 9000))
        self.assertIsNone(timer.handle('question_delivered', 9000))
        self.assertIsNone(timer.handle('tick', 16990))
        self.assertIsNone(timer.handle('tick', 17000))
        self.assertEqual(timer.handle('tick', 17010), 'hangup_silence')

    def test_02_machine_from_segment_start(self):
        for confirmed in (5000, 11010):
            with self.subTest(confirmed=confirmed):
                timer = self.factory()
                self.assertIsNone(timer.handle('answered', 0))
                self.assertIsNone(timer.handle('machine_confirmed', confirmed, segment_start_ms=3000))
                if confirmed == 5000:
                    self.assertIsNone(timer.handle('tick', 11000))
                self.assertEqual(timer.handle('tick', 11010), 'hangup_machine')

    def test_03_strict_threshold(self):
        for threshold in (7000, 8123, 10000):
            for reason in self.reasons:
                with self.subTest(threshold=threshold, reason=reason):
                    timer = self.factory(threshold_ms=threshold)
                    self.arm(timer, reason)
                    self.assertIsNone(timer.handle('tick', threshold - 1))
                    self.assertIsNone(timer.handle('tick', threshold))
                    self.assertEqual(timer.handle('tick', threshold + 1), reason)

    def test_03_invalid_threshold(self):
        for value in (6999, 10001, True, False, 8000.0, '8000', None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.factory(value)

    def test_04_exclusions_require_new_question(self):
        for event in ('own_speech', 'api_wait', 'intra_phrase_pause'):
            with self.subTest(event=event):
                timer = self.factory()
                self.arm(timer, 'hangup_silence')
                self.assertIsNone(timer.handle(event, 4000))
                self.assertIsNone(timer.handle('tick', 20000))
                self.assertIsNone(timer.handle('question_delivered', 21000))
                self.assertIsNone(timer.handle('tick', 29000))
                self.assertEqual(timer.handle('tick', 29001), 'hangup_silence')

    def test_05_human_cancels_before_tick(self):
        for reason in self.reasons:
            for when in (4000, 8001):
                with self.subTest(reason=reason, when=when):
                    timer = self.factory()
                    self.arm(timer, reason)
                    self.assertIsNone(timer.handle('human_speech', when))
                    self.assertIsNone(timer.handle('tick', 8001))
                    self.assertIsNone(timer.handle('tick', 20000))
                    self.arm(timer, 'hangup_silence', 20000)
                    self.assertEqual(timer.handle('tick', 28001), 'hangup_silence')

    def test_06_machine_replaces_silence_without_extension(self):
        timer = self.factory()
        self.arm(timer, 'hangup_silence')
        for now in (5000, 7000):
            self.assertIsNone(timer.handle('machine_confirmed', now, segment_start_ms=3000))
        for now in (8000, 8001, 11000):
            self.assertIsNone(timer.handle('tick', now))
        self.assertEqual(timer.handle('tick', 11001), 'hangup_machine')

    def test_07_review_clears_timers(self):
        for event in ('delivery_unknown', 'machine_uncertain'):
            for reason in self.reasons:
                with self.subTest(event=event, reason=reason):
                    timer = self.factory()
                    self.arm(timer, reason)
                    self.assertEqual(timer.handle(event, 8001), 'review')
                    self.assertIsNone(timer.handle('tick', 8001))
                    self.assertIsNone(timer.handle('tick', 20000))
                    self.arm(timer, reason, 20000)
                    self.assertEqual(timer.handle('tick', 28001), reason)

    def test_08_terminal_events_are_final(self):
        for reason in self.reasons:
            for ended in (False, True):
                with self.subTest(reason=reason, ended=ended):
                    timer = self.factory()
                    self.arm(timer, reason)
                    if ended:
                        self.assertIsNone(timer.handle('ended', 7999))
                    else:
                        self.assertEqual(timer.handle('tick', 8001), reason)
                    for event in ('tick', 'human_speech', 'delivery_unknown', 'machine_uncertain', 'answered'):
                        self.assertIsNone(timer.handle(event, 8001))
                    for start, next_reason in zip((9000, 18000), self.reasons):
                        self.arm(timer, next_reason, start)
                        self.assertIsNone(timer.handle('tick', start + 8001))
                    self.assertIsNone(timer.handle('ended', 27000))

    def test_08_calls_are_independent(self):
        first = self.factory(7000)
        second = self.factory(10000)
        self.arm(first, 'hangup_machine', 3000)
        self.arm(second, 'hangup_silence')
        self.assertEqual(first.handle('tick', 10001), 'hangup_machine')
        self.assertIsNone(second.handle('tick', 10000))
        self.assertEqual(second.handle('tick', 10001), 'hangup_silence')

    def test_09_invalid_input_preserves_deadline_and_clock(self):
        cases = (
            ('unknown', 9000, {}),
            ('human_speech', 0, {}),
            ('human_speech', True, {}),
            ('human_speech', 2.0, {}),
            ('human_speech', '2', {}),
            ('human_speech', None, {}),
            ('machine_confirmed', 9000, {}),
            *(('machine_confirmed', 9000, {'segment_start_ms': start})
              for start in (None, -1, 9001, True, False, 2.0, '2')),
        )
        for reason in self.reasons:
            for event, now, kwargs in cases:
                with self.subTest(reason=reason, event=event, now=now, kwargs=kwargs):
                    timer = self.factory()
                    self.arm(timer, reason)
                    self.assertIsNone(timer.handle('tick', 1))
                    with self.assertRaises(ValueError):
                        timer.handle(event, now, **kwargs)
                    self.assertIsNone(timer.handle('tick', 1))
                    self.assertIsNone(timer.handle('tick', 8000))
                    self.assertEqual(timer.handle('tick', 8001), reason)

    def test_09_invalid_initial_time(self):
        for now in (-1, False, True, 0.0):
            with self.subTest(now=now):
                timer = self.factory()
                with self.assertRaises(ValueError):
                    timer.handle('question_delivered', now)
                self.assertIsNone(timer.handle('tick', 0))
                self.assertIsNone(timer.handle('tick', 9000))
