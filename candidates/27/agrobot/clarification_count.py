"""Подсчёт завершённых неудачных переспросов по полю позиции."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class ClarificationEvent:
    question_id: str
    position: str
    field: str
    kind: Literal["initial", "retry"]
    outcome: Literal["failed", "answered", "interrupted", "pending"]


@dataclass(frozen=True)
class ClarificationCount:
    count: int
    threshold_reached: bool


def count_clarifications(
    events: Iterable[ClarificationEvent], *, position: str, field: str
) -> ClarificationCount:
    failed_ids = {
        event.question_id
        for event in events
        if event.position == position
        and event.field == field
        and event.kind == "retry"
        and event.outcome == "failed"
    }
    count = len(failed_ids)
    return ClarificationCount(count=count, threshold_reached=count >= 2)
