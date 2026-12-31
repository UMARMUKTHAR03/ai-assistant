"""Combined real local speech models, synthetic mic/speaker, mock chat reply.

Three public installation attempts exactly (LID, Mithi, text LID); explicit
verified ASR pack imports thereafter. No quota override, provider, account or
microphone outside the isolated loopback. Test both normal and TOD call turns.
"""
from tests.browser_auto_lid import *
from tests.browser_auto_call_lid import level_fixture
from sys import executable

MITHI_ASSETS=Path(os.environ['MITHI_AUTO_ASSETS'])
TEXT_ASSETS=Path(os.environ['MITHI_AUTO_TEXT_ASSETS'])
PUBLIC={v['url']:(k,v) for k,v in MANIFEST['assets'].items() if 'file' not in v}
EN_REPLY='Yes. The book is resting on the wooden table near the window.'
TA_REPLY='நன்றி. இந்த புத்தகம் மேசையின் மேல் இருக்கிறது.'
class BilingualReply(MockAdapter):
    def reply(self,messages,*,progress=None,**kwargs):
        text=str(messages[-1]['content'])
        reply=TA_REPLY if any('\u0b80'<=c<='\u0bff' for c in text) else EN_REPLY
        first=reply.index('.')+1
        if progress:
            progress({'modelFirstMs':5,'fragment':reply[:first]})
            progress({'fragment':reply[first:]})
            progress({'modelCompleteMs':10})
        return reply
