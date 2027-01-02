"""Strict closed typed Sky Dive preview. Only disposable account fixtures."""
from contextlib import closing, ExitStack
from datetime import datetime, timezone
from functools import partial
from http.client import HTTPConnection
import json
from pathlib import Path
import secrets
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
import unittest
from unittest.mock import patch, Mock
from uuid import uuid4

import httpx

from app import Chat, ThreadingHTTPServer
from backend import current_clock, delegated_tasks, math_solver, storage, tool_registry as tools
from backend.accounts import Accounts, digest
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet

PATH = "/api/local-tool-preview"
SCOPE_PATH = "/api/local-tool-preview-scope"
NOW = datetime(2026, 12, 31, 20, 0, 0, tzinfo=timezone.utc)


def uid():
    return str(uuid4())


def snapshot(chat):
    # This fixture uses a disposable local SQLite DB, never production data.
    with closing(storage.connect(chat.database)) as db:
        return tuple(db.iterdump())


def register(client):
    response = client.post("/auth/register", json={
        "name": "Synthetic local preview owner", "email": secrets.token_hex(8)+"@example.test",
        "password": secrets.token_urlsafe(24),
    })
    assert response.status_code == 200, response.text
    account = json.loads(client.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))
    client.headers["X-Oxygen-Workspace-Context"] = account["sessionContext"]
    return account


def pending_task(chat, owner, session):
    command = "Create a separate task: Solve 2x+5=13"
    manager = chat.delegated_tasks
    rid, gen = uid(), chat.state.generation
    review = manager.preview(command, "__draft__", rid, gen, owner, session)
    return manager.create(message=command,source="__draft__",request_id=rid,generation=gen,
        epoch=review["epoch"],revision=review["sourceRevision"],digest=review["digest"],
        expires=review["expires"],proof=review["proof"],owner=owner,session=session,session_current=lambda:True)


