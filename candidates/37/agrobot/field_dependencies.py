"""Прямые зависимости правил и инструментов от полей схемы."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal


def _validate_id(name: str, value: str) -> None:
    if not isinstance(value, str):
        raise TypeError(f'{name} должен быть строкой')
    if not value.strip():
        raise ValueError(f'{name} не может быть пустым или пробельным')


@dataclass(frozen=True)
class FieldRef:
    """Адрес поля в кампании; table_id=None обозначает карточку."""

    campaign_id: str
    table_id: str | None
    field_key: str

    def __post_init__(self) -> None:
        _validate_id('campaign_id', self.campaign_id)
        if self.table_id is not None:
            _validate_id('table_id', self.table_id)
        _validate_id('field_key', self.field_key)


@dataclass(frozen=True)
class Dependency:
    kind: Literal['rule', 'tool']
    object_id: str
    field: FieldRef

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str):
            raise TypeError('kind должен быть строкой')
        if self.kind not in ('rule', 'tool'):
            raise ValueError('Допустимые значения kind: rule, tool')
        _validate_id('object_id', self.object_id)
        if not isinstance(self.field, FieldRef):
            raise TypeError('field должен быть объектом FieldRef')


def affected_by_deletion(
    target: FieldRef, dependencies: Iterable[Dependency],
) -> tuple[tuple[str, str], ...]:
    """Вернуть уникальные пары (вид, ID) для точных ссылок на поле."""
    if not isinstance(target, FieldRef):
        raise TypeError('target должен быть объектом FieldRef')

    affected = set()
    for dependency in dependencies:
        if not isinstance(dependency, Dependency):
            raise TypeError('Ожидается элемент типа Dependency')
        field = dependency.field
        if (
            field.campaign_id == target.campaign_id
            and field.table_id == target.table_id
            and field.field_key == target.field_key
        ):
            affected.add((dependency.kind, dependency.object_id))
    return tuple(sorted(affected))
