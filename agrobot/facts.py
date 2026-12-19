"""Fold scoped observations into a card. Delivery evidence belongs to QuestionSession."""
from copy import deepcopy
from decimal import Decimal
import json
import re

from .clarification_count import ClarificationEvent, count_clarifications
from .funnel import preview
from .question_state import Event
from .readback import correction_body
from .schema import OFFER_FIELDS, SCALAR_TYPES, validate_card


_SCOPE = ('campaign_id', 'contact_id', 'attempt_id', 'session_id', 'line_id')
_LINK = ('question_id', 'response_id', 'generation')
_BREAKS = {'playback_aborted': 'aborted', 'delivery_unknown': 'delivery_unknown'}
_KEY_FIELDS = ('price', 'volume', 'amount', 'vat')
_ASSENT = ('да', 'верно', 'подтверждаю', 'да, верно')


def _text(value):
    return type(value) is str and bool(value.strip())


def _natural(value):
    return type(value) is int and value >= 0


def _speech(source):
    if (type(source) is not dict or not _text(source.get('quote'))
            or not _text(source.get('turn_id')) or not _natural(source.get('revision'))
            or not _natural(source.get('time_ms'))):
        raise ValueError('Missing speech evidence')


def _normalize(text):
    return ' '.join(text.casefold().replace('ё', 'е').split())


def _same_fragment(left, right):
    return (all(left[k] == right[k] for k in ('turn_id', 'revision', 'time_ms'))
            and _normalize(left['quote']) == _normalize(right['quote']))


def turn_bindings(state, table, source, *, attempt_id=None):
    if attempt_id is None:
        attempt_id = state['attempt_id']
    return [b for b in state.get('lot_bindings', ())
            if b['table_key'] == table and b['turn_id'] == source['turn_id']
            and b['attempt_id'] == attempt_id
            and all(b[k] == state[k] for k in ('campaign_id', 'contact_id'))]


def _contains_statement(binding, source):
    if any(binding[k] != source[k] for k in ('turn_id', 'revision', 'time_ms')):
        return False
    mention, quote = _normalize(binding['quote']), _normalize(source['quote'])
    if mention == quote:
        return True
    # Only complete tokens of an affirmative mention. Do not cut the sign,
    # thousands group, decimal part or price basis off a measurement.
    if re.search(r'\b(?:не|нет|ни)\b', mention):
        return False
    match = re.search(r'(?<![\w/])' + re.escape(quote) + r'(?![\w/])', mention)
    if not match:
        return False
    before, after = mention[:match.start()], mention[match.end():]
    if quote[0].isdigit() and re.search(r'(?:\d[., ]|[-−+] *)$', before):
        return False
    return not re.match(r' */', after)


def _matching_bindings(bindings, event):
    matches = [b for b in bindings if _contains_statement(b, event['source'])]
    # A label can contradict a unique match, never disambiguate shared evidence.
    label = event.get('fragment_id')
    if len(matches) == 1 and label is not None and label != matches[0]['fragment_id']:
        return []
    return matches


def _reservation(state, event):
    bindings = turn_bindings(state, event.get('table_key'), event['source'],
                             attempt_id=event['attempt_id'])
    matches = _matching_bindings(bindings, event)
    return matches[0] if len(matches) == 1 else None


def _check_reservation(state, event):
    source, item = event['source'], event.get('item_id')
    bindings = turn_bindings(state, event.get('table_key'), source)
    label = event.get('fragment_id')
    if not bindings:
        if label is not None:
            raise ValueError('Unreserved fragment')
        return
    matches = _matching_bindings(bindings, event)
    if item is None and label is None and len(matches) != 1:
        return  # Ambiguous evidence can only request an address.
    if len(matches) != 1 or item is not None and matches[0]['item_id'] != item:
        raise ValueError('Statement does not identify this reservation')
    if any(b['item_id'] == matches[0]['item_id'] and b['revision'] > source['revision']
           for b in bindings):
        raise ValueError('Superseded reservation')


def _distinct_mentions(left, right):
    # Labels count only after both events passed reservation validation.
    return (left.get('fragment_id') is not None and right.get('fragment_id') is not None
            and left['fragment_id'] != right['fragment_id'])


