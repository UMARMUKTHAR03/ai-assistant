"""Actual signed-in browser capture lifecycle. No real microphone, provider or audio playback.
A synthetic OS-device boundary leaves production openMicrophone, UI/state,
account, capture/stop and review code intact. Real zero PCM is valid silence;
muted/stalled/interrupted capture is a different terminal state.
"""
import os
import json
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs,TEST_TRANSCRIPT
from tests.browser_workspace_entry import Quiet
from tests.sidebar_entry import sidebar_action
from tests.browser_assistant_controls import ready

MEDIA=r"""
window.fx={tracks:[],contexts:[],nodes:[],sources:[],requests:0,mode:'healthy',rate:48000,pending:[]};
class Link extends EventTarget {connect(x){return x;}disconnect(){this.disconnected=true;}}
window.AudioContext=class extends EventTarget {
 constructor(){super();this.sampleRate=fx.rate;this.state=fx.mode==='interrupted'?'interrupted':'running';this.destination={};
 this.audioWorklet={addModule:async()=>{}};fx.contexts.push(this);}
 createMediaStreamSource(){const source=new Link();fx.sources.push(source);return source;} async resume(){} async close(){this.state='closed';}
 interrupt(){this.state='interrupted';this.dispatchEvent(new Event('statechange'));}
};
window.AudioWorkletNode=class extends Link {
 constructor(){super();this.port={onmessage:null,close(){this.onmessage=null;}};fx.nodes.push(this);
 if(fx.mode!=='no-frames')setTimeout(()=>this.port.onmessage?.({data:new Float32Array(128)}),0);}
};
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:()=>{
 fx.requests++;
 const stream=()=>{const t=new EventTarget();t.enabled=true;t.muted=fx.mode==='muted';t.readyState='live';
 t.stop=function(){this.readyState='ended';};fx.tracks.push(t);return {getTracks:()=>[t],getAudioTracks:()=>[t]};};
 return fx.mode==='delayed'?new Promise(resolve=>fx.pending.push(()=>resolve(stream()))):Promise.resolve(stream());
}});
fx.samples=(n,v)=>fx.nodes.at(-1)?.port.onmessage?.({data:new Float32Array(n).fill(v)});
fx.phrase=()=>{fx.samples(fx.rate,.12);fx.samples(Math.ceil(fx.rate*.7),0);};
fx.mute=()=>{const t=fx.tracks.at(-1);t.muted=true;t.dispatchEvent(new Event('mute'));};
fx.interrupt=()=>fx.contexts.at(-1).interrupt();
fx.closed=()=>fx.tracks.every(t=>t.readyState==='ended')&&fx.contexts.every(c=>c.state==='closed')&&fx.nodes.every(n=>n.port.onmessage===null&&n.disconnected)&&fx.sources.every(s=>s.disconnected);
"""
def exercise(browser,origin,width,height):
    mobile=width<600
    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=mobile,has_touch=mobile,service_workers='block',reduced_motion='reduce')
    external=[];errors=[];requests=[]
    def route(r):
        if r.request.url.startswith(origin+'/'): return r.continue_()
        external.append(r.request.url);r.abort()
    ctx.route('**/*',route);ctx.add_init_script(MEDIA)
    assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'email':secrets.token_hex(8)+'@example.test','name':'Capture lifecycle fixture','password':secrets.token_urlsafe(20)}).ok
    page=ctx.new_page();page.set_default_timeout(10000)
    def record(r):
        if r.method=='POST' and any(path in r.url for path in ('/api/transcribe','/api/chat','/api/tts','/api/shared-free-voice/','/api/personal-audio/stt','/api/shared-tod-call/')):requests.append(r.url.split(origin)[-1])
    page.on('request',record);page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(origin,wait_until='domcontentloaded');ready(page,'window.account && !input.disabled && micConfig?.ready')
    tap=lambda x:x.tap() if mobile else x.click()
    loc=page.locator;mic=loc('#mic');field=loc('#message');status=loc('#mic-status')
    page.evaluate('window.prefs.liveTranscript=false;window.prefs.handsFree=false;window.confirm=()=>true')
    page.clock.install()
    def advance(ms):page.clock.run_for(ms)
    def keep_closed(before):
        assert page.evaluate('fx.closed()'),page.evaluate('({tracks:fx.tracks.map(t=>t.readyState),contexts:fx.contexts.map(c=>c.state)})')
        n=page.evaluate('fx.requests');advance(1300)
        assert page.evaluate('fx.requests')==n and len(requests)==before
    # Directly exercise the real shared capture entry point to simulate a
    # caller invalidating its owner predicate without explicit release. This
    # is not achievable by ordinary app UI, which proactively cancels its
    # session; the synthetic graph reproduces the leaked pre-first-PCM state.
    before=len(requests);nodes=page.evaluate('fx.nodes.length')
    page.evaluate("""()=>{fx.mode='no-frames';fx.scope={valid:true,samples:0,ended:0,result:null};fx.direct={};
        const scope=fx.scope;
        openMicrophone(fx.direct,()=>scope.valid,()=>scope.samples++,()=>scope.ended++)
            .then(()=>scope.result='ready',e=>scope.result=e.name);}""")
    ready(page,f'fx.nodes.length==={nodes+1} && fx.direct.source && fx.scope.result===null')
    page.evaluate('fx.scope.valid=false')
    advance(800)
    if not page.evaluate("fx.scope.result==='AbortError' && fx.scope.samples===0 && fx.scope.ended===0 && fx.direct.context===null"):
        # Preserve the 800ms watchdog requirement, and prove that an older
        # implementation also fails to release even at its 5s PCM deadline.
        advance(5300)
        raise AssertionError(('scope not retired within watchdog interval; state after deadline',page.evaluate('({result:fx.scope.result,track:fx.tracks.at(-1).readyState,context:fx.contexts.at(-1).state})')))
    keep_closed(before)
    print(json.dumps({'width':width,'path':'direct pre-ready owner loss','settled':'AbortError','graph_released':True,'no_samples_or_ended_callback':True}),flush=True)
    # The same predicate can expire during post-grant authorization, before a
    # graph even attaches. Watch the acquired track without leaking it while
    # an unresolved verification does not respond.
    tracks=page.evaluate('fx.tracks.length');nodes=page.evaluate('fx.nodes.length')
    page.evaluate("""()=>{fx.mode='healthy';fx.verifyScope={valid:true,result:null,entered:false};fx.verifyDevice={};
        const scope=fx.verifyScope;
        openMicrophone(fx.verifyDevice,()=>scope.valid,()=>{throw Error('unexpected PCM')},()=>{throw Error('unexpected ended')},
            {verifyGrant:()=>{scope.entered=true;return new Promise(()=>{});}}).then(()=>scope.result='ready',e=>scope.result=e.message);}""")
    ready(page,f'fx.tracks.length==={tracks+1} && fx.verifyScope.entered && fx.nodes.length==={nodes}')
    page.evaluate('fx.verifyScope.valid=false');advance(800)
    assert page.evaluate('fx.verifyScope.result && fx.verifyScope.result!=="ready" && fx.verifyDevice.context===null && fx.closed()')
    keep_closed(before)
    print(json.dumps({'width':width,'path':'post-grant verification owner loss','settled':True,'old_track_released':True,'worklet_not_connected':True}),flush=True)
    # If a session object is reused, obsolete callbacks/timers must close only
    # captured resources belonging to that old context, never the successor.
    nodes=page.evaluate('fx.nodes.length')
    page.evaluate("""()=>{fx.mode='no-frames';fx.reused={};fx.old={result:null,samples:0,ended:0};const old=fx.old;
        openMicrophone(fx.reused,()=>true,()=>old.samples++,()=>old.ended++).then(()=>old.result='ready',e=>old.result=e.name);}""")
    ready(page,f'fx.nodes.length==={nodes+1} && fx.reused.source && fx.old.result===null')
    page.evaluate("""()=>{fx.old.resources={track:fx.reused.stream.getAudioTracks()[0],context:fx.reused.context,node:fx.reused.node,source:fx.reused.source};
        fx.mode='healthy';fx.successor={result:null,samples:0,ended:0};const next=fx.successor;
        openMicrophone(fx.reused,()=>true,()=>next.samples++,()=>next.ended++).then(()=>next.result='ready',e=>next.result=e.name);}""")
    ready(page,"fx.successor.result==='ready'");advance(800)
    assert page.evaluate("""()=>{const old=fx.old.resources;return fx.old.result==='AbortError' && !fx.old.samples && !fx.old.ended && old.track.readyState==='ended' && old.context.state==='closed' && old.node.port.onmessage===null && old.node.disconnected && old.source.disconnected && fx.reused.stream.getAudioTracks()[0].readyState==='live' && fx.reused.context.state==='running' && fx.reused.node.port.onmessage && !fx.reused.node.disconnected && !fx.reused.source.disconnected;}""")
    page.evaluate('fx.samples(480,.12)');assert page.evaluate('fx.successor.samples===1&&!fx.successor.ended')
    page.evaluate('releaseMic(fx.reused)');keep_closed(before)
    print(json.dumps({'width':width,'path':'same-object successor isolation','old_graph_released':True,'new_graph_alive_and_samples':True,'no_stale_callbacks':True}),flush=True)
    if os.getenv('MIC_OWNERSHIP_ONLY')=='1':
        assert not requests and not external and not errors,(requests,external,errors)
        ctx.close();return
    def begin(mode,is_ready=False):
        n=page.evaluate('fx.requests');page.evaluate('(mode)=>fx.mode=mode',mode);tap(mic)
        ready(page,f'fx.requests==={n+1}')
        if is_ready:ready(page,"capture?.phase==='recording'")
    # Faults at grant: no ready UI, no audio request, unchanged prior text.
    for mode,notice in [('muted','input is muted or interrupted'),('interrupted','Browser audio is interrupted'),('no-frames','No audio data reached')]:
        field.fill('Existing draft');before=len(requests);nodes=page.evaluate('fx.nodes.length');begin(mode)
        ready(page,f'fx.nodes.length==={nodes+1}')
        assert page.evaluate("capture?.phase==='starting'")
        advance(5300);expect(status).to_contain_text(notice);expect(field).to_have_value('Existing draft')
        assert page.evaluate('!capture');keep_closed(before)
        print(json.dumps({'width':width,'path':'composer start','fault':mode,'closed':True,'draft_preserved':True,'speech_posts':0}),flush=True)
    for mode,notice in [('mute','input is muted or interrupted'),('interrupt','Browser audio is interrupted'),('stall','No audio data reached')]:
        field.fill('Existing draft');before=len(requests);begin('healthy',True)
        if mode!='stall':page.evaluate('fx.'+mode+'()')
        else:page.evaluate('fx.samples(128,0)')
        advance(5300 if mode=='stall' else 2800)
        expect(status).to_contain_text(notice);expect(field).to_have_value('Existing draft')
        assert page.evaluate('!capture');keep_closed(before)
        print(json.dumps({'width':width,'path':'composer mid','fault':mode,'closed':True,'speech_posts':0}),flush=True)
    # Actual silence delivers PCM and is not a fault or inferred speech.
    before=len(requests);begin('healthy',True)
    for _ in range(4):page.evaluate('fx.samples(fx.rate,0)');advance(1500)
    assert page.evaluate("capture?.phase==='recording'");tap(loc('#dictation-confirm'));expect(status).to_contain_text('No usable microphone signal')
    expect(field).to_have_value('Existing draft');keep_closed(before)
    # Explicit cancellation of a potentially unbounded native permission prompt.
    begin('delayed');tap(loc('#dictation-cancel'));ready(page,'!capture');page.evaluate('fx.pending.shift()()');ready(page,'fx.closed()');keep_closed(before)
    # Healthy synthetic speech produces the actual editable live/final draft.
    field.fill('Positive');page.evaluate('window.prefs.liveTranscript=true');begin('healthy',True);page.evaluate('fx.phrase()')
    expect(field).to_have_value('Positive '+TEST_TRANSCRIPT,timeout=20000);tap(loc('#dictation-confirm'));expect(loc('#dictation-bar')).to_be_hidden();expect(field).to_have_value('Positive '+TEST_TRANSCRIPT)
    assert len(requests)==before+1 and requests[-1]=='/api/transcribe' and page.evaluate('fx.closed()&&!visibleMessages.length')
    print(json.dumps({'width':width,'path':'composer healthy','valid_zero_frames_not_fault':True,'late_grant_stopped':True,'transcript':True,'single_POST':True}),flush=True)
    field.fill('');field.blur()
    # Ordinary call: interruption during grant and after readiness. No audio POST
    # or autonomous new mic; the visible Retry control re-arms exactly once.
    for tod in [False,True]:
        if tod:
            sidebar_action(page,'#dot-mode-btn');ready(page,"activeThreadId==='dot'&&!input.disabled")
        target=loc('#call-open' if tod else '#voice-shortcut');before=len(requests)
        n=page.evaluate('fx.requests');nodes=page.evaluate('fx.nodes.length');page.evaluate("fx.mode='interrupted'");tap(target)
        ready(page,f'fx.requests==={n+1}');ready(page,f'fx.nodes.length==={nodes+1}')
        assert page.evaluate("activeCall?.phase!=='Listening'")
        advance(5300);expect(loc('#call-detail')).to_contain_text('Browser audio is interrupted');expect(loc('#call-retry')).to_be_visible();keep_closed(before)
        page.evaluate("fx.mode='healthy'");n=page.evaluate('fx.requests');tap(loc('#call-retry'));ready(page,"activeCall?.phase==='Listening'");assert page.evaluate('fx.requests')==n+1
        page.evaluate('fx.mute()');advance(2800);expect(loc('#call-detail')).to_contain_text('input is muted or interrupted');expect(loc('#call-retry')).to_be_visible();keep_closed(before)
        tap(loc('#call-end'));ready(page,'!activeCall')
        print(json.dumps({'width':width,'path':'TOD' if tod else 'ordinary call','startup_and_mid_fault':True,'explicit_retry_once':True,'speech_posts':0}),flush=True)
    # Sky Dive compact voice is review-only. No transient audio/action on faults.
    if mobile:sidebar_action(page,'#sky-open')
    else:tap(loc('#sky-open'))
    sky=loc('#skydive');smic=sky.locator('#sky-mic');result=sky.locator('.sky-result');review_field=sky.get_by_role('textbox',name='Control computer',exact=True)
    before=len(requests);n=page.evaluate('fx.requests');nodes=page.evaluate('fx.nodes.length');page.evaluate("fx.mode='no-frames'");tap(smic)
    ready(page,f'fx.requests==={n+1}');ready(page,f'fx.nodes.length==={nodes+1}')
    expect(sky).to_have_attribute('data-mic-state','permission');advance(5300);expect(result).to_contain_text('No audio data reached');expect(review_field).to_have_value('');keep_closed(before)
    page.evaluate("fx.mode='healthy'");tap(smic);expect(sky).to_have_attribute('data-mic-state','recording');page.evaluate('fx.interrupt()');advance(2800);expect(result).to_contain_text('Browser audio is interrupted');expect(review_field).to_have_value('');keep_closed(before)
    assert not external and not errors,(external,errors)
    print(json.dumps({'width':width,'path':'Sky Dive','startup_and_mid_fault':True,'review_empty':True,'speech_posts':0,'outside':0,'page_errors':0}),flush=True)
    ctx.close()

def main():
    with TemporaryDirectory() as td,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(td),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        origin=f'http://127.0.0.1:{server.server_port}';Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            for dims in ((1363,936),(390,844)):exercise(browser,origin,*dims)
            browser.close()
        finally:server.shutdown();server.server_close()
if __name__=='__main__':main()