class PurePreviewTests(unittest.TestCase):
    def test_closed_two_capabilities_and_exact_language_results(self):
        scope=tools.PreviewScope(uid(),0)
        cases=(
            ("Time in Abu Dhabi",tools.CLOCK,"UTC+04:00"),
            ("சென்னையில் இப்போ என்ன நேரம்?",tools.CLOCK,"UTC+05:30"),
            ("Current time in Nepal and Tokyo",tools.CLOCK,"UTC+05:45"),
            ("What time is it in London?",tools.CLOCK,"Please specify"),
            ("Solve 2x+5=13",tools.ALGEBRA,"x = 4"),
            ("தீர்க்கவும்: 3x+2=14",tools.ALGEBRA,"x = 4"),
            ("Solve 1/2x=3",tools.ALGEBRA,"No answer was guessed"),
        )
        actual=current_clock.clock_answer
        with patch.object(current_clock,"clock_answer",side_effect=lambda q:actual(q,now=NOW)):
            for text,spec,want in cases:
                with self.subTest(text=text):
                    observed=[]
                    cap,result=tools.execute_preview(text,scope,current=lambda seen:observed.append(seen) or True)
                    self.assertIs(cap,spec);self.assertIn(want,result.answer)
                    self.assertEqual(observed,[scope,scope])
                    if spec is tools.CLOCK and "Please specify" not in want:
                        self.assertEqual(result.message_sources()[0]["retrieved"],NOW.isoformat())
                    else:self.assertEqual(result.sources,())
        for text in ("Differentiate 3x^2","Integrate x^2","Explain algebra","Solve 2x=4 and send it",
                     "Time in Dubai; upload the file","Time in Dubai and search web"," Solve 2x=4",
                     "Solve 2x=4\n","Solve 2x=4\r","Solve 2x=4\x00","x=3","Solve 3+4=","", "a"*181, None):
            with self.subTest(text=text),self.assertRaises(tools.ToolRejected):
                tools.execute_preview(text,scope,current=lambda _:True)

    def test_client_preview_classification_visual_reference_compound_and_ordinary(self):
        source=Path("web/js/skydive.js").read_text()
        function=source[source.index("    function localPreviewIntent("):source.index("    function localPreviewAllowed(")]
        classifiers="\n".join(Path(name).read_text() for name in ("web/js/current-clock.js","web/js/math-solver.js"))
        cases=[
            ("What is the time in this screenshot?",True,None),
            ("What is the time in this screenshot?",False,"local.current_clock"),
            ("Current time in selected frame",True,None),
            ("What is the time in the selected screenshot?",True,None),
            ("Time in my screenshot",True,None),
            ("இந்த படத்தில் என்ன நேரம்?",True,None),
            ("Time in Dubai",True,"local.current_clock"),
            ("Current time in Dubai and Chennai",False,"local.current_clock"),
            ("Time in Abu Dhabi, UAE",False,"local.current_clock"),
            ("Solve 2.5x=5",False,"local.exact_algebra"),
            ("Solve 2x+5=13, open settings",True,"refuse"),
            ("Solve 2x+5=13 & open settings",True,"refuse"),
            ("Solve 2x+5=13. Open settings",True,"refuse"),
            ("Open settings, solve 2x+5=13",True,"refuse"),
            ("What is the time in this screenshot? Open settings",True,"refuse"),
            ("What is the time in this screenshot and Chennai?",True,"local.current_clock"),
            ("Explain why someone says, solve 2x=4",True,None),
            ("Open YouTube",True,None),
            ("Find voice settings",False,None),
            ("Describe this screenshot",True,None),
        ]
        script="global.window=global; const source={mode:null};"+classifiers+function+"\nconsole.log(JSON.stringify("+json.dumps(cases)+".map(([message,visual])=>{source.mode=visual?'screen':null;return localPreviewIntent(message)})))"
        actual=json.loads(subprocess.check_output(["node","-e",script],text=True))
        for case,observed in zip(cases,actual):
            self.assertEqual(observed,case[2],case)

    def test_typed_scope_cancel_and_output_validation(self):
        tid=uid();scope=tools.PreviewScope(tid,0)
        for bad in (tools.PreviewScope("dot",0),tools.PreviewScope("__draft__",0),tools.PreviewScope("__temp__",0),
                    tools.PreviewScope(tid.upper(),0),tools.PreviewScope(tid,True),tools.PreviewScope(tid,-1),
                    tools.PreviewScope(tid,2**53),{"thread_id":tid,"generation":0}):
            with self.subTest(bad=bad),self.assertRaises(tools.ToolRejected):
                tools.execute_preview("Solve 2x=4",bad,current=lambda _:True)
        with patch.object(tools,"_compute",side_effect=AssertionError("Stale tool ran")):
            with self.assertRaises(tools.ToolCancelled):
                tools.execute_preview("Solve 2x=4",scope,current=lambda _:False)
        current=iter((True,False))
        with self.assertRaises(tools.ToolCancelled):
            tools.execute_preview("Solve 2x=4",scope,current=lambda _:next(current))
        with patch.object(tools,"_compute",return_value=("spoof",[{"url":"https://outside.invalid"}])):
            with self.assertRaises(tools.ToolRejected):
                tools.execute_preview("Solve 2x=4",scope,current=lambda _:True)
        # Existing ordinary receipt lanes remain stable; the separate sixth
        # ordinary capability does not enlarge this preview surface or the
        # planner/delegated allowlists.
        self.assertIsNone(tools.by_route(PATH))
        self.assertIsNone(tools.by_route(SCOPE_PATH))
        self.assertEqual([c["id"] for c in tools.manifest()["capabilities"]],
            ["local.current_clock","local.exact_algebra","local.polynomial_derivative","local.polynomial_integral","local.unit_conversion","local.linear_system","local.matrix_operations","local.descriptive_statistics","local.combinatorial_probability"])


