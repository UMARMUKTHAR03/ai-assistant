"""Summary request races, responsive handoff and live local TOD progress.
Real ChatTPG UI/local server, synthetic tasks, timed task-response boundary,
fixture microphone/transcription/model; no external access/hardware/provider.
"""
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
from tests.browser_assistant_controls import MEDIA, Quiet, ready, call_options
from tests.browser_tod_background_call import CAPTURE


class VoiceProgressFixture(MockAdapter):
    def __init__(self):
        self.entered, self.lookup, self.requested, self.finish = (Event() for _ in range(4))

    def reply(self, messages, **kwargs):
        if not kwargs.get("voice_call") or not kwargs.get("progress"):
            return super().reply(messages, **kwargs)
        self.entered.set()
        for gate, event in (
            (self.lookup, {"searching": True, "searchActivity": "lookup"}),
            (self.requested, {"searching": True, "searchActivity": "requested"}),
            (self.finish, {"searching": False, "fragment": "Fixture response."}),
        ):
            if not gate.wait(18):
                raise RuntimeError("fixture phase gate timed out")
            kwargs["progress"](event)
        return "Fixture response."


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        model = VoiceProgressFixture()
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(
            Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(tmp), lambda path: Chat(path, model))
        server.local_personal_keys = False
        origin = f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),
                                         args=["--disable-background-networking"])
            for mobile in (False, True):
                for gate in (model.entered, model.lookup, model.requested, model.finish):
                    gate.clear()
                ctx = browser.new_context(viewport={"width": 390 if mobile else 1363,
                                                   "height": 844 if mobile else 936},
                                          has_touch=mobile, is_mobile=mobile,
                                          service_workers="block", reduced_motion="reduce")
                errors, external = [], []

                def route(r):
                    if r.request.url.startswith(origin + "/"):
                        return r.continue_()
                    external.append(r.request.url)
                    r.abort()

                ctx.route("**/*", route)
                ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin + "/auth/register", headers={"Origin": origin},
                                        data={"name": "Summary fixture",
                                              "email": secrets.token_hex(8) + "@example.test",
                                              "password": secrets.token_urlsafe(20)}).ok
                assert ctx.request.post(origin + "/api/tasks", headers={"Origin": origin},
                                        data={"action": "add", "title": "Prior scheduled fixture",
                                              "prompt": "Fixture only", "kind": "reminder",
                                              "delayMinutes": 60}).ok
                p = ctx.new_page()
                p.set_default_timeout(7000)
                p.on("pageerror", lambda e: errors.append(str(e)))
                p.goto(origin, wait_until="domcontentloaded", timeout=30000)
                ready(p, "window.account && !input.disabled && micConfig?.ready && profile?.name")
                p.evaluate(CAPTURE)
                l = p.locator
                if mobile:
                    l("#sidebar-toggle").tap()
                l("#dot-mode-btn").click()
                ready(p, "activeThreadId==='dot' && !input.disabled")
                p.evaluate("""async () => {
                    const original=request, saved=await original('/api/tasks');
                    window.taskFixture={held:[],saved,hold:true};
                    request=(path,options)=>path==='/api/tasks'&&!options&&taskFixture.hold
                        ? new Promise((resolve,reject)=>taskFixture.held.push({resolve,reject}))
                        : original(path,options);
                }""")
                l("#profile-open").click()
                listing = p.get_by_role("region", name="Scheduled tasks")
                expect(listing).to_contain_text("Loading scheduled tasks")
                expect(listing).to_have_attribute("aria-busy", "true")
                expect(listing).not_to_contain_text("No scheduled tasks yet")
                ready(p, "taskFixture.held.length===1")
                p.evaluate("taskFixture.held[0].resolve(taskFixture.saved)")
                expect(listing).to_contain_text("Prior scheduled fixture")
                expect(listing).to_have_attribute("aria-busy", "false")
                activity = p.get_by_role("tab", name="Activity", exact=True)
                activity.click()
                ready(p, "taskFixture.held.length===2")
                expect(listing).not_to_contain_text("Prior scheduled fixture")
                activity.click()
                ready(p, "taskFixture.held.length===3")
                p.evaluate("taskFixture.held[2].reject(new Error('Synthetic task connection failed'))")
                expect(listing).to_contain_text("Synthetic task connection failed")
                expect(listing).to_have_attribute("aria-busy", "false")
                p.evaluate("""async () => {
                    taskFixture.held[1].resolve(taskFixture.saved);
                    await Promise.resolve(); await Promise.resolve();
                    window.dispatchEvent(new Event('prefchange'));
                }""")
                expect(listing).not_to_contain_text("Prior scheduled fixture")
                expect(listing).to_contain_text("Synthetic task connection failed")
                retry = listing.get_by_role("button", name="Retry", exact=True)
                expect(retry).to_be_visible()
                assert retry.evaluate("e=>e.getBoundingClientRect().height>=44")
                p.evaluate("taskFixture.hold=false")
                retry.click()
                expect(listing).to_contain_text("Prior scheduled fixture")
                expect(retry).to_have_count(0)
                expect(l("#profile-open")).to_have_attribute("aria-expanded", "true")
                if mobile:
                    expect(l("#mobile-profile")).to_be_visible()

                # A confirmed empty response alone can show the empty message.
                p.evaluate("taskFixture.hold=true")
                activity.click()
                ready(p, "taskFixture.held.length===4")
                expect(listing).not_to_contain_text("No scheduled tasks yet")
                p.evaluate("taskFixture.held[3].resolve({tasks:[]})")
                expect(listing).to_contain_text("No scheduled tasks yet")
                p.evaluate("taskFixture.hold=false")
                activity.click()
                expect(listing).to_contain_text("Prior scheduled fixture")

                # Native Summary section is moved, not recreated. Preserve the
                # selected tab and openness across two viewport boundaries.
                customize = p.get_by_role("tab", name="Customize", exact=True)
                customize.click()
                expect(customize).to_have_attribute("aria-selected", "true")
                for width, height in ([(1363, 936), (390, 844)] if mobile
                                      else [(390, 844), (1363, 936)]):
                    p.set_viewport_size({"width": width, "height": height})
                    expect(l("#profile-open")).to_have_attribute("aria-expanded", "true")
                    expect(customize).to_have_attribute("aria-selected", "true")
                    expect(l("#profile-tab-customize")).to_be_visible()
                    if width<=672:
                        expect(l("#mobile-profile")).to_be_visible()
                        expect(l("#mobile-profile #profile-details")).to_be_visible()
                    else:
                        expect(l("#mobile-profile")).to_be_hidden()
                        expect(l("#call-panel #profile-details")).to_be_visible()
                activity.click()
                expect(listing).to_contain_text("Prior scheduled fixture")
                if mobile:
                    l("#mobile-profile").get_by_role("button", name="Close", exact=True).click()
                else:
                    l(".profile-tools").get_by_role("button", name="Close summary").click()
                expect(l("#profile-open")).to_have_attribute("aria-expanded", "false")

                # Real local voice request: hold provider events at each step.
                # The mic/transcriber/model are fixtures, no physical hardware.
                l("#call-open").click()
                ready(p, "activeCall?.connected && activeCall.phase==='Listening'")
                p.evaluate("fx.turn()")
                ready(p, "activeCall.phase==='Thinking' && !!activeCall.work")
                center = l(".assistant-heading .assistant-thinking")
                expect(center).to_have_text("Work in progress…")
                model.lookup.set()
                expect(l("#call-status")).to_have_text("Searching")
                expect(center).to_have_text("Searching…")
                expect(center.locator("use")).to_have_attribute("href", "#icon-search")
                if mobile:
                    compact = l("#call-panel .call-identity .assistant-thinking")
                    expect(compact).to_have_text("Searching…")
                    expect(compact).to_be_visible()
                    call_options(p, lambda control:control.tap())
                    l("#call-minimize").tap()
                    bar = l("#call-bar .assistant-thinking")
                    expect(bar).to_have_text("Searching…")
                    expect(bar).to_be_visible()
                l("#profile-open").click()
                summary = l("#mobile-profile [data-profile-status]" if mobile
                            else "#call-docked-profile [data-profile-status]")
                expect(summary).to_have_text("Searching…")
                expect(summary).to_be_visible()
                model.requested.set()
                expect(summary).to_have_text("Search requested…")
                expect(center).to_have_text("Search requested…")
                model.finish.set()
                ready(p, "activeCall.phase==='Listening' && !activeCall.work")
                expect(center).to_be_hidden()
                expect(summary).not_to_contain_text("Search requested")
                if mobile:
                    expect(bar).to_be_hidden()
                    l("#mobile-profile").get_by_role("button", name="Close", exact=True).click()
                    l("#call-restore").click()
                l("#call-end").click()
                ready(p, "activeCall===null")
                expect(center).to_be_hidden()
                assert not external and not errors, (external, errors)
                print("PASS", "mobile 390×844" if mobile else "desktop 1363×936",
                      "held/newer failure/out-of-order/retry/confirmed empty, resize tab handoff, real local voice search/progress/clear", flush=True)
                ctx.close()
            browser.close()
        finally:
            for gate in (model.lookup, model.requested, model.finish):
                gate.set()
            server.shutdown()
            server.server_close()

if __name__ == "__main__":
    run()
