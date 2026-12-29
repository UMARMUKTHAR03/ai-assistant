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
from tests.browser_browser_skydive_surface import fixture_image

PREFIX="/api/shared-free-voice/"
YOUTUBE="https://www.youtube.com/"
GITHUB="https://github.com/"

def exercise(browser,origin):
    context=browser.new_context(viewport={"width":1363,"height":936},service_workers="block")
    events=[];outside=[];spoken=["Open YouTube"];quota=[False];allow=[True]
    browser_actions=[];browser_state={"active":False,"control":"dot","url":"about:blank","title":"Fixture","restricted":True,"managedAvailable":True,"width":1024,"height":640}
    def route(r):
        url=r.request.url; req=r.request
        if url==origin+"/api/browser/frame.jpg":
            assert req.headers.get("x-oxygen-workspace-context")
            return r.fulfill(content_type="image/jpeg",body=fixture_image("JPEG"))
        if url==origin+"/api/browser":
            if req.method=="POST":
                data=req.post_data_json;browser_actions.append(data)
                if data["action"]=="navigate":
                    assert data=={"action":"navigate","url":"https://www.google.com/","manual":False}
                    browser_state.update(active=True,url=data["url"],title="Managed public page")
                elif data["action"]=="control":browser_state.update(control=data["control"])
                elif data["action"]=="close":browser_state.update(active=False,url="about:blank",control="dot")
            return r.fulfill(json=browser_state)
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
        if url in (YOUTUBE,GITHUB,"https://www.google.com/") and req.is_navigation_request():
            assert req.headers.get("referer") is None, "Dedicated navigation must not expose the app referrer"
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
    def on_dialog(dialog):
        assert "Allow Sky Dive" not in dialog.message, "Browser access must not use a native confirm"
        dialog.accept() if allow[0] else dialog.dismiss()
    page.on("dialog",on_dialog)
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
    def arm(prepare=True):
        # Approval grants scoped access but does not open an unwanted blank tab.
        pages_before=len(context.pages)
        sky.get_by_role("button",name="Allow browser actions",exact=True).click()
        expect(result).to_contain_text("3 minutes or 5 commands")
        assert sky.get_attribute("data-browser-armed") is None and len(context.pages)==pages_before
        result.get_by_role("button",name="Enable dedicated tab",exact=True).click()
        expect(result).to_contain_text("Browser access enabled")
        assert len(context.pages)==pages_before
        if not prepare:return None
        with context.expect_page() as confirmed:
            sky.get_by_role("button",name="Prepare voice tab",exact=True).click()
        popup=confirmed.value
        expect(result).to_contain_text("Voice tab prepared")
        assert popup.url=="about:blank"
        page.bring_to_front()
        return popup
    def record():
        field.fill("")
        mic.click()
        expect(sky).to_have_attribute("data-mic-state","recording")
        page.evaluate("fx.samples(new Float32Array(16000).fill(.12))")
    open_sky()
    stop=sky.get_by_role("button",name="Stop and hide composer",exact=True)
    expect(stop).to_be_visible();assert sky.locator(".sky-quick-tools").evaluate("el=>getComputedStyle(el).opacity")=="1"
    typed("Open YouTube")
    expect(result).to_contain_text("Review action")
    assert not outside
    result.get_by_role("button",name="Cancel action").click()
    expect(result).to_contain_text("Action canceled")
    assert not outside and len(context.pages)==1
    typed("Open YouTube")
    expect(result).to_contain_text("Review action")
    with context.expect_page() as confirmed:
        result.get_by_role("button",name="Enable direct browser actions").click()
    popup=confirmed.value
    popup.wait_for_url(YOUTUBE)
    assert outside==[YOUTUBE] and page.url.startswith(origin) and popup.evaluate("window.opener===null")
    page.bring_to_front()
    expect(result).to_contain_text("Navigation requested")
    expect(field).to_have_value("")
    # A follow-up names no site: resolve the last reviewed target; never leak
    # the typed keywords until the concrete destination is explicitly opened.
    typed("search there for blue moon")
    expect(result.get_by_role("link")).to_have_attribute("href","https://www.youtube.com/results?search_query=blue+moon")
    expect(result.get_by_role("button",name="Search in dedicated tab")).to_be_visible()
    typed("அதில் மேகம் தேடுங்க");expect(result).to_contain_text("Search YouTube for")
    typed("switch tab");expect(result).to_contain_text("Focus your dedicated Sky Dive tab")
    assert outside==[YOUTUBE]
    # Programmatic submission and non-positive/quoted commands do not navigate.
    field.fill("Open GitHub")
    page.evaluate("document.querySelector('#skydive form').requestSubmit()")
    expect(result).to_contain_text("Review action")
    for refusal in ('Do not open Google','"Open GitHub"','Open Google then open GitHub'):
        typed(refusal)
        expect(result).to_contain_text("No action taken")
    typed("Search YouTube for fixture")
    expect(result).to_contain_text("Review action")
    assert outside==[YOUTUBE]
    typed("Open GitHub")
    # Browser isolation may prohibit re-navigation after the opener is severed.
    # Never loosen opener security to force reuse. A reviewed new tab remains available.
    expect(result).to_contain_text("The dedicated tab is unavailable. Nothing opened")
    expect(result.get_by_role("link",name="Open in your browser (new tab)")).to_have_attribute("href",GITHUB)
    assert outside==[YOUTUBE] and popup.url==YOUTUBE and page.url.startswith(origin)
    popup.close()
    with context.expect_page() as confirmed:
        result.get_by_role("button",name="Enable direct browser actions").click()
    popup=confirmed.value
    popup.wait_for_url(GITHUB)
    assert outside==[YOUTUBE,GITHUB] and page.url.startswith(origin) and len(context.pages)==2
    # Stop revokes future navigation and never closes a page the user opened.
    stop.click();assert not popup.is_closed();popup.close()
    page.locator("#sky-open").click();arm(prepare=False)
    with context.expect_page() as confirmed:
        typed("Open Google")
    popup=confirmed.value;popup.wait_for_url("https://www.google.com/")
    assert outside[-1]=="https://www.google.com/"
    page.bring_to_front()
    typed("search there for weather")
    expect(result.get_by_role("link")).to_have_attribute("href","https://www.google.com/search?q=weather")
    # Security isolation prohibits replacing this cross-origin window on Chromium.
    # No silent fallback, extra tab, or query to any backend/provider on failure.
    previous=list(outside)
    result.get_by_role("button",name="Search in dedicated tab").click()
    expect(result).to_contain_text("Could not use the dedicated tab")
    assert outside==previous and len(context.pages)==2
    expect(result.get_by_role("link")).to_have_attribute("href","https://www.google.com/search?q=weather")
    stop.click();popup.close()
    outside.pop()  # independent lazy-arm fixture; prior assertions track modal-linked sequence
    page.locator("#sky-open").click();popup=arm()
    # Explicit consent denial cannot start a shared speech call.
    allow[0]=False
    field.fill("");mic.click()
    assert not events and page.evaluate("fx.micStarts")==0
    allow[0]=True
    spoken[0]="Do not open YouTube"
    record();page.evaluate("fx.samples(new Float32Array(24000))")
    expect(field).to_have_value("Do not open YouTube")
    assert outside==[YOUTUBE,GITHUB] and events.count("speech")==1
    quota[0]=True
    record();page.evaluate("fx.samples(new Float32Array(24000))")
    expect(result).to_contain_text("Shared speech limit reached")
    assert events.count("speech")==2 and "wrong-local" not in events
    quota[0]=False;spoken[0]="Open YouTube"
    record();page.evaluate("fx.samples(new Float32Array(24000))")
    popup.wait_for_url(YOUTUBE)
    assert outside==[YOUTUBE,GITHUB,YOUTUBE] and events.count("speech")==3 and page.url.startswith(origin)
    page.bring_to_front()
    spoken[0]="search there for வானம்"
    record();mic.click()
    expect(result).to_contain_text("Search YouTube for")
    assert "search_query=" in result.get_by_role("link").get_attribute("href") and outside==[YOUTUBE,GITHUB,YOUTUBE]
    stop.click();popup.close()
    page.locator("#sky-open").click()
    typed("search there for something");expect(result).to_contain_text("Name the site to search first")
    typed("write in it: hello");expect(result).to_contain_text("Choose the document first")
    typed("open notepad");result.get_by_role("button",name="Do it").click()
    expect(page.get_by_role("dialog")).to_contain_text("Windows document companion")
    page.get_by_role("dialog").evaluate("d=>d.close()")
    typed("write in it: hello");expect(result).to_contain_text("Type: hello")
    assert not outside[-1].endswith("hello")
    result.get_by_role("button",name="Do it").click()
    page.get_by_role("button",name="Stop & disconnect").click()
    typed("write in it: hello");expect(result).to_contain_text("Choose the document first")
    stop.click()
    page.locator("#sky-open").click();popup=arm()
    stop.click();assert popup.is_closed()
    page.locator("#sky-open").click()
    typed("Open YouTube");expect(result).to_contain_text("Review action")
    assert outside==[YOUTUBE,GITHUB,YOUTUBE] and not errors,errors
    page.clock.install()
    popup=arm()
    page.clock.fast_forward(180100)
    typed("Open GitHub");expect(result).to_contain_text("Review action")
    assert popup.is_closed() and outside==[YOUTUBE,GITHUB,YOUTUBE] and not errors,errors
    # A blocked popup never claims success or replaces the app tab.
    page.evaluate("window.open=()=>null")
    result.get_by_role("button",name="Enable direct browser actions").click()
    expect(result).to_contain_text("Browser blocked the dedicated tab. Nothing opened")
    expect(result.get_by_role("link",name="Open in your browser (new tab)")).to_have_attribute("href",GITHUB)
    assert page.url.startswith(origin) and outside==[YOUTUBE,GITHUB,YOUTUBE]
    page.clock.resume()
    open_sky(personal=True)
    record();mic.click()
    expect(field).to_have_value("Open YouTube")
    expect(result).to_contain_text("Review action")
    assert events.count("personal-speech")==1 and events.count("speech")==4 and "wrong-local" not in events
    assert outside==[YOUTUBE,GITHUB,YOUTUBE] and not errors,errors
    # Actual managed-pane action is distinct from external window links. The
    # transport/viewport are synthetic but go through the real browser UI.
    typed("Open Google")
    result.get_by_role("button",name="Open in TOD browser",exact=True).click()
    expect(page.locator("#browser-pane")).to_be_visible()
    expect(page.locator("#browser-live-img")).to_be_visible()
    assert browser_actions==[{"action":"navigate","url":"https://www.google.com/","manual":False}]
    page.locator("#browser-takeover").click()
    expect(page.locator("#browser-control-label")).to_have_text("You have control")
    page.get_by_role("button",name="Stop browser session").click()
    expect(page.locator("#browser-live-img")).to_be_hidden()
    assert browser_actions[-1]=={"action":"close"}
    page.locator("#browser-close").click()
    browser_state["managedAvailable"]=False
    page.locator("#sky-open").click();typed("Open Google")
    before=list(browser_actions)
    result.get_by_role("button",name="Open in TOD browser",exact=True).click()
    expect(page.locator("#browser-direct-link")).to_be_visible()
    expect(page.locator("#browser-direct-link a")).to_have_attribute("href","https://www.google.com/")
    assert browser_actions==before and outside==[YOUTUBE,GITHUB,YOUTUBE] and not errors,errors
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
            print("PASS actual dedicated new-tab typed and spoken fixed navigation; one-click consent starts first command; app tab retained; opener isolated; Stop/expiry/blocked popup and untrusted/negative/quoted commands; shared quota and exact personal STT; no real provider")
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
