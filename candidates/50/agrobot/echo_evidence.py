"""Проверка свидетельств частного тракта Т, без проверки самого канала."""

from collections.abc import Mapping, Sequence


# Порядок правил задаёт порядок наблюдения и перечисления пропусков.
_RULES: dict[str, dict[str, bool | tuple[str, ...]]] = {
    'boundary': {
        'network': ('wifi', 'tailscale'),
        'public_sip': False, 'public_rtp': False, 'public_ari': False,
    },
    'registration': {
        'internal_pjsip': True, 'client': ('linphone',),
        'device': ('iphone',), 'external_operator': False,
    },
    'echo': {'foreground': True, 'sim': False},
    'media': {'ari': True, 'external_media': True, 'ws_rx': True, 'ws_tx': True},
    'phrase': {'prerecorded': True, 'models': False},
    'interrupt': {'output_stopped': True, 'input_continues': True, 'models': False},
    'models': {'vad': ('local',), 'stt': ('local',), 'llm': ('local',), 'tts': ('local',)},
}
_POSITION = {step: index for index, step in enumerate(_RULES)}


def _valid_fields(step: str, event: Mapping[str, object]) -> bool:
    for key, rule in _RULES[step].items():
        value = event.get(key)
        if isinstance(rule, bool):
            if value is not rule:
                return False
        elif type(value) is not str or value not in rule:
            return False
    return True


def validate_echo_evidence(
    run_id: str, events: Sequence[Mapping[str, object]]
) -> tuple[str, ...]:
    """Вернуть уникальные нарушения в порядке обнаружения, затем пропуски."""
    errors: dict[str, None] = {}
    seen: set[str] = set()
    furthest = -1
    if type(run_id) is not str or not run_id:
        errors['invalid_event'] = None
        events = ()

    for event in events:
        if not isinstance(event, Mapping):
            errors['invalid_event'] = None
            continue
        event_run = event.get('run_id')
        step = event.get('step')
        ok = event.get('ok')
        if (type(event_run) is not str or not event_run
                or type(step) is not str or type(ok) is not bool):
            errors['invalid_event'] = None
            continue
        if event_run != run_id:
            errors['mixed_run'] = None
            continue
        if step not in _RULES:
            errors['unknown_step'] = None
            continue

        # Порядок определяют первые появления. Повторы тоже проверяем по содержанию.
        if step in seen:
            errors[f'duplicate:{step}'] = None
        else:
            seen.add(step)
            position = _POSITION[step]
            if position < furthest:
                errors[f'order:{step}'] = None
            else:
                furthest = position
        if not ok:
            errors[f'failed:{step}'] = None
        if not _valid_fields(step, event):
            errors[f'invalid:{step}'] = None

    for step in _RULES:
        if step not in seen:
            errors[f'missing:{step}'] = None
    return tuple(errors)
