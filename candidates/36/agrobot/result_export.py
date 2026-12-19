"""In-memory export of an already authorized campaign snapshot."""

import csv
import io
import json


_CARD_IDS = ('manager_id', 'campaign_id', 'run_id', 'contact_id')
_ITEM_IDS = _CARD_IDS + ('table_key', 'item_id')
_PARTS = ('value', 'status', 'unit', 'source')


def _identifier(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'Expected a nonempty {name}')
    return value


def _fields(record):
    fields = record.get('fields')
    if not isinstance(fields, dict):
        raise ValueError('Expected a fields object')
    for key, field in fields.items():
        _identifier(key, 'field key')
        if not isinstance(field, dict) or not all(part in field for part in _PARTS):
            raise ValueError('Expected value, status, unit and source in each field')
    return fields


def _collect_rows(snapshot, campaign_id):
    _identifier(campaign_id, 'campaign_id')
    if not isinstance(snapshot, dict) or snapshot.get('campaign_id') != campaign_id:
        raise ValueError('Snapshot campaign mismatch')
    if 'snapshot_version' not in snapshot or not isinstance(snapshot.get('cards'), list):
        raise ValueError('Expected snapshot_version and a cards array')

    contacts = []
    tables = {}
    for card in snapshot['cards']:
        if not isinstance(card, dict) or card.get('campaign_id') != campaign_id:
            raise ValueError('Invalid card or campaign mismatch')
        ids = tuple(_identifier(card.get(key), key) for key in _CARD_IDS)
        contacts.append((ids, _fields(card)))
        if not isinstance(card.get('tables'), dict):
            raise ValueError('Expected a tables object')
        for key, items in card['tables'].items():
            _identifier(key, 'table key')
            if not isinstance(items, list):
                raise ValueError('Expected an array of table items')
            rows = tables.setdefault(key, [])
            seen = set()
            for item in items:
                if not isinstance(item, dict):
                    raise ValueError('Expected an item object')
                item_id = _identifier(item.get('item_id'), 'item_id')
                if item_id in seen:
                    raise ValueError('Duplicate item_id in card table')
                seen.add(item_id)
                rows.append((ids + (key, item_id), _fields(item)))
    return contacts, tables


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def _csv(id_columns, rows):
    keys = sorted({key for _, fields in rows for key in fields})
    columns = [(key, part) for key in keys for part in _PARTS]
    output = io.StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow([*id_columns, *(f'{key}.{part}' for key, part in columns)])
    for ids, fields in rows:
        cells = [_json(fields[key][part]) if key in fields else '' for key, part in columns]
        writer.writerow([*ids, *cells])
    return output.getvalue()


def export_snapshot(snapshot: dict, *, campaign_id: str) -> tuple[str, dict[str, str]]:
    """Check campaign consistency, not permissions. Field cells are JSON literals."""
    contacts, tables = _collect_rows(snapshot, campaign_id)
    try:
        # Validate numbers in the entire snapshot, including opaque provenance.
        text = _json(snapshot)
    except (TypeError, RecursionError) as exc:
        raise ValueError('Expected a JSON-compatible snapshot') from exc

    files = {'contacts.csv': _csv(_CARD_IDS, contacts)}
    for key in sorted(tables):
        name = f'table-{key.encode("utf-8").hex()}.csv'
        files[name] = _csv(_ITEM_IDS, tables[key])
    return text, files
