"""Редактируемая воронка Агро для agrobot.funnel.preview."""


def build_agro_funnel() -> dict:
    """Вернуть независимый документ с этапами Б1–Б5 и маршрутами отказов."""
    non_target = 'Б1. Нецелевой'
    no_stock = 'Б2. Целевой без товара'
    later = 'Б3. Будет продавать позже'
    evening = 'Б4. Перезвонить вечером'
    goods = 'Б5. Есть товар — узнаём цены'

    return {
        'stages': [non_target, no_stock, later, evening, goods],
        'positions_field': 'offers',
        'busy_rule_id': 'busy',
        # Подтверждение товара важнее занятости даже до заполнения позиций.
        'rules': [
            dict(rule_id='goods', when=dict(field='stock', op='eq', value='yes'), stage=goods),
            dict(rule_id='busy', when=dict(field='busy', op='eq', value=True), stage=evening),
            dict(rule_id='later', when=dict(field='stock', op='eq', value='later'), stage=later),
            dict(rule_id='no_stock', when=dict(field='stock', op='eq', value='no'), stage=no_stock),
        ],
        # Дату контакта определяет только согласованный слот, не дата уборки.
        'triggers': [
            dict(rule_id='defer', when=dict(field='stock', op='eq', value='later'),
                 next_action='schedule_date'),
        ],
        'refusal_routes': {
            'non_target': dict(rule_id='non_target', stage=non_target, scope='campaign'),
            'do_not_call': dict(rule_id='do_not_call', stage=None, scope='owner'),
        },
    }