def _unit_key(unit):
    return None if unit is None else _normalize(unit)


def _measure(field, value, unit):
    if field == 'vat':
        if value not in ('включён', 'без НДС'):
            raise ValueError('Invalid VAT')
        return r'(?:ндс )?включен|с ндс' if value == 'включён' else 'без ндс'
    if (type(value) not in (int, float) or value < 0 or not _text(unit)):
        raise ValueError('Missing quantity or unit')
    units = {'т': r'(?:т|тонн(?:а|ы|у)?)', 'кг': r'(?:кг|килограмм(?:а|ов)?)'}
    base = _unit_key(unit)
    currency = ''
    if field == 'price':
        money, _, base = base.partition('/')
        currencies = {'₽': r'(?:₽|руб\.?|рубль|рубля|рублей)', 'rub': 'rub',
                      'usd': 'usd', 'eur': 'eur', '$': r'\$', '€': '€'}
        if money not in currencies:
            raise ValueError('Missing currency')
        currency = currencies[money] + r'(?: */ *| за )'
    if base not in units:
        raise ValueError('Invalid base unit')
    return rf'(?P<number>[0-9]+(?: [0-9]{{3}})*(?:[.,][0-9]+)?) *{currency}{units[base]}'


def _verify_readback(event, question, text, queue, state):
    statement = event['source']
    answer = event.get('answer')
    _speech(answer)
    if (statement['turn_id'] != question.turn_id or statement['turn_id'] == answer['turn_id']
            or statement['time_ms'] >= answer['time_ms']
            or _normalize(answer['quote']).rstrip('.!') not in _ASSENT):
        raise ValueError('No distinct assent')
    if isinstance(question.source, dict):
        evidence = question.source['text'].strip()
        if question.source['revision'] != statement['revision']:
            raise ValueError('Different source revision')
        if statement['quote'].strip() != evidence:
            binding = _reservation(state, event)
            if not binding or binding['quote'].strip() != evidence:
                raise ValueError('Different source statement')
    field = question.field
    measure = _measure(field, event['value'], event['unit'])
    label = {'price': 'цена', 'volume': 'объем|доступно', 'amount': 'количество|доступно',
             'vat': 'ндс'}[field]
    address = f'(?-i:{re.escape(question.item_id or "")})'
    prefix = rf'(?:(?:по партии|партия) )?{address}(?:[:,] *| )' if question.item_id else ''
    body = rf'(?:(?:{label})[: ]+)?(?:{measure})'
    # Match the entire assertion: neither a substring of a different number,
    # nor a second value, negation, or question about another field is evidence.
    readback = rf'{prefix}{body}(?:, (?:верно|правильно))?\?'
    claim = rf'(?:{prefix})?(?:нет, )?{body}(?: по {address})?[.!]?'
    checks = ((readback, text), (claim, statement['quote']))
    if question.question_id in queue.correction_texts:
        prior = next((a for a in reversed(queue.history) if not a.is_recap
                      and a.status in ('aborted', 'delivery_unknown')
                      and queue.questions[a.question_id].address == question.address), None)
        if prior and prior.text:
            corrected = correction_body(field, question.item_id, prior.text, text, statement['quote'],
                                        card=state['card'], table=question.table_id)
            if not corrected:
                raise ValueError('Unverified replacement')
            checks = ((body, corrected),)
    for pattern, phrase in checks:
        normalized = ' '.join(phrase.replace('ё', 'е').replace('Ё', 'Е').split())
        match = re.fullmatch(pattern, normalized, re.IGNORECASE)
        if not match:
            raise ValueError('Unverified value or address')
        if field != 'vat':
            number = match['number'].replace(' ', '').replace(',', '.')
            if Decimal(number) != Decimal(str(event['value'])):
                raise ValueError('Different quantity')


