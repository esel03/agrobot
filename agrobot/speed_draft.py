"""Предварительные локальные вычисления. Здесь нет API отправки звука или записи фактов."""
from copy import deepcopy
from dataclasses import dataclass
from threading import BoundedSemaphore, Event, Lock, Thread
from time import monotonic_ns
from uuid import uuid4

from .dual import digest
from .dual_dialogue import DualDialogue

# A single background renderer in this process. No waiting list or parked requests.
_PIPER = BoundedSemaphore(1)
_MEMORY = Lock()
_BYTES = 0
_MAX = 12 * 1024 * 1024
_LIMITS = dict(restarts=2, ttl_ms=6000, map_ttl_ms=45000, audio_ms=8000,
               clip_bytes=768*1024, process_bytes=_MAX)


def limits(values):
    if (not isinstance(values,dict) or set(values)-set(_LIMITS)
            or any(type(v) is not int or v<1 or v>_LIMITS[k] for k,v in values.items())):
        return None
    return dict(_LIMITS,**values)


def _bytes(delta,maximum):
    global _BYTES
    with _MEMORY:
        if delta>0 and _BYTES+delta>min(maximum,_MAX):
            return False
        _BYTES+=delta
        return True


@dataclass(frozen=True)
class Choice:
    candidate: str
    source: str
    text: str
    audio: bytes | None
    expires: int
    voice: str
    valid: object


class Entry:
    def __init__(self,lifetime,voice,*,candidate=None):
        self.id=candidate or uuid4().hex
        self.expires=monotonic_ns()+lifetime*1_000_000
        self.voice=voice
        self.audio=self.answer=None
        self.stop=Event()
        self.stop.speculative=True

    def live(self):
        return not self.stop.is_set() and monotonic_ns()<self.expires

    def clear(self):
        self.stop.set()
        if self.audio:
            _bytes(-len(self.audio),_MAX)
        self.audio=self.answer=None


def _question(q):
    if q is None:
        return None
    return {k:q[k] for k in ('path','item_id','reason','fields','text')}


def state(d,script=None,sources=None):
    """Fingerprint the read set without incrementing even a lazy queue version."""
    if d is None:
        return None
    with d.lock:
        return digest([d.channel,d.session,d.scope,d.plan,d.card,d.version,
                       list(d.queue.items()), list(d.pending.items()),list(d.recheck.items()),
                       sorted(d.deferred,key=str),list(d.attempts.items()),d.stopped,
                       d.closed,d._played,d._interrupted,_question(d._selected),
                       len(d.turns), d.deliveries[-1:], script,sources])


def _map_state(d,script,sources):
    # A player receipt does not change the dependencies of an unanswered plan question.
    return digest([d.session,d.scope,d.plan,d.card,d.version,list(d.queue.items()),
                   list(d.pending.items()),list(d.recheck.items()),sorted(d.deferred,key=str),
                   d.closed,d.stopped,script,sources])


def _copy(d):
    # Never duplicate a provider, its credentials or a future. Preserve graph aliases
    # (pending changes and history refer to the same dict in the real dialogue).
    copy=DualDialogue(d.plan,scope=d.scope,session_id=d.session,channel=d.channel)
    data={k:v for k,v in vars(d).items() if k not in ('dual','lock','jobs','_closed_event')}
    vars(copy).update(deepcopy(data))
    return copy


def _nearest(d):
    if d.closed or d.stopped or d.free:
        return {}
    copy=_copy(d)
    copy.pending.clear()
    copy.recheck.clear()
    results={}
    for _ in range(2):
        question=copy._choose()
        if not question or question['fields']:
            break
        addr=question['path'],question['item_id']
        record=copy.queue.pop(addr,None)
        if record is None:
            break
        if not any((q['path'],q['item_id'])==addr for q in d.plan['questions']):
            continue
        if (question['reason']!='expired' and not any(c.isdigit() for c in question['text'])
                and len(question['text'])<=300):
            results[digest([record,question])]=question
    return results


