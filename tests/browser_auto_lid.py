"""Actual signed-in composer auto-language local publisher proof.
Use previously verified public assets and licensed local fixtures; external
requests are substituted by exact public bytes. All microphones are synthetic,
all accounts disposable; shared quota response is a local 429 fixture."""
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
from tests.sidebar_entry import sidebar_action
ROOT=Path(__file__).resolve().parents[1]
MANIFEST=json.loads((ROOT/'web/voice-install/manifest.json').read_text())
ASSETS=Path(os.environ['AUTO_LID_ASSETS'])
CLIPS=json.loads(Path(os.environ.get('AUTO_LID_CLIPS',ROOT/'tests/fixtures/speech/auto-lid-manifest.json')).read_text())
REMOTE={v['url']:v for v in MANIFEST['assets'].values() if not v.get('file') and v['group'] in ('asr','lid')}
def raw(name):return Path(name).read_bytes()
# This fixture is compatible with the separate capture-lifecycle handshake:
# first quiet sample proves the graph is delivering, not speech.
MEDIA=r"""
window.fx={nodes:[],streams:[],rate:16000};
class Link {connect(x){return x;}disconnect(){}}
window.AudioContext=class extends EventTarget {
 constructor(){super();this.sampleRate=16000;this.state='running';this.destination={};this.audioWorklet={addModule:async()=>{}};}
 createMediaStreamSource(){return new Link();}
 async resume(){} async close(){this.state='closed';}
};
window.AudioWorkletNode=class extends Link {
 constructor(){super();const self=this;
 this.port={onmessage:null,close(){clearInterval(self.idle);this.onmessage=null}};
 fx.node=this;fx.nodes.push(this);
 setTimeout(()=>this.port.onmessage?.({data:new Float32Array(128)}),40);
 // Real captured silence still emits PCM. Match 16 kHz cadence while
 // synthetic media is live; burst fixtures below model the spoken sample.
 this.idle=setInterval(()=>{if(!fx.feeding&&fx.node===this&&fx.streams.at(-1)?.readyState==='live')this.port.onmessage?.({data:new Float32Array(3200)});},200);}
 disconnect(){clearInterval(this.idle)}
};
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{
 const t=new EventTarget();t.readyState='live';t.enabled=true;t.muted=false;t.stop=()=>{t.readyState='ended'};
 fx.streams.push(t);return {getTracks:()=>[t],getAudioTracks:()=>[t]};
}});
fx.feed=async(b64,from=0,to=null)=>{
 const a=atob(b64),u=new Uint8Array(a.length);for(let i=0;i<a.length;i++)u[i]=a.charCodeAt(i);
 const x=new Float32Array(u.buffer).slice(from,to??u.length/4);
 fx.feeding=true;
 try{for(let i=0;i<x.length;i+=3200){if(fx.streams.at(-1)?.readyState!=='live')break;fx.node.port.onmessage?.({data:x.slice(i,i+3200)});await new Promise(r=>setTimeout(r,200));}}
 finally{fx.feeding=false;}
};
"""
def wait(p,s,timeout=30000):
    until=time.monotonic()+timeout/1000
    while time.monotonic()<until:
        if p.evaluate("()=>Boolean("+s+")"):return
        p.wait_for_timeout(100)
    state=p.evaluate("()=>({prefs:window.prefs?.sttEngine,phase:capture?.phase,lang:capture?.tinyLang,frames:capture?.totalFrames,buffer:capture?.autoPendingFrames,engine:!!capture?.tinyEngine,status:micStatus.textContent,dialog:[...document.querySelectorAll('dialog[open]')].map(d=>d.getAttribute('aria-label'))})")
    raise AssertionError((s,state))
def close(d):d.get_by_role('button',name='Close',exact=True).last.click()
def install(d,success):
    d.get_by_role('button',name='Download & install').click()
    expect(d.get_by_text(success,exact=False)).to_be_visible(timeout=120000)
    close(d)
def feed(p,b,from_=0,to=None):
    p.evaluate("([b,f,t])=>fx.feed(b,f,t)",[base64.b64encode(b).decode(),from_,to])
