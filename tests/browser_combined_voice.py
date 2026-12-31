"""Both real browser engines, synthetic PCM fixture, mock chat and physical media.
Set OXYGEN_TEST_CHROMIUM, TINYASR_TEST_ASSET_DIR, TINYASR_TEST_EN_PCM.
No production speech/chat requests. The audio element is held to assert mic isolation.
"""
import base64, hashlib, os, secrets, ssl, subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from functools import partial
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from backend.tinyasr_assets import TinyASRAssets
from backend.mithi_assets import available
from tests.browser_assistant_controls import MEDIA,Quiet,ready
from tests.browser_tod_background_call import CAPTURE
from tests.browser_mithi_voice import observed

PCM_SHA='ec091f5a9d5ae9c70ccd21262d66cc8e762fbbf911f9ca0ec402e5f0364dc638'

def exercise(browser,origin,pcm,width):
    mobile=width<600
    ctx=browser.new_context(viewport={'width':width,'height':900},is_mobile=mobile,has_touch=mobile,service_workers='block',ignore_https_errors=True)
    errors=[];remote=[];speech=[];chats=[]
    def route(r):
        u=r.request.url
        if not u.startswith(origin+'/') and not u.startswith('blob:'):
            remote.append(u);return r.abort()
        if r.request.method=='POST':
            if '/transcri' in u or '/shared-tod-call/' in u or '/api/personal-audio/' in u or u.endswith('/api/tts'):
                speech.append(u);return r.abort()
            if u.endswith('/api/chat'):chats.append(r.request.post_data_json)
        return r.continue_()
    ctx.route('**/*',route);ctx.add_init_script(MEDIA)
    assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Combined fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)}).ok
    p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('console',lambda e:print('CONSOLE', e.type,e.text[:240],flush=True) if e.type in ('error','warning') or e.text.startswith('[mithi]') else None);p.goto(origin)
    ready(p,'window.account && !input.disabled && micConfig?.ready && profile?.name')
    assert p.evaluate("window.prefs.sttEngine==='configured' && !window.prefs.tinyAsrRememberModel && !mithiTTS.selected(prefs.voice) && !mithiTTS.selected(prefs.dotVoice)")
    p.evaluate('()=>{window.qaRealFetch=fetchServerTtsBlob;}');p.evaluate(CAPTURE)
    p.evaluate('''()=>{
      fetchServerTtsBlob=qaRealFetch;
      Object.assign(prefs,{sttEngine:'tinyasr',tinyAsrLanguage:'en',tinyAsrRememberModel:true,speechLanguage:'en',voice:'mithi:satvik',dotVoice:'mithi:charvi',handsFree:true,liveTranscript:true});
      const confirm=window.confirm.bind(window);window.confirm=m=>m.startsWith('Use TinyASR')?true:confirm(m);
      fx.audio=[];fx.workerErrors=[];fx.holdPlayback=true;
      const RealWorker=window.Worker;window.Worker=class extends RealWorker {constructor(url,opts){super(url,opts);this.addEventListener('message',e=>{if(e.data?.type==='error')fx.workerErrors.push([String(url),e.data.message]);});this.addEventListener('error',e=>fx.workerErrors.push([String(url),e.message]));}};const create=URL.createObjectURL.bind(URL);
      URL.createObjectURL=b=>{if(b.type==='audio/wav')b.arrayBuffer().then(buf=>{let peak=0;for(const x of new Int16Array(buf,44))peak=Math.max(peak,Math.abs(x));fx.audio.push([buf.byteLength,peak]);});return create(b);};
    }''')
    def tap(sel):
        l=p.locator(sel);(l.tap if mobile else l.click)()
    def send_pcm():
        for i in range(0,len(pcm),3200*4):
            p.evaluate('b=>{const a=Uint8Array.from(atob(b),c=>c.charCodeAt(0));fx.samples(new Float32Array(a.buffer));}',base64.b64encode(pcm[i:i+3200*4]).decode())
            p.wait_for_timeout(120)
        p.evaluate("if(activeCall?.phase==='Listening')fx.samples(new Float32Array(16000))")
    def listening():observed(p,"activeCall?.phase==='Listening' && !!activeCall?.tinyTurn?.tinySession && !!activeCall.device",80)
    for mode in ('ordinary','tod'):
        if mode=='tod':
            if mobile:tap('#sidebar-toggle')
            tap('#dot-mode-btn');ready(p,"activeThreadId==='dot' && !input.disabled")
        count=p.evaluate('fx.audio.length');cb=p.evaluate('fx.plays');n=len(chats)
        tap('#voice-shortcut' if mode=='ordinary' else '#call-open');listening();send_pcm()
        try:observed(p,f'fx.audio.length>{count} && fx.plays>{cb} && activeCall?.phase==="Speaking"',80)
        except AssertionError:
            print('DIAGNOSTIC',p.evaluate('({call:activeCall&&{phase:activeCall.phase,tiny:activeCall.tinyASR,notice:activeCall.notice,lines:activeCall.lines,muted:activeCall.muted},status:document.querySelector("#turn-status")?.textContent,plays:fx.plays,audio:fx.audio,workerErrors:fx.workerErrors,mics:[fx.micStarts,fx.micStops],busy:mithiTTS.busy(),voice:voicePreference(),pref:prefs.speechLanguage})'),len(chats),errors,remote,speech,flush=True);raise
        assert p.evaluate("!activeCall.device && !activeCall.monitor && !activeCall.tinyTurn && fx.micStarts===fx.micStops && mithiTTS.busy()"),'Playback must never feed TinyASR'
        assert p.evaluate('fx.audio.at(-1)[0]>44 && fx.audio.at(-1)[1]>0')
        assert len(chats)==n+1 and 'meeting notes' in str(chats[-1]).lower(),chats[-1:]
        # User's mute aborts speech; no extra recognized turn, no late audio or reopening.
        tap('#call-mute');observed(p,'activeCall?.muted && !activeCall.device && !activeCall.monitor && !mithiTTS.busy()',15)
        p.wait_for_timeout(450);assert len(chats)==n+1
        tap('#call-mute');listening();tap('#call-end');observed(p,'!activeCall && fx.micStarts===fx.micStops',10)
        print(f'PASS {width}px {mode} real TinyASR → mock reply → real Mithi PCM; no microphone while speaking; mute/end and reopen; recognition: '+str(chats[-1].get('text',chats[-1].get('content','fixture'))),flush=True)
    assert not remote and not speech and not errors,(remote,speech,errors)
    ctx.close()

