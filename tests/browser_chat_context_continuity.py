"""Acceptance-only synthetic Chat context contract; actual browser, no upstream.

No live audio, task creation, model downloads, or real user/account data. A
synthetic stored completed-call pair tests absence from typed context and the
existing reviewed ordinary task-draft copy (not actual call/mic quality).
"""
import copy,json,os,secrets,sqlite3,unittest
from datetime import datetime,timezone
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
import httpx
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest,workspace_context
from backend import deepseek_byok as bounds,gemini_context,providers
from backend.delegated_tasks import TaskPump
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.test_deepseek_byok import stream
from tests.test_tod_task_handoff import uid,end
from tests.test_unified_provider_keys import discover,selection
from tests import test_shared_main_chat as shared_prior

A="Fixture alpha sapphire witness"
B="Fixture unrelated ordinary cedar witness"
PROJECT="Fixture unrelated project orchid witness"
TEMP="Fixture temporary maple witness"
FOREIGN="Fixture different owner indigo witness"
VOICE="Fixture completed voice coral witness"
PARTIAL="Fixture unfinished voice amber witness"
TOD_USER="Solve 13x=221"
TOD_ASSISTANT="Fixture saved voice assistant scarlet witness"
LOCAL_FOLLOW="Fixture alpha continued question"
DEFAULT="Fixture provider current message"
CONSENTED="Fixture provider explicitly shared chat"
TASK_DRAFT="Create a separate task: Solve 13x=221"
EXCLUDED=(B,PROJECT,TEMP,FOREIGN,VOICE,PARTIAL,TOD_USER,TOD_ASSISTANT)

class CaptureAdapter(MockAdapter):
    def __init__(self,calls):self.calls=calls
    def status(self):return {"ready":True,"message":"Synthetic captured local context fixture"}
    def reply(self,messages,**options):
        self.calls.append({"messages":copy.deepcopy(messages),"instructions":options.get("instructions",""),
                           "memory":copy.deepcopy(options.get("memory",[]))})
        return super().reply(messages,**options)

def account_id(server,email):
    with sqlite3.connect(server.accounts.db) as db:return db.execute("SELECT id FROM accounts WHERE email=?",(email,)).fetchone()[0]

def register(ctx,origin,email,password):
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic context fixture","email":email,"password":password})
    assert r.ok,r.text()

def login(ctx,origin,email,password):
    r=ctx.request.post(origin+"/auth/login",headers={"Origin":origin},data={"email":email,"password":password})
    assert r.ok,r.text()

def boot(page,origin,thread=None):
    page.goto(origin+("/?thread="+thread if thread else "/"),wait_until="domcontentloaded")
    page.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&window.account&&!workspaceThreadHistoryBlocked()")
    if thread:page.wait_for_function("id=>activeThreadId===id",arg=thread)

def typed(page,text,answer=None):
    field=page.locator("#message");send=page.locator("#send")
    field.fill(text);expect(send).to_be_enabled();send.click()
    page.wait_for_function("a=>!pendingTextTurns.size&&visibleMessages.some(m=>m.role==='assistant'&&m.content===a)",arg=answer or "Mock reply: "+text,timeout=20000)
    return page.evaluate("()=>activeThreadId")

def seed_stored_pair(workspace,thread,user,answer,*,local_tool=False):
    # Synthetic DB fixture, not a voice request; exact voice provenance on
    # selected source thread. The actual persisted context/call readers
    # (not mock selectors) must make the later boundary decision.
    sid,turn=uid(),uid()
    stamp=datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(workspace.database) as db:
        for role,content in (("user",user),("assistant",answer)):
            db.execute("INSERT INTO messages(role,content,voice_session,voice_turn,thread_id,created_at,local_voice_tool) VALUES(?,?,?,?,?,?,?)",
                       (role,content,sid,turn,thread,stamp,int(local_tool)))
    return sid,turn

def seed_calls(workspace,thread):
    sid,turn=seed_stored_pair(workspace,thread,VOICE,"Stored voice reply coral witness")
    workspace.state.record_call_end(dict(session=sid,generation=workspace.state.generation,duration=8,voice=1,typed=0,threadId=thread,completedVoiceTurns=[]))
    part_sid,part_turn=uid(),uid()
    workspace.state.record_call_end(dict(session=part_sid,generation=workspace.state.generation,duration=2,voice=0,typed=0,threadId=thread,
        completedVoiceTurns=[],interrupted={"turn":part_turn,"user":PARTIAL,"assistant":"Unfinished synthetic partial response"}))
    tod,selected=seed_stored_pair(workspace,"dot",TOD_USER,TOD_ASSISTANT)
    workspace.state.record_call_end(end(tod,[selected],completedVoiceTurns=[]))
    transcript=workspace.state.call_transcript(tod,allow_task_handoff=True)
    assert transcript["ended"] and [m["content"] for m in transcript["messages"] if m.get("taskHandoff") is True]==[TOD_USER]
    return tod

