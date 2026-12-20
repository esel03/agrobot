"""Russian speech rendering. Apply only to the reviewed text passed to Piper.

The original reply, names, citations, price approvals and history stay intact.
«Произношение» accepts one stressed spelling per line, e.g. све́дения,
сведения = све́дения or св+едения. It cannot replace a word with other text.
"""
import re


_ACUTE = '\u0301'
_WORD = re.compile(r'(?<![\w\u0301-])[А-Яа-яЁё\u0301]+(?![\w\u0301-])')
_STRESSED_WORD = re.compile(r'[а-яё]*[аеёиоуыэюя]\u0301[а-яё]*')
_RULES = {
    spelling.replace(_ACUTE, ''): spelling.index(_ACUTE)
    for spelling in (
        'занята́', 'за́няты', 'по́нял', 'поняла́', 'по́няли', 'приняла́', 'при́няли',
        'свяжу́сь', 'свя́жемся', 'звони́т', 'звони́те', 'перезвоню́', 'перезвони́те',
        'уточню́', 'уточни́те', 'уточни́ть', 'удо́бно', 'голосово́й', 'сообщи́те',
        'догово́р', 'догово́ра', 'догово́ры', 'догово́ров', 'догово́ру',
        'катало́г', 'катало́га', 'кварта́л', 'опто́вый', 'опто́вая', 'опто́вые',
        'нали́чие', 'нали́чии', 'оста́ток', 'оста́тки',
        'самовы́воз', 'доста́вка', 'пшени́ца', 'кукуру́за', 'ячме́нь', 'подсо́лнечник',
    )
}
_PROCESS = re.compile(
    r'\s+(?:(?:всех|двух|разных|отдельных|этих|моих|своих)\s+)?'
    r'(?:сч[её]тов|концов|рисков|баланса|бюджета|мышц|скул|глаз|судорог|'
    r'татуиров\w*|микса|музык\w*|вокал\w*|звука|трек\w*|дорож\w*|аудио\w*|'
    r'записей|данных|таблиц|отч[её]тов|дебета|кредитов|воедино|к\s+(?:нулю|минимуму))\b')
_ACTION = re.compile(r'\b(?:после|пут[её]м|метод|техник[аи]|этап|процесс|способ|вариант|мастер)\s+$')
_INFO = re.compile(r'сведени(?:я|й|ям|ями|ях)')
_HOW_MUCH = re.compile(r'\b(?:сколько|поч[её]м)(?:\s+(?:это|она|он|они|сейчас|сегодня|будет|примерно|у вас))*\s+$')
_MONEY = re.compile(r'\s+(?:около\s+|от\s+)?\d[\d \u00a0,.-]*\s*(?:₽|руб\w*|тысяч\w*)')
_PROTECTED = re.compile(r'https?://\S+|\S+@\S+|«[^»]+»|“[^”]+”|"[^"]+"', re.I)
_INITIALS = {'ИНН': 'и эн эн', 'ООО': 'о о о', 'ИП': 'и пэ', 'СТО': 'эс тэ о', 'АПК': 'а пэ ка'}


def _overrides(value):
    if not isinstance(value, str):
        return {}
    table = {}
    for line in value[:4096].splitlines()[:80]:
        left, separator, word = line.lower().strip().partition('=')
        word = (word if separator else left).strip()
        word = re.sub(r'\+([аеёиоуыэюя])', lambda m: m[1]+_ACUTE, word)
        if not _STRESSED_WORD.fullmatch(word):
            continue
        plain = word.replace(_ACUTE, '')
        if len(plain) <= 48 and (not separator or left.strip() == plain):
            table[plain] = word.index(_ACUTE)
    return table


def speech_text(text, profile=None):
    """Make a spoken copy. U+0301 is understood by the bundled Russian eSpeak."""
    profile = profile or {}
    custom = _overrides(profile.get('pronunciation'))
    identity = profile.get('identity') or {}
    names = {part.casefold() for key in ('name', 'organization')
             for part in _WORD.findall(str(identity.get(key) or ''))}
    spans = [m.span() for m in _PROTECTED.finditer(text)]
    lower = text.lower()

    def replace(m):
        word = m[0]
        plain = word.lower()
        if _ACUTE in word:
            return word
        if plain in custom:
            index = custom[plain]
            return word[:index]+_ACUTE+word[index:]
        if plain in names or any(left <= m.start() < right for left, right in spans):
            return word
        before, after = lower[max(0, m.start()-85):m.start()], lower[m.end():m.end()+90]
        if word in _INITIALS:
            # СТО can also be the uppercase numeral «сто».
            if word == 'СТО' and not re.search(r'\b(?:на|с|в|со|это|адрес|номер)\s+$', before):
                return word
            return _INITIALS[word]
        if word.isupper() or (word[0].isupper() and before.strip() and
                              before.rstrip()[-1] not in '.!?…:'):
            return word
        index = _RULES.get(plain)
        if _INFO.fullmatch(plain):
            if _PROCESS.match(after) or _ACTION.search(before):
                return word
            index = 3
        elif plain == 'сведению' and re.search(r'\bк\s+$', before) and not _PROCESS.match(after):
            index = 3
        elif plain in ('стоит', 'стоят') and (_HOW_MUCH.search(before) or _MONEY.match(after)):
            index = 3
        if index is None:
            return word
        return word[:index]+_ACUTE+word[index:]

    # Prevent a literal bracket pair in campaign copy from switching to raw IPA.
    return re.sub(r'\[{2,}|\]{2,}', lambda m: ' '.join(m[0]), _WORD.sub(replace, text))


def _speed(profile):
    label = str(profile.get('pace', '')).strip().lower()
    if label.startswith(('медлен', 'спокойн', 'неторопл')):
        return 1.10
    if label.startswith(('быстр', 'бодр', 'ускорен')):
        return 0.93
    return 1.0


def speak_wav(model, text, target, profile=None):
    """Keep punctuation for the neural voice and pause between actual sentences."""
    from piper_tts.config import SynthesisConfig

    profile = profile or {}
    speed = _speed(profile)
    spoken = speech_text(text, profile)
    config = SynthesisConfig(length_scale=speed, noise_scale=0.28, noise_w_scale=0.15,
                             volume=0.93, sentence_silence=0.0)
    rate = model.config.sample_rate
    target.setparams((1, 2, rate, 0, 'NONE', 'not compressed'))
    pause = 0.0
    for chunk in model.synthesize(spoken, syn_config=config):
        if pause:
            target.writeframes(b'\0\0'*round(rate*pause*speed))
        target.writeframes(chunk.audio_int16_bytes)
        ending = ''.join(chunk.phonemes).rstrip()
        pause = 0.22 if ending.endswith('?') else 0.12 if ending.endswith('!') else 0.16
