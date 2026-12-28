"""Bounded foreground TOD UI; local browser, synthetic media/provider responses."""
from functools import partial
import io,os,secrets,wave
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import MEDIA,Quiet,ready

PREFIX='/api/shared-tod-call/'

def audio():
    b=io.BytesIO()
    with wave.open(b,'wb') as w:w.setparams((1,2,16000,0,'NONE',''));w.writeframes(b'\0\x20'*16000)
    return b.getvalue()

FIXTURE="""()=>{
    fx.plays=0;fx.clockOffset=0;
    const realNow=performance.now.bind(performance);
    Object.defineProperty(performance,"now",{value:()=>realNow()+fx.clockOffset,configurable:true});
    openMicrophone=async(device,current,samples)=>{
        if(!current())throw Error('inactive');fx.micStarts++;fx.samples=samples;
        device.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
    };
    callVoice=()=>null;
    HTMLMediaElement.prototype.play=function(){
        if(this===activeCall?.player){fx.plays++;this.onplaying?.();queueMicrotask(()=>this.onended?.());}
        return Promise.resolve();
    };
    fx.speakTurn=()=>{fx.samples(new Float32Array(16000).fill(.2));fx.samples(new Float32Array(32000));};
    const original=workspaceFetch;
    workspaceFetch=(path,opts={})=>{
        if(path==='/api/shared-tod-call/start'&&fx.deferStart){
            fx.deferStart=false;fx.startSignal=opts.signal;
            const sid=JSON.parse(opts.body).session;
            return new Promise(resolve=>fx.finishStart=()=>resolve(new Response(JSON.stringify({session:sid,seconds:180,turns:3,maxAudioSeconds:20}),{headers:{'Content-Type':'application/json'}})));
        }
        if(path==='/api/shared-tod-call/turn'&&fx.defer){
            fx.defer=false;fx.lateSignal=opts.signal;fx.lateRequest=opts.headers['X-Shared-Call-Request'];
            return new Promise(resolve=>fx.finishLate=()=>resolve(new Response(JSON.stringify({outcome:'reply',transcript:'late private words',reply:'late reply',remaining:1}),{headers:{'Content-Type':'application/json'}})));
        }
        return original(path,opts);
    };
}"""

