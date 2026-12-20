"""Bridge exactly one owner-requested call to a single registered device, never an arbitrary dial string."""
from concurrent.futures import ThreadPoolExecutor
import fcntl, os, pwd, re, select, shutil, socket, struct, subprocess, sys, threading, time
from pathlib import Path

BASE = Path('/run/agrobot-call52')
VOICE = Path('/run/agrobot-voice')
PROBE = '--probe' in sys.argv
SIP = pwd.getpwnam('asterisk')
APP = pwd.getpwnam('agrobot')
LIMIT = 1700000
guard = threading.Lock()
busy = threading.Lock()
sessions = {}
seen = set()
wg_lock = threading.Lock()


def monitor():
    # Only this child retains permission to read WG state. It accepts a single fixed operation.
    parent, child = socket.socketpair()
    if os.fork() == 0:
        parent.close()
        while child.recv(1) == b'?':
            try:
                rows = subprocess.check_output(['/usr/bin/wg','show','avwg0','latest-handshakes'],
                        timeout=2, stderr=subprocess.DEVNULL).splitlines()
                valid = len(rows) == 1 and 0 <= time.time()-int(rows[0].split()[1]) < 185
            except Exception:
                valid = False
            child.sendall(b'1' if valid else b'0')
        os._exit(0)
    child.close()
    parent.settimeout(4)
    os.setgroups([SIP.pw_gid])
    os.setgid(APP.pw_gid)
    os.setuid(SIP.pw_uid)
    assert os.geteuid() == SIP.pw_uid
    return parent


def cli(line):
    return subprocess.check_output(['/usr/sbin/asterisk','-C','/etc/agrobot-sip/asterisk.conf','-rx',line],
            stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=5,text=True)


def ready():
    result=cli('core show channels count')
    if not re.search(r'(?m)^0 active channels\s*$',result):
        return b'BUSY'
    if PROBE:
        return b'READY'
    with wg_lock:
        wg.sendall(b'?')
        if wg.recv(1) != b'1':
            return b'VPN'
    # Pin a single deployment-specific address. No user-provided destination.
    from ipaddress import IPv4Address
    try:
        peer = str(IPv4Address(os.environ.get('AGROBOT_PHONE_PEER', '')))
    except ValueError:
        return b'OFFLINE'
    hits = [line.split() for line in cli('pjsip show endpoint 1001').splitlines()
            if re.match(r'\s*Contact:\s+1001/sip:',line)]
    if not (len(hits)==1 and len(hits[0])>=4 and peer and re.search('@'+re.escape(peer)+r'[:;]',hits[0][1])
            and hits[0][3]=='Avail'):
        return b'OFFLINE'
    return b'READY'


def exact(conn,n):
    buf=bytearray()
    while len(buf)<n:
        chunk=conn.recv(n-len(buf))
        if not chunk:
            raise EOFError
        buf.extend(chunk)
    return bytes(buf)


def read(conn,limit=LIMIT):
    length=int.from_bytes(exact(conn,4),'big')
    if not 0 < length <= limit:
        raise ValueError
    return exact(conn,length)


def send(conn,data):
    if not 0 < len(data) <= LIMIT:
        raise ValueError
    conn.sendall(len(data).to_bytes(4,'big')+data)


def hangup(cid):
    for line in cli('core show channels concise').splitlines():
        channel=line.partition('!')[0]
        if re.fullmatch(r'Local/'+cid+r'@agrobot-(?:owner52|probe52)-[a-fA-F0-9]+;[12]',channel):
            cli('channel request hangup '+channel)


