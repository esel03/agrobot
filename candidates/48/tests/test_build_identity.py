"""Контракт 48: опись исходников R-130 и срок всей поставки R-151."""

import unittest
from datetime import datetime, timedelta, timezone, tzinfo
from hashlib import sha256


A = '0123456789abcdef' * 4
B = 'deafbeef' * 8
START = datetime(2026, 12, 30, 23, 59, 59, 123456, tzinfo=timezone.utc)
LIMIT = timedelta(hours=72)
TICK = timedelta(microseconds=1)


class UndefinedOffset(tzinfo):
    def utcoffset(self, dt):
        return None


class OutOfRangeOffset(tzinfo):
    def utcoffset(self, dt):
        return timedelta(days=1)


class ContractCase(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.build_identity import build_identity, delivery_window
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.build_identity':
                raise
            self.fail('До DEV отсутствует agrobot/build_identity.py')
        self.identity = build_identity
        self.window = delivery_window


class BuildIdentityTests(ContractCase):
    def test_r130_canonical_manifest(self):
        canonical = f'[["Z.py","{A}"],["a.py","{B}"]]'.encode('utf-8')
        expected = sha256(canonical).hexdigest()
        entries = [('a.py', B.upper()), ('Z.py', A)]
        original = entries.copy()
        for kind, data in (
            ('list', entries), ('reversed', entries[::-1]),
            ('generator', ((p, h.swapcase()) for p, h in original)),
        ):
            with self.subTest(kind=kind):
                self.assertEqual(self.identity(data), expected)
                self.assertEqual(entries, original)

    def test_r130_path_hash_and_membership(self):
        entries = [('b', B.upper()), ('a', A)]
        original = entries.copy()
        control = self.identity(entries)
        self.assertEqual(entries, original)
        for change, data in (
            ('case', [('B', B), ('a', A)]),
            ('hash', [('b', A), ('a', A)]),
            ('removed', [('a', A)]),
            ('added', original + [('c', A)]),
        ):
            with self.subTest(change=change):
                before = data.copy()
                self.assertNotEqual(self.identity(data), control)
                self.assertEqual(data, before)
                self.assertEqual(entries, original)

    def test_r130_literal_utf8(self):
        entries = [('я/"код",:[]', B), (' Я/..x ', A), ('Я/..x', B), ('я/..x', A)]
        canonical = (f'[[" Я/..x ","{A}"],["Я/..x","{B}"],'
                     f'["я/\\"код\\",:[]","{B}"],["я/..x","{A}"]]')
        self.assertEqual(self.identity(entries), sha256(canonical.encode('utf-8')).hexdigest())

    def test_r130_empty(self):
        for data in ([], iter(())):
            with self.subTest(kind=type(data).__name__):
                with self.assertRaises(ValueError):
                    self.identity(data)

    def test_r130_duplicate(self):
        for digest in (A, A.upper(), B):
            with self.subTest(digest=digest):
                with self.assertRaises(ValueError):
                    self.identity(iter([('x', A), ('y', B), ('x', digest)]))

    def test_r130_invalid_path(self):
        for path in ('', '/a', 'a\\b', 'a\0b', 'a//b', 'a/', '.', '..', './a',
                     '../a', 'a/./b', 'a/../b', 'a/.', 'a/..', None, 1, b'a'):
            with self.subTest(path=path):
                entries = [('z', B.upper()), (path, A)]
                original = entries.copy()
                with self.assertRaises(ValueError):
                    self.identity(entries)
                self.assertEqual(entries, original)

    def test_r130_invalid_hash(self):
        for digest in ('', A[:-1], A + '0', 'g' + A[1:], A + '\n', '+' + A[1:],
                       ' ' + A[1:], '１' + A[1:], None, 42, A.encode()):
            with self.subTest(digest=digest):
                with self.assertRaises(ValueError):
                    self.identity([('valid', B), ('bad', digest)])

    def test_r130_malformed_entry(self):
        for item in (None, 42, (), ('x',), ('x', A, B), 'xy'):
            with self.subTest(item=item):
                with self.assertRaises(ValueError):
                    self.identity([('valid', A), item])

    def test_r130_recovery_and_isolation(self):
        expected = sha256(f'[["x","{A}"]]'.encode()).hexdigest()
        self.assertEqual(self.identity([('x', A)]), expected)
        with self.assertRaises(ValueError):
            self.identity([('x', B), ('x', A)])
        self.assertEqual(self.identity([('x', B)]), sha256(f'[["x","{B}"]]'.encode()).hexdigest())
        self.assertEqual(self.identity([('x', A)]), expected)


class DeliveryWindowTests(ContractCase):
    def test_r151_boundary(self):
        for delta, expected in (
            (-TICK, 'invalid'), (timedelta(0), 'within'), (timedelta(hours=48), 'within'),
            (LIMIT - TICK, 'within'), (LIMIT, 'within'), (LIMIT + TICK, 'late'),
            (timedelta(days=4), 'late'),
        ):
            with self.subTest(delta=delta):
                self.assertEqual(self.window(START, START + delta), expected)

    def test_r151_absolute_interval(self):
        east = timezone(timedelta(hours=5, minutes=45))
        west = timezone(timedelta(hours=-4))
        for first, last in ((east, west), (west, east)):
            for delta, expected in ((-TICK, 'invalid'), (timedelta(0), 'within'),
                                    (LIMIT, 'within'), (LIMIT + TICK, 'late')):
                with self.subTest(first=first, last=last, delta=delta):
                    end = START + delta
                    control = self.window(START, end)
                    self.assertEqual(control, expected)
                    self.assertEqual(self.window(START.astimezone(first), end.astimezone(last)), control)

    def test_r151_missing_priority(self):
        for other in (None, START, START.replace(tzinfo=None), START.replace(tzinfo=tzinfo())):
            for pair in ((None, other), (other, None)):
                with self.subTest(pair=pair):
                    self.assertEqual(self.window(*pair), 'missing')

    def test_r151_invalid_timestamp(self):
        for bad in (START.replace(tzinfo=None), START.replace(tzinfo=UndefinedOffset()),
                    START.replace(tzinfo=OutOfRangeOffset()), '2026-12-30', 0):
            for pair in ((bad, START), (START, bad), (bad, bad)):
                with self.subTest(pair=pair):
                    self.assertEqual(self.window(*pair), 'invalid')

    def test_r151_offset_unimplemented(self):
        end = START + LIMIT
        zone = tzinfo()
        bad_start = START.replace(tzinfo=zone)
        bad_end = end.replace(tzinfo=zone)
        for position, first, last in (
            ('start', bad_start, end), ('submission', START, bad_end),
            ('both', bad_start, bad_end),
        ):
            with self.subTest(position=position):
                try:
                    result = self.window(first, last)
                except NotImplementedError:
                    self.fail('delivery.offset-unimplemented: tzinfo.utcoffset() не реализован; ожидается invalid')
                self.assertEqual(result, 'invalid')
                self.assertEqual(self.window(START, end), 'within')

    def test_r151_recovery_and_isolation(self):
        end = START + LIMIT
        self.assertEqual(self.window(START, end), 'within')
        self.assertEqual(self.window(end, START), 'invalid')
        self.assertEqual(self.window(None, end), 'missing')
        self.assertEqual(self.window(end, end + LIMIT + TICK), 'late')
        self.assertEqual(self.window(START, end), 'within')