def exercise(browser,origin):
    ctx=browser.new_context(viewport={'width':1363,'height':936},service_workers='block');ctx.add_init_script(MEDIA)
    events=[];errors=[];forbidden=[];consent=[False];limit=[False]
    def route(r):
        url=r.request.url
        if not url.startswith(origin+'/'):
            forbidden.append(url);return r.abort()
        p=url.removeprefix(origin);req=r.request
        if p.startswith(PREFIX):
            op=p.removeprefix(PREFIX);events.append((op,req.headers,req.post_data_buffer))
            assert req.headers.get('x-oxygen-workspace-context') and req.method=='POST'
            if op=='start':
                d=req.post_data_json;assert set(d)=={'session','consent'} and d['consent'] is True
                return r.fulfill(json={'session':d['session'],'seconds':180,'turns':3,'maxAudioSeconds':20})
            assert len(req.headers['x-shared-call-session'])==32
            if op=='turn':
                with wave.open(io.BytesIO(req.post_data_buffer),'rb') as w:
                    assert (w.getnchannels(),w.getsampwidth(),w.getframerate())==(1,2,16000) and 4800<=w.getnframes()<=320000
                if limit[0]:return r.fulfill(status=429,json={'error':'limit'})
                return r.fulfill(json={'outcome':'reply','transcript':'Synthetic first speech','reply':'வணக்கம்','remaining':2})
            if op=='local-speech':return r.fulfill(content_type='audio/wav',body=audio())
            if op in ('cancel','end'):return r.fulfill(json={'stopped':True,'ended':True})
            raise AssertionError(op)
        if p in ('/api/chat','/api/transcribe','/api/tts') and req.method=='POST':
            forbidden.append(p);return r.abort()
        return r.continue_()
    ctx.route('**/*',route)
    assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic TOD owner','email':secrets.token_hex(7)+'@example.org','password':secrets.token_urlsafe(18)}).ok
    p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda d:d.accept() if consent[0] else d.dismiss())
    p.goto(origin,wait_until='domcontentloaded');ready(p,'window.account && workspaceSessionContext && !input.disabled && micConfig?.ready');p.evaluate(FIXTURE)
    p.locator('#dot-mode-btn').click();ready(p,'activeThreadId==="dot" && !chatSurface.hidden')
    p.evaluate('micConfig={...micConfig,sharedTODCallConfigured:true};window.syncSharedTODEntry()')
    def start():
        menu=p.locator('#assistant-menu')
        if not menu.evaluate('(el)=>el.open'):menu.locator('summary').click()
        menu.locator('#shared-tod-call-entry').click()
    start();assert not events and p.evaluate('fx.micStarts')==0
    consent[0]=True
    p.evaluate('fx.deferStart=true');start();ready(p,'fx.finishStart')
    p.evaluate('fx.clockOffset=181000;fx.finishStart()')
    ready(p,'!pendingCallSetup')
    assert p.evaluate('!activeCall && fx.micStarts===0'),"Late start opened microphone after 3-minute consent cap"
    expect(p.locator('#turn-status')).to_contain_text('time limit')
    p.evaluate('fx.clockOffset=0;fx.finishStart=null;fx.deferStart=true')
    start();ready(p,'fx.finishStart')
    p.evaluate("window.dispatchEvent(new StorageEvent('storage',{key:'chattpg-workspace-changed',newValue:'fixture-account-change'}))")
    ready(p,'!pendingCallSetup && fx.startSignal.aborted')
    p.evaluate('fx.finishStart()');p.wait_for_timeout(100)
    assert p.evaluate('!activeCall && fx.micStarts===0')
    p.wait_for_timeout(200);events.clear()
    start();ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
    assert p.evaluate('callBackground.disabled && !activeCall.background && document.querySelector("#call-video").disabled')
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2 && fx.micStarts>=2')
    assert [e[0] for e in events][:3]==['start','turn','local-speech']
    assert p.evaluate('fx.plays')==1
    p.evaluate('fx.defer=true;fx.speakTurn()');ready(p,'fx.finishLate')
    p.locator('#call-mute').click();ready(p,'activeCall.muted && fx.lateSignal.aborted && !activeCall.device')
    p.evaluate('fx.finishLate()');p.wait_for_timeout(200)
    assert p.evaluate('activeCall.lines.length')==2
    ready(p,'activeCall.muted')
    assert any(op=='cancel' and h.get('x-shared-call-request')==p.evaluate('fx.lateRequest') for op,h,_ in events)
    p.locator('#call-mute').click();ready(p,'!activeCall.muted && activeCall.phase==="Listening"')
    limit[0]=True;p.evaluate('fx.speakTurn()');ready(p,'!activeCall')
    expect(p.locator('#turn-status')).to_contain_text('Shared call limit reached')
    limit[0]=False;start();ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
    p.locator('#sidebar-plugins-btn').click();ready(p,'!activeCall && chatSurface.hidden')
    p.wait_for_timeout(200);assert sum(op=='end' for op,_,_ in events)>=2
    # Re-enter TOD after leaving the shared call, then an account-change signal
    # stops a foreground listening microphone before any newly authenticated use.
    p.locator('#dot-mode-btn').click();ready(p,'activeThreadId==="dot" && !chatSurface.hidden')
    start();ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
    before=p.evaluate('fx.micStops')
    p.evaluate("window.dispatchEvent(new StorageEvent('storage',{key:'chattpg-workspace-changed',newValue:'fixture-account-change-listening'}))")
    ready(p,'!activeCall && fx.micStops>'+str(before))
    assert not forbidden and not errors,(forbidden,errors)
    ctx.close();print('PASS: consent denied no mic/network, late setup cap, account-change setup/capture cancellation, short hosted turns, local-only playback, mute/late cancel, quota end, foreground navigation stop. Synthetic source only.',flush=True)

if __name__=='__main__':
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start();origin=f'http://127.0.0.1:{server.server_port}'
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            exercise(browser,origin);browser.close()
        finally:server.shutdown();server.server_close()
