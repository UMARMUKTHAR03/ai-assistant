"""Real signed-in call buttons, safe synthetic audio and local fixture chat only.
Set TINYASR_TEST_UPSTREAM and TINYASR_TEST_EN_PCM to repeat with the pinned real
model and a 16 kHz mono English f32le fixture instead of just the API boundary."""
import base64, hashlib, os, secrets, shutil, ssl, subprocess
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs, TestTranscriptionAdapter
from backend.tinyasr_assets import TinyASRAssets, load_manifest
from tests.browser_assistant_controls import MEDIA, Quiet, ready
from tests.browser_tod_background_call import CAPTURE

SETUP="""() => {
  Object.assign(window.prefs,{sttEngine:'tinyasr',tinyAsrLanguage:'en',tinyAsrRememberModel:true,liveTranscript:true,handsFree:false});
  Object.assign(fx,{agree:false,consents:0,opened:0,cancelled:0,remaining:0,done:0,previews:[],locals:[]});
  const original=window.confirm.bind(window);
  window.confirm=m=>m.startsWith('Use TinyASR')?(fx.consents++,fx.agree):original(m);
  fx.genuine=window.openTinyAsrSession;
  fx.boundary=async o=>{
    fx.opened++;fx.latest=o;fx.locals.push([o.lang,o.mode,o.rememberModel]);
    if(!o.isCurrent()||!fx.agree)throw Error('recognition before authorization');
    if(fx.holdSetup)await new Promise(r=>fx.releaseSetup=r);
    if(fx.failSetup)throw Error('model unavailable');
    let ended=false;
    return {push:a=>{if(!o.isCurrent()||ended||!(a instanceof Float32Array))throw Error('invalid feed');
        o.onPreview('Local partial');return true;},
      finish:async()=>{fx.done++;if(fx.holdFinal)await new Promise(r=>fx.releaseFinal=r);return 'Only the local final transcript';},
      cancel:()=>{if(!ended)fx.cancelled++;ended=true;}};
  };window.openTinyAsrSession=fx.boundary;
}"""
def exercise(browser,origin,width,real=None,accountless=False):
    mobile=width<600
    c=browser.new_context(viewport={'width':width,'height':900},is_mobile=mobile,has_touch=mobile,service_workers='block',ignore_https_errors=origin.startswith('https://'))
    c.add_init_script(MEDIA);errors=[];external=[];audio_posts=[];chats=[];deny=False;shared=False
    def route(r):
        url=r.request.url
        if not url.startswith(origin+'/') and not url.startswith('blob:'):
            external.append(url);return r.abort()
        if url==origin+'/api/session' and deny:return r.fulfill(status=503,json={'error':'unavailable'})
        if shared and url==origin+'/api/shared-free-voice/status':return r.fulfill(json={'available':True,'transcription':True,'reviewedText':True})
        if r.request.method=='POST':
            if '/transcri' in url or '/shared-tod-call/' in url or url.endswith('/api/personal-audio/stt'):
                audio_posts.append(url);return r.abort()
            if url==origin+'/api/chat':chats.append(r.request.post_data_json)
        return r.continue_()
    c.route('**/*',route)
    if not accountless:assert c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Local fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)}).ok
    p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(origin,wait_until='domcontentloaded')
    ready(p,("!window.account && !workspaceSessionContext" if accountless else "window.account")+" && !input.disabled && micConfig?.ready && profile?.name")
    p.evaluate(CAPTURE);p.evaluate(SETUP)
    def tap(sel):
        target=p.locator(sel)
        (target.tap if mobile else target.click)()
    def sidebar(sel):
        if mobile:tap('#sidebar-toggle')
        tap(sel)
    def listening():ready(p,"activeCall?.tinyASR && activeCall.phase==='Listening' && !!activeCall.device && !!activeCall.tinyTurn?.tinySession")
    def real_ready(expr):
        deadline=monotonic()+60
        while monotonic()<deadline:
            if p.evaluate(expr):return
            p.wait_for_timeout(120)
        raise AssertionError((expr,p.locator('#turn-status').inner_text(),p.locator('#call-status').inner_text(),errors))
    def end():tap('#call-end');ready(p,"!activeCall && fx.micStarts===fx.micStops && !pendingCallSetup")
    def speech():p.evaluate("fx.samples(new Float32Array(16000).fill(.10))")
    def silence():p.evaluate("fx.samples(new Float32Array(16000))")
    tap('#voice-shortcut');ready(p,'fx.consents===1')
    assert p.evaluate("fx.micStarts===0 && fx.opened===0 && !activeCall")
    p.evaluate('fx.agree=true');tap('#voice-shortcut');listening()
    speech();ready(p,"activeCall?.tinyInterim==='Local partial'");assert not chats
    silence();ready(p,"activeCall?.lines.some(v=>v.role==='assistant' && v.content.includes('Only the local final transcript'))")
    listening();assert len(chats)==1 and 'Only the local final transcript' in str(chats[-1]) and 'Local partial' not in str(chats[-1]);end()
    # Closing during gated asynchronous model setup never opens a late microphone.
    n=p.evaluate('fx.micStarts');p.evaluate('fx.holdSetup=true');tap('#voice-shortcut');ready(p,'!!fx.releaseSetup');end()
    p.evaluate('fx.holdSetup=false;fx.releaseSetup()');assert p.evaluate('fx.micStarts')==n
    if not accountless:
        p.evaluate('fx.holdSetup=true;delete fx.releaseSetup');tap('#voice-shortcut')
        ready(p,'!!fx.releaseSetup && fx.micStarts===fx.micStops')
        deny=True;p.evaluate('fx.holdSetup=false;fx.releaseSetup()');ready(p,'!activeCall && fx.micStarts===fx.micStops');deny=False
        assert p.evaluate('fx.micStarts')==n and len(chats)==1
    # Microphone and late results cannot survive an ordinary tab leave.
    tap('#voice-shortcut');listening();p.evaluate('fx.holdFinal=true');speech();silence();ready(p,'!!fx.releaseFinal')
    p.evaluate("Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));fx.holdFinal=false;fx.releaseFinal();")
    ready(p,"!activeCall && fx.micStarts===fx.micStops");assert len(chats)==1
    p.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
    # Same call entry in TOD: always a second, independent background-permission prompt.
    sidebar('#dot-mode-btn');ready(p,"activeThreadId==='dot' && !input.disabled");tap('#call-open');listening()
    assert p.evaluate('activeCall.mode==="dot" && activeCall.background && fx.backgroundPrompts===1')
    sid=p.evaluate('activeCall.id')
    sidebar('#new-chat-btn');ready(p,"activeThreadId==='__draft__' && !input.disabled");speech()
    assert not p.evaluate("activeCall.tinyInterim || document.querySelector('#transcript-pane').innerText.includes('Local partial')")
    silence();ready(p,"activeCall?.lines.some(v=>v.role==='assistant' && v.content.includes('Only the local final transcript'))")
    listening();assert chats[-1]['threadId']=='dot' and chats[-1]['voice']['session']==sid
    assert not p.evaluate("visibleMessages.some(x=>x.content.includes('Only the local final transcript'))")
    sidebar('#dot-mode-btn');ready(p,"activeThreadId==='dot' && !input.disabled");tap('#call-mute');ready(p,'activeCall.muted && !activeCall.device && !activeCall.tinyTurn')
    tap('#call-mute');listening()
    if not accountless:
        deny=True;speech();silence();ready(p,"!activeCall && fx.micStarts===fx.micStops");deny=False
    else:end()
    assert len(chats)==2
    n=p.evaluate('fx.micStarts');p.evaluate('fx.failSetup=true');tap('#call-open');ready(p,"!activeCall && document.querySelector('#turn-status')?.textContent?.includes('On-device transcription stopped')");assert p.evaluate('fx.micStarts')==n
    p.evaluate('fx.failSetup=false')
    # Managed raw-WAV/receipt sessions are NOT substituted; stop before any audio or provider start.
    if not accountless:
        shared=True;p.evaluate("micConfig.sharedTODCallConfigured=true;window.sharedDemoSelected=()=>false");tap('#call-open')
        expect(p.locator('#turn-status')).to_contain_text('Managed shared calls require');assert p.evaluate('!activeCall && fx.micStarts')==n
        p.evaluate("micConfig.sharedTODCallConfigured=false;window.sharedDemoSelected=()=>false");shared=False
    # Uncached model MUST NOT automatically download each 30–38 MiB pack again after reply.
    p.evaluate("window.prefs.tinyAsrRememberModel=false");tap('#call-open');listening();n=p.evaluate('fx.opened')
    speech();silence();ready(p,"activeCall?.muted && !activeCall.device && !activeCall.work")
    assert p.evaluate('fx.opened')==n
    tap('#call-mute');listening();assert p.evaluate('fx.opened')==n+1;end()
    if real:
        assert real.is_file() and hashlib.sha256(real.read_bytes()).hexdigest()=="ec091f5a9d5ae9c70ccd21262d66cc8e762fbbf911f9ca0ec402e5f0364dc638"
        p.evaluate("window.openTinyAsrSession=fx.genuine;window.prefs.tinyAsrRememberModel=true")
        for target in ('tod','ordinary'):
            if target=='ordinary':
                sidebar('#new-chat-btn');ready(p,"activeThreadId==='__draft__' && !input.disabled")
            tap('#call-open' if target=='tod' else '#voice-shortcut')
            real_ready("!!activeCall?.tinyTurn?.tinySession && activeCall.phase==='Listening'")
            start=len(chats);pcm=real.read_bytes()
            for idx in range(0,len(pcm),3200*4):
                p.evaluate('b=>{const a=Uint8Array.from(atob(b),c=>c.charCodeAt(0));fx.samples(new Float32Array(a.buffer));}',base64.b64encode(pcm[idx:idx+3200*4]).decode())
                p.wait_for_timeout(120)
            p.evaluate("if(activeCall?.phase==='Listening')fx.samples(new Float32Array(16000))")
            real_ready("activeCall?.lines.some(v=>v.role==='assistant' && /meeting notes/i.test(v.content))")
            assert len(chats)==start+1 and 'meeting notes' in str(chats[-1]).lower()
            print(f'PASS real pinned worker via {target} call (accountless={accountless}): '+p.evaluate("activeCall.lines[0].content"),flush=True);end()
    assert not errors and not external and not audio_posts,(errors,external,audio_posts)
    print(f'PASS {width}px accountless={accountless} ordinary + TOD call entry; consent, local-only live preview, exact final chat, hide/late/abort, account loss, TOD-specific background, mute/reopen, shared fail-closed; no external requests or STT posts.',flush=True);c.close()
