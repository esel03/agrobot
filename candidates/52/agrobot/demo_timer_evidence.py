"""Independent comparison of screen 2 and the synthetic E21 event log."""

import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo


# Minutes, scheduled check and lower dial bound in Moscow time.
_E21 = {
    'standard': ((3, 15, 60), time(12, 15), time(13, 5)),
    'changed': ((5, 7, 30), time(12, 7), time(12, 35)),
}
_MOSCOW = ZoneInfo('Europe/Moscow')
_ID = ('job_id', 'conflict_id', 'plan_version', 'settings_version')
_ORDER = ('conflict', 'ban', 'cancelled', 'checked', 'dial')
_TIMESTAMP = re.compile(
    r'(?:\d{4}-\d{2}-\d{2}|\d{8}|\d{4}-W\d{2}-\d|\d{4}W\d{3})[T ]'
    r'(?:\d{2}:\d{2}(?::\d{2}(?:[.,](\d+))?)?|\d{4}(?:\d{2}(?:[.,](\d+))?)?)'
    r'(?:Z|[+-]\d{2}(?::?[0-5]\d)?)', re.ASCII,
)


def _moment(value, local):
    match = _TIMESTAMP.fullmatch(value) if isinstance(value, str) else None
    if not match:
        raise ValueError
    stamp = datetime.fromisoformat(value)
    moscow = stamp.astimezone(_MOSCOW)
    if stamp.utcoffset() != (moscow.utcoffset() if local else timedelta(0)):
        raise ValueError
    # datetime truncates after six digits. Canonical decimal tails sort exactly.
    fraction = (match[1] or match[2] or '').rstrip('0')
    return moscow.date(), moscow.time().replace(microsecond=0), fraction


def _present(value):
    return isinstance(value, str) and bool(value.strip())


def _identity(row):
    values = tuple(row.get(key) for key in _ID)
    if not all(_present(v) or type(v) is int for v in values):
        return None
    return values


def compare_timer_evidence(scenario: str, screen: dict, events: list[dict]) -> tuple[str, ...]:
    """Return sorted discrepancies without modifying either witness."""
    if (scenario not in ('standard', 'changed', 'banned')
            or not isinstance(screen, dict) or not isinstance(events, list)):
        return ('invalid_input',)

    errors = set()
    banned = scenario == 'banned'
    minutes, due, bound = _E21['standard' if banned else scenario]
    identity = _identity(screen)
    if identity is None or screen.get('zone') != 'Europe/Moscow':
        errors.add('invalid_input')

    selected = []
    seen = set()
    for event in events:
        if not isinstance(event, dict):
            errors.add('invalid_input')
            continue
        job = event.get('job_id')
        if not (_present(job) or type(job) is int):
            errors.add('invalid_input')
            continue
        if job != screen.get('job_id'):
            continue
        key = _identity(event)
        kind = event.get('kind')
        if key is None or kind not in _ORDER:
            errors.add('invalid_input')
            continue
        if key != identity:
            errors.add('identity')
            continue
        if kind in seen:
            errors.add('duplicate')
        if selected and _ORDER.index(kind) < _ORDER.index(selected[-1]['kind']):
            errors.add('order')
        seen.add(kind)
        selected.append(event)

    if 'conflict' not in seen:
        errors.add('invalid_input')
    if not banned and ('checked' not in seen or not _present(screen.get('checked_at'))):
        errors.add('check')
    if banned:
        if not {'ban', 'cancelled'} <= seen or seen.intersection(('checked', 'dial')):
            errors.add('cancellation')
        for field in ('checked_at', 'dial_not_before', 'reason', 'limiter'):
            if field not in screen:
                errors.add('invalid_input')
            elif screen[field] is not None:
                errors.add('cancellation')
    elif seen.intersection(('ban', 'cancelled')):
        errors.add('cancellation')

    for field, expected in (('job_active', not banned), ('timer_active', False)):
        if type(screen.get(field)) is not bool:
            errors.add('invalid_input')
        if screen.get(field) is not expected:
            errors.add('cancellation' if banned else 'decision')

    dates = set()

    def read_time(row, field, expected=None, code=None, *, local):
        try:
            moment = _moment(row.get(field), local)
        except (ValueError, OverflowError):
            errors.add('invalid_input')
            return None
        dates.add(moment[0])
        if expected is not None and moment[1:] != (expected, ''):
            errors.add(code)
        return moment

    def check_settings(row):
        values = row.get('minutes')
        if (not isinstance(values, (list, tuple)) or len(values) != 3
                or not all(type(v) is int for v in values)):
            errors.add('invalid_input')
        elif tuple(values) != minutes:
            errors.add('settings')

    def check_decision(row, *, local):
        read_time(row, 'dial_not_before', bound, 'boundary', local=local)
        for field, expected in (('reason', 'wait'), ('limiter', 'cross_campaign')):
            if not _present(row.get(field)):
                errors.add('invalid_input')
            elif row[field] != expected:
                errors.add('decision')

    check_settings(screen)
    read_time(screen, 'next_check_at', due, 'deadline', local=True)
    if not banned:
        read_time(screen, 'checked_at', due, 'check', local=True)
        check_decision(screen, local=True)

    previous = None
    for event in selected:
        kind = event['kind']
        if kind == 'conflict':
            at = read_time(event, 'at', time(12), 'deadline', local=False)
            check_settings(event)
            read_time(event, 'next_check_at', due, 'deadline', local=False)
        elif kind == 'checked':
            at = read_time(event, 'at', due, 'check', local=False)
            read_time(event, 'next_check_at', due, 'deadline', local=False)
            check_decision(event, local=False)
        elif kind in ('ban', 'cancelled'):
            at = read_time(event, 'at', time(12, 6), 'cancellation', local=False)
        else:
            at = read_time(event, 'at', local=False)
            if at and at[1:] < (bound, ''):
                errors.add('early_dial')
        if at:
            if previous and at < previous:
                errors.add('order')
            previous = at

    if len(dates) > 1:
        errors.add('invalid_input')
    return tuple(sorted(errors))
