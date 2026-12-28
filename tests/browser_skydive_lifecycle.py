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
    compact = sky.get_by_role("button", name="Expand Skydive")
    close = sky.get_by_role("button", name="Close Skydive")
    stop = sky.get_by_role("button", name="Stop", exact=True)
    mic = sky.get_by_role("button", name="Speak to Skydive")

    def enter():
        if phone:
            go(loc(".phone-tabs").get_by_role("button", name="More", exact=True))
            go(loc(".phone-grid").get_by_role("button", name="Skydive", exact=True))
        else:
            go(loc("#sky-open"))
        expect(sky).to_be_visible()
        expect(compact).to_be_focused()
        expect(compact).to_have_attribute("aria-expanded", "false")

    def inside():
        ready(page, """(()=>{const r=document.querySelector('#skydive').getBoundingClientRect();
            return r.x>=0 && r.y>=0 && r.right<=innerWidth+.5 && r.bottom<=innerHeight+.5;})()""")

    def proof(name):
        dest = os.getenv("OXYGEN_SKYDIVE_LIFECYCLE_PROOF")
        if dest:
            path = Path(dest)
            path.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=path / f"{width}-{name}.png", animations="disabled")

    enter()
    # Opening or docking the compact card never begins capture. The separate
    # in-app dock is reversible; close really hides it and reopening is idle.
    compact_mic = sky.get_by_role("button", name="Speak one reviewed action")
    dock_button = sky.get_by_role("button", name="Dock Skydive")
    restore = sky.get_by_role("button", name="Restore Skydive")
    expect(compact_mic).to_be_visible()
    go(dock_button)
    expect(sky).to_have_class("mini docked")
    expect(restore).to_be_focused()
    expect(compact_mic).to_be_hidden()
    expect(stop).to_be_hidden()
    assert sky.evaluate("""e=>{
        const r=e.getBoundingClientRect();
        return r.bottom<=innerHeight && r.top>=0 &&
          [...document.querySelectorAll('.phone-tabs,#composer .composer-stack')].every(el=>{
            const b=el.getBoundingClientRect();
            return !b.width || !b.height || r.right<=b.left || r.left>=b.right || r.bottom<=b.top || r.top>=b.bottom;
          });
    }"""), "Dock covers an existing navigation/composer control"
    assert page.evaluate("fx.micStarts===0 && fx.screenCalls===0") and not requests
    proof("docked")
    go(restore)
    expect(compact).to_be_focused()
    assert sky.evaluate("e=>e.getBoundingClientRect().top<40")
    expect(compact_mic).to_be_visible()
    proof("compact-control")
    go(dock_button)
    go(close)
    expect(sky).to_be_hidden()
    enter()
    # Resize from an explicitly dragged compact card near the viewport corner.
    title = sky.locator("header strong").bounding_box()
    page.mouse.move(title["x"] + 12, title["y"] + 10)
    page.mouse.down()
    page.mouse.move(width - 2, height - 2, steps=8)
    page.mouse.up()
    inside()
    go(compact)
    expect(ask).to_be_focused()
    inside()
    proof("drag-expanded")
    # Minimize from the question with the keyboard, restoring reachable focus.
    page.keyboard.press("Control+Space")
    expect(compact).to_be_visible()
    expect(compact).to_be_focused()
    assert page.evaluate("fx.micStarts===0 && fx.screenCalls===0")
    go(compact)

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
    # A deliberate compact-mic click expands to one reviewed action;
    # dock cancels the pending permission and never resumes it on restore.
    go(sky.get_by_role("button", name="Minimize Skydive"))
    go(compact_mic)
    expect(sky.get_by_role("button", name="ChatTPG actions")).to_have_attribute("aria-pressed", "true")
    expect(result).to_contain_text("Waiting for microphone access")
    go(dock_button)
    expect(restore).to_be_focused()
    page.evaluate("fx.grantMic()")
    ready(page, "fx.lateMicStops===1 && fx.micStarts===0 && !window.skydiveMicActive()")
    go(restore)
    expect(compact_mic).to_be_visible()
    assert not requests and page.evaluate("!window.skydiveMicActive()")
    go(compact)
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
    ready(page, "fx.lateMicStops===2 && fx.micStarts===0")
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
        expect(loc(".phone-tabs").get_by_role("button", name="More", exact=True)).to_be_focused()
    else:
        expect(loc("#sky-open")).to_be_focused()
        # Composer Plus is a distinct desktop entry and must have a reachable
        # return focus even though its menu is no longer visible.
        go(loc("#attach"))
        go(loc("#attachment-menu").get_by_role("button", name="Skydive"))
        expect(compact).to_be_focused()
        go(close)
        expect(loc("#attach")).to_be_focused()
        go(loc("#mic"))
        ready(page, "capture?.phase==='starting'")
        page.evaluate("fx.grantMic()")
        ready(page, "capture?.phase==='recording'")
        starts = page.evaluate("fx.micStarts")
        go(loc("#sky-open"))
        go(compact)
        go(mic)
        expect(result).to_contain_text("Microphone unavailable or already in use")
        assert page.evaluate("capture?.phase==='recording' && !window.skydiveMicActive()")
        assert page.evaluate("fx.micStarts") == starts
        go(close)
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