def _row(state, table, item, field, kind, question):
    card = state['card']
    if not _text(field) or '/' in field:
        raise ValueError('Invalid field')
    if table is None:
        if item is not None or isinstance(card.get(field), list):
            raise ValueError('Invalid scalar address')
        if 'schema' in state and not any(
                f['key'] == field and f['type'] in SCALAR_TYPES for f in state['schema']['fields']):
            raise ValueError('Unknown scalar field')
        return card, field
    if not _text(table) or '/' in table or not isinstance(card.get(table), list) or field == 'item_id':
        raise ValueError('Invalid table address')
    if 'schema' in state:
        allowed = {f['key'] for t in state['schema']['fields'] if t['key'] == table
                   for f in t.get('fields', ())}
    elif table == 'offers':
        allowed = set(OFFER_FIELDS)
        # A legacy quantity readback has an explicit address even on sparse rows.
        if (question and question.address == (table, item, 'amount')
                and any(row['item_id'] == item and not OFFER_FIELDS.keys() <= row.keys()
                        for row in card[table])):
            allowed.add('amount')
    elif table == 'delivery_rates':
        allowed = {'price'}
    else:
        allowed = {key for row in card[table] for key in row}
    if field not in allowed:
        raise ValueError('Unknown table field')
    if item is None and kind in ('candidate', 'unknown'):
        return None, None
    if not _text(item):
        raise ValueError('Missing item')
    rows = [r for r in card[table] if r['item_id'] == item]
    if len(rows) != 1:
        raise ValueError('Unknown or ambiguous position')
    return rows[0], f'{table}/{item}/{field}'


def _delivery(queue, event, address, barrier):
    if (not _text(event.get('question_id')) or not _text(event.get('response_id'))
            or not _natural(event.get('generation'))):
        raise ValueError('Invalid playback link')
    link = Event('processed', **{k: event.get(k) for k in _LINK})
    question = queue.questions.get(link.question_id)
    if not question or question.address != address:
        raise ValueError('Different question address')
    # Outcomes describe a particular playback, not necessarily the latest one.
    confirming = event['kind'] == 'confirmed'
    start = max(queue.attempt_history_start, barrier)
    for index in reversed(range(start, len(queue.history))):
        latest = queue.history[index]
        if (not latest.is_recap and latest.status != 'cancelled'
                and queue.questions[latest.question_id].address == address
                and (confirming or latest.matches(link))):
            break
    else:
        raise ValueError('No fresh delivery')
    active = queue.active
    if (confirming and active and not active.is_recap and active.status != 'selected'
            and queue.questions[active.question_id].address == address):
        raise ValueError('New delivery in progress')
    expected = _BREAKS.get(event.get('reason'), 'processed')
    if (not latest.matches(link) or latest.status != expected
            or not _text(latest.text)):
        raise ValueError('No matching delivery')
    if confirming and latest.card_version is not None and latest.card_version != event['base_version']:
        raise ValueError('Card changed after commit')
    return question, latest, index


def _distinct_assent_sources(state, previous, event):
    left, right = previous['source'], event['source']
    if left['turn_id'] != right['turn_id'] or left['revision'] != right['revision']:
        return False
    # Timestamps locate individual mentions, not the turn as a whole.
    first = _reservation(state, previous)
    second = _reservation(state, event)
    if first or second:
        return (first is not None and second is not None
                and first['item_id'] == previous['item_id']
                and second['item_id'] == event['item_id']
                and first['fragment_id'] != second['fragment_id'])
    return (left['time_ms'] == right['time_ms']
            and _normalize(left['quote']) != _normalize(right['quote']))


def _check_answer(state, event, question, answer, index):
    _speech(answer)
    if answer['turn_id'] == question.turn_id:
        raise ValueError('Question is not its own answer')
    for q in state['questions']:
        prior = q.get('answer')
        if q.get('attempt_id') != state['attempt_id'] or not prior:
            continue
        if prior['turn_id'] != answer['turn_id']:
            # Observations may be submitted in reverse delivery order.
            if 'delivery_index' in q:
                earlier, later = (prior, answer) if q['delivery_index'] < index else (answer, prior)
                if earlier['time_ms'] >= later['time_ms']:
                    raise ValueError('Obsolete answer')
            continue
        # Distinct addressed fragments of one statement can share its assent,
        # never across fields, tables, independent turns or failed retries.
        previous = state['events'][q['event_id']]
        if not (event['kind'] == previous['kind'] == 'confirmed' and question.field in _KEY_FIELDS
                and q['table_key'] == question.table_id and q['field'] == question.field
                and q['item_id'] != question.item_id and _same_fragment(prior, answer)
                and _distinct_assent_sources(state, previous, event)):
            raise ValueError('Answer already used')


