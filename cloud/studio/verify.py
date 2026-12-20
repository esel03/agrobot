from pathlib import Path
import runpy, os, socket, socketserver, select, threading, json, time, sys
from playwright.sync_api import sync_playwright
base=Path('/run/agrobot-web52')
store=base/'lab'
assert Path.cwd()==store
assert (store/'entry').is_file()
check='blank_probe.py' if '--blank' in sys.argv else 'browser_probe.py'
validate=runpy.run_path(str(base/'release'/check))['run']
class Gateway(socketserver.BaseRequestHandler):
    def handle(self):
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(store/'sandbox/run/sock'))
            links={s:self.request,self.request:s}
            while True:
                ready=select.select(list(links),[],[],150)[0]
                if not ready:return
                for peer in ready:
                    try:
                        data=peer.recv(65536)
                        if not data:return
                        links[peer].sendall(data)
                    except OSError:
                        return
class Local(socketserver.ThreadingTCPServer):
    allow_reuse_address=True
    daemon_threads=True
origin='http://127.0.0.1:8765'
with Local(('127.0.0.1',8765),Gateway) as server,sync_playwright() as pw:
    threading.Thread(target=server.serve_forever,daemon=True).start()
    browser=pw.chromium.launch(headless=True, args=['--disable-background-networking','--disable-dev-shm-usage','--disable-sync'])
    try:
        page=browser.new_page(viewport={'width':1366,'height':845})
        page.on('pageerror',lambda e: print('Frontend error',type(e).__name__,str(e)[:95],flush=True))
        def status(r):
            if r.status>=400 or r.request.method=='POST':
                print('Request',r.status,r.request.method,r.url.split('?')[0].split('/')[-1][:20],flush=True)
        page.on('response',status)
        page.on('crash',lambda *unused: print('Browser crash',flush=True))
        page.on('close',lambda *unused: print('Browser page closed',flush=True))
        ticket=(store/'entry').read_text().strip()
        try:
            page.goto(origin+'/#'+ticket,wait_until='commit')
        except Exception as exc:
            print('Login navigation',type(exc).__name__,flush=True)
        del ticket
        page.wait_for_function("document.title.includes('Управление кампаниями')",timeout=17000)
        page.wait_for_load_state('networkidle',timeout=15000)
        print('Owner session',page.request.get(origin+'/api/tree').status,flush=True)
        report=validate(page,origin)
        print('VERDICT',json.dumps(report,ensure_ascii=False),flush=True)
        if not report['ok']:
            print('UI status',page.locator('#iphone [role=status]').all_text_contents()[:1],flush=True)
            print('Warning',page.locator('[role=alert]').all_text_contents()[:1],flush=True)
            sys.exit(1)
    finally:
        browser.close()
        server.shutdown()
