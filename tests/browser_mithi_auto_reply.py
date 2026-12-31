"""Real publisher installer, local language model + Mithi synthesis.
Only hash-pinned public bytes and disposable fixtures; all external network
requests intercepted, no actual microphone, user text or provider calls."""
import base64,hashlib,json,os,secrets,ssl,subprocess,time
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
from tests.browser_tod_background_call import CAPTURE
from tests.sidebar_entry import sidebar_action
ROOT=Path(__file__).resolve().parents[1]
M=json.loads((ROOT/'web/voice-install/manifest.json').read_text())
REMOTE={v['url']:(k,v) for k,v in M['assets'].items() if 'file' not in v and v['group'] in ('mithi','textLid','asr')}
ASSETS=Path(os.environ['MITHI_AUTO_ASSETS'])
TEXT_ASSETS=Path(os.environ['MITHI_AUTO_TEXT_ASSETS'])
CALLS=os.getenv('MITHI_AUTO_CALLS')=='1'
ASR=Path(os.environ.get('PUBLISHER_TEST_ASR','/nonexistent'))
class ReplyFixture(MockAdapter):
    def reply(self,messages,*,progress=None,**kw):
        text='Yes. The book is resting on the wooden table near the window.'
        if progress is not None:
            progress({'modelFirstMs':5,'fragment':'Yes.'});progress({'fragment':text[4:]});progress({'modelCompleteMs':10})
        return text
def wait(p,s,ms=60000):
    deadline=time.monotonic()+ms/1000
    while time.monotonic()<deadline:
        if p.evaluate("()=>Boolean("+s+")"):return
        p.wait_for_timeout(100)
    raise AssertionError((s,p.evaluate("()=>({status:document.querySelector('#turn-status')?.textContent,dialogs:[...document.querySelectorAll('dialog[open]')].map(d=>d.innerText),voice:prefs.voice,lang:prefs.speechLanguage,pcm:fx.pcm,call:activeCall&&{phase:activeCall.phase,notice:activeCall.notice,device:!!activeCall.device,tinyTurn:!!activeCall.tinyTurn,work:!!activeCall.work,muted:activeCall.muted},mics:[fx.micStarts,fx.micStops],detected:fx.detected})")))
