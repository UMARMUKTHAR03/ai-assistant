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
SPEECH_STATUS='/api/shared-free-voice/status'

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
    fx.deviceMode='none';fx.deviceAttempts=0;fx.deviceCancels=0;fx.deviceStarts=0;
    callVoice=()=>fx.deviceMode==='none'?null:{localService:true,lang:'ta-IN',voiceURI:'fixture-ta'};
    window.SpeechSynthesisUtterance=function(text){this.text=text;};
    window.speechSynthesis.cancel=()=>{fx.deviceCancels++;if(fx.cancelFails){fx.cancelFails=false;throw Error('fixture cancel refused');}};
    window.speechSynthesis.speak=utterance=>{
        fx.deviceAttempts++;fx.deviceUtterance=utterance;fx.deviceError=utterance.onerror;
        const err=(error,charIndex=0,elapsedTime=0)=>({error,charIndex,elapsedTime});
        switch(fx.deviceMode){
        case 'success':fx.deviceStarts++;utterance.onstart();utterance.onend();break;
        case 'voice-unavailable':case 'language-unavailable':case 'synthesis-unavailable':
            utterance.onerror(err(fx.deviceMode));break;
        case 'partial':fx.deviceStarts++;utterance.onstart();utterance.onerror(err('voice-unavailable'));break;
        case 'boundary':utterance.onboundary();utterance.onerror(err('voice-unavailable'));break;
        case 'nonzero-char':utterance.onerror(err('voice-unavailable',1,0));break;
        case 'nonzero-time':utterance.onerror(err('language-unavailable',0,.2));break;
        case 'unknown-progress':utterance.onerror({error:'voice-unavailable'});break;
        case 'still-speaking':
            Object.defineProperty(window.speechSynthesis,'speaking',{value:true,configurable:true});
            try{utterance.onerror(err('voice-unavailable'));}finally{delete window.speechSynthesis.speaking;}break;
        case 'cancel-refused':fx.cancelFails=true;utterance.onerror(err('voice-unavailable'));break;
        case 'generic':utterance.onerror(err('synthesis-failed'));break;
        case 'denied':utterance.onerror(err('not-allowed'));break;
        case 'interrupted':utterance.onerror(err('interrupted'));break;
        case 'exception':throw Error('fixture failed');
        case 'hold':break;
        default:throw Error('unexpected device mode '+fx.deviceMode);
        }
    };
    const realSetTimeout=window.setTimeout;
    window.setTimeout=(fn,ms,...args)=>{
        if(fx.fakePlaybackTimeout&&ms===25000){fx.timeoutPlayback=fn;}
        return realSetTimeout(fn,ms,...args);
    };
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
        if(path==='/api/shared-tod-call/local-speech'&&fx.deferLocal){
            fx.deferLocal=false;fx.localSignal=opts.signal;
            return original(path,opts).then(response=>new Promise(resolve=>fx.finishLocal=()=>resolve(response)));
        }
        if(path==='/api/shared-tod-call/turn'&&fx.holdReply){
            fx.holdReply=false;fx.replySignal=opts.signal;
            return original(path,opts).then(response=>new Promise(resolve=>fx.finishReply=()=>resolve(response)));
        }
        if(path==='/api/shared-tod-call/turn'&&fx.defer){
            fx.defer=false;fx.lateSignal=opts.signal;fx.lateRequest=opts.headers['X-Shared-Call-Request'];
            return new Promise(resolve=>fx.finishLate=()=>resolve(new Response(JSON.stringify({outcome:'reply',transcript:'late private words',reply:'late reply',remaining:1}),{headers:{'Content-Type':'application/json'}})));
        }
        return original(path,opts);
    };
}"""

def exercise(browser,origin,viewport=(1363,936)):
    mobile=viewport[0]<500
    ctx=browser.new_context(viewport={'width':viewport[0],'height':viewport[1]},has_touch=mobile,service_workers='block');ctx.add_init_script(MEDIA)
    events=[];errors=[];forbidden=[];history=[];consent=[False];limit=[False];owner_denied=[False];public_voice=[False];cloud_fail=[0]
    def route(r):
        url=r.request.url
        if not url.startswith(origin+'/'):
            forbidden.append(url);return r.abort()
        p=url.removeprefix(origin);req=r.request
        if p==SPEECH_STATUS:
            assert req.method=='POST' and req.headers.get('x-oxygen-workspace-context') and not req.post_data_buffer
            assert 'x-shared-voice-consent' not in req.headers and 'x-shared-voice-request' not in req.headers
            # Use real outer cookie/context authorization even in this legacy
            # synthetic account fixture; only then stub native pilot readiness.
            actual=r.fetch()
            if actual.status==401:return r.fulfill(response=actual)
            assert actual.status==404,actual.status
            if owner_denied[0]:return r.fulfill(status=403,json={'error':'Shared speech unavailable for this sign-in.'})
            return r.fulfill(json={'available':True,'transcription':True,'reviewedText':True,'ttsLanguages':['en','ar'],**({'scope':'verified-demo','publicCallGroqTTS':True} if public_voice[0] else {})})
        if p.startswith(PREFIX):
            op=p.removeprefix(PREFIX);events.append((op,req.headers,req.post_data_buffer))
            assert req.headers.get('x-oxygen-workspace-context') and req.method=='POST'
            if op=='start':
                d=req.post_data_json;assert set(d)==({'session','consent','replyVoice'} if public_voice[0] else {'session','consent'}) and d['consent'] is True
                return r.fulfill(json={'session':d['session'],'seconds':180,'turns':3,'maxAudioSeconds':20,**({'replyVoice':d['replyVoice']} if public_voice[0] else {})})
            assert len(req.headers['x-shared-call-session'])==32
            if op=='turn':
                with wave.open(io.BytesIO(req.post_data_buffer),'rb') as w:
                    assert (w.getnchannels(),w.getsampwidth(),w.getframerate())==(1,2,16000) and 4800<=w.getnframes()<=320000
                if limit[0]:return r.fulfill(status=429,json={'error':'limit'})
                return r.fulfill(json={'outcome':'reply','transcript':'Synthetic first speech','reply':'Hello friend' if public_voice[0] else 'வணக்கம்','remaining':2,'receipt':'a'*64})
            if op in ('local-speech','cloud-speech'):
                if op=='cloud-speech' and cloud_fail[0]:return r.fulfill(status=cloud_fail[0],json={'error':'synthetic speech failure'})
                assert not req.post_data_buffer and len(req.headers['x-shared-call-request'])==32
                turn=next(h for op,h,_ in reversed(events[:-1]) if op=='turn')
                assert all(req.headers[k]==turn[k] for k in ('x-shared-call-session','x-shared-call-request'))
                return r.fulfill(content_type='audio/wav',body=audio())
            if op in ('cancel','end'):return r.fulfill(json={'stopped':True,'ended':True})
            raise AssertionError(op)
        if p=='/api/call-end':
            value=req.post_data_json
            if 'sharedTurns' in value:
                assert req.headers.get('x-oxygen-workspace-context')
                assert value['voice']==len(value['sharedTurns']) and value['typed']==0 and value['completedVoiceTurns']==[]
                assert 'handoffVoiceTurns' not in value
                assert all(set(t)=={'turn','transcript','reply','receipt'} and t['receipt']=='a'*64 and t['transcript']=='Synthetic first speech' for t in value['sharedTurns'])
                history.append(value)
                return r.fulfill(json={'calls':[]})
        if p in ('/api/chat','/api/transcribe','/api/tts') and req.method=='POST':
            forbidden.append(p);return r.abort()
        return r.continue_()
    ctx.route('**/*',route)
    assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic TOD owner','email':secrets.token_hex(7)+'@example.org','password':secrets.token_urlsafe(18)}).ok
    p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda d:d.accept() if consent[0] else d.dismiss())
    def act(control):control.tap() if mobile else control.click()
    def sidebar(selector):
        # The full Plugins view has its own visible mobile Back to chat action.
        if mobile and p.locator('#plugins-view-back').is_visible():act(p.locator('#plugins-view-back'))
        if mobile and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):act(p.locator('#sidebar-toggle'))
        act(p.locator(selector))
    p.goto(origin,wait_until='domcontentloaded');ready(p,'window.account && workspaceSessionContext && !input.disabled && micConfig?.ready');p.evaluate(FIXTURE)
    sidebar('#dot-mode-btn');ready(p,'activeThreadId==="dot" && !chatSurface.hidden')
    menu=p.locator('#assistant-menu')
    act(menu.locator('summary'))
    expect(p.locator('#shared-voice-options')).to_have_count(0)
    expect(p.locator('#shared-tod-call-entry')).to_have_count(0)
    expect(p.locator('#shared-voice-entry')).to_have_count(0)
    p.evaluate('micConfig={...micConfig,sharedTODCallConfigured:true,sharedSpeechPilotConfigured:true};window.syncSharedVoiceEntry()')
    assert not events and p.evaluate('fx.micStarts')==0
    act(menu.locator('summary'))
    def start():
        act(p.locator('#call-open'))
    start();ready(p,'!pendingCallSetup');assert not events and p.evaluate('fx.micStarts')==0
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
    assert p.locator("#shared-voice-options").count()==0
    assert p.evaluate('!callBackground.disabled && activeCall.background && document.querySelector("#call-video").disabled')
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2 && fx.micStarts>=2')
    assert [e[0] for e in events][:3]==['start','turn','local-speech']
    assert p.evaluate('fx.plays')==1
    p.evaluate('fx.defer=true;fx.speakTurn()');ready(p,'fx.finishLate')
    act(p.locator('#call-mute'));ready(p,'activeCall.muted && fx.lateSignal.aborted && !activeCall.device')
    p.evaluate('fx.finishLate()');p.wait_for_timeout(200)
    assert p.evaluate('activeCall.lines.length')==2
    ready(p,'activeCall.muted')
    assert any(op=='cancel' and h.get('x-shared-call-request')==p.evaluate('fx.lateRequest') for op,h,_ in events)
    act(p.locator('#call-mute'));ready(p,'!activeCall.muted && activeCall.phase==="Listening"')
    limit[0]=True;p.evaluate('fx.speakTurn()');ready(p,'!activeCall')
    expect(p.locator('#turn-status')).to_contain_text('Shared call limit reached')
    p.wait_for_timeout(200);assert len(history)==1 and history[0]['voice']==1
    limit[0]=False;start();ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
    stamp=p.evaluate('({id:activeCall.id,t:activeCall.startedAt,m:fx.micStarts})')
    end_count=sum(op=='end' for op,_,_ in events)
    sidebar('#sidebar-plugins-btn');ready(p,'!!activeCall && chatSurface.hidden')
    expect(p.locator('#tod-away-controls')).to_be_visible()
    assert p.evaluate('!handleCallText && activeCall.device && activeCall.background')
    assert stamp==p.evaluate('({id:activeCall.id,t:activeCall.startedAt,m:fx.micStarts})')
    p.evaluate("Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));fx.speakTurn()")
    ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2')
    p.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
    assert sum(op=='end' for op,_,_ in events)==end_count
    assert not p.locator('#plugins-view').get_by_text('Synthetic first speech').count()
    act(p.locator('#tod-away-controls button',has_text='End'));ready(p,'!activeCall')
    p.wait_for_timeout(200);assert sum(op=='end' for op,_,_ in events)==end_count+1
    assert history[-1]['session']==stamp['id'] and history[-1]['threadId']=='dot'
    # Quota, expiry and failed playback away from TOD must replace the
    # ongoing badge with fixed public copy, never the private reply/draft.
    hud=p.locator('#tod-away-controls');dismiss=hud.get_by_role('button',name='Dismiss TOD call notice')
    for reason,expected in [('quota','shared usage limit reached'),('time','time limit reached'),('audio','spoken reply unavailable')]:
        sidebar('#dot-mode-btn');ready(p,'activeThreadId==="dot" && !chatSurface.hidden')
        start();ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
        sidebar('#sidebar-plugins-btn' if reason=='time' else '#new-chat-btn')
        if reason=='time':
            ready(p,'chatSurface.hidden');p.evaluate('fx.clockOffset=181000')
        else:
            ready(p,"activeThreadId==='__draft__' && !input.disabled")
            p.locator('#message').fill('Unrelated draft')
            limit[0]=reason=='quota'
            if reason=='audio':p.evaluate("fx.deviceMode='partial'")
            p.evaluate('fx.speakTurn()')
        ready(p,'!activeCall');expect(p.locator('#sidebar-call-dot')).to_be_hidden()
        expect(hud).to_be_visible();expect(hud.locator('[role="status"]')).to_have_text('TOD call ended: '+expected+'.')
        expect(hud.get_by_role('button',name='End TOD call')).to_have_count(0)
        expect(dismiss).to_be_visible()
        assert not any(t in hud.inner_text() for t in ['Synthetic first speech','வணக்கம்','Reply:'])
        if reason!='time':assert p.locator('#message').input_value()=='Unrelated draft'
        if reason=='audio':p.evaluate("window.dispatchEvent(new StorageEvent('storage',{key:'chattpg-workspace-changed',newValue:'changed'}))")
        else:act(dismiss)
        expect(hud).to_be_hidden()
        p.evaluate("fx.clockOffset=0;fx.deviceMode='none'");limit[0]=False
    # Real shared call entry/turn with synthetic device availability. The
    # fallback must speak the same Tamil reply via empty, same-request server
    # local retrieval; it is not another STT, LLM, or external TTS attempt.
    sidebar('#dot-mode-btn');ready(p,'activeThreadId==="dot" && !chatSurface.hidden')
    def begin(mode):
        events.clear();p.evaluate('(mode)=>{fx.deviceMode=mode;fx.deviceUtterance=null;fx.deviceError=null;fx.finishLocal=null;fx.timeoutPlayback=null;}',mode)
        start();ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
        before=p.evaluate('({plays:fx.plays,device:fx.deviceAttempts,starts:fx.deviceStarts})')
        p.evaluate('fx.speakTurn()')
        ready(p,'fx.deviceAttempts>'+str(before['device']))
        return before
    def finish():
        act(p.locator('#call-end'));ready(p,'!activeCall');p.wait_for_timeout(100)
    def count(op):return sum(e[0]==op for e in events)
    for mode in ('success','voice-unavailable','language-unavailable','synthesis-unavailable'):
        before=begin(mode)
        ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2')
        eligible=mode!='success'
        assert count('turn')==1 and count('local-speech')==int(eligible),(mode,events)
        assert p.evaluate('fx.deviceUtterance.lang')=='ta-IN' and p.evaluate('fx.deviceUtterance.text')=='வணக்கம்'
        assert p.evaluate('fx.plays')==before['plays']+int(eligible)
        assert p.evaluate('fx.deviceStarts')==before['starts']+int(not eligible)
        finish()
    for mode in ('partial','boundary','nonzero-char','nonzero-time','unknown-progress','still-speaking','cancel-refused','generic','denied','interrupted','exception'):
        before=begin(mode)
        ready(p,'!activeCall')
        assert count('turn')==1 and count('local-speech')==0,(mode,events)
        assert p.evaluate('fx.plays')==before['plays'],mode
        expect(p.locator('#turn-status')).to_contain_text('Local device playback could not be stopped' if mode=='cancel-refused' else 'Local device playback failed')
        p.wait_for_timeout(100)
    p.evaluate('fx.fakePlaybackTimeout=true');before=begin('hold');ready(p,'fx.timeoutPlayback')
    p.evaluate('fx.timeoutPlayback();fx.fakePlaybackTimeout=false');ready(p,'!activeCall')
    assert count('local-speech')==0 and p.evaluate('fx.plays')==before['plays']
    expect(p.locator('#turn-status')).to_contain_text('timed out')
    before=begin('hold');act(p.locator('#call-mute'));ready(p,'activeCall?.muted && !activeCall.work')
    p.evaluate("fx.deviceError({error:'voice-unavailable',charIndex:0,elapsedTime:0})")
    p.wait_for_timeout(100);assert count('local-speech')==0 and p.evaluate('fx.plays')==before['plays']
    finish()
    p.evaluate('fx.deferLocal=true');before=begin('voice-unavailable');ready(p,'fx.finishLocal')
    assert count('local-speech')==1
    finish();assert p.evaluate('fx.localSignal.aborted')
    p.evaluate('fx.finishLocal()');p.wait_for_timeout(100)
    assert p.evaluate('fx.plays')==before['plays'] and count('local-speech')==1
    # Re-enter TOD after leaving the shared call, then an account-change signal
    # stops a foreground listening microphone before any newly authenticated use.
    sidebar('#dot-mode-btn');ready(p,'activeThreadId==="dot" && !chatSurface.hidden')
    start();ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
    before=p.evaluate('fx.micStops')
    p.evaluate("window.dispatchEvent(new StorageEvent('storage',{key:'chattpg-workspace-changed',newValue:'fixture-account-change-listening'}))")
    ready(p,'!activeCall && fx.micStops>'+str(before))
    # Actual replacement cookie, no storage event. First hold completed reply
    # before any publication; then separately hold the local WAV before audio.
    def replace_account():
        assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Replacement','email':secrets.token_hex(7)+'@example.org','password':secrets.token_urlsafe(18)}).ok
    def reset_page():
        owner_denied[0]=False
        replace_account();p.goto(origin,wait_until='domcontentloaded');ready(p,'window.account && workspaceSessionContext && !input.disabled && micConfig?.ready');p.evaluate(FIXTURE)
        sidebar('#dot-mode-btn');ready(p,'activeThreadId==="dot" && !chatSurface.hidden')
        p.evaluate('micConfig={...micConfig,sharedTODCallConfigured:true};window.syncSharedTODEntry()')
    # Native owner eligibility can disappear while the ordinary cookie remains
    # valid. Both held reply and held WAV must be dropped on the exact status403.
    reset_page();p.evaluate("fx.deviceMode='success';fx.holdReply=true")
    start();ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"');p.evaluate('fx.speakTurn()');ready(p,'fx.finishReply')
    assert ctx.request.get(origin+'/api/session',headers={'X-Oxygen-Workspace-Context':p.evaluate('workspaceSessionContext')}).status==200
    owner_denied[0]=True;p.evaluate('fx.finishReply()');ready(p,'!activeCall && !workspaceSessionBlocked')
    assert p.evaluate('fx.deviceAttempts===0 && fx.plays===0')
    expect(p.locator('#turn-status')).to_contain_text('session could not be confirmed')
    reset_page();p.evaluate('fx.deferLocal=true');before=begin('voice-unavailable');ready(p,'fx.finishLocal')
    assert ctx.request.get(origin+'/api/session',headers={'X-Oxygen-Workspace-Context':p.evaluate('workspaceSessionContext')}).status==200
    owner_denied[0]=True;p.evaluate('fx.finishLocal()');ready(p,'!activeCall && !workspaceSessionBlocked')
    assert p.evaluate('fx.plays')==before['plays'] and count('local-speech')==1
    expect(p.locator('#turn-status')).to_contain_text('session could not be confirmed')
    # Actual replacement cookie, even without a storage event, still fails the
    # real outer context authorization of the mocked status route.
    reset_page();p.evaluate("fx.deviceMode='success';fx.holdReply=true")
    start();ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"');p.evaluate('fx.speakTurn()');ready(p,'fx.finishReply')
    replace_account();p.evaluate('fx.finishReply()');ready(p,'!activeCall && workspaceSessionBlocked')
    assert p.evaluate('fx.deviceAttempts===0 && fx.plays===0')
    reset_page();p.evaluate('fx.deferLocal=true');before=begin('voice-unavailable');ready(p,'fx.finishLocal')
    replace_account();p.evaluate('fx.finishLocal()');ready(p,'!activeCall && workspaceSessionBlocked')
    assert p.evaluate('fx.plays')==before['plays'] and count('local-speech')==1
    # Explicit public Groq voice mode never attempts device/local playback.
    reset_page();public_voice[0]=True;events.clear();p.evaluate("fx.deviceMode='success';window.prefs.speechLanguage='ar-SA'")
    start();expect(p.get_by_role('dialog',name='Choose spoken reply')).to_be_visible()
    assert not events and p.evaluate('fx.micStarts')==0
    act(p.get_by_role('button',name='Groq English'))
    ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2')
    assert count('cloud-speech')==1 and count('local-speech')==0
    assert [h['x-speech-language'] for op,h,_ in events if op=='turn']==['en']
    assert p.evaluate('fx.deviceAttempts===0 && fx.plays===1')
    finish()
    # Audio quota failure must have an accurate reason, not a vague call
    # error. The optional device-only readout is separately consented and
    # never uses an additional provider or duplicate audio.
    reset_page();events.clear();cloud_fail[0]=429;p.evaluate("fx.deviceMode='success'")
    start();expect(p.get_by_role('dialog',name='Choose spoken reply')).to_be_visible()
    act(p.get_by_role('button',name='Groq English'))
    ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
    p.evaluate('fx.speakTurn()');ready(p,'!activeCall')
    expect(p.locator('#turn-status')).to_contain_text('shared usage limit')
    assert count('cloud-speech')==1 and count('local-speech')==0 and p.evaluate('fx.deviceAttempts===0')
    reset_page();events.clear();p.evaluate("fx.deviceMode='success';callVoice=()=>({localService:true,lang:'en-US',voiceURI:'fixture-en'})")
    start();dlg=p.get_by_role('dialog',name='Choose spoken reply')
    expect(dlg).to_be_visible();dlg.get_by_role('checkbox').check()
    act(p.get_by_role('button',name='Groq English'))
    ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
    p.evaluate('fx.speakTurn()');ready(p,'activeCall?.phase==="Listening" && activeCall.lines.length===2')
    assert count('cloud-speech')==1 and count('local-speech')==0
    assert p.evaluate('fx.deviceStarts===1 && fx.plays===0')
    finish();cloud_fail[0]=0
    # Choosing the device route is explicit; lack of device voice is surfaced
    # rather than silently dispatching Groq TTS or server-local synthesis.
    reset_page();events.clear();p.evaluate("fx.deviceMode='none'")
    start();expect(p.get_by_role('dialog',name='Choose spoken reply')).to_be_visible()
    act(p.get_by_role('button',name='Device voice'))
    ready(p,'activeCall?.sharedTOD && activeCall.phase==="Listening"')
    p.evaluate('fx.speakTurn()');ready(p,'!activeCall')
    assert count('cloud-speech')==0 and count('local-speech')==0
    expect(p.locator('#turn-status')).to_contain_text('No compatible on-device voice')
    assert not forbidden and not errors,(forbidden,errors)
    ctx.close();print(f'PASS {viewport[0]}x{viewport[1]}: consent denied no mic/provider, late setup cap, account-change setup/capture cancellation, short hosted turns, local-only playback, mute/late cancel, quota end, continuous navigation / tab audio with visible Mute/End, definitive pre-start local-only fallback, no duplicate/uncertain playback, mute/end and exact native-owner denial and actual replaced-cookie stale speech suppression. Synthetic source only.',flush=True)

if __name__=='__main__':
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start();origin=f'http://127.0.0.1:{server.server_port}'
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            for viewport in ((1363,936),(390,844)):exercise(browser,origin,viewport)
            browser.close()
        finally:server.shutdown();server.server_close()
