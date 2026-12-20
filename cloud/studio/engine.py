"""Private application inside the unshared network and PID namespaces."""
import asyncio
import os
from pathlib import Path
import secrets
import socket
import sys
import time

import uvicorn
from starlette.requests import Request, HTTPConnection
from starlette.responses import HTMLResponse, Response

BASE = Path('/srv/agrobot')
SPRINT = BASE / 'sprint-20261220'
HOST = '127.0.0.1:8765'
ORIGIN = 'http://' + HOST
SOCK = '/ipc/sock'
DEMO = Path('/public_demo')
COOKIE = 'agrobot_owner_session'
SECURE = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
          'Cross-Origin-Resource-Policy': 'same-origin', 'X-Content-Type-Options': 'nosniff'}
GATE = """<!doctype html><html lang="ru"><meta charset="utf-8">
<title>Агробот · Закрытая студия</title>
<p id="info">Откройте одноразовую ссылку из окна запуска студии.</p>
<script nonce="NONCE">
(async () => {
  const key = location.hash.slice(1);
  if (!key) return;
  history.replaceState(null, '', '/');
  if (!/^[a-f0-9]{64}$/.test(key)) return;
  const r = await fetch('/_enter', {method:'POST', headers:{'Content-Type':'text/plain'}, body:key});
  if (r.ok) location.replace('/');
  else document.getElementById('info').textContent='Ссылка больше не действует. Перезапустите студию.';
})();
</script></html>"""


def restricted(app, ticket):
    if ticket is None and not (DEMO.is_dir() and getattr(app.state, 'public_demo', False)):
        raise RuntimeError('The private workspace requires owner authentication')
    cookie = secrets.token_hex(32)
    expires = time.monotonic() + 180
    used = False

    async def guard(scope, receive, send):
        nonlocal used
        if scope['type'] == 'lifespan':
            return await app(scope, receive, send)
        if scope['type'] == 'websocket':
            ws = HTTPConnection(scope)
            if (ws.client and ws.client.host == '127.0.0.1'
                    and ws.url.path == '/phone-test/ws' and not ws.url.query
                    and ws.headers.getlist('host') == [HOST]
                    and ws.headers.getlist('origin') == [ORIGIN]):
                return await app(scope, receive, send)
            return await send({'type': 'websocket.close', 'code': 1008})
        req = Request(scope, receive)
        headers = req.headers
        reject = Response(status_code=403, headers=SECURE)
        if (not req.client or req.client.host != '127.0.0.1'
                or headers.getlist('host') != [HOST]
                or headers.get('origin') not in (None, ORIGIN)):
            return await reject(scope, receive, send)
        # Only the explicitly mounted, isolated demonstration workspace is public.
        if ticket is None:
            if req.url.path == '/_enter':
                return await reject(scope, receive, send)
            return await app(scope, receive, send)
        # Public receiver only. Studio, campaign API and operations still require the owner.
        if req.method in ('GET', 'HEAD') and req.url.path in {
                '/phone-test/', '/phone-test/phone.css', '/phone-test/phone.js', '/phone-test/audio.js',
                '/phone-test/geist-latin-wght-normal.woff2', '/phone-test/geist-cyrillic-wght-normal.woff2',
                '/phone-test/geist-mono-latin-wght-normal.woff2', '/phone-test/geist-mono-cyrillic-wght-normal.woff2'}:
            return await app(scope, receive, send)
        if req.url.path == '/_enter':
            if (not used and time.monotonic() < expires and req.method == 'POST'
                    and headers.get('origin') == ORIGIN and headers.get('content-type') == 'text/plain'
                    and headers.get('content-length') == '64' and 'transfer-encoding' not in headers):
                candidate = await req.body()
                if not used and time.monotonic() < expires and secrets.compare_digest(candidate, ticket):
                    used = True
                    print('STUDIO_OPENED', flush=True)
                    answer = Response(status_code=204, headers=SECURE)
                    answer.set_cookie(COOKIE, cookie, path='/', httponly=True, samesite='strict')
                    return await answer(scope, receive, send)
            return await reject(scope, receive, send)
        if used and secrets.compare_digest(req.cookies.get(COOKIE, '').encode(), cookie.encode()):
            return await app(scope, receive, send)
        if req.method == 'GET' and req.url.path == '/':
            nonce = secrets.token_hex(16)
            policy = ("default-src 'none'; script-src 'nonce-" + nonce + "'; connect-src 'self'; "
                      "frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            return await HTMLResponse(GATE.replace('NONCE', nonce),
                                      headers={**SECURE, 'Content-Security-Policy': policy})(scope, receive, send)
        return await reject(scope, receive, send)

    return guard


