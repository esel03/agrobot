"""In-process, synthetic, offline phone benchmark. Mount /bench52 in the disposable app only."""
import audioop
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from hashlib import sha256
import io
import json
from math import ceil
from pathlib import Path
import re
from threading import Barrier
from time import monotonic_ns
from uuid import uuid4
import wave

from agrobot.phone_api import narrow
from agrobot.phone_dialogue import PhoneDialogue, _PRIVATE


# These are test utterances, not expected verbatim replies. Every input is actually
# rendered by Piper, narrowed to the telephone rate and transcribed by the app.
LANES = (
    ('Анна', 'Казань', 'Самару', 'поезд', 'выбрала'),
    ('Сергей', 'Москву', 'Петербург', 'самолёт', 'выбрал'),
    ('Елена', 'Ростов', 'Тулу', 'автобус', 'выбрала'),
)
FORMS = (
    ('анн[аыеуой]*', 'казан[ьиь]*', 'самар[ауыеой]*', 'поезд(?:ом|е|а|у)?'),
    ('серге[йяюем]*', 'москв[ауыое]*', '(?:санкт )?петербург[аеуом]*', 'самолет(?:ом|е|а|у)?'),
    ('елен[ауыеой]*', 'ростов[ауеом]*', 'тул[ауеыой]*', 'автобус(?:ом|е|а|у)?'),
)
CASES = ('greeting', 'intro', 'bot', 'first', 'correction', 'recall', 'transport', 'both', 'repeat', 'name')
QWEN = {'first', 'correction', 'recall', 'transport', 'both', 'repeat'}
EXPECT = {'intro': (0,), 'name': (0,), 'first': (1,), 'correction': (2,),
          'recall': (2,), 'transport': (3,), 'both': (2, 3), 'repeat': (2, 3)}
FORBIDDEN = re.compile(r'\b(?:запрос\w*|обращени\w*|спрашивал\w*|заявк\w*|просил\w*|интересовал\w*|'
                       r'хотели узнать|сведени\w*|карточк\w*|зовут|представьтесь)\b')


def _lines(lane):
    name, old, new, vehicle, verb = LANES[lane]
    return (
        f'Здравствуйте. Меня зовут {name}.',
        'Скажите, вы робот?',
        f'Я еду в {old}. В какой город я еду?',
        f'Планы изменились. Теперь я еду в {new}. Куда я теперь еду?',
        'Напомните, в какой город я собираюсь?',
        f'Я {verb} {vehicle}. На чём я поеду?',
        'Напомните, на чём я поеду и в какой город?',
        'Повторите, пожалуйста, ещё раз.',
        'Как меня зовут?',
    )


def _emit(**data):
    print('BENCH_52 ' + json.dumps(data, ensure_ascii=False, separators=(',', ':')), flush=True)


def _public(text):
    if not isinstance(text, str) or _PRIVATE.search(text) or not re.fullmatch(
            r'[А-Яа-яЁё ,.!?«»—–:-]{1,260}', text):
        return ''
    return text


def _words(text):
    return ' '.join(re.findall(r'[а-я]+', text.casefold().replace('ё', 'е')))


def _sample(wav):
    with wave.open(io.BytesIO(wav), 'rb') as src:
        pcm = src.readframes(src.getnframes())
        if (src.getframerate(), src.getsampwidth(), src.getnchannels()) != (8000, 2, 1):
            raise ValueError
        if not pcm or audioop.rms(pcm, 2) < 10:
            raise ValueError
        return round(len(pcm) / 16)


