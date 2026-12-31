"""Actual asset backend + local accountless app, explicit file dialog and retained-worker offline bootstrap."""
import pathlib,os,sys,json,time,struct,tempfile
from functools import partial
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer,Handler
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.tinyasr_assets import TinyASRAssets
from tests.browser_tinyasr_file import wave
root=pathlib.Path(__file__).resolve().parents[1]
fixture=pathlib.Path(os.environ["TINY_PROOF"])/'fixtures/en.f32'
clip=wave([x[0] for x in struct.iter_unpack('<f',fixture.read_bytes())])
with tempfile.TemporaryDirectory() as temp,sync_playwright() as pw:
    workspace=Chat(pathlib.Path(temp)/'chat.db',MockAdapter())
    # Standalone local mode binds exactly loopback, serving the actual production
    # handler, source and optional verified flat asset directory.
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=workspace,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
    server.tinyasr_assets=TinyASRAssets(pathlib.Path(os.environ["BOT_TINYASR_ASSET_DIR"]),root/'web/tinyasr')
    server.accounts=None
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    origin=f'http://127.0.0.1:{server.server_port}'
    stopped=False
    try:
        browser=pw.chromium.launch(executable_path=os.environ["OXYGEN_TEST_CHROMIUM"],args=['--disable-background-networking'])
        ctx=browser.new_context(service_workers="allow")
        page=ctx.new_page();page.goto(origin)
        page.wait_for_function("!input.disabled&&canStartWorkspaceCapture()&&typeof openTinyAsrSession==='function'&&Boolean(navigator.serviceWorker.controller)",timeout=90000)
        page.evaluate("window.prefs.sttEngine='tinyasr';window.prefs.tinyAsrLanguage='en';window.prefs.tinyAsrRememberModel=true")
        observe=[]
        page.on("request",lambda r:observe.append((r.method,r.url)))
        def actual():
            page.locator('#attach').click();page.locator('#tinyasr-file-tool').click()
            d=page.get_by_role('dialog',name='Transcribe audio on this device')
            d.get_by_label('Choose a WAV recording').set_input_files({'name':'proof.wav','mimeType':'audio/wav','buffer':clip})
            d.get_by_role('button',name='Transcribe on device',exact=True).click()
            out=d.get_by_label('Review audio transcript');expect(out).to_be_visible(timeout=90000);answer=out.input_value()
            d.get_by_role('button',name='Close',exact=True).click();return answer
        warm=actual();assert warm and 'meeting' in warm.lower(),warm
        stored=page.evaluate("""async()=>{const catalogs={};for(const n of await caches.keys()){const c=await caches.open(n);catalogs[n]=(await c.keys()).map(r=>new URL(r.url).pathname);}return catalogs;}""")
        keys=[q for n,arr in stored.items() if n.startswith('chattpg-tinyasr-') for q in arr]
        assert len(keys)==4 and '/tinyasr/worker.js' in keys and all(q.startswith('/tinyasr/') for q in keys),stored
        # Deliberate online disable must win over a cached worker.
        server.tinyasr_assets.valid=False
        denied=page.evaluate("""async()=>{const w=new Worker('/tinyasr/worker.js');return new Promise(r=>{const t=setTimeout(()=>{w.terminate();r(false)},12000);w.onerror=e=>{e.preventDefault();clearTimeout(t);w.terminate();r(true);};w.onmessage=()=>{clearTimeout(t);w.terminate();r(false);};w.postMessage({op:'start',lang:'en',rememberModel:true});});}""")
        assert denied,"online disable was bypassed by retained worker"
        server.tinyasr_assets.valid=True
        # Physically stop HTTP origin, additionally put browser offline. Existing page
        # and verified cached worker may still create a new decoder; no cold navigation.
        server.shutdown();server.server_close();stopped=True;ctx.set_offline(True)
        cold=actual();assert cold and 'meeting' in cold.lower(),cold
        assert not any(m=="POST" and any(p in u for p in ("/api/attachments","/api/transcribe","/api/chat","/api/messages")) for m,u in observe),observe
        print(json.dumps({"accountless_local_actual_file_online":warm,"same_existing_page_real_file_offline_server_stopped":cold,"retained_cache_paths":keys,"no_raw_audio_upload_or_auto_send":True},ensure_ascii=False),flush=True)
        # Offline bootstrap integrity also protects mutated CacheStorage entries.
        await_corrupt=page.evaluate("""async()=>{const name=(await caches.keys()).find(x=>x.startsWith('chattpg-tinyasr-worker-'));const c=await caches.open(name);await c.put('/tinyasr/worker.js',new Response('postMessage({type:"forged"})'));return true;}""")
        assert await_corrupt
        denied=page.evaluate("""async()=>{const w=new Worker('/tinyasr/worker.js');return new Promise(r=>{const t=setTimeout(()=>{w.terminate();r(false)},12000);w.onerror=e=>{e.preventDefault();clearTimeout(t);w.terminate();r(true);};w.onmessage=()=>{clearTimeout(t);w.terminate();r(false);};w.postMessage({op:'start',lang:'en',rememberModel:true});});}""")
        assert denied,"modified cached worker executed"
        print("PASS online disable and corrupt offline worker rejected",flush=True)
        # Simulate explicit retain opt-out; both verified public caches are removed.
        page.evaluate("window.dispatchEvent(new Event('prefchange'));window.prefs.tinyAsrRememberModel=false;window.dispatchEvent(new Event('prefchange'))")
        page.wait_for_function("async()=>!(await caches.keys()).some(n=>n.startsWith('chattpg-tinyasr-'))",timeout=5000);print("PASS opt-out clears public cached models/bootstrap only",flush=True)
        browser.close()
    finally:
        if not stopped:server.shutdown();server.server_close()
