"""Real signed-in composer and visible separate task chat; synthetic local-only."""

import os
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic,sleep

from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.delegated_tasks import TaskPump
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet


COMMAND="Create a separate task: Solve 2x+5=13"


def exercise(browser,server,origin,width,engine):
    ctx=browser.new_context(viewport={"width":width,"height":844 if width==390 else 936},
                            has_touch=width==390,is_mobile=width==390,service_workers="block")
    outside=[];forbidden=[];errors=[];actions=[]
    def guard(route):
        r=route.request
        if not r.url.startswith(origin+"/"):
            outside.append("external");return route.abort()
        if r.method=="POST" and any(r.url.endswith(x) for x in ("/api/chat","/api/math-solve","/api/current-clock",
                "/api/attachments","/api/provider","/api/transcribe","/api/tts","/api/skydive","/api/shared-free-text",
                "/api/general-free-text/send")):
            forbidden.append("model or upload");return route.abort()
        if r.method=="POST" and r.url.endswith("/api/delegated-tasks"):
            data=r.post_data_json;actions.append(data["action"])
            assert "x-oxygen-provider" not in r.headers
        route.continue_()
    ctx.route("**/*",guard)
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
        data={"name":"Synthetic task fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert r.status==200,r.text()
    page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(origin,wait_until="domcontentloaded")
    page.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof window.routeDelegatedTask==='function'")
    assert not page.evaluate("()=>chatReady")
    field=page.locator("#message");send=page.get_by_role("button",name="Send message",exact=True)
    tap=lambda node:node.tap() if width==390 else node.click()
    field.fill(COMMAND);expect(send).to_be_enabled()
    expect(send).to_have_attribute("aria-describedby","delegated-task-recipient-description")
    tap(send)
    dialog=page.get_by_role("dialog",name="Review separate task")
    expect(dialog.get_by_text("Solve 2x+5=13",exact=True)).to_be_visible()
    assert dialog.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    tap(dialog.get_by_role("button",name="Cancel",exact=True))
    expect(dialog).to_have_count(0)
    expect(field).to_have_value(COMMAND)
    owner,workspace=server.accounts.workspaces_snapshot()[0]
    assert [x["id"] for x in workspace.state.list_conversations()]==["dot"]
    # Confirm the exact reviewed text; leave the pump stopped until page close.
    tap(send)
    expect(dialog.get_by_text("Solve 2x+5=13",exact=True)).to_be_visible()
    tap(dialog.get_by_role("button",name="Create task",exact=True))
    expect(dialog).to_have_count(0)
    page.wait_for_function("()=>activeThreadId!=='__draft__'&&activeThreadId!=='dot'&&visibleMessages.some(m=>m.role==='user'&&m.content==='Solve 2x+5=13')")
    cancelled_tid=page.evaluate("()=>activeThreadId")
    card=page.get_by_role("region",name="Separate task status")
    expect(card.get_by_role("status")).to_contain_text("Queued")
    expect(field).to_be_disabled()
    tap(card.get_by_role("button",name="Cancel task"))
    expect(card.get_by_role("status")).to_contain_text("Task cancelled")
    expect(field).to_be_enabled()
    assert workspace.delegated_tasks.status(cancelled_tid)["state"]=="cancelled"
    field.fill(COMMAND);tap(send)
    expect(dialog.get_by_text("Solve 2x+5=13",exact=True)).to_be_visible()
    tap(dialog.get_by_role("button",name="Create task",exact=True))
    expect(dialog).to_have_count(0)
    page.wait_for_function("prior=>activeThreadId!==prior&&activeThreadId!=='__draft__'&&visibleMessages.some(m=>m.role==='user'&&m.content==='Solve 2x+5=13')",arg=cancelled_tid)
    tid=page.evaluate("()=>activeThreadId")
    expect(card.get_by_role("status")).to_contain_text("Queued")
    expect(field).to_be_disabled()
    tap(card.get_by_role("button",name="Pause task"))
    expect(card.get_by_role("status")).to_contain_text("Task paused")
    tap(card.get_by_role("button",name="Resume task"))
    expect(card.get_by_role("status")).to_contain_text("Queued")
    assert workspace.delegated_tasks.status(tid)["state"]=="queued"
    assert len(workspace.state.list_conversations())==3
    # Close actual user page before one app-owned pump runs persisted work.
    page.close()
    server.delegated_task_pump.start()
    until=monotonic()+8
    while monotonic()<until and workspace.delegated_tasks.status(tid)["state"]!="completed":
        sleep(0.03)
    assert workspace.delegated_tasks.status(tid)["state"]=="completed"
    page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(origin+"/?thread="+tid,wait_until="domcontentloaded")
    page.wait_for_function("tid=>activeThreadId===tid&&visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('x = 4'))",arg=tid)
    expect(page.get_by_role("region",name="Separate task status").get_by_role("status")).to_contain_text("Task completed")
    assert page.evaluate("()=>visibleMessages.length")==2
    assert actions.count("create")==2 and actions.count("preview")==3
    assert not outside and not forbidden and not errors,(outside,forbidden,errors)
    ctx.close()
    print(f"PASS {engine} {width}: actual review/cancel/confirm, separate task cancel, persisted task chat, pause/resume, page close, server pump exact x=4, reopen; no model/upload/external.",flush=True)


def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        engine=os.getenv("DELEGATED_TASK_ENGINE","chromium")
        args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
        if custom:args["executable_path"]=custom
        if engine=="chromium":args["args"]=["--disable-background-networking"]
        browser=getattr(pw,engine).launch(**args)
        widths=[int(x) for x in os.getenv("DELEGATED_TASK_WIDTHS","1363,390").split(",")]
        try:
            for width in widths:
                adapter=Adapter(False)
                server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                server.accounts=Accounts(Path(tmp)/str(width),lambda path:Chat(path,adapter))
                server.local_personal_keys=False
                server.delegated_task_pump=TaskPump(server.accounts,lambda:True)
                origin=f"http://127.0.0.1:{server.server_port}"
                Thread(target=server.serve_forever,daemon=True).start()
                try:
                    exercise(browser,server,origin,width,engine)
                    assert adapter.calls==[]
                finally:
                    server.delegated_task_pump.stop();server.shutdown();server.server_close()
        finally:browser.close()


if __name__=="__main__":main()
