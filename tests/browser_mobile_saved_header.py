"""Real local signed-in mobile header geometry + drawer/context actions.

Only disposable account, local fixture data, and mock inference. For original
baseline measurement, set OXYGEN_HEADER_MEASURE_ONLY=1 and use this exact script
with that checkout on PYTHONPATH. No production account or physical iPhone
claim.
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
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet


TITLE = "A long workspace conversation title demonstrating truncation without hiding the title chevron"


def run():
    expect.set_options(timeout=15000)
    measure_only = os.getenv("OXYGEN_HEADER_MEASURE_ONLY") == "1"
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(
            Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(tmp), lambda path: Chat(path, MockAdapter()))
        server.local_personal_keys = False
        origin = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),
                                          args=["--disable-background-networking", "--no-sandbox"])
            for width, height in ((320, 568), (390, 844), (500, 744)):
                ctx = browser.new_context(viewport={"width": width, "height": height},
                    is_mobile=True, has_touch=True, reduced_motion="reduce", service_workers="block")
                blocked, errors = [], []

                def guard(route):
                    if route.request.url.startswith(origin + "/"):
                        return route.continue_()
                    blocked.append(route.request.url)
                    return route.abort()

                ctx.route("**/*", guard)

                def post(path, **values):
                    r = ctx.request.post(origin + path, data=values, headers={"Origin": origin})
                    assert r.ok, (path, r.text())
                    return r.json()

                post("/auth/register", name="Mobile fixture",
                     email=f"header-{width}@example.test", password=secrets.token_urlsafe(20))
                rows = post("/api/conversations", action="create", title=TITLE)["conversations"]
                chat = next(c for c in rows if c["title"].startswith("A long workspace"))
                page = ctx.new_page()
                page.set_default_navigation_timeout(60000)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(origin, wait_until="domcontentloaded")
                page.wait_for_function("() => window.account && chatReady && activeThreadId==='__draft__'")
                l = page.locator
                trigger = l("#sidebar-toggle")
                drawer = l("#sidebar")
                backdrop = l("#sidebar-backdrop")
                close = l("#sidebar-close-btn")
                title = l("#thread-header-title")
                more = l("#phone-chat-more")
                menu = l("#thread-context-menu")

                def open_drawer():
                    trigger.tap()
                    expect(backdrop).to_be_visible()
                    expect(drawer).to_have_css("visibility", "visible")
                    if not measure_only:
                        expect(trigger).to_have_attribute("aria-expanded", "true")
                        expect(close).to_be_focused()

                def closed():
                    expect(backdrop).to_be_hidden()
                    expect(drawer).to_have_css("visibility", "hidden")
                    expect(trigger).to_have_attribute("aria-expanded", "false")
                    expect(trigger).to_be_focused()
                    box = drawer.bounding_box()
                    assert box and box["x"] + box["width"] <= 1, box

                open_drawer()
                l(f'.thread-row[data-thread-id="{chat["id"]}"] .thread-select').tap()
                expect(title).to_be_visible()
                expect(title).to_have_text(chat["title"])
                expect(more).to_be_visible()
                # The empty-message saved thread is still a genuine active saved
                # chat; the title survives rename, history and viewport changes.
                page.wait_for_function("() => activeThreadId !== '__draft__'")
                btitle, btoggle, bmore = title.bounding_box(), trigger.bounding_box(), more.bounding_box()
                print(f'{width}x{height} {"BASELINE" if measure_only else "CANDIDATE"}: '
                      f'title={btitle["width"]:.1f}px toggle={btoggle["width"]:.1f}px '
                      f'actions={bmore["width"]:.1f}px', flush=True)
                if measure_only:
                    ctx.close()
                    continue
                assert btitle["width"] >= width - 124, btitle
                for box in (btitle, btoggle, bmore):
                    assert box["width"] >= 44 - 0.5 and box["height"] >= 44 - 0.5, box
                    assert box["x"] >= 0 and box["x"] + box["width"] <= width + 1, box
                assert btoggle["x"] + btoggle["width"] <= btitle["x"] + 0.5
                assert btitle["x"] + btitle["width"] <= bmore["x"] + 0.5
                text = title.locator(".thread-header-text")
                glyph = title.locator(".thread-header-chevron")
                expect(glyph).to_be_visible()
                assert text.evaluate("e => e.scrollWidth > e.clientWidth")
                assert text.evaluate("e => getComputedStyle(e).textOverflow") == "ellipsis"
                bglyph, btext = glyph.bounding_box(), text.bounding_box()
                assert bglyph["width"] >= 10 and bglyph["x"] >= btext["x"] + btext["width"]
                assert bglyph["x"] + bglyph["width"] <= btitle["x"] + btitle["width"]
                expect(more.locator("svg use")).to_have_attribute("href", "#icon-settings")
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

                # Touch action and keyboard action are identical owner-local
                # menus, including aria state and Escape returning focus.
                more.tap()
                expect(menu).to_be_visible()
                expect(more).to_have_attribute("aria-expanded", "true")
                expect(menu.get_by_role("button", name="Find in chat")).to_be_visible()
                bmenu = menu.bounding_box()
                assert bmenu["x"] >= 0 and bmenu["x"] + bmenu["width"] <= width + 1
                page.keyboard.press("Escape")
                expect(menu).to_be_hidden()
                expect(more).to_have_attribute("aria-expanded", "false")
                expect(more).to_be_focused()

                title.focus()
                title.press("Enter")
                expect(menu).to_be_visible()
                expect(title).to_have_attribute("aria-expanded", "true")
                page.keyboard.press("Escape")
                expect(menu).to_be_hidden()
                expect(title).to_have_attribute("aria-expanded", "false")
                expect(title).to_be_focused()

                # Drawer close, backdrop tap, and Escape all return focus.
                open_drawer()
                close.tap()
                closed()
                open_drawer()
                backdrop.tap(position={"x": width-3, "y": height/2})
                closed()
                open_drawer()
                page.keyboard.press("Escape")
                closed()
                open_drawer()
                page.set_viewport_size({"width": 1363, "height": 936})
                expect(backdrop).to_be_hidden()
                expect(trigger).to_be_hidden()
                expect(more).to_be_hidden()
                page.set_viewport_size({"width": width, "height": height})
                expect(drawer).to_have_css("visibility", "hidden")
                expect(trigger).to_be_visible()
                expect(trigger).to_have_attribute("aria-expanded", "false")
                expect(more).to_be_visible()
                assert not errors, errors
                assert not blocked, blocked
                print(f"PASS {width}x{height}: geometry, separate ellipsis/chevron, actions, drawer and resize", flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    run()
