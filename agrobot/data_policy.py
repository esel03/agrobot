"""Закрытый словарь синтетической демонстрации. Незнакомые данные остаются локально."""

import re
from threading import Lock
from uuid import uuid4


FILTER_VERSION = 'agro-synthetic-5'
CHECK_PURPOSES = ('dialog_check', 'dialog_clarify')
_NUMBER = r'(?:[0-9]{1,6}|[0-9]{1,3} [0-9]{3})(?:[.,][0-9]{1,2})?'
_FRAGMENT = re.compile(
    rf'(?:цена {_NUMBER} (?:рублей|рубля|рубль|руб|₽)(?: за (?:тонну|партию))?'
    rf'|объ[её]м {_NUMBER} (?:тонн|тонны|тонна|кг)|ндс включ[её]н|без ндс)\.?')


def disclosure_digits(payload):
    return sum(c.isdigit() for c in payload['fragment']) + len(str(payload['revision']))


class DialogDisclosures:
    """One attempt, across both purposes and replacement check handlers."""
    def __init__(self):
        self._lock = Lock()
        self._digits = 0
        self._turns = set()
        self._whole_turn = False
        self._topics = set()

    def reserve(self, final, payload):
        fragment = payload['fragment']
        whole = fragment == final['text'].strip()
        topic = fragment.lower().split()[0].replace('ё', 'е')
        if topic == 'без':
            topic = 'ндс'
        with self._lock:
            # Never reconstruct a dialogue from whole turns, repeat a source,
            # or combine variants of one assertion, even after a network error.
            if (final['turn_id'] in self._turns or topic in self._topics
                    or whole and self._whole_turn or not _dialog(payload, self._digits)):
                return False
            self._digits += disclosure_digits(payload)
            self._turns.add(final['turn_id'])
            self._topics.add(topic)
            self._whole_turn |= whole
            return True


def _dialog(payload, prior_digits):
    if type(payload) is not dict or set(payload) != {'fragment', 'lot', 'revision'}:
        return None
    fragment, lot, revision = payload['fragment'], payload['lot'], payload['revision']
    if (type(lot) is not str or not re.fullmatch('[A-Z]', lot)
            or type(revision) is not int or not 0 <= revision <= 999999
            or type(fragment) is not str or len(fragment) > 96
            or not _FRAGMENT.fullmatch(fragment.lower())
            or type(prior_digits) is not int or prior_digits < 0
            or prior_digits + disclosure_digits(payload) >= 10):
        return None
    return payload.copy()


_GOAL = re.compile(
    r'(?:уточнить|узнать|собрать|проверить|согласовать|запросить|получить) '
    r'(?:условия (?:закупки|продажи|поставки|оплаты)|наличие|остаток|объ[её]м|цену|качество|'
    r'сроки?(?: поставки| отгрузки)?|дату отгрузки)|(?:check|clarify) (?:purchase terms|supply|stock|price)')
_SUBJECT = re.compile(
    r'(?:(?:фуражная|продовольственная) )?(?:пшеница|рожь|кукуруза|соя|мука)|'
    r'зерно|ячмень|ов[её]с|подсолнечник|масло|сахар|картофель|горох|гречиха|рапс|wheat|grain|barley|corn')
# Разные формулировки одной темы не должны складываться в обмен репликами.
_FACT = re.compile(
    r'(?P<basis>(?:базис поставки|место отгрузки) — (?:склад|элеватор))|'
    r'(?P<shipping>(?:поставка|отгрузка) — (?:доставка|самовывоз))|'
    r'(?P<price>цена (?:включает ндс|за тонну|— (?:с|без) ндс)|ндс — включ[её]н|price per ton)|'
    r'(?P<unit>единица измерения — (?:тонна|кг|т))|'
    r'(?P<currency>валюта — (?:рубли|руб))')
_KEYS = set('''offer offers item items product products batch batches lot lots name available stock volume
quantity amount weight price unit units currency vat tax quality characteristics specs moisture protein
gluten grade class shipment shipping dispatch pickup delivery date time terms payment basis origin
region harvest crop variety type value minimum maximum min max total included rate packaging'''.split())


def _phrase(text):
    if (not isinstance(text, str) or not 1 <= len(text) <= 256
            or not re.fullmatch(r'[а-яёА-ЯЁa-zA-Z —–-]+', text)):
        return ''
    return re.sub(r' *[—–-] *', ' — ', ' '.join(text.lower().split()))


def _project(payload):
    if not isinstance(payload, dict) or set(payload) != {'goal', 'subject', 'fields', 'references'}:
        return None
    fields, refs = payload['fields'], payload['references']
    if not isinstance(fields, list) or not fields or not isinstance(refs, list):
        return None
    goal, subject = payload['goal'], payload['subject']
    if not _GOAL.fullmatch(_phrase(goal)) or not _SUBJECT.fullmatch(_phrase(subject)):
        return None
    topics = set()
    for ref in refs:
        if (not isinstance(ref, dict) or set(ref) != {'ref', 'text'}
                or not isinstance(ref['ref'], str) or not ref['ref'].strip()):
            return None
        fact = _FACT.fullmatch(_phrase(ref['text']))
        if not fact or fact.lastgroup in topics:
            return None
        topics.add(fact.lastgroup)
    selected = {}
    for field in fields:
        if (not isinstance(field, dict) or set(field) - {'path', 'type', 'required', 'branches'}
                or field.get('required') is not True or field.get('branches', []) != []
                or field.get('type') not in ('boolean', 'number', 'enum', 'string', 'datetime')):
            return None
        path = field.get('path')
        if (not isinstance(path, str) or path in selected or path.count('.') > 1
                or not _KEYS.issuperset(re.split('[._]', path))):
            return None
        selected[path] = dict(path=path, type=field['type'], required=True)
    labels = [dict(ref=uuid4().hex, text=ref['text']) for ref in refs]
    return dict(goal=goal, subject=subject, fields=list(selected.values()), references=labels)


def filter_outbound(mode, purpose, payload, *, permissions, provenance, prior_digits=0):
    def deny(reason):
        return dict(allowed=False, reason=reason, payload={}, filter_version=FILTER_VERSION)

    if mode is None or mode == 'LOCAL_ONLY':
        return deny('local_only')
    if mode != 'CLOUD_SYNTHETIC' or purpose not in ('dialog_plan', *CHECK_PURPOSES):
        return deny('export_closed')
    if (not isinstance(permissions, dict) or permissions.get('provider') is not True
            or permissions.get('fields') is not True):
        return deny('permission_denied')
    if (not isinstance(provenance, dict) or provenance.get('synthetic') is not True
            or provenance.get('actual_input') is not True):
        return deny('unverified_input')
    clean = _project(payload) if purpose == 'dialog_plan' else _dialog(payload, prior_digits)
    if not clean:
        return deny('not_whitelisted')
    return dict(allowed=True, reason='synthetic', payload=clean, filter_version=FILTER_VERSION)
