"""Sky Dive actual launcher/record/stop: boundary-only worker and synthetic PCM; no camera/mic or external requests."""
from functools import partial
import os, secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import MEDIA,Quiet,ready,open_sky_tools
from tests.sidebar_entry import sidebar_action

def exercise(browser,origin,width):
    touch=width<600;ctx=browser.new_context(viewport={"width":width,"height":880},is_mobile=touch,has_touch=touch,service_workers="block")
    ctx.add_init_script(MEDIA)
    backend=[];external=[];errors=[];deny_session=False
    def route(r):
        u=r.request.url
        if not u.startswith(origin+"/") and not u.startswith("blob:"):external.append(u);return r.abort()
        if deny_session and u==origin+"/api/session":return r.fulfill(status=503,json={"error":"unavailable"})
        if r.request.method=="POST" and ("transcri" in u or "speech" in u or "shared-free-voice" in u):
            backend.append(u);return r.fulfill(json={"text":"Baseline route","outcome":"transcript"})
        return r.continue_()
    ctx.route("**/*",route)
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Sky fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(25)}).ok
    p=ctx.new_page();p.on("pageerror",lambda e: errors.append(str(e)))
    p.goto(origin,wait_until="domcontentloaded")
    ready(p,"window.account && !input.disabled && typeof window.openSkydive==='function' && micConfig?.ready")
    p.evaluate("""() => {
      Object.assign(fx,{language:'ta',ok:true,prepares:0,finishes:0,writes:0,fail:false,prepareHold:false,finishHold:false,started:[],text:'Open YouTube'});
      window.prefs.sttEngine='tinyasr';
      window.tinyAsrSelected=()=>window.prefs.sttEngine==='tinyasr';
      window.tinyAsrLanguage=()=>fx.language;
      window.confirm=m=>{if(m.includes('on-device speech')){fx.confirmed=(fx.confirmed||0)+1;return fx.ok;}return false;};
      window.openTinyAsrSession=async opt=>{
        fx.prepares++;fx.started.push([opt.lang,opt.mode,opt.rememberModel,fx.micStarts]);fx.signal=opt.abortSignal;
        if(!opt.isCurrent())throw Error('stale fixture');
        if(fx.prepareHold)await new Promise(r=>fx.releasePrepare=r);
        if(fx.fail)throw Error('pack unavailable');
        return {write:async pcm=>{if(!(pcm instanceof Float32Array)||!opt.isCurrent())throw Error('invalid');fx.writes++;fx.latestFrames=pcm.length;},
          finish:async()=>{fx.finishes++;if(fx.finishHold)await new Promise(r=>fx.releaseFinish=r);return fx.text;},
          cancel:()=>{fx.workerStops=(fx.workerStops||0)+1;}};
      };
      openMicrophone=async(s,current,samples)=>{if(!current())throw Error('late microphone');fx.micStarts++;fx.samples=samples;s.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};};
    }""")
    go=lambda l:l.tap() if touch else l.click()
    if touch:sidebar_action(p,"#sky-open")
    else:go(p.locator("#sky-open"))
    sky=p.locator("#skydive");mic=sky.locator("#sky-mic");msg=sky.locator(".sky-result");field=sky.get_by_role("textbox",name="Control computer",exact=True);link=msg.get_by_role("link")
    def samples(n=8000,rms=.15):p.evaluate("([n,v])=>fx.samples(new Float32Array(n).fill(v))",[n,rms])
    def start():
        go(mic);expect(sky).to_have_attribute("data-mic-state","recording")
    # No consent, no catalog/worker preparation; no device opens.
    p.evaluate("fx.ok=false");go(mic);assert p.evaluate("fx.prepares===0&&fx.micStarts===0");p.evaluate("fx.ok=true")
    # Unsupported language and failed assets are not an excuse to send a WAV to another service.
    p.evaluate("fx.language=''");go(mic);expect(msg).to_contain_text("supported language");assert p.evaluate("fx.prepares===0")
    p.evaluate("fx.language='ta';fx.fail=true");go(mic);expect(msg).to_contain_text("could not start");assert p.evaluate("fx.micStarts===0");p.evaluate("fx.fail=false")
    # Late model start cannot open mic after cancel.
    p.evaluate("fx.prepareHold=true");go(mic);expect(msg).to_contain_text("Microphone is off");ready(p,"typeof fx.releasePrepare==='function'");go(mic)
    p.evaluate("fx.prepareHold=false;fx.releasePrepare()");ready(p,"fx.signal.aborted&&!window.skydiveMicActive()");assert p.evaluate("fx.micStarts===0")
    # Explicit stop proposes but never executes the recognized command.
    initial_pages=len(ctx.pages);start();samples();go(mic);expect(field).to_have_value("Open YouTube");expect(link).to_be_visible()
    assert len(ctx.pages)==initial_pages and p.evaluate("fx.micStarts===fx.micStops && fx.screenCalls===0 && fx.latestFrames===8000")
    go(msg.get_by_role("button",name="Cancel action"));field.fill("")
    # Hard cap releases the track but DOES NOT decode until explicit Review.
    n=p.evaluate("fx.writes");start();samples(320000);expect(sky).to_have_attribute("data-mic-state","held")
    assert p.evaluate("fx.writes") == n and p.evaluate("fx.micStarts===fx.micStops");go(mic);expect(link).to_be_visible()
    assert p.evaluate("fx.latestFrames===320000");go(msg.get_by_role("button",name="Cancel action"));field.fill("")
    # Preference change before completion aborts. No live, partial or late words become an action.
    p.evaluate("fx.finishHold=true");start();samples();go(mic);ready(p,"typeof fx.releaseFinish==='function'")
    p.evaluate("fx.language='te';window.dispatchEvent(new Event('prefchange'));fx.finishHold=false;fx.releaseFinish()")
    expect(field).to_have_value("");expect(link).to_have_count(0);assert p.evaluate("fx.signal.aborted")
    p.evaluate("fx.language='ta'")
    # Changing a draft mid-capture stops acquisition.
    start();samples();field.fill("typed");expect(sky).to_have_attribute("data-mic-state","idle");expect(field).to_have_value("typed");assert p.evaluate("fx.micStarts===fx.micStops")
    # Fail before preparation if the session cannot be verified, then at final review.
    field.fill("");deny_session=True;n=p.evaluate("fx.prepares");go(mic);expect(msg).to_contain_text("session could not be confirmed");assert p.evaluate("fx.prepares")==n
    deny_session=False;start();samples();deny_session=True;go(mic);expect(msg).to_contain_text("session could not be confirmed");expect(link).to_have_count(0);expect(field).to_have_value("");deny_session=False
    # Real profile application of pause and generation reset stops the new path.
    ready(p,"typeof profile==='object'&&profile")
    p.evaluate("applyProfile({...profile,paused:true})")
    n=p.evaluate("fx.prepares");go(mic);expect(msg).to_contain_text("assistant is paused");assert p.evaluate("fx.prepares")==n
    p.evaluate("applyProfile({...profile,paused:false})")
    start();samples();p.evaluate("applyProfile({...profile,paused:true})")
    expect(sky).to_have_attribute("data-mic-state","idle");assert p.evaluate("fx.micStarts===fx.micStops&&fx.signal.aborted")
    expect(field).to_have_value("")
    p.evaluate("applyProfile({...profile,paused:false})")
    start();samples();p.evaluate("applyProfile({...profile,generation:assistantGeneration+1})")
    expect(sky).to_have_attribute("data-mic-state","idle");assert p.evaluate("fx.micStarts===fx.micStops&&fx.signal.aborted")
    expect(field).to_have_value("");expect(link).to_have_count(0)
    # A quiet diagnostic does not propose actions, even if worker returns an apparent command.
    start();samples(8000,.005);go(mic);expect(msg).to_contain_text("diagnostic draft only");expect(link).to_have_count(0);field.fill("")
    # Explicitly return to configured speech. Its own backend receives the fixture.
    assert not backend and not external and not errors,(backend,external,errors)
    n=p.evaluate("fx.prepares");p.evaluate("window.prefs.sttEngine='configured';window.dispatchEvent(new Event('prefchange'));")
    start();samples();go(mic);expect(field).to_have_value("Baseline route");assert len(backend)==1 and p.evaluate("fx.prepares")==n
    assert not external and not errors,(external,errors)
    print(f"PASS Sky Dive {width}px: consent before preparation, missing asset/language fail closed, pending cancel, Stop and held 20s review, account/edits/pref cancellation, no action or upload, configured route preserved.",flush=True);ctx.close()