def _pending_from_previous_attempt(state, questions):
    for q in questions:
        if (q['status'] != 'planned' or q['attempt_id'] == state['attempt_id']
                or q['table_key'] is None or q['item_id'] is not None):
            continue
        origin = state['events'][q['event_id']]
        if all(origin[k] == state[k] for k in ('campaign_id', 'contact_id')):
            yield q


def _restore_address_questions(state, queue):
    start = queue.attempt_history_start
    processed = {a.question_id for a in queue.history[:start]
                 if not a.is_recap and a.status == 'processed'}
    for q in _pending_from_previous_attempt(state, state['questions']):
        key = q['question_id']
        question = queue.questions.get(key)
        # A callback may itself end before the pending retry is enqueued.
        if question is None:
            q.update(attempt_id=state['attempt_id'], delivery_start=start)
            continue
        if question.address != (q['table_key'], None, q['field']):
            continue
        if isinstance(question.source, dict) and question.source != q['source']:
            continue
        if key in processed and queue.statuses[key] == 'processed':
            # Only the playback ended. Keep the candidate, issue a fresh enqueue ID.
            attempt = state['attempt_id']
            serial = 0
            while True:
                retry = f"address-callback:{serial}:{len(attempt)}:{attempt}:{q['event_id']}"
                if retry not in queue.questions:
                    break
                serial += 1
            q['question_id'] = retry
        # A question first enqueued on callback is absent from restored_ids.
        elif key not in queue.restored_ids and key not in queue.open_ids() and not any(
                a.question_id == key and not a.is_recap and a.status != 'cancelled'
                for a in queue.history[start:]):
            continue
        q.update(attempt_id=state['attempt_id'], delivery_start=start)


def _record_question(state, queue, event, address, path):
    candidate = state.get('candidates', {}).get(state['attempt_id'], {}).get(path)
    barrier = candidate['start'] if candidate and event['kind'] == 'confirmed' else 0
    # A first observation can arrive after its own readback. A correction cannot.
    if barrier and address[2] in _KEY_FIELDS and path not in state['facts']:
        origin = state['events'][candidate['event_id']]
        if candidate.get('initial') and _same_observation(origin, event):
            barrier = 0
    if path is None:
        origin = next((q for q in state['questions'] if q['status'] == 'planned'
                       and q['attempt_id'] == state['attempt_id'] and q['question_id'] == event.get('question_id')
                       and (q['table_key'], q['item_id'], q['field']) == address), None)
        if not origin:
            raise ValueError('Unknown address question')
        barrier = origin['delivery_start']
    question, attempt, index = _delivery(queue, event, address, barrier)
    link = {k: event[k] for k in _LINK}
    if any(q.get('attempt_id') == state['attempt_id'] and all(q.get(k) == v for k, v in link.items())
           for q in state['questions']):
        raise ValueError('Delivery already used')
    answer = None
    if attempt.status != 'processed':
        if (event['kind'] != 'unknown' or event['source'] != link
                or not _natural(event['source']['generation'])):
            raise ValueError('Interrupted question has no answer')
        outcome = 'interrupted'
    else:
        outcome = 'failed' if event['kind'] == 'unknown' else 'answered'
        if outcome == 'answered' and question.field in _KEY_FIELDS:
            _verify_readback(event, question, attempt.text, queue, state)
            answer = event['answer']
        else:
            answer = event['source']
        _check_answer(state, event, question, answer, index)
    table, item, field = address
    state['questions'].append(dict(**link, table_key=table, item_id=item, field=field,
        attempt_id=state['attempt_id'], kind=question.kind, status=attempt.status,
        text=attempt.text, outcome=outcome, event_id=event['event_id'],
        answer=answer, delivery_index=index))
    if path is None:
        state['questions'][-1]['origin_event_id'] = origin['event_id']
        if outcome == 'failed':
            # A processed ID is terminal; interrupted IDs are reevaluated by the queue.
            origin.update(question_id='address-retry:' + event['event_id'], delivery_start=index + 1)
    return index


