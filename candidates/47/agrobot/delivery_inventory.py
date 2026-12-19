"""Проверка границ поставки по синтетической описи."""

_REQUIRED = {'components', 'required_dependencies'}
_ALLOWED = _REQUIRED | {'excluded'}
_RULES = {
    'billing': 'R-140',
    'tariffs': 'R-141',
    'roi': 'R-142',
    'advanced_rbac': 'R-143',
    'multitenancy': 'R-144',
    '1c': 'R-145',
    'messengers': 'R-146',
    'industrial_qa_scoring': 'R-147',
    'visual_bpmn_editor': 'R-148',
    'duration_forecast': 'M-02',
    'autoscaling': 'M-02',
    'plugin_skill_library': 'M-02',
    'multiple_campaign_managers': 'M-02',
    'advanced_org_permissions': 'M-02',
}


def validate_inventory(manifest: dict) -> tuple[tuple[str, str, str], ...]:
    """Вернуть нарушения по источникам или вызвать ValueError при неверной описи."""
    if not isinstance(manifest, dict) or not _REQUIRED <= manifest.keys() <= _ALLOWED:
        raise ValueError('Некорректный набор ключей описи')

    findings = set()
    for source, identifiers in manifest.items():
        if not isinstance(identifiers, list):
            raise ValueError(f'{source}: ожидается список')
        for identifier in identifiers:
            if not isinstance(identifier, str):
                raise ValueError(f'{source}: идентификатор должен быть строкой')
            name = identifier.strip().casefold()
            if not name:
                raise ValueError(f'{source}: пустой идентификатор')
            if source != 'excluded' and name in _RULES:
                findings.add((_RULES[name], source, name))
    return tuple(sorted(findings))
