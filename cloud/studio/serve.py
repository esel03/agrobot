from pathlib import Path
from contextlib import ExitStack
import time,os,subprocess,sys,stat,secrets,runpy,fcntl,hashlib,shutil,resource,signal
base=Path('/run/agrobot-web52')
sales='--sales' in sys.argv
bench='--bench' in sys.argv or sales
probe='--probe' in sys.argv or bench
model14='--14b' in sys.argv
public_demo='--public-demo' in sys.argv
use_dual = '--dual-policy' in sys.argv
if use_dual and (public_demo or probe):
    raise ValueError('Second circuit is for private Studio only')
if public_demo and probe:
    raise ValueError('Public and internal test modes are mutually exclusive')
demo_state=Path('/srv/agrobot/browser-mvp')
slots=3
model_name='Qwen3-14B-Q4_K_M' if model14 else 'Qwen3-4B-Q4_K_M'
digest='500a8806e85ee9c83f3ae08420295592451379b4f8cf2d0f41c15dffeb6b81f0' if model14 else '7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5'
store=base/('public' if public_demo else 'lab' if probe else 'private')
release=Path(__file__).resolve().parent
root=release.parents[1]
os.umask(0o077)
resource.setrlimit(resource.RLIMIT_CORE,(0,0))

def snapshot():
    import json, re
    manifest=json.loads((root/'release.json').read_text())
    revision=manifest['revision']
    if not re.fullmatch('[a-f0-9]{40}',revision) or root.name!=revision:
        raise ValueError('Invalid release revision')
    data={}
    for name,digest in manifest['files'].items():
        if not re.fullmatch(r'(?:agrobot/(?:static/)?|cloud/studio/(?:asterisk/)?|телефон-тест/)[A-Za-z0-9_.-]+',name):
            raise ValueError('Unexpected release file')
        path=root/name
        if not path.is_file() or path.resolve()!=path or path.stat().st_size>2**20:
            raise ValueError('Invalid release path')
        payload=path.read_bytes()
        if hashlib.sha256(payload).hexdigest()!=digest:
            raise ValueError('Release file changed: '+name)
        if name.startswith('agrobot/'):
            data[name[8:]]=payload
    actual={str(f.relative_to(root)) for p in (root/'agrobot',release,root/'телефон-тест') for f in p.rglob('*') if f.is_file()}
    if actual!=set(manifest['files']) or 'web.py' not in data:
        raise ValueError('Incomplete release')
    return revision,data

revision,data=snapshot()
print('Agrobot Studio',revision,flush=True)
remote=runpy.run_path(str(release/'runtime.py'))
if model14:
    del remote['MODELS']['models/Qwen3-4B-Q4_K_M.gguf']
    remote['MODELS']['models/'+model_name+'.gguf']=digest
remote['verify_models']()
def change(module,old,new):
    content=data[module].decode()
    if content.count(old)!=1:
        raise ValueError('base source changed: '+module)
    data[module]=content.replace(old,new).encode()
change('qwen.py', 'def _prompt(request, *, compact=False):',
       'def _prompt(request, *, compact=False):\n    if request.get("_phone_turn") is True:\n        from .phone_chat import dialogue_prompt\n        return dialogue_prompt(request)')
change('qwen_schedule.py','SLOTS = 12','SLOTS = '+str(slots))
change('qwen.py',"MODEL = 'Qwen3-4B-Q4_K_M'",'MODEL = '+repr(model_name))
change('qwen.py',"WEIGHTS = '7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5'",'WEIGHTS = '+repr(digest))
change('api_studio.py','model.synthesize_wav(text, target, syn_config=SynthesisConfig(\n                        noise_scale=0.0, noise_w_scale=0.0, sentence_silence=0.20))',
       'from .phone_pronunciation import speak_wav\n                    speak_wav(model, text, target, profile)')
change('api_studio_prices.py', 'from threading import RLock', 'from threading import RLock\nfrom .phone_rephrase import price_readback')
change('api_studio_prices.py','def voice(self, service, cid, price_approval, request_id, studio_session=None):',
       'def voice(self, service, cid, price_approval, request_id, studio_session=None, *, repeat=0):')
change('api_studio_prices.py', "text=answer['text'], campaign_id=cid",
       'text=price_readback(answer, data, repeat), campaign_id=cid')
print('Verified model and slots',model_name,slots,flush=True)
if sales:
    for test in ('sales_probe.py','routed_probe.py','character_probe.py','card_probe.py','neutral_probe.py'):
        data[test]=(release/test).read_bytes()
elif bench:
    data['compare_calls.py']=(release/'compare_calls.py').read_bytes()
    data['card_probe.py']=(release/'card_probe.py').read_bytes()
for name in ['phone_chat.py','phone_api.py','phone_dialogue.py','phone_stream.py','phone_pronunciation.py','phone_rephrase.py']:
    data[name]=(release/name).read_bytes()
phone=root/'телефон-тест'
data['handsets.py']=(phone/'app.py').read_bytes()
for name in ('index.html','phone.css','audio.js','phone.js'):
    data['handset/'+name]=(phone/name).read_bytes()
web=data['web.py'].decode()
assert web.count('    return app\n')==1
web=web.replace('    return app\n',
                '    from .handsets import install as install_phones\n    install_phones(app,service,studio)\n    return app\n')