def _counts(state):
    events = []
    for q in state['questions']:
        if q.get('attempt_id') != state['attempt_id'] or q.get('status') != 'processed':
            continue
        if q['table_key'] is not None and q['item_id'] is None:
            continue
        position = f"{q['table_key']}/{q['item_id']}" if q['table_key'] is not None else ''
        events.append(ClarificationEvent(q['question_id'], position,
            q['field'], 'retry' if q['kind'] == 'clarification' else 'initial', q['outcome']))
    return {(f'{position}/{field}' if position else field): count_clarifications(events, position=position, field=field)
            for position, field in {(e.position, e.field) for e in events}}


def _same_value(left, right):
    if _unit_key(left['unit']) != _unit_key(right['unit']):
        return False
    a, b = left['value'], right['value']
    if isinstance(a, str) and isinstance(b, str):
        return _normalize(a) == _normalize(b)
    return isinstance(a, bool) == isinstance(b, bool) and a == b


def _check_revision(state, address, event):
    table, item, field = address
    source = event['source']
    if table is not None and item is None and _reservation(state, event):
        # Reservation freshness was checked per mention, not per turn.
        return
    for prior in state.get('events', {}).values():
        if (prior['attempt_id'] != state['attempt_id'] or prior['kind'] == 'reference'
                or prior.get('reason') in _BREAKS
                or prior.get('table_key') != table or prior.get('item_id') != item or prior['field'] != field):
            continue
        old = prior['source']
        if old['turn_id'] == source['turn_id']:
            if old['revision'] > source['revision']:
                raise ValueError('Obsolete source revision')
            if old['revision'] == source['revision'] and (table is None or item is not None):
                # Discarding an unverified extraction does not assert a different value.
                discarded = prior['kind'] == 'candidate' and event['kind'] == 'unknown'
                if not _same_fragment(old, source) or not (discarded or _same_value(prior, event)):
                    raise ValueError('Conflicting source revision')
        # A failed answer on another turn is not a correction. Its delivery
        # can be reported out of order and still counts towards review.
        elif 'unknown' in (prior['kind'], event['kind']):
            continue
        # Unassigned fragments can describe different lots in either order.
        if (table is None or item is not None) and old['time_ms'] > source['time_ms']:
            raise ValueError('Source predates correction')


def _verify_scalar(value, quote):
    text = _normalize(quote).rstrip('.!')
    if type(value) is bool:
        valid = text == ('да' if value else 'нет')
    elif type(value) in (int, float):
        valid = (re.fullmatch(r'-?[0-9]+(?:[.,][0-9]+)?', text)
                 and Decimal(text.replace(',', '.')) == Decimal(str(value)))
    else:
        unknown = re.fullmatch(r'(?:(?:я|мы) )?(?:пока )?(?:не знаю|не знаем|неизвестно|не помню|'
                               r'затрудняюсь ответить|не могу сказать|нет данных)', text.rstrip(' ?…'))
        valid = not unknown and _normalize(value) == text
    if not valid:
        raise ValueError('Unsupported statement')


def _same_field_fragment(origin, event):
    return (origin['attempt_id'] == event['attempt_id']
            and origin.get('table_key') == event.get('table_key')
            and not _distinct_mentions(origin, event)
            and origin['field'] == event['field'] and _same_fragment(origin['source'], event['source']))


def _same_observation(origin, event):
    return _same_field_fragment(origin, event) and _same_value(origin, event)


def _fragment_owners(state, event):
    """Replacing the delivery barrier does not release an earlier fragment."""
    events = state.get('events', {})
    owners, provisional = set(), set()
    if event.get('item_id') is None and event.get('table_key') is not None:
        bindings = turn_bindings(state, event['table_key'], event['source'], attempt_id=event['attempt_id'])
        provisional.update(b['item_id'] for b in _matching_bindings(bindings, event))
    for prior in events.values():
        if prior['kind'] not in ('candidate', 'confirmed') or not _same_field_fragment(prior, event):
            continue
        if prior['kind'] == 'confirmed':
            owners.add(prior.get('item_id'))
        elif prior.get('item_id') is not None:
            provisional.add(prior['item_id'])
    # A later readback can bind an earlier fragment as well as its own.
    owners.update(q['resolved_item_id'] for q in state['questions']
                  if q['status'] == 'resolved' and _same_field_fragment(events[q['event_id']], event))
    return owners, provisional


