#!/usr/bin/python3 -IB
"""One temporary Local-channel test peer. It never dials or touches a SIP endpoint."""
import os
from pathlib import Path
import runpy
import select
import signal
import sys
import time

# Use the same strict WAV envelope as the actual AGI. EAGI supplies received
# signed-linear little-endian 8 kHz mono frames on fd 3 without a media server.
api = runpy.run_path(str(Path(__file__).with_name('phone_agi.py')))
Hangup = api['Hangup']
command, read_id = api['command'], api['read_id']
decode, encode, has_voice = api['decode'], api['encode'], api['has_voice']
RATE = api['RATE']


def listen(path):
    audio = bytearray()
    heard = False
    last_frame = last_sound = time.monotonic()
    try:
        while len(audio) < 2 * RATE * 95:
            now = time.monotonic()
            if heard:
                # A Local channel normally sends no more frames when the other
                # side finishes STREAM FILE. Also tolerate PBX-generated silence.
                if now - last_frame > 0.22 or now - last_sound > 1.25:
                    return
            elif now - last_sound > 45:
                raise TimeoutError
            if not select.select([3], [], [], 0.05)[0]:
                continue
            chunk = os.read(3, 8192)
            if not chunk:
                raise Hangup
            audio.extend(chunk)
            last_frame = time.monotonic()
            if has_voice(audio[-3200:]):
                heard = True
                last_sound = last_frame
            if not heard and len(audio) > 16000:
                del audio[:-8000]
        raise TimeoutError
    finally:
        if heard and len(audio) >= 1600:
            with path.open('xb') as f:
                f.write(encode(bytes(audio[:len(audio) // 2 * 2])))


def load(path):
    if path.stat().st_size > 244096 or not path.is_file() or path.is_symlink():
        raise ValueError
    samples = decode(path.read_bytes(), 15)
    if not has_voice(samples):
        raise ValueError
    # Send silence down the real media channel so Asterisk's RECORD FILE
    # detects the end of the question just as it does with a softphone.
    return samples + b'\0' * int(RATE * 2 * 1.15)


def run():
    call_id = read_id()
    folder = api['RUN'] / ('probe52-' + call_id)
    if (folder.is_symlink() or folder.stat().st_uid != os.getuid()
            or folder.stat().st_mode & 0o077):
        raise ValueError
    prompts = []
    for index in range(1, 13):
        path = folder / f'{index}.wav'
        if not path.exists():
            break
        prompts.append(load(path))
    if not prompts:
        raise ValueError
    os.fstat(3)
    command('ANSWER')
    for index, prompt in enumerate(prompts):
        listen(folder / f'reply-{index}.wav')
        api['play'](prompt)
    listen(folder / f'reply-{len(prompts)}.wav')


if __name__ == '__main__':
    os.umask(0o077)
    for signum in (signal.SIGHUP, signal.SIGTERM, signal.SIGALRM):
        signal.signal(signum, api['hangup'])
    signal.alarm(298)
    try:
        run()
    except Hangup:
        pass
    except Exception:
        sys.exit(1)
