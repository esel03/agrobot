"""Б41: R-004, R-005, R-152. Только синтетические свидетельства."""

import sys
import unittest
from array import array
from collections import OrderedDict, deque
from itertools import permutations


def snapshot(name, version, session):
    return dict(
        build_id='build', started_at='2026-01-01T00:00:00Z',
        scenario_id=name, version=version, session_id=session,
        old_card={'id': 'old', 'items': [{'n': 1}, {'n': None}]},
        blocks={key: key + name for key in ('schema', 'script', 'rule', 'prompt')},
        rule_id='rule' + name, expected_stage='stage' + name,
    )


def trace(state):
    common = {key: state[key] for key in ('session_id', 'scenario_id', 'version')}
    return [dict(common, kind='session_started', schema=state['blocks']['schema']),
            dict(common, kind='rule_applied', rule_id=state['rule_id']),
            dict(common, kind='stage_changed', stage=state['expected_stage'])]


def evidence():
    before = snapshot('A', 3, 'one')
    after = snapshot('B', 1, 'two')
    return before, after, trace(after)


def input_record(roots):
    # Flat observation of order, types, contents and shared references, even on cycles.
    todo = list(roots)
    seen = set()
    record = []
    while todo:
        value = todo.pop()
        if isinstance(value, (dict, list, tuple, deque, array)):
            ref = id(value)
            record.append((type(value), ref, len(value)))
            if ref in seen:
                continue
            seen.add(ref)
            if isinstance(value, dict):
                for key, item in value.items():
                    todo.extend((key, item))
            elif isinstance(value, array):
                record.append((value.typecode, value.tobytes()))
            else:
                todo.extend(value)
        else:
            record.append((type(value), value))
    return record


def deep_data(leaf, sequence):
    for _ in range(sys.getrecursionlimit() + 50):
        leaf = [leaf] if sequence else {'next': leaf}
    return deque([leaf]) if sequence else leaf