def run(browser,width,height):
    with TemporaryDirectory() as tmp:
        calls=[];outside=[];forbidden=[];errors=[];provider_prompts=[]
        adapter=CaptureAdapter(calls)
        srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        srv.accounts=Accounts(Path(tmp)/"accounts",lambda db:Chat(db,adapter));srv.local_personal_keys=True;srv.local_text_byok=True
        origin=srv.accounts.origin=f"http://127.0.0.1:{srv.server_port}"
        # The fixture's explicit handoff policy is available for review;
        # never start a worker, create a task, invoke voice or use a provider.
        srv.delegated_task_pump=TaskPump(srv.accounts,lambda:True)
        Thread(target=srv.serve_forever,daemon=True).start()
        contexts=[]
        def ctx():
            c=browser.new_context(viewport={"width":width,"height":height},service_workers="block")
            contexts.append(c)
            def guard(r):
                req=r.request;url=req.url
                if not url.startswith(origin+"/"):outside.append("external");return r.abort()
                if req.method=="POST" and url.removeprefix(origin) in ("/api/attachments","/api/transcribe","/api/tts","/api/call-end","/api/skydive","/api/delegated-tasks"):
                    forbidden.append(url.removeprefix(origin));return r.abort()
                r.continue_()
            c.route("**/*",guard);return c
        def page(c):
            p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));return p
        password=secrets.token_urlsafe(20);email="context-owner@example.test"
        try:
            first=ctx();register(first,origin,email,password);p=page(first);boot(p,origin)
            owner=account_id(srv,email);workspace=dict(srv.accounts.workspaces_snapshot())[owner]
            workspace.state.update_config({"auto_memory":"0","ui_prefs_patch":{"memory":False,"customInstructionsEnabled":False,"onlineResearch":False}})
            p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
            count=len(calls);thread=typed(p,A);assert thread!="__draft__" and len(calls)==count+1
            assert calls[-1]["messages"]==[{"role":"user","content":A}]
            other=workspace.state.create_conversation(title="Synthetic unrelated ordinary")["id"]
            boot(p,origin,other);typed(p,B)
            project=workspace.state.create_conversation(title="Synthetic unrelated project",space="Context fixture space")["id"]
            boot(p,origin,project);typed(p,PROJECT)
            p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'&&!input.disabled")
            typed(p,TEMP)
            tod=seed_calls(workspace,thread)
            # Genuinely distinct local sign-in for the same owner. No reuse
            # of the original account's browser/session identity.
            second=ctx();login(second,origin,email,password)
            first_cookie=next(c["value"] for c in first.cookies() if c["name"]=="bot_session")
            second_cookie=next(c["value"] for c in second.cookies() if c["name"]=="bot_session")
            assert first_cookie!=second_cookie
            q=page(second);boot(q,origin,thread)
            expect(q.locator("#messages")).to_contain_text(A)
            assert VOICE not in q.locator("#messages").inner_text() and PARTIAL not in q.locator("#messages").inner_text()
            count=len(calls);typed(q,LOCAL_FOLLOW);assert len(calls)==count+1
            prompt=calls[-1]
            assert [(m["role"],m["content"]) for m in prompt["messages"]]==[("user",A),("assistant","Mock reply: "+A),("user",LOCAL_FOLLOW)],prompt
            assert not any(x in json.dumps(prompt,ensure_ascii=False) for x in EXCLUDED)
            assert not prompt["memory"]
            # Other owner opens the exact saved UUID: authenticated route
            # denies metadata/history; no canary leak or provider call.
            third=ctx();register(third,origin,"context-other@example.test",secrets.token_urlsafe(20));z=page(third)
            count=len(calls);z.goto(origin+"/?thread="+thread,wait_until="domcontentloaded")
            # Existing authenticated route returns to the other owner's
            # safe new draft with an explicit unavailable notice.
            expect(z.locator("#turn-status")).to_have_text("Conversation is unavailable.")
            z.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
            assert A not in z.locator("#messages").inner_text() and len(calls)==count
            foreign_cookie=next(c["value"] for c in third.cookies() if c["name"]=="bot_session")
            denied=third.request.get(origin+"/api/history?thread="+thread+"&route=1",headers={"X-Oxygen-Workspace-Context":workspace_context(foreign_cookie)})
            assert denied.status in (403,404,409) and A not in denied.text(),denied.status
            typed(z,FOREIGN);assert calls[-1]["messages"]==[{"role":"user","content":FOREIGN}]
            # Existing reviewed completed saved TOD handoff remains separate.
            # Explicit copy only; do not press task Send/create or start voice.
            count=len(calls);boot(q,origin,"dot")
            saved_call=q.locator(f'[data-call-session="{tod}"]');expect(saved_call).to_be_visible();saved_call.click()
            handoff=q.locator("[data-call-task-handoff]");expect(handoff).to_have_count(1);handoff.click()
            dialog=q.get_by_role("dialog",name="Review saved call task draft",exact=True)
            expect(dialog).to_be_visible();expect(dialog.get_by_label("Edit the task request")).to_have_value(TASK_DRAFT)
            dialog.get_by_role("button",name="Copy to ordinary task draft",exact=True).click()
            q.wait_for_function("()=>activeThreadId==='__draft__'&&input.value===\""+TASK_DRAFT+"\"")
            expect(q.locator("#message")).to_have_value(TASK_DRAFT)
            expect(q.locator("#send")).to_have_attribute("aria-describedby","delegated-task-recipient-description")
            assert len(calls)==count and not forbidden
            q.locator("#message").fill("")
            # Same owner second login explicitly connects a synthetic direct
            # typed provider, not copied from the other browser/session.
            key="synthetic-context-acceptance-key"
            headers={"Origin":origin,"X-Oxygen-Workspace-Context":workspace_context(second_cookie)}
            with patch.object(providers,"discover",return_value=("gemini-3.5-flash-lite",)):
                r=second.request.post(origin+"/api/provider",headers=headers,data=discover("gemini-typed",key))
                assert r.ok,r.text()
                r=second.request.post(origin+"/api/provider",headers=headers,data=selection(r.json()["pending"]))
                assert r.ok,r.text()
            revision=r.json()["personal"]["revision"]
            # Intercept the actual adapter HTTP transport fully in local
            # MockTransport; never open a real provider connection.
            def upstream(req):
                assert req.url.host=="generativelanguage.googleapis.com" and req.method=="POST"
                assert req.headers["x-goog-api-key"]==key
                data=json.loads(req.content);assert set(data)=={"contents","generationConfig"}
                text=data["contents"][0]["parts"][0]["text"];provider_prompts.append(text)
                event={"candidates":[{"content":{"role":"model","parts":[{"text":"Synthetic typed provider reply"}]},"finishReason":"STOP"}]}
                return stream(("data: "+json.dumps(event)+"\n\n").encode(),content_type="text/event-stream")
            with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream),trust_env=False,follow_redirects=False)):
                boot(q,origin,thread)
                assert q.evaluate("()=>window.personalProvider?.revision")==revision
                consent=q.locator(".gemini-context-consent input");assert not consent.is_checked()
                typed(q,DEFAULT,"Synthetic typed provider reply")
                assert provider_prompts==[DEFAULT]
                q.locator("#attach").click();q.locator("#more-composer-tools").click()
                expect(consent).to_have_accessible_name("Share recent chat and selected file excerpts with Gemini")
                consent.check();q.locator("#message").click()
                expect(q.locator(".context-sharing-active")).to_be_visible()
                typed(q,CONSENTED,"Synthetic typed provider reply")
                assert len(provider_prompts)==2
                envelope=json.loads(provider_prompts[-1].removeprefix(gemini_context.HEADER))
                assert envelope["latestUser"]==CONSENTED and envelope["selectedFileExcerpts"]==[]
                assert [(r["role"],r["text"]) for r in envelope["recentChat"]]==[("user",A),("assistant","Mock reply: "+A),("user",LOCAL_FOLLOW),("assistant","Mock reply: "+LOCAL_FOLLOW),("user",DEFAULT),("assistant","Synthetic typed provider reply")]
                assert not any(x in provider_prompts[-1] for x in EXCLUDED)
                boot(q,origin,other);assert not consent.is_checked()
                # Other same-owner session never silently adopts the key or
                # the second session's thread-scoped provider consent.
                boot(p,origin,thread);assert p.evaluate("()=>!window.personalProvider")
            assert not outside and not forbidden and not errors,(outside,forbidden,errors)
            assert len(calls)==count
            print(f"PASS {browser.browser_type.name} {width}: distinct owned sessions exact nonvoice local context; foreign/project/Temporary/partial/voice excluded, reviewed saved TOD draft copy only, actual explicit bounded provider envelope vs default current-message-only, zero external/task/file/voice actions",flush=True)
        finally:
            for c in contexts:c.close()
            srv.delegated_task_pump.stop();srv.shutdown();srv.server_close()

if __name__=='__main__':
    # Existing real synthetic native shared-current-message-only selected
    # provider payload check: prior same-thread message explicitly excluded.
    result=unittest.TextTestRunner(verbosity=1).run(unittest.TestSuite([shared_prior.SharedMainChatTests("test_verified_main_current_only_and_foreign_thread")]))
    assert result.wasSuccessful()
    with sync_playwright() as pw:
        engine=os.getenv("CHAT_CONTEXT_ENGINE","chromium")
        options={"headless":True}
        custom=os.getenv("OXYGEN_TEST_"+engine.upper())
        if custom:options["executable_path"]=custom
        if engine=="chromium":options["args"]=["--disable-background-networking"]
        browser=getattr(pw,engine).launch(**options)
        try:
            for w,h in ((1363,936),(390,844)):run(browser,w,h)
        finally:browser.close()
