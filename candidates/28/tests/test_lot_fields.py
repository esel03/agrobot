import unittest
from copy import deepcopy
from pathlib import Path


FIELDS = ('product', 'volume', 'price', 'vat', 'quality', 'shipment')
LOCATIONS = ('current', 'history', 'replacement')
UNITS = (('volume', 'unit'), ('price', 'unit'), ('price', 'currency'))
BAD_STRINGS = (True, [], 42, None, '', '   ')


def confirmed(value, source='TR1:U1', **details):
    return dict(value=value, status='confirmed', source=source, **details)


def price(value=13000, source='TR17:U7+U8'):
    return confirmed(value, source, currency='₽', unit='т')


def unknown(**details):
    return dict(value=None, status='unknown', source=None, reason='не уточнили', **details)


def lot(item_id, amount=12500):
    return dict(item_id=item_id,
                product=dict(confirmed('ячмень'), history=[]),
                volume=dict(confirmed(40, unit='т'), history=[]),
                price=dict(price(amount, 'TR1:U2'), history=[]),
                vat=dict(confirmed('без НДС'), history=[]),
                quality=dict(confirmed('фуражная'), history=[]),
                shipment=dict(confirmed('доставка'), history=[]))


def snapshot():
    return {'offers': [lot('A', 15000), lot('B')], 'other': [lot('B', 9000)], 'empty': []}


class LotFieldsTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.lot_fields import correct_lot_field, validate_lots
        except ModuleNotFoundError as exc:
            module = Path(__file__).resolve().parents[1] / 'agrobot' / 'lot_fields.py'
            if exc.name != 'agrobot.lot_fields' or module.exists():
                raise
            self.fail('До DEV отсутствует agrobot/lot_fields.py')
        self.validate = validate_lots
        self.correct = correct_lot_field

    def check_valid(self, tables):
        before = deepcopy(tables)
        self.assertIsNone(self.validate(tables))
        self.assertEqual(tables, before)

    def reject_change(self, tables, replacement, field='price', table_key='offers', item_id='B'):
        before = deepcopy((tables, replacement, field, table_key, item_id))
        with self.assertRaises(ValueError):
            self.correct(tables, table_key=table_key, item_id=item_id,
                         field=field, replacement=replacement)
        self.assertEqual((tables, replacement, field, table_key, item_id), before)

    def reject_snapshot(self, tables):
        before = deepcopy(tables)
        with self.assertRaises(ValueError):
            self.validate(tables)
        self.assertEqual(tables, before)
        self.reject_change(tables, price())

    def change(self, tables, field, replacement, index=1):
        before = deepcopy((tables, replacement))
        expected = deepcopy(tables)
        row = expected['offers'][index]
        old = row[field]
        history = old.pop('history')
        if old != replacement:
            history.append(old)
        row[field] = dict(deepcopy(replacement), history=history)
        result = self.correct(tables, table_key='offers', item_id='B',
                              field=field, replacement=replacement)
        self.assertEqual((tables, replacement), before)
        self.assertEqual(result, expected)
        self.assertIsNot(result, tables)
        self.check_valid(result)
        return result

    def check_state(self, field, state, location, *, valid):
        tables = snapshot()
        if location == 'replacement':
            if valid:
                self.change(tables, field, state)
            else:
                self.reject_change(tables, state, field)
            return
        row = tables['other'][0]
        if location == 'current':
            row[field] = dict(state, history=[])
        else:
            row[field]['history'].append(state)
        if valid:
            self.check_valid(tables)
            self.change(tables, 'price', price())
        else:
            self.reject_snapshot(tables)

    def test_tables_and_local_ids(self):  # R-031
        self.check_valid({'offers': []})
        self.check_valid(snapshot())
        for bad in (None, [], {'': []}, {'   ': []}, {1: []}, {'offers': ()},
                    {'offers': [None]}, {'offers': [lot('B'), lot('B', 7000)]}):
            with self.subTest(tables=bad):
                self.reject_snapshot(bad)
        for bad in BAD_STRINGS:
            with self.subTest(item_id=bad):
                tables = snapshot()
                tables['offers'][0]['item_id'] = deepcopy(bad)
                self.reject_snapshot(tables)

    def test_required_row_and_field_structure(self):  # R-031, R-117
        for key in ('item_id', *FIELDS):
            with self.subTest(missing=key):
                tables = snapshot()
                del tables['offers'][0][key]
                self.reject_snapshot(tables)
        for bad in (None, [], {}, price(), dict(price(), history=None),
                    dict(price(), history={}), dict(price(), history=[None]),
                    dict(price(), history=[dict(price(), history=[])])):
            with self.subTest(field=bad):
                tables = snapshot()
                tables['offers'][1]['price'] = bad
                self.reject_snapshot(tables)

    def test_status_source_and_reason(self):  # R-117
        cases = [dict(price(), status='candidate'), dict(unknown(), value=0),
                 dict(unknown(), source='TR1:U1'), dict(price(), value=None)]
        for state in (price(), unknown()):
            for key in state:
                cases.append({k: v for k, v in state.items() if k != key})
        for bad in BAD_STRINGS:
            cases.extend([dict(price(), source=bad), dict(unknown(), reason=bad)])
        for state in cases:
            for location in LOCATIONS:
                with self.subTest(state=state, location=location):
                    self.check_state('price', deepcopy(state), location, valid=False)

    def test_finite_volume_and_price(self):  # R-112, R-113
        for field in ('volume', 'price'):
            invalid = (True, False, '40', None, [], float('nan'), float('inf'), float('-inf'))
            for valid, values in ((True, (0, 0.25)), (False, invalid)):
                for value in values:
                    for location in LOCATIONS:
                        with self.subTest(field=field, value=value, location=location):
                            state = price(value) if field == 'price' else confirmed(value, unit='т')
                            self.check_state(field, deepcopy(state), location, valid=valid)

    def test_confirmed_requires_units(self):  # R-112, R-113
        for field, key in UNITS:
            for location in LOCATIONS:
                state = price() if field == 'price' else confirmed(40, unit='т')
                del state[key]
                with self.subTest(field=field, missing=key, location=location):
                    self.check_state(field, state, location, valid=False)
                for bad in BAD_STRINGS:
                    with self.subTest(field=field, key=key, bad=bad, location=location):
                        self.check_state(field, dict(state, **{key: deepcopy(bad)}), location, valid=False)

    def test_unknown_rejects_invalid_units(self):  # R-112, R-113, R-117
        for field, key in UNITS:
            for location in LOCATIONS:
                for bad in BAD_STRINGS:
                    with self.subTest(field=field, key=key, location=location, bad=bad):
                        state = unknown(**{key: deepcopy(bad)})
                        self.check_state(field, state, location, valid=False)

    def test_unknown_accepts_optional_units(self):  # R-112, R-113, R-117
        for field, details in (('volume', {}), ('volume', {'unit': 'кг'}),
                               ('price', {}), ('price', {'currency': '₽'}),
                               ('price', {'unit': 'т'}), ('price', {'currency': '₽', 'unit': 'т'})):
            for location in LOCATIONS:
                with self.subTest(field=field, details=details, location=location):
                    self.check_state(field, unknown(**details), location, valid=True)

    def test_vat_states(self):  # R-114
        tables = snapshot()
        for state in (confirmed('включён'), unknown(), confirmed('без НДС')):
            tables = self.change(tables, 'vat', state)
        for bad in ('включен', 'неизвестно', '20%', True, None, []):
            for location in LOCATIONS:
                with self.subTest(bad=bad, location=location):
                    self.check_state('vat', confirmed(deepcopy(bad)), location, valid=False)

    def test_text_fields(self):  # R-031, R-115, R-116
        for field in ('product', 'quality', 'shipment'):
            for bad in BAD_STRINGS:
                for location in LOCATIONS:
                    with self.subTest(field=field, bad=bad, location=location):
                        self.check_state(field, confirmed(deepcopy(bad)), location, valid=False)
            with self.subTest(field=field):
                self.change(snapshot(), field, unknown())

    def test_quality_and_shipment_in_both_orders(self):  # R-115, R-116
        edits = [('quality', confirmed('продовольственная')), ('shipment', confirmed('самовывоз'))]
        for order in (edits, edits[::-1]):
            with self.subTest(first=order[0][0]):
                tables = snapshot()
                for field, state in order:
                    tables = self.change(tables, field, deepcopy(state))

    def test_exact_address_independent_of_position(self):  # R-031, R-117
        for index in (1, 0):
            with self.subTest(index=index):
                tables = snapshot()
                if index == 0:
                    tables['offers'].reverse()
                self.change(tables, 'price', price(), index)

    def test_replay_history_and_copy_isolation(self):  # R-117
        original = snapshot()
        first = self.change(original, 'price', price())
        replay = self.change(first, 'price', price())
        newer = self.change(replay, 'price', price(13500, 'TR2:U3'))
        self.assertEqual(newer['offers'][1]['price']['history'], [price(12500, 'TR1:U2'), price()])
        for source, value in ((first, 13000), (newer, 14000)):
            with self.subTest(value=value, previous=source['offers'][1]['price']['value']):
                replacement = price(value)
                before = deepcopy((source, replacement))
                result = self.change(source, 'price', replacement)
                result['offers'][1]['price']['history'][0]['value'] = 1
                result['offers'][1]['price']['history'].clear()
                result['offers'][1]['price']['source'] = 'edited'
                result['offers'][0]['quality']['history'].append(unknown())
                result['other'][0]['shipment']['value'] = 'edited'
                result['empty'].append(lot('C'))
                self.assertEqual((source, replacement), before)

    def test_source_only_change_and_recovery(self):  # R-117
        tables = snapshot()
        for state in (price(12500, 'TR2:U1'), unknown(unit='т'), price(12500, 'TR1:U2')):
            tables = self.change(tables, 'price', state)

    def test_invalid_addresses(self):  # R-031, R-117
        for key, values in (('table_key', ('missing', 'empty', 'Offers', 'offers ', None, [])),
                            ('item_id', ('C', 'ячмень', 1, '1', 'b', ' B', None, [])),
                            ('field', ('item_id', 'cost', 'price ', 'Price', None, []))):
            for value in values:
                with self.subTest(key=key, value=value):
                    self.reject_change(snapshot(), price(), **{key: deepcopy(value)})

    def test_invalid_replacement(self):  # R-117
        for bad in (None, [], {}, {'value': 13000}, dict(price(), history=[]),
                    dict(price(), history=[price(10000)]), confirmed('ячмень')):
            with self.subTest(replacement=bad):
                self.reject_change(snapshot(), bad)