if sales:
    web=web.replace('    return app\n','''    from . import sales_probe, routed_probe, character_probe, card_probe, neutral_probe
    results = []
    for suite in (sales_probe, neutral_probe, routed_probe, character_probe, card_probe):
        group = Reports(Path(db_path).with_name(suite.__name__+".sqlite"),owner_id,dids=dids,lines=lines,skills=skills)
        group.voices = service.voices
        group.stock = None
        results.append(suite.run(studio,group))
    raise SystemExit(0 if all(value.get("ok") for value in results) else 1)
''')
elif bench:
    web=web.replace('    return app\n','    from .compare_calls import run\n    from .card_probe import run as card_run\n    cards = Reports(Path(db_path).with_name("card.sqlite"), owner_id, dids=dids, lines=lines, skills=skills)\n    cards.voices = service.voices\n    cards.stock = None\n    card_run(studio,cards)\n    run(studio,service)\n    raise SystemExit(0)\n')
data['web.py']=web.encode()
print('Phone overlay',hashlib.sha256(b''.join(data[x] for x in sorted(data))).hexdigest(),flush=True)
if '--check' in sys.argv:
    for name,payload in data.items():
        if name.endswith('.py'):
            compile(payload,name,'exec')
    if b'/statistics' not in data['web.py'] or b'install_phones(app,service,studio)' not in data['web.py']:
        raise RuntimeError('Missing studio endpoints')
    print('Release and models verified',len(data),flush=True)
    raise SystemExit(0)
work=store/'sandbox'
work.mkdir(mode=0o700)
ticket=store/'entry'
proc=None
providers=ExitStack()
def stop(*unused):
    raise SystemExit(0)
try:
    (work/'run').mkdir(mode=0o700)
    for name,payload in data.items():
        dest=work/'agrobot'/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(payload)
    engine=(release/'engine.py').read_text()
    engine=engine.replace("Qwen3-4B-Q4_K_M.gguf",model_name+".gguf")
    if not probe and not public_demo:
        engine=engine.replace("private = Path('/tmp/studio')","private = Path('/campaign_db')").replace('private.mkdir(mode=0o700)','private.mkdir(mode=0o700,exist_ok=True)')
    (work/'engine.py').write_text(engine)
    args=remote['runtime'](work)
    login=b'' if public_demo else secrets.token_hex(32).encode()
    mount=['--ro-bind','/run/agrobot-handsets','/handsets']
    if public_demo:
        db=demo_state/'session.sqlite'
        if db.resolve()!=db or not db.is_file() or db.stat().st_nlink!=1 or db.stat().st_uid!=os.getuid():
            raise ValueError('Missing isolated demo database')
        mount+=['--bind',demo_state,'/public_demo']
    elif not probe:
        mount+=['--bind',store/'state','/campaign_db']
    if use_dual:
        import json
        config=Path(sys.argv[sys.argv.index('--dual-policy')+1])
        if (not config.is_absolute() or config.resolve(strict=True)!=config or not config.is_file()
                or config.stat().st_uid!=os.getuid() or config.stat().st_mode & 0o077
                or config.stat().st_size>131072):
            raise ValueError('Use a private policy file')
        sys.path.insert(0,str(work))
        from agrobot.dual_broker import broker
        policy=json.loads(config.read_text())
        if set(policy)-{'owner','mode','synthetic','approved','version','operations','campaigns','vocabulary'}:
            raise ValueError('Unexpected policy values')
        if not (store/'state'/'session.sqlite').is_file():
            raise ValueError('Create the private Studio database before enabling the second circuit')
        providers.enter_context(broker(work/'run'/'dual.sock',store/'state'/'session.sqlite',policy,
                                       sys.stdin.buffer.readline(256).decode().strip()))
        (work/'dual.json').write_text(json.dumps(policy,allow_nan=False))
        mount+=['--ro-bind',work/'dual.json','/policy.json']
    if bench:
        mount+=['--ro-bind',release/'compare_calls.py','/bench52']
        samples = base/'fixed52'
        mount+=['--ro-bind' if model14 else '--bind',samples,'/reference52']
    index=args.index('--chdir')
    args[index:index]=mount
    fd=os.open('/srv/agrobot/jobs/gpu.lock',os.O_RDWR|os.O_NOFOLLOW)
    with os.fdopen(fd,'r+b') as gpu:
        assert stat.S_ISREG(os.fstat(fd).st_mode) and os.fstat(fd).st_uid==os.getuid()
        fcntl.flock(fd,fcntl.LOCK_EX)
        print("Loading GPU models",flush=True)
        proc=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=None if probe else subprocess.DEVNULL,bufsize=0)
        signal.signal(signal.SIGTERM,stop)
        proc.stdin.write(login+b'\n')
        proc.stdin.close()
        if bench:
            for event in proc.stdout:
                if event.startswith(b'BENCH_52'):
                    print(event[:4096].decode().strip(),flush=True)
            sys.exit(proc.wait())
        ready=proc.stdout.readline().strip()
        while ready and ready!=b'STUDIO_READY_STOCK':
            ready=proc.stdout.readline().strip()
        assert ready==b'STUDIO_READY_STOCK', (ready,proc.poll())
        if snapshot()[0]!=revision: raise RuntimeError('Release changed during startup')
        assert (work/'run/sock').is_socket()
        if not public_demo:
            ticket.write_bytes(login)
        del login
        print("STUDIO_READY_STOCK",flush=True)
    if not public_demo:
        opened=proc.stdout.readline().strip()
        assert opened==b'STUDIO_OPENED'
        ticket.unlink(missing_ok=True)
        print("STUDIO_OPENED",flush=True)
    else:
        print("PUBLIC_DEMO_READY",flush=True)
    for event in proc.stdout:
        if event.startswith((b'Test turn ',b'Phone exception ')):
            print(event[:250].decode().strip(),flush=True)
    sys.exit(proc.wait())
finally:
    if proc and proc.poll() is None:
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.kill()
    providers.close()
    ticket.unlink(missing_ok=True)
    shutil.rmtree(work)
