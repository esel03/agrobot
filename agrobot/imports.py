"""Проверка таблиц, подтверждение импорта и выборка без захвата номера."""

import csv
import json
from collections import Counter
from io import StringIO
from uuid import uuid4

from .commands import blocked, contact, utc
from .delivery import resolve_timezone
from .phones import normalize_phone
from .registry import attach_in_transaction
from .schema import validate_schema
from .storage import begin_write, connect


_DETAILS = ('enterprise', 'timezone')


def _scope(actor):
    if not isinstance(actor, dict):
        raise PermissionError('Нет доступа')
    scope = actor.get('owner_id'), actor.get('campaign_id')
    if not all(isinstance(value, str) and value.strip() for value in scope):
        raise PermissionError('Нет доступа')
    return scope


def _counts(rows):
    counts = Counter(row['status'] for row in rows)
    return dict(accepted=counts['accepted'], duplicates=counts['duplicate'], errors=counts['error'])


def _effective_details(row, card):
    return {key: row[key] or (card[key] if card else None) for key in _DETAILS}


def _check_details(row, previous):
    for key in _DETAILS:
        old = (previous[key] or '').strip()
        if old and row[key] and old != row[key]:
            row['errors'][key] = 'Конфликт реквизитов: требуется сверка'
            row['status'] = 'error'


def _check_duplicate(row, seen):
    phone = row['phone']
    _check_details(row, seen[phone])
    if not row['errors']:
        row['status'] = 'duplicate'
        seen[phone] = _effective_details(row, seen[phone])


def _parse(source, text, mapping, required):
    if source not in ('csv', 'paste') or not isinstance(text, str):
        raise ValueError('Ожидается CSV или вставка таблицы')
    reader = csv.reader(StringIO(text.removeprefix('\ufeff'), newline=''), strict=True,
                        delimiter=',' if source == 'csv' else '\t')
    headers = next(reader, [])
    if (not isinstance(mapping, dict) or 'phone' not in mapping
            or set(mapping) - {'phone', *_DETAILS}
            or not all(isinstance(h, str) and h.strip() and headers.count(h) == 1
                       for h in mapping.values())
            or len(set(mapping.values())) != len(mapping)):
        raise ValueError('Неверное сопоставление столбцов')
    columns = {key: headers.index(h) for key, h in mapping.items()}
    for number, cells in enumerate(reader, 2):
        errors = {}
        row = dict(row_number=number, enterprise=None, timezone=None, errors=errors)
        for key, index in columns.items():
            row[key] = (cells[index].strip() or None) if index < len(cells) else None
        if len(cells) > len(headers):
            errors['row'] = 'Лишние столбцы'
        try:
            row['phone'] = normalize_phone(row['phone'])
        except ValueError as exc:
            errors['phone'] = str(exc)
        if required and not row['enterprise']:
            errors['enterprise'] = 'Укажите предприятие'
        if row['timezone']:
            try:
                resolve_timezone(row['timezone'], None)
            except ValueError as exc:
                errors['timezone'] = str(exc)
        row['status'] = 'error' if errors else 'accepted'
        yield row


