"""Compact default TOD Activity geometry/grouping, genuine local work and explicit states.

Uses actual local scheduler and lookup path with disposable fixture accounts;
no hardware, network/provider calls, or visual imitation of names/branding.
"""
from functools import partial
import os
from pathlib import Path
from secrets import token_hex, token_urlsafe
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import MEDIA, Quiet, ready
from tests.browser_tod_lookup_activity import LookupFixture
from tests.test_tod_lookup_activity import ARTICLE, QUERY

LONG_TITLE = "A scheduled fixture with a deliberately long title to test compact truncation and full access"


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0), partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,LookupFixture()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,theme in [(1600,840,"dark"),(1363,936,"light"),(390,844,"dark"),(320,568,"light")]:
                mobile=w<500
                ctx=browser.new_context(viewport={"width":w,"height":h},is_mobile=mobile,has_touch=mobile,service_workers="block",reduced_motion="reduce")
                external=[];errors=[]
                def route(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    external.append(r.request.url);r.abort()
                ctx.route("**/*",route);ctx.add_init_script(MEDIA)
                def post(path,data):
                    r=ctx.request.post(origin+path,headers={"Origin":origin},data=data)
                    assert r.ok,(r.status,r.text())
                    return r
                post("/auth/register",{"name":"Activity fixture","email":token_hex(8)+"@example.test","password":token_urlsafe(20)})
                post("/api/profile",{"action":"online-research","enabled":True})
                def add(title):
                    return next(t for t in post("/api/tasks",{"action":"add","title":title,"kind":"reminder","prompt":"Fixture only","delayMinutes":60}).json()["tasks"] if t["title"]==title)
                p=ctx.new_page();p.set_default_timeout(20000);p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin,wait_until="domcontentloaded",timeout=30000)
                ready(p,"window.account && !input.disabled && profile?.name")
                p.evaluate("theme=>applyTheme(theme)",theme)
                if mobile:p.locator("#sidebar-toggle").tap()
                p.locator("#dot-mode-btn").click()
                ready(p,"activeThreadId==='dot' && !input.disabled")
                p.locator("#profile-open").click()
                pane=p.locator("#profile-tab-activity")
                task=p.get_by_role("region",name="Task activity")
                expect(task).to_have_text("No task activity yet.")
                expect(pane.locator("button")).to_have_count(0)
                # Actual scheduled and completed reminder, plus one verified
                # public-source lookup. No generic reply log or duplicate row.
                long=add(LONG_TITLE)
                done=add("Completed reminder fixture")
                chat=list(server.accounts.workspaces.values())[-1]
                with sqlite3.connect(chat.database) as db:
                    db.execute("UPDATE scheduled_tasks SET next_run_at='2000-01-01T00:00:00+00:00' WHERE id=?",(done["id"],))
                assert chat.scheduler.run_due_once()==1
                with patch("app.find_sources",return_value=[ARTICLE]):
                    post("/api/chat",{"message":QUERY,"voice":{"session":str(uuid4()),"turn":str(uuid4())},"threadId":"dot"})
                p.get_by_role("tab",name="Activity",exact=True).click()
                expect(task.locator("h3")).to_have_text(["In progress","Completed"])
                active=task.get_by_role("region",name="In progress")
                completed=task.get_by_role("region",name="Completed")
                expect(active.get_by_role("button")).to_have_count(1)
                expect(completed.get_by_role("button")).to_have_count(2)
                row=active.get_by_role("button",name=LONG_TITLE,exact=True)
                expect(row).to_have_attribute("data-status","scheduled")
                expect(row).to_contain_text("Scheduled · Next run")
                expect(completed.get_by_role("button",name="Completed reminder fixture")).to_have_attribute("data-status","completed")
                expect(completed.locator("[data-lookup-id]")).to_have_count(1)
                for clutter in ("By status","Schedule a task","Draft email","Recent activity","Reply completed"):
                    expect(pane).not_to_contain_text(clutter)
                expect(pane.locator("select")).to_have_count(0)
                assert row.locator(".profile-task-title").evaluate("(e)=>e.scrollWidth>e.clientWidth && getComputedStyle(e).textOverflow==='ellipsis'")
                assert row.evaluate("(e)=>{const b=e.getBoundingClientRect(), m=e.querySelector('.profile-task-marker').getBoundingClientRect();return b.height>=44&&b.right<=innerWidth+.5&&m.right<b.right;}")
                desc=row.get_attribute("aria-describedby")
                assert desc and pane.locator("#"+desc).count()==1
                if not mobile:
                    width=p.locator("#call-panel").bounding_box()["width"]
                    assert abs(width-340)<=1.5,(w,width)
                proof=os.getenv("TOD_ACTIVITY_REFERENCE_PROOF")
                if proof:
                    path=Path(proof);path.mkdir(parents=True,exist_ok=True)
                    p.screenshot(path=str(path/f"{w}-{theme}-activity.png"),animations="disabled")
                row.focus();row.press("Enter")
                detail=p.get_by_role("dialog",name=LONG_TITLE)
                expect(detail).to_be_visible()
                p.evaluate("loadProfileTasks()") # refresh cannot lose the focused task after closing its inspector
                expect(detail).to_be_visible()
                detail.get_by_role("button",name="Close",exact=True).click()
                expect(row).to_be_focused()
                # A paused reminder or failed lookup isn't falsely shown in Completed.
                post("/api/tasks",{"action":"toggle","id":long["id"],"enabled":False})
                with patch("app.find_sources",return_value=[]):
                    post("/api/chat",{"message":QUERY,"voice":{"session":str(uuid4()),"turn":str(uuid4())},"threadId":"dot"})
                p.get_by_role("tab",name="Activity",exact=True).click()
                expect(task.locator("h3")).to_have_text(["Paused","Completed"])
                expect(task.get_by_role("region",name="Paused").get_by_role("button",name=LONG_TITLE)).to_have_attribute("data-status","paused")
                expect(task.get_by_role("region",name="Completed").locator('[data-status="no sources returned"]')).to_have_count(1)
                assert not errors and not external,(errors,external)
                ctx.close()
                print(f"PASS {w}×{h} {theme}: clean default groups, actual scheduled/completed/lookup data, explicit paused/empty lookup status, ellipsis, keyboard and inspector bounds",flush=True)
            browser.close()
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
