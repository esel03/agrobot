"""Vary only the audio copy inside PriceDesk.voice, between its two live checks."""
from threading import Event

from agrobot.api_campaigns import Conflict


def price_readback(answer, data, repeat=0):
    """Use only the current grant and request. Never accept caller-supplied copy.

    PriceDesk.voice checks the approved publication/catalogue immediately before
    this function and again after synthesis. It also checks the session and request.
    Keep the stored answer and its evidence untouched, including on repeated reads.
    """
    if type(repeat) is not int or repeat < 0:
        raise ValueError('repeat: нужен неотрицательный номер повтора')
    if not repeat:
        return answer['text']

    # Imported lazily because api_studio_prices imports this overlay at startup.
    from agrobot.api_studio_prices import _COLUMNS, _speech

    def reject():
        raise Conflict('price_approval: повторите проверку источника цены')

    refs = answer.get('references')
    if not isinstance(refs, list) or not 1 <= len(refs) <= 3:
        reject()
    rows = {row['crop']: row for row in data['rows']}
    if len(rows) != len(data['rows']):
        reject()
    matched = []
    for ref in refs:
        row = rows.pop(ref.get('crop'), None)  # Reject duplicates, preserve request order.
        if (row is None or ref.get('scope') != 'campaign' or ref.get('commercial') is not True
                or ref.get('document_id') != data['source_id'] or ref.get('owner_id') != data['campaign_id']
                or ref.get('version') != data['knowledge_version']
                or any(ref.get(k) != row[k] for k in _COLUMNS | {'locator'})):
            reject()
        matched.append(row)
    canonical = _speech(matched, Event())
    if not canonical or canonical != answer.get('text'):
        reject()

    # Copy the period, each price, currency, unit, VAT and basis verbatim.
    # Fall back to the verified original if the native sentence format evolves.
    opening, sep, body = canonical.partition('. ')
    lines = body.split('. ')
    if not sep or not opening.startswith('Справочные цены на ') or len(lines) != len(matched):
        return canonical
    spoken = []
    for row, line in zip(matched, lines, strict=True):
        name, dash, facts = line.partition(' — ')
        if not dash or name != row['resource'].capitalize() or not facts:
            return canonical
        amount, unit, conditions = facts.partition(' за тонну, ')
        if not unit or not amount.startswith(row['price']+' '):
            reject()
        # Separate the amount from the preceding words, especially «стоит»,
        # which may sound like «сто» before a two-digit price in narrowband.
        spoken.append(f'{name}. Цена за тонну — {amount}, {conditions}')
    varied = '. '.join(spoken)
    period = opening.removeprefix('Справочные цены на ')
    if repeat % 2:
        head, preferred = 'По прайсу на ' + period, varied
    else:
        head, preferred = 'На ' + period + ' цены такие', body
    for intro, detail in ((head, preferred), (head, body), (opening, varied)):
        text = intro + sep + detail
        if len(text) <= 300:
            return text
    return canonical
