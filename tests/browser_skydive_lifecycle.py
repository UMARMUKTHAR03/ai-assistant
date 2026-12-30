"""Skydive card geometry, keyboard/touch entry, consent and recovery.

All accounts, media and visual-provider responses are disposable local fixtures;
no real permission prompts, device recordings, or outside traffic.
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread

from tests.sidebar_entry import sidebar_action, search_action, sidebar_more
from tests.browser_assistant_controls import reveal_sky_tools, open_sky_tools
from playwright.sync_api import expect, sync_playwright

from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TEST_TRANSCRIPT, TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import MEDIA, Quiet, ready
from tests.browser_browser_skydive_surface import fixture_image


def exercise(browser, origin, width, height):
    phone = width <= 672
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              has_touch=phone, is_mobile=phone,
                              service_workers="block", reduced_motion="reduce")
    blocked, errors, requests = [], [], []
    fail = [True]

    def route(req):
        if req.request.url == origin + "/api/skydive":
            requests.append(req.request.post_data_json)
            if fail[0]:
                return req.fulfill(status=503, json={"error": "Fixture visual request failed."})
            return req.fulfill(json={"answer": "Fixture guidance.",
                                     "points": [{"label": "Fixture marker", "x": 25, "y": 30}]})
        if req.request.url.startswith((origin + "/", "blob:")):
            return req.continue_()
        blocked.append(req.request.url)
        return req.abort()

    ctx.route("**/*", route)
    ctx.add_init_script(MEDIA.replace("const originalPlay=HTMLMediaElement.prototype.play;",
                                      "const originalPlay=window.fixtureOriginalPlay=HTMLMediaElement.prototype.play;"))
    assert ctx.request.post(origin + "/auth/register", headers={"Origin": origin},
                            data={"name": "Skydive lifecycle fixture",
                                  "email": secrets.token_hex(8) + "@example.test",
                                  "password": secrets.token_urlsafe(18)}).ok
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(origin, wait_until="domcontentloaded")
    ready(page, "window.account && !input.disabled && typeof window.openSkydive==='function' && micConfig?.ready")
    loc = page.locator
    go = (lambda control: control.tap()) if phone else (lambda control: control.click())
    sky = loc("#skydive")
    result = sky.locator(".sky-result")
    ask = sky.get_by_label("Ask Skydive")
    close = sky.get_by_role("button", name="Close Skydive")
    stop = sky.get_by_role("button", name="Stop", exact=True)
    mic = sky.locator("#sky-mic")

    hide = sky.get_by_role("button", name="Stop and hide composer")
    quick_field = sky.get_by_role("textbox",name="Control computer")

    def enter():
        if phone:
            sidebar_action(page,"#sky-open")
        else:
            go(loc("#sky-open"))
        expect(sky).to_be_visible()
        expect(sky).to_be_focused()
        expect(sky).to_have_class("mini")
        expect(sky.get_by_role("button",name="Expand Skydive")).to_have_count(0)

    def inside():
        ready(page, """(()=>{const r=document.querySelector('#skydive').getBoundingClientRect();
            return r.x>=0 && r.y>=0 && r.right<=innerWidth+.5 && r.bottom<=innerHeight+.5;})()""")

    def proof(name):
        dest = os.getenv("OXYGEN_SKYDIVE_LIFECYCLE_PROOF")
        if dest:
            path = Path(dest)
            path.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=path / f"{width}-{name}.png", animations="disabled")

    assert loc(".sidebar-account-row #sidebar-usage-btn").count()==0
    expect(loc(".sidebar-account-row >button")).to_have_count(2)
    assert loc(".sidebar-account-row #settings-open").count()==0
    if not phone:
        trigger=loc("#account-menu-trigger");trigger.focus();page.keyboard.press("Enter")
        row=loc("#account-menu-panel").get_by_role("button",name="Settings",exact=True)
        expect(row).to_be_visible();row.focus();page.keyboard.press("Enter")
        view=loc("#full-settings-view")
        expect(view).to_be_visible()
        view.locator("[data-settings-cat=storage]").click()
        expect(view.locator("#full-settings-content")).to_contain_text("Usage")
        loc("#full-settings-back").click()
    expect(loc("#sky-open")).to_have_attribute("title","Open Sky Dive")
    assert loc("#icon-skydive path[fill-rule=evenodd]").count()==1
    if not phone: proof("sidebar-launcher")
    enter()
    # The idle reference has exactly the editable field and mic (not a row
    # of decorative mock controls). The ordinary app launcher restores it.
    compact_mic = sky.locator("#sky-mic")
    expect(compact_mic).to_have_accessible_name("Speak one reviewed action")
    expect(quick_field).to_be_visible()
    expect(quick_field).to_have_attribute("placeholder","Control computer")
    expect(compact_mic).to_be_visible()
    expect(sky.locator("form button[type=submit]")).to_be_hidden()
    expect(sky.locator(".sky-body")).to_be_hidden()
    geom=sky.locator("form").bounding_box()
    assert 47<=geom["height"]<=54 and geom["width"]<=360 and abs(geom["x"]+geom["width"]/2-width/2)<2
    assert sky.locator("form").evaluate("f=>getComputedStyle(f).backgroundColor")== "rgb(61, 63, 67)"
    assert 0<=quick_field.bounding_box()["x"]<compact_mic.bounding_box()["x"]<width
    assert sky.locator(".sky-quick-tools").evaluate("e=>getComputedStyle(e).pointerEvents")== "auto"
    expect(sky.locator(".sky-quick-tools button")).to_have_count(1)
    page.keyboard.press("Tab")
    expect(quick_field).to_be_focused()
    frame=sky.locator("form")
    expect(frame).to_have_css("outline-style","solid")
    expect(frame).to_have_css("outline-width","2px")
    expect(frame).to_have_css("outline-offset","-2px")
    expect(quick_field).to_have_css("outline-style","none")
    # Focus the actual mic action via keyboard without activating capture.
    page.keyboard.press("Tab")
    expect(compact_mic).to_be_focused()
    expect(compact_mic).to_have_css("outline-style","solid")
    expect(compact_mic).to_have_css("outline-width","2px")
    expect(compact_mic).to_have_css("outline-offset","-2px")
    expect(frame).to_have_css("outline-style","none")
    sky.focus();page.mouse.move(2,height-2)
    proof("compact-control")
    quick_field.fill("Open YouTube")
    page.evaluate("document.querySelector('#skydive form').requestSubmit()")
    expect(result).to_contain_text("Review action: Open YouTube")
    expect(quick_field).to_have_value("Open YouTube")
    expect(result.get_by_role("link")).to_have_attribute("rel","noopener noreferrer")
    quick_field.fill("My editable draft")
    expect(result.get_by_role("link")).to_have_count(0)
    # Hover/focus X, stop and hide: no lingering faux strip, and no capture.
    if phone: go(quick_field)
    else: sky.locator("form").hover()
    proof("hover-controls")
    reveal_sky_tools(sky);go(hide)
    expect(sky).to_be_hidden()
    expect(loc("#sky-open")).to_have_attribute("data-composer","paused")
    assert page.evaluate("fx.micStarts===0 && fx.screenCalls===0") and not requests
    proof("hidden")
    enter()
    expect(quick_field).to_have_value("")
    expect(loc("#sky-open")).to_have_attribute("data-composer","open")
    expect(result).to_be_empty()
    open_sky_tools(page);go(close)
    expect(sky).to_be_hidden()
    assert loc("#sky-open").get_attribute("data-composer") is None
    enter()
    # Drag via the non-input margin, never hijacking editable text selection.
    title = sky.locator("form").bounding_box()
    page.mouse.move(title["x"] + 7, title["y"] + title["height"]/2)
    page.mouse.down()
    page.mouse.move(width - 2, height - 2, steps=8)
    page.mouse.up()
    inside()
    # The separate visual-tool entry is not on the dragged composer. Stop and
    # hide it before opening the real attachment-menu tool.
    reveal_sky_tools(sky);go(hide)
    open_sky_tools(page)
    expect(ask).to_be_focused()
    inside()
    proof("drag-expanded")
    # Minimize from the question with the keyboard, restoring reachable focus.
    page.keyboard.press("Control+Space")
    expect(sky).to_have_class("mini")
    expect(sky.locator(".sky-quick-tools button")).to_have_count(1)
    expect(sky).to_be_focused()
    assert page.evaluate("fx.micStarts===0 && fx.screenCalls===0")
    open_sky_tools(page)

    # A delayed permission grant must not claim microphone capture prematurely;
    # cancellation ends it without sending anything or overwriting the question.
    page.evaluate("""()=>{
        openMicrophone=async(session,current,samples,ended)=>new Promise(resolve=>{
            fx.endMic=ended;
            fx.grantMic=()=>{
                if(current()){
                    fx.micStarts++;fx.samples=samples;
                    session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
                }else fx.lateMicStops=(fx.lateMicStops||0)+1;
                resolve();
            };
        });
    }""")
    # Permission starts only at mic click, inside the pill. Stop and hide
    # cancels even a pending browser grant; restoring does not resume.
    go(sky.get_by_role("button", name="Minimize Skydive"))
    go(compact_mic)
    expect(sky).to_have_class("mini")
    expect(result).to_contain_text("Waiting for microphone access")
    expect(compact_mic).to_have_accessible_name("Cancel microphone permission")
    expect(compact_mic).to_have_attribute("aria-pressed","false")
    assert sky.locator(".sky-quick-tools").evaluate("e=>getComputedStyle(e).pointerEvents")=="auto"
    proof("compact-permission")
    go(hide)
    expect(sky).to_be_hidden()
    page.evaluate("fx.grantMic()")
    ready(page, "fx.lateMicStops===1 && fx.micStarts===0 && !window.skydiveMicActive()")
    enter()
    expect(compact_mic).to_be_visible()
    assert not requests and page.evaluate("!window.skydiveMicActive()")
    # The shared mic also works *without* opening advanced tools, and late
    # transcription after hiding cannot restore a draft or run a command.
    go(compact_mic);page.evaluate("fx.grantMic()")
    expect(result).to_contain_text("Mic on.")
    expect(compact_mic).to_have_accessible_name("Stop recording and review")
    expect(compact_mic).to_have_attribute("aria-pressed","true")
    proof("compact-mic-active")
    page.evaluate("fx.samples(new Float32Array(16000).fill(.12));fx.samples(new Float32Array(32000).fill(0))")
    assert page.evaluate("window.skydiveMicActive()") and quick_field.input_value()==""
    go(compact_mic)
    expect(quick_field).to_have_value(TEST_TRANSCRIPT, timeout=15000)
    expect(sky).to_have_class("mini")
    expect(result).to_contain_text("Check the words")
    assert page.evaluate("fx.micStarts===fx.micStops") and not requests
    quick_field.fill("")
    page.evaluate("""()=>{
        fx.originalTranscribe = transcribeRecording;
        transcribeRecording = (_session, signal) => new Promise(resolve=>{
            fx.pendingSignal=signal;fx.replyLate=()=>resolve({outcome:"transcript",text:"Open YouTube"});
        });
    }""")
    go(compact_mic);page.evaluate("fx.grantMic()")
    page.evaluate("fx.samples(new Float32Array(16000).fill(.12))")
    go(compact_mic)
    expect(result).to_contain_text("Transcribing")
    reveal_sky_tools(sky);go(hide)
    assert page.evaluate("fx.pendingSignal.aborted")
    enter()
    page.evaluate("()=>{fx.replyLate(); transcribeRecording=fx.originalTranscribe;}")
    expect(quick_field).to_have_value("")
    expect(result).to_be_empty()
    # Simulate TOD mic ownership. Permit typing without a competing capture,
    # mode change, action proposal, source picker, or call termination.
    reveal_sky_tools(sky);go(hide)
    page.evaluate("fx.beforeCallMic=fx.micStarts; activeCall={phase:'Listening'}")
    enter()
    quick_field.fill("Open YouTube");page.evaluate("document.querySelector('#skydive form').requestSubmit()")
    expect(result).to_contain_text("Draft kept")
    expect(result.get_by_role("link")).to_have_count(0)
    go(compact_mic)
    expect(result).to_contain_text("already in use")
    open_sky_tools(page)
    expect(sky).to_have_class("mini")
    expect(quick_field).to_have_value("Open YouTube")
    reveal_sky_tools(sky);go(hide)
    assert page.evaluate("activeCall.phase==='Listening' && fx.micStarts===fx.beforeCallMic && !window.skydiveMicActive()")
    page.evaluate("activeCall=null")
    enter()
    open_sky_tools(page)
    go(sky.get_by_role("button", name="Guide me"))
    ask.fill("Keep this question.")
    go(mic)
    expect(result).to_contain_text("Waiting for microphone access")
    expect(loc("#mic")).to_be_disabled()
    assert page.evaluate("window.skydiveMicActive()")
    page.evaluate("startMic()")
    assert page.evaluate("capture===null")
    go(mic)
    expect(result).to_contain_text("setup canceled")
    expect(loc("#mic")).to_be_enabled()
    page.evaluate("fx.grantMic()")
    ready(page, "fx.lateMicStops===2 && fx.micStarts===fx.micStops")
    expect(ask).to_have_value("Keep this question.")
    go(mic)
    page.evaluate("fx.grantMic()")
    expect(result).to_contain_text("Mic on.")
    expect(loc("#mic")).to_be_disabled()
    page.evaluate("fx.endMic()")
    expect(result).to_contain_text("Microphone stopped")
    expect(mic).to_have_attribute("aria-pressed", "false")
    expect(loc("#mic")).to_be_enabled()
    assert page.evaluate("fx.micStarts===fx.micStops")
    go(mic)
    page.evaluate("fx.grantMic()")
    expect(result).to_contain_text("Mic on.")
    page.evaluate("fx.samples(new Float32Array(16000).fill(.12))")
    go(mic)
    expect(ask).to_have_value("Keep this question. " + TEST_TRANSCRIPT, timeout=15000)
    expect(result).to_contain_text("Check the words and press send")
    assert not requests and page.evaluate("fx.micStarts===fx.micStops")

    # Real browser canvas MediaStream, selected locally without audio. An
    # external share-end event must stop and clearly reset the preview.
    page.evaluate("""()=>{
        Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{configurable:true,value:()=>
            Promise.reject(new DOMException('Fixture denied','NotAllowedError'))});
    }""")
    screen = sky.get_by_role("button", name="Screen", exact=True)
    go(screen)
    expect(result).to_contain_text("Sharing was canceled or blocked")
    assert not requests
    page.evaluate("""()=>{
        HTMLMediaElement.prototype.play=window.fixtureOriginalPlay;
        Object.defineProperty(window,'CaptureController',{configurable:true,value:class {
            setFocusBehavior(value){this.focusBehavior=value;fx.focusBehavior=value;}
        }});
        Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{configurable:true,value:opts=>{
            if(opts.audio!==false)throw Error('Unexpected audio capture');
            if(opts.controller?.focusBehavior!=='no-focus-change')throw Error('Screen chooser must keep the capturing tab focused');
            const canvas=document.createElement('canvas');canvas.width=640;canvas.height=360;
            const g=canvas.getContext('2d');g.fillStyle='#cde';g.fillRect(0,0,640,360);
            const stream=canvas.captureStream(5);
            fx.localTrack=stream.getVideoTracks()[0];
            return Promise.resolve(stream);
        }});
    }""")
    go(screen)
    expect(sky.locator(".sky-frame video")).to_be_visible()
    ready(page, "document.querySelector('#skydive .sky-frame video')?.videoWidth===640")
    inside()
    proof("drag-source-growth")
    # A long live preview must not scroll Stop and Close out of reach.
    # Actual pointer hit-tests and tap/click at its visible position avoid
    # Playwright auto-scrolling the hidden control and masking the regression.
    sky.evaluate("e=>e.scrollTop=e.scrollHeight")
    if (width,height)==(667,375):
        assert sky.evaluate("e=>e.scrollTop>0")
    for control in (stop, close):
        assert control.evaluate("""e=>{
            const r=e.getBoundingClientRect(), hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);
            return hit===e||e.contains(hit);
        }"""), (width,height,"hidden or obscured floating control",control.bounding_box())
        if phone:
            assert control.bounding_box()["height"]>=44
    proof("scrolled-active-controls")
    rect=stop.bounding_box()
    x,y=rect["x"]+rect["width"]/2,rect["y"]+rect["height"]/2
    if phone: page.touchscreen.tap(x,y)
    else: page.mouse.click(x,y)
    expect(result).to_contain_text("Stopped.")
    expect(sky.locator(".sky-stage")).to_be_hidden()
    assert page.evaluate("fx.localTrack.readyState==='ended'") and not requests
    # Start a new disposable preview for the original external-ending test.
    go(screen)
    expect(sky.locator(".sky-frame video")).to_be_visible()
    ready(page, "document.querySelector('#skydive .sky-frame video')?.videoWidth===640")
    page.evaluate("fx.localTrack.dispatchEvent(new Event('ended'))")
    expect(result).to_contain_text("Sharing ended")
    expect(sky.locator(".sky-stage")).to_be_hidden()
    assert page.evaluate("fx.localTrack.readyState==='ended' && fx.focusBehavior==='no-focus-change'") and not requests
    # Ordinary backgrounding must still stop the stream. Conditional focus
    # changes only the Chrome chooser, never the privacy cleanup policy.
    go(screen)
    expect(sky.locator(".sky-frame video")).to_be_visible()
    ready(page, "document.querySelector('#skydive .sky-frame video')?.videoWidth===640")
    page.evaluate("""()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});
        document.dispatchEvent(new Event('visibilitychange'));delete document.hidden;}""")
    expect(result).to_contain_text("Screen, camera and microphone are off")
    expect(sky.locator(".sky-stage")).to_be_hidden()
    assert page.evaluate("fx.localTrack.readyState==='ended'") and not requests

    # Local image preview, explicit send, failure/retry preserves user draft,
    # no additional transmission until retry, then remove all frame state.
    with page.expect_file_chooser() as chooser:
        go(sky.get_by_role("button", name="Image or video", exact=True))
    chooser.value.set_files({"name": "local-fixture.png", "mimeType": "image/png",
                             "buffer": fixture_image("PNG")})
    expect(sky.get_by_alt_text("Selected screenshot")).to_be_visible()
    inside()
    assert not requests
    ask.fill("Locate the fixture control.")
    go(sky.get_by_role("button", name="Send to Skydive"))
    expect(result).to_contain_text("Fixture visual request failed")
    expect(ask).to_have_value("Locate the fixture control.")
    assert len(requests) == 1
    fail[0] = False
    go(sky.get_by_role("button", name="Send to Skydive"))
    expect(sky.get_by_role("group", name="Frame markers")).to_be_visible()
    assert len(requests) == 2 and requests[0]["frame"] == requests[1]["frame"]
    expect(ask).to_have_value("")
    inside()
    proof("retry-marker")
    go(stop)
    expect(sky.locator(".sky-stage")).to_be_hidden()
    expect(sky.locator("canvas")).to_have_count(0)
    expect(result).to_contain_text("Stopped.")
    go(close)
    expect(sky).to_be_hidden()
    if phone:
        expect(loc("#sidebar-toggle")).to_be_focused()
    else:
        expect(loc("#sky-open")).to_be_focused()
        # Composer Plus is a distinct desktop entry and must have a reachable
        # return focus even though its menu is no longer visible.
        go(loc("#attach"))
        go(loc("#attachment-menu").get_by_role("button", name="Skydive visual tools", exact=True))
        expect(sky.locator(".sky-body")).to_be_visible()
        expect(ask).to_be_focused()
        go(close)
        expect(loc("#attach")).to_be_focused()
        go(loc("#mic"))
        ready(page, "capture?.phase==='starting'")
        page.evaluate("fx.grantMic()")
        ready(page, "capture?.phase==='recording'")
        starts = page.evaluate("fx.micStarts")
        go(loc("#sky-open"))
        expect(sky).to_have_class("mini")
        # Normal dictation deliberately hides the attachment menu. The real
        # compact launcher remains available and must refuse a second mic.
        go(mic)
        expect(result).to_contain_text("Microphone unavailable or already in use")
        assert page.evaluate("capture?.phase==='recording' && !window.skydiveMicActive()")
        assert page.evaluate("fx.micStarts") == starts
        reveal_sky_tools(sky);go(hide)
        go(loc("#dictation-cancel"))
        assert page.evaluate("!capture && fx.micStarts===fx.micStops")
    assert not blocked and not errors, (blocked, errors)
    ctx.close()
    print(f"PASS {width}x{height}: compact drag/resize, focus return, source growth, mic pending/end/review, external share end, visual retry/cleanup; synthetic media only", flush=True)


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(
            Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(tmp), lambda path: Chat(path, MockAdapter()))
        server.local_personal_keys = False
        origin = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),
                                         args=["--disable-background-networking"])
            for width, height in ((1363, 936), (390, 844), (320, 568), (667, 375)):
                exercise(browser, origin, width, height)
            browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    run()