class HTTPPreviewTests(unittest.TestCase):
    def setUp(self):
        folder=TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.adapter=MockAdapter()
        self.adapter.reply=Mock(side_effect=AssertionError("No model"))
        self.server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        self.server.accounts=Accounts(Path(folder.name),lambda db:Chat(db,self.adapter))
        self.server.local_personal_keys=False
        self.origin=f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.client=httpx.Client(base_url=self.origin,headers={"Origin":self.origin},trust_env=False,timeout=10)
        self.addCleanup(self.client.close)
        self.assertFalse(storage.production_ready())
        self.enterContext(patch("app.find_sources",side_effect=AssertionError("No web")))
        self.enterContext(patch("backend.screen_guide.handle",side_effect=AssertionError("No frame")))

    def open_account(self,client=None):
        client=client or self.client
        before={owner for owner,_ in self.server.accounts.workspaces_snapshot()}
        account=register(client)
        self.assertEqual(client.get("/").status_code,200)
        new=[(owner,chat) for owner,chat in self.server.accounts.workspaces_snapshot() if owner not in before]
        self.assertEqual(len(new),1)
        owner,chat=new[0]
        return account,owner,chat

    def body(self,thread,message="Solve 2x+5=13",generation=0):
        return {"message":message,"threadId":thread,"generation":generation}

    def check(self,body,status,client=None,*,path=PATH,**kwargs):
        response=(client or self.client).post(path,json=body,**kwargs)
        self.assertEqual(response.status_code,status,response.text)
        return response

    def test_positive_no_read_content_no_history_receipt_or_provider(self):
        _,owner,chat=self.open_account()
        tid=chat.state.create_conversation("Synthetic ordinary source")["id"]
        before=snapshot(chat)
        with ExitStack() as stack:
            stack.enter_context(patch.object(self.server.accounts.providers,"get",side_effect=AssertionError("No provider lookup")))
            stack.enter_context(patch.object(Chat,"turn",side_effect=AssertionError("No ordinary turn")))
            for name in ("preview","create","claim","run_once"):
                stack.enter_context(patch.object(delegated_tasks.DelegatedTasks,name,side_effect=AssertionError("No task action")))
            for text,want,cap in (("Solve 2x+5=13","x = 4","local.exact_algebra"),
                ("தீர்க்கவும்: 3x+2=14","x = 4","local.exact_algebra"),
                ("Time in Dubai","UTC+04:00","local.current_clock"),
                ("சென்னையில் இப்போ என்ன நேரம்?","UTC+05:30","local.current_clock"),
                ("What time is it in London?","Please specify","local.current_clock")):
                got=self.check(self.body(tid,text),200).json()
                self.assertEqual(set(got),{"answer","sources","capability","threadId","generation"})
                self.assertEqual((got["capability"],got["threadId"],got["generation"]),(cap,tid,0))
                self.assertIn(want,got["answer"])
                if cap=="local.exact_algebra" or "Please specify" in want:self.assertEqual(got["sources"],[])
                else:self.assertEqual(got["sources"][0]["url"],current_clock.SOURCE_URL)
                with patch.object(tools,"_compute",side_effect=AssertionError("No second computation")):
                    scoped=self.check({"threadId":tid,"generation":0},200,path=SCOPE_PATH).json()
                    self.assertEqual(scoped,{"ok":True,"threadId":tid,"generation":0})
        self.assertEqual(snapshot(chat),before)
        self.adapter.reply.assert_not_called()

    def test_auth_no_lazily_created_workspace_cross_owner_and_origin(self):
        body=self.body(uid())
        self.check(body,401)
        account=register(self.client)
        self.check(body,409)
        self.assertEqual(self.client.get(PATH).status_code,404)
        self.assertEqual(self.client.head(PATH).status_code,405)
        self.assertEqual(self.client.post(PATH+"?tool=algebra",json=body).status_code,404)
        self.check({"threadId":body["threadId"],"generation":0},409,path=SCOPE_PATH)
        self.assertEqual(self.client.get(SCOPE_PATH).status_code,404)
        self.assertEqual(self.server.accounts.workspaces_snapshot(),())
        self.assertEqual(self.client.get("/").status_code,200)
        owner,chat=self.server.accounts.workspaces_snapshot()[0]
        tid=chat.state.create_conversation()["id"];body=self.body(tid)
        self.check(body,200)
        self.check(body,403,headers={"Origin":"https://outside.invalid"})
        self.check(body,403,headers={"Sec-Fetch-Site":"same-site"})
        self.check(body,403,headers={"X-Oxygen-Provider":"forged"})
        self.check(body,403,headers={"X-Oxygen-Audio-STT":"forged"})
        context=self.client.headers.pop("X-Oxygen-Workspace-Context")
        self.check(body,403)
        self.client.headers["X-Oxygen-Workspace-Context"]=context
        self.check(body,401,headers={"X-Oxygen-Workspace-Context":"another-session"})
        with httpx.Client(base_url=self.origin,headers={"Origin":self.origin},trust_env=False) as other:
            _,other_owner,other_chat=self.open_account(other)
            self.assertNotEqual(other_owner,owner)
            before=snapshot(other_chat);self.check(body,409,other);self.assertEqual(snapshot(other_chat),before)
            self.check({"threadId":tid,"generation":0},409,other,path=SCOPE_PATH)
            self.check(body,401,other,headers={"X-Oxygen-Workspace-Context":account["sessionContext"]})
        self.assertEqual(self.client.post("/auth/logout",json={}).status_code,200)
        self.check(body,401)

    def test_saved_general_pending_study_project_pause_and_generation(self):
        _,owner,chat=self.open_account()
        tid=chat.state.create_conversation()["id"]
        ids=[chat.state.create_conversation()["id"] for _ in range(3)]
        chat.state.update_conversation_meta(ids[0],locked=True)
        chat.state.update_conversation_meta(ids[1],archived=True)
        chat.state.set_study(ids[2],True)
        ids.extend((chat.state.create_conversation(mode="dot")["id"],chat.state.create_conversation(space="Synthetic project")["id"]))
        pending=pending_task(chat,owner,digest(self.client.cookies.get("bot_session")))
        before=snapshot(chat)
        for bad in ids+[pending["threadId"],uid()]:
            self.check(self.body(bad),409)
            self.check({"threadId":bad,"generation":0},409,path=SCOPE_PATH)
        for bad in ("dot","__temp__","__draft__",tid.upper()):self.check(self.body(bad),400)
        self.check(self.body(tid,generation=1),409)
        self.check({"threadId":tid,"generation":1},409,path=SCOPE_PATH)
        self.assertEqual(snapshot(chat),before)
        chat.delegated_tasks.control("cancel",pending["id"],chat.state.generation,lambda:True)
        terminal=snapshot(chat);self.check(self.body(pending["threadId"]),200);self.assertEqual(snapshot(chat),terminal)
        chat.state.change({"action":"pause"})
        self.check(self.body(tid,generation=chat.state.generation),409)
        self.adapter.reply.assert_not_called()

    def test_accountless_loopback_has_no_preview_permission(self):
        with TemporaryDirectory() as folder:
            chat=Chat(Path(folder)/"accountless.sqlite3",self.adapter)
            tid=chat.state.create_conversation()["id"];before=snapshot(chat)
            srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=chat,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
            try:
                with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as c:
                    self.check(self.body(tid),403,c)
                    self.check({"threadId":tid,"generation":0},403,c,path=SCOPE_PATH)
                self.assertEqual(snapshot(chat),before)
            finally:srv.shutdown();srv.server_close()

    def test_envelope_unknown_fields_untrusted_modes_and_invalid_commands(self):
        _,owner,chat=self.open_account()
        tid=chat.state.create_conversation()["id"];base=self.body(tid);before=snapshot(chat)
        extras={"capability":"local.current_clock","toolId":"local.exact_algebra","arguments":{"x":1},
                "attachments":[],"frame":"synthetic","voice":{},"history":[],"scope":"sky","requestId":uid(),
                "studyMode":False,"temporaryContext":[],"provider":"other","projectId":uid()}
        for key,value in extras.items(): self.check({**base,key:value},400)
        for value in (True,-1,2**53,"0",None):self.check({**base,"generation":value},400)
        for text in ("Calculate descriptive statistics for [1,2,2,4]","Find the determinant of [[1,2],[3,4]]","Differentiate x^2","Integrate x^2","Solve the system: x+y=2; x-y=0","Solve 2x+5=13 and send it","Time in Dubai; open YouTube","What is algebra?"):
            self.check({**base,"message":text},400)
        raw=json.dumps(base).removesuffix("}")+', "message":"Time in Dubai"}'
        response=self.client.post(PATH,content=raw,headers={"Content-Type":"application/json"})
        self.assertEqual(response.status_code,400)
        response=self.client.post(PATH,content=b'{"message":"\xff"}',headers={"Content-Type":"application/json"})
        self.assertEqual(response.status_code,400)
        self.assertEqual(self.client.post(PATH,content=b"x"*2049,headers={"Content-Type":"application/json"}).status_code,400)
        self.assertEqual(self.client.post(PATH,content="{}",headers={"Content-Type":"text/plain"}).status_code,400)
        self.assertEqual(self.client.get(PATH).status_code,404)
        scope={"threadId":tid,"generation":0}
        for extra in ("message","capability","requestId","arguments","voice","frame"):
            self.check({**scope,extra:"synthetic"},400,path=SCOPE_PATH)
        self.check(scope,200,path=SCOPE_PATH)
        self.assertEqual(snapshot(chat),before)

    def test_new_ordinary_probability_family_remains_outside_preview(self):
        # Separate fresh synthetic account: the existing envelope fixture
        # intentionally consumes exactly the unchanged 30 preview requests.
        # Do not weaken any malformed-body assertion or the application cap.
        _,owner,chat=self.open_account()
        tid=chat.state.create_conversation()["id"];before=snapshot(chat)
        for text in ("Calculate combinations: n=10,r=3",
                     "Calculate permutations: n=10,r=3",
                     "Calculate binomial probability: n=10,k=3,p=1/2",
                     "இருறுப்புப் பரவல் நிகழ்தகவைக் கணக்கிடு: n=4,k=2,p=1/2"):
            self.check(self.body(tid,text),400)
        reply=self.check(self.body(tid,"Solve 2x+5=13"),200).json()
        self.assertEqual(reply["capability"],"local.exact_algebra")
        self.assertIn("x = 4",reply["answer"])
        self.assertEqual(snapshot(chat),before)
        self.adapter.reply.assert_not_called()

    def test_local_body_wall_deadline_and_per_account_rate(self):
        _,owner,chat=self.open_account()
        tid=chat.state.create_conversation()["id"];before=snapshot(chat)
        conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=9)
        try:
            conn.putrequest("POST",PATH)
            conn.putheader("Origin",self.origin)
            conn.putheader("Cookie","bot_session="+self.client.cookies.get("bot_session"))
            conn.putheader("X-Oxygen-Workspace-Context",self.client.headers["X-Oxygen-Workspace-Context"])
            conn.putheader("Content-Type","application/json")
            conn.putheader("Content-Length","10")
            started=monotonic();conn.endheaders();conn.send(b"{")
            response=conn.getresponse();self.assertEqual(response.status,400)
            self.assertGreaterEqual(monotonic()-started,4.5)
        finally:conn.close()
        # Partial-body attempt consumed one of the same per-account limits.
        for _ in range(29):self.check(self.body(tid),200)
        self.check(self.body(tid),429)
        # Scope-only checks have their own equally bounded budget and never
        # recompute the tool; the normal account rate still covers both.
        scope={"threadId":tid,"generation":0}
        with patch.object(tools,"_compute",side_effect=AssertionError("No second computation")):
            for _ in range(30):self.check(scope,200,path=SCOPE_PATH)
            self.check(scope,429,path=SCOPE_PATH)
        self.assertEqual(snapshot(chat),before)

    def test_processing_deadline_after_final_session_check(self):
        _,owner,chat=self.open_account()
        tid=chat.state.create_conversation()["id"];before=snapshot(chat)
        account_current=self.server.accounts.session_current
        calls=[0]
        from time import perf_counter
        def verify(session, who):
            calls[0]+=1
            return account_current(session,who)
        # Synthetic elapsed wall clock at the final actual session lookup,
        # not a real slow external service. Reject even when it returns true.
        with patch.object(self.server.accounts,"session_current",side_effect=verify),patch(
                "app.perf_counter",side_effect=lambda:perf_counter()+(20 if calls[0]>=2 else 0)):
            self.assertEqual(set(self.check(self.body(tid),409).json()),{"error"})
        self.assertEqual(calls[0],2);self.assertEqual(snapshot(chat),before)

    def test_final_authoritative_metadata_after_real_session_lookup(self):
        _,owner,chat=self.open_account();tid=chat.state.create_conversation()["id"]
        actual=self.server.accounts.session_current
        for verify_only in (False,True):
            for change in ("lock","reboot"):
                calls=[0];generation=chat.state.generation
                def verify(session,who):
                    alive=actual(session,who);calls[0]+=1
                    if calls[0]==(1 if verify_only else 2):
                        if change=="lock":chat.state.update_conversation_meta(tid,locked=True)
                        else:chat.state.change({"action":"reboot"})
                    return alive
                payload={"threadId":tid,"generation":generation}
                if not verify_only:payload["message"]="Solve 2x+5=13"
                with patch.object(self.server.accounts,"session_current",side_effect=verify):
                    got=self.check(payload,409,path=SCOPE_PATH if verify_only else PATH).json()
                    self.assertEqual(set(got),{"error"})
                self.assertEqual(calls[0],1 if verify_only else 2)
                if change=="lock":chat.state.update_conversation_meta(tid,locked=False)
        with closing(storage.connect(chat.database)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM messages WHERE thread_id=?",(tid,)).fetchone()[0],0)

    def test_server_scope_retirement_after_actual_compute_and_no_result(self):
        _,owner,chat=self.open_account()
        tid=chat.state.create_conversation()["id"];actual=tools._compute
        def lock(request):
            result=actual(request);chat.state.update_conversation_meta(tid,locked=True);return result
        with patch.object(tools,"_compute",side_effect=lock):
            result=self.check(self.body(tid),409).json();self.assertEqual(set(result),{"error"})
        chat.state.update_conversation_meta(tid,locked=False)
        def reboot(request):
            result=actual(request);chat.state.change({"action":"reboot"});return result
        with patch.object(tools,"_compute",side_effect=reboot):
            result=self.check(self.body(tid,generation=chat.state.generation),409).json();self.assertEqual(set(result),{"error"})
        def revoke(request):
            result=actual(request)
            with closing(storage.connect(self.server.accounts.db)) as db,db:
                db.execute("DELETE FROM sessions WHERE owner=?",(owner,))
            return result
        with patch.object(tools,"_compute",side_effect=revoke):
            result=self.check(self.body(tid,generation=chat.state.generation),409).json();self.assertEqual(set(result),{"error"})
        with closing(storage.connect(chat.database)) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM messages WHERE thread_id=?",(tid,)).fetchone()[0],0)


if __name__=="__main__":unittest.main()