def run():
    up=os.getenv('TINYASR_TEST_UPSTREAM');pcm=os.getenv('TINYASR_TEST_EN_PCM')
    if bool(up)!=bool(pcm):raise ValueError('Both fixture paths are required for real decoding')
    with TemporaryDirectory() as store, sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(store)/'accounts',lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        local=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(Path(store)/'local.sqlite3',MockAdapter()),transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        local.local_personal_keys=False
        if up and os.environ.get('TINYASR_TEST_ASSET_DIR'):
            local.tinyasr_assets=TinyASRAssets(Path(os.environ['TINYASR_TEST_ASSET_DIR']).resolve(strict=True),Path(__file__).resolve().parents[1]/'web'/'tinyasr')
        elif up:
            root=Path(up).resolve(strict=True);dest=Path(store)/'assets';dest.mkdir()
            static=Path(__file__).resolve().parents[1]/'web'/'tinyasr'
            for name in load_manifest(static)[0]['assets']:
                src=root/('web' if name.endswith('.wasm') else 'models')/name
                try:os.link(src,dest/name)
                except OSError:shutil.copyfile(src,dest/name)
            local.tinyasr_assets=TinyASRAssets(dest,static)
        origin=f'http://127.0.0.1:{server.server_port}'
        if up:
            # Pinned signed-in assets are intentionally HTTPS-only, even in a test.
            key=Path(store)/'tls.key';cert=Path(store)/'tls.crt'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-keyout',str(key),'-out',str(cert),'-days','1','-nodes','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,key);server.socket=tls.wrap_socket(server.socket,server_side=True)
            origin=server.accounts.origin=f'https://127.0.0.1:{server.server_port}';server.tinyasr_assets=local.tinyasr_assets
        for srv in (server,local):Thread(target=srv.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.environ.get('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            for w in (1363,390):exercise(b,origin,w,Path(pcm) if pcm and w==1363 else None)
            exercise(b,f'http://127.0.0.1:{local.server_port}',1363,Path(pcm) if pcm else None,True)
            b.close()
        finally:
            for srv in (server,local):srv.shutdown();srv.server_close()
if __name__=='__main__':run()
