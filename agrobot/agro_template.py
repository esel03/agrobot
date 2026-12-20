"""Стартовые блоки «Агро-закупок». Профиль, права и версия задаются при публикации."""

from .agro_funnel_template import build_agro_funnel
from .lot_fields import agro_schema


# Локальные пары для выбора в профиле. У кампании ровно одна линия и один DID.
LOCAL_LINES = (('local-1', '+12025550101'), ('local-2', '+12025550102'))


def _schema() -> dict:
    offers, = agro_schema()['fields']
    offers['label'] = 'Партии по культурам'
    labels = dict(product='культуру', volume='объём партии', price='цену за единицу',
                  vat='условия НДС', quality='качество и сорт', shipment='условия отгрузки')
    for field in offers['fields']:
        field['label'] = labels[field['key']]
        if field['key'] == 'volume':
            field['unit'] = 'т'
        elif field['key'] == 'price':
            field['unit'] = '₽/т'
    return {'fields': [
        dict(key='enterprise', label='Предприятие', type='string', required_before_call=True),
        dict(key='contact', label='Контактное лицо', type='string'),
        dict(key='phone', label='Телефон', type='string'),
        dict(key='timezone', label='Часовой пояс контакта', type='string'),
        dict(key='stock', label='наличие продукции для продажи', type='enum',
             options=['есть', 'нет', 'позже'], ask_in_call=True, required_for_completion=True),
        dict(key='busy_reported', label='ЛПР сообщил о занятости', type='boolean'),
        dict(key='harvest_date', label='Срок уборки (не перезвон)', type='string'),
        dict(key='contact_at', label='Согласованное время следующего контакта', type='datetime'),
        offers,
    ]}


def _dialogue() -> dict:
    return dict(
        role='Агро-закупки: менеджер по закупкам сельхозпродукции',
        subject='Зерно',
        goal='Уточнить условия закупки',
        script=('Представьтесь. Уточните предприятие и кто отвечает за продажи. '
                'Вы производите или продаёте сельхозпродукцию? Что есть в продаже сейчас? '
                'Если ничего нет, планируете ли продавать позже?'),
        branches={
            'Б1': 'Нецелевой. Только если не производят и не продают: отказ non_target в этой кампании.',
            'Б2': 'Целевой без товара. Продукции нет и срок продажи не назван: завершить без партий.',
            'Б3': ('Будет продавать позже. Запишите срок уборки отдельно. Когда именно перезвонить? '
                   'Уточните год, день, время и зону. Повторите их и получите согласие.'),
            'Б4': ('Перезвонить вечером. Занятость не означает просьбу о звонке. Предложите допустимый '
                   'час. После каждой поправки повторите дату, время и зону, дождитесь согласия. '
                   'Без него — срочно менеджеру. Если товар подтверждён, сохраните Б5.'),
            'Б5': ('Есть товар — узнаём цены. На каждую партию отдельная строка. Уточните культуру, '
                   'объём, цену, валюту, единицы, НДС, качество и отгрузку. Назовите партию, '
                   'повторите цифры с единицами и НДС, подтвердите. При поправке сверьте заново. '
                   'Неясное оставьте неизвестным. После двух неудачных уточнений поля — менеджеру.'),
        },
        objections={
            'Не звоните': 'Остановить разговор. Запрет do_not_call у владельца, даже после согласия.',
            'Не сейчас': 'Уточнить намерение, не продолжать продажу и не назначать звонок без согласия.',
            'В августе': 'В каком году, в какой день, во сколько и по какому часовому поясу перезвонить?',
            'Какая у вас цена?': 'Сверить культуру и период с прайсом кампании. Без источника не называть цену.',
        },
        knowledge_base=('Культуры и цены — только из опубликованного справочника кампании. '
                        'Справочная цена не заменяет предложение хозяйства. '
                        'Самовывоз и доставка — разные условия отгрузки.'),
        source_id='prices',
        mode='LOCAL_ONLY',
        individual_required=False,
    )


def build_agro_blocks() -> dict:
    """Каждый вызов создаёт новый черновик без профиля и сетевых подключений."""
    line_id, did = LOCAL_LINES[0]
    return dict(
        dialogue=_dialogue(),
        schema=_schema(),
        funnel=build_agro_funnel(),
        # Только требуемый навык, без исполнимого инструмента REST/Webhook.
        actions=dict(tools=[dict(skill='prices')]),
        delivery=dict(line_id=line_id, did=did, timezone='Europe/Moscow',
                      days=[1, 2, 3, 4, 5, 6, 7], window_start='09:00', window_end='19:00',
                      evening_start='18:00', busy_policy='require_confirmation',
                      busy_minutes=15, no_answer_minutes=30, attempt_limit=3, weight=1, limit=1),
    )
