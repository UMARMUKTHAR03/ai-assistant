"""Exact prior public installer -> current SW upgrade, local fixtures only.

Needs previously staged pinned models. The compact fixture contains only the exact prior manifest and three installer/SW code files; hash verified.
No actual provider, real microphone or external network requests. The real
prior installer genuinely creates ASR/Mithi index, stage and attempt history.
"""
import base64,hashlib,json,os,zipfile
from pathlib import Path
from tempfile import TemporaryDirectory
from functools import partial
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend import voice_install as v
from tests.browser_assistant_controls import Quiet
from tests.browser_auto_lid import MEDIA,wait,CLIPS,raw,ASSETS
def install_old(p,group):
    p.evaluate("g=>publisherVoice.dialog(g)",group)
    d=p.get_by_role("dialog",name="Install TinyASR model" if group=="asr" else "Install Mithi Tiny voice")
    d.get_by_role("button",name="Download & install").click()
    expect(d.get_by_text("Verified model installed.",exact=False)).to_be_visible(timeout=180000)
    d.get_by_role("button",name="Close",exact=True).last.click()
ROOT=Path(__file__).resolve().parents[1]
# Exact prior deployed equivalent repository tree 0c2e65ff07f235fb42d5bde81406d495b8e35c49
# local commit 67d6c670b38 / hosted ca911da9bf4; test-only compact snapshot.
LEGACY_FIXTURE=ROOT/'tests/fixtures/speech/legacy-public-voice-cache.zip'
OLD_FILES=('manifest.json','common.js','installer.js','sw.js')
def run():
    os.environ['BOT_BROWSER_VOICE_INSTALLER']='1'
    en=next(x for x in CLIPS if x['id']=='en-test-10492135991603561867');pcm=raw(en['fixture'])
    mithi=Path(os.environ['PUBLISHER_TEST_MITHI'])
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        old=Path(tmp)/'old';old.mkdir()
        original=(v.DIR,v.DOC,v.VERSION,v.JS_BASE)
        with zipfile.ZipFile(LEGACY_FIXTURE) as z:
            assert set(z.namelist())==set(OLD_FILES)
            for name in OLD_FILES:
                assert z.getinfo(name).file_size<100000
                (old/name).write_bytes(z.read(name))
        data=[(old/name).read_bytes() for name in OLD_FILES]
        assert hashlib.sha256(b''.join(data)).hexdigest()==v.LEGACY_NAMESPACE
        olddoc=json.loads(data[0])
        assert all(oldmeta==v.DOC['assets'][path] for path,oldmeta in olddoc['assets'].items())
        # Serve exact previous installer and SW prefix, not a mock pointer.
        v.DIR,v.DOC,v.VERSION=old,olddoc,v.LEGACY_NAMESPACE
        v.JS_BASE=('const VOICE_MANIFEST='+json.dumps(olddoc,ensure_ascii=True,separators=(',',':'))+';\nconst VOICE_VERSION='+json.dumps(v.VERSION)+';\n').encode()+data[1]
        srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(Path(tmp)/'local.sqlite3',MockAdapter()),transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.environ['OXYGEN_TEST_CHROMIUM'],args=['--disable-background-networking'])
            c=b.new_context(service_workers='allow',viewport={'width':1363,'height':900})
            c.add_init_script(MEDIA);outside=[];requests=[];posts=[];errors=[]
            remote={m['url']:(k,m) for k,m in original[1]['assets'].items() if 'file' not in m}
            def route(r):
                url=r.request.url;path=url.removeprefix(origin)
                if url.startswith(origin+'/') or url.startswith('blob:'):
                    if r.request.method=='POST' and any(x in path for x in ('/tts','/transcri','/api/chat','/api/shared-tod-call','/api/skydive')):posts.append(path);return r.abort()
                    return r.continue_()
                if url in remote:
                    path,meta=remote[url]
                    asset=mithi/path.removeprefix('/mithi/') if path.startswith('/mithi/') else ASSETS/path.rsplit('/',1)[-1]
                    data=asset.read_bytes();assert len(data)==meta['bytes'] and hashlib.sha256(data).hexdigest()==meta['sha256']
                    requests.append((path,r.request.method,r.request.headers.get('cookie'),r.request.headers.get('referer')))
                    return r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*','Content-Type':'application/octet-stream'},body=data)
                outside.append(url);return r.abort()
            c.route('**/*',route);p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(origin)
            wait(p,'!window.account && !input.disabled && window.publisherVoice.enabled && !!navigator.serviceWorker.controller && micConfig?.ready')
            p.evaluate("async()=>await savePreferences({sttEngine:'tinyasr',tinyAsrLanguage:'en'})")
            install_old(p,'asr');install_old(p,'mithi')
            assert p.evaluate("publisherVoice.have('asr','en')") and p.evaluate("publisherVoice.have('mithi')")
            old_keys=p.evaluate("async()=>await caches.keys()")
            assert all(v.LEGACY_NAMESPACE in n for n in old_keys if n.startswith('chattpg-public-voice'))
            count=len(requests)
            assert count>3 and p.evaluate("fx.streams.length") == 0
            print('PASS exact legacy installer ASR+Mithi, old pointer and two download attempts',count,flush=True)
            # Switch server implementation back to the current exact files.
            v.DIR,v.DOC,v.VERSION,v.JS_BASE=original
            # Old online SW must not serve assets once status version changed.
            assert p.evaluate("async()=>(await fetch('/tinyasr/worker.js')).status") == 503
            p.evaluate("async()=>{(await navigator.serviceWorker.getRegistration()).update()}")
            end=__import__('time').monotonic()+20
            while __import__('time').monotonic()<end:
                status=p.evaluate("publisherVoice.status()")
                if status and status.get('version')==v.VERSION and status.get('enabled'):break
                p.wait_for_timeout(100)
            else:raise AssertionError(status)
            assert status['asr']=='en-ru-uk.tzf.gz' and status['mithi']=='all',status
            assert p.evaluate("async()=>await caches.keys()")==old_keys and len(requests)==count
            # Decode a real pinned WAV/PCM fixture using upgraded worker and
            # previous stage. Verify actual local inference without reinstall.
            answer=p.evaluate("""async b64=>{
                const x=Uint8Array.from(atob(b64),v=>v.charCodeAt(0));
                const s=await window.openTinyAsrSession({lang:'en',mode:'file',rememberModel:true});
                try{await s.write(new Float32Array(x.buffer));return await s.finish();}finally{s.cancel();}
            }""",base64.b64encode(pcm).decode())
            assert 'water' in answer.lower(),answer
            p.evaluate("async()=>await savePreferences({voice:'mithi:satvik',speechLanguage:'ta'})")
            p.evaluate("()=>{window.qaAudio=[];const old=URL.createObjectURL.bind(URL);URL.createObjectURL=b=>{if(b?.type==='audio/wav')b.arrayBuffer().then(buf=>qaAudio.push(buf.byteLength));return old(b)};}")
            assert p.evaluate("async()=>await speakCallSentence('நன்றி.',null,new AbortController().signal,()=>{})") == ''
            wait(p,'qaAudio.length===1')
            assert len(requests)==count and not posts
            print('PASS upgraded SW reuses real old ASR and Mithi bytes, actual English decode + Tamil WAV; zero new publisher GETs',flush=True)
            # Actual Voice settings select must show saved manual mode until
            # explicitly successful detector install; close and bad import do
            # not change the account preference or open media.
            p.evaluate("()=>showPreferences('voice')")
            select=p.get_by_role('combobox',name='Speech-to-text engine')
            expect(select).to_have_value('tinyasr')
            select.select_option('tinyasr-auto')
            d=p.get_by_role('dialog',name='Enable automatic private speech')
            expect(d).to_contain_text('normal and TOD dictation')
            expect(d).to_contain_text('eligible foreground ordinary local or connected-model calls')
            expect(d).to_contain_text('Sky Dive needs an explicitly selected supported engine')
            expect(d).to_contain_text('managed shared calls keep their required audio workflow')
            d.get_by_role('button',name='Close',exact=True).last.click()
            expect(select).to_have_value('tinyasr')
            select.select_option('tinyasr-auto')
            d.get_by_label('Choose verified model package').set_input_files({'name':'bad.chattpg-voicepack','mimeType':'application/octet-stream','buffer':b'x'})
            d.get_by_role('button',name='Install selected file').click()
            expect(d.get_by_text('Model installation failed',exact=False)).to_be_visible(timeout=20000)
            d.get_by_role('button',name='Close',exact=True).last.click()
            expect(select).to_have_value('tinyasr')
            assert p.evaluate("prefs.sttEngine")=='tinyasr' and len(requests)==count and p.evaluate("fx.streams.length")==0
            select.select_option('tinyasr-auto');d.get_by_role('button',name='Download & install').click()
            expect(d.get_by_text('Automatic language detection enabled.',exact=False)).to_be_visible(timeout=120000)
            d.get_by_role('button',name='Close',exact=True).last.click()
            expect(select).to_have_value('tinyasr-auto')
            assert p.evaluate("prefs.sttEngine")=='tinyasr-auto' and p.evaluate("fx.streams.length")==0
            assert len(requests)==count+3 and p.evaluate("publisherVoice.have('asr','en')") and p.evaluate("publisherVoice.have('mithi')")
            # Confirm same prior namespaces, no copying or abandoning the old
            # model weights; LID gets its independent namespace and third slot.
            upgraded=p.evaluate("async()=>await caches.keys()")
            assert set(old_keys).issubset(upgraded) and len(set(upgraded)-set(old_keys))==2
            print('PASS settings cancellation/failure restores manual preference; successful explicit LID only updates selection and keeps previous packs',flush=True)
            # Existing public bytes are never trusted by marker alone.
            for group,path in (('asr','/tinyasr/worker.js'),('mithi','/mithi/worker.mjs')):
                assert p.evaluate("""async ([group,path,old])=>{
                    const key=(await caches.keys()).find(n=>n.startsWith('chattpg-public-voice-v1-'+old+'-'+group+'-'));
                    const cache=await caches.open(key);const good=await cache.match(path);await cache.put(path,new Response('tampered'));
                    const rejected=(await fetch(path)).status===503;await cache.put(path,good);return rejected&&(await fetch(path)).status===200;
                }""",[group,path,v.LEGACY_NAMESPACE])
            assert len(requests)==count+3 and not outside and not posts and not errors,(outside,posts,errors)
            assert all(method=='GET' and not cookie and not referer for _,method,cookie,referer in requests)
            print('PASS tampered retained old ASR/Mithi executable bytes refused after upgrade, restore verifies; no heavy re-download, no mic/provider POST',flush=True)
            c.close();b.close()
        finally:
            v.DIR,v.DOC,v.VERSION,v.JS_BASE=original;srv.shutdown();srv.server_close()
if __name__=='__main__':run()