def run():
    os.environ['BOT_BROWSER_VOICE_INSTALLER']='1'
    width=int(os.environ.get('AUTO_LID_VIEWPORT','390'))
    en=next(x for x in CLIPS if x['id']=='en-test-10492135991603561867')
    ta=next(x for x in CLIPS if x['id']=='ta-test-10555982178268372892')
    EN,TA=raw(en['fixture']),raw(ta['fixture'])
    for row,pcm in ((en,EN),(ta,TA)):
        if row.get('pcm_sha256'):assert hashlib.sha256(pcm).hexdigest()==row['pcm_sha256']
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'https://127.0.0.1:{srv.server_port}'
        srv.accounts=Accounts(Path(tmp)/'db',lambda p:Chat(p,MockAdapter()));srv.accounts.origin=origin;srv.local_personal_keys=False
        cert=Path(tmp)/'cert';key=Path(tmp)/'key'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-keyout',str(key),'-out',str(cert),'-days','1','-nodes','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,key);srv.socket=tls.wrap_socket(srv.socket,server_side=True)
        Thread(target=srv.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.environ['OXYGEN_TEST_CHROMIUM'],args=['--disable-background-networking','--ignore-certificate-errors'])
            c=b.new_context(ignore_https_errors=True,service_workers='allow',viewport={'width':width,'height':844},has_touch=width<600,is_mobile=width<600)
            c.add_init_script(MEDIA);outside=[];requests=[];speech=[];errors=[]
            def route(r):
                url=r.request.url;path=url.removeprefix(origin)
                if url.startswith(origin+'/') or url.startswith('blob:'):
                    if path=='/api/shared-free-voice/status':
                        return r.fulfill(json={'available':True,'transcription':True,'reviewedText':True,'livePrefixAvailable':False})
                    if path=='/api/shared-free-voice/transcribe':
                        speech.append('synthetic shared quota 429');return r.fulfill(status=429,json={'error':'Shared speech limit reached.'})
                    if path=='/api/shared-free-voice/cancel':return r.fulfill(json={'ok':True})
                    if r.request.method=='POST' and any(x in path for x in ('/tts','/transcri','/api/chat','/api/shared-tod-call','/api/skydive')):
                        speech.append(path);return r.abort()
                    return r.continue_()
                if url in REMOTE:
                    meta=REMOTE[url];name=url.rsplit('/',1)[1];f=ASSETS/name
                    if not f.is_file():outside.append('missing '+name);return r.abort()
                    data=f.read_bytes();assert len(data)==meta['bytes'] and hashlib.sha256(data).hexdigest()==meta['sha256']
                    requests.append((name,r.request.method,r.request.headers.get('cookie'),r.request.headers.get('referer')))
                    return r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*','Content-Type':'application/octet-stream'},body=data)
                outside.append(url);return r.abort()
            c.route('**/*',route)
            assert c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic speech fixture','email':secrets.token_hex(6)+'@example.test','password':secrets.token_urlsafe(20)}).ok
            p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('console',lambda m:print('console',m.text[:180],flush=True) if m.type=='error' else None)
            p.on('dialog',lambda d:d.accept());p.goto(origin)
            wait(p,'window.account && !input.disabled && window.publisherVoice.enabled && !!navigator.serviceWorker.controller && micConfig?.ready')
            p.evaluate('()=>{micConfig={...micConfig,sharedSpeechPilotConfigured:true};syncDictationUI()}')
            mic=p.locator('#mic');stop=p.locator('#dictation-confirm');field=p.locator('#message')
            mic.click();choice=p.get_by_role('dialog',name='Choose dictation')
            expect(choice).to_be_visible();choice.get_by_role('button',name='Cancel').click()
            assert not requests and p.evaluate('()=>fx.streams.length===0')
            mic.click();choice.get_by_role('button',name='Continue limited speech').click()
            wait(p,'prefs.deviceDictationChoice==="configured" && !document.querySelector("dialog[open]")')
            field.fill('Keep this draft');mic.click();wait(p,"capture?.phase==='recording'");feed(p,EN,0,32000);stop.click()
            expect(p.get_by_text('Shared speech limit reached. No automatic retry or fallback.',exact=False)).to_be_visible(timeout=30000)
            expect(field).to_have_value('Keep this draft')
            assert speech==['synthetic shared quota 429'] and not requests
            p.get_by_role('button',name='Use private speech').click();choice.get_by_role('button',name='Enable automatic speech').click()
            dlg=p.get_by_role('dialog',name='Enable automatic private speech')
            before=p.evaluate('()=>fx.streams.length')
            # Close while exact account check is pending: no late worker or asset request.
            p.evaluate('''()=>{fx.request=boundedDictationRequest;fx.hold=true;boundedDictationRequest=(...args)=>{
                if(fx.hold&&args[0]==='/api/session'){fx.hold=false;return new Promise(resolve=>fx.release=()=>resolve(fx.request(...args)));}
                return fx.request(...args);
            }}''')
            dlg.get_by_role('button',name='Download & install').click();wait(p,'typeof fx.release==="function"')
            close(dlg);p.evaluate('()=>fx.release()');p.wait_for_timeout(400)
            assert not requests and p.evaluate('()=>fx.streams.length')==before
            p.evaluate('()=>{boundedDictationRequest=fx.request;delete fx.release}')
            p.get_by_role('button',name='Use private speech').click();choice.get_by_role('button',name='Enable automatic speech').click()
            install(dlg,'Automatic language detection enabled.')
            wait(p,"prefs.sttEngine==='tinyasr-auto' && prefs.tinyAsrRememberModel")
            assert p.evaluate('()=>fx.streams.length')==before and len(requests)==3
            assert p.evaluate("()=>{const map={af:'',no:'no-Bokmål',zh:'zh-Hans',uz:'uz-Cyrl',ta:'ta'};return typeof autoMapLanguage==='function'&&autoMapLanguage('ca',{languageToPack:{ta:'pack'}})==='';}")
            print('PASS first-run cancel, explicit limited choice, actual local synthetic 429, cancelled delayed entitlement, private language detector install without mic/upload',flush=True)
            # Tampered retained weights are rejected before acquiring physical media.
            p.evaluate('''async()=>{
                const keys=await caches.keys(),name=keys.find(x=>/-lid-[0-9a-f-]{36}$/.test(x));
                const cache=await caches.open(name),key=new URL('/voice-install/lid-assets/tinylid.bin.gz',location.origin);
                fx.original=await cache.match(key);fx.lidCache=name;
                await cache.put(key,new Response('corrupt'));
            }''')
            field.fill('Protected draft');mic.click();wait(p,'!capture && micStatus.textContent.includes("could not start")',30000)
            assert p.evaluate('()=>fx.streams.length')==before and len(requests)==3
            expect(field).to_have_value('Protected draft')
            p.evaluate('''async()=>{const cache=await caches.open(fx.lidCache);await cache.put(new URL('/voice-install/lid-assets/tinylid.bin.gz',location.origin),fx.original);delete fx.original}''')
            print('PASS corrupted installed LID refused before microphone; original fixture restored',flush=True)
            # First detected pack needs explicit consent; no hidden download.
            def first_pack(clip,lang):
                starts=len(requests);mic.click();wait(p,"capture?.phase==='recording'");feed(p,clip)
                wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
                if p.evaluate('()=>!!capture'):stop.click()
                detected=p.get_by_role('dialog',name='Install TinyASR model')
                expect(detected.get_by_text('Detected language: '+lang,exact=False)).to_be_visible(timeout=30000)
                assert len(requests)==starts
                assert p.evaluate("()=>fx.streams.at(-1).readyState==='ended' && capture===null")
                install(detected,'Detected-language model installed.')
                assert len(requests)==starts+3  # same WASM/VAD + one language pack
                assert p.evaluate('()=>capture===null')
                actual=p.evaluate("async()=>readAutoSpeechHint(await window.getTinyAsrCatalog())")
                assert actual==("en" if lang=="English" else "ta"),"missing explicitly installed language hint"
                print('PASS actual detected',lang,'pack only on explicit install and microphone off',flush=True)
            def live(clip,lang,look):
                field.fill('');starts=len(requests);mic.click();wait(p,"capture?.phase==='recording'")
                assert p.evaluate("!!capture?.autoWarm?.engine && !capture.tinyEngine"),"retained decoder not ready before recording"
                # Real repeated utterances supply enough evidence to observe two windows.
                # Feed first and remaining samples separately to exercise live probing.
                feed(p,clip,0,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
                feed(p,clip,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
                if not p.evaluate('()=>!!capture?.tinyEngine'):
                    feed(p,clip,0,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
                if not p.evaluate('()=>!!capture?.tinyEngine'):
                    feed(p,clip,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
                wait(p,'capture?.tinyEngine && capture.tinyLang==='+json.dumps(lang),60000)
                # Wait for a meaningful evolving partial with the actual
                # microphone still recording. Do not push synthetic speech
                # faster than 16 kHz or add another repeated phrase merely to
                # keep the cap busy after sufficient stable voiced evidence.
                anchor="/water|minute/i" if lang=="en" else "/வெடி|ஆளுநர்|அலுவலக|அதிகாரி/u"
                wait(p,'capture?.phase==="recording" && '+anchor+'.test(input.value)',60000)
                draft=field.input_value();assert look(draft),draft
                assert len(requests)==starts and speech==['synthetic shared quota 429']
                print('PASS actual live draft before Stop',lang,draft[:180],flush=True)
                stop.click();wait(p,'!capture && tinyAsrLease===null',60000);final=field.input_value();assert look(final)
                assert ("water" in final.lower() or "minute" in final.lower()) if lang=="en" else ("அலுவலக" in final or "ஆளுநர்" in final or "அதிகாரி" in final),final
                print('PASS actual Stop final',lang,final[:180],flush=True)
            field.fill('');first_pack(EN,'English');live(EN,'en',lambda x:any(q.isalpha() and q.isascii() for q in x))
            # Dot composer uses the same path, not managed hosted Voice calls.
            if width<600:sidebar_action(p,'#dot-mode-btn')
            else:p.locator('#dot-mode-btn').click()
            wait(p,'activeThreadId==="dot" && !input.disabled')
            field.fill('');first_pack(TA,'Tamil');live(TA,'ta',lambda x:any('\u0b80'<=q<='\u0bff' for q in x))
            # First strong language can prewarm only the already-installed
            # decoder; cancellation closes the lease before any PCM is sent.
            field.fill('Keep warm-cancel draft');before=len(requests)
            p.evaluate('''()=>{fx.savedDecoder=window.openTinyAsrSession;fx.prewarmWrites=0;fx.prewarmCalls=0;
                window.openTinyAsrSession=async o=>{fx.prewarmCalls++;const e=await fx.savedDecoder(o);
                    return {...e,write:a=>{fx.prewarmWrites++;return e.write(a);}};};
            }''')
            mic.click();wait(p,"capture?.phase==='recording'")
            wait(p,'capture?.autoWarm?.engine && fx.prewarmCalls===1',15000)
            feed(p,TA,0,16000)
            # No strong voiced decision has had time to form.

            assert p.evaluate('fx.prewarmWrites===0 && !capture.tinyEngine')
            p.locator('#dictation-cancel').click()
            wait(p,'!capture && tinyAsrLease===null && fx.streams.at(-1).readyState==="ended"')
            expect(field).to_have_value('Keep warm-cancel draft');assert len(requests)==before and p.evaluate('fx.prewarmWrites===0')
            p.evaluate('()=>{window.openTinyAsrSession=fx.savedDecoder;}')
            print('PASS speculative retained decoder receives zero PCM before stable language; cancel clears worker/track and keeps draft',flush=True)
            # A repeat-use tap may wait for the explicitly installed retained
            # code, but cannot open a microphone until preparation succeeds.
            p.evaluate('''()=>{fx.beforeGrant=window.openTinyAsrSession;
                window.openTinyAsrSession=async o=>{await new Promise(r=>fx.releaseWarm=r);
                    if(o.abortSignal.aborted||!o.isCurrent())throw Error('Cancelled');return fx.beforeGrant(o);};
            }''')
            n=p.evaluate('fx.streams.length');mic.click();wait(p,'capture?.phase==="starting" && typeof fx.releaseWarm==="function"')
            assert p.evaluate('fx.streams.length')==n
            p.locator('#dictation-cancel').click();p.evaluate('()=>fx.releaseWarm()')
            wait(p,'!capture && tinyAsrLease===null')
            assert p.evaluate('fx.streams.length')==n and len(requests)==before
            p.evaluate('()=>{window.openTinyAsrSession=fx.beforeGrant;}')
            print('PASS retained decoder preparation stays mic-off; cancelling late readiness opens no device or worker',flush=True)
            if width>=600:
                # A deliberately delayed actual decoder makes the 12-second
                # bounded local buffer pause. Partial publication is not
                # "live mic": track must be ended, user still chooses Stop.
                field.fill('');before=len(requests)
                p.evaluate("forgetAutoSpeechHint()")
                p.evaluate('''()=>{fx.delayed=window.openTinyAsrSession;
                    window.openTinyAsrSession=async o=>{await new Promise(r=>setTimeout(r,8500));
                        if(!o.isCurrent()||o.abortSignal?.aborted)throw Error('Stopped');return fx.delayed(o);};
                }''')
                mic.click();wait(p,"capture?.phase==='recording'")
                feed(p,TA);feed(p,TA,0,48000);wait(p,"capture?.phase==='held'",20000)
                assert p.evaluate('fx.streams.at(-1).readyState==="ended"')
                wait(p,"capture?.phase==='held' && input.value.trim().length>0",18000)
                assert any('\u0b80'<=q<='\u0bff' for q in field.input_value()) and p.evaluate('fx.streams.at(-1).readyState==="ended"')
                stop.click();wait(p,'!capture && tinyAsrLease===null',60000)
                assert any('\u0b80'<=q<='\u0bff' for q in field.input_value()) and len(requests)==before
                p.evaluate('()=>{window.openTinyAsrSession=fx.delayed;}')
                print('PASS deliberately slow real Tamil decoder: bounded mic-off held preview, explicit Stop final, no new pack or worker leak',flush=True)
            # A constructed cross-language clip is not natural Tanglish, but
            # should never silently install a third language or send speech.
            field.fill('Saved draft');before=len(requests);mic.click();wait(p,"capture?.phase==='recording'")
            feed(p,TA,0,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine');feed(p,EN,0,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
            if p.evaluate('()=>!!capture'):stop.click()
            unclear=p.get_by_role('dialog',name='Language not clear');expect(unclear).to_be_visible(timeout=30000)
            unclear.get_by_role('button',name='Speak again').click();expect(field).to_have_value('Saved draft')
            assert len(requests)==before
            # A real silent sample is not a language ambiguity or fake transcript.
            mic.click();wait(p,"capture?.phase==='recording'")
            p.evaluate("()=>{for(let i=0;i<10;i++)fx.node.port.onmessage({data:new Float32Array(3200)});}")
            stop.click();wait(p,'!capture && micStatus.textContent.includes("No spoken language detected")')
            expect(field).to_have_value('Saved draft');assert len(requests)==before
            # The hosted managed call cannot silently interpret client text as a receipt.
            starts=p.evaluate('()=>fx.streams.length')
            p.evaluate("micConfig.sharedTODCallConfigured=true;window.sharedDemoSelected=()=>false")
            p.locator('#call-open').click()
            assert p.evaluate('()=>!activeCall && fx.streams.length')==starts
            expect(p.get_by_text('Managed or hosted shared calls require their configured audio service.',exact=False)).to_be_visible()
            p.evaluate("micConfig.sharedTODCallConfigured=false;window.sharedDemoSelected=()=>false")
            assert speech==['synthetic shared quota 429'] and not outside and not errors,(speech,outside,errors)
            assert all(method=='GET' and not cookie and not referer for _,method,cookie,referer in requests),requests
            print('PASS ambiguous mixed speech: explicit retry/one-use selection, no third download or service, draft preserved. External intercepted pack files',len(requests),'speech posts',speech,flush=True)
            if width>=600:
                # Actual cookie loss after the retained decoder is speculative
                # must never disclose a late transcript or hold a worker.
                field.fill('Private pending draft');before=len(requests)
                p.evaluate("forgetAutoSpeechHint()")
                p.evaluate('''()=>{fx.cookieDecoder=window.openTinyAsrSession;fx.cookieWrites=0;
                    window.openTinyAsrSession=async o=>{const e=await fx.cookieDecoder(o);fx.cookieReady=true;
                        await new Promise(r=>fx.releaseCookie=r);
                        return {...e,write:a=>{fx.cookieWrites++;return e.write(a);}};};
                }''')
                mic.click();wait(p,"capture?.phase==='recording'");feed(p,TA);feed(p,TA,0,48000)
                wait(p,"capture?.tinyLang==='ta' && fx.cookieReady && typeof fx.releaseCookie==='function'",18000)
                c.clear_cookies();p.evaluate('()=>fx.releaseCookie()')
                wait(p,'!capture && tinyAsrLease===null && fx.streams.at(-1).readyState==="ended"',60000)
                assert p.evaluate('fx.cookieWrites===0') and not any('\u0b80'<=q<='\u0bff' for q in field.input_value()) and len(requests)==before
                assert speech==['synthetic shared quota 429'] and not outside and not errors
                print('PASS actual test cookie loss during prewarm; no late transcript, pack request or retained worker',flush=True)
            c.close();b.close()
        finally:srv.shutdown();srv.server_close()
if __name__=='__main__':run()
