"""Real browser Mithi integrity boundary, accountless local and synthetic text only."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from functools import partial
from playwright.sync_api import sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.mithi_assets import available,LOCK
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_mithi_voice import observed

SPEAK="async()=>{prefs.voice='mithi:satvik';prefs.speechLanguage='ta';return await speakCallSentence('நன்றி.',null,new AbortController().signal,()=>{});}"

def run():
    assert available()
    with TemporaryDirectory() as data,sync_playwright() as pw:
        srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(Path(data)/'db.sqlite3',MockAdapter()),transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(executable_path=os.environ['OXYGEN_TEST_CHROMIUM'],args=['--disable-background-networking'])
        try:
            for case in ('cached-poison','python-tamper','oversize-weight'):
                context=browser.new_context(service_workers='block');seen=[];remote=[];posts=[];poisoned=[]
                def route(r):
                    u=r.request.url
                    if not u.startswith(origin+'/') and not u.startswith('blob:'):
                        remote.append(u);return r.abort()
                    if r.request.method=='POST' and ('/tts' in u or '/transcri' in u):posts.append(u);return r.abort()
                    if case=='python-tamper' and u==origin+'/mithi/mithi_py.zip':
                        poisoned.append(1);return r.fulfill(status=200,content_type='application/octet-stream',body=b'X'*LOCK['mithi_py.zip']['bytes'])
                    if case=='oversize-weight' and u==origin+'/mithi/onnx/decoder.onnx.gz':
                        poisoned.append(1);return r.fulfill(status=200,content_type='application/octet-stream',body=b'X'*(LOCK['onnx/decoder.onnx.gz']['bytes']+1))
                    return r.continue_()
                context.route('**/*',route);p=context.new_page();p.goto(origin)
                observed(p,'!window.account && !workspaceSessionContext && !input.disabled && !!window.mithiTTS?.installed')
                p.evaluate('''()=>{window.qaAudio=[];const old=URL.createObjectURL.bind(URL);URL.createObjectURL=b=>{if(b.type==='audio/wav')qaAudio.push(b.size);return old(b);};}''')
                if case=='cached-poison':
                    # Cache entries are inert test data. None may be returned to native imports or Python/weight loaders.
                    p.evaluate('''async()=>{const c=await caches.open('chattpg-mithi-b56ed156-3638bcfb-v1');for(const f of ['worker.mjs','mithi_py.zip','onnx/decoder.onnx.gz'])await c.put('/mithi/'+f,new Response('CORRUPT FIXTURE'));}''')
                    result=p.evaluate(SPEAK);assert result=='' and p.evaluate('qaAudio.length')==1,result
                    context.set_offline(True);result=p.evaluate(SPEAK);assert result=='' and p.evaluate('qaAudio.length')==2,result
                    context.set_offline(False)
                    assert p.evaluate('async()=>{const names=await caches.keys();return names.filter(n=>/mithi/.test(n)).length===1 && (await (await caches.open("chattpg-mithi-b56ed156-3638bcfb-v1")).keys()).length===3}')
                else:
                    result=p.evaluate(SPEAK)
                    assert poisoned and 'unavailable' in result and p.evaluate('qaAudio.length')==0,(case,result,poisoned)
                assert not remote and not posts,(case,remote,posts)
                print('PASS',case,'(no other speech endpoint, no external network)',flush=True);context.close()
        finally:browser.close();srv.shutdown();srv.server_close()
if __name__=='__main__':run()