def check_fragment_owner(state, *, table_key, item_id, field, source):
    """Check evidence even when a suggestion has no value to apply."""
    event = dict(attempt_id=state['attempt_id'], table_key=table_key, item_id=item_id,
                 field=field, source=source)
    _check_reservation(state, event)
    owners, provisional = _fragment_owners(state, event)
    if (owners | provisional) - {item_id}:
        raise ValueError('Statement belongs to another item')
    if any(q['status'] == 'planned' and q['item_id'] is None
           and _same_field_fragment(state['events'][q['event_id']], event) for q in state['questions']):
        raise ValueError('Unresolved statement owner')


def _address_questions(state, event):
    exact, compatible = [], []
    for q in state['questions']:
        if (q['status'] not in ('planned', 'resolved') or q['item_id'] is not None
                or q['attempt_id'] != state['attempt_id']
                or q['table_key'] != event.get('table_key') or q['field'] != event['field']):
            continue
        origin = state['events'][q['event_id']]
        if _same_field_fragment(origin, event):
            exact.append(q)
        elif _same_value(origin, event):
            compatible.append(q)
    # A corrected extraction still identifies its own question, never a neighbour's.
    return exact or compatible


def _resolves_address(question, origin, event, delivery_index):
    old, source = origin['source'], event['source']
    if origin['attempt_id'] == event['attempt_id']:
        if old['turn_id'] == source['turn_id']:
            if old['revision'] == source['revision']:
                # The exact fragment establishes the link even for a direct scalar fact.
                return _same_fragment(old, source)
            if source['revision'] < old['revision'] or source['time_ms'] < old['time_ms']:
                return False
        elif source['time_ms'] <= old['time_ms']:
            return False
    # Restored questions use the new attempt's delivery barrier, not the old clock.
    return (not question.get('requires_origin') and delivery_index is not None
            and delivery_index >= question['delivery_start'])


def _confirm_address(state, event, delivery_index):
    binding = _reservation(state, event)
    if binding:
        # A revision can change both label and value. Resolve the whole chain
        # of questions for this field, not a neighbour with the same price.
        resolved = False
        for q in state['questions']:
            if (q['status'] != 'planned' or q['item_id'] is not None
                    or q['table_key'] != event['table_key'] or q['field'] != event['field']):
                continue
            origin = state['events'][q['event_id']]
            prior = _reservation(state, origin)
            if (prior and prior['revision'] <= binding['revision']
                    and all(prior[k] == binding[k] for k in ('attempt_id', 'turn_id', 'item_id'))):
                q.update(status='resolved', resolved_item_id=binding['item_id'], resolved_by=event['event_id'])
                resolved = True
        if resolved:
            return
    pending = []
    for question in _address_questions(state, event):
        origin = state['events'][question['event_id']]
        if question['status'] != 'planned' or not _resolves_address(question, origin, event, delivery_index):
            continue
        owners, provisional = _fragment_owners(state, origin)
        if (owners | provisional) <= {event['item_id']}:
            pending.append(question)
    if len(pending) != 1:
        return
    question = pending[0]
    question.update(status='resolved', resolved_item_id=event['item_id'], resolved_by=event['event_id'])


