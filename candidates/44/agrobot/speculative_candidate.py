"""Приватный кандидат ADR-003 в пределах одного хода."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Hypothesis:
    meaning: str
    negated: bool
    numbers: tuple[str, ...]
    units: tuple[str, ...]
    address: str
    rights: tuple[str, ...]
    question: str
    generation: int


@dataclass(frozen=True)
class State:
    enabled: bool = False
    partial_supported: bool = False
    candidate: Hypothesis | None = None


def step(
    state: State,
    event: str,
    hypothesis: Hypothesis | None = None,
    *,
    stable: bool = False,
) -> tuple[State, str]:
    """eligible означает только совпадение с финалом, не разрешение действия."""
    if event not in ('partial', 'final', 'cancel', 'live'):
        raise ValueError(f'Неизвестное событие: {event!r}')
    if event in ('partial', 'final') and hypothesis is None:
        raise ValueError(f'Для {event} нужна гипотеза')

    allowed = state.enabled and state.partial_supported
    if state.candidate is None:
        if allowed and event == 'partial' and stable:
            return replace(state, candidate=hypothesis), 'created'
        return state, 'ignored'

    if not allowed or event in ('cancel', 'live') or state.candidate != hypothesis:
        return replace(state, candidate=None), 'discarded'
    if event == 'final':
        return replace(state, candidate=None), 'eligible'
    return state, 'retained'
