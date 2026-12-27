"""Completed-call summary states on the local fixture backend, no microphone/provider."""
from functools import partial
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import Quiet, MEDIA, ready

def run():
    with TemporaryDirectory() as temp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(temp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height in [(1363,936),(390,844),(320,568)]:
                mobile=width<673
                ctx=browser.new_context(viewport=dict(width=width,height=height),is_mobile=mobile,has_touch=mobile,service_workers="block")
                outside=[]; errors=[]; polls=[]; held=[]; hold=[False]
                def route(r):
                    if not r.request.url.startswith(origin+"/"):
                        outside.append(r.request.url); return r.abort()
                    if "/api/calls?thread=dot" in r.request.url:
                        polls.append(r.request.url)
                        if hold[0]:
                            hold[0]=False; held.append(r); return
                    return r.continue_()
                ctx.route("**/*",route);ctx.add_init_script(MEDIA)
                reg=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Recap fixture","email":str(uuid4())+"@example.test","password":str(uuid4())})
                assert reg.ok
                page=ctx.new_page(); page.set_default_timeout(12000)
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(origin,wait_until="domcontentloaded",timeout=30000)
                ready(page,"window.account && !input.disabled && profile?.name")
                chat=list(server.accounts.workspaces.values())[-1]
                # Seed real persisted voice history, not browser DOM text.
                def record(voice=True):
                    session,turn=str(uuid4()),str(uuid4())
                    if voice: chat.turn("Fixture spoken turn", voice=(session,turn))
                    chat.state.record_call_end(dict(session=session,generation=0,duration=9,voice=int(voice),typed=0,completedVoiceTurns=[turn] if voice else []))
                    return session
                empty=record(False)
                pending=record()
                job=chat.state.next_call_recap()
                assert job[0]==pending and len(job[2])==1
                # Switch using actual UI after seeded records exist.
                l=page.locator
                act=lambda x:x.tap() if mobile else x.click()
                if mobile: act(l("#sidebar-toggle"))
                act(l("#dot-mode-btn"))
                def card(s):return l(f'[data-call-session="{s}"]')
                def recap(s):return card(s).locator(".call-recap")
                expect(card(empty)).to_have_count(1)
                expect(recap(empty)).to_be_hidden()
                expect(recap(pending)).to_have_text("Summarizing…")
                chat.state.finish_call_recap(job[0],job[1],None)
                expect(recap(pending)).to_have_text("Call summary unavailable. Open the transcript to review saved turns.",timeout=12000)
                expect(recap(pending)).to_be_visible()
                # No backend retry API; transcript is the honest recovery path.
                act(card(pending))
                expect(l("#transcript-pane")).to_be_visible()
                expect(l("#transcript-messages")).to_contain_text("Fixture spoken turn")
                act(l("#transcript-close"))
                complete=record()
                job=chat.state.next_call_recap();assert job[0]==complete
                chat.state.finish_call_recap(job[0],job[1],"Verified fixture recap.")
                page.reload(wait_until="domcontentloaded",timeout=30000)
                ready(page,"window.account && !input.disabled && profile?.name")
                if mobile: act(l("#sidebar-toggle"))
                act(l("#dot-mode-btn"))
                expect(recap(complete)).to_have_text("Verified fixture recap.")
                expect(recap(pending)).to_be_visible()
                expect(recap(empty)).to_be_hidden()
                # A late pending status cannot resurrect the finalized failure.
                page.evaluate("(session)=>{const saved=savedCallCards.find(c=>c.session===session);setCallCards([{...saved,recapPending:true}])}",pending)
                expect(recap(pending)).to_contain_text("Call summary unavailable")
                if not mobile:
                    # The old HTTP request must not repaint an identical thread ID
                    # after leaving it and returning (a different thread epoch).
                    stale=record()
                    hold[0]=True
                    act(l("#new-chat-btn"))
                    ready(page,"activeThreadId==='__draft__'")
                    act(l("#dot-mode-btn"))
                    expect(recap(stale)).to_have_text("Summarizing…")
                    deadline=page.wait_for_timeout
                    for _ in range(30):
                        if held: break
                        deadline(200)
                    assert held
                    old=chat.state.call_cards()
                    old_row=next(c for c in old if c["session"]==stale)
                    old_row.update(recap="STALE HTTP RESPONSE",recapPending=False)
                    act(l("#new-chat-btn"));ready(page,"activeThreadId==='__draft__'")
                    act(l("#dot-mode-btn"));expect(recap(stale)).to_have_text("Summarizing…")
                    held.pop().fulfill(json={"calls":old},status=200)
                    page.wait_for_timeout(300)
                    expect(recap(stale)).to_have_text("Summarizing…")
                    job=chat.state.next_call_recap()
                    chat.state.finish_call_recap(job[0],job[1],"Actual subsequent recap")
                    expect(recap(stale)).to_have_text("Actual subsequent recap",timeout=12000)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                assert polls and not errors and not outside,(polls,errors,outside)
                print(f"PASS {width}x{height}: real local saved calls, empty/pending/unavailable/ready, transcript, reload, stale pending ignored",flush=True)
                ctx.close()
            browser.close()
        finally: server.shutdown();server.server_close()
if __name__=="__main__":run()
