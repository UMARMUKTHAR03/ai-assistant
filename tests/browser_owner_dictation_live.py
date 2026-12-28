"""Verified owner composer dictation UI with synthetic PCM/provider responses only."""
import os,secrets,io,wave
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs,TEST_TRANSCRIPT
from tests.browser_workspace_entry import Quiet
from tests.browser_dictation_live import MEDIA
from tests.browser_assistant_controls import ready
PREFIX="/api/shared-free-voice/"

def exercise(browser,server,origin,width,height):
    ctx=browser.new_context(viewport={"width":width,"height":height},service_workers="block")
    ctx.add_init_script(MEDIA)
    calls=[];errors=[];blocked=[];allowed=[True];consent=[False];count=[0];failure=[False];replacement=[False];stale=[]
    def route(r):
        req=r.request;url=req.url
        if not url.startswith(origin+"/"):blocked.append(url);return r.abort()
        path=url.removeprefix(origin)
        if path.startswith(PREFIX):
            headers=req.headers;op=path.removeprefix(PREFIX)
            assert req.method=="POST" and headers.get("x-oxygen-workspace-context") and "x-oxygen-provider" not in headers
            if op=="status":
                assert not req.post_data_buffer
                calls.append(("status",None))
                if replacement[0]:stale.append(True);return r.continue_() # genuine stale cookie gate
                return r.fulfill(status=200 if allowed[0] else 403,json={"available":True,"transcription":True,"reviewedText":True,"ttsLanguages":["en","ar"]})
            if op=="cancel":
                assert len(headers["x-shared-voice-request"])==32 and not req.post_data_buffer
                calls.append(("cancel",None));return r.fulfill(json={"stopped":True})
            assert op=="transcribe" and headers.get("x-shared-voice-consent")=="1" and headers.get("x-speech-language")=="ta"
            assert len(headers["x-shared-voice-request"])==32
            with wave.open(io.BytesIO(req.post_data_buffer),"rb") as f:
                assert (f.getnchannels(),f.getsampwidth(),f.getframerate())==(1,2,16000)
                frames=f.getnframes();assert 4800<=frames<=960000
            calls.append(("transcribe",frames));count[0]+=1
            if failure[0] and count[0]%2==0:return r.fulfill(status=429,json={"error":"capacity"})
            return r.fulfill(json={"outcome":"transcript","text":"தமிழ் நேரடி வரைவு" if count[0]%2 else "தமிழ் இறுதி உரை","model":"whisper-large-v3"})
        if replacement[0] and path=="/api/session" and req.method=="GET":return r.fulfill(json={"ok":True})
        if path in ("/api/transcribe","/api/transcribe/preview") and req.method=="POST":calls.append(("local",None))
        return r.continue_()
    ctx.route("**/*",route)
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Owner dictation fixture","email":secrets.token_hex(7)+"@example.test","password":secrets.token_urlsafe(20)}).ok
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:d.accept() if consent[0] else d.dismiss())
    p.goto(origin,wait_until="domcontentloaded");ready(p,"window.account && !input.disabled && micConfig?.ready")
    p.evaluate("window.prefs.speechLanguage='ta-IN';micConfig={...micConfig,sharedSpeechPilotConfigured:true};syncDictationUI()")
    field=p.locator("#message");mic=p.locator("#mic");wave_node=p.locator("#dictation-wave");stop=p.locator("#dictation-confirm")
    def start():
        mic.click();ready(p,"capture?.phase==='recording'")
    def speak():
        p.evaluate("capture.lastPreviewAt=performance.now()-4000;fx.samples(fx.rate*3,.2)")
    # Declining external voice chooses server-local only, no owner speech call.
    field.fill("Typed");start();assert not p.evaluate("capture.ownerShared")
    assert calls==[("status",None)]
    p.locator("#dictation-cancel").click();expect(field).to_have_value("Typed")
    allowed[0]=False;start();assert not p.evaluate("capture.ownerShared");p.locator("#dictation-cancel").click()
    allowed[0]=True;consent[0]=True
    start();assert p.evaluate("capture.ownerShared && capture.liveEnabled")
    expect(wave_node).to_have_attribute("aria-pressed","true")
    expect(field).to_be_visible();speak();expect(field).to_have_value("Typed தமிழ் நேரடி வரைவு")
    p.evaluate("capture.lastPreviewAt=performance.now()-5000;fx.samples(fx.rate*5,.3)")
    assert [x for x in calls if x[0]=="transcribe"]==[("transcribe",48000)]
    stop.click();expect(field).to_have_value("Typed தமிழ் இறுதி உரை")
    assert [x for x in calls if x[0]=="transcribe"]==[("transcribe",48000),("transcribe",128000)]
    assert not p.evaluate("visibleMessages.length") and p.evaluate("fx.streams.at(-1).stopped")
    # The same owner-gated path works in TOD's composer without public scope
    # expansion or automatically invoking the TOD conversational call.
    if width<500:p.locator("#sidebar-toggle").click()
    p.locator("#dot-mode-btn").click();ready(p,"activeThreadId==='dot'")
    field.fill("Keep draft");failure[0]=True;start();assert p.evaluate("capture.ownerShared")
    speak();expect(field).to_have_value("Keep draft தமிழ் நேரடி வரைவு")
    stop.click();dlg=p.get_by_role("dialog",name="Review dictation")
    expect(dlg).to_be_visible();expect(dlg).to_contain_text("only the earlier recognized live draft")
    expect(dlg.get_by_role("textbox",name="Transcribed text")).to_have_value("தமிழ் நேரடி வரைவு")
    expect(field).to_have_value("Keep draft");dlg.get_by_role("button",name="Keep current draft").click()
    failure[0]=False
    if width>=500:
        # A 60s sample cap releases the microphone, not an auto-upload.
        field.fill("Sample cap");before=len([x for x in calls if x[0]=="transcribe"])
        start();p.evaluate("fx.samples(fx.rate*60,.2)")
        ready(p,"capture?.phase==='held'");expect(wave_node).to_be_hidden()
        assert p.evaluate("fx.streams.at(-1).stopped") and len([x for x in calls if x[0]=="transcribe"])==before
        stop.click();ready(p,"capture===null")
        assert [x for x in calls if x[0]=="transcribe"][-1]==("transcribe",960000)
        # A stalled input wall deadline releases capture without final audio.
        p.evaluate("""()=>{const old=setTimeout;window.fxWallMode=true;setTimeout=(f,ms,...args)=>{
          if(window.fxWallMode&&ms===60000){window.fxWall=f;return old(()=>{},600000);}return old(f,ms,...args);};}""")
        field.fill("Wall cap");before=len([x for x in calls if x[0]=="transcribe"])
        start();p.evaluate("window.fxWallMode=false;window.fxWall()")
        ready(p,"capture===null");assert p.evaluate("fx.streams.at(-1).stopped")
        assert len([x for x in calls if x[0]=="transcribe"])==before
        # A permission/worklet setup that never resolves is also bounded;
        # acquired late tracks must be released, without an audio upload.
        p.evaluate("""()=>{window.fxWallMode=true;const original=navigator.mediaDevices.getUserMedia;
          window.fxOriginalMic=original;Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:()=>new Promise(r=>window.fxGrant=r)});}""")
        mic.click();ready(p,"capture?.phase==='starting'&&window.fxGrant")
        p.evaluate("""()=>{window.fxWallMode=false;window.fxWall();const t={stopped:false,stop(){this.stopped=true},addEventListener(){}};
          window.fxLateTrack=t;window.fxGrant({getTracks:()=>[t],getAudioTracks:()=>[t]});}""")
        ready(p,"capture===null && window.fxLateTrack.stopped")
        assert len([x for x in calls if x[0]=="transcribe"])==before
        p.evaluate("Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:window.fxOriginalMic})")
        count[0]=0
    # Stop while a live result is in flight must release capture immediately,
    # wait for the same bounded result, then run only one final.
    field.fill("Wait safely");p.evaluate("""()=>{const old=workspaceFetch;window.fxHold=true;
      workspaceFetch=(path,opts={})=>{if(path==='/api/shared-free-voice/transcribe'&&window.fxHold){window.fxHold=false;
      return new Promise(resolve=>{window.fxResolve=()=>resolve(new Response(JSON.stringify({outcome:'transcript',text:'first partial',model:'whisper-large-v3'}),{headers:{'Content-Type':'application/json'}}));});}return old(path,opts);};}""")
    start();speak();ready(p,"window.fxResolve");stop.click();ready(p,"capture?.phase==='transcribing'")
    assert p.evaluate("fx.streams.at(-1).stopped")
    p.evaluate("window.fxResolve()")
    ready(p,"capture===null");assert not p.evaluate("visibleMessages.length")
    # An actual replacement cookie before the held successful result is
    # released cannot publish the old account's audio text into the composer.
    field.fill("Original")
    if width<500:
        # A prior preview is genuine; the final quota error itself carries no
        # text. The old partial cannot be re-exposed after a cookie turnover.
        start();speak();ready(p,"Boolean(capture?.ownerPartial)")
        p.evaluate("""()=>{const old=workspaceFetch;window.fxHoldFinal=true;
          workspaceFetch=(path,opts={})=>{if(path==='/api/shared-free-voice/transcribe'&&window.fxHoldFinal){window.fxHoldFinal=false;
          return new Promise(resolve=>{window.fxResolve=()=>resolve(new Response(JSON.stringify({error:'capacity'}),{status:429,headers:{'Content-Type':'application/json'}}));});}return old(path,opts);};}""")
        stop.click();ready(p,"window.fxHoldFinal===false")
    else:
        p.evaluate("window.fxHold=true");start();speak();ready(p,"window.fxHold===false")
    replacement[0]=True
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement disposable fixture","email":secrets.token_hex(7)+"@example.test","password":secrets.token_urlsafe(20)}).ok
    p.evaluate("window.fxResolve()")
    expect(p.locator("#workspace-session-recovery")).to_be_visible()
    expect(p.get_by_role("dialog",name="Review dictation")).to_have_count(0)
    assert stale and "first partial" not in field.input_value()
    assert not blocked and not errors,(blocked,errors)
    assert not any(x[0]=="local" for x in calls)
    ctx.close();print(f"PASS {width}x{height}: owner status+consent, Tamil preview and authoritative final, TOD composer, quota partial review, Stop waits bounded preview and stale cookie denied; synthetic only",flush=True)

