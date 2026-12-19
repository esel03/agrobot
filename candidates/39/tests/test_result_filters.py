import unittest
from copy import deepcopy
from pathlib import Path


class ResultFilterTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.result_filters import (
                ResultRecord, ResultRow, ResultSelection, filter_results,
            )
        except ModuleNotFoundError as exc:
            target = Path(__file__).resolve().parents[1] / 'agrobot/result_filters.py'
            if exc.name != 'agrobot.result_filters' or target.exists():
                raise
            self.fail('До DEV отсутствует agrobot/result_filters.py')
        self.record = ResultRecord
        self.row = ResultRow
        self.selection = ResultSelection
        self.select = filter_results

    def sample(self):
        def parent(manager, campaign, run, key, stage, positions):
            common = {'labels': [key]}
            if key == 'z':
                common['only_here'] = 0
            return self.record(
                manager_id=manager, campaign_id=campaign, run_id=run,
                parent_id=key, stage=stage, common=common,
                details={'private': {'source': [key]}},
                rows=tuple(self.row(table_id=table, row_id=item,
                                    fields={'origin': [key, table, item]})
                           for table, item in positions),
            )

        return [
            parent('m1', 'c1', 'r1', 'z', 'offer',
                   [('B', '2'), ('A', '1'), ('B', '1'), ('A', '2')]),
            parent('m10', 'c10', 'r2', 'b', 'new', [('B', '2')]),
            parent('m10', 'c1', 'r1', 'a', 'closed', []),
            parent('m1', 'c1', 'r10', 'd', 'new', [('B', '2')]),
            parent('m1', 'c10', 'r2', 'c', 'offer', []),
        ]

    def assert_selection(self, result, state, mode, expected):
        self.assertIsInstance(result, self.selection)
        self.assertEqual((result.state, result.mode), (state, mode))
        self.assertIsInstance(result.records, tuple)
        self.assertEqual(len(result.records), len(expected))
        for actual, source in zip(result.records, expected):
            self.assertIsInstance(actual, dict)
            summary = {k: getattr(source, k) for k in (
                'manager_id', 'campaign_id', 'run_id', 'parent_id', 'stage', 'common'
            )}
            if mode == 'summary':
                self.assertEqual(actual, summary)
                continue
            self.assertEqual(set(actual), set(summary) | {'details', 'rows'})
            self.assertEqual({k: actual[k] for k in summary}, summary)
            self.assertEqual(actual['details'], source.details)
            rows = actual['rows']
            self.assertIsInstance(rows, (tuple, list))
            self.assertEqual(len(rows), len(source.rows))
            for row, original in zip(rows, source.rows):
                if isinstance(row, dict):
                    self.assertEqual(row, {'table_id': original.table_id,
                                           'row_id': original.row_id,
                                           'fields': original.fields})
                else:
                    self.assertEqual((row.table_id, row.row_id, row.fields),
                                     (original.table_id, original.row_id, original.fields))

    def check_slice(self, filters, indices, mode):
        records = self.sample()
        before = deepcopy(records)
        result = self.select(records, **filters)
        self.assertEqual(records, before)
        self.assert_selection(result, 'matched' if indices else 'empty', mode,
                              [before[i] for i in indices])

    def test_01_m17_summary_in_input_order(self):
        self.check_slice({}, (0, 1, 2, 3, 4), 'summary')

    def test_02_m17_exact_intersection(self):
        for manager, campaign, run, indices in (
            ('m1', None, None, (0, 3, 4)),
            (None, 'c1', None, (0, 2, 3)),
            (None, None, 'r1', (0, 2)),
            ('m1', 'c1', None, (0, 3)),
            ('m1', None, 'r1', (0,)),
            (None, 'c1', 'r1', (0, 2)),
            ('m1', 'c1', 'r1', (0,)),
            ('m1', 'c10', 'r1', ()),
            ('m10', 'c1', 'r10', ()),
            ('M1', None, None, ()),
            (None, ' c1', None, ()),
            (None, None, 'r1 ', ()),
        ):
            filters = dict(manager_id=manager, campaign_id=campaign, run_id=run)
            with self.subTest(**filters):
                self.check_slice(filters, indices, 'campaign' if campaign else 'summary')

    def test_03_m17_explicit_campaign_controls_projection(self):
        for filters, mode in (({'run_id': 'r1'}, 'summary'),
                              ({'run_id': 'r1', 'campaign_id': 'c1'}, 'campaign')):
            with self.subTest(mode=mode):
                self.check_slice(filters, (0, 2), mode)

    def test_04_m17_no_results_vs_empty(self):
        for filters, mode in (({}, 'summary'), ({'campaign_id': 'missing'}, 'campaign')):
            with self.subTest(mode=mode):
                self.assert_selection(self.select([], **filters), 'no_results', mode, ())
        self.check_slice({'campaign_id': 'missing'}, (), 'campaign')

    def test_05_r121_m17_table_and_parent_identity(self):
        self.check_slice(dict(manager_id='m1', campaign_id='c1', run_id='r1'),
                         (0,), 'campaign')
        self.check_slice(dict(campaign_id='c1'), (0, 2, 3), 'campaign')

    def test_06_r121_keep_parent_without_positions_exclude_other_run(self):
        self.check_slice(dict(campaign_id='c1', run_id='r1'), (0, 2), 'campaign')

    def test_07_m17_invalid_filters(self):
        for name in ('manager_id', 'campaign_id', 'run_id'):
            for value in ('', '   ', '\t\n'):
                for empty in (False, True):
                    with self.subTest(name=name, value=value, empty=empty):
                        records = [] if empty else self.sample()
                        before = deepcopy(records)
                        with self.assertRaises(ValueError):
                            self.select(records, **{name: value})
                        self.assertEqual(records, before)

    def test_07_m17_r121_repeat_and_nested_isolation(self):
        for mode, filters in (('summary', {}), ('campaign', {'campaign_id': 'c1'})):
            with self.subTest(mode=mode):
                records = self.sample()
                before = deepcopy(records)
                expected = before if not filters else [before[i] for i in (0, 2, 3)]
                first = self.select(records, **filters)
                self.assert_selection(first, 'matched', mode, expected)
                second = self.select(records, **filters)
                self.assertEqual(first.records, second.records)
                parent = first.records[0]
                parent['common']['labels'].append('edited')
                if mode == 'campaign':
                    parent['details']['private']['source'].clear()
                    row = parent['rows'][0]
                    fields = row['fields'] if isinstance(row, dict) else row.fields
                    fields['origin'].append('edited')
                self.assertEqual(records, before)
                self.assert_selection(second, 'matched', mode, expected)
                self.assert_selection(self.select(records, **filters), 'matched', mode, expected)
