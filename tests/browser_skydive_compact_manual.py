"""Exact compact Sky Dive manual mic/typed review, desktop and touch only.
All permission, PCM, transcription and visual sources are disposable fixtures;
the browser is never allowed to access a real microphone, camera or screen.
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.sidebar_entry import sidebar_action, search_action, sidebar_more
from tests.browser_assistant_controls import MEDIA,Quiet,ready,reveal_sky_tools,open_sky_tools

def exercise(browser,origin,width,height):
    touch=width<600
    ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,
        service_workers="block",reduced_motion="reduce")
    outside=[];transcriptions=[];errors=[]
    def route(r):
        if r.request.url==origin+"/api/transcribe":
            transcriptions.append(r.request.headers)
            return r.fulfill(json={"outcome":"transcript","text":"Open YouTube"})
        if r.request.url.startswith((origin+"/","blob:")):return r.continue_()
        outside.append(r.request.url);return r.abort()
    ctx.route("**/*",route);ctx.add_init_script(MEDIA)
    account=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
        data={"name":"Manual Sky fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert account.ok
    p=ctx.new_page();p.set_default_timeout(15000);p.on("pageerror",lambda e:errors.append(str(e)))
    p.goto(origin,wait_until="domcontentloaded")
    ready(p,"window.account && !input.disabled && typeof window.openSkydive==='function' && micConfig?.ready")
    p.evaluate("""()=>{
        openMicrophone=async(session,current,samples,ended)=>new Promise(resolve=>{
          fx.grantMic=()=>{
            if(current()){fx.micStarts++;fx.samples=samples;session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};}
            else fx.lateMicStops=(fx.lateMicStops||0)+1;
            resolve();
          };
        });
    }""")
    sky=p.locator("#skydive");mic=sky.locator("#sky-mic");result=sky.locator(".sky-result")
    field=sky.get_by_role("textbox",name="Control computer",exact=True)
    hide=sky.get_by_role("button",name="Stop and hide composer",exact=True)
    go=lambda ctl:ctl.tap() if touch else ctl.click()
    def shot(name):
        dest=os.getenv("OXYGEN_SKYDIVE_MANUAL_PROOF")
        if dest:
            out=Path(dest);out.mkdir(exist_ok=True)
            p.screenshot(path=out/f"{width}-{name}.png",animations="disabled",caret="hide")
    def enter():
        if touch:
            sidebar_action(p,"#sky-open")
        else:go(p.locator("#sky-open"))
        expect(sky).to_have_class("mini");expect(field).to_be_visible()
        expect(sky.locator(".sky-quick-tools button")).to_have_count(1)
        expect(sky.get_by_role("button",name="Expand Skydive")).to_have_count(0)
        expect(sky.locator(".sky-body")).to_be_hidden()
        expect(mic).to_have_accessible_name("Speak one reviewed action")
        expect(sky.locator("form button[type=submit]")).to_be_hidden()
    def reachable(ctl):
        assert ctl.evaluate("""e=>{const r=e.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return hit===e||e.contains(hit);}""")
        if touch:assert ctl.bounding_box()["height"]>=44
    def samples(n,rms):p.evaluate("([n,rms])=>fx.samples(new Float32Array(n).fill(rms))",[n,rms])
    def start():
        go(mic);expect(result).to_contain_text("Waiting for microphone access")
        expect(mic).to_have_accessible_name("Cancel microphone permission")
        expect(mic).to_have_attribute("aria-pressed","false")
        expect(sky).to_have_attribute("data-mic-state","permission")
        p.evaluate("fx.grantMic()")
        expect(result).to_contain_text("Mic on.")
        expect(mic).to_have_accessible_name("Stop recording and review")
        expect(mic).to_have_attribute("aria-pressed","true")
        expect(sky).to_have_attribute("data-mic-state","recording")
        p.mouse.move(2,height-2);reachable(hide);reachable(mic)
    enter()
    p.mouse.move(2,height-2);sky.focus()
    shot("compact-idle");assert p.evaluate("fx.micStarts===0&&fx.screenCalls===0") and not transcriptions
    reveal_sky_tools(sky);shot("compact-close");reachable(hide)
    go(mic);expect(sky).to_have_attribute("data-mic-state","permission")
    expect(mic).to_have_accessible_name("Cancel microphone permission")
    expect(mic).to_have_attribute("aria-pressed","false")
    shot("compact-permission-pending")
    go(mic);expect(result).to_contain_text("setup canceled")
    p.evaluate("fx.grantMic()");ready(p,"fx.lateMicStops===1&&!window.skydiveMicActive()")
    assert not transcriptions
    # Text instruction requires its own explicit review and executes nothing.
    # Non-user submission only proposes a review; a trusted Send itself tries
    # the exact public address, with no preparatory grant control or blank tab.
    field.fill("Open YouTube");p.evaluate("document.querySelector('#skydive form').requestSubmit()")
    expect(result).to_contain_text("Review action")
    expect(result.get_by_role("link")).to_have_attribute("rel","noopener noreferrer")
    go(result.get_by_role("button",name="Cancel action"));field.fill("")
    before_pages=len(ctx.pages)
    expect(hide).to_have_text("")
    expect(hide.locator("svg use")).to_have_attribute("href","#icon-close")
    expect(sky.get_by_role("button",name="Allow browser actions")).to_have_count(0)
    p.evaluate("window.fixtureOpen=window.open;window.open=()=>null")
    field.fill("Open YouTube");field.press("Enter")
    expect(result).to_contain_text("Browser blocked the tab")
    expect(result.get_by_role("link")).to_have_attribute("href","https://www.youtube.com/")
    assert len(ctx.pages)==before_pages and not outside
    p.evaluate("window.open=window.fixtureOpen")
    go(hide);enter();field.fill("")
    start();shot("compact-mic-active")
    samples(8000,.12);samples(32000,0)
    # Manual compact stop, not the automatic pause path of advanced Actions.
    assert p.evaluate("window.skydiveMicActive()") and not transcriptions
    expect(field).to_have_value("")
    go(mic);expect(field).to_have_value("Open YouTube")
    expect(result.get_by_role("link")).to_be_visible()
    assert len(transcriptions)==1 and "x-workspace-dictation" not in transcriptions[-1]
    shot("compact-reviewed-instruction")
    go(result.get_by_role("button",name="Cancel action"));field.fill("")
    # Hard cap releases actual track; no implicit upload or auto pause.
    start();samples(16000,.12);samples(304000,0)
    expect(sky).to_have_attribute("data-mic-state","held")
    expect(mic).to_have_accessible_name("Review recorded instruction")
    expect(result).to_contain_text("Mic off")
    expect(mic).to_have_attribute("aria-pressed","false")
    assert len(transcriptions)==1 and p.evaluate("fx.micStarts===fx.micStops")
    shot("compact-cap-held")
    go(mic);expect(field).to_have_value("Open YouTube")
    assert len(transcriptions)==2
    go(result.get_by_role("button",name="Cancel action"));field.fill("")
    # Hidden/cancelled recording is discarded, including a held cap.
    start();samples(16000,.12);samples(304000,0)
    expect(sky).to_have_attribute("data-mic-state","held")
    go(hide);expect(sky).to_be_hidden()
    assert len(transcriptions)==2 and p.evaluate("!window.skydiveMicActive()&&fx.micStarts===fx.micStops")
    enter();expect(result).to_be_empty();expect(field).to_have_value("")
    # Visual controls remain available only through a separate explicit entry,
    # with no auto microphone/permission request.
    before=p.evaluate("fx.screenCalls")
    open_sky_tools(p);expect(sky.locator(".sky-body")).to_be_visible()
    expect(sky.get_by_role("button",name="Screen",exact=True)).to_be_visible()
    assert p.evaluate("fx.screenCalls")==before
    shot("separate-visual-tools")
    go(sky.get_by_role("button",name="Close Skydive"));expect(sky).to_be_hidden()
    enter();p.keyboard.press("Control+Space");expect(sky).to_be_hidden()
    assert not outside and not errors,(outside,errors)
    print(f"PASS {width}: compact only plus X; typed review; pending Cancel and late-grant suppression; explicit manual mic Stop; silent pause and hard-cap no send; local held review/discard; no normal live-dictation request; separate visual entry and shortcut",flush=True)
    ctx.close()

# Exercise the actual openMicrophone/AudioWorklet path, not an override of
# openMicrophone. All APIs and tracks below are synthetic and deterministic.
WALL_MEDIA = r"""
fx.pendingPermissions=[];fx.pendingWorklets=[];fx.stallWorklet=false;fx.initialPCM=true;fx.contextCloses=0;fx.nodes=0;
Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:()=>new Promise(resolve=>{
  fx.pendingPermissions.push(()=>{
    fx.micStarts++;
    const track={stopped:false,stop(){if(!this.stopped){this.stopped=true;fx.micStops++;}},addEventListener(){}};
    resolve({getTracks:()=>[track],getAudioTracks:()=>[track]});
  });
})});
window.AudioContext=class {
  constructor(){this.sampleRate=16000;this.state='suspended';this.audioWorklet={
    addModule:()=>fx.stallWorklet?new Promise(resolve=>fx.pendingWorklets.push(resolve)):Promise.resolve()
  };}
  resume(){this.state='running';return Promise.resolve();}
  close(){if(this.state!=='closed'){this.state='closed';fx.contextCloses++;}return Promise.resolve();}
  createMediaStreamSource(){return {connect:node=>node};}
};
window.AudioWorkletNode=class {
  constructor(){fx.nodes++;fx.node=this;this.port={onmessage:null,close(){this.onmessage=null;}};if(fx.initialPCM)setTimeout(()=>this.port.onmessage?.({data:new Float32Array(128)}),0);}
  connect(){return this;}
  disconnect(){}
};
"""

def exercise_deadlines_and_cookie(browser,origin,width,height):
    touch=width<600
    ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,
        service_workers="block",reduced_motion="reduce")
    outside=[];uploads=[];held_routes=[];errors=[];sessions=[];hold_response=False;session_fault=False
    def route(r):
        if r.request.url==origin+"/api/transcribe":
            uploads.append((len(r.request.post_data_buffer or b""),"x-workspace-dictation" in r.request.headers))
            if hold_response:
                held_routes.append(r);return
            return r.fulfill(json={"outcome":"transcript","text":"Open YouTube"})
        if r.request.url==origin+"/api/session" and session_fault:
            return r.fulfill(status=503,json={"error":"Synthetic sign-in probe unavailable"})
        if r.request.url.startswith((origin+"/","blob:")):return r.continue_()
        outside.append(r.request.url);return r.abort()
    def observe(response):
        if response.url==origin+"/api/session":sessions.append(response.status)
    ctx.route("**/*",route);ctx.add_init_script(MEDIA+WALL_MEDIA)
    def register():
        response=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
            data={"name":"Wall fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
        assert response.ok
    register()
    p=ctx.new_page();p.set_default_timeout(15000);p.on("pageerror",lambda e:errors.append(str(e)));p.on("response",observe)
    p.goto(origin,wait_until="domcontentloaded")
    ready(p,"window.account?.sessionContext && !input.disabled && typeof window.openSkydive==='function' && micConfig?.ready")
    # Virtual monotonic time tests real production deadline callbacks quickly.
    p.clock.install()
    sky=p.locator("#skydive");mic=sky.locator("#sky-mic");result=sky.locator(".sky-result")
    field=sky.get_by_role("textbox",name="Control computer",exact=True)
    go=lambda ctl:ctl.tap() if touch else ctl.click()
    if touch:
        sidebar_action(p,"#sky-open")
    else:go(p.locator("#sky-open"))
    expect(sky).to_have_class("mini")
    def pending():
        go(mic);expect(sky).to_have_attribute("data-mic-state","permission")
        ready(p,"fx.pendingPermissions.length===1")
    def grant():p.evaluate("fx.pendingPermissions.shift()()")
    def start():
        pending();grant();expect(sky).to_have_attribute("data-mic-state","recording")
    def sample():p.evaluate("fx.node.port.onmessage({data:new Float32Array(8000).fill(.12)})")
    def idle():
        expect(sky).not_to_have_attribute("data-mic-state","recording")
        assert p.evaluate("!window.skydiveMicActive()&&fx.micStarts===fx.micStops")
        expect(field).to_have_value("")
        expect(result.get_by_role("link")).to_have_count(0)
    def cap():
        # Keep a healthy active graph delivering small quiet callbacks until
        # the independent consent wall cap. No invented voiced samples.
        quiet=0
        for _ in range(20):
            if p.evaluate("()=>{if(!fx.node.port.onmessage)return false;fx.node.port.onmessage({data:new Float32Array(128)});return true;}"):
                quiet+=128
            p.clock.run_for(1000)
        p.clock.run_for(100)
        expect(result).to_contain_text("20-second limit reached")
        return quiet
    p.evaluate("fx.originalAccount=window.account;window.account={...window.account,sessionContext:'mismatched-fixture'}")
    go(mic);expect(result).to_contain_text("Sign in and open Skydive")
    assert p.evaluate("fx.pendingPermissions.length===0&&!window.skydiveMicActive()")
    p.evaluate("window.account=fx.originalAccount;delete fx.originalAccount")
    pending()
    p.clock.fast_forward(19000);expect(sky).to_have_attribute("data-mic-state","permission")
    p.clock.fast_forward(1100);expect(result).to_contain_text("20-second limit reached")
    assert p.evaluate("fx.contextCloses===1&&!window.skydiveMicActive()")
    # A browser grant arriving after the deadline is stopped before connecting.
    grant();ready(p,"fx.micStarts===1&&fx.micStops===1&&fx.nodes===0");idle()
    assert not uploads
    # Grant before timeout, but stall the worklet (track acquired, zero PCM).
    p.evaluate("fx.stallWorklet=true");pending();grant();ready(p,"fx.micStarts===2&&fx.pendingWorklets.length===1")
    assert p.evaluate("fx.micStops===1")
    p.clock.run_for(5100);expect(result).to_contain_text("audio setup timed out");idle();assert not uploads
    p.evaluate("fx.pendingWorklets.shift()();fx.stallWorklet=false")
    ready(p,"fx.nodes===0&&fx.contextCloses===2")
    # No PCM callback is not a ready mic. Close before the consent cap.
    p.evaluate("fx.initialPCM=false");pending();grant();ready(p,"fx.nodes===1")
    expect(sky).to_have_attribute("data-mic-state","permission")
    p.clock.run_for(5100);expect(result).to_contain_text("No audio data reached");idle();assert not uploads
    p.evaluate("fx.initialPCM=true")
    # A sub-cap amount of valid PCM is reviewable only after explicit user Stop.
    start();sample();quiet=cap();expect(sky).to_have_attribute("data-mic-state","held")
    assert not uploads and p.evaluate("fx.micStarts===fx.micStops")
    expect(field).to_have_value("")
    before=len(sessions)
    go(mic);expect(field).to_have_value("Open YouTube")
    expect(result.get_by_role("link")).to_be_visible()
    assert uploads==[(16044+quiet*2,False)] and 200 in sessions[before:],(uploads,sessions)
    go(result.get_by_role("button",name="Cancel action"));field.fill("")
    # Held audio's monotonic expiry discards it, with no implicit upload or review.
    start();sample();cap();expect(sky).to_have_attribute("data-mic-state","held")
    p.clock.fast_forward(30100);expect(result).to_contain_text("Recording discarded");idle()
    assert len(uploads)==1
    # A failed same-operation session check cannot expose a transcript/review.
    start();sample();session_fault=True
    go(mic);expect(result).to_contain_text("Workspace session could not be confirmed")
    idle();assert len(uploads)==2 and 503 in sessions
    session_fault=False
    # A real response is delayed across a silent HttpOnly cookie replacement.
    # BrowserContext.request shares browser cookies, but does not send a storage
    # signal or reload the stale document. The old JavaScript account stays put.
    start();sample();hold_response=True
    p.evaluate("fx.oldAccount=window.account")
    go(mic)
    for _ in range(100):
        if held_routes:break
        p.wait_for_timeout(20)
    assert len(held_routes)==1 and len(uploads)==3
    register()
    assert p.evaluate("window.account===fx.oldAccount&&!workspaceSessionBlocked")
    before=len(sessions)
    held_routes.pop().fulfill(json={"outcome":"transcript","text":"Open YouTube"})
    expect(p.get_by_role("heading",name="Sign in to ChatTPG again")).to_be_visible()
    expect(sky).to_be_hidden()
    # The retired workspace is inert: inspect its exact DOM value, not the
    # accessible role which (correctly) disappears with the hidden composer.
    expect(sky.locator("form input[type=text]")).to_have_value("")
    expect(result.locator("a")).to_have_count(0)
    assert 401 in sessions[before:] and len(uploads)==3 and not outside and not errors,(sessions,uploads,outside,errors)
    assert p.evaluate("workspaceSessionBlocked&&!window.skydiveMicActive()&&fx.micStarts===fx.micStops")
    print(f"PASS {width}: consent wall cap incl pending late grant, stalled worklet with acquired track, zero PCM, bounded held review/discard; same-op real session success, unavailable fail-closed and held STT across actual silent replaced HttpOnly cookie; no stale review/automatic upload",flush=True)
    ctx.close()

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height in ((1363,936),(390,844)):exercise(b,origin,width,height)
            for width,height in ((1363,936),(390,844)):exercise_deadlines_and_cookie(b,origin,width,height)
            b.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
