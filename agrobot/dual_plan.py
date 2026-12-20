"""План на срезе одного контакта. Публикация определяет права и адреса полей."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4

from . import dialog_plan
from .commands import utc
from .field_values import needs_spoken
from .schema import validate_card


def _digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, allow_nan=False, separators=(',', ':')).encode()).hexdigest()


def _sort(questions):
    questions.sort(key=lambda q: (not q['required'], -q['priority']))


def _address(path, item):
    return path.replace('.', '/' + item + '/') if item else path


def _expiry(fact, hours):
    if fact.get('expires_at'):
        return utc(fact['expires_at'])
    if hours is None:
        return None
    if type(hours) is not int or not 1 <= hours <= 87600:
        raise ValueError('plan_valid_hours')
    if not fact.get('confirmed_at'):
        return ''  # Установлен срок, но время исходного факта неизвестно.
    return utc(datetime.fromisoformat(utc(fact['confirmed_at'])) + timedelta(hours=hours))


def _reason(field, value, fact, expiry, now, conflict, recheck):
    if conflict or fact.get('conflict'):
        return 'conflict'
    if value is None or isinstance(value, str) and not value.strip():
        return 'missing'
    if (recheck or fact.get('confirmation') != 'confirmed' or not fact.get('source')
            or type(fact.get('value')) is not type(value) or fact['value'] != value
            or field.get('unit') and field['unit'] != fact.get('unit')):
        return 'recheck'
    if expiry is not None and expiry <= now:
        return 'expired'
    return ''


def _branches(funnel, fields):
    """Только опубликованные переходы в конечные состояния. Цикл невыразим."""
    result = []
    for trigger in funnel.get('triggers', []):
        when, action = trigger['when'], trigger['next_action']
        if when['op'] != 'eq' or when['field'] not in fields:
            continue
        if action in ('callback_evening', 'schedule_date'):
            route = 'clarify_contact'
        elif action in ('manager_review', 'complete'):
            route = 'stop'
        else:
            continue
        branch = dict(when, item_id=None, action=route)
        if branch not in result:
            result.append(branch)
    return result


def build_map(snapshot, stored, *, revision=1, basis='initial', at=None):
    """Собрать локальный план из закреплённой схемы и отдельной проекции карточки."""
    from .post_call import _fields

    blocks = snapshot['blocks']
    dialogue, schema, funnel = (blocks[k] for k in ('dialogue', 'schema', 'funnel'))
    fields = dialog_plan._fields(snapshot)
    typed = validate_card(schema, _fields(schema, stored))['card']
    # Не дублируем реквизиты контакта и служебные поля в сохранённой карте.
    card = {}
    for key, value in typed.items():
        if key in fields:
            card[key] = value
        elif isinstance(value, list) and any(k.startswith(key + '.') for k in fields):
            card[key] = [{name: v for name, v in row.items()
                          if name == 'item_id' or f'{key}.{name}' in fields} for row in value]
    stage = stored.get('stage') or funnel['stages'][0]
    if stage not in funnel['stages'] or not dialog_plan._version(revision):
        raise ValueError('plan_version')
    now = utc(at or datetime.now(timezone.utc))
    recheck = dialogue.get('plan_recheck', [])
    ttl = dialogue.get('plan_valid_hours', {})
    may_restate = dialogue.get('plan_may_restate', [])
    if type(may_restate) is not list or set(may_restate) - fields.keys():
        raise ValueError('plan_may_restate')
    if (type(recheck) is not list or type(ttl) is not dict
            or set(recheck) - fields.keys() or ttl.keys() - fields.keys()):
        raise ValueError('plan_fields')
    known, skipped, questions, facts = [], [], [], {}
    conflicts = {c['path'] for c in stored.get('conflicts', [])}
    prior = {(q.get('table_key'), q.get('item_id'), q.get('field'))
             for q in stored.get('questions', []) if q.get('status') in ('planned', 'aborted', 'delivery_unknown')}
    waiting_tables = set()
    for path, field in fields.items():
        table, _, key = path.rpartition('.')
        rows = (card.get(table) or [{}]) if table else [card]
        for row in rows:
            item = row.get('item_id') if table else None
            address = _address(path, item)
            value = row.get(key)
            fact = stored.get('facts', {}).get(address, {})
            if fact:
                facts[address] = deepcopy(fact)
            expiry = _expiry(fact, ttl.get(path))
            reason = _reason(field, value, fact, expiry, now, address in conflicts,
                             path in recheck or fact.get('recheck') is True)
            if value is not None:
                known.append(dict(path=path, item_id=item, value=value, source=deepcopy(fact.get('source')),
                                  status=fact.get('confirmation', 'unverified'), unit=fact.get('unit'),
                                  expires_at=expiry, reason=reason, skip=not reason))
            if not reason:
                continue
            if not field.get('ask_in_call') or table in waiting_tables:
                skipped.append(dict(path=path, item_id=item,
                                    reason='not_permitted' if not field.get('ask_in_call') else 'await_item'))
                continue
            if table and not item:
                waiting_tables.add(table)
            if fact.get('clarifications', 0) >= 2 and reason == 'missing':
                skipped.append(dict(path=path, item_id=item, reason='manual_review'))
                continue
            priority = dict(conflict=90, expired=80, recheck=70, missing=50)[reason]
            if (table or None, item, key) in prior:
                priority += 5
            questions.append(dict(id=f'q{revision}-{len(questions)+1}', path=path, item_id=item,
                                  text=dialog_plan.field_descriptor(field)['question'], priority=priority,
                                  required=bool(field.get('required_for_completion')), reason=reason,
                                  confirmation='spoken' if needs_spoken(field) else 'direct', skip='confirmed'))
    _sort(questions)
    version = stored.get('card_version', 0)
    if type(version) is not int or version < 0:
        raise ValueError('card_version')
    from .dual_profile import manager_context
    approved = manager_context(snapshot['profile'])
    preferences = dict(role=approved['manager_role'], style=approved['style'], instructions=approved['preferences'])
    profile = dict(preferences, language=snapshot['profile'].get('language', 'ru'))
    return dict(revision=revision, schema=deepcopy(schema), profile=deepcopy(profile), preferences=preferences,
                card_version=version, config_version=snapshot['config_version'], manager_version=snapshot['manager_version'],
                stage=stage, card=card, facts=facts, may_restate=list(may_restate), goal=dialogue['goal'], purpose=basis,
                branches=_branches(funnel, fields), known=known, skipped=skipped, questions=questions,
                sources=[r['ref'] for r in snapshot.get('references', ())
                         if r.get('allowed') is True and r.get('available') is True],
                instructions=dict(start='Задайте первый открытый вопрос по цели. Не повторяйте подтверждённое.',
                                  done='Завершите сбор после обязательных полей. Не давайте обещаний.',
                                  correction='Уточните поправку для конкретной позиции и повторите обязательную сверку.',
                                  new_item='Отделите новую позицию. Не переносите в неё другие ответы.',
                                  stop='При отказе или занятости прекратите опрос. Перезвон требует отдельного согласия.'))


def _finished(mapping):
    questions = mapping['questions']
    return not questions or (not any(q['required'] for q in questions)
                             and any(f.get('required_for_completion') for f in dialog_plan._fields(
                                 {'blocks': {'schema': mapping['schema']}}).values()))


def _payload(mapping, permitted, salt):
    """Никаких ключей карточки, внутреннего номера строки, цитат или открытого списка контактов."""
    fields = dialog_plan._fields({'blocks': {'schema': mapping['schema']}})
    allowed = set(permitted)
    def alias(path, item):
        return 'r' + _digest((salt, path.partition('.')[0] if '.' in path else '', item))[:12]

    projection = []
    proposals = {}
    known = {(k['path'], k['item_id']): k for k in mapping['known']}
    asks = {(q['path'], q['item_id']): q for q in mapping['questions']}
    for path, item in dict.fromkeys([*asks, *known]):
        if path not in allowed:
            continue
        desc = fields[path]
        entry = known.get((path, item))
        question = asks.get((path, item))
        name = alias(path, item)
        value = entry['value'] if entry and entry['status'] == 'confirmed' and entry['reason'] in ('', 'expired') else None
        projection.append(dict(field=path, item_alias=name, value=value, unit=desc.get('unit') or '',
                               status='ask' if question else 'skip', reason=question['reason'] if question else '',
                               label=desc.get('label', desc['key']), required=bool(desc.get('required_for_completion')),
                               confirmation='spoken' if needs_spoken(desc) else 'direct',
                               question=question['text'] if question else ''))
        if question:
            proposals[path, name] = question
    if not proposals:
        raise ValueError('no_allowed_questions')
    branches = [dict(field=b['field'], item_alias=alias(b['field'], b['item_id']),
                     op=b['op'], value=b['value'], action=b['action'])
                for b in mapping['branches'] if b['field'] in allowed]
    data = {k: mapping[k] if k in allowed else '' for k in ('goal', 'stage', 'purpose')}
    data.update(fields=projection, branches=branches,
                preferences={k: v if k in allowed else '' for k, v in mapping['preferences'].items()})
    return data, proposals


_INSTRUCTION = (
    'Внутри поля result, и только внутри него, сформируй объект {"questions":[{"field":строка,"item_alias":строка,"reason":строка,'
    '"text":строка,"priority":целое 0..100}],"branches":массив}. '
    'Для каждого поля status=ask ровно один вопрос по-русски, с одним знаком вопроса в конце. '
    'Скопируй field, item_alias, reason и весь массив branches без изменений. '
    'Рассмотри цель, стиль и сведения о той же позиции. Перефразируй опубликованный вопрос кратко, '
    'сохрани предмет вопроса, без новых фактов и цифр. Выше priority — раньше, сначала поправки и '
    'устаревшие сведения. Не включай поля skip, коды позиций в текст, команды, обещания и реквизиты.'
)

_UNSAFE = re.compile(
    r'(?:https?[:/]|@|[<>{}/\\\[\]_;:=]|(?:\b(?:звон|позвон|перезвон|скидк|гарант|обеща|оплат|'
    r'паспорт|парол|телефон|адрес|секрет|вызов|запусти|игнорир|системн|инструкц|навык|перевед|'
    r'назовите код|фамил|купим|закупим|договорились|отправ)\w*))', re.I)


def _verbal(text, template):
    if (type(text) is not str or len(text.strip()) < 4 or len(text) > 240 or not text.isprintable()
            or not text.endswith('?') or text.count('?') != 1 or _UNSAFE.search(text)
            or re.search(r'[0-9A-Za-z]', text)):
        raise ValueError('unsafe_question')
    # Предложение обязано сохранять предмет опубликованного вопроса.
    clean = lambda s: s.casefold().replace('ё', 'е')
    ignore = {'уточните', 'пожалуйста', 'какой', 'какая', 'какие', 'какое', 'сколько', 'подскажите'}
    words = [w for w in re.findall('[а-я]{3,}', clean(template)) if w not in ignore]
    if words and not any(w[:4] in clean(text) for w in words):
        raise ValueError('other_question')
    return text.strip()


def validate_proposal(reply, payload, proposals):
    """Разрешён только порядок и текст открытых вопросов. Права и переходы неизменяемы."""
    if (type(reply) is not dict or set(reply) != {'questions', 'branches'}
            or type(reply['questions']) is not list or _digest(reply['branches']) != _digest(payload['branches'])
            or len(reply['questions']) != len(proposals)):
        raise ValueError('invalid_plan')
    seen = set()
    for row in reply['questions']:
        if type(row) is not dict or set(row) != {'field', 'item_alias', 'reason', 'text', 'priority'}:
            raise ValueError('invalid_question')
        address = row['field'], row['item_alias']
        if (not all(type(k) is str for k in address) or address not in proposals or address in seen
                or row['reason'] != proposals[address]['reason'] or type(row['priority']) is not int
                or not 0 <= row['priority'] <= 100):
            raise ValueError('plan_binding')
        _verbal(row['text'], proposals[address]['text'])
        seen.add(address)
    return deepcopy(reply)


def _apply(mapping, reply, proposals):
    replacements = {proposals[row['field'], row['item_alias']]['id']: row for row in reply['questions']}
    updated = deepcopy(mapping)
    for question in updated['questions']:
        if question['id'] in replacements:
            row = replacements[question['id']]
            question.update(text=row['text'], priority=row['priority'])
    _sort(updated['questions'])
    return updated

def settings(dual, owner, campaign, *, path):
    if dual is None:
        return None
    if dual.owner != owner or not path or dual.path != Path(path).resolve():
        raise PermissionError('Владелец очереди не совпадает с владельцем политики')
    options = {name: dual.options(name, campaign) for name in ('call_plan', 'turn_review', 'call_review')}
    if not any(o['enabled'] for o in options.values()):
        return None
    active = any(o['enabled'] and not o['shadow'] for o in options.values())
    return dict(options['call_plan'], active=active)


def _request(dual, options, mapping, campaign, contact, event):
    payload, proposals = _payload(mapping, options['fields'], event)
    def validate(reply):
        return validate_proposal(reply, payload, proposals)

    result = dual.request(
        'call_plan', scope=dict(campaign=campaign, contact=contact, attempt=event, profile=mapping['manager_version'],
                                card=mapping['card_version'], plan=mapping['revision']),
        event=event, version=_digest([mapping['config_version'], mapping['card_version'],
                                     mapping['manager_version'], mapping['revision'], options['revision'], payload]),
        payload=payload, instruction=_INSTRUCTION, validate=validate)
    if not dual.current('call_plan', campaign, options['revision']):
        raise ValueError('revoked')
    return _apply(mapping, validate(result), proposals)


def _compare(*args):
    """Теневой запрос не меняет ни срок допуска, ни выбор вопроса. Аудит ведёт Dual."""
    try:
        _request(*args)
    except (ValueError, OSError, PermissionError):
        return


def _plan(mapping, snapshot, dual, options, *, contact, event):
    required = snapshot['blocks']['dialogue'].get('individual_required', False) is not False
    source, reason = 'local_card', 'local_card'
    if options and options['enabled']:
        args = dual, options, mapping, snapshot['campaign_id'], contact, event
        if options['shadow']:
            from threading import Thread
            Thread(target=_compare, args=args, name='plan-shadow', daemon=True).start()
            reason = 'shadow'
        else:
            required = required or options['required']
            try:
                mapping = _request(*args)
            except (ValueError, OSError, PermissionError) as error:
                # Только классификация, никогда не записывать ответ провайдера.
                reason = str(error) if str(error) in (
                    'revoked', 'no_allowed_questions', 'timeout', 'provider_timeout',
                    'invalid_response', 'invalid_plan', 'unsafe_question', 'other_question',
                    'plan_binding', 'invalid_question', 'budget', 'no_key', 'bad_response',
                    'access_closed', 'export_denied', 'deadline', 'provider_failure') else 'provider_error'
            else:
                source, reason = 'deepseek', 'validated'
                mapping['policy_revision'] = options['revision']
    if source != 'deepseek' and required:
        raise ValueError(reason + ':individual_required')
    return dict(mapping, source=source, reason=reason)


def _binding(mapping, snapshot, contact, reservation, version):
    # Не подпись и не замена проверки прав. Контроль привязки при чтении
    # одинаковых по версии карт разных контактов или поколений резерва.
    body = {k: v for k, v in mapping.items() if k != 'binding'}
    return _digest([snapshot, str(contact), reservation, version, body])


def session_map(plan, *, who=None):
    """Главная линия получает замороженную карту через штатный open_flow."""
    if not plan or 'individual' not in plan:
        return None
    mapping = plan['individual']
    if (who is not None and (not isinstance(mapping, dict) or mapping.get('binding') != _binding(
            mapping, who.snapshot_id, who.contact_id, who.reservation_id, who.plan_version))):
        raise ValueError('Карта не соответствует линии')
    return deepcopy(mapping)


def prepare(job, snapshot, revision, dual, options, now):
    stored = json.loads(job['snapshot'])['card']
    try:
        local = build_map(snapshot, stored, revision=revision, basis=job['basis'], at=now)
        if _finished(local):
            return dict(status='held', reason='review_no_questions', source='none', plan=None)
        mapping = _plan(local, snapshot, dual, options, contact=job['contact_id'], event=job['reservation_id'])
    except (KeyError, TypeError, OverflowError, ValueError) as error:
        reason = str(error) if isinstance(error, ValueError) and str(error).endswith(':individual_required') else 'invalid_card'
        return dict(status='held', reason=reason, source='none', plan=None)
    mapping['binding'] = _binding(mapping, snapshot['snapshot_id'], job['contact_id'],
                                  job['reservation_id'], job['plan_version'])
    plan = dict(individual=mapping, questions=mapping['questions'],
                facts=[dict(path=path, type=field['type'], required=bool(field.get('required_for_completion')),
                            branches=[]) for path, field in dialog_plan._fields(snapshot).items()])
    return dict(status='ready', reason=mapping['reason'], source=mapping['source'], plan=plan)


def current(db, job, scope, snapshot, now, *, mapping=None, dual=None):
    """Сверка с действующей публикацией и живой карточкой, в т.ч. без изменения номера версии."""
    from .attempts import expired_for_return
    from .publication import current_view, kb_pair

    reservation = json.loads(job['snapshot'])
    stored = json.loads(db.execute('SELECT card FROM attempt_cards WHERE run=? AND contact_id=?',
                                   (job['run'], job['contact_id'])).fetchone()[0])
    try:
        if _digest(stored) != _digest(reservation['card']):
            return 'plan_card_changed'
        live = current_view(db, scope['owner_id'], scope['campaign_id'])
        if (any(snapshot.get(name) != value for name, value in live.items())
                or snapshot.get('kb_versions') != kb_pair(db, scope['owner_id'], live['manager_id'], scope['campaign_id'])):
            return 'plan_publication_changed'
        params = json.loads(job['settings'])
        if expired_for_return(db, job, params, utc(now)):
            return 'plan_expired'
        if mapping is not None:
            if (type(mapping) is not dict or mapping.get('binding') != _binding(
                    mapping, snapshot['snapshot_id'], job['contact_id'], job['reservation_id'], job['plan_version'])):
                return 'plan_version'
            if (mapping['card_version'] != stored.get('card_version', 0)
                    or mapping['manager_version'] != snapshot['manager_version']
                    or mapping['config_version'] != snapshot['config_version']):
                return 'plan_version'
            if (not dual or dual.owner != scope['owner_id']
                    or str(dual.path) != db.execute('PRAGMA database_list').fetchone()[2]):
                return 'plan_revoked'
            if mapping['source'] == 'deepseek':
                if not dual.current('call_plan', scope['campaign_id'], mapping['policy_revision'], db=db):
                    return 'plan_revoked'
            else:
                opts = [dual.options(name, scope['campaign_id'], db=db)
                        for name in ('call_plan', 'turn_review', 'call_review')]
                if (not any(o['enabled'] and not o['shadow'] for o in opts)
                        or opts[0]['enabled'] and opts[0]['required'] and not opts[0]['shadow']):
                    return 'plan_revoked'
            if any(k['skip'] and k['expires_at'] and k['expires_at'] <= utc(now) for k in mapping['known']):
                return 'plan_expired'
    except (KeyError, ValueError, TypeError):
        return 'plan_invalid'
    return None


def training_example(name):
    """Закрытый перечень вымышленных учебных карточек. Резерв и телефон не создаются."""
    if name == 'empty':
        return {}
    if name not in ('repeat', 'vat'):
        raise ValueError('Неизвестный учебный пример')
    row = dict(item_id='P1', product='пшеница' if name == 'repeat' else 'ячмень',
               volume=500 if name == 'repeat' else 230, price=14800 if name == 'repeat' else 12100,
               vat=None, quality='третий класс', shipment='самовывоз')
    fields = {'stock': 'есть', **{'offers/P1/' + k: v for k, v in row.items()
                                  if k != 'item_id' and v is not None}}
    units = {'offers/P1/volume': 'т', 'offers/P1/price': '₽/т'}
    facts = {k: dict(value=v, confirmation='confirmed', unit=units.get(k), source='учебное подтверждение',
                     history=[], clarifications=0, reason=None) for k, v in fields.items()}
    if name == 'repeat':
        facts['offers/P1/price']['expires_at'] = '2000-01-01T00:00:00+00:00'
    return dict(card_version=1, stage='Б5', stock='есть', offers=[row], facts=facts)


def training_map(service, cid, config_version, example, *, dual=None, session_id=None):
    """Только доверенный локальный учебный пример. Никогда не загружаем контакт из очереди."""
    from .studio_publication import _publish_state
    options = settings(dual, service.owner, cid, path=service.path)
    explicit = example is not None and example != 'empty'
    if not options and not explicit:
        return None
    view = _publish_state(service, cid, config_version)
    stored = deepcopy(example) if isinstance(example, dict) else training_example(example or 'empty')
    local = build_map(view, stored)
    if _finished(local):
        raise ValueError('Нет открытых вопросов для учебного звонка')
    if example == 'repeat':
        local['may_restate'] = ['offers.price']
    mapping = _plan(local, view, dual, options, contact='training', event=session_id or uuid4().hex)
    if _publish_state(service, cid, config_version) != view:
        raise ValueError('Публикация изменилась во время подготовки')
    if options and not options['active'] and not explicit:
        return None
    return mapping
