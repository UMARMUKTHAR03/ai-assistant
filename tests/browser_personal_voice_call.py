"""Normal TOD handset with three selected own-key connections.

Actual browser UI/requests, synthetic audio/provider replies only. Backend
authorization/persistence is covered separately in the personal provider tests.
"""
from functools import partial
import io,json,os,secrets,wave
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import MEDIA,Quiet,ready
from tests.browser_shared_tod_call import audio

CHAT='a'*32
STT='b'*32
TTS='c'*32
FIXTURE="""()=>{
    fx.plays=0;fx.deviceAttempts=0;
    openMicrophone=async(device,current,samples)=>{
        if(!current())return;
        fx.micStarts++;fx.samples=samples;
        device.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
    };
    fx.speakTurn=()=>{fx.samples(new Float32Array(16000).fill(.2));fx.samples(new Float32Array(32000));};
    HTMLMediaElement.prototype.play=function(){
        if(this===activeCall?.player){fx.plays++;this.onplaying?.();queueMicrotask(()=>this.onended?.());}
        return Promise.resolve();
    };
    callVoice=()=>({localService:true,lang:'en-US',voiceURI:'fixture'});
    window.SpeechSynthesisUtterance=function(text){this.text=text;};
    window.speechSynthesis.cancel=()=>{};
    window.speechSynthesis.speak=utterance=>{fx.deviceAttempts++;utterance.onstart?.();utterance.onend?.();};
    const fetchOriginal=workspaceFetch;
    workspaceFetch=(path,opts={})=>{
        if(path==='/api/transcribe'&&fx.holdSpeech) {
            fx.holdSpeech=false;fx.speechSignal=opts.signal;
            return fetchOriginal(path,opts).then(response=>new Promise(resolve=>fx.releaseSpeech=()=>resolve(response)));
        }
        return fetchOriginal(path,opts);
    };
}"""

