"""Independent session fence QA: production media acquisition + delayed synthetic
permission, real local account cookie removal, no hardware/providers/decode.
Standalone script, invoke with PYTHONPATH set to combined source; never changes it.
"""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import hashlib,os,secrets,time
from playwright.sync_api import sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import MEDIA,Quiet,ready

# Replace only OS-device APIs. Counts on the real openMicrophone path show
# whether an unauthorized stream ever got connected to a worklet.
DELAYED_DEVICE=MEDIA+"""
fx.counts={requested:0,granted:0,stopped:0,contexts:0,closed:0,nodes:0,connected:0};
fx.pending=[];fx.tracks=[];fx.devices=[];fx.rate=16000;
class FakeLink {connect(x){return x;} disconnect(){}}
window.AudioContext=class {
 constructor(){fx.counts.contexts++;this.sampleRate=fx.rate;this.state='running';this.destination={};
   this.audioWorklet={addModule:async()=>{}};}
 createMediaStreamSource(stream){fx.counts.connected++;return new FakeLink();}
 async resume(){} async close(){if(this.state!=='closed')fx.counts.closed++;this.state='closed';}
};
window.AudioWorkletNode=class extends FakeLink{
 constructor(){super();this.port={onmessage:null,close(){this.onmessage=null;}};fx.counts.nodes++;fx.devices.push(this);setTimeout(()=>this.port.onmessage?.({data:new Float32Array(128)}),0);}
};
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:()=>new Promise(resolve=>{
 fx.counts.requested++;
 fx.pending.push(()=>{fx.counts.granted++;
  const track={stopped:false,stop(){if(!this.stopped){fx.counts.stopped++;this.stopped=true;}},addEventListener(){}};
  fx.tracks.push(track);resolve({getTracks:()=>[track],getAudioTracks:()=>[track]});
 });
})});
"""

SETUP="""() => {
 Object.assign(window.prefs,{sttEngine:'tinyasr',tinyAsrLanguage:'en',tinyAsrRememberModel:true,liveTranscript:true,handsFree:true,voice:'',dotVoice:''});
 const confirm0=window.confirm.bind(window);
 window.confirm=m=>m.startsWith('Use TinyASR') ? true : confirm0(m);
 fx.decoders=[];fx.docAccount=window.account;
 window.openTinyAsrSession=async o=>{
   if(!o.isCurrent())throw Error('Invalid decoder scope');
   const decoder={pushed:0,finished:0,ended:false};
   fx.decoders.push(decoder);
   return {push:a=>{if(!o.isCurrent()||decoder.ended)throw Error('Unexpected PCM');
            decoder.pushed+=a.length;return true;},
           finish:async()=>{decoder.finished++;return 'Authorized fixture sentence.';},
           cancel:()=>{decoder.ended=true;}};
 };
 // Fake playback only; real call response pipeline enters Speaking and
 // requests the hands-free monitor while the playback remains pending.
 fetchServerTtsBlob=async()=>new Blob(['fixture'],{type:'audio/wav'});
 speechSynthesis.getVoices=()=>[];
 // Replace the audio-codec/player device boundary, leaving speech response
 // dispatch, onStart, monitor callback and session gate intact. No sound.
 playTtsBlob=async (blob,signal,onStart)=>new Promise(resolve=>{
    if(signal.aborted){resolve("");return;}
    fx.playing=true;
    signal.addEventListener('abort',()=>resolve(""),{once:true});
    fx.finishReply=()=>resolve("");
    onStart();
 });
 fx.feed=()=>{const n=fx.devices.at(-1);n.port.onmessage({data:new Float32Array(16000).fill(.10)});
             n.port.onmessage({data:new Float32Array(16000)});};
}"""

