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

def exercise(browser,origin):
    ctx=browser.new_context(viewport={'width':1363,'height':936},service_workers='block');ctx.add_init_script(MEDIA)
    events=[];history=[];external=[];errors=[];dialogs=[];consent=[False];tts_fail=[False]
    reply=' '.join(['synthetic']*55)+'.'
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
                return r.fulfill(json={'outcome':'transcript','text':'Synthetic own-key spoken message'})
            if path=='/api/chat':
                assert h.get('x-oxygen-audio-stt')==STT and h.get('x-oxygen-audio-tts')==TTS
                d=req.post_data_json
                assert set(d)=={'message','voice','threadId','personalVoice'} and d['personalVoice'] is True
                assert d['threadId']=='dot' and d['message']=='Synthetic own-key spoken message'
                assert set(d['voice'])=={'session','turn'}
                return r.fulfill(content_type='application/x-ndjson',body=json.dumps({'reply':reply})+'\n')
            assert h.get('x-oxygen-audio-tts')==TTS and not h.get('x-oxygen-audio-stt')
            d=req.post_data_json
            assert set(d)=={'text'} and 1<=len(d['text'])<=200
            if tts_fail[0]:return r.fulfill(status=429,json={'error':'Selected voice quota exhausted'})
            return r.fulfill(content_type='audio/wav',body=audio())
        if req.method=='POST' and path=='/api/call-end':
            d=req.post_data_json;history.append(d)
            assert d['threadId']=='dot' and d['completedVoiceTurns']==[] and 'sharedTurns' not in d
            return r.fulfill(json={'calls':[]})
        return r.continue_()
    ctx.route('**/*',route)
    assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={
        'name':'Own call fixture','email':secrets.token_hex(8)+'@example.org','password':secrets.token_urlsafe(20)}).ok
    p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)))
    def dialog(d):
        dialogs.append(d.message)
        d.accept() if consent[0] else d.dismiss()
    p.on('dialog',dialog)
    p.goto(origin,wait_until='domcontentloaded');ready(p,'window.account && workspaceSessionContext && !input.disabled && micConfig?.ready')
    p.evaluate(FIXTURE);p.locator('#dot-mode-btn').click();ready(p,'activeThreadId==="dot"')
    p.evaluate('([chat,stt,tts])=>{window.personalProvider={provider:"gemini-typed",revision:chat,search:"off"};window.personalSpeech={stt:null,tts:null};}',[CHAT,STT,TTS])
    p.locator('#call-open').click()
    expect(p.locator('#turn-status')).to_contain_text('Choose both speech-to-text')
    assert p.evaluate('!activeCall && fx.micStarts===0') and not events and not dialogs
    p.evaluate('(rev)=>{window.personalSpeech.stt={provider:"groq",model:"whisper-large-v3",revision:rev,preview:true};}',STT)
    p.locator('#call-open').click()
    assert p.evaluate('!activeCall && fx.micStarts===0') and not events
    p.evaluate('(rev)=>{window.personalSpeech.tts={provider:"groq",model:"canopylabs/orpheus-v1-english",revision:rev,voice:"troy"};}',TTS)
    p.locator('#call-open').click();assert len(dialogs)==1 and not events and p.evaluate('!activeCall && fx.micStarts===0')
    consent[0]=True;p.locator('#call-open').click();ready(p,'activeCall?.personalVoice && activeCall.phase==="Listening"')
    assert p.evaluate('callBackground.disabled && document.querySelector("#call-video").disabled')
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2 && fx.plays>=2')
    assert events[:2]==['/api/transcribe','/api/chat'] and events.count('/api/tts')>=2
    assert not p.evaluate('fx.deviceAttempts')
    # A TTS limit is actionable and does not silently switch to another voice.
    tts_fail[0]=True;before=len(events)
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===4')
    assert events[before:]==['/api/transcribe','/api/chat','/api/tts'],events[before:]
    assert not p.evaluate('fx.deviceAttempts')
    expect(p.locator('#call-detail')).to_contain_text('Selected API voice is unavailable')
    p.locator('#call-end').click();ready(p,'!activeCall');p.wait_for_timeout(150)
    assert history and history[-1]['voice']==2
    # Same precise account/key selection may start again without a second popup.
    tts_fail[0]=False;p.locator('#call-open').click();ready(p,'activeCall?.personalVoice && activeCall.phase==="Listening"')
    assert len(dialogs)==2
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
    print('PASS personal TOD handset: missing slots denied, exact selected revisions, synthetic STT/chat/TTS, bounded TTS chunks, no fallback on quota, no recap inference, one consent per selection, change aborts stale result.',flush=True)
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