def local_replacement(browser,origin):
    ctx=browser.new_context(viewport={"width":1363,"height":936},service_workers="block")
    ctx.add_init_script(MEDIA);replacing=[False];release=[False];checked=[]
    def route(r):
        if not r.request.url.startswith(origin+"/"):return r.abort()
        path=r.request.url.removeprefix(origin)
        if replacing[0] and path=="/api/session":
            if not release[0]:return r.fulfill(json={"ok":True})
            checked.append(True)
        return r.continue_()
    ctx.route("**/*",route)
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Local fixture","email":secrets.token_hex(7)+"@example.test","password":secrets.token_urlsafe(20)}).ok
    p=ctx.new_page();p.goto(origin,wait_until="domcontentloaded");ready(p,"window.account && !input.disabled && micConfig?.ready")
    field=p.locator("#message");field.fill("Original local")
    p.evaluate("""()=>{const f=document.querySelector('#message'),desc=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value');
      window.fxPublished=false;Object.defineProperty(f,'value',{get(){return desc.get.call(this)},set(v){if(String(v).includes('stale local words'))window.fxPublished=true;desc.set.call(this,v);}});
      const old=request;request=(path,opts={})=>{if(path==='/api/transcribe/preview')return new Promise(resolve=>{window.fxLocal=()=>resolve({outcome:'transcript',text:'stale local words'});});return old(path,opts);};}""")
    p.locator("#mic").click();ready(p,"capture?.phase==='recording'&&capture.liveEnabled")
    p.evaluate("capture.lastPreviewAt=performance.now()-5000;fx.samples(fx.rate,.2)")
    ready(p,"window.fxLocal")
    replacing[0]=True
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement local fixture","email":secrets.token_hex(7)+"@example.test","password":secrets.token_urlsafe(20)}).ok
    release[0]=True;p.evaluate("window.fxLocal()")
    expect(p.locator("#workspace-session-recovery")).to_be_visible()
    assert checked and p.evaluate("!fxPublished") and "stale local words" not in field.input_value()
    ctx.close();print("PASS signed-in local live default: silent cookie replacement suppresses prior preview publication",flush=True)

if __name__=="__main__":
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start();origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in ((1363,936),(390,844)):exercise(browser,server,origin,w,h)
            local_replacement(browser,origin)
            browser.close()
        finally:server.shutdown();server.server_close()
