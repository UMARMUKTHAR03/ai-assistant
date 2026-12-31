"""Local HTTPS Sky Dive real-weight smoke. No real device, third-party requests, or fixture uploads.

Usage: BOT_TINYASR_ASSET_DIR=<verified flat asset directory> TINYASR_FIXTURES=<fixtures directory>
python -m tests.browser_sky_tinyasr_real. Expects the pinned original synthetic English and CC BY
4.0 Google FLEURS ta_in test 1891 (converted 16k mono) identified below. Neither is distributed here.
"""
import base64, hashlib, json, os, re, secrets, ssl, subprocess
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.tinyasr_assets import TinyASRAssets
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import Quiet, MEDIA, ready, open_sky_tools
from tests.browser_skydive_compact_manual import WALL_MEDIA
from tests.sidebar_entry import sidebar_action

FIXTURES = {
    'en': ('en.f32','ec091f5a9d5ae9c70ccd21262d66cc8e762fbbf911f9ca0ec402e5f0364dc638'),
    'ta': ('human-ta2.f32','5ee3c2adff3559e8fa76d4fbfa98c15e1dca776205805befa3ec6cca73682938'),
}


def wait_for(p,expr,seconds):
    until=monotonic()+seconds
    while monotonic()<until:
        if p.evaluate('()=>Boolean('+expr+')'):return
        p.wait_for_timeout(60)
    raise AssertionError((expr,p.locator('.sky-result').inner_text()))

def exercise(browser,origin,width,lang,fixture,local=False):
    touch=width<600
    ctx=browser.new_context(viewport={'width':width,'height':880},has_touch=touch,is_mobile=touch,service_workers='block')
    ctx.add_init_script(MEDIA+WALL_MEDIA)
    bad=[]; assets=[]; errors=[]
    def enforce(r):
        path=r.request.url
        if path.startswith('blob:'):return r.continue_()
        if not path.startswith(origin+'/'):
            bad.append(('external',path));return r.abort()
        if (r.request.headers.get('content-type','').startswith(('audio/','multipart/form-data')) or
            r.request.method not in ('HEAD','GET') and any(x in path for x in ('transcri','speech','shared-free-voice','/api/browser'))):
            bad.append(('upload/action',path));return r.abort()
        if '/tinyasr/' in path:assets.append(path.rsplit('/',1)[-1])
        return r.continue_()
    ctx.route('**/*',enforce)
    if not local:assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},ignore_https_errors=True,
        data={'name':'Sky fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(25)}).ok
    p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(origin,wait_until='domcontentloaded')
    ready(p,("!window.account" if local else "window.account")+" && !input.disabled && typeof window.openSkydive==='function' && micConfig?.ready")
    assert p.evaluate('isSecureContext && !crossOriginIsolated')
    p.evaluate("""lang=>{Object.assign(window.prefs,{sttEngine:'tinyasr',tinyAsrLanguage:lang,tinyAsrRememberModel:false});
        window.confirm=m=>m.includes('on-device speech');}""",lang)
    assert p.evaluate('window.tinyAsrSelected()')
    if touch:sidebar_action(p,'#sky-open')
    else:p.locator('#sky-open').click()
    sky=p.locator('#skydive');mic=sky.locator('#sky-mic');field=sky.get_by_role('textbox',name='Control computer',exact=True)
    if local:
        # The accountless local compact action remains locked, with no device request.
        mic.click();expect(sky.locator('.sky-result')).to_contain_text('Sign in')
        assert p.evaluate('fx.pendingPermissions.length===0 && fx.screenCalls===0')
        open_sky_tools(p);field=sky.get_by_role('textbox',name='Ask Skydive',exact=True)
    field.fill('Review:');pages=len(ctx.pages);mic.click()
    wait_for(p,"fx.pendingPermissions.length===1 || /failed|could not|unavailable|time limit|20-second limit/i.test(document.querySelector('.sky-result').textContent)",26)
    assert p.evaluate("fx.pendingPermissions.length===1"),(sky.locator('.sky-result').inner_text(),assets,bad,errors)
    p.evaluate('fx.pendingPermissions.shift()()');expect(sky).to_have_attribute('data-mic-state','recording')
    raw=fixture.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==FIXTURES[lang][1] and len(raw)<=320000*4
    p.evaluate("""s=>{const bytes=Uint8Array.from(atob(s),c=>c.charCodeAt(0));const pcm=new Float32Array(bytes.buffer);
        for(let i=0;i<pcm.length;i+=4000)fx.node.port.onmessage({data:pcm.slice(i,i+4000)});}""",base64.b64encode(raw).decode())
    assert field.input_value()=='Review:'
    mic.click();wait_for(p,"fx.micStarts===1 && fx.micStops===1",5)
    wait_for(p,"""document.querySelector('#skydive input.sky-field,#skydive [aria-label="Control computer"],#skydive [aria-label="Ask Skydive"]').value!=='Review:' ||
        /could not|unable|no sound|no speech|unavailable/i.test(document.querySelector('.sky-result').textContent)""",90)
    draft=field.input_value()
    assert draft.startswith('Review: ') and (len(set(re.findall(r"[a-z]+",draft.lower()))-{'review'})>=2 if lang=='en' else re.search('[஀-௿]',draft)),(draft,sky.locator('.sky-result').inner_text(),errors)
    assert not bad and not errors and len(ctx.pages)==pages and p.evaluate("fx.screenCalls===0 && fx.micStarts===fx.micStops"),(bad,errors)
    assert sky.locator('.sky-result a').count()==0
    print(json.dumps({'result':'PASS','mode':'local-accountless-guidance' if local else 'signed-in-review','width':width,'language':lang,'reviewedDraft':draft,'observedRequests':assets},ensure_ascii=False),flush=True)
    ctx.close()


def run():
    fixture_dir=Path(os.environ['TINYASR_FIXTURES'])
    with TemporaryDirectory() as t,sync_playwright() as pw:
        t=Path(t);key=t/'test.key';cert=t/'test.crt'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-keyout',str(key),'-out',str(cert),'-days','1',
            '-subj','/CN=Sky local test','-addext','subjectAltName=IP:127.0.0.1'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        pub=subprocess.check_output(['openssl','x509','-in',str(cert),'-pubkey','-noout'])
        der=subprocess.run(['openssl','pkey','-pubin','-outform','DER'],input=pub,stdout=subprocess.PIPE,check=True).stdout
        pin=base64.b64encode(hashlib.sha256(der).digest()).decode()
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(t/'accounts',lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        server.accounts.origin=origin=f'https://127.0.0.1:{server.server_port}'
        server.tinyasr_assets=TinyASRAssets(os.environ['BOT_TINYASR_ASSET_DIR'],Path(__file__).resolve().parents[1]/'web/tinyasr')
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,key);server.socket=tls.wrap_socket(server.socket,server_side=True)
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking','--no-proxy-server','--ignore-certificate-errors-spki-list='+pin])
            for width,lang in ((1363,'en'),(390,'ta')):exercise(b,origin,width,lang,fixture_dir/FIXTURES[lang][0])
            local_server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(t/'local',MockAdapter()),transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            local_server.accounts=None;local_server.local_personal_keys=False;local_server.tinyasr_assets=server.tinyasr_assets
            Thread(target=local_server.serve_forever,daemon=True).start()
            try:exercise(b,f'http://127.0.0.1:{local_server.server_port}',1363,'en',fixture_dir/FIXTURES['en'][0],local=True)
            finally:local_server.shutdown();local_server.server_close()
            b.close()
        finally:server.shutdown();server.server_close()
if __name__=='__main__':run()
