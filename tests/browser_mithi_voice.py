"""Opt-in local pack; real browser and WASM, public synthetic phrases, no mic or real provider."""
import os,time
def observed(page, expr, timeout=80):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if page.evaluate(expr):return
        page.wait_for_timeout(100)
    raise AssertionError("Timed out: "+expr)

from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread
from functools import partial
from playwright.sync_api import sync_playwright, expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.mithi_assets import available
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet

SAMPLES={"hi":"नमस्ते।","en":"Hello.","bn":"নমস্কার।","gu":"નમસ્તે.","kn":"ನಮಸ್ಕಾರ.","ml":"നന്ദി.","mr":"नमस्कार.","or":"ନମସ୍କାର।","pa":"ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ।","ta":"நன்றி.","te":"నమస్కారం."}
def main():
    assert available(),"Prepare the pack first"
    with TemporaryDirectory() as d,sync_playwright() as pw:
        srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        srv.accounts=Accounts(Path(d),lambda path:Chat(path,MockAdapter()));srv.local_personal_keys=False
        origin=srv.accounts.origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(executable_path=os.environ.get('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
        try:
            ctx=browser.new_context(service_workers='block',viewport={"width":390 if os.environ.get("MITHI_MOBILE") else 1363,"height":844},has_touch=bool(os.environ.get("MITHI_MOBILE")));urls=[];errors=[]
            ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else (errors.append('external network attempt'),r.abort())[-1])
            ctx.on("request",lambda r:urls.append((r.method,r.url.removeprefix(origin))))
            assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={"name":"Voice QA","email":"voice@example.test","password":token_urlsafe(18)}).ok
            page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.goto(origin)
            expect(page.locator('#message')).to_be_enabled()
            # Open the existing picker and save by clicking its real controls.
            page.evaluate("chooseVoice('voice')");dlg=page.get_by_role('dialog');dlg.get_by_role('button',name='Mithi Tiny · Satvik (on-device)').click();dlg.get_by_role('button',name='Done').click()
            observed(page,"prefs.voice==='mithi:satvik'")
            page.evaluate("chooseVoice('dotVoice')");dlg.get_by_role('button',name='Mithi Tiny · Charvi (on-device)').click();dlg.get_by_role('button',name='Done').click()
            observed(page,"prefs.dotVoice==='mithi:charvi'")
            assert not [path for _,path in urls if path.startswith('/mithi/')], 'No model downloads before playback'
            # Add actual assistant action for a synthetic sentence, inspect generated audio without playing through any real speaker.
            page.evaluate("""()=>{window.qaAudio=[];const prev=URL.createObjectURL.bind(URL);URL.createObjectURL=(b)=>{if(b?.type==='audio/wav')b.arrayBuffer().then(buf=>{let peak=0;for(const x of new Int16Array(buf,44))peak=Math.max(peak,Math.abs(x));qaAudio.push([buf.byteLength,peak]);});return prev(b);};let row=document.createElement('div');row.id='mithi-qa';document.body.append(row);window.assistantActions(row,'நன்றி.',-1);}""")
            btn=page.locator('#mithi-qa button[aria-label="Read aloud"]');btn.click();page.locator('#mithi-qa button[aria-label="Stop reading"]').click()
            expect(btn).to_be_visible();page.wait_for_timeout(350);assert not page.evaluate('qaAudio.length'),"Cancelled cold start played"
            btn.click();observed(page,"qaAudio.length===1",90)
            expect(btn).to_be_visible(timeout=20000);assert all(x>0 for x in page.evaluate('qaAudio[0]'))
            print("Picker: both saved. No preload. Real user Read aloud, Stop during cold start, re-try non-silent playback PASS",flush=True)
            # Exercise both voice IDs in all locales through existing speech route, using actual model, audio element and WAV sample check.
            for lang,text in (SAMPLES.items() if not os.environ.get("MITHI_FLOW_ONLY") else []):
                for voice in ['satvik','charvi']:
                    before=page.evaluate('qaAudio.length')
                    out=page.evaluate("""async ([lang,text,v])=>{prefs.voice='mithi:'+v;prefs.dotVoice='mithi:'+v;prefs.speechLanguage=lang;return await speakCallSentence(text,null,new AbortController().signal,()=>{});}""",[lang,text,voice])
                    assert out=='',(lang,voice,out);size,peak=page.evaluate('qaAudio.at(-1)')
                    assert page.evaluate('qaAudio.length')==before+1 and peak>0 and size>44,(lang,voice,size,peak)
                    print(lang,voice,size,peak,flush=True)
            # A retained decoder is not authorization. Signed-in playback must
            # fail closed without the current session check, even when warm.
            ctx.set_offline(True)
            before=page.evaluate('qaAudio.length')
            offline=page.evaluate("async()=>{prefs.voice='mithi:satvik';prefs.dotVoice='mithi:satvik';prefs.speechLanguage='ta';return await speakCallSentence('நன்றி.',null,new AbortController().signal,()=>{});}")
            assert "could not be confirmed" in offline and page.evaluate('qaAudio.length')==before
            ctx.set_offline(False);print("Warm signed-in playback fails closed without authorization PASS",flush=True)
            # Shared TOD: real device reply for the current verified turn, synthetic authenticated status only.
            # No provider invocation, microphone, or audio leaves the device.
            requests=[]
            def status(route):
                assert route.request.method=="POST" and not route.request.post_data
                requests.append(1);return route.fulfill(json={"available":True,"transcription":True,"reviewedText":True})
            ctx.route("**/api/shared-free-voice/status",status)
            before=page.evaluate('qaAudio.length')
            result=page.evaluate("""async()=>{
                const saved=activeCall,controller=new AbortController(),rid='qa',voice=prefs.dotVoice;
                prefs.dotVoice='mithi:charvi';prefs.speechLanguage='ta';
                const call={id:'synthetic',mode:'dot',threadId:'dot',owner:window.account.storageKey,context:workspaceSessionContext,
                    generation:assistantGeneration,sharedTOD:'fixture',sharedDeadline:performance.now()+65000,sharedReplyVoice:'device',
                    connected:true,background:true,muted:false,work:{rid,abort:controller}};
                activeCall=call;
                try {
                    let played=0;
                    const notice=await sharedTODPlayback(call,'நன்றி.',rid,controller.signal,()=>played++);
                    call.muted=true;
                    const afterMute=await sharedTODPlayback(call,'நன்றி.',rid,controller.signal,()=>played++);
                    return {notice,afterMute,played};
                } finally {controller.abort();activeCall=saved;prefs.dotVoice=voice;}
            }""")
            assert result=={'notice':'','afterMute':'','played':1} and len(requests)>=2,(result,len(requests))
            assert page.evaluate('qaAudio.length')==before+1
            print("TOD device reply: live local Mithi audio, current-session checks before playback; mute prevents subsequent audio PASS",flush=True)
            # Unsupported language fails closed; no tts requests while local voice selected.
            assert "does not support" in page.evaluate("async()=>{prefs.speechLanguage='ja';return await speakCallSentence('日本語',null,new AbortController().signal,()=>{});}")
            assert not [x for x in urls if x[1].startswith(('/api/tts','/v1/audio'))]
            assert not errors,errors
        finally:browser.close();srv.shutdown();srv.server_close()
if __name__=='__main__':main()
