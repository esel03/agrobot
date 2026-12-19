"""Проверка свидетельств смены сценария без обращения к процессу или хранилищу."""

from array import array
from collections import OrderedDict, deque


_TRACE = {
    'session_started': ('schema', 'TRACE_CONFLICT'),
    'rule_applied': ('rule_id', 'RULE_MISMATCH'),
    'stage_changed': ('stage', 'STAGE_MISMATCH'),
}


def _strings(record, *fields):
    return isinstance(record, dict) and all(
        isinstance(record.get(key), str) and record[key].strip() for key in fields
    )


def _valid_record(record):
    return (_strings(record, 'session_id', 'scenario_id')
            and type(record.get('version')) is int and record['version'] > 0)


def _valid_snapshot(state):
    return (_valid_record(state)
            and _strings(state, 'build_id', 'started_at', 'rule_id', 'expected_stage')
            and _strings(state.get('old_card'), 'id')
            and _strings(state.get('blocks'), 'schema', 'script', 'rule', 'prompt'))


def _valid_event(event):
    if not _valid_record(event) or not _strings(event, 'kind'):
        return False
    spec = _TRACE.get(event['kind'])
    return spec is None or _strings(event, spec[0])


def _leaf_key(value, unhashable):
    if isinstance(value, array):
        return type(value), value.typecode, value.tobytes()
    try:
        hash(value)
    except TypeError:
        group = unhashable.setdefault(type(value), [])
        for index, previous in enumerate(group):
            if previous is value or previous == value:
                return type(value), index
        group.append(value)
        return type(value), len(group) - 1
    return type(value), value


def _card_ids(*cards):
    """Постфиксный обход: подпись узла содержит только номера дочерних узлов."""
    signatures = {}
    unhashable = {}
    active = set()
    finished = {}
    results = []
    stack = [(card, None) for card in reversed(cards)]
    while stack:
        value, start = stack.pop()
        ref = id(value)
        if start is not None:
            children = results[start:]
            del results[start:]
            active.remove(ref)
            if isinstance(value, dict):
                pairs = zip(children[::2], children[1::2])
                content = tuple(pairs) if isinstance(value, OrderedDict) else frozenset(pairs)
            elif isinstance(value, (set, frozenset)):
                content = frozenset(children)
            else:
                content = tuple(children)
            key = type(value), content
            finished[ref] = signatures.setdefault(key, len(signatures))
            results.append(finished[ref])
        elif ref in active:
            raise ValueError('Цикл в данных карточки')
        elif ref in finished:
            results.append(finished[ref])
        elif isinstance(value, (dict, list, tuple, deque, set, frozenset)):
            active.add(ref)
            stack.append((value, len(results)))
            if isinstance(value, dict):
                for key, item in reversed(value.items()):
                    stack.append((item, None))
                    stack.append((key, None))
            else:
                stack.extend((item, None) for item in reversed(list(value)))
        else:
            key = _leaf_key(value, unhashable)
            results.append(signatures.setdefault(key, len(signatures)))
    return results


def _scenario(record):
    return record['scenario_id'], record['version']


def _trace_errors(after, events):
    errors = set()
    expected = {'schema': after['blocks']['schema'], 'rule_id': after['rule_id'],
                'stage': after['expected_stage']}
    order = tuple(_TRACE)
    last = -1
    seen = {}
    for event in events:
        kind = event['kind']
        if event['session_id'] != after['session_id'] or kind not in _TRACE:
            continue
        position = order.index(kind)
        if position < last:
            errors.add('TRACE_CONFLICT')
        last = position
        field, _ = _TRACE[kind]
        seen.setdefault(kind, set()).add((_scenario(event), event[field]))

    for kind, (field, mismatch) in _TRACE.items():
        records = seen.get(kind)
        if not records:
            errors.add('TRACE_INCOMPLETE')
        elif len(records) > 1:
            errors.add('TRACE_CONFLICT')
        else:
            (scenario, payload), = records
            if scenario != _scenario(after):
                errors.add('VERSION_MISMATCH')
            if payload != expected[field]:
                errors.add(mismatch)
    return errors


def check_scenario_change(before: dict, after: dict, events: list[dict]) -> tuple[str, ...]:
    """Вернуть уникальные нарушения в алфавитном порядке; () означает согласие."""
    if not (_valid_snapshot(before) and _valid_snapshot(after)
            and isinstance(events, list) and all(map(_valid_event, events))):
        return ('INVALID_INPUT',)
    try:
        old, new = _card_ids(before['old_card'], after['old_card'])
    except (TypeError, ValueError, RecursionError):
        return ('INVALID_INPUT',)

    errors = _trace_errors(after, events)
    if before['build_id'] != after['build_id']:
        errors.add('BUILD_CHANGED')
    if before['started_at'] != after['started_at']:
        errors.add('RESTARTED')
    if old != new:
        errors.add('OLD_CARD_CHANGED')
    if _scenario(before) == _scenario(after):
        errors.add('SCENARIO_UNCHANGED')
    if before['session_id'] == after['session_id']:
        errors.add('SESSION_REUSED')
    if any(before['blocks'][key] == after['blocks'][key] for key in ('schema', 'rule')):
        errors.add('CONFIG_INSUFFICIENT')
    if any(state['blocks']['rule'] != state['rule_id'] for state in (before, after)):
        errors.add('RULE_MISMATCH')
    return tuple(sorted(errors))
