"""Synthetic two-field telephone rehearsal, for a disposable /bench52 instance only."""
import audioop
from contextlib import closing
import io
import json
from pathlib import Path
import re
from time import monotonic_ns
from uuid import uuid4
import wave

from agrobot.api_studio import _spoken_key
from agrobot.phone_api import narrow
from agrobot.phone_dialogue import PhoneDialogue, _PRIVATE


FIRST = 'Какой город вас интересует?'
SECOND = 'Вам удобнее утром или вечером?'
UTTERANCES = {
    'intro': 'Здравствуйте. Меня зовут Анна.',
    'unclear': 'Казань.',
    'proposal': 'Омск.',
    'rephrase': 'Повторите, пожалуйста.',
    'reject': 'Нет.',
    'correction': 'Самара.',
    'confirm': 'Подтверждаю.',
    'slot': 'Вечер.',
    'refuse': 'Больше мне не звоните.',
}
SCENARIOS = {
    'complete': ('greeting', 'intro', 'unclear', 'proposal', 'rephrase', 'reject', 'correction', 'confirm', 'slot'),
    'refuse': ('greeting', 'intro', 'proposal', 'refuse'),
}


def _emit(**data):
    print('BENCH_52 ' + json.dumps(dict(suite='card', **data), ensure_ascii=False,
                                   separators=(',', ':')), flush=True)


def _safe(text):
    if (isinstance(text, str) and not _PRIVATE.search(text)
            and re.fullmatch(r'[а-яёА-ЯЁ ,.?«»!—–:-]{1,260}', text)):
        return text
    return ''


def _duration(data):
    with wave.open(io.BytesIO(data), 'rb') as sound:
        if (sound.getsampwidth(), sound.getnchannels(), sound.getframerate()) != (2, 1, 8000):
            raise ValueError
        pcm = sound.readframes(sound.getnframes())
        if not pcm or audioop.rms(pcm, 2) < 10:
            raise ValueError
        return round(len(pcm) / 16)


def _campaign(service):
    manager = service.create_manager('Илья', 'blank')
    profile = manager['profile']
    profile['identity']['organization'] = 'Агро'
    manager = service.edit_manager(manager['id'], manager['version'], profile)
    c = service.create_campaign(manager['id'], 'Выбор города и времени', 'blank')
    blocks = c['blocks']
    blocks['dialogue'].update(goal='Уточнить город и удобное время.', collect=True)
    blocks['schema']['fields'] = [
        dict(key='city', label='Город', type='enum', options=['Казань', 'Самара', 'Омск'],
             question=FIRST, ask_in_call=True, required_for_completion=True,
             confirmation='spoken', readback='Город — {value}, верно?'),
        dict(key='slot', label='Время', type='enum', options=['Утро', 'Вечер'],
             question=SECOND, ask_in_call=True, required_for_completion=True, confirmation='none'),
    ]
    edited = service.edit_campaign(c['id'], c['version'], c['name'], blocks)
    preview = service.preview(c['id'], edited['version'], edited['manager_version'])
    return service.publish(c['id'], preview['token'], uuid4().hex)