def _render(speed,entry,synth,text,source,turn):
    if not entry.live():
        return
    tags=dict(candidate=entry.id,source=source,turn=turn)
    speed.note('piper_start',**tags)
    try:
        data=synth(text,entry.stop)
        speed.note('piper_end',**tags)
        with speed.lock:
            if not entry.live() or not speed.enabled or entry.voice!=synth.voice_key:
                return
            lim=speed.budget
            if (type(data) is not bytes or not data or not any(data) or len(data)%2
                    or len(data)>lim['clip_bytes'] or len(data)*1000>2*synth.sample_rate*lim['audio_ms']
                    or not _bytes(len(data),lim['process_bytes'])):
                speed.note('miss',reason='audio_limit',**tags)
                return
            entry.audio=data
    except Exception:
        speed.note('miss',reason='synthesis_failed',**tags)


def clear_map(speed):
    for entry in speed.map.values():
        entry.clear()
    speed.map.clear()
    speed.map_state=None


def prime(speed,dialogue,synth,script=None,sources=None):
    if not (speed.enabled and speed.flags.get('plan') and speed.budget and dialogue and synth):
        return False
    with speed.lock,dialogue.lock:
        if not speed.enabled or not speed.flags.get('plan'):
            return False
        speed.synth=synth
        base=_map_state(dialogue,script,sources)
        nearest=_nearest(dialogue)
        if base!=speed.map_state:
            clear_map(speed)
        speed.map_state=base
        for key,entry in list(speed.map.items()):
            if key not in nearest or not entry.live() or entry.voice!=synth.voice_key:
                speed.map.pop(key).clear()
        missing=[(k,q) for k,q in nearest.items() if k not in speed.map]
        if not missing or not _PIPER.acquire(blocking=False):
            return False
        items=[]
        for k,q in missing:
            entry=Entry(speed.budget['map_ttl_ms'],synth.voice_key)
            speed.map[k]=entry
            items.append((entry,q['text']))
    def render():
        try:
            for entry,text in items:
                _render(speed,entry,synth,text,'map',None)
        finally:
            _PIPER.release()
    try:
        Thread(target=render,daemon=True,name='private-map').start()
    except Exception:
        _PIPER.release()
        clear_map(speed)
        return False
    return True


def capture(speed,d,script=None,sources=None):
    """Observe initial state synchronously before the real final mutates its own queue."""
    with speed.lock,d.lock:
        speed.before_map=_map_state(d,script,sources)


def take(speed,dialogue,text,script=None,sources=None):
    if not (speed.enabled and speed.budget and dialogue):
        return None
    d=dialogue
    with speed.lock,d.lock:
        if (not speed._final or speed._final[1][0]!=digest(text)
                or d.closed or d.stopped or not d.turns or d.turns[-1]['text']!=text
                or str(d.turns[-1]['turn_id'])!=str(speed._turn)):
            return None
        q=d.selected
        result=None
        if q and not q['fields'] and speed.before_map and speed.map_state==speed.before_map:
            record=d.queue.get((q['path'],q['item_id']))
            k=digest([record,_question(q)])
            entry=speed.map.get(k)
            if (record and entry and entry.live() and entry.audio and speed.synth
                    and entry.voice==speed.synth.voice_key and _question(q)==d._choose()):
                result=entry,'map',q['text']
        if not result:
            return None
        entry,source,reply=result
        if speed.mode!='active':
            speed.note('candidate_discarded',candidate=entry.id,source=source,reason='observe')
            clear_map(speed)
            return None
        after=state(d,script,sources)
        def current():
            return (state(d,script,sources)==after and speed.synth is not None
                    and speed.synth.voice_key==entry.voice)
        choice=Choice(entry.id,source,reply,entry.audio,entry.expires,entry.voice,current)
        speed.selected=choice
        clear_map(speed)
        return choice
