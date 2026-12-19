"""N-19 и M-37: сроки на виртуальной шкале миллисекунд."""

import unittest


class ReconciliationDeadlinesTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.reconciliation_deadlines import asr_deadline, reservation_deadline
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.reconciliation_deadlines':
                raise
            self.fail('Отсутствует модуль agrobot/reconciliation_deadlines.py')
        self.reservation = reservation_deadline
        self.asr = asr_deadline

    def assert_deadline(self, actual, expected):
        self.assertIs(type(actual), tuple)
        self.assertEqual(actual, expected)
        self.assertIs(type(actual[0]), int)
        self.assertIs(type(actual[1]), type(expected[1]))

    def test_n19_acquisition_boundary(self):
        for now, due in ((59999, False), (60000, True), (60001, True)):
            with self.subTest(now_ms=now):
                result = self.reservation(acquired_ms=0, last_activity_ms=None, now_ms=now)
                self.assert_deadline(result, (60000, due))

    def test_n19_last_activity_replaces_acquisition(self):
        for now, due in ((60000, False), (69999, False), (70000, True), (70001, True)):
            with self.subTest(now_ms=now):
                result = self.reservation(acquired_ms=0, last_activity_ms=10000, now_ms=now)
                self.assert_deadline(result, (70000, due))

    def test_n19_recalculate_from_activity(self):
        for seconds, expected in ((60, (70000, False)), (20, (30000, True)), (60, (70000, False))):
            with self.subTest(timeout_s=seconds):
                result = self.reservation(
                    acquired_ms=0, last_activity_ms=10000, now_ms=35000, timeout_s=seconds
                )
                self.assert_deadline(result, expected)

    def test_m37_missing_final_boundary(self):
        for now, state in ((12999, 'waiting'), (13000, 'review'), (13001, 'review')):
            with self.subTest(now_ms=now):
                result = self.asr(ended_ms=10000, now_ms=now, final_received_ms=None)
                self.assert_deadline(result, (13000, state))

    def test_m37_receipt_time_not_poll_time(self):
        for now, final, state in (
            (10200, 10200, 'received'),
            (13001, 10200, 'received'),
            (13001, 13000, 'received'),
            (13001, 13001, 'review'),
        ):
            with self.subTest(now_ms=now, final_received_ms=final):
                result = self.asr(ended_ms=10000, now_ms=now, final_received_ms=final)
                self.assert_deadline(result, (13000, state))

    def test_m37_final_priority_at_configured_deadline(self):
        for final, state in ((11000, 'received'), (None, 'review')):
            with self.subTest(final_received_ms=final):
                result = self.asr(
                    ended_ms=10000, now_ms=11000, final_received_ms=final, timeout_s=1
                )
                self.assert_deadline(result, (11000, state))

    def test_n19_m37_interleaved_snapshots(self):
        snapshots = (
            (123, None, 60123, 123, 123, (60123, True), (3123, 'received')),
            (500, 789, 900, 789, None, (60789, False), (3789, 'waiting')),
        )
        for step, index in enumerate((0, 1, 0, 1)):
            acquired, activity, now, ended, final, reservation, asr = snapshots[index]
            with self.subTest(step=step, snapshot=index):
                self.assert_deadline(
                    self.reservation(acquired_ms=acquired, last_activity_ms=activity, now_ms=now),
                    reservation,
                )
                self.assert_deadline(
                    self.asr(ended_ms=ended, now_ms=now, final_received_ms=final), asr
                )

    def test_n19_m37_nonpositive_timeout(self):
        for seconds in (0, -1):
            with self.subTest(ref='N-19', timeout_s=seconds), self.assertRaises(ValueError):
                self.reservation(acquired_ms=0, last_activity_ms=None, now_ms=0, timeout_s=seconds)
            for final in (None, 0):
                with self.subTest(ref='M-37', timeout_s=seconds, final_received_ms=final):
                    with self.assertRaises(ValueError):
                        self.asr(ended_ms=0, now_ms=0, final_received_ms=final, timeout_s=seconds)
