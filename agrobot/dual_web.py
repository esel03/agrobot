"""Owner-only access to the second circuit. No provider credential is served or accepted."""
from contextlib import closing
import json
from time import time
from .api_campaigns import Conflict
from .dual import TIMEOUT, _access
from .storage import begin_write


def install_dual(app, service, dual):
    base = '/api/campaigns/{cid}/dual'

    def owner(cid):
        if getattr(app.state, 'public_demo', False) or service.owner != dual.owner:
            raise PermissionError
        service.campaign(cid)

    @app.get(base)
    def overview(cid: str):
        owner(cid)
        operations = {}
        with closing(dual.connect()) as db:
            db.execute('BEGIN')
            for name in TIMEOUT:
                scope = '' if name == 'profile_draft' else cid
                current = dual.options(name, scope, db=db)
                allowed = _access(dual._config, dual.owner, name, scope) if current['available'] else None
                operations[name] = dict(current, permitted=allowed['fields'] if allowed else [])
            reports = []
            for row in db.execute('''SELECT attempt,decision,report FROM dual_outcomes
                                     WHERE owner=? AND campaign=? ORDER BY rowid DESC LIMIT 50''', (dual.owner,cid)):
                annotations = [dict(a) for a in db.execute('''SELECT version,author,field,item,reason,disposition
                    FROM dual_annotations WHERE owner=? AND decision=? ORDER BY version''', (dual.owner,row['decision']))]
                reports.append(dict(row, report=json.loads(row['report']), annotations=annotations))
            audit = [dict(row, usage=json.loads(row['usage'])) for row in db.execute(
                '''SELECT purpose,stamp,state,sent,duration_ms,usage FROM dual_audit WHERE owner=?
                   AND (campaign=? OR (campaign='' AND purpose='profile_draft')) ORDER BY id DESC LIMIT 60''',
                (dual.owner, cid))]
        return dict(operations=operations, reports=reports, audit=audit)

    @app.post(base)
    def access(cid: str, body: dict):
        owner(cid)
        if set(body) != {'operation','revision','enabled','fields'} or type(body['operation']) is not str:
            raise ValueError('Неверные параметры доступа')
        name = body['operation']
        if name not in TIMEOUT:
            raise ValueError('Назначение закрыто')
        dual.restrict(name, '' if name == 'profile_draft' else cid, revision=body['revision'],
                      enabled=body['enabled'], fields=body['fields'])
        return overview(cid)

    @app.post(base+'/decisions/{decision}')
    def annotate(cid: str, decision: str, body: dict):
        owner(cid)
        if (set(body) != {'version','field','item','reason','disposition'}
                or type(body['version']) is not int or type(body['field']) is not str
                or not isinstance(body['item'], (str, type(None)))
                or type(body['reason']) is not str or not 1 <= len(body['reason'].strip()) <= 500
                or body['disposition'] not in ('keep','review','accept')):
            raise ValueError('Укажите поле и основание проверки')
        with closing(dual.connect()) as db, db:
            begin_write(db)
            row = db.execute('SELECT report FROM dual_outcomes WHERE owner=? AND campaign=? AND decision=?',
                             (dual.owner, cid, decision)).fetchone()
            if not row:
                raise PermissionError
            report = json.loads(row[0])
            if not any((f.get('field'), f.get('item_id')) == (body['field'], body['item'])
                       for group in ('changes','missing','review') for f in report.get(group, ())):
                raise ValueError('Нет такого поля в результате')
            version = db.execute('SELECT coalesce(max(version),0) FROM dual_annotations WHERE owner=? AND decision=?',
                                 (dual.owner, decision)).fetchone()[0]
            if version != body['version']:
                raise Conflict('version: уже есть более новая отметка')
            db.execute('INSERT INTO dual_annotations VALUES(?,?,?,?,?,?,?,?,?)',
                       (dual.owner, decision, version+1, service.owner, body['reason'].strip(),
                        body['field'], body['item'], body['disposition'], time()))
        return overview(cid)
