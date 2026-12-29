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
        if url in (YOUTUBE,GITHUB,"https://www.google.com/","https://www.youtube.com/results?search_query=blue+moon","https://www.google.com/search?q=weather") and req.is_navigation_request():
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
            # Fixed typed public navigation is independent of provider readiness;
            # a microphone action must not capture under unresolved provider status.
            page.locator("#sky-open").click()
            expect(page.locator("#skydive")).to_have_class("mini")
            page.locator("#sky-mic").click()
            expect(page.locator("#skydive .sky-result")).to_contain_text("Wait for the current conversation and model connection")
            assert page.evaluate("!window.skydiveMicActive() && !workspaceStatusResolved")
            before=len(events)
            page.locator("#skydive .sky-end").click()
            assert len(events)==before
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
    def record():
        field.fill("")
        mic.click()
        expect(sky).to_have_attribute("data-mic-state","recording")
        page.evaluate("fx.samples(new Float32Array(16000).fill(.12))")
    open_sky()
    stop=sky.get_by_role("button",name="Stop and hide composer",exact=True)
    expect(stop).to_have_text("End")
    expect(sky.locator(".sky-quick-tools button")).to_have_count(1)
    assert len(context.pages)==1 and not outside
    # Programmatic submissions still require an explicit trusted click.
    field.fill("Open YouTube")
    page.evaluate("document.querySelector('#skydive form').requestSubmit()")
    expect(result).to_contain_text("Review action")
    expect(result.get_by_role("link")).to_have_count(1)
    result.get_by_role("link").evaluate("a=>a.click()")
    assert not outside
    result.get_by_role("button",name="Cancel action").click()
    expect(result).to_contain_text("Action canceled")
    # The user's Send is already a trusted explicit fixed-homepage request.
    with context.expect_page() as approved:
        typed("Open YouTube")
    youtube=approved.value;youtube.wait_for_url(YOUTUBE)
    assert outside==[YOUTUBE] and youtube.evaluate("window.opener===null")
    page.bring_to_front()
    expect(field).to_have_value("")
    expect(result).to_be_empty()
    typed("search there for blue moon")
    expect(result.get_by_role("link")).to_have_attribute("href","https://www.youtube.com/results?search_query=blue+moon")
    assert outside==[YOUTUBE] and len(context.pages)==2
    typed("அதில் மேகம் தேடுங்க")
    expect(result).to_contain_text("Search YouTube for")
    typed("switch tab")
    expect(result).to_contain_text("Focus your Sky Dive browser tab")
    typed("search there for blue moon")
    with context.expect_page() as searched:
        result.get_by_role("link").click()
    search=searched.value;search.wait_for_url("https://www.youtube.com/results?search_query=blue+moon")
    assert search.evaluate("window.opener===null") and outside==[YOUTUBE,search.url]
    page.bring_to_front()
    expect(result).to_be_empty()
    # Browser isolation leaves the previous external page untouched; the one
    # reviewed query opens a new scoped tab, not a hidden preparatory tab.
    assert youtube.url==YOUTUBE
    for refusal in ('Do not open Google','"Open GitHub"','Open Google then open GitHub'):
        typed(refusal);expect(result).to_contain_text("No action taken")
    assert len(outside)==2
    with context.expect_page() as approved:
        typed("Open Google")
    google=approved.value;google.wait_for_url("https://www.google.com/")
    page.bring_to_front()
    expect(field).to_have_value("")
    typed("search there for weather")
    expect(result.get_by_role("link")).to_have_attribute("href","https://www.google.com/search?q=weather")
    # Cancellation never transmits keywords and End leaves existing user tabs.
    result.get_by_role("button",name="Cancel action").click()
    stop.click()
    assert not google.is_closed() and len(outside)==3
    for t in [youtube,search,google]:t.close()
    page.locator("#sky-open").click()
    typed("search there for something");expect(result).to_contain_text("Name the site to search first")
    field.fill("")
    allow[0]=False;mic.click()
    assert not events and page.evaluate("fx.micStarts")==0
    allow[0]=True;spoken[0]="Do not open YouTube"
    record();page.evaluate("fx.samples(new Float32Array(24000))");mic.click()
    expect(field).to_have_value("Do not open YouTube")
    assert len(outside)==3 and events.count("speech")==1
    quota[0]=True
    record();mic.click();expect(result).to_contain_text("Shared speech limit reached")
    quota[0]=False;spoken[0]="Open YouTube"
    record();mic.click()
    expect(result.get_by_role("link")).to_have_attribute("href",YOUTUBE)
    assert len(outside)==3
    with context.expect_page() as spoken_open:
        result.get_by_role("link").click()
    spoken_tab=spoken_open.value;spoken_tab.wait_for_url(YOUTUBE)
    page.bring_to_front();expect(field).to_have_value("")
    spoken[0]="search there for வானம்"
    record();mic.click()
    expect(result).to_contain_text("Search YouTube for")
    assert "search_query=" in result.get_by_role("link").get_attribute("href") and len(outside)==4
    stop.click();spoken_tab.close()
    page.locator("#sky-open").click()
    typed("write in it: hello");expect(result).to_contain_text("Choose the document first")
    typed("open notepad");result.get_by_role("button",name="Do it").click()
    expect(page.get_by_role("dialog")).to_contain_text("Windows document companion")
    page.get_by_role("dialog").evaluate("d=>d.close()")
    typed("write in it: hello");expect(result).to_contain_text("Type: hello")
    result.get_by_role("button",name="Do it").click()
    page.get_by_role("button",name="Stop & disconnect").click()
    typed("write in it: hello");expect(result).to_contain_text("Choose the document first")
    stop.click()
    page.locator("#sky-open").click()
    page.clock.install()
    with context.expect_page() as approved:
        typed("Open GitHub")
    tab=approved.value;tab.wait_for_url(GITHUB);page.bring_to_front()
    expect(field).to_have_value("")
    page.clock.fast_forward(180100)
    typed("search there for fixture");expect(result).to_contain_text("Name the site to search first")
    assert not tab.is_closed();tab.close()
    # Browser popup-block does not launch a hidden request or fake success.
    page.evaluate("window.open=()=>null")
    typed("Open GitHub")
    expect(result).to_contain_text("Browser blocked the tab")
    expect(result.get_by_role("link")).to_have_attribute("href",GITHUB)
    assert len(outside)==5 and page.url.startswith(origin)
    page.clock.resume()
    open_sky(personal=True)
    record();mic.click()
    expect(field).to_have_value("Open YouTube")
    expect(result).to_contain_text("Review action")
    assert events.count("personal-speech")==1 and events.count("speech")==4 and "wrong-local" not in events and not errors,errors
    context.close()

