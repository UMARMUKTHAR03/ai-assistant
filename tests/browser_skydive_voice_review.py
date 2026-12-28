"""Actions-mode speech review; real local browser, synthetic PCM/STT only.

No hardware, native app, or external provider. YouTube navigation is intercepted.
"""
from functools import partial
from io import BytesIO
import os
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread
from zipfile import ZipFile

from tests.browser_assistant_controls import reveal_sky_tools
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import MEDIA, Quiet, ready

FIXTURE = """
micConfig={...micConfig,ready:true,cloud:false};
const originalRequest=request;
request=(path,options)=>{
  if(path==='/api/transcribe' && fx.defer){
    fx.defer=false;
    return new Promise(resolve=>{fx.late=resolve;fx.signal=options.signal;});
  }
  return originalRequest(path,options);
};
openMicrophone=async(session,current,samples,ended)=>{
   if(!current())throw Error('unexpected inactive mic');
   fx.micStarts++;fx.samples=samples;fx.endMic=ended;
   session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
};
"""


def exercise(browser, origin, width, height):
    phone = width <= 672
    ctx = browser.new_context(viewport={"width": width, "height": height},
                              has_touch=phone, is_mobile=phone,
                              reduced_motion="reduce", service_workers="block")
    errors, blocked, sent, external, creates = [], [], [], [], []
    reply = {"text": "Open YouTube.", "outcome": "transcript"}

    def route(req):
        url = req.request.url
        if url == origin + "/api/transcribe":
            sent.append(req.request.headers)
            return req.fulfill(json=reply)
        if url == origin + "/api/workspace" and req.request.method == "POST":
            data = req.request.post_data_json
            if data.get("action") == "create":
                creates.append(data)
        if url.startswith(origin + "/") or url.startswith("blob:"):
            return req.continue_()
        if url == "https://www.youtube.com/":
            external.append(req.request.headers.get("referer"))
            return req.fulfill(content_type="text/html", body="<title>Intercepted approved destination</title>")
        blocked.append(url)
        return req.abort()

    ctx.route("**/*", route)
    ctx.add_init_script(MEDIA)
    assert ctx.request.post(origin + "/auth/register", headers={"Origin": origin}, data={
        "name": "Actions review fixture", "email": token_urlsafe(8) + "@example.test",
        "password": token_urlsafe(20),
    }).ok
    p = ctx.new_page()
    p.on("pageerror", lambda error: errors.append(str(error)))
    p.goto(origin, wait_until="domcontentloaded")
    ready(p, "window.account && !input.disabled && typeof window.openSkydive==='function' && micConfig?.ready")
    p.evaluate("() => {" + FIXTURE + "}")
    go = (lambda control: control.tap()) if phone else (lambda control: control.click())
    if phone:
        go(p.locator(".phone-tabs").get_by_role("button", name="More", exact=True))
        go(p.locator(".phone-grid").get_by_role("button", name="Skydive", exact=True))
    else:
        go(p.locator("#sky-open"))
    sky = p.locator("#skydive")
    expand = sky.get_by_role("button", name="Expand Skydive")
    reveal_sky_tools(sky);go(expand)
    field = sky.get_by_role("textbox", name="Ask Skydive")
    actions = sky.get_by_role("button", name="ChatTPG actions", exact=True)
    guide = sky.get_by_role("button", name="Guide me")
    manual = sky.get_by_role("button", name="Speak to Skydive")
    action_mic = sky.get_by_role("button", name="Speak one action", exact=True)
    send = sky.get_by_role("button", name="Send to Skydive")
    stop = sky.get_by_role("button", name="Stop", exact=True)
    result = sky.locator(".sky-result")
    link = result.get_by_role("link", name="Open in your browser (new tab)")
    apply = result.get_by_role("button", name="Do it")

    def samples(count, level):
        p.evaluate("([count,level])=>fx.samples(new Float32Array(count).fill(level))", [count, level])

    def start():
        go(action_mic)
        expect(result).to_contain_text("Mic on.")
        expect(action_mic).to_have_attribute("aria-pressed", "true")

    def speak(text, outcome="transcript", before=""):
        reply.update(text=text, outcome=outcome)
        field.fill(before)
        start()
        n = len(sent)
        samples(8000, .12)
        samples(19999, 0)
        assert len(sent) == n and p.evaluate("window.skydiveMicActive()")
        samples(1, 0)
        ready(p, "!window.skydiveMicActive() && fx.micStarts===fx.micStops")
        # Caller asserts the resulting status/draft or action; don't fake STT.
        if outcome == "transcript":
            expect(field).to_have_value((before + " " + text).strip())
        else:
            expect(result).to_contain_text("couldn't hear")
        assert len(sent) == n + 1

    # Guide mode still waits for an explicit second click even after silence.
    expect(guide).to_have_attribute("aria-pressed", "true")
    go(manual)
    expect(result).to_contain_text("Mic on.")
    samples(8000, .12)
    samples(20000, 0)
    assert p.evaluate("window.skydiveMicActive()") and not sent
    go(manual)
    expect(field).to_have_value("Open YouTube.")
    expect(result).to_contain_text("Check the words and press send.")
    expect(link).to_have_count(0)
    assert len(sent) == 1 and not external

    go(actions)
    expect(action_mic).to_be_visible()
    expect(sky.locator("#sky-scope")).to_contain_text("nothing runs automatically")
    assert p.evaluate("!window.skydiveMicActive()")
    field.fill("")
    # Silent or impulse-only recording at the cap must never upload.
    start()
    samples(1600, .12)
    samples(318400, 0)
    expect(result).to_contain_text("No sound captured")
    assert len(sent) == 1 and p.evaluate("!window.skydiveMicActive() && fx.micStarts===fx.micStops")
    # Consent is checked before recording; no fallback to a paid provider.
    p.evaluate("()=>{micConfig.cloud=true;cloudApproved=false;window.fixtureConfirm=window.confirm;window.confirm=()=>false;}")
    starts = p.evaluate("fx.micStarts")
    go(action_mic)
    assert p.evaluate("fx.micStarts") == starts and len(sent) == 1
    p.evaluate("()=>{micConfig.cloud=false;window.confirm=window.fixtureConfirm;}")
    # New exact action becomes editable review after the pause; never auto-open.
    speak("Open YouTube.")
    expect(link).to_have_attribute("href", "https://www.youtube.com/")
    expect(link).to_have_attribute("rel", "noopener noreferrer")
    expect(result).to_contain_text("Check the editable words")
    assert not external
    link.evaluate("a=>a.click()")  # a non-user synthetic click is refused
    assert not external
    field.fill("Do not open YouTube")
    expect(link).to_have_count(0)
    expect(result).to_contain_text("Draft changed")
    assert not external

    # Tamil exact alias; explicit cancel gives the editable words back.
    speak("யூடியூப் திறக்கவும்")
    expect(link).to_have_attribute("href", "https://www.youtube.com/")
    go(result.get_by_role("button", name="Cancel action"))
    expect(link).to_have_count(0)
    expect(field).to_have_value("யூடியூப் திறக்கவும்")
    # Unknown/negated utterance never creates an automatic proposal.
    speak("Do not open YouTube")
    expect(result).to_contain_text("Check the words")
    expect(link).to_have_count(0)
    speak("Open YouTube and delete my files")
    expect(result).to_contain_text("Check the words")
    expect(link).to_have_count(0)
    # Existing typed material is not silently promoted into an action.
    speak("Open YouTube.", before="Keep my notes")
    expect(result).to_contain_text("Check the words")
    expect(link).to_have_count(0)
    speak("Open YouTube", outcome="no_speech")
    expect(field).to_have_value("")
    expect(link).to_have_count(0)

    # Edits, mode changes and Stop retire capture/late STT. No silent send.
    for kind in ("edit", "mode", "stop"):
        field.fill("")
        p.evaluate("fx.defer=true;delete fx.late")
        start()
        samples(8000, .12)
        samples(20000, 0)
        ready(p, "typeof fx.late==='function'")
        if kind == "edit":
            field.fill("My replacement")
            expect(result).to_contain_text("Draft changed")
        elif kind == "mode":
            go(guide)
            expect(result).to_contain_text("Mode changed")
        else:
            go(stop)
            expect(result).to_contain_text("Stopped.")
        assert p.evaluate("fx.signal.aborted && !window.skydiveMicActive()")
        p.evaluate("fx.late({outcome:'transcript',text:'Open YouTube'})")
        p.wait_for_timeout(100)
        expect(link).to_have_count(0)
        expect(field).to_have_value("My replacement" if kind == "edit" else "")
        if kind == "mode":
            go(actions)
    # Mode switch while recording, and minimize on a pending proposal.
    start()
    samples(4000, .12)
    go(guide)
    assert p.evaluate("!window.skydiveMicActive() && fx.micStarts===fx.micStops")
    go(actions)
    speak("Open YouTube")
    go(sky.get_by_role("button", name="Minimize Skydive"))
    expect(link).to_have_count(0)
    reveal_sky_tools(sky);go(expand)
    # Reopening a reviewed document request does not pair or send it.
    speak("Find BLUEBIRD")
    expect(result).to_contain_text("Review Windows document request: Find BLUEBIRD")
    assert not p.locator("dialog[open]").count()
    go(result.get_by_role("button", name="Cancel action"))
    # Real existing workbook save requires first Do it and then Save document.
    speak("எக்செல் ஷீட் உருவாக்கு")
    expect(result).to_contain_text("ChatTPG spreadsheet editor (XLSX)")
    assert not creates and not p.locator("dialog[open]").count()
    apply.evaluate("button=>button.click()")
    assert not creates and not p.locator("dialog[open]").count()
    go(apply)
    editor = p.locator("dialog[open]").filter(has_text="Create XLSX")
    expect(editor).to_be_visible()
    assert not creates
    editor.get_by_placeholder("File name").fill(f"utterance-{width}")
    editor.locator("textarea").fill("Item,Quantity\nBluebird,2")
    go(editor.get_by_role("button", name="Save document"))
    expect(editor).to_have_count(0)
    assert len(creates) == 1 and creates[0]["name"] == f"utterance-{width}.xlsx"
    files = ctx.request.post(origin + "/api/workspace", headers={"Origin": origin},
                             data={"action": "list"}).json()["files"]
    file = next(f for f in files if f["name"] == f"utterance-{width}.xlsx")
    with ZipFile(BytesIO(ctx.request.get(origin + "/api/files/" + file["id"]).body())) as wb:
        assert "xl/worksheets/sheet1.xml" in wb.namelist()
        assert any(b"Bluebird" in wb.read(n) for n in wb.namelist()
                   if n.endswith(".xml") and n.startswith("xl/"))
    # Actual trusted external click triggers only the fixed HTTPS destination.
    speak("Open YouTube.")
    assert not external
    with ctx.expect_page() as popup:
        go(link)
    tab = popup.value
    tab.wait_for_load_state("domcontentloaded")
    assert tab.url == "https://www.youtube.com/" and tab.evaluate("window.opener===null")
    tab.close()
    assert external == [None] and not blocked
    assert all("x-workspace-dictation" not in h for h in sent)
    assert not errors, errors
    ctx.close()
    print(f"PASS {width}x{height}: opt-in action utterance, silence boundary and no silent upload, consent, exact editable EN/TA review, stale edit/mode/Stop/minimize, trusted confirmation only, actual XLSX save and intercepted HTTPS tab; synthetic voice/provider only", flush=True)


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
            for width, height in ((1363, 936), (320, 568)):
                exercise(browser, origin, width, height)
            browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    run()