def run():
    assert available()
    asset=Path(os.environ['TINYASR_TEST_ASSET_DIR']);pcm=Path(os.environ['TINYASR_TEST_EN_PCM']).read_bytes();assert hashlib.sha256(pcm).hexdigest()==PCM_SHA
    with TemporaryDirectory() as data,sync_playwright() as pw:
        store=Path(data);srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        srv.accounts=Accounts(store/'accounts',lambda path:Chat(path,MockAdapter()));srv.local_personal_keys=False
        srv.tinyasr_assets=TinyASRAssets(asset.resolve(),Path(__file__).resolve().parents[1]/'web'/'tinyasr')
        key=store/'tls.key';cert=store/'tls.crt';subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-keyout',str(key),'-out',str(cert),'-days','1','-nodes','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1'],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,key);srv.socket=tls.wrap_socket(srv.socket,server_side=True)
        origin=srv.accounts.origin=f'https://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
        pub=subprocess.check_output(['openssl','x509','-in',str(cert),'-pubkey','-noout'])
        der=subprocess.run(['openssl','pkey','-pubin','-outform','DER'],input=pub,stdout=subprocess.PIPE,check=True).stdout
        pin=base64.b64encode(hashlib.sha256(der).digest()).decode()
        b=pw.chromium.launch(executable_path=os.environ.get('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking','--no-proxy-server','--ignore-certificate-errors-spki-list='+pin])
        try:
            for width in (1363,390):exercise(b,origin,pcm,width)
        finally:b.close();srv.shutdown();srv.server_close()
if __name__=='__main__':run()
