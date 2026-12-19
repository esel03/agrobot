"""PRD v4.1:81,335 / AC-F-17. Проверки автономного кодека до интеграции."""

import csv
import io
import json
import unittest
from copy import deepcopy


IDS = ('manager_id', 'campaign_id', 'run_id', 'contact_id')
CHILD_IDS = IDS + ('table_key', 'item_id')


def field(value, status='known', unit='кг', source='ref:record#12'):
    return dict(value=value, status=status, unit=unit, source=source)


def snapshot():
    return {
        'snapshot_version': 7, 'campaign_id': 'A',
        'cards': [{
            'manager_id': 'm1', 'campaign_id': 'A', 'run_id': 'r1', 'contact_id': '007',
            'fields': {'note': field('согласовано', unit='шт')},
            'tables': {
                key: [{'item_id': item, 'fields': {'mass': field(n, source=f'ref:{key}#{item}')}}
                      for n, item in enumerate(items)]
                for key, items in [('lots', ['z', 'a']), ('offers', ['z', 'b', 'a'])]
            },
        }],
    }


def pair():
    data = snapshot()
    second = deepcopy(data['cards'][0])
    second.update(manager_id='m2', run_id='r2')
    data['cards'].append(second)
    return data


class ResultExportTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.result_export import export_snapshot
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.result_export':
                raise
            self.fail('До DEV отсутствует agrobot/result_export.py')
        self.export = export_snapshot

    def read_csv(self, text, required):
        self.assertIsInstance(text, str)
        reader = csv.DictReader(io.StringIO(text, newline=''), strict=True)
        header = reader.fieldnames
        self.assertTrue(header)
        self.assertEqual(len(header), len(set(header)))
        self.assertTrue(set(required) <= set(header), header)
        rows = list(reader)
        for row in rows:
            self.assertNotIn(None, row)
            self.assertNotIn(None, row.values())
        return header, rows

    def check_export(self, data):
        before = json.dumps(data)
        result = self.export(data, campaign_id=data['campaign_id'])
        self.assertEqual(json.dumps(data), before)
        self.assertIsInstance(result, tuple)
        text, files = result
        self.assertIsInstance(text, str)
        # Сравнение через JSON не смешивает False с 0 при равенстве словарей.
        self.assertEqual(json.dumps(json.loads(text), sort_keys=True),
                         json.dumps(data, sort_keys=True))
        self.assertIsInstance(files, dict)
        _, parents = self.read_csv(files['contacts.csv'], IDS)
        cards = data['cards']
        self.assertCountEqual([tuple(row[k] for k in IDS) for row in parents],
                              [tuple(card[k] for k in IDS) for card in cards])
        keys = {key for card in cards for key in card['tables']}
        self.assertEqual(len(files), 1 + len(keys))
        children = {}
        for name, body in files.items():
            if name == 'contacts.csv':
                continue
            self.assertTrue(name.endswith('.csv'))
            _, rows = self.read_csv(body, CHILD_IDS)
            if not rows:
                continue
            key = rows[0]['table_key']
            self.assertIn(key, keys)
            self.assertNotIn(key, children)
            children[key] = rows
        for key in keys:
            expected = [tuple(card[k] for k in IDS) + (key, item['item_id'])
                        for card in cards for item in card['tables'].get(key, [])]
            self.assertCountEqual([tuple(row[k] for k in CHILD_IDS)
                                   for row in children.get(key, [])], expected)
        return result, parents, children

    def check_field(self, row, expected, ids):
        # Разделитель имён колонок и кодирование имён файлов контракт не задаёт.
        cells = {key: value for key, value in row.items() if key not in ids}
        columns = {}
        for part in ('status', 'unit', 'source', 'value'):
            matches = []
            for key, raw in cells.items():
                if part != 'value' and raw == expected[part]:
                    matches.append(key)
                    continue
                try:
                    decoded = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if json.dumps(decoded, sort_keys=True) == json.dumps(expected[part], sort_keys=True):
                    matches.append(key)
            self.assertEqual(len(matches), 1, (part, cells))
            columns[part] = matches[0]
        self.assertEqual(len(set(columns.values())), 4)
        return columns

    def test_01_separate_tables(self):
        data = snapshot()
        _, parents, children = self.check_export(data)
        self.assertEqual(len(parents), 1)
        self.assertEqual({key: len(rows) for key, rows in children.items()},
                         {'lots': 2, 'offers': 3})

    def test_02_typed_values_and_statuses(self):
        data = snapshot()
        values = [(None, 'unknown'), (0, 'measured'), (False, 'denied'),
                  ('без НДС', 'vat_exempt'), ('false', 'text'),
                  ([None, 0, False, {'price': 3.25}], 'list')]
        items = [{'item_id': str(i), 'fields': {'mass': field(value, status)}}
                 for i, (value, status) in enumerate(values)]
        data['cards'][0]['tables'] = {'lots': items}
        _, _, children = self.check_export(data)
        columns = None
        for row in children['lots']:
            with self.subTest(item=row['item_id']):
                expected = items[int(row['item_id'])]['fields']['mass']
                found = self.check_field(row, expected, CHILD_IDS)
                if columns is None:
                    columns = found
                self.assertEqual(found, columns)

    def test_02_multiple_parent_fields(self):
        data = snapshot()
        fields = {'tax': field('без НДС', 'exempt', 'руб', 'ref:tax'),
                  'count': field(0, 'measured', 'шт', 'ref:count'),
                  'active': field(False, 'negative', 'флаг', 'ref:active'),
                  'price': field(None, 'unknown', 'руб/т', 'ref:price')}
        data['cards'][0]['fields'] = fields
        _, parents, _ = self.check_export(data)
        used = set()
        for key, expected in fields.items():
            with self.subTest(key=key):
                columns = set(self.check_field(parents[0], expected, IDS).values())
                self.assertTrue(used.isdisjoint(columns))
                used.update(columns)

    def test_03_empty_selection_and_no_items(self):
        for case in ('selection', 'no_tables', 'empty_table', 'mixed'):
            with self.subTest(case=case):
                data = pair() if case == 'mixed' else snapshot()
                last = data['cards'][-1]
                last['fields'] = {}
                last['tables'] = {'lots': []} if case == 'empty_table' else {}
                if case == 'selection':
                    data['cards'].clear()
                _, parents, _ = self.check_export(data)
                for row in parents:
                    if row['run_id'] == last['run_id']:
                        self.assertTrue(all(v == '' for k, v in row.items() if k not in IDS))

    def test_04_origin_two_runs_and_opaque_references(self):
        data = pair()
        for card in data['cards']:
            run = card['run_id']
            card['attempts'] = [{'record': f'opaque:{run}', 'timecodes': [12, 21]}]
            card['fields']['note'] = field(run + ':текст', source='opaque:' + run)
            for key, items in card['tables'].items():
                for item in items:
                    ref = f"opaque:{run}/{key}#{item['item_id']}"
                    item['fields']['mass'] = field(ref + ':значение', unit='т' if run == 'r2' else 'кг',
                                                   source=ref)
                    item['fields']['mass']['evidence'] = {'link': ref, 'version': 3}
        _, parents, children = self.check_export(data)
        by_run = {card['run_id']: card for card in data['cards']}
        for row in parents:
            self.check_field(row, by_run[row['run_id']]['fields']['note'], IDS)
        for key, rows in children.items():
            for row in rows:
                items = by_run[row['run_id']]['tables'][key]
                item = next(i for i in items if i['item_id'] == row['item_id'])
                self.check_field(row, item['fields']['mass'], CHILD_IDS)

    def reject(self, data, campaign='A'):
        valid = snapshot()
        baseline = deepcopy(self.check_export(valid)[0])
        before = json.dumps(data)
        with self.assertRaises(ValueError):
            self.export(data, campaign_id=campaign)
        self.assertEqual(json.dumps(data), before)
        self.assertEqual(self.check_export(snapshot())[0], baseline)

    def test_05_campaign_boundary(self):
        for where in ('argument', 'snapshot', 'first', 'last', 'all_empty'):
            for value in (('',) if where == 'all_empty' else ('B', '', None)):
                with self.subTest(where=where, value=value):
                    data = pair()
                    campaign = 'A'
                    if where in ('argument', 'all_empty'):
                        campaign = value
                    if where in ('snapshot', 'all_empty'):
                        data['campaign_id'] = value
                    for position, card in zip(('first', 'last'), data['cards']):
                        if where in (position, 'all_empty'):
                            card['campaign_id'] = value
                    self.reject(data, campaign)

    def test_05_isolated_campaigns_both_orders(self):
        for first, second in [('A', 'B'), ('B', 'A')]:
            with self.subTest(first=first):
                results = []
                for campaign in (first, second, first):
                    data = snapshot()
                    card = data['cards'][0]
                    data['campaign_id'] = card['campaign_id'] = campaign
                    card['tables'] = {campaign: card['tables']['lots']}
                    card['fields']['note'] = field('only-' + campaign)
                    result, parents, _ = self.check_export(data)
                    self.check_field(parents[0], card['fields']['note'], IDS)
                    results.append(deepcopy(result))
                    result[1].clear()
                self.assertEqual(results[0], results[2])

    def test_06_duplicate_in_last_table(self):
        data = pair()
        items = data['cards'][-1]['tables']['offers']
        items[-1]['item_id'] = items[0]['item_id']
        self.reject(data)

    def test_06_nonfinite_numbers(self):
        for number in (float('nan'), float('inf'), -float('inf')):
            for where in ('parent', 'child', 'provenance'):
                with self.subTest(number=number, where=where):
                    data = pair()
                    card = data['cards'][-1]
                    if where == 'parent':
                        card['fields']['note']['value'] = number
                    elif where == 'child':
                        card['tables']['offers'][-1]['fields']['mass']['value'] = [{'x': number}]
                    else:
                        card['attempts'] = [{'offset': number}]
                    self.reject(data)

    def test_06_required_ids(self):
        for key in (*IDS, 'item_id'):
            for defect in ('missing', 'empty', 'null'):
                with self.subTest(key=key, defect=defect):
                    data = pair()
                    card = data['cards'][-1]
                    target = card['tables']['offers'][-1] if key == 'item_id' else card
                    if defect == 'missing':
                        del target[key]
                    else:
                        target[key] = '' if defect == 'empty' else None
                    self.reject(data)

    def test_06_structure(self):
        card = ('cards', -1)
        item = card + ('tables', 'offers', -1)
        missing = object()
        cases = [(('snapshot_version',), missing), (('campaign_id',), missing),
                 (('cards',), missing), (('cards',), {}), (card, []),
                 (card + ('tables',), missing), (card + ('tables',), []),
                 (card + ('tables', 'offers'), {}), (item, 'bad')]
        for base, key in ((card, 'note'), (item, 'mass')):
            fields = base + ('fields',)
            cases.extend([(fields, missing), (fields, []), (fields + (key,), 42)])
            cases.extend((fields + (key, part), missing)
                         for part in ('value', 'status', 'unit', 'source'))
        for path, replacement in cases:
            with self.subTest(path=path, missing=replacement is missing):
                data = pair()
                target = data
                for step in path[:-1]:
                    target = target[step]
                if replacement is missing:
                    del target[path[-1]]
                else:
                    target[path[-1]] = replacement
                self.reject(data)

    def test_07_quoting_unique_names_and_repeat(self):
        data = snapshot()
        card = data['cards'][0]
        special = 'Партия, "Яровая"\r\nстрока 2'
        card['contact_id'] = special
        card['fields'] = {'note': field(special, source='ref:' + special)}
        card['tables'] = {key: [{'item_id': special, 'fields': {'mass': field(special)}}]
                          for key in ('contacts', 'contacts.csv', 'a/b', 'a_b', 'a%2Fb', special)}
        first, parents, children = self.check_export(data)
        self.check_field(parents[0], card['fields']['note'], IDS)
        for rows in children.values():
            self.check_field(rows[0], field(special), CHILD_IDS)
        self.assertEqual(deepcopy(first), self.check_export(deepcopy(data))[0])

    def test_07_sparse_fields_stable_headers(self):
        data = pair()
        extra = field('другое', 'confirmed', 'м', 'ref:other')
        data['cards'][1]['fields'] = {'other': extra}
        first, parents, _ = self.check_export(data)
        rows = {row['run_id']: row for row in parents}
        for run, other, expected in [('r1', 'r2', data['cards'][0]['fields']['note']),
                                     ('r2', 'r1', extra)]:
            columns = self.check_field(rows[run], expected, IDS)
            for column in columns.values():
                self.assertEqual(rows[other][column], '')
        data['cards'].reverse()
        second, _, _ = self.check_export(data)
        for name, body in first[1].items():
            self.assertEqual(self.read_csv(body, IDS)[0], self.read_csv(second[1][name], IDS)[0])
