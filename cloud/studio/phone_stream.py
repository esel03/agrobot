"""Full duplex 8 kHz phone transport. One stream, detector and response epoch per call."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from hashlib import file_digest
from pathlib import Path
import io, select, socket, struct, time, wave
from threading import BoundedSemaphore, Thread
from uuid import uuid4

_PREFIX_SLOT = BoundedSemaphore(1)
import numpy as np

ZERO = bytes(320)
PCM_HEADER = struct.pack('!BH', 0x10, len(ZERO))
HANGUP = bytes(3)
CLOCK = time.monotonic
STEP = .020
MAX_ASR_BYTES = 30 * 8000 * 2  # LocalStudio accepts at most 30 s of 8 kHz mono PCM16.
VAD_MODEL = '4cbf549b8326f60f80f2536d9eefeb450a9abe83365a098031c89719f1be17d2'


def wave_data(pcm):
    sink = io.BytesIO()
    with wave.open(sink, 'wb') as out:
        out.setparams((1,2,8000,0,'NONE',''))
        out.writeframes(pcm)
    return sink.getvalue()


def samples(wav):
    with wave.open(io.BytesIO(wav), 'rb') as src:
        if (src.getsampwidth(),src.getnchannels(),src.getframerate()) != (2,1,8000):
            raise ValueError('Ожидается телефонный PCM')
        return src.readframes(src.getnframes())


class Listening:
    """Track speech on the incoming leg only. 32 ms Silero windows, 384 ms of look-behind."""
    def __init__(self):
        import faster_whisper.vad as vad
        path = Path(vad.__file__).parent/'assets/silero_vad_v6.onnx'
        with path.open('rb') as src:
            if file_digest(src,'sha256').hexdigest()!=VAD_MODEL:
                raise RuntimeError('Не совпадает версия детектора речи')
        self.model = vad.get_vad_model().session
        self.h = np.zeros((1,1,128),np.float32)
        self.c = np.zeros_like(self.h)
        self.context = np.zeros((1,576),np.float32)
        self.last = 0.
        self.gate = None
        self.pending = bytearray()
        self.before = deque(maxlen=12)
        self.voiced = bytearray()
        self.votes = deque(maxlen=3)
        self.ref = deque(maxlen=31)
        self.tail = 0
        self.quiet = 0

    def played(self,part):
        self.ref.append(part)
        self.tail = 31 if part != ZERO else max(0,self.tail-1)

    def echo(self,block):
        if not self.tail or len(self.ref)<2:
            return False
        # Reject only a close time-shifted copy of our own playback. Independent
        # near-end speech must pass, including simultaneous speech with echo.
        history = np.frombuffer(b''.join(self.ref),'<i2').astype(np.float32)
        power = np.cumsum(np.r_[0.,history.astype(np.float64)**2])
        energy = power[len(block):]-power[:-len(block)]
        corr = np.correlate(history,block,'valid')
        return bool(np.any(corr.astype(np.float64)**2 > .50*float(block@block)*np.maximum(energy,1.)))

    def detect(self,chunk):
        x = np.frombuffer(chunk,'<i2').astype(np.float32)
        strong = float(x@x) > len(x)*42**2
        if strong and self.echo(x):
            x.fill(0)
            chunk = bytes(len(chunk))
            strong = False
        # Interpolate phone samples into the native 16 kHz window, preserving
        # the previous sample and the model's 64-sample context between windows.
        y = self.context[0,64:]
        y[1::2] = x
        y[0] = (self.last+x[0])*.5
        y[2::2] = (x[:-1]+x[1:])*.5
        self.last = float(x[-1])
        y *= 1./32768
        prob,self.h,self.c = self.model.run(None,{'input':self.context,'h':self.h,'c':self.c})
        self.context[0,:64] = y[-64:]
        score = float(prob.reshape(-1)[0]) if strong else 0.
        return chunk,score

    def push(self,raw):
        self.pending.extend(raw)
        while len(self.pending)>=512:
            block,score = self.detect(bytes(self.pending[:512]))
            del self.pending[:512]
            if not self.voiced:
                self.before.append(block)
                self.votes.append(score>=.48)
                if sum(self.votes)>=2:
                    self.voiced.extend(b''.join(self.before))
                    self.before.clear()
                    self.votes.clear()
                    self.quiet = 0
                    yield 'START'
            else:
                self.voiced.extend(block)
                self.quiet = 0 if score>.30 else self.quiet+1
                early = self.gate(block) if self.quiet and self.gate else False
                if early or self.quiet>=23 or len(self.voiced)>=15*16000:
                    yield self.finish()

    def finish(self):
        # Keep a natural end, without sending the entire silence timeout to ASR.
        utterance = bytes(self.voiced[:len(self.voiced)-max(0,self.quiet-6)*512])
        self.voiced.clear()
        self.quiet = 0
        self.before.clear()
        self.votes.clear()
        return wave_data(utterance)


class Duplex:
    def __init__(self,call,convert,probe):
        self.call,self.session,self.convert,self.probe=call,call.session,convert,probe
        self.ear=Listening()
        self.pending=bytearray()
        self.output=memoryview(b'')
        self.epoch=0
        self.job=None
        # Bound unprocessed speech, independently of the playback generation.
        # On sustained overload evict an entire oldest batch, never clip a new one.
        self.waiting=deque(maxlen=2)
        self.ending=False
        self.quiet_attempts=0
        self.cut=0
        self.answered=0
        self.speed = getattr(self.session,'speed',None)
        self.guard = None
        self._block = self._last_prefix = 0
        self._batch = self._input = None
        self._prefix_done = False
        self._queued_input = False
        self.ear.gate=self._boundary
        self._started = False

    def _boundary(self,block):
        if not self.speed or not self.speed.enabled:
            return False
        active=self.speed.mode=='active'
        if active:
            from agrobot.voice_tail import weak_voice
            if weak_voice(block,8000):
                self.ear.quiet=0
                return False
        if not self.speed.flags.get('adaptive') or self._prefix_done:
            return False
        ear=self.ear
        quiet=ear.quiet*32
        if quiet<256:
            return False
        # The input may contain a partial next 32 ms window. Only exact
        # digital silence is safe to disregard before classifying it.
        pending=bool(self.pending or self._queued_input or any(ear.pending) or self.waiting)
        if not self.session.endpoint.ready(len(ear.voiced)//16-quiet,quiet,pending):
            return False
        self._prefix_done=True
        self.speed.note('endpoint',quiet_ms=quiet,applied=active)
        return active

    def _background(self,turn,number,wav):
        try:
            self.session.prefix(turn,number,wav)
        finally:
            _PREFIX_SLOT.release()

    def _prefix(self):
        if (not self.speed or not self.speed.enabled or not self.session._stream_turn
                or not (self.speed.flags.get('partial') or self.speed.flags.get('adaptive'))
                or not self.ear.voiced or self.ear.quiet>12):
            return
        length = len(self.ear.voiced)
        minimum,interval=(7680,2560) if self.speed.flags.get('adaptive') else (12800,3840)
        if length<minimum or length-self._last_prefix<interval:
            return
        if not _PREFIX_SLOT.acquire(blocking=False):
            return
        self._last_prefix = length
        self._block += 1
        try:
            args = (self.session._stream_turn,self._block,wave_data(bytes(self.ear.voiced)))
            Thread(target=self._background,args=args,daemon=True,name='phone-prefix').start()
        except BaseException:
            _PREFIX_SLOT.release()
            raise

    def _select_again(self):
        d=self.session.individual
        with d.lock:
            if (not d.turns or str(d.turns[-1]['turn_id'])!=str(self._batch)
                    or d.stopped or d.closed):
                return b'',False
            text=d.turns[-1]['text']
            if d.free:
                d.interrupt()
        self.session._current()
        self.session._outgoing=self.session._playback=self.session._speed_choice=None
        wav,done=self.session._render_answer(text)
        return (samples(self.convert(wav)) if wav else b''),done

    def _ready(self):
        return not (self.call.stop.is_set() or self.ear.voiced or self.waiting or
                    self.sent_epoch!=self.epoch or self.session._closed.is_set()
                    or self.session._cancel.is_set())

    def process(self,audio,turn=None,revision=0):
        if audio is None:
            last = self.quiet_attempts>=2
            result = self.session.goodbye() if last else self.session._speak('Я на связи. Вы меня слышите?')
        else:
            result,last = (self.session.respond(audio,stream_turn=turn,stream_rev=revision)
                           if turn is not None else self.session.respond(audio))
        return (samples(self.convert(result)) if result else b''),last

    def interrupt(self):
        if self.speed:
            with self.speed.lock:
                # A cancel during ASR keeps the original uncommitted PCM, once.
                if (self.job and self._input and self._batch is not None and
                        getattr(self.session,'_accepted_turn',None) != self._batch):
                    self.waiting.appendleft((self.epoch,self._input))
                    self._input = None
                if self.speed.enabled:
                    self.guard = None
                    self._last_prefix=self._block=0
                    self._prefix_done=False
                    self.session.endpoint.reset()
                    self.session._stream_turn = uuid4().hex
                    self.speed.begin(self.session._stream_turn)
                else:
                    self.session._stream_turn = uuid4().hex if self.speed._mark else None
        self.epoch+=1
        if self.waiting and self.waiting[-1][1] is None:
            self.waiting.pop()  # Discard only the queued idle prompt.
        self.quiet_attempts=0
        if (self.output or self.job or self.ending or
                self.session.individual is not None and self.session.individual.selected is not None):
            self.cut+=1
            self.output=memoryview(b'')
            self.ending=False
            self.session.interrupted()
            if self.job:
                self.session.cancel_generation()
            if self.probe:
                print('Test turn cut',self.cut,flush=True)
        self.call.status='listening'

    def queue_speech(self,wav):
        if self.speed and (self.speed.enabled or self.speed._mark):
            self.speed.note('detector',turn=self.session._stream_turn)
        # The old worker may still be unwinding while the caller adds a
        # correction. Preserve both utterances, including their natural pauses.
        if self.waiting:
            previous=self.waiting[-1][1]
            if previous is not None:
                first,second=samples(previous),samples(wav)
                if len(first)+len(second)<=MAX_ASR_BYTES:
                    self.waiting.pop()
                    wav=wave_data(first+second)
        self.waiting.append((self.epoch,wav))

    def speech(self,packet):
        for event in self.ear.push(packet):
            if event=='START':
                self.interrupt()
            else:
                self.queue_speech(event)
        self._prefix()

    def incoming(self,sock):
        data=sock.recv(8192)
        if not data:
            return False
        self.pending.extend(data)
        while len(self.pending)>=3:
            kind,n=struct.unpack_from('!BH',self.pending)
            if n>4096:
                raise ValueError('Слишком большой звуковой кадр')
            if len(self.pending)<3+n:
                break
            raw=bytes(self.pending[3:3+n])
            del self.pending[:3+n]
            if kind==0 or (kind==3 and raw==b'*'):
                return False
            if kind==3 and raw==b'#' and self.ear.voiced:
                self.queue_speech(self.ear.finish())
            elif kind==0x10 and not n%2:
                self._queued_input=bool(select.select([sock],[],[],0)[0])
                self.speech(raw)
                self._queued_input=False
        return True

    def exchange(self,sock,greeting):
        self.output=memoryview(samples(greeting))
        self.call.status='speaking'
        sock.settimeout(.35)
        started=next_at=last_rx=idle=CLOCK()
        with ThreadPoolExecutor(max_workers=1,thread_name_prefix='dialogue') as executor:
            try:
                while CLOCK()-started<293 and not self.call.stop.is_set():
                    available=select.select([sock],[],[],max(0,next_at-CLOCK()))[0]
                    if available:
                        if not self.incoming(sock):
                            return 'completed'
                        last_rx=CLOCK()
                    now=CLOCK()
                    if now<next_at:
                        continue
                    # At most one packet per tick. No burst catch-up, no prepared
                    # speech beyond the current frame in the PBX send queue.
                    next_at=max(next_at+STEP, now+STEP*.75)
                    if now-last_rx>.14:
                        self.speech(ZERO)
                    if self.job and self.job.done():
                        job,self.job=self.job,None
                        if self.sent_epoch==self.epoch:
                            response,self.ending=job.result()
                            self._input=None
                            self.guard=None
                            self._started=False
                            if self.was_speech and self.session.individual is not None and not self._batch:
                                self.session.bind_audio(response,generation=self.sent_epoch)
                            self.output=memoryview(response)
                            self.call.status='speaking'
                            if self.was_speech:
                                self.call.kinds.append(self.session.last_kind)
                                self.call.facts.append(self.session.last_count)
                                if self.probe:
                                    print('Test turn',self.call.turns,self.session.last_kind,self.session.last_count,flush=True)
                        else:
                            # Never replay a cancelled result, regardless of when
                            # the decoder, ASR or a native synthesizer finished.
                            with suppress(Exception):
                                job.result()
                            # Older ASR batches may update user context, but their
                            # response was never heard and cannot count as asked.
                            self.session.interrupted()
                    guarded = bool(self.output and self._batch is not None and self.session._guard_turn)
                    if guarded and not self._started:
                        # Drain all earlier input before first speech. Never promote readiness
                        # of a synthesized buffer to evidence that it has been played.
                        if (self.pending or any(self.ear.votes) or select.select([sock],[],[],0)[0]):
                            sock.sendall(PCM_HEADER+ZERO)
                            self.ear.played(ZERO)
                            continue
                        d=self.session.individual
                        if (d is not None and self.session._outgoing and not d.free and d.before_audio()):
                            self.output=memoryview(b'')
                            if d.selected is not None:
                                self.job=executor.submit(self._select_again)
                            else:
                                self.speed.invalidate('selection_expired')
                            continue
                        response_id=uuid4().hex
                        choice=self.session._speed_choice
                        self.guard=self.speed.authorize(self._batch,response_id,self.sent_epoch,
                            current=self._ready,choice=choice)
                        self.session._guard_token=self.guard
                        self.session._speed_choice=None
                        if (not self.guard and d is not None and choice and self._ready()
                                and self.speed.retry_regular(self._batch)):
                            self.output=memoryview(b'')
                            self.job=executor.submit(self._select_again)
                            continue
                        if self.guard and d is not None:
                            self.session.bind_audio(bytes(self.output),generation=self.sent_epoch,
                                                    response_id=response_id)
                        proof=self.session._playback
                        if proof is not None:
                            proof.gate=(self.speed,self.guard)
                        if not self.guard or proof is not None and not proof.valid:
                            self.output=memoryview(b'')
                            self.session.interrupted()
                            self.ending=False
                            continue
                    if self.output:
                        part=bytes(self.output[:320]).ljust(320,b'\0')
                        self.output=self.output[320:]
                        idle=now
                        if guarded:
                            if not self.speed.frame(self.guard,lambda:sock.sendall(PCM_HEADER+part),
                                                    current=self._ready):
                                self.output=memoryview(b'')
                                self.session.interrupted()
                                self.ending=False
                                continue
                            self._started=True
                        else:
                            measured = (not self._started and self.speed and self.speed._mark
                                        and getattr(self,'was_speech',False) and self.session._stream_turn)
                            if measured:
                                tags=dict(turn=self.session._stream_turn,source='regular',
                                    generation=self.sent_epoch,candidate=uuid4().hex,
                                    response_id=(self.session._playback.response
                                                 if self.session._playback else uuid4().hex))
                                self.speed.note('authorized',**tags)
                            sock.sendall(PCM_HEADER+part)
                            if measured:
                                self._started=True
                                self.speed.note('first_sent',**tags)
                        if not self.output:
                            self.answered+=1
                            self.call.status='listening'
                    else:
                        part=ZERO
                        if self.ending and now-idle>=.14:
                            return 'completed'
                        sock.sendall(PCM_HEADER+part)
                    self.ear.played(part)
                    if self.ear.voiced or self.job or self.output or self.ending:
                        idle=now if not self.ending or self.output else idle
                        continue
                    if not self.waiting and now-idle>=9.:
                        self.quiet_attempts+=1
                        self.waiting.append((self.epoch,None))
                    if self.waiting:
                        self.sent_epoch,utterance=self.waiting.popleft()
                        self.was_speech=utterance is not None
                        if not self.was_speech and self.speed:
                            self.session._guard_turn=None
                        if self.was_speech:
                            self.call.turns+=1
                        self.call.status='processing'
                        self._batch=(self.session._stream_turn if self.speed and self.speed.enabled
                                     and self.was_speech else None)
                        self._input=utterance
                        self.job=executor.submit(self.process,utterance,self._batch,self._block+1)
                return 'stopped' if self.call.stop.is_set() else 'timeout'
            finally:
                self.output=memoryview(b'')
                if self.speed:
                    self.speed.close()
                if self.job:
                    self.session.cancel_generation()
                with suppress(OSError):
                    sock.sendall(HANGUP)
                if self.probe:
                    print('Test turn summary',self.cut,self.answered,flush=True)