def stale_cookie(browser,origin,during_setup):
    # Genuine HttpOnly-cookie replacement in the same context, not a JS account spoof.
    ctx=browser.new_context(viewport={"width":1363,"height":880},service_workers="block")
    ctx.add_init_script(MEDIA)
    posts=[]
    def route(r):
        if r.request.method=="POST" and ("transcri" in r.request.url or "/api/browser" in r.request.url):
            posts.append(r.request.url);return r.abort()
        if not r.request.url.startswith((origin+"/","blob:")):return r.abort()
        return r.continue_()
    ctx.route("**/*",route)
    def register():
        assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
            data={"name":"Cookie fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(25)}).ok
    register()
    p=ctx.new_page();p.goto(origin,wait_until="domcontentloaded")
    ready(p,"window.account&& !input.disabled && typeof window.openSkydive==='function' &&micConfig?.ready")
    p.evaluate("""()=>{fx.old=window.account;fx.prepares=fx.micRequests=0;
        window.prefs.sttEngine='tinyasr';window.prefs.tinyAsrLanguage='ta';
        window.confirm=m=>m.includes('on-device speech');
        window.openTinyAsrSession=async opt=>{fx.prepares++;fx.signal=opt.abortSignal;
            await new Promise(r=>fx.readyModel=r);return {cancel(){fx.canceled=true}};};
        openMicrophone=async()=>{fx.micRequests++;throw Error('stale account cannot acquire mic');};}""")
    p.locator("#sky-open").click();mic=p.locator("#sky-mic")
    if during_setup:
        mic.click();ready(p,"typeof fx.readyModel==='function'")
        register();assert p.evaluate("fx.old===window.account&&!workspaceSessionBlocked")
        p.evaluate("fx.readyModel()")
    else:
        register();assert p.evaluate("fx.old===window.account&&!workspaceSessionBlocked")
        mic.click()
    ready(p,"workspaceSessionBlocked||(!window.skydiveMicActive()&&!document.querySelector('#skydive').hidden)")
    assert p.evaluate("fx.micRequests===0&&fx.prepares==="+("1" if during_setup else "0")) and not posts
    assert p.locator("#skydive .sky-result a").count()==0
    print(f"PASS real replaced-cookie denial {'after' if during_setup else 'before'} TinyASR setup; no microphone requested",flush=True)
    ctx.close()

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w in (1363,390):exercise(b,f"http://127.0.0.1:{server.server_port}",w)
            stale_cookie(b,f"http://127.0.0.1:{server.server_port}",False)
            stale_cookie(b,f"http://127.0.0.1:{server.server_port}",True)
            b.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
