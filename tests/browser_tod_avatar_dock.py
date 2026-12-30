"""Local TOD avatar docking and real streamed state events; no hardware/provider."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Event, Thread
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import call_options, MEDIA, Quiet, ready
from tests.browser_tod_background_call import CAPTURE


class ActivityFixture(MockAdapter):
    def __init__(self):
        self.lookup, self.requested, self.fragment, self.finish = (Event() for _ in range(4))

    def reply(self, messages, **kwargs):
        progress = kwargs.get("progress")
        if not progress or "fixture phase" not in messages[-1]["content"]:
            return super().reply(messages, **kwargs)
        for gate, event in [
            (self.lookup, {"searching": True, "searchActivity": "lookup"}),
            (self.requested, {"searching": True, "searchActivity": "requested"}),
            (self.fragment, {"searching": False, "fragment": "Fixture response."}),
        ]:
            if not gate.wait(15):
                raise RuntimeError("fixture gate timed out")
            progress(event)
        if not self.finish.wait(15):
            raise RuntimeError("fixture finish timed out")
        return "Fixture response."


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        model = ActivityFixture()
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(tmp), lambda path: Chat(path, model))
        server.local_personal_keys = False
        origin = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"), args=["--disable-background-networking"])
            ctx = browser.new_context(viewport={"width": 1363, "height": 936}, service_workers="block")
            errors, blocked = [], []
            def route(r):
                if r.request.url.startswith(origin+"/"):
                    return r.continue_()
                blocked.append(r.request.url)
                return r.abort()
            ctx.route("**/*", route)
            ctx.add_init_script(MEDIA)
            assert ctx.request.post(origin+"/auth/register", headers={"Origin": origin}, data={"name": "Dock fixture", "email": secrets.token_hex(8)+"@example.test", "password": secrets.token_urlsafe(20)}).ok
            p = ctx.new_page()
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(origin, wait_until="domcontentloaded")
            ready(p, "window.account && !input.disabled && micConfig?.ready && profile?.name")
            p.evaluate(CAPTURE)
            l = p.locator
            l("#dot-mode-btn").click()
            ready(p, "activeThreadId==='dot' && !input.disabled")
            heading = l(".assistant-heading")
            status = heading.locator(".assistant-thinking")
            expect(status).to_be_hidden()
            l("#message").fill("fixture phase")
            l("#send").click()
            expect(status).to_have_text("Work in progress…")
            model.lookup.set()
            expect(status).to_have_text("Searching…")
            expect(status.locator("use")).to_have_attribute("href", "#icon-search")
            model.requested.set()
            expect(status).to_have_text("Search requested…")
            model.fragment.set()
            expect(status).to_have_text("Responding…")
            model.finish.set()
            expect(status).to_be_hidden()
            ready(p, "pendingReply===null")
            # Compare the joined surface in the original desktop reference's
            # dimensions/theme when capturing evidence. Other runs retain the
            # existing medium desktop + phone regressions.
            if os.getenv("TOD_JOIN_SCREENSHOTS"):
                p.set_viewport_size({"width":1918, "height":1078})
                p.evaluate("applyTheme('dark')")
            p.evaluate("fx.backgroundChoice=false")  # explicitly exercise foreground-only audio
            l("#call-open").click()
            ready(p, "activeCall?.connected && !activeCall.background && activeCall.phase==='Listening'")
            card, dock = l("#call-panel"), l("#tod-center-call-dock")
            identity = l("#profile-identity")
            session = p.evaluate("activeCall.id")
            expect(card).to_be_visible()
            expect(dock).to_be_hidden()
            l("#call-title").focus()
            p.keyboard.press("ArrowLeft")
            old = p.evaluate("floatingPlacement()")
            grip = l("#call-title").bounding_box()
            target = identity.bounding_box()
            p.mouse.move(grip["x"]+grip["width"]/2, grip["y"]+grip["height"]/2)
            p.mouse.down()
            p.mouse.move(target["x"]+target["width"]/2, target["y"]+target["height"]/2, steps=12)
            expect(l(".center-identity-wrap")).to_have_class("center-identity-wrap tod-dock-target")
            p.mouse.up()
            expect(dock).to_be_visible()
            expect(card).to_be_hidden()
            assert dock.locator("button:visible").count()==2
            expect(dock.locator("#call-mute")).to_have_attribute("aria-label", "Mute")
            expect(dock.locator("#call-end")).to_have_attribute("aria-label", "End call")
            assert p.evaluate("activeCall.id")==session
            assert p.evaluate("!activeCall.background")
            l("#call-mute").click()
            expect(l("#call-mute")).to_have_attribute("aria-pressed", "true")
            # Joined center/inspector are the exact same DOM and session. No
            # second mic open or mute-state loss on repeated Summary toggles.
            expect(dock.locator(".joined-call-name")).to_have_text(p.evaluate("assistantName"))
            expect(l("#call-timer")).to_be_hidden()
            card_box = dock.bounding_box()
            assert 210 <= card_box["width"] <= 232 and 100 <= card_box["height"] <= 132, card_box
            a, b = [dock.locator(sel).bounding_box() for sel in ("#call-mute", "#call-end")]
            assert 80 <= a["width"] <= 100 and a["height"] >= 44 and a["x"] < b["x"], (a,b)
            assert dock.evaluate("e => getComputedStyle(e).backgroundColor") == "rgb(255, 255, 255)"
            snapshot_dir = os.getenv("TOD_JOIN_SCREENSHOTS")
            if snapshot_dir: p.screenshot(path=str(Path(snapshot_dir)/"tod-joined-center.png"))
            p.evaluate("window.dockWitness = [centerCallDock, callMute, activeCall.id, fx.micStarts, fx.micStops]")
            for _ in range(2):
                l("#profile-open").click()
                rail = l("#call-docked-profile")
                expect(rail.locator("#tod-center-call-dock")).to_be_visible()
                expect(rail.locator("#call-mute")).to_have_attribute("aria-pressed", "true")
                expect(rail.get_by_role("tab",name="Activity")).to_be_visible()
                expect(card).to_be_hidden()
                expect(rail.locator(".summary-dock-identity [data-assistant-name]")).to_be_hidden()
                pos = dock.bounding_box()
                assert abs(card_box["width"]-pos["width"]) < 1 and abs(card_box["height"]-pos["height"]) < 1
                assert pos["y"]+pos["height"] <= rail.get_by_role("tab",name="Activity").bounding_box()["y"]
                assert p.evaluate("dockWitness[0] === document.querySelector('#tod-center-call-dock') && dockWitness[1] === document.querySelector('#call-mute') && activeCall.docked && activeCall.id === dockWitness[2] && fx.micStarts === dockWitness[3] && fx.micStops === dockWitness[4]")
                if snapshot_dir: p.screenshot(path=str(Path(snapshot_dir)/"tod-joined-summary.png"))
                rail.locator("#call-mute").press("Escape")
                expect(l("#profile-open")).to_be_focused()
                expect(l(".assistant-heading #tod-center-call-dock")).to_be_visible()
                expect(card).to_be_hidden()
            l("#call-mute").click()
            expect(l("#call-mute")).to_have_attribute("aria-pressed", "false")
            ready(p, "activeCall?.phase==='Listening' && !!activeCall.device?.stream")
            p.evaluate("window.streamWitness = [activeCall.device.stream, fx.micStarts, fx.micStops]")
            l("#profile-open").click()
            l("#profile-open").click()
            assert p.evaluate("activeCall.device.stream === streamWitness[0] && fx.micStarts === streamWitness[1] && fx.micStops === streamWitness[2]")

            call_options(p)
            expect(l("#call-dock-toggle")).to_have_attribute("aria-label", "Float call controls")
            l("#call-dock-toggle").click()
            expect(card).to_be_visible()
            expect(dock).to_be_hidden()
            assert p.evaluate("floatingPlacement()")==old
            call_options(p)
            expect(l("#call-dock-toggle")).to_have_attribute("aria-label", "Dock to TOD avatar")
            l("#call-dock-toggle").click()
            expect(dock).to_be_visible()

            # The joined card itself must detach again, not only through a
            # deeply nested More menu. Test real pointer movement of the
            # compact name/handle from the center and the Summary rail.
            def witness():
                p.evaluate("""window.detachWitness = [activeCall, activeCall.id,
                    activeCall.timer, activeCall.startedAt, activeCall.muted,
                    activeCall.device?.stream, fx.micStarts, fx.micStops]""")
            def same_call():
                assert p.evaluate("""activeCall === detachWitness[0] &&
                    activeCall.id === detachWitness[1] && activeCall.timer === detachWitness[2] &&
                    activeCall.startedAt === detachWitness[3] && activeCall.muted === detachWitness[4] &&
                    activeCall.device?.stream === detachWitness[5] &&
                    fx.micStarts === detachWitness[6] && fx.micStops === detachWitness[7]""")
            def drag_joined(dx,dy):
                q=dock.locator(".joined-call-name").bounding_box()
                x,y=q["x"]+q["width"]/2,q["y"]+q["height"]/2
                p.mouse.move(x,y);p.mouse.down()
                p.mouse.move(x+dx,y+dy,steps=12)
                # Must detach while moving, not merely treat release as a
                # title click. The real floating panel follows the pointer.
                expect(card).to_be_visible()
                rect=card.bounding_box()
                assert rect["x"] <= x+dx <= rect["x"]+rect["width"] and rect["y"] <= y+dy <= rect["y"]+rect["height"],rect
                p.mouse.up()
                expect(dock).to_be_hidden()
                same_call()
            def dock_again():
                call_options(p)
                expect(l("#call-dock-toggle")).to_have_attribute("aria-label","Dock to TOD avatar")
                l("#call-dock-toggle").click()
                expect(dock).to_be_visible()
                expect(card).to_be_hidden()
                same_call()

            # Moving while muted never restarts capture or changes the timer.
            l("#call-mute").click()
            expect(l("#call-mute")).to_have_attribute("aria-pressed","true")
            witness()
            drag_joined(-220,110)
            expect(l("#call-mute")).to_have_attribute("aria-pressed","true")
            dock_again()
            # A direct keyboard activation of the visible name/handle is
            # equally reversible and keeps the same muted session.
            handle=dock.locator(".joined-call-name")
            handle.focus();handle.press("Enter")
            expect(card).to_be_visible();expect(dock).to_be_hidden()
            expect(l("#call-title")).to_be_focused()
            same_call()
            dock_again()
            handle.click()
            expect(card).to_be_visible();expect(dock).to_be_hidden()
            same_call()
            dock_again()
            l("#call-mute").click()
            ready(p,"activeCall?.phase==='Listening' && !!activeCall.device?.stream")
            witness()
            l("#profile-open").click()
            rail=l("#call-docked-profile")
            expect(rail.locator("#tod-center-call-dock")).to_be_visible()
            drag_joined(-260,130)
            expect(rail).to_be_visible()
            expect(l("#call-mute")).to_have_attribute("aria-pressed","false")
            dock_again()
            expect(rail.locator("#tod-center-call-dock")).to_be_visible()
            # Closing Summary relocates the same joined card to the center.
            l("#profile-open").click()
            expect(l(".assistant-heading #tod-center-call-dock")).to_be_visible()
            same_call()
            l("#sidebar-plugins-btn").click()
            expect(dock).to_be_hidden()
            expect(card).to_be_hidden()
            ready(p, "activeCall.suspended")
            # Desktop Plugins hides its mobile-only Back button; use the
            # visible TOD sidebar navigation as a desktop user would.
            expect(l("#plugins-view")).to_be_visible()
            expect(l("#dot-mode-btn")).to_be_visible()
            l("#dot-mode-btn").click()
            expect(l("#dot-mode-btn")).to_have_attribute("aria-current", "page")
            expect(l("#plugins-view")).to_be_hidden()
            ready(p, "activeThreadId==='dot' && activeCall?.id && !activeCall.suspended")
            assert p.evaluate("activeCall.id")==session
            expect(dock).to_be_visible()

            for width, height in [(390,844), (320,568)]:
                p.set_viewport_size({"width": width, "height": height})
                expect(dock).to_be_hidden()
                expect(card).to_be_visible()
                expect(l("#call-dock-toggle")).to_be_hidden()
                assert p.evaluate("activeCall.id")==session
            l("#call-end").click()
            ready(p, "activeCall===null")
            expect(dock).to_be_hidden()
            expect(card).to_be_hidden()
            expect(status).to_be_hidden()
            assert not errors, errors
            print("TOD dock/undock, mute, navigation, responsive fallback, real streamed progress fixture: PASS")
            ctx.close()
            browser.close()
        finally:
            for gate in (model.lookup, model.requested, model.fragment, model.finish): gate.set()
            server.shutdown()


if __name__ == "__main__":
    run()