def application():
    if {name for _, name in socket.if_nameindex()} != {'lo'} or any(
            Path(path).exists() for path in ('/srv/agrobot/code', '/srv/agrobot/github', '/home', '/root/.ssh',
                                              '/srv/agrobot/.ssh', '/srv/agrobot/jobs', '/run/user')):
        raise RuntimeError('isolation')
    sys.path.insert(0, '/src')
    for environment in ('venv', 'voice/synth'):
        sys.path.append(str(BASE / environment / 'lib/python3.11/site-packages'))
    from agrobot.api_studio import LocalStudio
    from agrobot.web import create_app
    models = LocalStudio(qwen_path=BASE / 'models/Qwen3-4B-Q4_K_M.gguf',
                         whisper_path=BASE / 'models/whisper-large-v3',
                         voices={'Дмитрий': SPRINT / 'voices/ru_RU-dmitri-medium.onnx',
                                 'Ирина': BASE / 'voice/ru_RU-irina-medium.onnx'}, asr_workers=2)
    caps = models.capabilities()
    if (caps['operations'] is not False or caps['dial'] is not False or caps['asr_workers'] != 2 or
            not all(caps[k] is True for k in ('asr', 'llm', 'tts')) or set(caps['voices']) != {'Ирина', 'Дмитрий'}):
        raise RuntimeError('capabilities')
    private = Path('/tmp/studio')
    if DEMO.is_dir():
        if Path('/phone').exists() or Path('/campaign_db').exists() or not (DEMO/'session.sqlite').is_file():
            raise RuntimeError('Public sandbox isolation')
        demo = create_app(DEMO/'session.sqlite', owner_id='local', studio=models,
                          allow_training=True, allow_stock=True, executor=None)
        demo.state.public_demo = True
        return demo
    private.mkdir(mode=0o700)
    dual = None
    if Path('/policy.json').is_file():
        import json
        from agrobot.dual import Dual
        dual = Dual(private / 'session.sqlite', 'local', config=json.loads(Path('/policy.json').read_text()),
                    broker='/ipc/dual.sock')
    return create_app(private / 'session.sqlite', owner_id='local', studio=models, dual=dual,
                      allow_training=True, allow_stock=True, executor=None)


async def run():
    os.umask(0o077)
    ticket = sys.stdin.buffer.readline(66).strip()
    if DEMO.is_dir() and not ticket:
        ticket = None
    elif len(ticket) != 64 or DEMO.exists():
        raise RuntimeError('owner')
    app = application()
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as inner:
        inner.bind(('127.0.0.1', 0))
        port = inner.getsockname()[1]
        api = uvicorn.Server(uvicorn.Config(restricted(app, ticket), host='127.0.0.1', port=port,
            proxy_headers=False, ws='websockets-sansio', ws_max_size=2048, ws_max_queue=16,
            ws_per_message_deflate=False, access_log=False, log_level='error', timeout_keep_alive=15,
            timeout_graceful_shutdown=4, limit_concurrency=128))
        serving = asyncio.create_task(api.serve(sockets=[inner]))
        while not api.started:
            if serving.done():
                raise RuntimeError('server')
            await asyncio.sleep(.05)

        async def bridge(peer, channel):
            async def stream(reader, writer):
                while data := await reader.read(65536):
                    writer.write(data)
                    await writer.drain()
                if writer.can_write_eof():
                    writer.write_eof()

            outgoing = None
            try:
                local, outgoing = await asyncio.open_connection('127.0.0.1', port)
                async with asyncio.TaskGroup() as group:
                    group.create_task(stream(peer, outgoing))
                    group.create_task(stream(local, channel))
            finally:
                channel.close()
                if outgoing:
                    outgoing.close()

        async with await asyncio.start_unix_server(bridge, SOCK, backlog=64):
            os.chmod(SOCK, 0o600)
            print('STUDIO_READY_STOCK', flush=True)
            await serving


if __name__ == '__main__':
    asyncio.run(run())
