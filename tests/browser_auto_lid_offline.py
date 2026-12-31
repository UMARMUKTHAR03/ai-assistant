"""Accountless loopback warm-cache auto-language proof, actual private WASM.
No real microphone, provider or public network; licensed English fixture."""
from tests.browser_auto_lid import *
def run():
    os.environ['BOT_BROWSER_VOICE_INSTALLER']='1'
    en=next(x for x in CLIPS if x['id']=='en-test-10492135991603561867');pcm=raw(en['fixture'])
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(Path(tmp)/'local.sqlite3',MockAdapter()),transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.environ['OXYGEN_TEST_CHROMIUM'],args=['--disable-background-networking'])
            c=b.new_context(service_workers='allow',viewport={'width':390,'height':844},has_touch=True)
            c.add_init_script(MEDIA);outside=[];requests=[];posts=[];errors=[]
            def route(r):
                url=r.request.url;path=url.removeprefix(origin)
                if url.startswith(origin+'/') or url.startswith('blob:'):
                    if r.request.method=='POST' and any(x in path for x in ('/tts','/transcri','/api/chat','/api/shared-tod-call','/api/skydive')):posts.append(path);return r.abort()
                    return r.continue_()
                if url in REMOTE:
                    meta=REMOTE[url];name=url.rsplit('/',1)[1];data=(ASSETS/name).read_bytes()
                    assert len(data)==meta['bytes'] and hashlib.sha256(data).hexdigest()==meta['sha256']
                    requests.append((name,r.request.method,r.request.headers.get('cookie'),r.request.headers.get('referer')))
                    return r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*','Content-Type':'application/octet-stream'},body=data)
                outside.append(url);return r.abort()
            c.route('**/*',route);p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(origin)
            wait(p,'!window.account && !input.disabled && window.publisherVoice.enabled && !!navigator.serviceWorker.controller && micConfig?.ready')
            mic=p.locator('#mic');stop=p.locator('#dictation-confirm');field=p.locator('#message')
            mic.click();choice=p.get_by_role('dialog',name='Choose dictation')
            choice.get_by_role('button',name='Enable automatic speech').click()
            install(p.get_by_role('dialog',name='Enable automatic private speech'),'Automatic language detection enabled.')
            wait(p,"prefs.sttEngine==='tinyasr-auto'");assert len(requests)==3 and not posts
            mic.click();wait(p,"capture?.phase==='recording'");feed(p,pcm);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
            if p.evaluate('()=>!!capture'):stop.click()
            detected=p.get_by_role('dialog',name='Install TinyASR model')
            expect(detected.get_by_text('Detected language: English',exact=False)).to_be_visible(timeout=30000)
            install(detected,'Detected-language model installed.')
            assert len(requests)==6 and not posts
            # Keep the existing open local page, disconnect all network and
            # reuse only previously verified installed public bytes.
            c.set_offline(True);wait(p,"navigator.onLine===false")
            field.fill('');mic.click();wait(p,"capture?.phase==='recording'")
            feed(p,pcm,0,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine');feed(p,pcm,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
            if not p.evaluate('()=>!!capture?.tinyEngine'):
                feed(p,pcm,0,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
            if not p.evaluate('()=>!!capture?.tinyEngine'):
                feed(p,pcm,48000);wait(p,'!capture || !capture.autoEval || !!capture.tinyEngine')
            wait(p,"capture?.tinyEngine && capture.tinyLang==='en'",60000)
            wait(p,'capture?.phase==="recording" && /water|minute/i.test(input.value)',60000)
            assert any(x in field.input_value().lower() for x in ('water','minute')),field.input_value()
            stop.click();wait(p,'!capture',60000)
            assert 'water' in field.input_value().lower(),field.input_value()
            assert len(requests)==6 and not posts and not outside and not errors,(requests,posts,outside,errors)
            assert all(method=='GET' and not cookie and not referer for _,method,cookie,referer in requests)
            print('PASS accountless local loopback auto detect/install, warm offline actual English live draft and Stop, no network speech or extra download',flush=True)
            c.close();b.close()
        finally:srv.shutdown();srv.server_close()
if __name__=='__main__':run()
