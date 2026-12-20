from pathlib import Path
import time,os,subprocess,sys,stat,secrets,runpy,fcntl,hashlib,shutil,resource,signal
base=Path('/run/agrobot-web52')
sales='--sales' in sys.argv
bench='--bench' in sys.argv or sales
probe='--probe' in sys.argv or bench
model14='--14b' in sys.argv
slots=3
model_name='Qwen3-14B-Q4_K_M' if model14 else 'Qwen3-4B-Q4_K_M'
digest='500a8806e85ee9c83f3ae08420295592451379b4f8cf2d0f41c15dffeb6b81f0' if model14 else '7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5'
store=base/('lab' if probe else 'private')
release=base/'release'
info={"revision":"c4a742a2ffeb2929f77e995f463781feebd53a65","run":"20261220-084713-328774","web":"2b31642f35a242b12c37f5d04e031c6743fd71f5771c9ad5156dd0e25760e812","source":"ba2949e5ced8395101d5c4719d21ab1ce24ff278e890a75c33ad37a047b85b66","studio_remote.py":"663e391818236577ab772cda4d634ec142b83a993a3b7f4c7ab43fa77f9fd714","studio_engine.py":"25e837f01e0cdbef683a1bdbe1c1817183266b116bc6bac71019058ce547f00a"}
os.umask(0o077)
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
for name in ['studio_remote.py','studio_engine.py']:
    assert hashlib.sha256((base/name).read_bytes()).hexdigest()==info[name]
remote=runpy.run_path(str(base/'studio_remote.py'))
print("Verifying stage 52",flush=True)
data=remote['snapshot'](info)
class Health:
    def check(self): pass
if model14:
    del remote['MODELS']['models/Qwen3-4B-Q4_K_M.gguf']
    remote['MODELS']['models/'+model_name+'.gguf']=digest
remote['verify_models'](Health())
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
# Overlay the published studio only after verifying the immutable stage 52 snapshot.
STUDIO_SHA256 = """
aa496d4eb4ce31fe36dc640478d638400ce552040a70de3c303245ee1cd6a25d  api_reports.py
d6e4d8b25d9f742f2e895b131dca17d1136a01aa20290925ec31b897fca2ccc8  call_statistics.py
808d6a956e6440773dc1d5908b459a88c30f7b3c4d0f07424e4976267382a42f  evidence.py
7832d742d3dcec2f352fa263c19e89e1def23238396af872123419fdde1a34cd  web.py
e314dbcc0c4e21f04322468f3d6ffa33a75c57a56b7a33e205943b32049135ad  ui_fonts.py
7cfcf18a2f7f86f34d96c79b5abdbecf74e3a081f043ea4e900fa27d95819fe6  static/index.html
17377632e6e6dd5fd32dfa02598ff14e377313fb09309c1460d2d492ff48dbf2  static/app.js
2242c8f1cb5f7d20defa4f5a8370f7167d26d9558f419266ebf88f9c897f12e6  static/style.css
"""
STUDIO_FILES = {name: digest for digest, name in (line.split() for line in STUDIO_SHA256.strip().splitlines())}
for name, expected in STUDIO_FILES.items():
    path=release/'studio'/name
    payload=path.read_bytes()
    if hashlib.sha256(payload).hexdigest()!=expected:
        raise ValueError('Studio file changed: '+name)
    data[name]=payload
web=data['web.py'].decode()
assert web.count('    return app\n')==1
web=web.replace('    return app\n','    from .phone_api import install\n    install(app,service,studio)\n    return app\n')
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
work=store/'sandbox'
work.mkdir(mode=0o700)
ticket=store/'entry'
proc=None
def stop(*unused):
    raise SystemExit(0)
try:
    (work/'run').mkdir(mode=0o700)
    for name,payload in data.items():
        dest=work/'agrobot'/name
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(payload)
    engine=(base/'studio_engine.py').read_text()
    engine=engine.replace("Qwen3-4B-Q4_K_M.gguf",model_name+".gguf")
    if not probe:
        engine=engine.replace("private = Path('/tmp/studio')","private = Path('/campaign_db')").replace('private.mkdir(mode=0o700)','private.mkdir(mode=0o700,exist_ok=True)')
    (work/'engine.py').write_text(engine)
    args=remote['runtime'](work)
    login=secrets.token_hex(32).encode()
    mount=['--ro-bind','/run/agrobot-call52','/phone']
    if probe:
        mount+=['--ro-bind',release/'asterisk/probe52.conf','/phone_probe']
    else:
        mount+=['--bind',store/'state','/campaign_db']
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
        remote['clean'](info)
        assert (work/'run/sock').is_socket()
        ticket.write_bytes(login)
        del login
        print("STUDIO_READY_STOCK",flush=True)
    opened=proc.stdout.readline().strip()
    assert opened==b'STUDIO_OPENED'
    ticket.unlink(missing_ok=True)
    print("STUDIO_OPENED",flush=True)
    for event in proc.stdout:
        if event.startswith((b'Test turn ',b'Phone exception ')):
            print(event[:250].decode().strip(),flush=True)
    sys.exit(proc.wait())
finally:
    if proc and proc.poll() is None:
        proc.terminate()
        try: proc.wait(timeout=5)
        except subprocess.TimeoutExpired: proc.kill()
    ticket.unlink(missing_ok=True)
    shutil.rmtree(work)
