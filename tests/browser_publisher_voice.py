"""Local HTTPS signed-in proof using exact staged public bytes, no real microphone/provider.
Browser network routing substitutes only pinned publisher data; CORS, redirect, SW and actual
TinyASR/Mithi inference code run in chromium. No externally billed hosting involved."""
import json,os,secrets,ssl,subprocess,struct,time
from pathlib import Path
from tempfile import TemporaryDirectory
from functools import partial
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import Quiet
from tests.browser_tinyasr_file import wave
ROOT=Path(__file__).resolve().parents[1]
CAT=json.loads((ROOT/'web/voice-install/manifest.json').read_text())
ASR=Path(os.environ['PUBLISHER_TEST_ASR']);MITHI=Path(os.environ['PUBLISHER_TEST_MITHI'])
PCM=Path(os.environ['TINYASR_TEST_EN_PCM']).read_bytes()
CLIP=wave([v[0] for v in struct.iter_unpack('<f',PCM)])
REMOTE={v['url']:(k,v) for k,v in CAT['assets'].items() if 'file' not in v}
def body(k):
    return (ASR/k.rsplit('/',1)[-1]).read_bytes() if k.startswith(('/tinyasr/','/voice-install/lid-assets/')) else (MITHI/k.removeprefix('/mithi/')).read_bytes()
def wait(p,s,timeout=60000):
    until=time.monotonic()+timeout/1000
    while time.monotonic()<until:
        if p.evaluate("()=>Boolean("+s+")"):return
        p.wait_for_timeout(100)
    raise AssertionError(s)
def install(p,group,tamper=False):
    p.evaluate('g=>window.publisherVoice.dialog(g)',group)
    d=p.get_by_role('dialog',name='Install TinyASR model' if group=='asr' else 'Install Mithi Tiny voice')
    if os.getenv('MANUAL_PACKS')=='1' and not tamper:
        pack=os.environ['PUBLISHER_MANUAL_ASR' if group=='asr' else 'PUBLISHER_MANUAL_MITHI']
        d.get_by_label('Choose verified model package').set_input_files(pack)
        d.get_by_role('button',name='Install selected file').click()
    else:d.get_by_role('button',name='Download & install').click()
    from time import monotonic
    deadline=monotonic()+115
    while monotonic()<deadline:
        text=d.inner_text()
        if 'Model installation failed' in text or 'Verified model installed.' in text:break
        p.wait_for_timeout(250)
    assert ('Model installation failed' if tamper else 'Verified model installed.') in text,text
    d.get_by_role('button',name='Close',exact=True).last.click()