PLAYBACK=r"""
(()=>{
 fx.pcm=[];fx.classified=[];fx.classifyInput=[];fx.played=0;
 const blob=URL.createObjectURL.bind(URL);
 URL.createObjectURL=b=>{if(b?.type==='audio/wav')b.arrayBuffer().then(buf=>{
     let peak=0;for(const n of new Int16Array(buf,44))peak=Math.max(peak,Math.abs(n));
     fx.pcm.push([buf.byteLength,peak]);
 });return blob(b);};
 const W=window.Worker;window.Worker=class extends W{
     constructor(url,...opts){super(url,...opts);this.isTextLid=String(url).endsWith('/text-lid-worker.mjs');
         if(this.isTextLid)this.addEventListener('message',e=>fx.classified.push(e.data));}
     postMessage(m,...args){if(this.isTextLid&&m?.type==='classify')fx.classifyInput.push(m.text);return super.postMessage(m,...args);}
 };
 HTMLMediaElement.prototype.play=function(){
     if(this===activeCall?.player){fx.played++;this.onplaying?.();fx.releasePlayback=()=>this.onended?.();}
     return Promise.resolve();
 };
})()
"""
def run():
    os.environ['BOT_BROWSER_VOICE_INSTALLER']='1'
    width=int(os.environ.get('AUTO_MITHI_WIDTH','390'))
    en=next(x for x in CLIPS if x['id']=='en-test-10492135991603561867')
    ta=next(x for x in CLIPS if x['id']=='ta-test-10555982178268372892')
    EN,TA=raw(en['fixture']),raw(ta['fixture'])
    assert hashlib.sha256(EN).hexdigest()==en['pcm_sha256'] and hashlib.sha256(TA).hexdigest()==ta['pcm_sha256']
    # Licensed English recording's original peak below the existing onset;
    # original words preserved, fixture-only gain as in browser_auto_call_lid.
    EN=level_fixture(EN,64)
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        store=Path(tmp);srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(store/'local.sqlite3',BilingualReply()),transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
        b=pw.chromium.launch(executable_path=os.environ['OXYGEN_TEST_CHROMIUM'],args=['--disable-background-networking'])
        c=b.new_context(service_workers='allow',viewport={'width':width,'height':900},is_mobile=width<600,has_touch=width<600)
        c.add_init_script(MEDIA+'\n'+PLAYBACK)
        public=[];outside=[];speech=[];chats=[];errors=[];consents=[]
        def route(r):
            u=r.request.url;path=u.removeprefix(origin)
            if u.startswith(origin+'/') or u.startswith('blob:'):
                if r.request.method=='POST' and path=='/api/chat':
                    chats.append(r.request.post_data_json);return r.continue_()
                if r.request.method=='POST' and any(x in path for x in ('/tts','/transcri','/api/shared-tod-call','/api/skydive','/api/personal-audio','/api/shared-free-voice')):
                    speech.append(path);return r.abort()
                return r.continue_()
            if u in PUBLIC:
                k,m=PUBLIC[u]
                if m['group']=='mithi':f=MITHI_ASSETS/k.removeprefix('/mithi/')
                elif m['group']=='textLid':f=TEXT_ASSETS/k.rsplit('/',1)[-1]
                elif m['group']=='lid':f=ASSETS/k.rsplit('/',1)[-1]
                else:outside.append(u);return r.abort()
                data=f.read_bytes();assert len(data)==m['bytes'] and hashlib.sha256(data).hexdigest()==m['sha256']
                public.append((m['group'],k,r.request.method,r.request.headers.get('cookie'),r.request.headers.get('referer')))
                return r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*','Content-Type':'application/octet-stream'},body=data)
            outside.append(u);return r.abort()
        c.route('**/*',route)
        try:
            p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)))
            p.on('console',lambda e:print('console',e.text[:220],flush=True) if e.type=='error' else None)
            def dialog(d):
                consents.append(d.message)
                if d.message.startswith('Use TinyASR on this device for this call?'):d.accept()
                else:d.dismiss()
            p.on('dialog',dialog);p.goto(origin)
            wait(p,'!window.account && !input.disabled && publisherVoice.enabled && !!navigator.serviceWorker.controller && micConfig?.ready')
            p.evaluate("async()=>await savePreferences({turnPause:'Long',liveTranscript:true,handsFree:true})")
            # The LID and TTS first-run setup are distinct explicit gestures.
            p.evaluate("publisherVoice.dialog('lid',{enableAuto:true})")
            install(p.get_by_role('dialog',name='Enable automatic private speech'),'Automatic language detection enabled.')
            p.locator('#voice-shortcut').click();d=p.get_by_role('dialog',name='Set up private reply voice')
            expect(d).to_be_visible();d.get_by_role('button',name='Close',exact=True).last.click()
            assert p.evaluate('!activeCall && !fx.streams.length && prefs.deviceReplyChoice==="ask"')
            assert set(x[0] for x in public)=={'lid'}
            p.locator('#voice-shortcut').click();expect(d).to_be_visible()
            d.get_by_role('button',name='Download & install').click()
            expect(d.get_by_text('Private reply voice is ready.',exact=False)).to_be_visible(timeout=230000)
            close(d)
            wait(p,'prefs.sttEngine==="tinyasr-auto" && prefs.voice==="mithi:satvik" && prefs.dotVoice==="mithi:satvik" && !prefs.speechLanguage && publisherVoice.mithiInstalled && publisherVoice.textLidInstalled')
            assert p.evaluate('!activeCall && !fx.streams.length && !fx.pcm.length && !fx.classified.length')
            assert set(x[0] for x in public)=={'lid','mithi','textLid'}
            downloaded=len(public)
            attempts=p.evaluate("""async()=>{const c=await caches.open("chattpg-public-install-attempts-v1"),r=await c.match(new URL("/voice-install/public-attempts",location.origin));return await r.json()}""")
            assert len(attempts)==3,attempts
            print('PASS three explicit bounded publisher installs; no mic/PCM/text at setup',flush=True)
            def pack(lang):
                f=store/f'{lang}.chattpg-voicepack'
                subprocess.run([executable,'scripts/pack_publisher_voice.py','--group','asr','--language',lang,'--assets',str(ASSETS),'--output',str(f)],check=True)
                p.evaluate("lang=>publisherVoice.dialog('asr',{lang,source:'chosen'})",lang)
                d=p.get_by_role('dialog',name='Install TinyASR model')
                # A fourth publisher attempt is rejected before any network.
                if lang=='en':
                    d.get_by_role('button',name='Download & install').click()
                    expect(d.get_by_text('Publisher install limit reached.',exact=False)).to_be_visible(timeout=30000)
                    assert len(public)==downloaded and not outside
                d.get_by_label('Choose verified model package').set_input_files(f)
                d.get_by_role('button',name='Install selected file').click()
                expect(d.get_by_text('Detected-language model installed.',exact=False)).to_be_visible(timeout=150000)
                close(d)
                assert p.evaluate("async lang=>(await publisherVoice.have('asr',lang)) && await publisherVoice.have('mithi') && await publisherVoice.have('textLid') && await publisherVoice.have('lid')",lang)
                assert p.evaluate('async()=>readAutoSpeechHint(await getTinyAsrCatalog())')==lang
                assert len(public)==downloaded and not outside
                print('PASS explicit verified manual pack',lang,'without new publisher request; other groups retained',flush=True)
            def sidebar(selector):
                if width<600:sidebar_action(p,selector)
                else:p.locator(selector).click()
            def call_turn(clip,lang,dot=False):
                count=len(chats);class_count=p.evaluate('fx.classified.length')
                target='#call-open' if dot else '#voice-shortcut'
                p.locator(target).click()
                wait(p,"activeCall?.tinyAuto && activeCall.phase==='Listening' && !!activeCall.tinyTurn?.autoWarm?.engine && activeCall.mithiStart?.voice==='mithi:satvik'",60000)
                assert p.evaluate('!activeCall.background && !activeCall.tinyTurn.tinySession && !activeCall.mithiStart.language')
                pcm_count=p.evaluate('fx.pcm.length')
                feed(p,clip)
                wait(p,f'fx.pcm.length>{pcm_count} && fx.pcm.at(-1)[1]>0 && activeCall?.phase==="Speaking"',130000)
                msg=chats[-1]['message']
                assert len(chats)==count+1 and ('water' in msg.lower() or 'minute' in msg.lower() if lang=='en' else 'அலுவலக' in msg or 'ஆளுநர்' in msg or 'அதிகாரி' in msg),msg
                assert chats[-1]['threadId']==('dot' if dot else p.evaluate('activeCall.threadId')) and 'voice' in chats[-1]
                expected=TA_REPLY if lang=='ta' else EN_REPLY
                assert p.evaluate('n=>fx.classified.length===n+1',class_count)
                assert p.evaluate('([lang,text])=>fx.classified.at(-1)?.language===lang && fx.classifyInput.at(-1)===text',[lang,expected])
                assert p.evaluate('!activeCall.device && !activeCall.monitor && !activeCall.tinyTurn && fx.streams.every(t=>t.readyState==="ended") && mithiTTS.busy()')
                assert len(public)==downloaded and not outside and not speech and not errors
                p.locator('#call-mute').click();wait(p,'activeCall?.muted && !mithiTTS.busy() && !activeCall.device && !activeCall.monitor',15000)
                p.locator('#call-mute').click();wait(p,"activeCall?.phase==='Listening'",60000)
                p.locator('#call-end').click();wait(p,'!activeCall && tinyAsrLease===null && fx.streams.every(t=>t.readyState==="ended")')
                print('PASS actual LID→ASR→mock chat full reply→text LID→non-silent Mithi',('TOD' if dot else 'normal'),lang,'; mic closed during playback, mute/end and explicit resume',flush=True)
            pack('en');call_turn(EN,'en')
            sidebar('#dot-mode-btn');wait(p,"activeThreadId==='dot' && !input.disabled")
            pack('ta');call_turn(TA,'ta',True)
            # Foreground-only call ends on leave; no hidden/reopened mic.
            p.locator('#call-open').click();wait(p,"activeCall?.tinyAuto && activeCall.phase==='Listening'",60000)
            n=p.evaluate('fx.streams.length');sidebar('#new-chat-btn')
            wait(p,'!activeCall && tinyAsrLease===null && fx.streams.every(t=>t.readyState==="ended")')
            sidebar('#dot-mode-btn');wait(p,"activeThreadId==='dot' && !input.disabled")
            p.wait_for_timeout(350);assert p.evaluate('!activeCall && fx.streams.length==='+str(n))
            # This is an intentionally selected fake shared mode boundary, not
            # a live hosted provider. Refuse before the mic and preserve quotas.
            p.evaluate("window.sharedDemoSelected=()=>true")
            p.locator('#call-open').click();expect(p.locator('#turn-status')).to_contain_text('Shared demo text does not use your key')
            assert p.evaluate('!activeCall && fx.streams.length==='+str(n))
            assert len(chats)==2 and len(public)==downloaded and not outside and not speech and not errors
            assert all(method=='GET' and not cookie and not referer for _,_,method,cookie,referer in public)
            assert len(consents)==3 and all(x.startswith('Use TinyASR') for x in consents),consents
            print('PASS foreground-only leave, managed-mode refusal, zero extra downloads/audio/provider requests,',len(public),'exact public GETs, 2 local mock text turns',flush=True)
        finally:c.close();b.close();srv.shutdown();srv.server_close()
if __name__=='__main__':run()