def exercise(browser,origin,w,scenario):
    mobile=w<600
    c=browser.new_context(viewport={'width':w,'height':900},is_mobile=mobile,has_touch=mobile,service_workers='block')
    c.add_init_script(DELAYED_DEVICE)
    errors=[];external=[];audio_posts=[];chats=[];session_checks=[]

    def route(r):
        u=r.request.url
        if not u.startswith(origin+'/') and not u.startswith('blob:'):
            external.append(u);return r.abort()
        if r.request.method=='POST':
            if '/transcri' in u or '/shared-tod-call/' in u or u.endswith('/api/personal-audio/stt') or '/api/tts' in u:
                audio_posts.append(u);return r.abort()
            if u==origin+'/api/chat':chats.append(r.request.post_data_json)
        return r.continue_()
    c.route('**/*',route)
    c.on('response',lambda r:session_checks.append(r.status) if r.url==origin+'/api/session' else None)
    assert c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Local synthetic fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)}).ok
    p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)))
    p.goto(origin,wait_until='domcontentloaded');ready(p,'window.account && !input.disabled && micConfig?.ready && profile?.name')
    p.evaluate(SETUP)
    if scenario=="tod":
        if mobile:p.locator('#sidebar-toggle').tap()
        (p.locator('#dot-mode-btn').tap if mobile else p.locator('#dot-mode-btn').click)()
        ready(p,"activeThreadId==='dot' && !input.disabled")
    target=p.locator('#call-open' if scenario=='tod' else '#voice-shortcut')
    (target.tap if mobile else target.click)()
    ready(p,'fx.pending.length===1 && activeCall?.tinyASR && fx.counts.nodes===0')
    if scenario in ('monitor','monitor-valid'):
        assert p.evaluate('fx.decoders.length===1')
        p.evaluate('fx.pending.shift()()')
        ready(p,"activeCall?.phase==='Listening' && fx.counts.nodes===1 && fx.counts.connected===1")
        p.evaluate('fx.feed()')
        try:ready(p,"fx.pending.length===1 && !!activeCall?.monitor && fx.playing && activeCall.phase==='Speaking'")
        except Exception:
            print("MONITOR DIAGNOSTICS",p.evaluate("({phase:activeCall?.phase,notice:activeCall?.notice,monitor:!!activeCall?.monitor,work:!!activeCall?.work,pending:fx.pending.length,device:!!activeCall?.device,playing:!!fx.playing,counts:fx.counts,decoders:fx.decoders,stt:window.prefs.sttEngine,handsFree:window.prefs.handsFree,voice:voicePreference(),muted:activeCall?.muted,doc:document.querySelector('#turn-status').textContent})"),"errors",errors,"chatlen",len(chats),flush=True)
            raise
        assert len(chats)==1 and 'Authorized fixture sentence.' in str(chats[0]), chats
        assert p.evaluate('fx.counts.nodes===1 && fx.counts.connected===1 && fx.decoders[1].pushed===0')
    count_before=p.evaluate('fx.counts')
    checks_before=len(session_checks)
    nchat=len(chats)
    if scenario=='monitor-valid':
        p.evaluate('fx.pending.shift()()')
        ready(p,'fx.counts.nodes===2 && fx.counts.connected===2 && !!activeCall?.monitor')
        assert len(session_checks)>checks_before and session_checks[-1]==200
        print('PASS',w,scenario,'valid grant accepted after fresh session check (positive control)',flush=True)
        p.evaluate('endCall(false,false)')
        ready(p,'fx.tracks.every(t=>t.stopped) && fx.counts.closed===fx.counts.contexts')
    else:
        assert c.cookies(),"missing disposable account cookie"
        c.clear_cookies()
        assert p.evaluate('window.account===fx.docAccount'),"document identity was already replaced"
        p.evaluate('fx.pending.shift()()')
        ready(p,'fx.counts.granted===fx.counts.requested && fx.tracks.every(t=>t.stopped) && fx.counts.closed===fx.counts.contexts')
        ready(p,'!activeCall && fx.decoders.every(d=>d.ended)')
        counts=p.evaluate('fx.counts')
        assert counts['nodes']==count_before['nodes'] and counts['connected']==count_before['connected'], (count_before,counts)
        assert p.evaluate('fx.decoders.at(-1).pushed===0 && fx.decoders.at(-1).finished===0')
        assert len(session_checks)>checks_before and 401 in session_checks[checks_before:],session_checks
        assert len(chats)==nchat
        print('PASS',w,scenario,'actual cookie loss after permission request; late grant stopped; no new worklet/PCM/send;',counts,'session status',session_checks[checks_before:],flush=True)
    assert not errors and not external and not audio_posts,(errors,external,audio_posts)
    c.close()

def main():
    source=Path(__import__('app').__file__).resolve().parent
    names=('web/js/call.js','web/js/mic.js','web/js/chat.js','web/js/mithi.js','app.py','backend/mithi_assets.py')
    stamps=lambda:{n:hashlib.sha256((source/n).read_bytes()).hexdigest() for n in names}
    before=stamps()
    print('SOURCE',source,before,flush=True)
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        srv.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));srv.local_personal_keys=False
        origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
        b=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
        try:
            for w in (1363,390):
                for scenario in ('monitor','monitor-valid') if os.getenv('MONITOR_ONLY') else ('ordinary','tod','monitor','monitor-valid'):exercise(b,origin,w,scenario)
        finally:
            b.close();srv.shutdown();srv.server_close()
    assert before==stamps(),"worktree changed during QA"
    print('PASS unchanged source hashes; 8 independent call gate checks.',flush=True)
if __name__=='__main__':main()
