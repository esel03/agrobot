#!/usr/bin/python3 -IB
"""A single, server-originated campaign call. Only technical status goes to AGI."""
from array import array
import io
import os
from pathlib import Path
import re
import signal
import socket
import struct
import sys
import tempfile
import time
import wave

RUN = Path('/run/agrobot-voice')
SERVICE = RUN / 'phone52.sock'
SIZE = struct.Struct('!I')
RATE = 8000
MAX_UTTERANCE = 15
MAX_ANSWER = 90
FRAME_LIMIT = MAX_ANSWER * RATE * 2 + 4096
MAX_TURNS = 48


class Hangup(Exception):
    pass


def hangup(*_):
    raise Hangup


def command(line):
    print(line, flush=True)
    raw = sys.stdin.buffer.readline(2048)
    if not raw or raw.startswith(b'HANGUP'):
        raise Hangup
    found = re.match(rb'200 result=(-?[0-9]+)(?:\s|$)', raw)
    if not found:
        raise ValueError('AGI command rejected')
    value = int(found[1])
    if value < 0:
        raise Hangup
    return value


def read_id():
    if len(sys.argv) != 2 or not re.fullmatch('[a-f0-9]{32}', sys.argv[1]):
        raise ValueError('call id')
    for _ in range(100):
        line = sys.stdin.buffer.readline(4096)
        if not line:
            raise Hangup
        if not line.strip():
            return sys.argv[1]
    raise ValueError('AGI environment')


def read_exact(conn, n):
    raw = bytearray()
    while len(raw) < n:
        part = conn.recv(n - len(raw))
        if not part:
            raise EOFError
        raw.extend(part)
    return bytes(raw)


def receive(conn):
    size, = SIZE.unpack(read_exact(conn, SIZE.size))
    if not 1 <= size <= FRAME_LIMIT:
        raise ValueError('frame size')
    raw = read_exact(conn, size)
    if raw == b'X':
        return b'X', b''
    if raw[:1] not in (b'P', b'F'):
        raise ValueError('frame type')
    return raw[:1], decode(raw[1:], MAX_ANSWER)


def send(conn, raw):
    conn.sendall(SIZE.pack(len(raw)) + raw)


def decode(raw, limit):
    with wave.open(io.BytesIO(raw), 'rb') as src:
        n = src.getnframes()
        if (src.getnchannels() != 1 or src.getframerate() != RATE or src.getsampwidth() != 2
                or src.getcomptype() != 'NONE' or not 1 <= n <= RATE * limit):
            raise ValueError('unsupported audio')
        audio = src.readframes(n)
        if len(audio) != 2 * n:
            raise ValueError('truncated audio')
        return audio


def encode(audio):
    output = io.BytesIO()
    with wave.open(output, 'wb') as dst:
        dst.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        dst.writeframes(audio)
    return output.getvalue()


def play(audio):
    with tempfile.TemporaryDirectory(prefix='speak52-', dir=RUN) as directory:
        stem = Path(directory) / 'answer'
        stem.with_suffix('.wav').write_bytes(encode(audio))
        if command(f'STREAM FILE {stem} ""') != 0:
            raise Hangup


def has_voice(audio):
    samples = array('h', audio)
    if sys.byteorder == 'big':
        samples.byteswap()
    # Ignore all-silent 20 ms frames, isolated clicks and negligible line noise.
    return sum(sum(abs(x) for x in samples[i:i+160]) >= 85 * 160
               for i in range(0, len(samples), 160)) >= 4


def record():
    # The PBX waits for one second of trailing silence. Initially quiet callers
    # get several chances before the dialogue is told nobody spoke.
    start = time.monotonic()
    while time.monotonic() - start < 5:
        with tempfile.TemporaryDirectory(prefix='listen52-', dir=RUN) as directory:
            stem = Path(directory) / 'question'
            key = command(f'RECORD FILE {stem} wav "#*" {MAX_UTTERANCE * 1000} 0 s=1')
            if key == ord('*'):
                raise Hangup
            path = stem.with_suffix('.wav')
            if not path.is_file() or path.stat().st_size <= 44:
                return b'SILENCE'
            if path.stat().st_size > (MAX_UTTERANCE + 1) * RATE * 2 + 4096:
                raise ValueError('oversized input')
            audio = decode(path.read_bytes(), MAX_UTTERANCE + 1)[:2 * RATE * MAX_UTTERANCE]
        if has_voice(audio):
            return encode(audio)
        if key == ord('#'):
            break
    return b'SILENCE'


def run():
    call_id = read_id()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as conn:
        conn.settimeout(45)
        conn.connect(str(SERVICE))
        send(conn, call_id.encode('ascii'))
        try:
            for _ in range(MAX_TURNS):
                action, audio = receive(conn)
                if action == b'X':
                    return 'closed'
                play(audio)
                del audio
                if action == b'F':
                    return 'complete'
                send(conn, record())
            return 'limit'
        finally:
            try:
                conn.settimeout(0.25)
                send(conn, b'END')
            except OSError:
                pass


def main():
    os.umask(0o077)
    for signum in (signal.SIGHUP, signal.SIGTERM, signal.SIGALRM):
        signal.signal(signum, hangup)
    signal.alarm(298)
    try:
        try:
            status = run()
        except Hangup:
            return
        except Exception:
            status = 'error'
        command('SET VARIABLE AG52_STATUS ' + status)
    except (Hangup, OSError, ValueError):
        pass


if __name__ == '__main__':
    main()