def _observe(state, event, queue):
    kind, source = event['kind'], event['source']
    table, item, field = address = event.get('table_key'), event.get('item_id'), event['field']
    key = event.get('question_id')
    question = queue.questions.get(key) if _text(key) else None
    row, path = _row(state, table, item, field, kind, question)
    value, unit = event['value'], event['unit']
    if unit is not None and (type(value) not in (int, float) or not _text(unit)):
        raise ValueError('Invalid unit')
    if kind != 'unknown':
        if type(value) not in (str, int, float, bool) or isinstance(value, str) and not value.strip():
            raise ValueError('Invalid value')
        if field in ('volume', 'amount', 'price') and type(value) not in (int, float):
            raise ValueError('Expected number')
        if field in ('shipment', 'product', 'quality', 'company', 'vat') and not _text(value):
            raise ValueError('Expected text')
    if kind == 'reference':
        if type(source) is not dict or not _text(source.get('tool_call_id')):
            raise ValueError('Missing tool source')
        return
    reason = event.get('reason')
    if kind == 'unknown':
        if value is not None or unit is not None or not _text(reason):
            raise ValueError('Expected null and reason')
    elif kind not in ('confirmed', 'candidate') or reason is not None:
        raise ValueError('Invalid observation')
    linked = any(k in event for k in _LINK)
    if reason not in _BREAKS:
        _speech(source)
        _check_reservation(state, event)
        if kind == 'unknown' and linked and _normalize(source['quote']).rstrip('.!') in _ASSENT:
            raise ValueError('Assent is not a failed clarification')
        _check_revision(state, address, event)
    if kind in ('candidate', 'confirmed'):
        owners, provisional = _fragment_owners(state, event)
        if item is not None and (owners | provisional) - {item}:
            raise ValueError('Statement belongs to another item')
        bound = bool(owners)
    if kind == 'candidate':
        current = state.get('candidates', {}).get(state['attempt_id'], {}).get(path)
        if bound or (current and _same_observation(state['events'][current['event_id']], event)):
            return
        # A commit already in flight will occupy the next history entry.
        start = len(queue.history) + int(queue.active is not None and queue.active.status != 'selected')
        if path is None:
            # A new event ID for the same fragment must not restart a retry or reopen a resolution.
            if any(q['status'] == 'planned' and q['item_id'] is None
                   and _same_field_fragment(state['events'][q['event_id']], event)
                   for q in state['questions']):
                return
            matches = _address_questions(state, event)
            peers = [q for q in matches if q['status'] == 'planned']
            for peer in peers:
                peer['requires_origin'] = True
            state['questions'].append(dict(question_id='address:' + event['event_id'], table_key=table,
                item_id=None, field=field, status='planned', kind='clarification',
                requires_origin=bool(matches),
                attempt_id=state['attempt_id'], event_id=event['event_id'], delivery_start=start,
                source=dict(turn_id=source['turn_id'], revision=source['revision'], text=source['quote'])))
        else:
            candidates = state.setdefault('candidates', {}).setdefault(state['attempt_id'], {})
            candidates[path] = dict(start=start, event_id=event['event_id'], initial=current is None)
        return
    if kind == 'confirmed' and not linked and field not in _KEY_FIELDS and bound:
        raise ValueError('Statement already confirmed')
    delivery_index = None
    if linked:
        delivery_index = _record_question(state, queue, event, address, path)
    elif (path is None or reason in _BREAKS or reason == 'unknown_answer'
          or kind == 'confirmed' and field in _KEY_FIELDS):
        raise ValueError('Delivery required')
    if path is None:
        return  # The outcome belongs to the address question, not a row.
    previous = state['facts'].get(path)
    if kind == 'confirmed':
        if item is not None:
            _confirm_address(state, event, delivery_index)
        if field in _KEY_FIELDS:
            if (previous and previous['confirmation'] == 'confirmed'
                    and previous['source'].get('attempt_id') == state['attempt_id']):
                old = previous['source']['statement']
                revised = (source['turn_id'] == old['turn_id'] and source['revision'] > old['revision'])
                if not revised and source['time_ms'] <= previous['source']['answer']['time_ms']:
                    raise ValueError('Obsolete correction')
            source = dict(statement=source, answer=event['answer'], attempt_id=state['attempt_id'],
                          **{k: event[k] for k in _LINK})
        else:
            _verify_scalar(value, source['quote'])
    count = _counts(state).get(path)
    failures = count.count if count else 0
    late = kind == 'unknown' and delivery_index is not None and any(
        q['attempt_id'] == state['attempt_id'] and q.get('delivery_index', -1) > delivery_index
        and (q['table_key'], q['item_id'], q['field']) == address for q in state['questions'])
    if kind == 'unknown' and (row.get(field) is not None or late):
        # An unanswered correction is not a withdrawal of the original offer.
        if previous:
            previous['clarifications'] = failures
        return
    history = []
    if previous:
        history = previous.pop('history', [])
        history.append(previous)
    row[field] = value
    state['facts'][path] = dict(value=value, unit=unit, confirmation=kind, source=source,
        reason=reason, clarifications=failures, history=history)