def exercise(browser,origin,seed=None):
    ctx=browser.new_context(viewport={'width':1363,'height':936},service_workers='block',ignore_https_errors=bool(seed));ctx.add_init_script(MEDIA)
    events=[];history=[];external=[];errors=[];dialogs=[];consent=[False];tts_fail=[False];chat_fail=[False];chat_denied=[False]
    reply=' '.join(['synthetic']*55)+'.'
    spoken=['Synthetic own-key spoken message'];expected_thread=['dot']
    def route(r):
        req=r.request;url=req.url
        if not url.startswith(origin+'/'):
            external.append(url);return r.abort()
        path=url.removeprefix(origin)
        if path.startswith('/api/shared-tod-call/') or path.startswith('/api/shared-free-voice/'):
            external.append(path);return r.abort()
        if req.method=='POST' and path in ('/api/transcribe','/api/chat','/api/tts'):
            h=req.headers
            assert h.get('x-oxygen-workspace-context') and h.get('x-oxygen-provider')==CHAT
            events.append(path)
            if path=='/api/transcribe':
                assert h.get('x-oxygen-audio-stt')==STT
                assert not h.get('x-oxygen-audio-tts')
                with wave.open(io.BytesIO(req.post_data_buffer),'rb') as w:
                    assert (w.getnchannels(),w.getsampwidth(),w.getframerate())==(1,2,16000)
                return r.fulfill(json={'outcome':'transcript','text':spoken[0]})
            if path=='/api/chat':
                assert h.get('x-oxygen-audio-stt')==STT and h.get('x-oxygen-audio-tts')==TTS
                d=req.post_data_json
                assert set(d)=={'message','voice','threadId','personalVoice','ownKeyCurrentTurn'} and d['personalVoice'] is True and d['ownKeyCurrentTurn'] is True
                assert d['threadId']==expected_thread[0] and d['message']==spoken[0]
                assert set(d['voice'])=={'session','turn'}
                if chat_denied[0]:
                    return r.fulfill(status=409,json={'error':'This call does not belong to an active ordinary conversation.'})
                if chat_fail[0]:
                    return r.fulfill(content_type='application/x-ndjson',body=json.dumps({'error':'Google Gemini ended the connection before completing its reply. No other provider was used.'})+'\n')
                return r.fulfill(content_type='application/x-ndjson',body=json.dumps({'reply':reply})+'\n')
            assert h.get('x-oxygen-audio-tts')==TTS and not h.get('x-oxygen-audio-stt')
            d=req.post_data_json
            assert set(d)=={'text'} and 1<=len(d['text'])<=200
            if tts_fail[0]:return r.fulfill(status=429,json={'error':'Selected voice quota exhausted'})
            return r.fulfill(content_type='audio/wav',body=audio())
        if req.method=='POST' and path=='/api/call-end':
            d=req.post_data_json;history.append(d)
            assert d['threadId']==expected_thread[0] and d['completedVoiceTurns']==[] and 'sharedTurns' not in d
            if d['threadId']=='dot':assert len(d['handoffVoiceTurns'])==d['voice']
            else:assert 'handoffVoiceTurns' not in d
            return r.fulfill(json={'calls':[]})
        return r.continue_()
    ctx.route('**/*',route)
    if seed:
        seed(ctx)
    else:
        assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={
            'name':'Own call fixture','email':secrets.token_hex(8)+'@example.org','password':secrets.token_urlsafe(20)}).ok
    p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)))
    def dialog(d):
        dialogs.append(d.message)
        d.accept() if consent[0] else d.dismiss()
    p.on('dialog',dialog)
    p.goto(origin,wait_until='domcontentloaded');ready(p,'window.account && workspaceSessionContext && !input.disabled && micConfig?.ready')
    p.evaluate(FIXTURE)
    # The same selected keys now start an ordinary saved-chat call in
    # place. No automatic navigation to TOD and no surprise microphone.
    p.locator('#new-chat-btn').click();ready(p,'activeThreadId==="__draft__" && !input.disabled')
    p.evaluate('([chat,stt,tts])=>{window.personalProvider={provider:"gemini-typed",revision:chat,search:"off"};window.personalSpeech={stt:{provider:"gemini",revision:stt},tts:{provider:"gemini",revision:tts}};}',[CHAT,STT,TTS])
    p.locator('#voice-shortcut').click();assert len(dialogs)==1 and "Use your three selected API connections" in dialogs[-1]
    assert p.evaluate('activeThreadId==="__draft__" && !activeCall && fx.micStarts===0')
    p.locator('#message').fill("Keep normal chat draft")
    consent[0]=True
    p.evaluate("callOpen.click()") # same action with a typed draft; original stays in New chat
    ready(p,'activeCall?.personalVoice && activeCall.mode==="voice" && activeCall.phase==="Listening"')
    expected_thread[0]=p.evaluate("activeThreadId")
    assert expected_thread[0] not in ("dot","__draft__","__temp__")
    assert p.evaluate('activeCall.threadId===activeThreadId && callBackground.disabled && document.querySelector("#call-video").disabled')
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2')
    p.locator('#call-end').click();ready(p,'!activeCall');p.wait_for_timeout(150)
    assert history and history[-1]['threadId']==expected_thread[0] and history[-1]['voice']==1
    p.locator('#new-chat-btn').click();ready(p,'activeThreadId==="__draft__"')
    expect(p.locator('#message')).to_have_value("Keep normal chat draft")
    # A normal saved chat call stays in that same thread, and foreground
    # loss retires it without background mic / TTS.
    p.evaluate("(tid)=>switchThread(tid)",expected_thread[0]);ready(p,'activeThreadId!=="__draft__"')
    p.locator('#voice-shortcut').click();ready(p,'activeCall?.personalVoice && activeCall.phase==="Listening"')
    assert p.evaluate('activeCall.threadId===activeThreadId')
    # Backend refusal of a changed/locked chat stops capture immediately,
    # rather than silently listening again and wasting speech quota.
    before=len(events);chat_denied[0]=True
    p.evaluate('fx.speakTurn()');ready(p,'!activeCall')
    expect(p.locator('#turn-status')).to_contain_text('This call does not belong to an active ordinary conversation. Call stopped.')
    assert events[before:]==['/api/transcribe','/api/chat']
    chat_denied[0]=False
    p.locator('#voice-shortcut').click();ready(p,'activeCall?.personalVoice && activeCall.phase==="Listening"')
    p.locator('#new-chat-btn').click();ready(p,'!activeCall && activeThreadId==="__draft__"')
    p.wait_for_timeout(150)
    expected_thread[0]='dot';events.clear();history.clear()
    p.locator('#dot-mode-btn').click();ready(p,'activeThreadId==="dot"')
    consent[0]=False;dialogs.clear()
    p.evaluate('personalVoiceConsent=null;window.personalSpeech={stt:null,tts:null};fx.micStarts=0;fx.plays=0')
    p.locator('#call-open').click()
    expect(p.locator('#turn-status')).to_contain_text('Choose both speech-to-text')
    assert p.evaluate('!activeCall && fx.micStarts===0') and not events and not dialogs
    p.evaluate('(rev)=>{window.personalSpeech.stt={provider:"groq",model:"whisper-large-v3",revision:rev,preview:true};}',STT)
    p.locator('#call-open').click()
    assert p.evaluate('!activeCall && fx.micStarts===0') and not events
    p.evaluate('(rev)=>{window.personalSpeech.tts={provider:"groq",model:"canopylabs/orpheus-v1-english",revision:rev,voice:"troy"};}',TTS)
    p.locator('#call-open').click();assert len(dialogs)==1 and not events and p.evaluate('!activeCall && fx.micStarts===0')
    consent[0]=True;p.locator('#call-open').click();ready(p,'activeCall?.personalVoice && activeCall.phase==="Listening"')
    assert p.evaluate('!callBackground.disabled && activeCall.background && document.querySelector("#call-video").disabled')
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2 && fx.plays>=2')
    assert events[:2]==['/api/transcribe','/api/chat'] and events.count('/api/tts')>=2
    assert not p.evaluate('fx.deviceAttempts')
    # Leave during an actual generated turn; reply remains private to TOD.
    original=p.evaluate("({id:activeCall.id, t:activeCall.startedAt, opens:fx.micStarts})")
    p.locator("#new-chat-btn").click();ready(p,'activeThreadId==="__draft__" && !input.disabled')
    expect(p.locator("#sidebar-call-dot")).to_be_visible()
    expect(p.locator("#tod-away-controls")).to_be_visible()
    assert p.evaluate("activeCall.id") == original["id"] and p.evaluate("activeCall.startedAt") == original["t"]
    assert p.evaluate("fx.micStarts") == original["opens"] and p.evaluate("!handleCallText && !!activeCall.device")
    p.evaluate("fx.speakTurn()");ready(p,'activeCall?.lines.length===4 && activeCall.phase==="Listening"')
    assert not p.locator("#messages").get_by_text(spoken[0]).count()
    p.locator("#dot-mode-btn").click();ready(p,'activeThreadId==="dot" && callViewVisible(activeCall)')
    # An intermittent chat failure is distinct from TTS quota. Do not
    # synthesize, retry or silently switch providers; the next deliberate
    # utterance may still succeed after the error.
    chat_fail[0]=True;before=len(events)
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===5')
    expect(p.locator('#call-detail')).to_contain_text('Google Gemini ended the connection')
    assert events[before:]==['/api/transcribe','/api/chat']
    chat_fail[0]=False
    # A TTS limit is actionable and does not silently switch to another voice.
    tts_fail[0]=True;before=len(events)
    p.evaluate('fx.speakTurn()');ready(p,'!activeCall')
    assert events[before:]==['/api/transcribe','/api/chat','/api/tts'],events[before:]
    assert not p.evaluate('fx.deviceAttempts')
    expect(p.locator('#turn-status')).to_contain_text('Selected API voice usage limit reached')
    p.wait_for_timeout(150)
    assert history and history[-1]['voice']==3
    # Same precise account/key selection may start again without a second popup.
    tts_fail[0]=False;p.locator('#call-open').click();ready(p,'activeCall?.personalVoice && activeCall.phase==="Listening"')
    assert len(dialogs)==2
    # Exact deterministic command matching; quoted/hypothetical/negated
    # phrases must remain ordinary conversation rather than ending a call.
    accepted=["End the call.","Please hang up","TOD, cut the call!","கால் கட் பண்ணு","கால் கட் பண்ணிடு","காலை முடிச்சிடுங்க","call cut pannu"]
    rejected=["Don't end the call","How do I end the call?","If I say end the call","Say end the call","\"end the call\"","கால் கட் பண்ணாத","எப்படி கால் கட் பண்ணு","Should I end the call?","we should hang up now"]
    assert p.evaluate("(xs)=>xs.every(spokenEndCallCommand)",accepted)
    assert p.evaluate("(xs)=>xs.every(x=>!spokenEndCallCommand(x))",rejected)
    spoken[0]="Don't end the call"
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2')
    # The end command itself is not sent to chat or TTS, but the preceding
    # completed turn is saved using the normal End path.
    before=len(events);spoken[0]="கால் கட் பண்ணிடு"
    p.evaluate('fx.speakTurn()');ready(p,'!activeCall')
    expect(p.locator('#turn-status')).to_contain_text("Call ended by your spoken instruction")
    p.wait_for_timeout(150)
    assert events[before:]==['/api/transcribe'] and history[-1]['voice']==1
    spoken[0]="Synthetic own-key spoken message"
    p.locator('#call-open').click();ready(p,'activeCall?.personalVoice && activeCall.phase==="Listening"')
    # An actual network result held after receipt cannot advance to chat once
    # the speech selection is replaced; timer releases old microphone and abort.
    before=len(events)
    p.evaluate('fx.holdSpeech=true;fx.speakTurn()');ready(p,'fx.releaseSpeech')
    p.evaluate('window.personalSpeech.stt={...window.personalSpeech.stt,revision:"d".repeat(32)}')
    ready(p,'!activeCall && fx.speechSignal.aborted')
    p.evaluate('fx.releaseSpeech()');p.wait_for_timeout(200)
    assert events[before:]==['/api/transcribe'] and not p.evaluate('fx.deviceAttempts')
    # New revision must request a fresh informed consent.
    consent[0]=False;p.locator('#call-open').click()
    assert len(dialogs)==3 and p.evaluate('!activeCall')
    assert not errors and not external,(errors,external)
    ctx.close()
    print('PASS personal TOD handset: missing slots denied, exact selected revisions, synthetic STT/chat/TTS, bounded TTS chunks, quota stops call without fallback, exact spoken End command, direct ordinary chat call and draft preservation, no recap inference, one consent per selection, change aborts stale result.',flush=True)
if __name__=='__main__':
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start();origin=f'http://127.0.0.1:{server.server_port}'
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            exercise(browser,origin)
            browser.close()
        finally:server.shutdown();server.server_close()
