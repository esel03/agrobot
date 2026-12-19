"""D1–D8: прямые ссылки на поля декларативной схемы."""

import unittest
from dataclasses import FrozenInstanceError, is_dataclass


class FieldDependenciesTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.field_dependencies import (
                Dependency, FieldRef, affected_by_deletion,
            )
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.field_dependencies':
                raise
            self.fail('До DEV отсутствует agrobot/field_dependencies.py')
        self.ref = FieldRef
        self.dep = Dependency
        self.affected = affected_by_deletion
        self.target = FieldRef('A', 'lots', 'price')

    def test_d1_rule_and_tool(self):
        # R-015, R-119
        links = [self.dep('tool', 't1', self.ref('A', 'lots', 'price')),
                 self.dep('rule', 'r1', self.ref('A', 'lots', 'price'))]
        self.assertEqual(self.affected(self.target, links),
                         (('rule', 'r1'), ('tool', 't1')))

    def test_d2_table_scope(self):
        # R-119
        for table in ('other', None, 'Lots', 'lots '):
            with self.subTest(table=table):
                field = self.ref('A', table, 'price')
                links = [self.dep(kind, 'x', field) for kind in ('rule', 'tool')]
                self.assertEqual(self.affected(self.target, links), ())

    def test_d3_campaign_switch(self):
        # M-15
        other = self.ref('B', 'lots', 'price')
        links = [self.dep('tool', 'b', other), self.dep('rule', 'a', self.target)]
        for target, expected in ((self.target, (('rule', 'a'),)),
                                 (other, (('tool', 'b'),)),
                                 (self.ref('a', 'lots', 'price'), ()),
                                 (self.target, (('rule', 'a'),))):
            with self.subTest(target=target):
                self.assertEqual(self.affected(target, links), expected)

    def test_d4_card_scope(self):
        # R-119
        card = self.ref('A', None, 'price')
        links = [self.dep('rule', 'table', self.target),
                 self.dep('tool', 'literal', self.ref('A', 'None', 'price')),
                 self.dep('tool', 'card', self.ref('A', None, 'price'))]
        self.assertEqual(self.affected(card, links), (('tool', 'card'),))

    def test_d5_unique_sorted_pairs(self):
        # R-015, R-119
        for ids, expected in (
            (('x',), (('rule', 'x'), ('tool', 'x'))),
            (('2', '10', ' 2'), (('rule', ' 2'), ('rule', '10'), ('rule', '2'),
                                ('tool', ' 2'), ('tool', '10'), ('tool', '2'))),
        ):
            for reverse in (False, True):
                with self.subTest(ids=ids, reverse=reverse):
                    links = [self.dep(kind, key, self.target) for key in ids
                             for kind in ('tool', 'rule', 'tool', 'rule')]
                    if reverse:
                        links.reverse()
                    self.assertEqual(self.affected(self.target, links), expected)

    def test_d6_exact_key_or_empty(self):
        # R-015
        for key in (None, 'price_net', 'Price', ' price ', 'ricｅ', 'pri', 'ｐrice'):
            with self.subTest(key=key):
                links = [] if key is None else [
                    self.dep(kind, 'x', self.ref('A', 'lots', key))
                    for kind in ('rule', 'tool')]
                self.assertEqual(self.affected(self.target, links), ())

    def test_d7_invalid_identifiers(self):
        # R-015, R-119
        for name, create in (
            ('campaign_id', lambda x: self.ref(x, 'lots', 'price')),
            ('table_id', lambda x: self.ref('A', x, 'price')),
            ('field_key', lambda x: self.ref('A', 'lots', x)),
            ('object_id', lambda x: self.dep('rule', x, self.target)),
        ):
            for value in ('', '   ', '\t\n', 42, None):
                if name == 'table_id' and value is None:
                    continue
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError if isinstance(value, str) else TypeError):
                        create(value)

    def test_d7_invalid_kind(self):
        for kind in ('', 'other', 'Rule', 'tool ', None, 1):
            with self.subTest(kind=kind):
                with self.assertRaises(ValueError if isinstance(kind, str) else TypeError):
                    self.dep(kind, 'x', self.target)

    def test_d7_wrong_object_types(self):
        for bad in (None, ('A', 'lots', 'price'), object()):
            with self.subTest(bad=bad, argument='field'):
                with self.assertRaises(TypeError):
                    self.dep('rule', 'r', bad)
            with self.subTest(bad=bad, argument='target'):
                with self.assertRaises(TypeError):
                    self.affected(bad, [])
        with self.assertRaises(TypeError):
            self.affected(self.target, None)

    def test_d7_no_partial_result(self):
        for index in (0, 1, 2):
            with self.subTest(index=index):
                links = [self.dep('tool', 't', self.target),
                         self.dep('rule', 'r', self.target)]
                before = links.copy()
                links.insert(index, self.target)
                snapshot = links.copy()
                with self.assertRaises(TypeError):
                    self.affected(self.target, links)
                self.assertEqual(links, snapshot)
                self.assertEqual(self.affected(self.target, before),
                                 (('rule', 'r'), ('tool', 't')))

    def test_frozen_dataclasses(self):
        for obj, changes in (
            (self.target, {'campaign_id': 'B', 'table_id': None, 'field_key': 'x'}),
            (self.dep('rule', 'r', self.target),
             {'kind': 'tool', 'object_id': 't', 'field': self.ref('B', None, 'x')}),
        ):
            with self.subTest(model=type(obj)):
                self.assertTrue(is_dataclass(obj))
                self.assertTrue(type(obj).__dataclass_params__.frozen)
            for name, value in changes.items():
                with self.subTest(attribute=name):
                    with self.assertRaises(FrozenInstanceError):
                        setattr(obj, name, value)

    def test_d8_one_pass_repeat_and_input_preservation(self):
        # M-15, R-119
        links = [self.dep('tool', 't', self.target),
                 self.dep('rule', 'foreign', self.ref('B', 'lots', 'price')),
                 self.dep('rule', 'r', self.target)]
        before = links.copy()
        expected = (('rule', 'r'), ('tool', 't'))
        self.assertEqual(self.affected(self.target, (link for link in links)), expected)
        self.assertEqual(self.affected(self.target, links), expected)
        self.assertEqual(links, before)
        self.assertEqual(self.affected(self.target, []), ())


class FieldRefRegressionTests(unittest.TestCase):
    def test_matching_triple_across_subclass(self):
        # R-119
        try:
            from agrobot.field_dependencies import (
                Dependency, FieldRef, affected_by_deletion,
            )
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.field_dependencies':
                raise
            self.fail('До DEV отсутствует agrobot/field_dependencies.py')

        class DerivedRef(FieldRef):
            pass

        for target_type, link_type in ((FieldRef, DerivedRef), (DerivedRef, FieldRef)):
            with self.subTest(target=target_type.__name__, field=link_type.__name__):
                target = target_type('A', 'lots', 'price')
                field = link_type('A', 'lots', 'price')
                links = [Dependency('tool', 'x', field), Dependency('rule', 'x', field)]
                self.assertEqual(affected_by_deletion(target, links),
                                 (('rule', 'x'), ('tool', 'x')))
