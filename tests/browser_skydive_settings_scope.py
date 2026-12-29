"""Reference-inspired Sky Dive settings, using only isolated local fixtures."""
import json
import os
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from tests.browser_assistant_controls import reveal_sky_tools, open_sky_tools
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import MEDIA, Quiet, ready
from tests.browser_browser_skydive_surface import fixture_image


def exercise(browser, origin, width, height):
    phone = width <= 672
    context = browser.new_context(viewport={"width": width, "height": height},
                                  has_touch=phone, is_mobile=phone,
                                  service_workers="block", reduced_motion="reduce")
    outside, visual, errors = [], [], []

    def route(r):
        if r.request.url == origin + "/api/skydive":
            visual.append(r.request.post_data_json)
            return r.fulfill(json={"answer":"Scope fixture.","points":[]})
        if r.request.url.startswith((origin + "/", "blob:")):
            return r.continue_()
        outside.append(r.request.url)
        return r.abort()

    context.route("**/*", route)
    context.add_init_script(MEDIA)
    assert context.request.post(origin + "/auth/register", headers={"Origin":origin}, data={
        "name":"Settings fixture", "email":secrets.token_hex(8)+"@example.test",
        "password":secrets.token_urlsafe(18)}).ok
    page = context.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(origin, wait_until="domcontentloaded")
    ready(page, "window.account && typeof window.openSkydive==='function' && micConfig?.ready && workspaceStatusResolved && chatReady")
    page.evaluate("window.prefsReady")
    loc = page.locator
    sky = loc("#skydive")
    settings = page.get_by_role("dialog", name="Skydive settings")
    go = lambda control: control.tap() if phone else control.click()
    def launch():
        if phone:
            go(loc(".phone-tabs").get_by_role("button",name="More",exact=True))
            go(loc(".phone-grid").get_by_role("button",name="Skydive",exact=True))
        else:
            go(loc("#sky-open"))
        expect(sky).to_be_visible()
        open_sky_tools(page)
    def config():
        go(sky.get_by_role("button",name="Skydive settings"))
        expect(settings).to_be_visible()
    def add_image(question):
        with page.expect_file_chooser() as chooser:
            go(sky.get_by_role("button",name="Image or video",exact=True))
        chooser.value.set_files({"name":"local.png","mimeType":"image/png","buffer":fixture_image("PNG")})
        expect(sky.get_by_alt_text("Selected screenshot")).to_be_visible()
        sky.get_by_label("Ask Skydive").fill(question)
        go(sky.get_by_role("button",name="Send to Skydive"))
        expect(sky.locator(".sky-result")).to_contain_text("Scope fixture.")

    launch()
    config()
    key = settings.get_by_label("Keyboard shortcut")
    expect(key).to_have_value("Space")
    expect(settings.get_by_text("Not available", exact=True)).to_be_visible()
    expect(settings.get_by_text("Review first", exact=True)).to_be_visible()
    key.select_option("ShiftSpace")
    ready(page, "window.prefs.skyKey==='ShiftSpace'")
    expect(key).to_be_enabled()
    assert json.loads(context.request.get(origin+"/api/settings").json()["config"]["ui_prefs"])["skyKey"] == "ShiftSpace"
    expect(loc("#sky-open")).to_have_attribute("aria-keyshortcuts", "Control+Shift+Space")
    expect(loc("#sky-open")).to_have_attribute("title","Open Sky Dive")
    go(settings.get_by_role("button",name="Close",exact=True))
    go(sky.get_by_role("button",name="Close Skydive"))
    # A focused launcher button may activate with Space independently of the shortcut.
    loc("#message").focus()
    page.keyboard.press("Control+Space")
    expect(sky).to_be_hidden()
    page.keyboard.press("Control+Shift+Space")
    expect(sky).to_be_visible()
    expect(sky).to_have_class("mini");expect(sky.get_by_role("button",name="Expand Skydive")).to_have_count(0)
    assert page.evaluate("fx.micStarts===0 && fx.screenCalls===0")
    open_sky_tools(page)
    add_image("First scoped fixture")
    assert len(visual)==1 and visual[0]["history"]==[]
    sky.get_by_label("Ask Skydive").fill("Follow up")
    go(sky.get_by_role("button",name="Send to Skydive"))
    ready(page, "document.querySelector('#skydive .sky-result').textContent.includes('Scope fixture.')")
    assert len(visual)==2 and len(visual[1]["history"])==2
    sky.get_by_label("Ask Skydive").fill("Unsubmitted fixture")
    config()
    go(settings.get_by_role("button",name="Clear current task"))
    expect(sky.locator(".sky-stage")).to_be_hidden()
    expect(sky.get_by_label("Ask Skydive")).to_have_value("")
    expect(sky.locator(".sky-result")).to_contain_text("Current Sky Dive task cleared")
    assert len(visual)==2
    add_image("New scoped fixture")
    assert len(visual)==3 and visual[2]["history"]==[]
    config()
    go(settings.get_by_role("button",name="Voice settings"))
    expect(sky).to_be_hidden()
    expect(loc("#settings-page-heading")).to_have_text("Voice")
    assert len(visual)==3 and page.evaluate("fx.micStarts===0 && fx.screenCalls===0")
    page.reload(wait_until="domcontentloaded")
    ready(page, "window.prefs.skyKey==='ShiftSpace' && typeof window.openSkydive==='function' && workspaceStatusResolved && chatReady")
    expect(loc("#settings-page-heading")).to_have_text("Voice")
    loc("#full-settings-back").click()
    expect(loc(".chat")).to_be_visible()
    launch()
    config()
    go(settings.get_by_role("button",name="Model & API"))
    expect(sky).to_be_hidden()
    # The Model & API entry now opens its dedicated full Settings page and
    # embedded provider panel, not the retired generic Settings dialog.
    expect(loc("#settings-dialog")).to_be_hidden()
    expect(loc("#full-settings-view")).to_be_visible()
    expect(loc("#settings-page-heading")).to_have_text("Model & API")
    provider = page.get_by_role("dialog", name="Model & API")
    expect(provider).to_be_visible()
    assert provider.evaluate("el=>el.closest('#full-settings-view')!==null")
    assert len(visual)==3 and page.evaluate("fx.micStarts===0 && fx.screenCalls===0")
    assert not outside and not errors, (outside, errors)
    context.close()
    print(f"PASS {width}x{height}: new shortcut persisted, no automatic capture, current task scope reset, real Voice/Model entries, unavailable controls disclosed", flush=True)


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1",0), partial(
            Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(tmp), lambda path: Chat(path, MockAdapter()))
        server.local_personal_keys = False
        origin = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),
                                         args=["--disable-background-networking"])
            for width,height in ((1363,936),(390,844)):
                exercise(browser,origin,width,height)
            browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    run()