def mobile(browser,origin):
    ctx=browser.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,service_workers="block")
    visited=[];errors=[]
    def route(r):
        if r.request.url.startswith(origin+"/") or r.request.url.startswith("blob:"):return r.continue_()
        if r.request.is_navigation_request() and r.request.url in (YOUTUBE,"https://www.youtube.com/results?search_query=moon"):
            assert r.request.headers.get("referer") is None
            visited.append(r.request.url);return r.fulfill(content_type="text/html",body="<title>Fixture</title>")
        return r.abort()
    ctx.route("**/*",route)
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
        data={"name":"Mobile Sky","email":token_urlsafe(8)+"@example.test","password":token_urlsafe(20)}).ok
    page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(origin,wait_until="domcontentloaded")
    ready(page,"window.account&&chatReady&&micConfig?.ready&&typeof window.openSkydive==='function'")
    page.locator(".phone-tabs").get_by_role("button",name="More",exact=True).tap()
    page.locator(".phone-grid").get_by_role("button",name="Skydive",exact=True).tap()
    sky=page.locator("#skydive");field=sky.get_by_role("textbox",name="Control computer")
    end=sky.get_by_role("button",name="Stop and hide composer")
    result=sky.locator(".sky-result")
    expect(end).to_have_text("End")
    expect(sky.locator(".sky-quick-tools button")).to_have_count(1)
    assert end.bounding_box()["height"]>=44 and len(ctx.pages)==1
    field.fill("Open YouTube")
    with ctx.expect_page() as approved:
        sky.get_by_role("button",name="Send to Skydive").tap()
    tab=approved.value;tab.wait_for_url(YOUTUBE);page.bring_to_front()
    expect(field).to_have_value("");expect(result).to_be_empty()
    field.fill("Search there for moon")
    sky.get_by_role("button",name="Send to Skydive").tap()
    link=result.get_by_role("link")
    expect(link).to_have_attribute("href","https://www.youtube.com/results?search_query=moon")
    assert visited==[YOUTUBE]
    with ctx.expect_page() as approved:
        link.tap()
    search=approved.value;search.wait_for_url("https://www.youtube.com/results?search_query=moon")
    assert search.evaluate("window.opener===null") and visited==[YOUTUBE,search.url]
    page.bring_to_front();expect(result).to_be_empty()
    end.tap();expect(sky).to_be_hidden()
    assert not tab.is_closed() and not search.is_closed() and not errors,errors
    ctx.close()
    print("PASS touch 390: one End control, actual typed destination and one reviewed contextual query, browser isolation, End",flush=True)

