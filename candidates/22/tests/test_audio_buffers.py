"""V-18: independent bounded queues. V-21: playback on virtual time."""

import unittest


class AudioBuffersTest(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.audio_buffers import AudioBuffers, BufferStats, Frame
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.audio_buffers':
                raise
            self.fail('До DEV отсутствует agrobot/audio_buffers.py')
        self.buffers = AudioBuffers
        self.stats_type = BufferStats
        self.frame_type = Frame

    def frame(self, number, duration=20):
        return self.frame_type(number, bytes([number, 0]), duration)

    def check_frame(self, actual, expected):
        self.assertIsInstance(actual, self.frame_type)
        self.assertEqual((actual.sequence, actual.pcm, actual.duration_ms),
                         (expected.sequence, expected.pcm, expected.duration_ms))

    def check_stats(self, queue, direction, now, count=0, ms=0, age=None,
                    stalled=False, drops=0, loss=None):
        stats = queue.stats(direction, now)
        self.assertIsInstance(stats, self.stats_type)
        self.assertEqual((stats.queued_frames, stats.queued_ms, stats.oldest_age_ms,
                          stats.dropped_frames, stats.last_loss_range),
                         (count, ms, age, drops, loss))
        self.assertIs(stats.stalled, stalled)
        return stats

    def test_v18_01_exact_capacity_fifo_and_slot_reuse(self):
        for direction in ('rx', 'tx'):
            with self.subTest(direction=direction):
                q = self.buffers(2, 40, 100)
                pop = q.pop_rx if direction == 'rx' else q.pop_tx
                first, second, third, fourth = map(self.frame, (0, 1, 2, 3))
                self.assertIs(q.push(direction, first, 0), True)
                self.assertIs(q.push(direction, second, 4), True)
                self.assertIs(q.push(direction, third, 5), False)
                self.check_stats(q, direction, 5, 2, 40, 5, False, 1, (2, 2))
                self.check_frame(pop(5), first)
                self.check_stats(q, direction, 5, 1, 20, 1, False, 1, (2, 2))
                self.assertIs(q.push(direction, fourth, 5), True)
                step = 0 if direction == 'rx' else 20
                self.check_frame(pop(5 + step), second)
                self.check_frame(pop(5 + 2 * step), fourth)
                self.assertIsNone(pop(100))
                self.check_stats(q, direction, 100, drops=1, loss=(2, 2))

    def test_v18_02_independent_limits(self):
        for direction in ('rx', 'tx'):
            for size, limit, duration, excess in ((3, 40, 30, 20), (1, 100, 10, 10),
                                                  (3, 40, 30, 11)):
                with self.subTest(direction=direction, size=size, excess=excess):
                    q = self.buffers(size, limit, 100)
                    first = self.frame(1, duration)
                    self.assertIs(q.push(direction, first, 0), True)
                    self.assertIs(q.push(direction, self.frame(2, excess), 1), False)
                    self.check_stats(q, direction, 1, 1, duration, 1, False, 1, (2, 2))
                    pop = q.pop_rx if direction == 'rx' else q.pop_tx
                    self.check_frame(pop(1), first)
                    self.assertIsNone(pop(101))

    def test_v18_02_oversized_first_frame(self):
        for direction in ('rx', 'tx'):
            with self.subTest(direction=direction):
                q = self.buffers(1, 1, 1)
                self.assertIs(q.push(direction, self.frame(0, 2), 0), False)
                self.check_stats(q, direction, 10, drops=1, loss=(0, 0))
                self.assertIs(q.push(direction, self.frame(1, 1), 10), True)
                self.check_stats(q, direction, 10, 1, 1, 0, False, 1, (0, 0))

    def test_v18_03_loss_runs(self):
        for direction in ('rx', 'tx'):
            with self.subTest(direction=direction):
                q = self.buffers(1, 100, 100)
                first = self.frame(4)
                self.assertIs(q.push(direction, first, 0), True)
                for n, drops, loss in ((5, 1, (5, 5)), (6, 2, (5, 6)), (8, 3, (8, 8))):
                    self.assertIs(q.push(direction, self.frame(n), n), False)
                    self.check_stats(q, direction, n, 1, 20, n, False, drops, loss)
                self.check_stats(q, direction, 100, 1, 20, 100, True, 3, (8, 8))
                self.check_frame((q.pop_rx if direction == 'rx' else q.pop_tx)(100), first)

    def test_v18_04_session_and_direction_isolation(self):
        for blocked in ('tx', 'rx'):
            with self.subTest(blocked=blocked):
                other = 'rx' if blocked == 'tx' else 'tx'
                a = self.buffers(1, 20, 100)
                b = self.buffers(1, 20, 100)
                self.assertIs(a.push(blocked, self.frame(1), 0), True)
                self.assertIs(a.push(blocked, self.frame(2), 1), False)
                self.assertIs(a.push(other, self.frame(3), 99), True)
                self.check_stats(a, other, 100, 1, 20, 1)
                self.check_frame((a.pop_rx if other == 'rx' else a.pop_tx)(100), self.frame(3))
                for direction, pop, n in (('rx', b.pop_rx, 4), ('tx', b.pop_tx, 5)):
                    self.check_stats(b, direction, 0)
                    self.assertIs(b.push(direction, self.frame(n), 0), True)
                    self.check_stats(b, direction, 0, 1, 20, 0)
                    self.check_frame(pop(0), self.frame(n))
                    self.check_stats(b, direction, 0)
                self.check_stats(a, other, 100)
                self.check_stats(a, blocked, 100, 1, 20, 100, True, 1, (2, 2))
                self.check_frame((a.pop_rx if blocked == 'rx' else a.pop_tx)(100), self.frame(1))

    def test_v18_05_stall_progress_and_refill(self):
        for direction in ('rx', 'tx'):
            with self.subTest(direction=direction):
                q = self.buffers(2, 40, 100)
                pop = q.pop_rx if direction == 'rx' else q.pop_tx
                self.assertIs(q.push(direction, self.frame(1), 0), True)
                self.assertIs(q.push(direction, self.frame(2), 99), True)
                self.check_stats(q, direction, 99, 2, 40, 99)
                self.check_stats(q, direction, 100, 2, 40, 100, True)
                self.check_frame(pop(100), self.frame(1))
                self.check_stats(q, direction, 100, 1, 20, 1)
                self.check_stats(q, direction, 199, 1, 20, 100)
                self.check_stats(q, direction, 200, 1, 20, 101, True)
                self.check_frame(pop(200), self.frame(2))
                self.check_stats(q, direction, 500)
                self.assertIs(q.push(direction, self.frame(3), 500), True)
                self.check_stats(q, direction, 599, 1, 20, 99)
                self.check_stats(q, direction, 600, 1, 20, 100, True)

    def test_v21_06_07_actual_playback_deadlines(self):
        for schedule in (((0, 1), (19, None), (20, 2), (100, 3)),
                         ((0, 1), (100, 2), (100, None), (119, None), (120, 3))):
            with self.subTest(schedule=schedule):
                q = self.buffers(3, 60, 200)
                for n in (1, 2, 3):
                    self.assertIs(q.push('tx', self.frame(n), 0), True)
                left = 3
                for now, expected in schedule:
                    actual = q.pop_tx(now)
                    if expected is None:
                        self.assertIsNone(actual)
                    else:
                        self.check_frame(actual, self.frame(expected))
                        left -= 1
                    self.check_stats(q, 'tx', now, left, left * 20, now if left else None)
                self.assertIsNone(q.pop_tx(300))

    def test_v18_v21_refill_keeps_deadline_and_early_poll_is_not_progress(self):
        q = self.buffers(2, 60, 10)
        self.assertIs(q.push('tx', self.frame(1, 30), 0), True)
        self.check_frame(q.pop_tx(5), self.frame(1, 30))
        self.assertIs(q.push('tx', self.frame(2, 7), 8), True)
        self.assertIsNone(q.pop_tx(17))
        self.check_stats(q, 'tx', 18, 1, 7, 10, True)
        self.assertIs(q.push('tx', self.frame(3), 19), True)
        self.assertIsNone(q.pop_tx(34))
        self.check_stats(q, 'tx', 34, 2, 27, 26, True)
        self.check_frame(q.pop_tx(35), self.frame(2, 7))
        self.assertIsNone(q.pop_tx(41))
        self.check_frame(q.pop_tx(42), self.frame(3))

    def test_v18_v21_08_empty(self):
        q = self.buffers(1, 20, 1)
        for now in (0, 0, 500):
            self.assertIsNone(q.pop_rx(now))
            self.assertIsNone(q.pop_tx(now))
            for direction in ('rx', 'tx'):
                self.check_stats(q, direction, now)

    def test_v18_08_invalid_limits(self):
        for index in range(3):
            for value in (0, -1, True, 1.0, '1', None):
                with self.subTest(index=index, value=value):
                    args = [2, 40, 100]
                    args[index] = value
                    with self.assertRaises(ValueError):
                        self.buffers(*args)

    def test_v18_08_invalid_frame(self):
        for index, values in enumerate(((-1, True, 1.0, '1', None),
                                        (b'', 'x', bytearray(b'x'), 1, None),
                                        (0, -1, True, 1.0, '1', None))):
            for value in values:
                with self.subTest(index=index, value=value):
                    args = [0, b'x', 1]
                    args[index] = value
                    with self.assertRaises(ValueError):
                        self.frame_type(*args)

    def test_v18_immutable_frame_and_snapshot(self):
        q = self.buffers(1, 20, 10)
        frame = self.frame(0)
        self.assertIs(q.push('rx', frame, 0), True)
        snapshot = self.check_stats(q, 'rx', 1, 1, 20, 1)
        for obj, fields in ((frame, ('sequence', 'pcm', 'duration_ms')),
                            (snapshot, ('queued_frames', 'queued_ms', 'oldest_age_ms',
                                        'stalled', 'dropped_frames', 'last_loss_range'))):
            for field in fields:
                with self.subTest(field=field), self.assertRaises((AttributeError, TypeError)):
                    setattr(obj, field, getattr(obj, field))
        self.assertIs(q.push('rx', self.frame(1), 10), False)
        self.check_frame(q.pop_rx(10), self.frame(0))
        self.assertEqual((snapshot.queued_frames, snapshot.queued_ms, snapshot.oldest_age_ms,
                          snapshot.stalled, snapshot.dropped_frames, snapshot.last_loss_range),
                         (1, 20, 1, False, 0, None))

    def test_v18_v21_08_invalid_arguments_do_not_commit_time_or_mutate(self):
        for method, values in (('push', ('bad', '', None, [])),
                               ('stats', ('bad', '', None, [])),
                               ('frame', (None, b'x', (1, b'x', 20)))):
            for value in values:
                with self.subTest(method=method, value=value):
                    q = self.buffers(1, 20, 10)
                    self.assertIs(q.push('rx', self.frame(1), 0), True)
                    self.assertIs(q.push('tx', self.frame(2), 0), True)
                    with self.assertRaises(ValueError):
                        if method == 'stats':
                            q.stats(value, 100)
                        elif method == 'frame':
                            q.push('rx', value, 100)
                        else:
                            q.push(value, self.frame(3), 100)
                    self.check_stats(q, 'rx', 1, 1, 20, 1)
                    self.check_stats(q, 'tx', 1, 1, 20, 1)
                    self.check_frame(q.pop_rx(1), self.frame(1))
                    self.check_frame(q.pop_tx(1), self.frame(2))

    def test_v18_v21_08_invalid_time_and_rollback(self):
        for method in ('push', 'pop_rx', 'pop_tx', 'stats'):
            for now in (-1, 4, 6.0, '6', None, True):
                with self.subTest(method=method, now=now):
                    q = self.buffers(2, 40, 10)
                    self.assertIs(q.push('rx', self.frame(1), 0), True)
                    self.assertIs(q.push('tx', self.frame(2), 0), True)
                    baseline = 5 if type(now) is int and now == 4 else 0
                    q.stats('tx' if method != 'pop_tx' else 'rx', baseline)
                    args = {'push': ('rx', self.frame(3)), 'stats': ('rx',)}
                    with self.assertRaises(ValueError):
                        getattr(q, method)(*args.get(method, ()), now)
                    for direction in ('rx', 'tx'):
                        self.check_stats(q, direction, baseline, 1, 20, baseline)
                    self.check_frame(q.pop_rx(baseline), self.frame(1))
                    self.check_frame(q.pop_tx(baseline), self.frame(2))

    def test_v18_v21_08_shared_clock_even_without_progress(self):
        for event in ('push', 'overflow', 'empty_rx', 'empty_tx', 'early_tx', 'rx', 'tx'):
            with self.subTest(event=event):
                q = self.buffers(1, 20, 10)
                if event in ('overflow', 'rx'):
                    self.assertIs(q.push('rx', self.frame(1), 0), True)
                if event in ('early_tx', 'tx'):
                    self.assertIs(q.push('tx', self.frame(1), 0), True)
                if event == 'early_tx':
                    self.check_frame(q.pop_tx(0), self.frame(1))
                    self.assertIs(q.push('tx', self.frame(2), 0), True)
                if event in ('push', 'overflow'):
                    self.assertIs(q.push('rx', self.frame(2), 5), event == 'push')
                else:
                    actual = q.pop_rx(5) if event.endswith('rx') else q.pop_tx(5)
                    if event in ('rx', 'tx'):
                        self.check_frame(actual, self.frame(1))
                    else:
                        self.assertIsNone(actual)
                with self.assertRaises(ValueError):
                    q.stats('rx' if event.endswith('tx') else 'tx', 4)
                with self.assertRaises(ValueError):
                    q.pop_tx(4)
                if event == 'early_tx':
                    self.assertIsNone(q.pop_tx(19))
                    self.check_frame(q.pop_tx(20), self.frame(2))
