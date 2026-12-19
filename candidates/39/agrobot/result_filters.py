"""Отбор и проекция уже разрешённых результатов."""

from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import Literal


def _require_text(name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name}: ожидается непустая строка')


@dataclass(frozen=True)
class ResultRow:
    table_id: str
    row_id: str
    fields: dict[str, object]


@dataclass(frozen=True)
class ResultRecord:
    manager_id: str
    campaign_id: str
    run_id: str
    parent_id: str
    stage: str
    common: dict[str, object]
    details: dict[str, object]
    rows: tuple[ResultRow, ...]

    def __post_init__(self) -> None:
        for name in ('manager_id', 'campaign_id', 'run_id', 'parent_id', 'stage'):
            _require_text(name, getattr(self, name))


@dataclass(frozen=True)
class ResultSelection:
    state: Literal['no_results', 'empty', 'matched']
    mode: Literal['summary', 'campaign']
    records: tuple[dict[str, object], ...]


def _project(record: ResultRecord, include_details: bool) -> dict[str, object]:
    result: dict[str, object] = {
        'manager_id': record.manager_id,
        'campaign_id': record.campaign_id,
        'run_id': record.run_id,
        'parent_id': record.parent_id,
        'stage': record.stage,
        'common': record.common,
    }
    if include_details:
        result['details'] = record.details
        result['rows'] = record.rows
    return deepcopy(result)


def filter_results(
    records: Sequence[ResultRecord], *, manager_id: str | None = None,
    campaign_id: str | None = None, run_id: str | None = None,
) -> ResultSelection:
    """Сопоставлять ID без нормализации; только явная кампания открывает детали."""
    for name, value in (('manager_id', manager_id), ('campaign_id', campaign_id),
                        ('run_id', run_id)):
        if value is not None:
            _require_text(name, value)

    mode: Literal['summary', 'campaign'] = 'summary' if campaign_id is None else 'campaign'
    if not records:
        return ResultSelection('no_results', mode, ())

    selected = tuple(
        _project(record, include_details=mode == 'campaign')
        for record in records
        if (manager_id is None or record.manager_id == manager_id)
        and (campaign_id is None or record.campaign_id == campaign_id)
        and (run_id is None or record.run_id == run_id)
    )
    return ResultSelection('matched' if selected else 'empty', mode, selected)