class Session:
    def __init__(self):
        self.open=threading.Event()
        self.closed=threading.Event()
        self.media=None

    def execute(self,conn,cid):
        started=time.monotonic()
        context='agrobot-probe52' if PROBE else 'agrobot-owner52'
        if PROBE:
            folder=VOICE/('probe52-'+cid)
            folder.mkdir(mode=0o700)
            for path in Path('/run/agrobot-web52/questions').glob('[0-9]*.wav'):
                shutil.copyfile(path,folder/path.name)
        cli('channel originate Local/'+cid+'@'+context+'/n extension '+cid+'@agrobot-dialogue52')
        send(conn,b'RINGING')
        while not self.open.wait(.25):
            if time.monotonic()-started>37:
                send(conn,b'NOANSWER')
                return
            if select.select([conn],[],[],0)[0]:
                return
            if time.monotonic()-started>1 and not any(
                   s.startswith('Local/'+cid+'@') for s in cli('core show channels concise').splitlines()):
                send(conn,b'NOANSWER')
                return
        # Switch the authenticated control stream to AudioSocket framing.
        # Asterisk and the dialog see the same 8 kHz samples in both directions.
        self.media.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        self.media.settimeout(.35)
        conn.settimeout(.35)
        send(conn,b'ANSWER')
        while time.monotonic()-started < 335:
            peers=select.select([self.media,conn],[],[],5)[0]
            if not peers:
                return
            for src in peers:
                dst=conn if src is self.media else self.media
                head=exact(src,3)
                kind,n=struct.unpack('!BH',head)
                if (kind,n)==(0,0):
                    dst.sendall(head)
                    return
                if src is conn:
                    if (kind,n)!=(0x10,320):
                        raise ValueError
                elif not ((kind==0x10 and 0<n<=4096 and not n%2) or (kind==3 and n==1)):
                    raise ValueError
                dst.sendall(head+exact(src,n))


def handle(conn,media):
    with conn:
        conn.settimeout(100 if media else 12)
        if media:
            conn.settimeout(2)
            if conn.getpeername()[0]!='127.0.0.1' or exact(conn,3)!=b'\x01\x00\x10':
                return
            key=exact(conn,16).hex()
            with guard:
                call=sessions.get(key)
                if call is None or call.media is not None:
                    return
                call.media=conn
                call.open.set()
            call.closed.wait(315)
            return
        _,uid,_=struct.unpack('3i',conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        if uid!=APP.pw_uid:
            return
        msg=read(conn,96)
        if msg==b'STATUS':
            result=b'BUSY' if busy.locked() else ready()
            send(conn,b'PROBE' if PROBE and result==b'READY' else result)
            return
        prefix=b'TEST ' if PROBE else b'DIAL '
        if not re.fullmatch(prefix+rb'[a-f0-9]{32}',msg) or not busy.acquire(False):
            send(conn,b'BUSY')
            return
        cid=msg[5:].decode('ascii')
        call=Session()
        try:
            with open('/run/agrobot-voice-dial.lock','r+b') as fd:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                result=ready()
                if result!=b'READY' or cid in seen:
                    send(conn,result if result!=b'READY' else b'REPLAY')
                    return
                seen.add(cid)
                with guard:
                    sessions[cid]=call
                try:
                    conn.settimeout(100)
                    call.execute(conn,cid)
                finally:
                    with guard:
                        sessions.pop(cid,None)
                    call.closed.set()
                    hangup(cid)
        finally:
            busy.release()


def loop(sock,is_media):
    with ThreadPoolExecutor(max_workers=6) as pool:
        while True:
            conn,_=sock.accept()
            pool.submit(safely,conn,is_media)


def safely(conn,is_media):
    try:
        handle(conn,is_media)
    except (EOFError,ConnectionError):
        pass
    except Exception as exc:
        print('Bridge error',type(exc).__name__,flush=True)


def listener(path,mode):
    path.unlink(missing_ok=True)
    s=socket.socket(socket.AF_UNIX)
    s.bind(str(path))
    os.chmod(path,mode)
    s.listen(10)
    return s


if __name__=='__main__':
    os.umask(0o077)
    wg=monitor()
    wire=socket.socket(socket.AF_INET,socket.SOCK_STREAM)
    wire.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
    wire.bind(('127.0.0.1',19052))
    wire.listen(4)
    api=listener(BASE/'control',0o660)
    print('Local audio test' if PROBE else 'Owner endpoint only',flush=True)
    threading.Thread(target=loop,args=(wire,True),daemon=True).start()
    loop(api,False)