def run():
    os.environ['BOT_BROWSER_VOICE_INSTALLER']='1'
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        accountless=os.getenv("ACCOUNTLESS")=="1"
        srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(Path(tmp)/"local.sqlite3",MockAdapter()) if accountless else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'{"http" if accountless else "https"}://127.0.0.1:{srv.server_port}'
        if not accountless:srv.accounts=Accounts(Path(tmp)/'db',lambda p:Chat(p,MockAdapter()));srv.accounts.origin=origin;srv.local_personal_keys=False
        cert=Path(tmp)/'cert';key=Path(tmp)/'key'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-keyout',str(key),'-out',str(cert),'-days','1','-nodes','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        if not accountless:
            tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,key);srv.socket=tls.wrap_socket(srv.socket,server_side=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        launch={'executable_path':os.environ['OXYGEN_TEST_CHROMIUM'],'args':['--disable-background-networking']+([] if accountless else ['--ignore-certificate-errors'])}
        if (os.getenv('REAL_ONE') or os.getenv('REAL_ASR')) and os.getenv('HTTPS_PROXY'):launch['proxy']={'server':os.environ['HTTPS_PROXY'],'bypass':'127.0.0.1,localhost'}
        b=pw.chromium.launch(**launch)
        c=b.new_context(ignore_https_errors=True,service_workers='allow')
        external=[];posts=[];unexpected=[];fail=False;redirects={}
        def route(r):
            u=r.request.url
            if u.startswith(origin+'/'):
                if r.request.method=='POST' and any(x in u for x in ('/tts','/transcri','/api/chat')):posts.append(u)
                return r.continue_()
            if u in REMOTE:
                k,v=REMOTE[u];print('SOURCE',k,flush=True);external.append((u,r.request.headers.get('cookie'),r.request.headers.get('referer'),r.request.method))
                if (os.getenv('REAL_ONE')=='cache' and k=='/mithi/engine.mjs') or (os.getenv('REAL_ONE')=='1' and k=='/mithi/mithi_py.zip') or (os.getenv('REAL_ASR')=='1' and k.endswith('/en-ru-uk.tzf.gz')):return r.continue_()
                if fail and k.endswith('.tzf.gz'):return r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*'},body=b'X'*v['bytes'])
                return r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*','Content-Type':'application/octet-stream'},body=body(k))
            if os.getenv('REAL_ONE')=='1' and u.startswith('https://us.aws.cdn.hf.co/') and r.request.redirected_from and r.request.redirected_from.url in REMOTE and REMOTE[r.request.redirected_from.url][0]=='/mithi/mithi_py.zip':return r.continue_()
            if u.startswith('blob:'):return r.continue_()
            unexpected.append(u);return r.abort()
        c.route('**/*',route)
        if os.getenv('REAL_ONE') or os.getenv('REAL_ASR'):
            def response(r):
                if r.url.startswith('https://us.aws.cdn.hf.co/') or r.url.startswith('https://huggingface.co/api/resolve-cache/') or (os.getenv('REAL_ASR') and r.url.startswith('https://raw.githubusercontent.com/') and r.url.endswith('en-ru-uk.tzf.gz')):
                    print('REAL publisher response',r.status,'CORS',r.headers.get('access-control-allow-origin'),'length',r.headers.get('content-length'),flush=True)
            c.on('response',response)
            c.on('requestfailed',lambda q:print('REQUEST FAILED',q.url.split('/')[2],q.failure,flush=True) if not q.url.startswith(origin) else None)
            c.on('response',lambda r:print('HF response',r.status,r.headers.get('access-control-allow-origin'),flush=True) if r.url==CAT['assets']['/mithi/mithi_py.zip']['url'] else None)
        if not accountless:
            reg=c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Fixture','email':secrets.token_hex(6)+'@example.test','password':secrets.token_urlsafe(20)})
            assert reg.ok,reg.status
        p=c.new_page();p.on('console',lambda m:print('BROWSER:',m.text[:200],flush=True) if m.type=='error' else None);p.on('pageerror',lambda e:print('PAGEERROR',str(e)[:200],flush=True));p.goto(origin)
        wait(p,('!window.account' if accountless else 'window.account')+' && !input.disabled && window.publisherVoice.enabled && !!navigator.serviceWorker.controller')
        p.evaluate("async()=>await savePreferences({sttEngine:'tinyasr',tinyAsrLanguage:'en'})")
        assert not external
        # Actual UI cancel while initial account verification is suspended:
        # release the stale promise after closing; no installer worker/network.
        if not accountless:
            p.evaluate("""()=>{
              window.qaWorkerStarts=0;window.qaOriginalWorker=Worker;
              window.Worker=class extends qaOriginalWorker{constructor(...a){super(...a);if(a[0]==='/voice-install/installer.js')qaWorkerStarts++;}};
              window.qaRequest=boundedDictationRequest;window.qaHold=true;
              boundedDictationRequest=(...args)=>{if(qaHold&&args[0]==='/api/session'){qaHold=false;return new Promise((resolve,reject)=>{window.qaRelease=()=>qaRequest(...args).then(resolve,reject);});}return qaRequest(...args);};
            }""")
            p.evaluate("publisherVoice.dialog('asr')")
            cancelled=p.get_by_role('dialog',name='Install TinyASR model')
            cancelled.get_by_role('button',name='Download & install').click();wait(p,'typeof qaRelease==="function"')
            cancelled.get_by_role('button',name='Close',exact=True).last.click()
            p.evaluate('qaRelease()');p.wait_for_timeout(400)
            assert p.evaluate('qaWorkerStarts===0') and not external
            p.evaluate("window.Worker=qaOriginalWorker;boundedDictationRequest=qaRequest;delete window.qaRelease")
            print('PASS closed pending account verification cannot start installer worker or publisher request',flush=True)
            # Pause while verification is pending, without relying on generation
            # changes. This must also invalidate the current installation token.
            p.evaluate("""()=>{window.qaWorkerStarts=0;window.Worker=class extends qaOriginalWorker{constructor(...a){super(...a);if(a[0]==='/voice-install/installer.js')qaWorkerStarts++;}};window.qaHold=true;
              boundedDictationRequest=(...args)=>{if(qaHold&&args[0]==='/api/session'){qaHold=false;return new Promise((resolve,reject)=>{window.qaRelease=()=>qaRequest(...args).then(resolve,reject);});}return qaRequest(...args);};}""")
            p.evaluate("publisherVoice.dialog('asr')");paused=p.get_by_role('dialog',name='Install TinyASR model')
            paused.get_by_role('button',name='Download & install').click();wait(p,'typeof qaRelease==="function"')
            p.evaluate("assistantPaused=true;qaRelease()")
            expect(paused.get_by_text('Confirm your current workspace first.',exact=False)).to_be_visible(timeout=8000)
            assert p.evaluate('qaWorkerStarts===0') and not external
            paused.get_by_role('button',name='Close',exact=True).last.click()
            p.evaluate("assistantPaused=false;window.Worker=qaOriginalWorker;boundedDictationRequest=qaRequest;delete window.qaRelease")
            print('PASS pause while session confirmation pending cannot start publisher worker',flush=True)
        if os.getenv('ONLY_MITHI')=='1':
            install(p,'mithi');print('MITHI INSTALLED',flush=True)
            p.evaluate("prefs.voice='mithi:satvik';prefs.speechLanguage='ta'")
            print(p.evaluate("async()=>await speakCallSentence('நன்றி.',null,new AbortController().signal,()=>{})"),flush=True)
            c.close();b.close();srv.shutdown();srv.server_close();return
        if os.getenv('MANUAL_PACKS')!='1' and not os.getenv('REAL_ASR'):
            fail=True;install(p,'asr',True);fail=False
            assert not p.evaluate("publisherVoice.have('asr','en')")
        install(p,'asr');assert p.evaluate("publisherVoice.have('asr','en')")
        # Keep the existing single-decoder lease while the new installed-pack
        # status promise is pending. No second session may race it.
        result=p.evaluate("""async()=>{
            const real=window.publisherVoice,ctrl=new AbortController();let release;
            window.publisherVoice={...real,have:()=>new Promise(r=>release=r)};
            try{
                const first=openTinyAsrSession({lang:"en",mode:"file",rememberModel:true,abortSignal:ctrl.signal}).then(()=>false,()=>true);
                const second=await openTinyAsrSession({lang:"en",mode:"file",rememberModel:true}).then(()=>false,e=>e.message.includes("Another"));
                ctrl.abort();release(true);
                return second&&await first;
            }finally{window.publisherVoice=real;}
        }""")
        assert result
        print('PASS ASR installed-pack await retains single-decoder lease; concurrent start rejected',flush=True)
        if not accountless and not os.getenv('REAL_ASR'):
            # A second tab tries to replace the active language with a wrong
            # manual package. Its abort/cleanup may not delete tab one's pack.
            other=c.new_page();other.goto(origin);wait(other,'window.account && !input.disabled && publisherVoice.enabled && !!navigator.serviceWorker.controller')
            other.evaluate("window.prefs.tinyAsrLanguage='ta';publisherVoice.dialog('asr')")
            dialog=other.get_by_role('dialog',name='Install TinyASR model')
            dialog.get_by_label('Choose verified model package').set_input_files({'name':'wrong.chattpg-voicepack','mimeType':'application/octet-stream','buffer':b'fixture'})
            n=len(external);dialog.get_by_role('button',name='Install selected file').click()
            expect(dialog.get_by_text('Model installation failed',exact=False)).to_be_visible(timeout=12000)
            dialog.get_by_role('button',name='Close',exact=True).last.click();other.close()
            assert p.evaluate("publisherVoice.have('asr','en')") and len(external)==n
            print('PASS failed other-tab language replacement retains first tab committed pack',flush=True)
        print('PASS explicit '+('manual-import' if os.getenv('MANUAL_PACKS')=='1' else ('actual publisher download' if os.getenv('REAL_ASR') else 'download/corrupt publisher rejection'))+' ASR install',len(external),flush=True)
        def actual_asr():
            p.locator('#attach').click();p.locator('#tinyasr-file-tool').click()
            d=p.get_by_role('dialog',name='Transcribe audio on this device')
            d.get_by_label('Choose a WAV recording').set_input_files({'name':'fixture.wav','mimeType':'audio/wav','buffer':CLIP})
            d.get_by_role('button',name='Transcribe on device',exact=True).click()
            out=d.get_by_label('Review audio transcript');expect(out).to_be_visible(timeout=90000);answer=out.input_value();assert 'meeting' in answer.lower(),answer
            d.get_by_role('button',name='Close',exact=True).last.click()
            return answer
        answer=actual_asr()
        print('PASS actual installed ASR WAV → reviewed draft:',answer,flush=True)
        if os.getenv('REAL_ASR')=='1':
            assert len([u for u,co,re,method in external if u.endswith('en-ru-uk.tzf.gz')])==1 and all(not co and not re and method=='GET' for u,co,re,method in external)
            print('PASS one actual pinned ASR publisher pack and real decode, no repeat or credentials',flush=True);c.close();b.close();srv.shutdown();srv.server_close();return
        install(p,'mithi');assert p.evaluate("publisherVoice.have('mithi')")
        p.evaluate("async()=>await savePreferences({voice:'mithi:satvik',speechLanguage:'ta'})")
        p.evaluate("()=>{window.qaAudio=[];const old=URL.createObjectURL.bind(URL);URL.createObjectURL=b=>{if(b?.type==='audio/wav')b.arrayBuffer().then(buf=>{let peak=0;for(const x of new Int16Array(buf,44))peak=Math.max(peak,Math.abs(x));qaAudio.push([buf.byteLength,peak]);});return old(b)};}")
        result=p.evaluate("async()=>await speakCallSentence('நன்றி.',null,new AbortController().signal,()=>{})")
        wait(p,'qaAudio.length===1');assert result=='' and all(x>0 for x in p.evaluate('qaAudio[0]')),result
        print('PASS installed Mithi real Tamil speech',p.evaluate('qaAudio[0]'),flush=True)
        # Multiple sentences share a signal. A changed voice must not route
        # the rest of a local read through configured/server speech.
        result=p.evaluate("""async()=>{
            const ctrl=new AbortController();
            const first=await speakCallSentence('நன்றி.',null,ctrl.signal,()=>{});
            await savePreferences({voice:"",speechLanguage:"ta"});
            const switched=await speakCallSentence('Another sentence.',null,ctrl.signal,()=>{});
            await savePreferences({voice:"mithi:satvik",speechLanguage:"ta"});
            return {first,switched};
        }""")
        assert result['first']=='' and 'Device voice changed' in result['switched'],result
        wait(p,'qaAudio.length===2');print('PASS Mithi multi-part reply cannot switch to server TTS after voice preference change',flush=True)
        # Re-selecting the same valid public pack never downloads it again.
        if not os.getenv('MANUAL_PACKS'):
            before=len(external);install(p,'asr');assert len(external)==before
            print('PASS exact retained pack reused, no publisher request',flush=True)
        # Operator disables while this exact installed SW/page remains open.
        # No network error or stale service worker should bypass an HTTP denial,
        # including an already warmed local Mithi worker.
        os.environ['BOT_BROWSER_VOICE_INSTALLER']='0'
        assert not p.evaluate("publisherVoice.have('asr','en')") and not p.evaluate("publisherVoice.have('mithi')")
        assert p.evaluate("async()=>(await fetch('/tinyasr/worker.js')).status===503")
        disabled=p.evaluate("async()=>await speakCallSentence('நன்றி.',null,new AbortController().signal,()=>{})")
        assert disabled and p.evaluate('qaAudio.length===2'),disabled
        os.environ['BOT_BROWSER_VOICE_INSTALLER']='1'
        assert p.evaluate("publisherVoice.have('asr','en')") and p.evaluate("publisherVoice.have('mithi')")
        print('PASS installed stale SW/warm worker honor deliberate online operator disable',flush=True)
        # Offline hosted accounts must fail verification; accountless local mode
        # can still decode exact retained assets and speak in the open page.
        old_n=len(external);c.set_offline(True)
        offline=p.evaluate("async()=>await speakCallSentence('நன்றி.',null,new AbortController().signal,()=>{})")
        if accountless:
            wait(p,'qaAudio.length===3');assert offline=='';assert 'meeting' in actual_asr().lower()
            print('PASS accountless open-page offline actual ASR and warm TTS',flush=True)
        else:
            assert offline and p.evaluate('qaAudio.length===2'),offline
            print('PASS signed-in offline authorization does not play stale reply',flush=True)
        c.set_offline(False);assert len(external)==old_n
        # Independently tamper stored public worker code. SW must not serve it,
        # and must not fall back to a hosted model or publisher.
        assert p.evaluate("""async()=>{const n=(await caches.keys()).find(n=>n.startsWith('chattpg-public-voice-v1-')&&n.includes('-asr-'));await (await caches.open(n)).put('/tinyasr/worker.js',new Response('bad fixture'));return (await fetch('/tinyasr/worker.js')).status===503;}""")
        if not os.getenv('MANUAL_PACKS'):
            before=len(external);p.evaluate("publisherVoice.dialog('asr')")
            d=p.get_by_role('dialog',name='Install TinyASR model');d.get_by_role('button',name='Download & install').click()
            expect(d.get_by_text('Publisher install limit reached.',exact=False)).to_be_visible(timeout=10000)
            d.get_by_role('button',name='Close',exact=True).last.click();assert len(external)==before
            print('PASS fourth direct install attempt blocked without external traffic',flush=True)
        else:assert not external
        assert not posts and not unexpected and all(not co and not re and method=='GET' for _,co,re,method in external),(posts,unexpected,external)
        assert p.evaluate("publisherVoice.purge('asr')") and not p.evaluate("publisherVoice.have('asr','en')")
        assert p.evaluate("publisherVoice.purge('mithi')") and not p.evaluate("publisherVoice.have('mithi')")
        print('PASS no audio/text POST, no credential/referrer, explicit purge.')
        c.close();b.close();srv.shutdown();srv.server_close()
if __name__=='__main__':run()
