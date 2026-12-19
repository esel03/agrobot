"""R-064: часть AC-F-03 до записи в реестр."""

import unittest


class PhoneTests(unittest.TestCase):
    def setUp(self):
        from agrobot.phones import normalize_phone
        self.normalize = normalize_phone

    def test_equivalent_forms_and_country_codes(self):
        for raw, expected in (
            ('+12025550123', '+12025550123'),
            ('  +1 (202) 555-01-23 ', '+12025550123'),
            ('+44 (20) 7946-0123', '+442079460123'),
            ('+44 20 7946-0175', '+442079460175'),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(self.normalize(raw), expected)

    def test_limit_counts_digits_not_separators(self):
        self.assertEqual(self.normalize('+49 ' + ' '.join(('1' * 5, '1' * 5, '1' * 3))), '+49' + '1' * 13)
        with self.assertRaises(ValueError):
            self.normalize('+49' + '1' * 14)

    def test_international_digits_preserved(self):
        for raw, expected in (
            ('+44 20 7946 0123', '+442079460123'),
            ('+49 ' + ' '.join(('1' * 5, '1' * 5, '1' * 3)), '+49' + '1' * 13),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(self.normalize(raw), expected)
                self.assertEqual(self.normalize(expected), expected)

    def test_incomplete_or_rewritten_international_number(self):
        for raw in ('+12', '+71', '+44 (0)20 7946 0123', '+1 202 555 012'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.normalize(raw)

    def test_no_guessing_or_silent_character_removal(self):
        for raw in ('', '   ', '+', '+1', '2025550123', '12025550123',
                    '1 (202) 555-01-75', '+0123456789', '+999000000000',
                    '++12025550123', '+1202A5550123', '+12025550123#4',
                    '+١٢٠٢٥٥٥٠١٢٣'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                self.normalize(raw)