def _session_snapshot(state, questions):
    snapshot = questions.snapshot()
    scope = snapshot.contact[1:] + snapshot.address
    if (state.get('owner_id', snapshot.contact[0]) != snapshot.contact[0]
            or any(state.get(k) != v for k, v in zip(_SCOPE, scope))):
        raise ValueError('Invalid question owner')
    return snapshot


def restore_facts(state, *, questions):
    """Use the returned state before the first fact_result/enqueue on callback."""
    snapshot = _session_snapshot(state, questions)
    result = deepcopy(state)
    _restore_address_questions(result, snapshot.state)
    return result


def apply_fact(state, event, *, questions):
    """Return a new state or reject the entire observation before publishing it."""
    snapshot = _session_snapshot(state, questions)
    if (type(event) is not dict or not _text(event.get('event_id'))
            or not {'kind', 'field', 'value', 'unit', 'source'} <= event.keys()
            or not _natural(event.get('base_version')) or not _natural(state.get('version'))
            or event.get('owner_id', snapshot.contact[0]) != snapshot.contact[0]
            or any(event.get(k) != state[k] for k in _SCOPE)):
        raise ValueError('Invalid event or owner')
    key = event['event_id']
    try:
        payload = json.dumps(event, sort_keys=True, allow_nan=False)
    except TypeError as error:
        raise ValueError('Invalid event data') from error
    if key in state.get('events', {}):
        if json.dumps(state['events'][key], sort_keys=True) != payload:
            raise ValueError('Conflicting event')
        return deepcopy(state)
    if event['base_version'] != state['version']:
        raise ValueError('Stale observation')
    result = deepcopy(state)
    event = deepcopy(event)
    _restore_address_questions(result, snapshot.state)
    _observe(result, event, snapshot.state)
    result.setdefault('events', {})[key] = event
    # Journal a replay under its own ID without invalidating a versioned readback.
    if (event['kind'] != 'candidate' or result['questions'] != state['questions']
            or result.get('candidates') != state.get('candidates')):
        result['version'] += 1
    return result


def fact_result(state, *, schema, funnel, context):
    checked = validate_card(schema, state['card'])
    counts = _counts(state)
    facts = deepcopy(state['facts'])
    for path, fact in facts.items():
        fact['clarifications'] = counts[path].count if path in counts else 0
    ctx = dict(context)
    if any(c.threshold_reached for c in counts.values()):
        ctx['mandatory_review'] = True
    questions = deepcopy(state['questions'])
    # The contact still needs clarification, but the old playback cannot authorize it.
    for q in _pending_from_previous_attempt(state, questions):
        q['attempt_id'] = state['attempt_id']
        q.pop('delivery_start', None)
    tables = {f['key'] for f in schema['fields'] if f['type'] == 'array<object>'}
    for path in checked['ask']:
        if path in tables or path in counts and counts[path].threshold_reached:
            continue
        table, _, tail = path.partition('/')
        item, _, field = tail.rpartition('/')
        address = dict(table_key=table if tail else None, item_id=item if tail else None,
                       field=field or path, attempt_id=state['attempt_id'])
        deliveries = sum(all(q.get(k) == v for k, v in address.items()) for q in questions)
        questions.append(dict(question_id=f"ask:{state['attempt_id']}:{path}:{deliveries}",
            **address, kind='clarification' if deliveries else 'base', status='planned'))
    if (any(q['status'] == 'planned' and q['attempt_id'] == state['attempt_id'] for q in questions)
            or any(f['confirmation'] == 'unknown' for f in state['facts'].values())):
        ctx['open_question'] = True
    decision = preview(schema, funnel, checked['card'], ctx)
    return dict(decision, card=checked['card'], facts=facts, questions=questions,
                complete=checked['complete'], missing=checked['missing'])
