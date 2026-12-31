"""Read-only local browser evidence for ordinary automatic device voice calls.
Real pinned LID/ASR on CC BY speech fixtures, synthetic microphone, local
MockAdapter replies and playback boundary; never a managed receipt/provider.
"""
import struct
from tests.browser_auto_lid import *
# The licensed English recording is extremely quiet (RMS ~= .00088,
# peak .0063). Scale this fixture only to a representative microphone
# signal, retaining the exact words and no clipping. Runtime onset threshold
# remains unchanged; silence is still silence.
def level_fixture(pcm,gain):
    values=struct.unpack("<"+"f"*(len(pcm)//4),pcm)
    assert max(map(abs,values))*gain<1
    return struct.pack("<"+"f"*len(values),*(v*gain for v in values))

def run():
    os.environ['BOT_BROWSER_VOICE_INSTALLER']='1'
    en=next(x for x in CLIPS if x['id']=='en-test-10492135991603561867')
    ta=next(x for x in CLIPS if x['id']=='ta-test-10555982178268372892')
    EN,TA=level_fixture(raw(en['fixture']),64),raw(ta['fixture'])
    width=int(os.environ.get('AUTO_CALL_VIEWPORT','1363'));scope_only=os.getenv('AUTO_CALL_SCOPE_ONLY')=='1'
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=Chat(Path(tmp)/'local.sqlite3',MockAdapter()),transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.environ['OXYGEN_TEST_CHROMIUM'],args=['--disable-background-networking'])
            c=b.new_context(service_workers='allow',viewport={'width':width,'height':900},is_mobile=width<600,has_touch=width<600)
            c.add_init_script(MEDIA.replace('setTimeout(r,140)','setTimeout(r,200)'));outside=[];requests=[];audio_posts=[];chats=[];errors=[]
            def route(r):
                url=r.request.url;path=url.removeprefix(origin)
                if url.startswith(origin+'/') or url.startswith('blob:'):
                    if r.request.method=='POST' and path=='/api/chat':
                        chats.append(r.request.post_data_json);return r.continue_()
                    if r.request.method=='POST' and any(x in path for x in ('/tts','/transcri','/api/shared-tod-call','/api/skydive','/api/personal-audio')):
                        audio_posts.append(path);return r.abort()
                    return r.continue_()
                if url in REMOTE:
                    meta=REMOTE[url];name=url.rsplit('/',1)[1];data=(ASSETS/name).read_bytes()
                    assert len(data)==meta['bytes'] and hashlib.sha256(data).hexdigest()==meta['sha256']
                    requests.append((name,r.request.method,r.request.headers.get('cookie'),r.request.headers.get('referer')))
                    return r.fulfill(status=200,headers={'Access-Control-Allow-Origin':'*','Content-Type':'application/octet-stream'},body=data)
                outside.append(url);return r.abort()
            c.route('**/*',route);p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('console',lambda m:print('console',m.text[:400],flush=True) if m.type in ('error','log') else None);p.on('dialog',lambda d:d.accept());p.goto(origin)
            wait(p,'!window.account && !input.disabled && publisherVoice.enabled && !!navigator.serviceWorker.controller && micConfig?.ready')
            p.evaluate("async()=>{await savePreferences({turnPause:'Long',liveTranscript:true,handsFree:false,deviceReplyChoice:'configured'});fx.spoken=[];speakCallSentence=async(text,voice,signal,start)=>{if(signal.aborted)return 'Stopped';fx.spoken.push(text);start();return '';};}")
            # Explicit model setup, no microphone. This test exercises the
            # call path, not the composer installer already covered separately.
            p.evaluate("publisherVoice.dialog('lid',{enableAuto:true})")
            install(p.get_by_role('dialog',name='Enable automatic private speech'),'Automatic language detection enabled.')
            assert p.evaluate('fx.streams.length===0');print('PASS detector installed without microphone',flush=True)
            def pack(lang):
                p.evaluate("lang=>publisherVoice.dialog('asr',{lang,source:'chosen'})",lang)
                install(p.get_by_role('dialog',name='Install TinyASR model'),'Detected-language model installed.')
                assert p.evaluate("async()=>readAutoSpeechHint(await getTinyAsrCatalog())")==lang;print('PASS explicit pack',lang,flush=True)
            def sidebar(sel):
                if width<600:sidebar_action(p,sel)
                else:p.locator(sel).click()
            def call_turn(clip,lang,dot=False):
                count=len(chats);assets=len(requests)
                target='#call-open' if dot else '#voice-shortcut'
                p.locator(target).click()
                p.evaluate('''()=>{
                    fx.debug=setInterval(()=>{const c=activeCall,t=c?.tinyTurn,r=c?.recording;
                        console.log("CALL",JSON.stringify({phase:c?.phase,frames:r?.frames,heard:r?.heardSpeech,pending:t?.autoPendingFrames,lang:t?.autoLang,eval:!!t?.autoEval,session:!!t?.tinySession,warm:!!t?.autoWarm,interim:c?.tinyInterim?.length,status:document.querySelector("#turn-status").textContent,detail:callDetail.textContent}));},1000);
                }''')
                wait(p,"activeCall?.tinyAuto && activeCall.phase==='Listening' && !!activeCall.tinyTurn?.autoWarm?.engine",60000)
                assert p.evaluate('!activeCall.background && !activeCall.tinyTurn.tinySession')
                feed(p,clip)
                # Either live caption occurs while local capture is open or
                # the ordinary call can finish the pause-triggered local turn.
                wait(p,"activeCall?.lines.some(v=>v.role==='assistant')",90000)
                assert len(chats)==count+1 and len(requests)==assets
                msg=chats[-1]['message'];assert ('water' in msg.lower() or 'minute' in msg.lower()) if lang=='en' else ('அலுவலக' in msg or 'ஆளுநர்' in msg or 'அதிகாரி' in msg),msg
                assert ('voice' in chats[-1]) and chats[-1]['threadId']==('dot' if dot else p.evaluate('activeCall.threadId'))
                wait(p,'fx.spoken.length>0');assert not audio_posts and not outside and not errors,(audio_posts,outside,errors)
                p.locator('#call-end').click();wait(p,'!activeCall && tinyAsrLease===null && fx.streams.every(t=>t.readyState==="ended")');p.evaluate("clearInterval(fx.debug)")
                print('PASS actual local ordinary '+('TOD' if dot else 'normal')+' automatic '+lang+' final→existing local chat reply; no audio/STT/TTS provider POST:',msg[:150],flush=True)
            if not scope_only:pack('en');call_turn(EN,'en')
            sidebar('#dot-mode-btn');wait(p,"activeThreadId==='dot' && !input.disabled")
            pack('ta')
            if not scope_only:call_turn(TA,'ta',True)
            # Foreground auto TOD ends rather than silently reopening a mic
            # when the user leaves and later returns to the conversation.
            p.locator('#call-open').click()
            wait(p,"activeCall?.tinyAuto && activeCall.phase==='Listening'",60000)
            n=p.evaluate('fx.streams.length');sidebar('#new-chat-btn')
            wait(p,'!activeCall && tinyAsrLease===null && fx.streams.at(-1).readyState==="ended"')
            sidebar('#dot-mode-btn');wait(p,"activeThreadId==='dot' && !input.disabled")
            p.wait_for_timeout(500);assert p.evaluate('!activeCall && fx.streams.length==='+str(n))
            print('PASS foreground automatic TOD ends on view leave and does not reopen on return',flush=True)
            # A transition to the shared mode must retire even a currently
            # listening ordinary capture, rather than switching recipients.
            p.locator('#call-open').click();wait(p,"activeCall?.tinyAuto && activeCall.phase==='Listening'",60000)
            before_chats=len(chats);p.evaluate("window.sharedDemoSelected=()=>true")
            wait(p,'!activeCall && tinyAsrLease===null && fx.streams.at(-1).readyState==="ended"')
            assert len(chats)==before_chats
            # Explicit shared mode cannot use client text to imitate a managed
            # WAV receipt. No new microphone, chat or model request.
            n=p.evaluate('fx.streams.length');before_chats=len(chats);p.locator('#call-open').click()
            expect(p.locator('#turn-status')).to_contain_text('Shared demo text does not use your key')
            assert p.evaluate('!activeCall && fx.streams.length==='+str(n))
            assert len(requests)==(6 if scope_only else 9) and len(chats)==before_chats and not audio_posts and not outside and not errors
            assert all(method=='GET' and not cookie and not referer for _,method,cookie,referer in requests)
            print('PASS existing managed path cannot be reclassified as local transcript voice',flush=True)
            c.close();b.close()
        finally:srv.shutdown();srv.server_close()
if __name__=='__main__':run()
