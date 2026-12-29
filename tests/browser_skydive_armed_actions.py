"""Actual browser navigation against mock public documents, PCM and provider transport.
No requests reach an external site or AI provider.
"""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from secrets import token_urlsafe
import os
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import MEDIA, Quiet, ready, reveal_sky_tools

PREFIX="/api/shared-free-voice/"
YOUTUBE="https://www.youtube.com/"
GITHUB="https://github.com/"

def exercise(browser,origin):
    context=browser.new_context(viewport={"width":1363,"height":936},service_workers="block")
    events=[];outside=[];spoken=["Open YouTube"];quota=[False];allow=[True]
    def route(r):
        url=r.request.url; req=r.request
        if url==origin+PREFIX+"status":
            assert req.method=="POST" and not req.post_data_buffer and req.headers["x-oxygen-workspace-context"]
            events.append("status")
            return r.fulfill(json={"available":True,"transcription":True})
        if url==origin+PREFIX+"transcribe":
            assert req.method=="POST" and req.headers["x-shared-voice-consent"]=="1"
            assert req.headers["x-oxygen-workspace-context"] and len(req.headers["x-shared-voice-request"])==32
            assert req.headers["content-type"]=="audio/wav" and len(req.post_data_buffer)>44
            events.append("speech")
            if quota[0]:return r.fulfill(status=429,json={"error":"Shared speech limited"})
            return r.fulfill(json={"outcome":"transcript","model":"whisper-large-v3","text":spoken[0]})
        if url==origin+PREFIX+"cancel":
            events.append("cancel")
            return r.fulfill(json={"stopped":False})
        if url==origin+"/api/transcribe":
            if req.headers.get("x-oxygen-audio-stt")=="stt-revision-fixture":
                assert req.headers["content-type"]=="audio/wav" and req.headers["x-oxygen-workspace-context"]
                assert req.headers.get("x-oxygen-provider")=="chat-fixture"
                events.append("personal-speech")
                return r.fulfill(json={"outcome":"transcript","text":"Open YouTube"})
            events.append("wrong-local")
            return r.fulfill(json={"outcome":"no-speech"})
        if url in (YOUTUBE,GITHUB) and req.is_navigation_request():
            outside.append(url)
            return r.fulfill(content_type="text/html",body="<title>Fixture public destination</title><h1>Fixture public destination</h1>")
        if url.startswith(origin+"/") or url.startswith("blob:"):
            return r.continue_()
        return r.abort()
    context.route("**/*",route)
    context.add_init_script(MEDIA)
    # Force startup `/api/status` to resolve *after* microphone setup on
    # the final (personal-key) page. A fixture that writes personalProvider
    # before the real boot hydration can silently lose its mock selection.
    context.add_init_script("""(()=>{
        if(location.origin!==%r || sessionStorage.getItem("qa-hold-sky-boot-status")!=="1")return;
        sessionStorage.removeItem("qa-hold-sky-boot-status");
        const original=window.fetch.bind(window);
        window.fetch=(url,opts)=>{
            const response=original(url,opts);
            if(new URL(url,location.href).pathname!=="/api/status"||window.fxSkyStatusHeld)return response;
            window.fxSkyStatusHeld=true;
            return response.then(value=>new Promise(resolve=>{
                window.fxReleaseSkyBootStatus=()=>resolve(value);
            }));
        };
    })()""" % origin)
    assert context.request.post(origin+"/auth/register",headers={"Origin":origin},data={
        "name":"Armed fixture","email":token_urlsafe(8)+"@example.test","password":token_urlsafe(20)}).ok
    page=context.new_page()
    page.on("dialog",lambda d:d.accept() if allow[0] else d.dismiss())
    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
    def open_sky(personal=False):
        if personal:
            page.evaluate("sessionStorage.setItem('qa-hold-sky-boot-status','1')")
        page.goto(origin,wait_until="domcontentloaded")
        ready(page,"window.account && workspaceSessionContext && micConfig?.ready && typeof window.openSkydive==='function'")
        if personal:
            ready(page,"typeof window.fxReleaseSkyBootStatus==='function'")
            assert not page.evaluate("chatReady"), "Fixture must exercise mic-ready before boot hydration"
            # Old test set mocked key revisions here. The real startup
            # would overwrite them when this held status completes.
            page.evaluate("window.fxReleaseSkyBootStatus()")
        ready(page,"chatReady && !input.disabled && document.readyState==='complete'")
        page.evaluate("""()=>{
          micConfig={...micConfig,sharedSpeechPilotConfigured:true};
          openMicrophone=async(session,current,samples,ended)=>{
            if(!current())throw Error("inactive fixture");
            fx.micStarts++;fx.samples=samples;
            session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
          };
        }""")
        if personal:
            page.evaluate("""()=>{
              window.personalProvider={provider:"openrouter-free-key",revision:"chat-fixture",model:"typed-fixture"};
              window.personalSpeech={stt:{provider:"groq",model:"whisper-large-v3",revision:"stt-revision-fixture"},tts:null};
            }""")
        page.locator("#sky-open").click()
        expect(page.locator("#skydive")).to_have_class("mini")
        if personal:
            assert page.evaluate("window.personalProvider?.revision==='chat-fixture' && window.personalSpeech?.stt?.revision==='stt-revision-fixture'")
    sky=page.locator("#skydive");field=sky.get_by_role("textbox",name="Control computer",exact=True)
    result=sky.locator(".sky-result"); mic=sky.locator("#sky-mic")
    def typed(cmd):
        field.fill(cmd);field.press("Enter")
    def arm():
        typed("Open YouTube")
        expect(result).to_contain_text("Review action")
        result.get_by_role("button",name="Enable direct browser actions").click()
        expect(result).to_contain_text("Direct browser actions enabled")
    def record():
        field.fill("")
        mic.click()
        expect(sky).to_have_attribute("data-mic-state","recording")
        page.evaluate("fx.samples(new Float32Array(16000).fill(.12))")
    open_sky()
    typed("Open YouTube")
    expect(result).to_contain_text("Review action")
    assert not outside
    allow[0]=False
    result.get_by_role("button",name="Enable direct browser actions").click()
    expect(result).to_contain_text("Review action")
    assert not outside
    allow[0]=True
    result.get_by_role("button",name="Enable direct browser actions").click()
    expect(result).to_contain_text("Direct browser actions enabled")
    field.fill("Open GitHub")
    page.evaluate("document.querySelector('#skydive form').requestSubmit()")
    expect(result).to_contain_text("Review action")
    assert not outside
    typed("Search YouTube for fixture")
    expect(result).to_contain_text("Review action")
    assert not outside
    typed("Open GitHub")
    page.wait_for_url(GITHUB)
    assert outside==[GITHUB]
    open_sky();arm()
    # Explicit consent denial cannot start a shared speech call.
    allow[0]=False
    field.fill("");mic.click()
    assert not events and page.evaluate("fx.micStarts")==0
    allow[0]=True
    spoken[0]="Do not open YouTube"
    record();page.evaluate("fx.samples(new Float32Array(24000))")
    expect(field).to_have_value("Do not open YouTube")
    assert outside==[GITHUB] and events.count("speech")==1
    quota[0]=True
    record();page.evaluate("fx.samples(new Float32Array(24000))")
    expect(result).to_contain_text("Shared speech limit reached")
    assert events.count("speech")==2 and "wrong-local" not in events
    quota[0]=False;spoken[0]="Open YouTube"
    record();page.evaluate("fx.samples(new Float32Array(24000))")
    page.wait_for_url(YOUTUBE)
    assert outside==[GITHUB,YOUTUBE] and events.count("speech")==3
    open_sky();arm()
    reveal_sky_tools(sky);sky.get_by_role("button",name="Stop and hide composer").click()
    page.locator("#sky-open").click()
    typed("Open YouTube");expect(result).to_contain_text("Review action")
    assert outside==[GITHUB,YOUTUBE] and not errors,errors
    page.clock.install()
    arm()
    page.clock.fast_forward(180100)
    typed("Open GitHub");expect(result).to_contain_text("Review action")
    assert outside==[GITHUB,YOUTUBE] and not errors,errors
    open_sky(personal=True)
    record();mic.click()
    expect(field).to_have_value("Open YouTube")
    expect(result).to_contain_text("Review action")
    assert events.count("personal-speech")==1 and events.count("speech")==3 and "wrong-local" not in events
    assert outside==[GITHUB,YOUTUBE] and not errors,errors
    context.close()

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            exercise(b,origin);b.close()
            print("PASS actual typed and spoken fixed navigation; explicit arming/revocation; untrusted submit blocked; shared quota fail-closed and exact personal STT; no real provider")
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
