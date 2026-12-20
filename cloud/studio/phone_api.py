"""Common dialogue lifecycle and audio conversion for browser calls."""
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from threading import Event
from zoneinfo import ZoneInfo
from pathlib import Path
import audioop, hashlib, io, re, secrets, socket, wave

from agrobot.api_campaigns import Conflict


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
        raise NotImplementedError
