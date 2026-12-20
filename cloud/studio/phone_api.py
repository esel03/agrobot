"""Only the explicitly confirmed owner call uses the isolated PBX bridge."""
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from threading import RLock, Thread, Event
from zoneinfo import ZoneInfo
from pathlib import Path
import audioop, hashlib, io, re, secrets, socket, wave
from agrobot.api_campaigns import Conflict, version
from agrobot.api_studio import _publish_state
from agrobot.phone_dialogue import PhoneDialogue
from agrobot.phone_stream import Duplex

PATH='/phone/control'
PROBE=Path('/phone_probe').exists()
ROUTE='/api/campaigns/{cid}/iphone'
REASONS={b'BUSY':'Линия занята. Дождитесь окончания разговора.',
         b'OFFLINE':'Откройте Linphone и дождитесь регистрации, затем нажмите «Проверить».',
         b'VPN':'Включите WireGuard Agrobot и откройте Linphone. Затем нажмите «Проверить».',
         b'ERROR':'Нет связи с телефонным модулем. Повторите проверку.'}
LABELS={'starting':'Готовим голос и опубликованный сценарий…','ringing':'Вызов отправлен. Примите звонок в Linphone.',
        'connected':'Идёт разговор.', 'speaking':'Менеджер говорит. Вы можете перебить его.', 'listening':'Менеджер слушает.','processing':'Бот обрабатывает реплику…',
        'completed':'Разговор завершён.','stopping':'Завершаем звонок…','stopped':'Звонок остановлен.',
        'noanswer':'Абонент не ответил или отклонил вызов.','failed':'Не удалось продолжить разговор. Проверьте подключение и публикацию.',
        'timeout':'Вызов завершён по тайм-ауту.','idle':'Linphone подключён. Можно звонить.'}


def connect():
    chan=socket.socket(socket.AF_UNIX)
    chan.settimeout(6)
    try:
        chan.connect(PATH)
        return chan
    except Exception:
        chan.close()
        raise


def send(chan,data):
    if not 0<len(data)<=1700000:
        raise ValueError('Некорректная длина звука')
    chan.sendall(len(data).to_bytes(4,'big')+data)


def receive(chan):
    def take(n):
        buf=bytearray()
        while len(buf)<n:
            chunk=chan.recv(n-len(buf))
            if not chunk:
                raise EOFError
            buf.extend(chunk)
        return bytes(buf)
    size=int.from_bytes(take(4),'big')
    if not 0<size<=520000:
        raise ValueError('Ответ АТС непригоден')
    return take(size)


def line():
    try:
        with connect() as sock:
            send(sock,b'STATUS')
            result=receive(sock)
        if result==(b'PROBE' if PROBE else b'READY'):
            return ''
        return REASONS.get(result,REASONS[b'ERROR'])
    except (OSError,ValueError,EOFError):
        return REASONS[b'ERROR']


def narrow(data):
    with wave.open(io.BytesIO(data),'rb') as src:
        rate=src.getframerate()
        if (src.getsampwidth()!=2 or src.getnchannels()!=1 or not 8000<=rate<=48000
                or not 0<src.getnframes()<=rate*90):
            raise ValueError('Неверный формат речи')
        pcm=src.readframes(src.getnframes())
    buf=io.BytesIO()
    with wave.open(buf,'wb') as dst:
        dst.setparams((1,2,8000,0,'NONE',''))
        dst.writeframes(audioop.ratecv(pcm,2,1,rate,8000,None,1,1)[0])
    return buf.getvalue()


def command(body):
    cmd=body.get('command_id')
    if body.get('confirm') is not True or type(cmd)!=str or not re.fullmatch('[a-zA-Z0-9_-]{12,96}',cmd):
        raise ValueError('Подтвердите действие в интерфейсе')
    return cmd


def demo(service,cmd):
    # This operation never activates a queue or calls a contact.
    def key(kind):
        return hashlib.sha256((kind+cmd).encode()).hexdigest()[:32]
    manager=service.create_manager('Дмитрий','agro',command_id=key('manager'))
    mid=manager['id']
    campaign=service.create_campaign(mid,'Учебный звонок · цены зерна','agro',command_id=key('campaign'))
    cid=campaign['id']
    current=service.campaign(cid)
    if not current['published_version']:
        now=datetime.now(timezone.utc).replace(microsecond=0)
        period=now.astimezone(ZoneInfo(campaign['blocks']['delivery']['timezone'])).strftime('%Y-%m')
        left=(now-timedelta(hours=1)).isoformat()
        right=(now+timedelta(days=7)).isoformat()
        facts=(('кукуруза',14000),('пшеница',16000),('ячмень',12000))
        rows=['resource,period,price,unit,vat,basis,valid_from,valid_until']
        rows.extend(f'{name},{period},{price},₽/т,с НДС,самовывоз,{left},{right}' for name,price in facts)
        if current['knowledge_version']==campaign['knowledge_version']:
            source=campaign['blocks']['dialogue']['source_id']
            service.save_knowledge(cid,current['knowledge_version'],[dict(id=source,format='csv',
                                   commercial=True,content='\n'.join(rows))])
        current=service.campaign(cid)
        preview=service.preview(cid,current['version'],current['manager_version'])
        if not preview.get('token') or preview.get('errors'):
            raise Conflict('Не удалось проверить пример перед публикацией')
        service.publish(cid,preview['token'],key('publish'))
    return dict(mid=mid,cid=cid)


