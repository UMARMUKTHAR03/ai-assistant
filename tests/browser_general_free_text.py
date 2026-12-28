"""Local browser model menu + shared chat panel with synthetic route fixtures."""
from functools import partial
import os,secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import Quiet,ready

PREFIX='/api/general-free-text/'
MODEL='qwen/qwen3.8-27b'

def exercise(browser,server,origin,width,height):
    ctx=browser.new_context(viewport={'width':width,'height':height},service_workers='block');seen=[];errors=[];external=[];consent=[False];limit=[False];recent=[False];count=[0]
    def route(r):
        url=r.request.url;req=r.request
        if not url.startswith(origin+'/'):
            external.append(url);return r.abort()
        path=url.removeprefix(origin)
        if path.startswith(PREFIX):
            op=path.removeprefix(PREFIX);seen.append(op)
            assert req.method=='POST' and req.headers.get('x-oxygen-workspace-context') and 'x-oxygen-provider' not in req.headers
            if op=='status':return r.fulfill(json={'available':True,'model':MODEL,'maxChars':500,'recentPairs':2,'seconds':600,'maxTurns':6})
            d=req.post_data_json
            if op=='start':
                assert set(d)=={'sessionId','consent','recent'} and d['consent'] is True and len(d['sessionId'])==32
                recent[0]=d['recent'];count[0]=0;return r.fulfill(json={'sessionId':d['sessionId'],'recent':recent[0],'seconds':600,'remaining':6})
            if op=='send':
                assert set(d)=={'sessionId','requestId','message','consent'} and d['consent'] is True
                if limit[0]:return r.fulfill(status=429,json={'error':'capacity'})
                count[0]+=1;return r.fulfill(json={'reply':'Reply to '+d['message'],'model':MODEL,'recentPairsUsed':min(count[0]-1,2) if recent[0] else 0,'recentPairsRetained':min(count[0],2) if recent[0] else 0,'remaining':6-count[0]})
            if op in ('cancel','end'):return r.fulfill(json={'stopped':True,'ended':True})
            raise AssertionError(op)
        if path=='/api/chat' and req.method=='POST':external.append(path);return r.abort()
        return r.continue_()
    ctx.route('**/*',route)
    server.general_free_text=None
    assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Verified panel fixture','email':secrets.token_hex(7)+'@example.org','password':secrets.token_urlsafe(18)}).ok
    p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda d:d.accept() if consent[0] else d.dismiss())
    server.general_free_text=None;p.goto(origin,wait_until='domcontentloaded');ready(p,'window.account && workspaceSessionContext && !input.disabled && window.openGeneralFreeText')
    model=p.locator('#composer-model-pill');
    if not model.is_visible():p.locator('#message').click()
    model.click();menu=p.locator('#configured-model-menu');expect(menu.get_by_text('Model & API settings')).to_be_visible();expect(menu.get_by_text('Shared free chat · Qwen')).to_have_count(0);model.click()
    server.general_free_text=SimpleNamespace(revoke=lambda *_args,**_kwargs:None);model.click();menu.get_by_text('Shared free chat · Qwen',exact=True).click()
    dlg=p.locator('#general-free-text-dialog');expect(dlg).to_be_visible();begin=dlg.get_by_role('button',name='Start free chat');expect(begin).to_be_enabled()
    start_count=seen.count('start');begin.click();assert seen.count('start')==start_count # denied consent
    consent[0]=True;begin.click();expect(dlg.get_by_role('status')).to_contain_text('Current-message only');assert recent[0] is False
    box=dlg.get_by_role('textbox',name='Free chat message');agree=dlg.locator('input[type=checkbox]').nth(1);send=dlg.get_by_role('button',name='Send',exact=True)
    box.fill('Hello');expect(send).to_be_disabled();agree.check();send.click();expect(dlg.get_by_role('log')).to_contain_text('Reply to Hello');expect(agree).not_to_be_checked()
    box.fill('Follow up');agree.check();send.click();expect(dlg.get_by_role('log')).to_contain_text('Reply to Follow up');expect(dlg.get_by_role('status')).to_contain_text('Only your current message was sent')
    limit[0]=True;box.fill('Keep my draft');agree.check();send.click();expect(dlg.get_by_role('status')).to_contain_text('No automatic retry or paid fallback');expect(box).to_have_value('Keep my draft');expect(agree).not_to_be_checked();limit[0]=False
    # Abort a pending response and prove no late published reply is rendered.
    p.evaluate("""()=>{const original=workspaceFetch;window.fxLate=false;workspaceFetch=(path,opts={})=>{if(path==='/api/general-free-text/send'&&window.fxLate){window.fxLate=false;window.fxSignal=opts.signal;return new Promise(resolve=>{window.fxFinish=()=>resolve(new Response(JSON.stringify({reply:'stale forbidden reply',model:'qwen/qwen3.8-27b',recentPairsUsed:0,recentPairsRetained:0,remaining:2}),{headers:{'Content-Type':'application/json'}}));});}return original(path,opts);};}""")
    p.evaluate('window.fxLate=true');agree.check();send.click();ready(p,'window.fxFinish');dlg.get_by_role('button',name='Stop',exact=True).click();ready(p,'window.fxSignal.aborted');p.evaluate('window.fxFinish()');expect(dlg.get_by_role('log')).not_to_contain_text('stale forbidden reply')
    dlg.get_by_role('button',name='Close',exact=True).click();expect(dlg).to_have_count(0)
    # Opt-in context is a separate explicit choice; client sends no history.
    model.click();menu.get_by_text('Shared free chat · Qwen',exact=True).click();expect(begin).to_be_enabled();dlg.locator('input[type=checkbox]').first.check();begin.click();expect(dlg.get_by_role('status')).to_contain_text('Recent context on');assert recent[0] is True
    for text in ('Context one','Context two'):
        box.fill(text);agree.check();send.click();expect(dlg.get_by_role('log')).to_contain_text('Reply to '+text)
    expect(dlg.get_by_role('status')).to_contain_text('1 prior panel pairs used')
    p.evaluate('window.dispatchEvent(new Event("threadchange"))');expect(dlg).to_have_count(0);assert not errors and not external,(errors,external)
    ctx.close();print(f'PASS {width}x{height}: default off, model-menu entry, denial, current-only, optional context, capacity/kept draft, stop/stale suppression and clear-on-leave; no fallback. Synthetic only.',flush=True)

if __name__=='__main__':
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False;Thread(target=server.serve_forever,daemon=True).start();origin=f'http://127.0.0.1:{server.server_port}'
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            for w,h in ((1363,936),(390,844)):exercise(browser,server,origin,w,h)
            browser.close()
        finally:server.shutdown();server.server_close()