def _score(lane, case, heard, reply, kind, generated):
    text = _words(reply)
    def has(slot, who=lane, value=text):
        return bool(re.search(r'\b' + FORMS[who][slot] + r'\b', value))

    issues = []
    if re.search(r'\b(?:ты|тебе|тебя|тобой)\b', text):
        issues.append('informal')
    if re.search(r'\b(?:уже в пути|волги|столица|ростов на дону|удобный способ)\b', text):
        issues.append('added_detail')
    if not text or (case != 'greeting' and not heard):
        issues.append('empty_or_filtered')
    if any(has(slot, who) for who in range(len(FORMS)) if who != lane for slot in range(4)):
        issues.append('foreign_fact')
    if case == 'greeting':
        if (kind != 'greeting' or 'здравствуйте' not in text or 'илья' not in text
                or '?' in reply or FORBIDDEN.search(text)
                or re.search(r'\b(?:помощник|бот|робот|организация)\b', text)):
            issues.append('opening')
    elif case == 'bot':
        if kind != 'identity' or not re.search(r'\b(?:бот|робот)\b', text) or 'не бот' in text:
            issues.append('identity')
    elif kind != 'dialogue':
        issues.append('no_dialogue')
    if case == 'intro' and ('?' in reply or FORBIDDEN.search(text)):
        issues.append('invented_request_or_question')
    if case in QWEN and not generated:
        issues.append('model_not_used')
    if case in ('correction', 'recall', 'transport', 'both', 'repeat') and has(1):
        issues.append('old_city_mentioned')
    if not all(has(slot) for slot in EXPECT.get(case, ())):
        issues.append('missing_fact')
    if case in ('first', 'correction', 'transport', 'intro'):
        if not has(EXPECT[case][0], value=_words(heard)):
            issues.append('asr_fact')
    if reply.count('?') > 1 or len(reply) > 210:
        issues.append('long_or_multiple_questions')
    return issues


def _timings(rows):
    elapsed = sorted(row['ms'] for row in rows if row.get('audio_ms', 0) > 0)
    if not elapsed:
        return dict(n=0)
    def percentile(p):
        return elapsed[ceil(len(elapsed) * p) - 1]
    return dict(n=len(elapsed), p50=percentile(.5), p90=percentile(.9), p95=percentile(.95),
                maximum=elapsed[-1], under_2s=sum(x <= 2000 for x in elapsed))


def _measure(barrier, session, output, lane, case, wav):
    output.clear()
    barrier.wait(timeout=45)
    start = monotonic_ns()
    try:
        if case == 'greeting':
            audio, done = session.greeting(), False
        else:
            audio, done = session.respond(wav)
        audio = narrow(audio)
        stop = monotonic_ns()  # Ready for playback, before any scoring or output.
        length = _sample(audio)
        heard = _public(session._last_input)
        reply = _public(output[-1]) if len(output) == 1 else ''
        generated = bool(session._rid)
        issues = _score(lane, case, heard, reply, session.last_kind, generated)
        if done:
            issues.append('early_end')
        row = dict(lane=lane + 1, case=case, heard=heard, reply=reply, kind=session.last_kind,
                   qwen_attempt=generated, audio_ms=length, issues=issues, done=done)
    except Exception as exc:
        stop = monotonic_ns()
        row = dict(lane=lane + 1, case=case, issues=['engine_error'], error=type(exc).__name__, done=True)
    row['ms'] = round((stop - start) / 1e6, 1)
    return start, stop, row