class Conversation:
    def __init__(self,cid,session):
        self.cid=cid
        self.id=secrets.token_hex(16)
        self.session=session
        self.status='starting'
        self.active=True
        self.stop=Event()
        self.sock=None
        self.turns=0
        self.kinds=[]
        self.facts=[]

    def close(self):
        if self.active:
            self.stop.set()
            self.status='stopping'
            if self.sock:
                with suppress(OSError):
                    self.sock.shutdown(socket.SHUT_RDWR)

    def call(self):
        state='failed'
        try:
            state=self._run()
        except TimeoutError:
            state='timeout'
        except (ConnectionError,EOFError):
            state='failed'
        except Exception as exc:
            import traceback
            print('Phone exception',type(exc).__name__,[(Path(x.filename).name,x.lineno)
                  for x in traceback.extract_tb(exc.__traceback__)[-5:]],flush=True)
        finally:
            with suppress(Exception):
                self.session.close()
            self.status='stopped' if self.stop.is_set() else state
            self.active=False

    def _run(self):
        stream=Duplex(self,narrow,PROBE)
        greeting=narrow(self.session.greeting())
        with connect() as sock:
            self.sock=sock
            if self.stop.is_set():
                return 'stopped'
            self.session._current()
            sock.settimeout(125)
            send(sock,(b'TEST ' if PROBE else b'DIAL ')+self.id.encode())
            if receive(sock)!=b'RINGING':
                return 'failed'
            self.status='ringing'
            message=receive(sock)
            if message!=b'ANSWER':
                return 'noanswer' if message==b'NOANSWER' else 'failed'
            self.session._current()
            return stream.exchange(sock,greeting)


def install(app,service,studio):
    lock=RLock()
    last={}
    recent={}
    current=None

    def snapshot(cid):
        c=service.campaign(cid)
        ver=c['published_version']
        reason,voice,sources='',None,[]
        if ver:
            try:
                view=_publish_state(service,cid,ver)
                voice=view['profile']['voice']
                src=c['published_source_id']
                if src and not view['blocks']['dialogue'].get('collect'):
                    with suppress(Conflict,PermissionError,ValueError):
                        catalog,_=studio.prices._catalog(service,cid,ver,src)
                        sources=[dict(id=src,name=src,rows=catalog['rows'])]
            except (Conflict,ValueError,PermissionError):
                reason='Публикация устарела. Проверьте и опубликуйте кампанию повторно.'
        else:
            reason='Сначала опубликуйте кампанию.'
        with lock:
            call=last.get(cid)
            active=bool(call and call.active)
            if not active and not reason:
                reason=REASONS[b'BUSY'] if current and current.active else line()
            status=call.status if call else 'idle'
            data=dict(available=not active and not reason, reason=reason, active=active, status=status,
                      message=LABELS[status], call_id=call.id if call else '', turns=call.turns if call else 0,
                      config_version=ver, manager_version=c['published_manager_version'], sources=sources,
                      voice=voice, probe=PROBE)
            if PROBE and call:
                data.update(result_kinds=list(call.kinds),facts=list(call.facts))
            return data

    @app.get(ROUTE)
    def info(cid:str):
        return snapshot(cid)

    @app.post(ROUTE)
    def start(cid:str,body:dict):
        nonlocal current
        cmd=command(body)
        if (set(body)-{'command_id','confirm','config_version','source_id','manager_version','check_stock'}
                or type(body.get('config_version'))!=int or type(body.get('manager_version'))!=int
                or body.get('source_id') is not None and type(body['source_id'])!=str
                or type(body.get('check_stock',False))!=bool):
            raise ValueError('Проверьте параметры звонка')
        with lock:
            if cmd in recent:
                if recent[cmd]!=(cid,body):
                    raise Conflict('Эта команда уже относится к другому звонку')
                return snapshot(cid)
            if current and current.active:
                raise Conflict(REASONS[b'BUSY'])
            check=snapshot(cid)
            if not check['available']:
                raise Conflict(check['reason'])
            version(check['config_version'],body['config_version'])
            version(check['manager_version'],body['manager_version'])
            src=body.get('source_id')
            if src is not None and src not in [s['id'] for s in check['sources']]:
                raise Conflict('Прайс не подтверждён для опубликованной кампании')
            session=PhoneDialogue(studio,service,cid,body['config_version'],source_id=src,
                                  check_stock=body.get('check_stock',False),manager_version=body['manager_version'])
            last[cid]=current=Conversation(cid,session)
            recent[cmd]=(cid,body)
            Thread(target=current.call,daemon=True).start()
            return snapshot(cid)

    @app.post(ROUTE+'/stop')
    def stop(cid:str,body:dict):
        with lock:
            call=last.get(cid)
            if set(body)!={'call_id'} or not call or call.id!=body['call_id']:
                raise Conflict('Проверьте активный звонок')
            call.close()
            return snapshot(cid)

    @app.post('/api/iphone/example')
    def example(body:dict):
        if set(body)!={'confirm','command_id'}:
            raise ValueError('Создание примера не принимает другие параметры')
        with lock:
            return demo(service,command(body))
