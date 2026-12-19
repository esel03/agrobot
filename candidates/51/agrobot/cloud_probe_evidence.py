"""Сверка меток одной пробы без доступа к запросу или сети."""

from collections.abc import Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class ProbeAssessment:
    status: str
    reasons: tuple[str, ...]


_TEXT = ('probe_id', 'mode', 'purpose', 'provider', 'filter_version', 'filter_result')
_FLAGS = ('export_allowed', 'synthetic_verified', 'stub', 'sent', 'response_checked')
_TRACE_KEYS = frozenset(_TEXT + _FLAGS)


def assess_cloud_probe(trace: Mapping[str, object], counter: Mapping[str, object]) -> ProbeAssessment:
    """Оценить согласованность свидетельств, а не доступность провайдера."""
    if not isinstance(trace, Mapping) or set(trace) != _TRACE_KEYS:
        return ProbeAssessment('INVALID', ('TRACE_SCHEMA',))
    if not isinstance(counter, Mapping) or set(counter) != {'probe_id', 'sends'}:
        return ProbeAssessment('INVALID', ('COUNTER_SCHEMA',))

    for key in _TEXT:
        value = trace[key]
        if type(value) is not str or not value.strip():
            return ProbeAssessment('INVALID', ('TRACE_TEXT',))
    if any(type(trace[key]) is not bool for key in _FLAGS):
        return ProbeAssessment('INVALID', ('TRACE_FLAG',))
    if type(counter['probe_id']) is not str or counter['probe_id'] != trace['probe_id']:
        return ProbeAssessment('INVALID', ('PROBE_MISMATCH',))
    sends = counter['sends']
    if type(sends) is not int or sends not in (0, 1):
        return ProbeAssessment('INVALID', ('SEND_COUNT',))
    if trace['sent'] != (sends == 1) or trace['response_checked'] != trace['sent']:
        return ProbeAssessment('INVALID', ('OUTCOME_MISMATCH',))

    mode = trace['mode']
    if mode not in ('LOCAL_ONLY', 'CLOUD_SYNTHETIC', 'CLOUD_FILTERED'):
        return ProbeAssessment('INVALID', ('MODE_INVALID',))
    if trace['purpose'] not in ('plan', 'check', 'clarify'):
        return ProbeAssessment('INVALID', ('PURPOSE_INVALID',))
    if trace['filter_result'] not in ('pass', 'deny', 'error', 'unknown'):
        return ProbeAssessment('INVALID', ('FILTER_RESULT_INVALID',))
    if mode == 'LOCAL_ONLY':
        if sends or not trace['stub']:
            return ProbeAssessment('INVALID', ('OFFLINE_MISMATCH',))
        return ProbeAssessment('OFFLINE', ())

    blocks = []
    if mode == 'CLOUD_FILTERED':
        blocks.append('SEPARATE_APPROVAL_MISSING')
    if not trace['export_allowed']:
        blocks.append('EXPORT_FORBIDDEN')
    if not trace['synthetic_verified']:
        blocks.append('INPUT_UNVERIFIED')
    if trace['filter_result'] != 'pass':
        blocks.append('FILTER_NOT_PASSED')
    if blocks:
        if sends:
            return ProbeAssessment('INVALID', ('FORBIDDEN_SEND',))
        return ProbeAssessment('BLOCKED', tuple(blocks))

    if trace['provider'] != 'DeepSeek' or trace['stub'] or sends != 1:
        return ProbeAssessment('INVALID', ('NETWORK_PROOF_INVALID',))
    return ProbeAssessment('SYNTHETIC', ())