def _group(studio, service, campaign, inputs, width, model):
    rows = []
    with ExitStack() as stack:
        calls = []
        for lane in range(width):
            output = []
            call = PhoneDialogue(studio, service, campaign['id'], campaign['published_version'],
                                 manager_version=campaign['published_manager_version'],
                                 synthetic_observer=output.append)
            stack.callback(call.close)
            if not call._free or not call._neutral:
                raise RuntimeError('Unexpected campaign')
            calls.append((call, output))
        if len({s.session for s, _ in calls}) != width:
            raise RuntimeError('Session collision')
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=width))
        # One independent warm-up session; never reuse its history in measured calls.
        cases = ('greeting', 'first') if width == 1 else CASES
        for case in cases:
            barrier = Barrier(width + 1)
            futures = [pool.submit(_measure, barrier, session, out, lane, case, inputs[lane].get(case))
                       for lane, (session, out) in enumerate(calls)]
            barrier.wait(timeout=45)
            result = [future.result() for future in futures]
            start = min(t[0] for t in result)
            skew = round((max(t[0] for t in result) - start) / 1e6, 1)
            total = round((max(t[1] for t in result) - start) / 1e6, 1)
            for _, _, row in result:
                if case in ('repeat','recall'):
                    prior = next(r for r in reversed(rows) if r['lane']==row['lane'])
                    if _words(prior.get('reply',''))==_words(row.get('reply','')):
                        row['issues'].append('verbatim')
                rows.append(row)
                _emit(type='warmup' if width == 1 else 'turn', model=model, width=width,
                      start_skew_ms=skew, batch_ms=total, **row)
            if any(row['done'] for _, _, row in result):
                break
    spoken = [r for r in rows if r['case'] != 'greeting']
    semantic = [r for r in spoken if r['case'] in QWEN]
    return dict(width=width, expected=width * len(cases), observed=len(rows),
                passed=sum(not r['issues'] for r in rows), dialogue_ms=_timings(spoken),
                content_ms=_timings(semantic), content_passed=sum(not r['issues'] for r in semantic),
                qwen_audio_ms=_timings([r for r in semantic if r.get('qwen_attempt') and r.get('kind') == 'dialogue']),
                foreign_fact=sum('foreign_fact' in r['issues'] for r in rows),
                ok=len(rows) == width * len(cases) and not any(r['issues'] for r in rows))


def run(studio, service):
    """Call on a worker thread once in each disposable instance, with one loaded Qwen."""
    try:
        if not Path('/bench52').exists() or service.tree()['managers']:
            raise PermissionError
        caps = studio.capabilities()
        if (not all(caps[k] for k in ('llm', 'asr', 'tts')) or caps['operations'] or caps['dial']):
            raise RuntimeError('Local engines unavailable')
        backend = studio._llm.backend
        raw_model = str(backend.capabilities()['model'])
        model = re.search(r'(?i)qwen[-_ ]?3[-_ ]?(?:14|4)b\b', raw_model.replace('_', '-'))
        if model is None:
            raise ValueError('Unknown model')
        model = model.group().lower()
        manager = service.create_manager('Илья', 'blank')
        c = service.create_campaign(manager['id'], 'Проверка разговора', 'blank')
        if c['blocks']['schema']['fields'] or c['blocks']['dialogue']['collect'] is not True:
            raise ValueError('Not an empty questionnaire')
        preview = service.preview(c['id'], c['version'], c['manager_version'])
        campaign = service.publish(c['id'], preview['token'], uuid4().hex)
        caller = service.create_manager('Ирина', 'blank')
        another = next((v for v in caps['voices'] if v != manager['profile']['voice']), None)
        if another is not None:
            profile = dict(caller['profile'], voice=another)
            caller = service.edit_manager(caller['id'], caller['version'], profile)
        inputs = []
        digest = sha256()
        for lane in range(len(LANES)):
            samples = {}
            for case, text in zip(CASES[1:], _lines(lane), strict=True):
                path = Path('/reference52') / f'{lane}-{case}.wav'
                if path.exists():
                    wav = path.read_bytes()
                else:
                    wav = narrow(studio.voice(service, caller['id'], text=text, version=caller['version']))
                    with path.open('xb') as f:
                        f.write(wav)
                _sample(wav)
                samples[case] = wav
                digest.update(wav)
            inputs.append(samples)
        _emit(type='ready', model=model, input_hash=digest.hexdigest(), asr_workers=caps['asr_workers'],
              alternate_caller_voice=another is not None, synthetic=True)
        warmup = _group(studio, service, campaign, inputs, 1, model)
        reports = []
        for width in (2, 3):
            report = _group(studio, service, campaign, inputs, width, model)
            _emit(type='summary', model=model, **report)
            reports.append(report)
        result = dict(model=model, warmup_ok=warmup['ok'], ok=all(row['ok'] for row in reports), groups=reports)
        _emit(type='finished', **result)
        return result
    except Exception as exc:
        _emit(type='failed', error=type(exc).__name__)
        return dict(ok=False, error=type(exc).__name__)