class ImportStore:
    def __init__(self, path, clock):
        self._db = connect(path)
        self._clock = clock

    def close(self):
        self._db.close()

    def preview_import(self, actor, source, text, mapping, schema):
        owner, campaign = _scope(actor)
        validate_schema(schema)
        required = any(f['key'] == 'enterprise' and f.get('required_before_call')
                       for f in schema['fields'])
        try:
            rows = list(_parse(source, text, mapping, required))
        except csv.Error as exc:
            raise ValueError('Некорректный формат таблицы') from exc
        seen = {}
        for row in rows:
            if row['errors']:
                continue
            phone = row['phone']
            if phone in seen:
                _check_duplicate(row, seen)
                continue
            card = self._db.execute('''SELECT enterprise, timezone FROM campaign_contacts
                JOIN recipients USING(recipient_id)
                WHERE owner_id=? AND campaign_id=? AND phone_e164=?''',
                (owner, campaign, phone)).fetchone()
            if card:
                _check_details(row, card)
            if not row['errors']:
                seen[phone] = _effective_details(row, card)

        key = uuid4().hex
        with self._db as db:
            db.execute('''INSERT INTO import_previews
                (import_id, owner_id, campaign_id, source, enterprise_required, rows_json)
                VALUES (?, ?, ?, ?, ?, ?)''', (key, owner, campaign, source, required, json.dumps(rows)))
        return dict(import_id=key, rows=rows, **_counts(rows))

    def commit_import(self, actor, import_id):
        owner, campaign = _scope(actor)
        if not isinstance(import_id, str) or not import_id.strip():
            raise ValueError('import_id')
        with self._db as db:
            begin_write(db)
            preview = db.execute('''SELECT p.*, e.receipt FROM import_previews p
                LEFT JOIN import_events e USING(import_id)
                WHERE owner_id=? AND campaign_id=? AND import_id=?''',
                (owner, campaign, import_id)).fetchone()
            if preview is None:
                raise PermissionError('Нет доступа')
            if preview['receipt'] is not None:
                return json.loads(preview['receipt'])

            rows = json.loads(preview['rows_json'])
            ids = []
            seen = {}
            for row in rows:
                if row['status'] == 'error':
                    continue
                phone = row['phone']
                if row['status'] == 'duplicate':
                    _check_duplicate(row, seen)
                    continue
                recipient_id, cid, created = attach_in_transaction(db, owner, campaign, phone)
                card = db.execute('SELECT enterprise, timezone FROM campaign_contacts WHERE contact_id=?',
                                  (cid,)).fetchone()
                _check_details(row, card)
                if row['errors']:
                    seen[phone] = card
                    continue
                seen[phone] = _effective_details(row, card)
                values = tuple(seen[phone][k] for k in _DETAILS)
                if values != tuple(card):
                    db.execute('''UPDATE campaign_contacts SET enterprise=?, timezone=?,
                                  version=version+? WHERE contact_id=?''', (*values, int(not created), cid))
                    if not created:
                        # Смена реквизитов не меняет захват ожидающего запрета.
                        db.execute('''UPDATE release_holds SET local_version_steps=local_version_steps+1
                                      WHERE recipient_id=? AND contact_id=?''', (recipient_id, cid))
                row['contact_id'] = cid
                ids.append(cid)

            receipt = dict(import_id=import_id, source=preview['source'], contact_ids=ids,
                           rows=rows, **_counts(rows))
            db.execute('''INSERT INTO import_events (import_id, kind, applied_at, receipt)
                          VALUES (?, 'import_applied', ?, ?)''',
                       (import_id, utc(self._clock()), json.dumps(receipt)))
            return receipt

    def select_contacts(self, actor, run_id, contact_ids):
        owner, campaign = _scope(actor)
        if not isinstance(run_id, str) or not run_id.strip():
            raise ValueError('run_id')
        if not isinstance(contact_ids, (list, tuple)):
            raise ValueError('contact_ids')
        results = []
        with self._db as db:
            begin_write(db)
            # Только подтверждённая схема; запоздалая квитанция не меняет более новую.
            policy = db.execute('''SELECT enterprise_required FROM import_previews
                JOIN import_events USING(import_id) WHERE owner_id=? AND campaign_id=?
                ORDER BY sequence DESC LIMIT 1''', (owner, campaign)).fetchone()
            for cid in contact_ids:
                scope = dict(owner_id=owner, campaign_id=campaign, contact_id=cid)
                card = contact(db, actor, scope)
                if card is None:
                    raise PermissionError('Нет доступа')
                plan = db.execute('SELECT run_id, job_id FROM active_plans WHERE contact_id=?',
                                  (cid,)).fetchone()
                if blocked(card):
                    results.append(dict(contact_id=cid, status='held', reason='blocked'))
                elif plan:
                    results.append(dict(contact_id=cid, status='already_active',
                                        message='Уже в работе', **plan))
                elif (policy is None or policy[0]) and not (card['enterprise'] or '').strip():
                    results.append(dict(contact_id=cid, status='held', message='Укажите предприятие'))
                else:
                    job = uuid4().hex
                    db.execute('INSERT INTO active_plans (contact_id, run_id, job_id) VALUES (?, ?, ?)',
                               (cid, run_id, job))
                    results.append(dict(contact_id=cid, status='selected', run_id=run_id, job_id=job))
        return results
