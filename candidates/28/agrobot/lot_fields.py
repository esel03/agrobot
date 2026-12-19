"""Проверка снимка партий и адресная коррекция без изменения входов."""

from copy import deepcopy
from math import isfinite


_FIELDS = ('product', 'volume', 'price', 'vat', 'quality', 'shipment')
_DETAILS = {'volume': ('unit',), 'price': ('unit', 'currency')}


def _require_text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name}: нужна непустая строка')


def _validate_state(field, state):
    if not isinstance(state, dict) or 'history' in state:
        raise ValueError(f'{field}: ожидается состояние без истории')
    if not {'value', 'status', 'source'} <= state.keys():
        raise ValueError(f'{field}: неполное состояние')

    status = state['status']
    value = state['value']
    for key in _DETAILS.get(field, ()):
        if status == 'confirmed' or key in state:
            _require_text(state.get(key), key)

    if status == 'unknown':
        if value is not None or state['source'] is not None:
            raise ValueError(f'{field}: у неизвестного значения нет значения и источника')
        _require_text(state.get('reason'), 'reason')
        return
    if status != 'confirmed':
        raise ValueError(f'{field}: недопустимый статус')
    _require_text(state['source'], 'source')

    if field in _DETAILS:
        if type(value) is not int and not (isinstance(value, float) and isfinite(value)):
            raise ValueError(f'{field}: нужно конечное число')
    elif field == 'vat':
        if value not in ('включён', 'без НДС'):
            raise ValueError('Недопустимое значение НДС')
    else:
        _require_text(value, field)


def validate_lots(tables: dict) -> None:
    """Проверить все таблицы, включая предыдущие состояния каждого поля."""
    if not isinstance(tables, dict):
        raise ValueError('Ожидается словарь таблиц')
    for table_key, rows in tables.items():
        _require_text(table_key, 'table_key')
        if not isinstance(rows, list):
            raise ValueError('Ожидается список партий')
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                raise ValueError('Партия должна быть словарём')
            item_id = row.get('item_id')
            _require_text(item_id, 'item_id')
            if item_id in seen:
                raise ValueError('Повтор item_id внутри таблицы')
            seen.add(item_id)
            for field in _FIELDS:
                current = row.get(field)
                if not isinstance(current, dict) or not isinstance(current.get('history'), list):
                    raise ValueError(f'{field}: нужно поле со списком истории')
                state = current.copy()
                history = state.pop('history')
                _validate_state(field, state)
                for previous in history:
                    _validate_state(field, previous)


def correct_lot_field(tables: dict, *, table_key: str, item_id: str,
                      field: str, replacement: dict) -> dict:
    """Вернуть независимый снимок с изменением только по точному адресу."""
    validate_lots(tables)
    _require_text(table_key, 'table_key')
    _require_text(item_id, 'item_id')
    if field not in _FIELDS:
        raise ValueError('Недопустимое поле партии')
    _validate_state(field, replacement)

    rows = tables.get(table_key, [])
    for index, row in enumerate(rows):
        if row['item_id'] == item_id:
            break
    else:
        raise ValueError('Партия по указанному адресу не найдена')

    # Отделяем путь к полю: две таблицы могут ссылаться на один список.
    old = row[field].copy()
    history = old.pop('history')
    if old != replacement:
        history = [*history, old]
    updated = rows.copy()
    updated[index] = {**row, field: {**replacement, 'history': history}}
    result = deepcopy({**tables, table_key: updated})
    validate_lots(result)
    return result