def run():
    os.environ['BOT_BROWSER_VOICE_INSTALLER']='1'
    width=int(os.environ.get('MITHI_AUTO_WIDTH','390'))
    local=os.getenv('MITHI_AUTO_LOCAL')=='1'
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        store=Path(tmp)
        srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(store/'local.sqlite3',ReplyFixture()) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'{"http" if local else "https"}://127.0.0.1:{srv.server_port}'
        if not local:
            srv.accounts=Accounts(store/'db',lambda p:Chat(p,ReplyFixture()));srv.accounts.origin=origin;srv.local_personal_keys=False
            cert=store/'cert';key=store/'key'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-keyout',str(key),'-out',str(cert),'-days','1','-nodes','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
            tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,key);srv.socket=tls.wrap_socket(srv.socket,server_side=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        b=pw.chromium.launch(executable_path=os.environ['OXYGEN_TEST_CHROMIUM'],args=['--disable-background-networking','--ignore-certificate-errors'])
        c=b.new_context(ignore_https_errors=True,service_workers='allow',viewport={'width':width,'height':844},has_touch=width<600,is_mobile=width<600)
        c.add_init_script("""window.fx={pcm:[],mic:0,detected:[],classifyInputs:[]};Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{fx.mic++;throw Error('No real mic in this test');}});const original=URL.createObjectURL.bind(URL);URL.createObjectURL=b=>{if(b?.type==='audio/wav')b.arrayBuffer().then(buf=>{let peak=0;for(const x of new Int16Array(buf,44))peak=Math.max(peak,Math.abs(x));fx.pcm.push([buf.byteLength,peak]);});return original(b)};const realWorker=window.Worker;window.Worker=class extends realWorker{constructor(url,...opts){super(url,...opts);this.isTextLid=String(url).endsWith('/text-lid-worker.mjs');if(this.isTextLid)this.addEventListener('message',e=>fx.detected.push(e.data));}postMessage(m,...args){if(this.isTextLid&&m?.type==='classify')fx.classifyInputs.push(m.text);return super.postMessage(m,...args);}};""")
        outside=[];external=[];speech=[];errors=[];chats=[];call_allowed=False;receipt_fixture=False
        def route(r):
            u=r.request.url
            if u.startswith(origin+'/') or u.startswith('blob:'):
                if receipt_fixture and u==origin+'/api/shared-free-voice/status':
                    assert r.request.method=='POST' and not r.request.post_data
                    return r.fulfill(json={'available':True,'transcription':True,'reviewedText':True})
                if r.request.method=='POST' and u==origin+'/api/chat' and call_allowed:
                    chats.append(r.request.post_data_json);return r.continue_()
                if r.request.method=='POST' and any(k in u for k in ('/tts','/transcri','/api/chat','/api/personal-audio','/api/shared-tod-call','/api/skydive')):
                    speech.append(u.removeprefix(origin));return r.abort()
                return r.continue_()
            if u in REMOTE:
                k,m=REMOTE[u]
                if m['group']=='mithi':f=ASSETS/k.removeprefix('/mithi/')
                elif m['group']=='textLid':f=TEXT_ASSETS/k.rsplit('/',1)[-1]
                elif CALLS and m['group']=='asr':f=ASR/k.rsplit('/',1)[-1]
                else:outside.append(u);return r.abort()
                d=f.read_bytes();assert len(d)==m['bytes'] and hashlib.sha256(d).hexdigest()==m['sha256']
                external.append((k,r.request.method,r.request.headers.get('cookie'),r.request.headers.get('referer')))
                return r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*','Content-Type':'application/octet-stream'},body=d)
            outside.append(u);return r.abort()
        c.route('**/*',route)
        try:
            if not local:assert c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic reply fixture','email':secrets.token_hex(6)+'@example.test','password':secrets.token_urlsafe(20)}).ok
            p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('console',lambda e:print('console',e.text[:200],flush=True) if e.type=='error' else None);p.goto(origin)
            wait(p,'window.publisherVoice.enabled && !!navigator.serviceWorker.controller && !input.disabled && micConfig?.ready')
            EN='The book is resting on the wooden table near the window.'
            TA='இந்த புத்தகம் மேசையின் மேல் இருக்கிறது. இன்று வானிலை நன்றாக உள்ளது.'
            def row(text):
                p.evaluate("""text=>{document.querySelector('#mithi-auto-qa')?.remove();const row=document.createElement('div');row.id='mithi-auto-qa';row.style='position:fixed;top:0;left:0;z-index:99999;background:white';document.body.append(row);window.assistantActions(row,text,-1);}""",text)
                return p.locator('#mithi-auto-qa button[aria-label="Read aloud"]')
            btn=row(EN);btn.click();d=p.get_by_role('dialog',name='Set up private reply voice')
            expect(d).to_be_visible();d.get_by_role('button',name='Close',exact=True).last.click()
            assert not external and not speech and p.evaluate('!fx.mic && !fx.pcm.length && prefs.deviceReplyChoice==="ask"')
            # The real call entry reserves this gesture for setup too, no mic.
            p.locator('#voice-shortcut').click();expect(d).to_be_visible();d.get_by_role('button',name='Close',exact=True).last.click()
            assert not external and p.evaluate('!fx.mic && !activeCall')
            if not local:
                p.evaluate("""()=>{fx.request=boundedDictationRequest;fx.hold=true;
                    boundedDictationRequest=(...args)=>{if(fx.hold&&args[0]==='/api/session'){fx.hold=false;return new Promise((resolve,reject)=>{fx.release=()=>fx.request(...args).then(resolve,reject);});}return fx.request(...args);};}""")
                btn.click();d.get_by_role('button',name='Download & install').click();wait(p,'typeof fx.release==="function"')
                d.get_by_role('button',name='Close',exact=True).last.click();p.evaluate('()=>fx.release()');p.wait_for_timeout(350)
                assert not external and p.evaluate('!fx.mic && !fx.pcm.length && prefs.deviceReplyChoice==="ask"')
                p.evaluate("()=>{boundedDictationRequest=fx.request;delete fx.release;}")
            btn.click();d.get_by_role('button',name='Keep existing voice').click()
            wait(p,'prefs.deviceReplyChoice==="configured" && !document.querySelector("dialog[open]")')
            assert p.evaluate("publisherVoice.setupReplyVoice()===false") and not external
            # Explicit Settings opt-in can replace that default preference; it
            # never overwrites an explicit browser or personal provider voice.
            p.evaluate("async()=>await savePreferences({voice:'explicit-test-browser-voice'})")
            assert p.evaluate("publisherVoice.setupReplyVoice(true)===false") and not external
            p.evaluate("async()=>await savePreferences({voice:'',deviceReplyChoice:'ask'})")
            btn.click();d.get_by_role('button',name='Download & install').click()
            expect(d.get_by_text('Private reply voice is ready.',exact=False)).to_be_visible(timeout=230000)
            d.get_by_role('button',name='Close',exact=True).last.click()
            wait(p,'prefs.voice==="mithi:satvik" && prefs.dotVoice==="mithi:satvik" && prefs.deviceReplyChoice==="mithi" && publisherVoice.mithiInstalled && publisherVoice.textLidInstalled')
            assert not speech and p.evaluate('!fx.mic && !fx.pcm.length && !activeCall')
            print('PASS explicit Read/Call setup cancel, exact public installation without media, preferences saved only after both packs',flush=True)
            n=len(external)
            # A status promise from the old reply/voice cannot transfer
            # ownership of the reply to changed preferences or generation.
            for mutation in ("prefs.voice='mithi:charvi'","assistantGeneration++"):
                p.evaluate("""text=>{fx.originalPublisher=window.publisherVoice;fx.originalGeneration=assistantGeneration;let release;
                    window.publisherVoice={...fx.originalPublisher,status:()=>new Promise(resolve=>{fx.releaseStatus=()=>fx.originalPublisher.status().then(resolve)})};
                    fx.heldReply=speakCallSentence(text,null,new AbortController().signal,()=>{});
                }""",EN)
                wait(p,'typeof fx.releaseStatus==="function"')
                p.evaluate(mutation);p.evaluate('()=>fx.releaseStatus()')
                assert 'playback stopped' in p.evaluate('()=>fx.heldReply').lower()
                assert p.evaluate('!fx.pcm.length && !fx.detected.length') and len(external)==n
                p.evaluate("""()=>{window.publisherVoice=fx.originalPublisher;prefs.voice='mithi:satvik';assistantGeneration=fx.originalGeneration;delete fx.releaseStatus;}""")
            print('PASS held publisher status cannot re-own old reply after voice or generation change',flush=True)
            btn=row(EN);btn.click();wait(p,'fx.pcm.length>0',100000);expect(btn).to_be_visible(timeout=90000)
            assert p.evaluate("fx.detected.at(-1)?.language==='en' && fx.pcm.at(-1)[0]>44 && fx.pcm.at(-1)[1]>0")
            count=p.evaluate('fx.pcm.length')
            row(TA).click();wait(p,f'fx.pcm.length>{count}',100000);expect(p.locator('#mithi-auto-qa button[aria-label="Read aloud"]')).to_be_visible(timeout=90000)
            assert p.evaluate("fx.detected.at(-1)?.language==='ta' && fx.pcm.at(-1)[0]>44 && fx.pcm.at(-1)[1]>0")
            print('PASS actual automatically classified English and Tamil non-silent local Mithi audio',p.evaluate('fx.pcm'),flush=True)
            count=p.evaluate('fx.pcm.length')
            row('நன்றி.').click();wait(p,f'fx.pcm.length>{count}',100000)
            expect(p.locator('#mithi-auto-qa button[aria-label="Read aloud"]')).to_be_visible(timeout=90000)
            assert p.evaluate("fx.detected.at(-1)?.language==='ta' && fx.pcm.at(-1)[1]>0")
            print('PASS short distinctive Tamil supported with actual broad-model evidence',flush=True)
            if not local:
                # Sky Dive's optional speech is still a separate explicit
                # setting. A benign negative instruction cannot execute any
                # action; its whole local notice is classified only after the
                # real Read answers aloud switch is enabled.
                if width<600:sidebar_action(p,'#sky-open')
                else:p.locator('#sky-open').click()
                sky=p.locator('#skydive');expect(sky).to_be_visible()
                field=sky.get_by_role('textbox',name='Control computer',exact=True)
                before=p.evaluate('fx.pcm.length');detected=p.evaluate('fx.detected.length')
                def safe_sky_notice():
                    field.fill('Do not open YouTube')
                    p.evaluate("document.querySelector('#skydive form').requestSubmit()")
                    expect(sky.locator('.sky-result')).to_contain_text('No action taken.')
                safe_sky_notice();p.wait_for_timeout(300)
                assert p.evaluate('!prefs.skySpeech && !mithiTTS.busy() && !fx.mic') and p.evaluate('fx.pcm.length')==before and p.evaluate('fx.detected.length')==detected
                def sky_switch(on):
                    p.evaluate('window.skydiveSettings()')
                    settings=p.get_by_role('dialog',name='Skydive settings')
                    settings.get_by_role('switch',name='Read answers aloud').set_checked(on)
                    wait(p,'prefs.skySpeech==='+str(on).lower())
                    settings.get_by_role('button',name='Save',exact=True).click()
                sky_switch(True);safe_sky_notice()
                # Exact local notice is conservatively ambiguous according to
                # the actual model. Do not lower thresholds to force speech.
                wait(p,f'fx.detected.length==={detected+1} && !mithiTTS.busy()',90000)
                expect(sky.locator('.sky-result')).to_contain_text('The reply language is unclear')
                assert p.evaluate('fx.detected.at(-1).language==="" && fx.classifyInputs.at(-1)==="No action taken. Use one clear positive command."')
                assert p.evaluate('fx.pcm.length')==before
                # No remembered site or browser grant. This UI-only request
                # produces a longer, clearly classified no-action notice.
                # The pinned WASM pilot assigns English p~.989 to this exact
                # existing notice; neither source nor confidence is modified.
                field.fill('Search for synthetic fixture')
                p.evaluate("document.querySelector('#skydive form').requestSubmit()")
                notice='Name the site to search first. No keywords were sent.'
                expect(sky.locator('.sky-result')).to_contain_text(notice)
                wait(p,f'fx.pcm.length>{before}',100000)
                wait(p,'!mithiTTS.busy()',90000)
                assert p.evaluate('fx.pcm.at(-1)[1]>0 && fx.detected.at(-1).language==="en" && !fx.mic')
                assert p.evaluate('fx.detected.length')==detected+2 and p.evaluate('fx.classifyInputs.at(-1)')==notice
                assert len(external)==n and not outside and not speech
                sky_switch(False);p.evaluate('window.closeSkydive()');expect(sky).to_be_hidden()
                print('PASS Sky default-off, real short ambiguity abstains, opted-in full clear no-action notice generates WAV, opt-out; no action/recording/upload',flush=True)
                # Exact foreground-started per-call consent, synthetic hidden
                # state and actual model/PCM. No unrelated tab inherits the
                # permission and no shared receipt status is skipped.
                receipt_fixture=True;before=p.evaluate('fx.pcm.length')
                result=p.evaluate("""async text=>{
                    const saved=activeCall,hidden=Object.getOwnPropertyDescriptor(document,'hidden');
                    let ctrl=new AbortController(),played=0,notices=[];
                    const call={id:'fixture-bg',mode:'dot',threadId:'dot',owner:window.account.storageKey,context:window.account.sessionContext,
                      generation:assistantGeneration,background:true,connected:true,muted:false,tinyASR:false,work:{abort:ctrl}};
                    activeCall=call;
                    Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
                    try{
                      notices.push(await speakCallSentence(text,null,ctrl.signal,()=>played++));
                      call.background=false;ctrl=new AbortController();call.work={abort:ctrl};
                      notices.push(await speakCallSentence(text,null,ctrl.signal,()=>played++));
                      call.background=true;call.muted=true;ctrl=new AbortController();call.work={abort:ctrl};
                      notices.push(await speakCallSentence(text,null,ctrl.signal,()=>played++));
                      call.muted=false;call.sharedTOD='fixture';call.sharedReplyVoice='device';call.sharedDeadline=performance.now()+120000;
                      ctrl=new AbortController();call.work={abort:ctrl,rid:'fixture-rid'};
                      notices.push(await sharedTODPlayback(call,text,'fixture-rid',ctrl.signal,()=>played++));
                      call.muted=true;notices.push(await sharedTODPlayback(call,text,'fixture-rid',ctrl.signal,()=>played++));
                      return {notices,played};
                    }finally{
                      ctrl.abort();activeCall=saved;
                      if(hidden)Object.defineProperty(document,'hidden',hidden);else delete document.hidden;
                    }
                }""",'நன்றி.')
                receipt_fixture=False
                assert result['played']==2 and result['notices'][0]=='' and 'stopped' in result['notices'][1].lower() and 'stopped' in result['notices'][2].lower() and result['notices'][3:]==['',''],result
                assert p.evaluate('fx.pcm.length')==before+2
                print('PASS explicit background TOD/managed exact guard actual PCM; no-consent hidden and muted turn stopped without declaring speech success',flush=True)
            count=p.evaluate('fx.pcm.length')
            for text in ('Hello!','Je vous remercie pour votre aide précieuse.','Hello, இன்று வானிலை நன்றாக உள்ளது.'):
                row(text).click();expect(p.locator('#mithi-auto-qa button[aria-label="Read aloud"]')).to_be_visible(timeout=30000)
                assert p.evaluate('fx.pcm.length')==count
            print('PASS short, unsupported and mixed reply abstention without fallback',flush=True)
            # Corrupt cached public executable-adjacent data; SW + worker
            # integrity must reject, and no hidden replacement download.
            p.evaluate("""async()=>{const n=(await caches.keys()).find(x=>/-textLid-[0-9a-f-]{36}$/.test(x));const c=await caches.open(n);const k=new URL('/voice-install/text-lid-assets/lid.176.ftz',location.origin);fx.saved=await c.match(k);fx.pack=n;await c.put(k,new Response('tamper'));}""")
            row(EN).click();expect(p.locator('#mithi-auto-qa button[aria-label="Read aloud"]')).to_be_visible(timeout=30000)
            assert p.evaluate('fx.pcm.length')==count and len(external)==n
            p.evaluate("""async()=>{const c=await caches.open(fx.pack);await c.put(new URL('/voice-install/text-lid-assets/lid.176.ftz',location.origin),fx.saved);delete fx.saved;}""")
            # Stop before model worker can produce an audible reply.
            row(EN).click();p.locator('#mithi-auto-qa button[aria-label="Stop reading"]').click()
            p.wait_for_timeout(500)
            assert p.evaluate('fx.pcm.length')==count
            if local:
                c.set_offline(True);wait(p,'navigator.onLine===false')
                row(EN).click();wait(p,f'fx.pcm.length>{count}',100000)
                expect(p.locator('#mithi-auto-qa button[aria-label="Read aloud"]')).to_be_visible(timeout=90000)
                c.set_offline(False);print('PASS same open local page warm offline device reply',flush=True)
            assert len(external)==n and not outside and not errors and not speech,(external,outside,errors,speech)
            assert all(method=='GET' and not cookie and not referer for _,method,cookie,referer in external)
            print('PASS cache tamper, Stop, no repeat download, no publisher cookie/referrer/POST, no speech upload',len(external),flush=True)
            if CALLS and not local:
                # Explicitly install the separately selected English
                # transcription pack; this is the third public attempt.
                p.evaluate("async()=>await savePreferences({sttEngine:'tinyasr',tinyAsrLanguage:'en',tinyAsrRememberModel:true,speechLanguage:'',handsFree:true})")
                p.evaluate("publisherVoice.dialog('asr',{lang:'en'})")
                asr=p.get_by_role('dialog',name='Install TinyASR model')
                asr.get_by_role('button',name='Download & install').click()
                expect(asr.get_by_text('Detected-language model installed.',exact=False)).to_be_visible(timeout=150000)
                print('PASS explicit third publisher EN ASR model install alongside both reply packs',flush=True)
                asr.get_by_role('button',name='Close',exact=True).last.click()
                p.evaluate("()=>{window.qaRealFetch=fetchServerTtsBlob;fx.micStarts=fx.micStops=0;}");p.evaluate(CAPTURE)
                p.evaluate("""()=>{fetchServerTtsBlob=qaRealFetch;fx.holdPlayback=true;
                    const confirm=window.confirm.bind(window);window.confirm=m=>m.startsWith('Use TinyASR')||m.startsWith('Continue TOD audio across chats and tabs?')?true:confirm(m);
                }""")
                pcm=(ROOT/'tests/fixtures/speech/en.f32').read_bytes()
                assert hashlib.sha256(pcm).hexdigest()=='ec091f5a9d5ae9c70ccd21262d66cc8e762fbbf911f9ca0ec402e5f0364dc638'
                call_allowed=True;n=len(external)
                for mode in ('ordinary','tod'):
                    if mode=='tod':
                        if width<600:sidebar_action(p,'#dot-mode-btn')
                        else:p.locator('#dot-mode-btn').click()
                        wait(p,'activeThreadId==="dot" && !input.disabled')
                    detected=p.evaluate('fx.detected.length');payloads=len(chats)
                    p.locator('#voice-shortcut' if mode=='ordinary' else '#call-open').click()
                    wait(p,"activeCall?.phase==='Listening' && !!activeCall?.tinyTurn?.tinySession && !!activeCall.device",80000)
                    # The call gesture intentionally unlocks output with a tiny
                    # silent WAV. Only non-silent audio after Listening counts.
                    started=p.evaluate('fx.pcm.length')
                    print('PASS',mode,'call opened selected exact device ASR',flush=True)
                    for i in range(0,len(pcm),3200*4):
                        p.evaluate('b=>{const a=Uint8Array.from(atob(b),c=>c.charCodeAt(0));fx.samples(new Float32Array(a.buffer));}',base64.b64encode(pcm[i:i+3200*4]).decode())
                        p.wait_for_timeout(200)
                    for _ in range(5):
                        p.evaluate("if(activeCall?.phase==='Listening')fx.samples(new Float32Array(3200))")
                        p.wait_for_timeout(200)
                    wait(p,f'fx.pcm.length>{started} && fx.pcm.at(-1)[1]>0 && activeCall?.phase==="Speaking"',90000)
                    assert p.evaluate(f'fx.detected.length==={detected+1} && fx.detected.at(-1).language==="en" && fx.pcm.at(-1)[1]>0')
                    assert p.evaluate('!activeCall.device && !activeCall.monitor && !activeCall.tinyTurn && fx.micStarts===fx.micStops && mithiTTS.busy()')
                    assert len(chats)==payloads+1 and 'meeting notes' in str(chats[-1]).lower(),chats[-1:]
                    p.locator('#call-mute').click();wait(p,'activeCall?.muted && !mithiTTS.busy() && !activeCall.device && !activeCall.monitor',15000)
                    p.locator('#call-mute').click();wait(p,"activeCall?.phase==='Listening'",80000)
                    p.locator('#call-end').click();wait(p,'!activeCall && fx.micStarts===fx.micStops')
                    print('PASS',mode,'actual TinyASR → local mock full reply → actual auto Mithi English, no microphone while speaking, mute/end',flush=True)
                assert len(external)==n and not outside and not speech and not errors
            # Revocation removes only the detector, not the Mithi voice or
            # previous ASR pack. Next setup never downloads by itself.
            assert p.evaluate("publisherVoice.purge('textLid')")
            assert p.evaluate("async()=>!(await publisherVoice.have('textLid')) && await publisherVoice.have('mithi')")
            after=len(external);row(EN).click();expect(d).to_be_visible()
            d.get_by_role('button',name='Close',exact=True).last.click()
            assert len(external)==after and not outside and not speech and not errors
            print('PASS independent detector opt-out and explicit setup, no automatic reinstall',flush=True)

        finally:c.close();b.close();srv.shutdown();srv.server_close()
if __name__=='__main__':run()