class ScenarioChangeEvidenceTests(unittest.TestCase):
    def setUp(self):
        try:
            from agrobot.scenario_change_evidence import check_scenario_change
        except ModuleNotFoundError as exc:
            if exc.name != 'agrobot.scenario_change_evidence':
                raise
            self.fail('До DEV отсутствует agrobot/scenario_change_evidence.py')
        self.check = check_scenario_change

    def verify(self, inputs, *codes):
        original = input_record(inputs)
        for _ in range(2):
            actual = self.check(*inputs)
            self.assertEqual(input_record(inputs), original)
            self.assertIs(type(actual), tuple)
            self.assertEqual(actual, codes)

    def cards(self, left, right, *codes):
        inputs = evidence()
        inputs[0]['old_card']['extra'] = left
        inputs[1]['old_card']['extra'] = right
        self.verify(inputs, *codes)

    def test_scenario_version_pair(self):
        for name, version in [('B', 1), ('B', 3), ('A', 4), ('A', 3)]:
            with self.subTest(name=name, version=version):
                before, after, _ = evidence()
                after.update(scenario_id=name, version=version)
                codes = ('SCENARIO_UNCHANGED',) if (name, version) == ('A', 3) else ()
                self.verify((before, after, trace(after)), *codes)

    def test_process_identity(self):
        for key, code in [('build_id', 'BUILD_CHANGED'), ('started_at', 'RESTARTED')]:
            with self.subTest(key=key):
                inputs = evidence()
                inputs[1][key] += '-new'
                self.verify(inputs, code)

    def test_old_card_contents(self):
        for change in ('id', 'nested', 'type', 'order', 'missing', 'added'):
            with self.subTest(change=change):
                inputs = evidence()
                card = inputs[1]['old_card']
                if change == 'id':
                    card['id'] = 'other'
                elif change == 'nested':
                    card['items'][1]['n'] = 2
                elif change == 'type':
                    card['items'][0]['n'] = True
                elif change == 'order':
                    card['items'].reverse()
                elif change == 'missing':
                    del card['items'][1]['n']
                else:
                    card['new'] = None
                self.verify(inputs, 'OLD_CARD_CHANGED')

    def test_configuration_requires_schema_and_rule(self):
        for same in [('schema', 'script', 'rule'), ('schema',), ('rule',)]:
            with self.subTest(same=same):
                before, after, _ = evidence()
                for key in same:
                    after['blocks'][key] = before['blocks'][key]
                after['rule_id'] = after['blocks']['rule']
                self.verify((before, after, trace(after)), 'CONFIG_INSUFFICIENT')

    def test_missing_evidence(self):
        for omitted in (None, 0, 1, 2):
            with self.subTest(omitted=omitted):
                inputs = evidence()
                if omitted is None:
                    inputs[2].clear()
                else:
                    inputs[2].pop(omitted)
                self.verify(inputs, 'TRACE_INCOMPLETE')

    def test_session_reused(self):
        before, after, _ = evidence()
        after['session_id'] = before['session_id']
        self.verify((before, after, trace(after)), 'SESSION_REUSED')

    def test_target_version(self):
        for index in range(3):
            for key, old in [('scenario_id', 'A'), ('version', 3)]:
                with self.subTest(index=index, key=key):
                    inputs = evidence()
                    inputs[2][index][key] = old
                    self.verify(inputs, 'VERSION_MISMATCH')

    def test_event_payload(self):
        for index, key, code in [(0, 'schema', 'TRACE_CONFLICT'),
                                 (1, 'rule_id', 'RULE_MISMATCH'),
                                 (2, 'stage', 'STAGE_MISMATCH')]:
            with self.subTest(key=key):
                inputs = evidence()
                inputs[2][index][key] = 'other'
                self.verify(inputs, code)

    def test_snapshot_rule_binding(self):
        for side in (0, 1):
            with self.subTest(side=side):
                inputs = evidence()
                inputs[side]['blocks']['rule'] = 'unbound'
                self.verify(inputs, 'RULE_MISMATCH')

    def test_event_order(self):
        for order in permutations(range(3)):
            with self.subTest(order=order):
                before, after, events = evidence()
                codes = () if order == (0, 1, 2) else ('TRACE_CONFLICT',)
                self.verify((before, after, [events[i] for i in order]), *codes)

    def test_contradictory_repeat(self):
        for index, key in enumerate(('schema', 'rule_id', 'stage')):
            for offset in (0, 1):
                with self.subTest(key=key, offset=offset):
                    inputs = evidence()
                    events = inputs[2]
                    events.insert(index + offset, dict(events[index], **{key: 'other'}))
                    self.verify(inputs, 'TRACE_CONFLICT')

    def test_foreign_session(self):
        for missing in (None, 0, 1, 2):
            with self.subTest(missing=missing):
                before, after, events = evidence()
                foreign = trace(dict(after, session_id='third'))
                mixed = []
                for i in range(3):
                    mixed.extend((trace(before)[i], foreign[i]))
                    if i != missing:
                        mixed.append(events[i])
                codes = () if missing is None else ('TRACE_INCOMPLETE',)
                self.verify((before, after, mixed), *codes)

    def test_invalid_fields(self):
        paths = [(0,), (1,), (0, 'blocks'), (1, 'blocks'),
                 (0, 'old_card'), (1, 'old_card'), (2, 0), (2, 1), (2, 2)]
        for path in paths:
            sample = evidence()
            for part in path:
                sample = sample[part]
            for key in sample:
                if key == 'items':
                    continue
                if key == 'version':
                    bad = [True, False, 0, -1, 1.0, '1', None]
                elif key in ('old_card', 'blocks'):
                    bad = [{}, [], None]
                else:
                    bad = ['', '  ', 7, None]
                for value in ['<missing>', *bad]:
                    with self.subTest(path=path, key=key, value=value):
                        inputs = evidence()
                        target = inputs
                        for part in path:
                            target = target[part]
                        if value == '<missing>':
                            del target[key]
                        else:
                            target[key] = value
                        self.verify(inputs, 'INVALID_INPUT')

    def test_invalid_containers_and_absent_matches(self):
        for index, value in [(0, None), (1, []), (2, {}), (2, [None]), (2, [{}])]:
            with self.subTest(index=index, value=value):
                inputs = list(evidence())
                inputs[index] = value
                self.verify(inputs, 'INVALID_INPUT')
        for key in ('build_id', 'started_at', 'old_card'):
            with self.subTest(key=key):
                inputs = evidence()
                for state in inputs[:2]:
                    del state[key]
                self.verify(inputs, 'INVALID_INPUT')

    def test_sorted_unique_violations(self):
        inputs = evidence()
        after = inputs[1]
        after.update(build_id='other', started_at='later')
        after['old_card']['id'] = 'changed'
        for event in inputs[2]:
            event['version'] = 3
        self.verify(inputs, 'BUILD_CHANGED', 'OLD_CARD_CHANGED', 'RESTARTED',
                    'VERSION_MISMATCH')

    def test_shared_branches_and_cycles(self):
        shared = {'data': [1, 2]}
        self.cards([shared, shared], [{'data': [1, 2]}, {'data': [1, 2]}])
        for index in (0, 1):
            with self.subTest(index=index):
                inputs = evidence()
                card = inputs[index]['old_card']
                card['items'].append(card)
                self.verify(inputs, 'INVALID_INPUT')

    def test_old_card_key_type(self):
        for left, right in [(1, True), (True, 1)]:
            with self.subTest(source=type(left).__name__):
                self.cards({left: 'x'}, {right: 'x'}, 'OLD_CARD_CHANGED')

    def test_old_card_depth(self):
        for leaf in ('x', 'y'):
            with self.subTest(leaf=leaf):
                codes = () if leaf == 'x' else ('OLD_CARD_CHANGED',)
                self.cards(deep_data('x', False), deep_data(leaf, False), *codes)

    def test_old_card_unhashable_data(self):
        for last in (2, 3):
            with self.subTest(last=last):
                codes = () if last == 2 else ('OLD_CARD_CHANGED',)
                self.cards(array('i', [1, 2]), array('i', [1, last]), *codes)

    def test_old_card_recursive_leaf(self):
        for leaf in ('x', 'y'):
            with self.subTest(leaf=leaf):
                codes = () if leaf == 'x' else ('OLD_CARD_CHANGED',)
                self.cards(deep_data('x', True), deep_data(leaf, True), *codes)

    def test_old_card_ordered_mapping(self):
        pairs = [('a', 1), ('b', 2)]
        for mapping in (dict, OrderedDict):
            for reverse in (False, True):
                with self.subTest(mapping=mapping.__name__, reverse=reverse):
                    first = pairs[::-1] if reverse else pairs
                    codes = ('OLD_CARD_CHANGED',) if mapping is OrderedDict else ()
                    self.cards(mapping(first), mapping(reversed(first)), *codes)