def cancelled_reservations(browser,origin,touch=False):
    """An interrupted sign-in owns only its exact blank document, not any page a person navigates."""
    ctx=browser.new_context(viewport={"width":390 if touch else 1363,"height":844 if touch else 936},
        has_touch=touch,is_mobile=touch,service_workers="block")
    held=[];hold=[False];outside=[]
    def route(r):
        if r.request.url==origin+"/api/session" and hold[0]:held.append(r);return
        if r.request.url.startswith(origin+"/"):return r.continue_()
        if r.request.is_navigation_request() and r.request.url in (GITHUB,"https://www.google.com/"):
            outside.append(r.request.url)
            return r.fulfill(content_type="text/html",body="<title>Public fixture page</title>")
        return r.abort()
    ctx.route("**/*",route)
    def register():
        assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
            data={"name":"Reservation fixture","email":token_urlsafe(8)+"@example.test","password":token_urlsafe(20)}).ok
    register()
    page=ctx.new_page();page.goto(origin,wait_until="domcontentloaded")
    ready(page,"window.account&&chatReady&&micConfig?.ready&&typeof window.openSkydive==='function'")
    if touch:
        page.locator(".phone-tabs").get_by_role("button",name="More",exact=True).tap()
        page.locator(".phone-grid").get_by_role("button",name="Skydive",exact=True).tap()
    else:page.locator("#sky-open").click()
    sky=page.locator("#skydive");field=sky.get_by_role("textbox",name="Control computer")
    end=sky.get_by_role("button",name="Stop and hide composer")
    def submit(command):
        field.fill(command)
        if touch:sky.get_by_role("button",name="Send to Skydive").tap()
        else:field.press("Enter")
    def pending(command):
        hold[0]=True;count=len(held)
        with ctx.expect_page() as created:submit(command)
        tab=created.value;page.bring_to_front()
        for _ in range(100):
            if len(held)>count:break
            page.wait_for_timeout(20)
        assert len(held)>count and tab.url=="about:blank"
        return tab
    orphan=pending("Open YouTube")
    field.fill("changed draft")
    for _ in range(50):
        if orphan.is_closed():break
        page.wait_for_timeout(20)
    assert orphan.is_closed() and not outside
    hold[0]=False
    with ctx.expect_page() as approved:submit("Open GitHub")
    tab=approved.value;tab.wait_for_url(GITHUB);page.bring_to_front();expect(field).to_have_value("")
    assert len(ctx.pages)==2 and outside==[GITHUB]
    tab2=pending("Open YouTube")
    # The user moves the blank to a different public page before cancellation.
    tab2.goto("https://www.google.com/");page.bring_to_front()
    field.fill("different draft")
    assert not tab2.is_closed() and tab2.url=="https://www.google.com/"
    hold[0]=False
    if touch:end.tap()
    else:end.click()
    expect(sky).to_be_hidden()
    assert not tab.is_closed() and not tab2.is_closed() and len(ctx.pages)==3
    # End also closes an outstanding untouched blank; no stale response can navigate.
    if touch:
        page.locator(".phone-tabs").get_by_role("button",name="More",exact=True).tap()
        page.locator(".phone-grid").get_by_role("button",name="Skydive",exact=True).tap()
    else:page.locator("#sky-open").click()
    blank=pending("Open YouTube")
    if touch:end.tap()
    else:end.click()
    expect(sky).to_be_hidden()
    for _ in range(50):
        if blank.is_closed():break
        page.wait_for_timeout(20)
    assert blank.is_closed() and outside==[GITHUB,"https://www.google.com/"]
    ctx.close()
    print("PASS "+("touch" if touch else "keyboard")+": delayed session check, edit/new/End close only exact unused blank; user's navigated pages untouched",flush=True)

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            exercise(b,origin);mobile(b,origin);cancelled_reservations(b,origin);cancelled_reservations(b,origin,True);b.close()
            print("PASS compact End only; actual trusted typed and reviewed spoken navigation, contextual Tamil/query/target switching, browser isolation, End/expiry/blocked popup, untrusted/negative/quoted commands, native draft, shared quota and personal STT; no real provider")
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
