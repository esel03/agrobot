"""Штатное приложение, две вкладки, временная БД. --models загружает реальные веса на CPU."""
from contextlib import ExitStack
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from playwright.sync_api import sync_playwright

from agrobot.api_reports import Reports
from agrobot.api_studio import LocalStudio
from agrobot.dual import Dual
from agrobot.speed_settings import watch, read_settings
from agrobot.web import create_app
from browser_dual_profile import serve


def check(ctx, directory, studio):
    path = Path(directory)/'voice.sqlite'
    q = Reports(path)
    cid = q.create_campaign(q.create_manager('Илья','agro')['id'],'Учебная кампания','agro')['id']
    dual = Dual(path, q.owner)
    app = create_app(path, studio=studio, dual=dual)
    errors, changes = [], []
    def on_change():
        changes.append(read_settings(dual,cid,'browser',studio.speed_capabilities()))
    close = watch(dual, cid, 'browser', on_change)
    with serve(app) as base:
        url=base+'/?screen=1&campaign='+cid
        route=base+'/api/campaigns/'+cid+'/speed'
        def show():
            p=ctx.new_page()
            p.set_default_timeout(10000)
            p.on('pageerror', lambda e: errors.append(str(e)))
            p.goto(url)
            p.locator('[data-speed-open]').click()
            p.locator('.speed-panel').wait_for()
            return p
        a,b = show(),show()
        first=a.request.get(route).json()
        assert not first['enabled'] and not any(r['enabled'] for r in first['effective'].values())
        assert a.locator('[data-speed-channel]').count()==3
        a.locator('.speed-panel [name=enabled]').check()
        card=a.locator('[data-speed-channel=browser]')
        card.locator('[name=mode]').select_option('observe')
        for f in ('partial','text','audio','adaptive','plan'):
            card.locator('[name='+f+']').check()
        with a.expect_response(route) as response:
            a.locator('[data-speed-save]').click()
        assert response.value.ok
        data=response.value.json()
        assert data['channels']['browser']['mode']=='observe'
        assert data['effective']['browser']==changes[-1]
        a.locator('.speed-status').get_by_text('Настройки сохранены', exact=False).wait_for()
        if studio._llm:
            assert changes[-1]['audio'] and changes[-1]['mode']=='observe'
            card.locator('[data-speed-mode=observe]').wait_for()
        else:
            assert changes[-1]['mode']=='off' and len(changes[-1]['reasons'])==5
            assert 'Piper' in card.inner_text()
        with b.expect_response(route) as denied:
            b.locator('[data-speed-save]').click()
        assert denied.value.status==409
        with b.expect_response(route) as stop:
            b.locator('[data-speed-stop]').click()
        assert stop.value.ok and not stop.value.json()['enabled']
        assert len(changes)==2 and not changes[-1]['enabled']
        with a.expect_response(route) as stale:
            a.locator('[data-speed-save]').click()
        assert stale.value.status==409
        a.locator('[data-speed-reload]').click()
        a.get_by_text('Настройки обновлены.',exact=True).wait_for()
        for width in (320,390,768,1280):
            a.set_viewport_size(dict(width=width,height=850))
            assert a.evaluate("document.querySelector('#dialog').scrollWidth<=document.querySelector('#dialog').clientWidth+1"),width
        assert not a.request.get(route).json()['enabled']
        headers={'X-CSRF-Token':a.request.get(base+'/api/tree').json()['csrf']}
        app.state.public_demo=True
        assert a.request.get(route).status==404
        assert a.request.post(route,headers=headers,data={'disable':True}).status==404
        a.goto(url)
        a.locator('[data-act=publish]').first.wait_for()
        assert not a.locator('[data-speed-open]').count()
        assert not errors,errors
        with q.db() as db:
            for t in ('dual_jobs','dual_audit','attempts'):
                assert not db.execute('SELECT 1 FROM '+t).fetchone()
        close()
        print('Three channels, LOCAL_ONLY, two tabs, HTTP 409, immediate stop, public exclusion, four widths, no dial or provider OK')
        print('Detected hardware',studio.speed_capabilities(),flush=True)


if __name__=='__main__':
    with ExitStack() as stack:
        d=stack.enter_context(TemporaryDirectory())
        if '--models' in sys.argv:
            from voice12_models import studio as models
            studio=stack.enter_context(models(SimpleNamespace(gpu_layers=0)))
        else:
            studio=LocalStudio()
        pw=stack.enter_context(sync_playwright())
        browser=pw.firefox.launch() if '--firefox' in sys.argv else pw.chromium.launch(args=['--disable-background-networking'])
        stack.callback(browser.close)
        check(browser.new_context(viewport=dict(width=1380,height=920)),d,studio)
