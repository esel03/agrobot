#!/usr/bin/python3 -IB
"""One paced AudioSocket peer for the isolated Local test leg. No SIP or dial."""
import argparse
from array import array
import json
import os
from pathlib import Path
import select
import socket
import struct
import sys
import time
import wave

ROOT = Path('/run/agrobot-voice')
NS = time.monotonic_ns
MS = 1_000_000
TICK = 20 * MS
FRAME = 320
ZERO = bytes(FRAME)
HEADER = struct.Struct('!BH')
AUDIO = HEADER.pack(0x10, FRAME)


def ms(ns):
    return round(ns / MS, 2)


def audible(raw):
    """First and last nonquiet 5 ms windows in 8 kHz little-endian PCM."""
    pcm = array('h', raw)
    if sys.byteorder == 'big':
        pcm.byteswap()
    first = last = None
    for i in range(0, len(pcm), 40):
        part = pcm[i:i+40]
        if sum(x*x for x in part) >= len(part)*45**2:
            if first is None:
                first = i
            last = i+len(part)
    return (first, last) if first is not None else None


def load(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 244096:
        raise ValueError('bad prompt')
    with wave.open(str(path), 'rb') as src:
        if (src.getnchannels(), src.getsampwidth(), src.getframerate(),
                src.getcomptype()) != (1, 2, 8000, 'NONE'):
            raise ValueError('bad format')
        count = src.getnframes()
        data = src.readframes(count)
    if not 2400 <= count <= 120000 or len(data) != 2*count or not audible(data):
        raise ValueError('bad duration or silence')
    first, last = audible(data)
    # Align the first audible window to a packet without removing source samples.
    extra = (-first) % 160
    data = bytes(2*extra)+data
    data += bytes((-len(data)) % FRAME)
    return data, (first+extra)//160, (last+extra-1)//160


def exact(sock, size):
    data = bytearray()
    while len(data) < size:
        part = sock.recv(size-len(data))
        if not part:
            raise EOFError
        data.extend(part)
    return bytes(data)


def packet(sock):
    kind, length = HEADER.unpack(exact(sock, HEADER.size))
    if length > 4096:
        raise ValueError('oversize frame')
    return kind, exact(sock, length)


class Probe:
    def __init__(self, folder, count):
        self.folder = folder
        if count:
            numbers = [1]*(count-1)+[2, 3]
            if (folder/'4.wav').is_file():
                numbers.append(4)
        else:
            numbers = []
            for n in range(1,13):
                if not (folder/f'{n}.wav').exists():
                    break
                numbers.append(n)
        if not numbers:
            raise ValueError('no questions')
        self.prompts = [load(folder/f'{i}.wav') for i in numbers]
        self.count = count
        self.zero = NS()
        self.slip = self.rx = self.tx = 0
        self.replies, self.measurements = [], []
        self.reset()

    def reset(self):
        self.heard = bytearray()
        self.first = self.last = self.play_end = self.last_play = None
        self.turn_start = NS()
        self.start = self.finish = self.before = None
        self.pos = None
        self.index = len(self.replies)

    def feed(self, pcm, now):
        if not pcm or len(pcm) % 2:
            raise ValueError('bad PCM')
        self.rx += 1
        bounds = audible(pcm)
        if self.first is None:
            if not bounds:
                return
            self.first = now
        if len(self.heard) > 16000*100:
            raise TimeoutError('oversize reply')
        self.heard.extend(pcm)
        # One monotonic clock for source onset and delivery. A second,
        # conservative bound includes PCM queued for paced playback here.
        base = max(now, self.play_end or 0)
        self.play_end = base+(len(pcm)//2)*125000
        if bounds:
            self.last = now
            self.last_play = base+bounds[1]*125000

    def archive(self):
        if self.first is None:
            return
        path = self.folder/f'reply-{self.index}.wav'
        with path.open('xb') as handle, wave.open(handle,'wb') as out:
            out.setparams((1,2,8000,0,'NONE',''))
            out.writeframes(self.heard)
        item = dict(reply=self.index, first_rx_ms=ms(self.first-self.zero),
                    last_voice_rx_ms=ms(self.last-self.zero),
                    voice_span_ms=ms(self.last_play-self.first))
        if self.start is not None:
            item.update(caller_onset_ms=ms(self.start-self.zero),
                        caller_end_ms=ms(self.finish-self.zero) if self.finish else None)
            if self.index < self.count:
                active = self.before is not None and 0 <= self.start-self.before <= 65*MS
                crossed = self.last >= self.start
                valid = active and crossed and self.finish is not None
                estimate = self.last_play-self.start
                # A missing overlap is not a successful zero-latency result.
                self.measurements.append(dict(
                    reply=self.index, active_at_onset=active, overlap=crossed,
                    prior_voice_gap_ms=ms(self.start-self.before) if self.before else None,
                    last_frame_ms=ms(self.last-self.start) if valid else None,
                    last_sample_estimate_ms=ms(estimate) if valid else None,
                    within_500ms=bool(valid and 0 <= estimate <= 500*MS)))
        self.replies.append(item)

    def output(self, sock, now):
        if self.first is None and now-self.turn_start > 40_000*MS:
            raise TimeoutError('no answer')
        if self.first is not None and self.index < len(self.prompts):
            audio, onset, end = self.prompts[self.index]
            if self.pos is None:
                if self.index < self.count:
                    delay = (820+100*(self.index % 5))*MS
                    if now-self.first >= max(0, delay-onset*TICK):
                        self.pos = 0
                elif now-self.last > 1150*MS:
                    self.pos = 0
            if self.pos is not None:
                n = self.pos
                if n*FRAME < len(audio):
                    if n == onset:
                        # Do not deliberately start in a word gap. Keep the
                        # speech intact and wait at most until 1.48 s. Outside
                        # this range a missing overlap stays inconclusive.
                        if (self.index < self.count and now-self.last > 35*MS
                                and now-self.first < 1480*MS):
                            sock.sendall(AUDIO+ZERO)
                            self.tx += 1
                            return
                        self.before = self.last
                        self.start = NS()
                    sock.sendall(AUDIO+audio[n*FRAME:(n+1)*FRAME])
                    self.tx += 1
                    if n == end:
                        self.finish = NS()+TICK
                    self.pos += 1
                    return
                # Keep the old audio through the full prompt, then require a
                # real gap before assigning further packets to the next answer.
                if now-self.last >= 220*MS:
                    self.archive()
                    self.reset()
        sock.sendall(AUDIO+ZERO)
        self.tx += 1

    def run(self, sock):
        due = NS()
        while NS()-self.zero < 298_000*MS:
            now = NS()
            if now >= due:
                self.slip = max(self.slip, now-due)
                self.output(sock, now)
                due = max(due+TICK, now+TICK//2)
            if select.select([sock], [], [], max(0, (due-NS())/1e9))[0]:
                kind, raw = packet(sock)
                if kind == 0:
                    return
                if kind == 0x10:
                    self.feed(raw, NS())
                elif kind != 0x03:
                    raise ValueError('unexpected packet type')
        raise TimeoutError('test timeout')

    def report(self, reason):
        self.archive()
        complete = (reason in ('closed','hangup') and len(self.replies)==len(self.prompts)+1
                    and all(item.get('caller_end_ms') is not None for item in self.replies[:-1]))
        return dict(complete=complete, end=reason, requested=self.count,
                    interrupted=len(self.measurements), replies=self.replies,
                    interruptions=self.measurements, tx_frames=self.tx,
                    rx_frames=self.rx, max_tx_lateness_ms=ms(self.slip),
                    received_within_500ms=bool(self.count and complete and len(self.measurements)==self.count
                    and all(m['within_500ms'] for m in self.measurements)))


def receive(sock, count):
    sock.settimeout(1.0)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    kind, uid = packet(sock)
    if kind != 1 or len(uid) != 16:
        raise ValueError('expected UUID')
    folder = ROOT/('probe52-'+uid.hex())
    if (folder.is_symlink() or not folder.is_dir() or folder.stat().st_uid != os.getuid()
            or folder.stat().st_mode & 0o077 or (folder/'timing.json').exists()):
        raise ValueError('unauthorized probe')
    trial = Probe(folder, count)
    reason = 'hangup'
    try:
        trial.run(sock)
    except (EOFError, ConnectionError):
        reason = 'closed'
    except (TimeoutError, ValueError, OSError) as exc:
        reason = type(exc).__name__
    result = trial.report(reason)
    with (folder/'timing.json').open('x') as out:
        json.dump(result, out, indent=2)
    print(json.dumps({k:v for k,v in result.items() if k != 'replies'}), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--interruptions', type=int, choices=range(11), default=2)
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    with socket.socket() as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(('127.0.0.1', 19053))
        listener.listen(2)
        print('PROBE_READY', flush=True)
        while True:
            with listener.accept()[0] as sock:
                try:
                    receive(sock, args.interruptions)
                except (OSError, EOFError, ValueError) as exc:
                    print('Probe refused', type(exc).__name__, flush=True)
            if args.once:
                return


if __name__ == '__main__':
    main()
