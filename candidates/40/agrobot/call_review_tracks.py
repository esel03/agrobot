"""Независимые дорожки журнала из разрешённого снимка звонков."""

from copy import deepcopy
from operator import itemgetter


_COMMON = ("attempt_id", "call_id", "kind", "id", "at_ms", "turn_id")
_FIELDS = {
    "recording": _COMMON + ("ref", "direction"),
    "utterance": _COMMON + ("text", "speaker"),
    "marker": _COMMON + ("label",),
}


def _track(attempt: dict, materials: list[dict]) -> dict:
    key = attempt["attempt_id"]
    call_id = attempt["call_id"]
    track = {
        "attempt_id": key, "call_id": call_id, "reason": attempt["reason"],
        "status": "no_answer", "recordings": None, "utterances": None, "markers": [],
    }
    if not attempt["answered"]:
        return track

    status = attempt["recording_state"]
    groups = {kind: [] for kind in _FIELDS}
    for item in materials:
        if item["attempt_id"] != key or item["call_id"] != call_id:
            continue
        kind = item["kind"]
        if kind == "recording" and status != "ready":
            continue
        groups[kind].append({name: deepcopy(item[name]) for name in _FIELDS[kind] if name in item})

    for group in groups.values():
        group.sort(key=itemgetter("at_ms"))
    if status == "ready" and not groups["recording"]:
        status = "unavailable"
    track.update(status=status, recordings=groups["recording"],
                 utterances=groups["utterance"], markers=groups["marker"])
    return track


def select_tracks(attempts: list[dict], materials: list[dict],
                  selected: tuple[str, ...]) -> tuple[dict, ...]:
    """Проверить весь каталог до сборки дорожек в порядке выбора."""
    catalog = {}
    for row in attempts:
        key = row.get("attempt_id")
        if not isinstance(key, str) or not key.strip() or key in catalog:
            raise ValueError("Требуется уникальный идентификатор попытки")
        if not {"answered", "call_id", "reason", "recording_state"} <= row.keys():
            raise ValueError("Неполные данные попытки")
        call_id = row["call_id"]
        reason = row["reason"]
        if row["answered"] is True:
            if not isinstance(call_id, str) or not call_id.strip():
                raise ValueError("Для разговора нужна сессия")
            if reason is not None and not isinstance(reason, str):
                raise ValueError("Некорректная причина")
        elif row["answered"] is False:
            if call_id is not None or not isinstance(reason, str) or not reason.strip():
                raise ValueError("Недозвон требует причины и отсутствия сессии")
        else:
            raise ValueError("answered должен быть логическим значением")
        if row["recording_state"] not in ("ready", "pending", "unavailable"):
            raise ValueError("Неизвестное состояние записи")
        catalog[key] = row

    if not isinstance(selected, tuple) or len(selected) > 2 or (catalog and not selected):
        raise ValueError("Для непустой истории выберите одну или две попытки")
    if any(not isinstance(key, str) or key not in catalog for key in selected):
        raise ValueError("Неизвестная попытка")
    if len(set(selected)) != len(selected):
        raise ValueError("Повтор выбора попытки")
    return tuple(_track(catalog[key], materials) for key in selected)
