"""ROUTE 34. Словарь stock/busy/offers — из tests/test_funnel.py."""

import unittest
from copy import deepcopy


TITLES = ('Нецелевой', 'Целевой без товара', 'Будет продавать позже',
          'Перезвонить вечером', 'Есть товар — узнаём цены')


class AgroTemplateTests(unittest.TestCase):
    def setUp(self):
        from agrobot.funnel import preview, validate_funnel
        from agrobot.schema import validate_card
        try:
            from agrobot.agro_funnel_template import build_agro_funnel
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.agro_funnel_template':
                raise
            self.fail('До DEV отсутствует agrobot/agro_funnel_template.py')

        self.build = build_agro_funnel
        self.validate = validate_funnel
        self.preview = preview
        self.validate_card = validate_card
        self.schema = {'fields': [
            dict(key='stock', type='string'), dict(key='busy', type='boolean'),
            dict(key='harvest_date', type='string'),
            dict(key='offers', type='array<object>', fields=[
                dict(key='crop', type='string'), dict(key='x', type='number'),
                dict(key='vat', type='boolean')])]}
        self.doc = self.build()
        self.assertIsInstance(self.doc, dict)
        self.validate(self.schema, self.doc)
        self.stage = {}
        for n, title in enumerate(TITLES, 1):
            code = f'Б{n}'
            matches = [s for s in self.doc['stages'] if s in (code, title)
                       or (s.startswith(code) and s[len(code):].lstrip(' .:—-') == title)]
            self.assertEqual(len(matches), 1, title)
            self.stage[n] = matches[0]

    def check(self, doc, expected, *, start=3, stock=None, offers=None,
              busy_card=False, harvest=None, refusal=None, **context):
        card = dict(stock=stock, busy=busy_card, offers=[] if offers is None else offers)
        if harvest is not None:
            card['harvest_date'] = harvest
        ctx = dict(stage=self.stage[start], technical_status='answered', **context)
        if refusal:
            ctx['refusal_reason'] = refusal
        args = (self.schema, doc, card, ctx)
        before = deepcopy(args)
        out = self.preview(*args)
        self.assertEqual(args, before)
        self.assertEqual(out['stage'], self.stage[expected])
        self.assertEqual(out['technical_status'], 'answered')
        self.assertEqual(out['refusal_status'], 'refused_' + refusal if refusal else 'active')
        self.assertIsNone(out['plan'])
        if not refusal:
            self.assertIsNone(out['scope'])
        return out

    def test_r104_five_stages_and_routes(self):
        self.assertCountEqual(self.doc['stages'], self.stage.values())
        self.assertEqual(set(self.doc['refusal_routes']), {'non_target', 'do_not_call'})
        self.assertEqual(self.doc['positions_field'], 'offers')
        self.assertIn(self.doc['busy_rule_id'], [r['rule_id'] for r in self.doc['rules']
                                               if r['stage'] == self.stage[4]])

    def test_r105_r104_refusal_routes(self):
        for reason, scope, target, expected in [('non_target', 'campaign', self.stage[1], 1),
                                                ('do_not_call', 'owner', None, 3)]:
            with self.subTest(reason=reason):
                doc = self.build()
                route = doc['refusal_routes'][reason]
                self.assertEqual((route['scope'], route['stage']), (scope, target))
                out = self.check(doc, expected, stock='no', refusal=reason)
                self.assertEqual((out['scope'], out['reason'], out['rule_id']),
                                 (scope, reason, route['rule_id']))
                self.assertEqual(out['next_action'], 'manager_review')

    def test_r106_no_stock_or_sale_date(self):
        out = self.check(self.doc, 2, stock='no')
        self.assertEqual(out['next_action'], 'complete')

    def test_r107_harvest_is_not_contact(self):
        for date in (None, '2027-08-20'):
            with self.subTest(harvest=date):
                out = self.check(self.build(), 3, start=2, stock='later', harvest=date)
                self.assertEqual(out['next_action'], 'manager_review')

    def test_r109_before_goods(self):
        for facts in (dict(busy=True), dict(busy_card=True, hangup=True),
                      dict(evening_requested=True)):
            with self.subTest(facts=facts):
                doc = self.build()
                out = self.check(doc, 4, **facts)
                self.assertEqual(out['rule_id'], doc['busy_rule_id'])

    def test_r109_silent_hangup(self):
        self.check(self.doc, 3, silence=True, hangup=True)

    def test_r111_r109_distinct_crops_and_later_busy(self):
        for facts in (dict(busy=True), dict(busy_card=True), dict(evening_requested=True)):
            with self.subTest(facts=facts):
                doc = self.build()
                rows = [dict(item_id='a', crop='овёс', x=12, vat=False),
                        dict(item_id='b', crop='рожь', x=7, vat=True)]
                checked = self.validate_card(self.schema, {'offers': rows})['card']
                self.assertEqual(checked[doc['positions_field']], rows)
                first = self.check(doc, 5, stock='yes', offers=rows)
                self.assertEqual(first['next_action'], 'complete')
                self.check(doc, 5, start=5, stock='yes', offers=rows, **facts)
                self.check(doc, 5, start=5, offers=rows, **facts)
                self.check(doc, 5, stock='yes', **facts)

    def test_r104_edit_is_local_and_references_are_validated(self):
        control = self.build()
        baseline = deepcopy(control)
        original = self.check(control, 1, refusal='non_target')
        route = self.doc['refusal_routes']['non_target']
        route['stage'] = self.stage[2]
        self.validate(self.schema, self.doc)
        changed = self.check(self.doc, 2, refusal='non_target')
        self.assertEqual(changed, dict(original, stage=self.stage[2]))
        for label, doc in [('control', control), ('fresh', self.build())]:
            with self.subTest(copy=label):
                self.validate(self.schema, doc)
                self.assertEqual(doc, baseline)
                self.assertEqual(self.check(doc, 1, refusal='non_target'), original)
        route['stage'] = 'Удалённая цель'
        with self.assertRaises(ValueError):
            self.validate(self.schema, self.doc)
        self.assertEqual(control, baseline)

    def test_r104_no_shared_mutable_containers(self):
        def containers(value):
            if isinstance(value, (dict, list)):
                yield id(value)
                for child in value.values() if isinstance(value, dict) else value:
                    yield from containers(child)

        other = self.build()
        self.assertTrue(set(containers(self.doc)).isdisjoint(containers(other)))
