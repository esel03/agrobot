"""Сравнение пакетов attempt_finished без изменения принятого среза."""

from enum import StrEnum
from math import isfinite


class FinishIdentity(StrEnum):
    DUPLICATE = 'DUPLICATE'
    CHANGED_INPUT = 'CHANGED_INPUT'
    SECOND_EVENT_ID = 'SECOND_EVENT_ID'
    DIFFERENT_ATTEMPT = 'DIFFERENT_ATTEMPT'


def _validate_json(root: dict) -> None:
    # Только предки текущего узла образуют цикл; общие поддеревья допустимы.
    ancestors = set()
    stack = [(root, False)]
    while stack:
        value, leaving = stack.pop()
        if leaving:
            ancestors.remove(id(value))
            continue
        kind = type(value)
        if value is None or kind in (str, bool, int):
            continue
        if kind is float and isfinite(value):
            continue
        if kind is dict:
            if any(type(key) is not str for key in value):
                raise ValueError('JSON object keys must be strings')
            children = value.values()
        elif kind is list:
            children = value
        else:
            raise ValueError('Invalid JSON value')
        if id(value) in ancestors:
            raise ValueError('Circular JSON container')
        ancestors.add(id(value))
        stack.append((value, True))
        stack.extend((child, False) for child in children)


def _validate_packet(packet: dict) -> None:
    if type(packet) is not dict:
        raise ValueError('Expected a packet object')
    if packet.keys() - {'attempt_id', 'event_id', 'payload', 'transport'}:
        raise ValueError('Unknown packet field')
    for key in ('attempt_id', 'event_id'):
        if type(packet.get(key)) is not str or not packet[key]:
            raise ValueError(f'Expected a non-empty string for {key}')
    if type(packet.get('payload')) is not dict:
        raise ValueError('Expected a payload object')
    if 'transport' in packet and type(packet['transport']) is not dict:
        raise ValueError('Expected a transport object')
    _validate_json(packet)


def _same_payload(left: dict, right: dict) -> bool:
    pairs = [(left, right)]
    while pairs:
        a, b = pairs.pop()
        if type(a) is not type(b):
            return False
        if type(a) is dict:
            if a.keys() != b.keys():
                return False
            pairs.extend((a[key], b[key]) for key in a)
        elif type(a) is list:
            if len(a) != len(b):
                return False
            pairs.extend(zip(a, b))
        elif a != b:
            return False
    return True


def compare_finish(accepted: dict, incoming: dict) -> FinishIdentity:
    """Проверить оба пакета целиком, не учитывая метки доставки в идентичности."""
    _validate_packet(accepted)
    _validate_packet(incoming)
    if accepted['attempt_id'] != incoming['attempt_id']:
        return FinishIdentity.DIFFERENT_ATTEMPT
    if accepted['event_id'] != incoming['event_id']:
        return FinishIdentity.SECOND_EVENT_ID
    if not _same_payload(accepted['payload'], incoming['payload']):
        return FinishIdentity.CHANGED_INPUT
    return FinishIdentity.DUPLICATE