def _check(case, call, reply, done):
    state = call._card or {}
    card = state.get('card', {})
    pending = state.get('pending') or {}
    items = state.get('history', [])
    city, slot = card.get('city'), card.get('slot')
    proposed = pending.get('value')
    heard = _safe(call._last_input)
    issues = []

    def require(condition, label):
        if not condition:
            issues.append(label)

    require(bool(reply), 'missing_reply')
    require(case == 'greeting' or bool(heard), 'missing_input')
    require(done == (case in ('slot', 'refuse')), 'unexpected_call_state')
    require(not state.get('sources') and not state.get('selected'), 'unexpected_reference')
    require(reply.count('?') <= 1, 'multiple_questions')
    if case == 'greeting':
        require(_spoken_key(reply) == 'здравствуйте я илья менеджер компании агро'
                and '?' not in reply, 'identity_or_premature_question')
    if case == 'intro':
        require('анна' in _spoken_key(heard) and 'анна' in _spoken_key(reply), 'introduction')
        require(FIRST in reply and SECOND not in reply and reply.count('?') == 1, 'first_question')
        require('имя' not in _spoken_key(reply) and 'зовут' not in _spoken_key(reply), 'unsolicited_name')
        require(not state and not call._rid, 'intro_sent_to_extractor')
    if case in ('proposal', 'correction'):
        expected = 'Омск' if case == 'proposal' else 'Самара'
        require(call.last_kind == 'collection' and bool(call._rid), 'no_collection')
        require(proposed == expected and pending.get('address') == [None, None, 'city'], 'wrong_pending')
        require(pending.get('text') == heard and _spoken_key(pending.get('quote', '')) == _spoken_key(expected),
                'missing_literal_evidence')
        require(expected in reply and 'верно' in reply and '?' in reply, 'missing_readback')
    if case == 'unclear':
        require(_spoken_key(heard) == 'казан' and not proposed and FIRST in reply, 'uncertain_city_must_be_clarified')
    if case == 'rephrase':
        require(call.last_kind == 'clarify' and proposed == 'Омск' and 'Омск' in reply
                and _spoken_key(reply) != 'город омск верно' and not call._rid, 'readback_not_preserved')
    if case == 'reject':
        require(state and not pending and FIRST in reply and SECOND not in reply, 'rejection_failed')
    if case == 'refuse':
        require(call.last_kind == 'goodbye' and not state.get('choice_confirmation'), 'refusal_not_respected')
    if case in ('confirm', 'slot'):
        require(city == 'Самара' and not pending, 'corrected_city_not_accepted')
        require(bool(items) and items[0]['address'] == [None, None, 'city']
                and items[0]['value'] == 'Самара' and items[0].get('confirmation_id')
                and items[0]['confirmation_id'] != items[0]['turn_id']
                and _spoken_key(items[0]['quote']) == 'самара', 'unverified_confirmation')
        if case == 'confirm':
            require(len(items) == 1 and items[0]['confirmation_id'] == call._rid
                    and slot is None and SECOND in reply, 'next_field')
        else:
            require(state.get('status') == 'complete' and state.get('complete')
                    and len(items) == 2 and slot == 'Вечер'
                    and items[-1]['address'] == [None, None, 'slot']
                    and items[-1]['text'] == heard and _spoken_key(items[-1]['quote']) == 'вечер',
                    'incomplete_card')
    else:
        require(city is None and slot is None and not items, 'premature_write')
    return dict(case=case, heard=heard, reply=reply, kind=call.last_kind, done=done,
                city=_safe(city), slot=_safe(slot), pending=_safe(proposed), accepted=len(items),
                issues=issues, ok=not issues)


def _exercise(studio, service, c, inputs, scenario):
    spoken = []
    results = []
    with closing(PhoneDialogue(studio, service, c['id'], c['published_version'],
                               manager_version=c['published_manager_version'],
                               synthetic_observer=spoken.append)) as call:
        if not call.collect or call._free or call._question != FIRST:
            raise ValueError
        for case in SCENARIOS[scenario]:
            spoken.clear()
            start = monotonic_ns()
            if case == 'greeting':
                wav, done = call.greeting(), False
            else:
                wav, done = call.respond(inputs[case])
            audio = narrow(wav)
            elapsed = round((monotonic_ns() - start) / 1e6, 1)
            row = _check(case, call, _safe(spoken[0]) if len(spoken) == 1 else '', done)
            _emit(type='turn', scenario=scenario, ms=elapsed, audio_ms=_duration(audio), **row)
            results.append(row)
            if done:
                break
    return dict(scenario=scenario, expected=len(SCENARIOS[scenario]), observed=len(results),
                passed=sum(r['ok'] for r in results),
                ok=len(results) == len(SCENARIOS[scenario]) and all(r['ok'] for r in results))


def run(studio, service):
    phase = 'guard'
    try:
        if not Path('/bench52').exists() or service.tree()['managers']:
            raise PermissionError
        caps = studio.capabilities()
        if not all(caps[k] for k in ('asr', 'llm', 'tts')) or caps['operations'] or caps['dial']:
            raise RuntimeError
        phase = 'publication'
        c = _campaign(service)
        phase = 'caller'
        caller = service.create_manager('Анна', 'blank')
        alt = next((v for v in caps['voices'] if v != c['profile']['voice']), None)
        if alt is not None:
            caller = service.edit_manager(caller['id'], caller['version'], dict(caller['profile'], voice=alt))
        inputs = {}
        for case, text in UTTERANCES.items():
            phase = 'input_' + case
            key = {'unclear':'proposal','proposal':'omsk'}.get(case,case)
            path = Path('/reference52') / f'card-{key}.wav'
            if path.exists():
                inputs[case] = path.read_bytes()
            else:
                inputs[case] = narrow(studio.voice(service, caller['id'], version=caller['version'], text=text))
                with path.open('xb') as f:
                    f.write(inputs[case])
            _duration(inputs[case])
        groups = []
        for phase in SCENARIOS:
            groups.append(_exercise(studio, service, c, inputs, phase))
        result = dict(ok=all(r['ok'] for r in groups), groups=groups)
        _emit(type='finished', **result)
        return result
    except Exception as exc:
        import traceback
        _emit(type='failed', phase=phase, error=type(exc).__name__, detail=str(exc)[:155], frames=[(Path(x.filename).name,x.lineno) for x in traceback.extract_tb(exc.__traceback__)[-4:]])
        return dict(ok=False, error=type(exc).__name__)
