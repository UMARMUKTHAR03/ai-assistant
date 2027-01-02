"""Disposable account HTTP tests for the private calculator-only call."""
from contextlib import closing
from functools import partial
import json
import secrets
from tempfile import TemporaryDirectory
from pathlib import Path
from threading import Thread, Event
from time import monotonic
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4
import httpx

from app import Chat, ThreadingHTTPServer
from backend import local_tod_tools as pilot, storage, tool_registry as tools
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import register

def uid():return str(uuid4())

class LocalTODTests(TestCase):
    def setUp(self):
        folder=TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.adapter=MockAdapter()
        self.adapter.reply=Mock(side_effect=AssertionError("No model"))
        self.server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        self.server.accounts=Accounts(Path(folder.name),lambda db:Chat(db,self.adapter))
        self.server.local_personal_keys=False
        self.server.local_tod_tools=pilot.Pilot()
        self.origin=f"http://127.0.0.1:{self.server.server_port}"
        Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
        self.client,self.owner,self.chat=self.account()
        self.enterContext(patch("app.find_sources",side_effect=AssertionError("No web")))
        self.enterContext(patch("backend.screen_guide.handle",side_effect=AssertionError("No frame")))

    def account(self,language="en"):
        before={o for o,_ in self.server.accounts.workspaces_snapshot()}
        c=httpx.Client(base_url=self.origin,headers={"Origin":self.origin},trust_env=False,timeout=10)
        self.addCleanup(c.close);register(c)
        self.assertEqual(c.get("/").status_code,200)
        [(owner,chat)]=[(o,w) for o,w in self.server.accounts.workspaces_snapshot() if o not in before]
        chat.state.update_config({"ui_prefs_patch":{"sttEngine":"tinyasr","tinyAsrLanguage":language,"tinyAsrRememberModel":True}})
        return c,owner,chat

    def post(self,op,d,status=200,client=None,**kw):
        response=(client or self.client).post(pilot.PREFIX+op,json=d,**kw)
        self.assertEqual(response.status_code,status,response.text)
        return response.json()

    def start(self,session=None,language="en",generation=0,client=None):
        d=self.post("start",{"session":session or uid(),"generation":generation,"language":language,"consent":True},client=client)
        return {k:d[k] for k in ("session","generation","nonce")}

    def rows(self,chat=None):
        with closing(storage.connect((chat or self.chat).database)) as db:
            return db.execute("SELECT role,content,voice_session,voice_turn,local_voice_tool,client_turn FROM messages ORDER BY id").fetchall()

    def end_card(self,r,hints,**extra):
        return self.client.post("/api/call-end",json={"session":r["session"],"generation":r["generation"],"duration":12,
            "voice":len(hints),"typed":0,"threadId":"dot","completedVoiceTurns":hints,"handoffVoiceTurns":hints,**extra})

    def test_exact_two_turns_replay_history_end_no_recap_or_generic_reuse(self):
        self.assertFalse(storage.production_ready())
        r=self.start()
        self.post("scope",{**r,"turn":None})
        t1,t2=uid(),uid()
        a=self.post("turn",{**r,"turn":t1,"message":"Time in Abu Dhabi"})
        self.assertIn("UTC+04:00",a["answer"])
        self.assertEqual(a["capability"],tools.CLOCK.id)
        b=self.post("turn",{**r,"turn":t2,"message":"Solve 2x+5=13"})
        self.assertIn("x = 4",b["answer"])
        self.assertEqual(b["capability"],tools.ALGEBRA.id)
        with patch.object(tools,"_compute",side_effect=AssertionError("No recomputation")):
            self.assertEqual(self.post("turn",{**r,"turn":t2,"message":"Solve 2x+5=13"}),b)
            self.assertEqual(self.post("scope",{**r,"turn":t2}),{"ok":True,**b})
        self.post("turn",{**r,"turn":t2,"message":"Solve 2x=4"},409)
        self.post("turn",{**r,"turn":uid(),"message":"Explain the weather"},400)
        self.assertEqual(len(self.rows()),4)
        self.assertTrue(all(x[-2:]==(1,None) for x in self.rows()))
        self.assertEqual(self.chat.history("dot"),[])
        self.assertEqual(self.chat.state.call_transcript(r["session"])["messages"][3]["content"],b["answer"])
        # Ordinary same-call invocation blocked BEFORE any external lookup.
        self.client.post("/api/chat",json={"message":"What is the weather in Chennai?","threadId":"dot","voice":{"session":r["session"],"turn":uid()}})
        self.assertEqual(len(self.rows()),4)
        self.post("end",{k:r[k] for k in ("session","generation")})
        self.post("scope",{**r,"turn":t2},409)
        res=self.end_card(r,[t1,t2],typed=7,interrupted={"turn":uid(),"user":"not a real utterance"})
        self.assertEqual(res.status_code,200,res.text)
        transcript=self.chat.state.call_transcript(r["session"],allow_task_handoff=True)
        self.assertEqual(len(transcript["messages"]),4)
        self.assertEqual(sum(m.get("taskHandoff",False) for m in transcript["messages"]),2)
        self.assertEqual(res.json()["calls"][0]["voice"],2)
        self.assertEqual(res.json()["calls"][0]["typed"],0)
        self.assertIsNone(self.chat.state.next_call_recap())
        # Restart removes ephemeral nonce; durable marker still prevents
        # generic voice reuse, and no model recap can be queued.
        self.server.local_tod_tools=pilot.Pilot();self.chat.local_tool_call_guard=lambda sid:False
        self.post("scope",{**r,"turn":t2},409)
        self.client.post("/api/chat",json={"message":"Solve 2x=4","threadId":"dot","voice":{"session":r["session"],"turn":uid()}})
        self.assertEqual(len(self.rows()),4)
        self.assertEqual(self.adapter.reply.call_count,0)

    def test_auth_strict_scope_and_local_startup(self):
        self.assertTrue(pilot.permitted("127.0.0.1",{}))
        self.assertTrue(pilot.permitted("127.0.0.1",{"BOT_HOSTED":"1","BOT_ORIGIN":"http://127.0.0.1:8000"}))
        with patch.object(storage,"remote_enabled",return_value=True):self.assertFalse(pilot.permitted("127.0.0.1",{}))
        for bind,env in [("0.0.0.0",{}),("127.0.0.1",{"RENDER":"1"}),("127.0.0.1",{"OXYGEN_UNIFIED_ENTRY":"pilot"}),("127.0.0.1",{"BOT_EPHEMERAL":"1"}),("127.0.0.1",{"BOT_HOSTED":"1","BOT_ORIGIN":"https://example.test"})]:
            self.assertFalse(pilot.permitted(bind,env))
        other,_,_=self.account()
        r=self.start()
        d={**r,"turn":uid(),"message":"Solve 2x=4"}
        self.post("turn",d,409,other)
        self.post("turn",{**d,"nonce":"A"*43},409)
        self.post("turn",{**d,"generation":1},409)
        self.post("turn",{**d,"threadId":"dot"},400)
        self.post("turn",{**d,"frame":"forged"},400)
        self.post("turn",d,403,headers={"X-Forwarded-For":"127.0.0.1"})
        self.post("start",{"session":uid(),"generation":0,"language":"en","consent":True},409)
        self.post("scope",{**r,"turn":uid()},409)
        self.assertFalse(self.rows())
        self.server.local_tod_tools=None
        self.post("turn",d,404)

    def test_end_cancel_generation_lock_and_provider_races(self):
        r=self.start()
        real=tools._compute
        def cancel_during_compute(request):
            self.server.local_tod_tools.retire_call(self.owner,self.server.local_tod_tools.active[self.owner].session,self.chat,r["session"],r["generation"])
            return real(request)
        d={**r,"turn":uid(),"message":"Solve 2x=4"}
        with patch.object(tools,"_compute",side_effect=cancel_during_compute):self.post("turn",d,409)
        self.assertFalse(self.rows())
        r=self.start()
        t=uid()
        self.post("turn",{**r,"turn":t,"message":"Solve 3x=12"})
        # Same owner lock is authoritative even with valid session/token.
        with self.chat.state.lock, closing(storage.connect(self.chat.database)) as db,db:
            db.execute("UPDATE conversations SET locked=1 WHERE id='dot'")
        self.post("scope",{**r,"turn":t},409)
        self.post("turn",{**r,"turn":uid(),"message":"Solve 3x=12"},409)
        with self.chat.state.lock, closing(storage.connect(self.chat.database)) as db,db:
            db.execute("UPDATE conversations SET locked=0 WHERE id='dot'")
        self.post("scope",{**r,"turn":t},409) # unlock cannot resurrect
        r=self.start()
        # Explicit provider mutation retires the nonce, even disconnect.
        with self.server.local_tod_tools.provider_change(self.owner):
            self.post("scope",{**r,"turn":None},409)
            self.post("start",{"session":uid(),"generation":0,"language":"en","consent":True},409)
        self.post("scope",{**r,"turn":None},409)
        self.assertEqual(len(self.rows()),2)

    def test_tamil_late_scope_and_migration_default(self):
        c,_,chat=self.account("ta");r=self.start(language="ta",client=c)
        d={**r,"turn":uid(),"message":"தீர்க்கவும்: 3x+2=14"}
        self.assertIn("x = 4",self.post("turn",d,client=c)["answer"])
        with closing(storage.connect(chat.database)) as db,db:
            db.execute("INSERT INTO messages(role,content,thread_id) VALUES('user','legacy','dot')")
            self.assertEqual(db.execute("SELECT local_voice_tool FROM messages WHERE content='legacy'").fetchone()[0],0)
        recreated=Chat(chat.database,self.adapter)
        self.assertEqual(recreated.history("dot")[0]["content"],"legacy")
        with self.server.local_tod_tools.lock:
            self.server.local_tod_tools.active[next(o for o,w in self.server.accounts.workspaces_snapshot() if w is chat)].deadline=monotonic()-1
        self.post("scope",{**r,"turn":d["turn"]},409,client=c)

    def test_final_auth_then_generation_and_content_digest_fence(self):
        r=self.start();t=uid()
        self.post("turn",{**r,"turn":t,"message":"Solve 2x=4"})
        with self.chat.state.lock,closing(storage.connect(self.chat.database)) as db,db:
            db.execute("UPDATE messages SET content='changed fixture' WHERE voice_session=? AND role='assistant'",(r["session"],))
        self.post("scope",{**r,"turn":t},409)
        self.post("turn",{**r,"turn":t,"message":"Solve 2x=4"},409)
        self.post("end",{k:r[k] for k in ("session","generation")})
        r=self.start()
        actual=self.server.accounts.session_current
        def late_generation(*args,**kwargs):
            ok=actual(*args,**kwargs)
            self.chat.state.change({"action":"reboot"})
            return ok
        with patch.object(self.server.accounts,"session_current",side_effect=late_generation):
            self.post("turn",{**r,"turn":uid(),"message":"Solve 3x=12"},409)
        self.assertEqual(len(self.rows()),2)

    def test_legacy_sqlite_and_local_libsql_marker_migration(self):
        import sqlite3
        import libsql
        for name,connector in [("sqlite",lambda path:sqlite3.connect(path)),("libsql",lambda path:storage.Connection(libsql.connect(database=str(path))))]:
            with self.subTest(dialect=name),TemporaryDirectory() as tmp:
                path=Path(tmp)/"legacy.sqlite3";sid,turn=uid(),uid()
                with closing(connector(path)) as db,db:
                    db.execute("CREATE TABLE messages(id INTEGER PRIMARY KEY,role TEXT NOT NULL,content TEXT NOT NULL,voice_session TEXT,voice_turn TEXT)")
                    db.execute("INSERT INTO messages(role,content,voice_session,voice_turn) VALUES('user','legacy voice',?,?)",(sid,turn))
                with patch("backend.storage.connect",side_effect=connector):
                    chat=Chat(path,MockAdapter())
                    Chat(path,MockAdapter())
                    with closing(connector(path)) as db:
                        self.assertEqual(db.execute("SELECT local_voice_tool FROM messages").fetchone()[0],0)
                        self.assertFalse(pilot.marked(db,sid))
                        self.assertEqual(sum(r[1]=="local_voice_tool" for r in db.execute("PRAGMA table_info(messages)")),1)
                    self.assertEqual(chat.state.call_transcript(sid)["messages"][0]["content"],"legacy voice")
        self.assertFalse(storage.production_ready())

    def test_actual_logout_during_compute_no_commit(self):
        r=self.start();entered,release=Event(),Event();real=tools._compute;result=[]
        def held(request):
            entered.set()
            if not release.wait(8):raise AssertionError("fixture timed out")
            return real(request)
        d={**r,"turn":uid(),"message":"Solve 2x=4"}
        def send():
            result.append(self.client.post(pilot.PREFIX+"turn",json=d))
        with patch.object(tools,"_compute",side_effect=held):
            thread=Thread(target=send);thread.start()
            self.assertTrue(entered.wait(5))
            logout=self.client.post("/auth/logout",json={})
            self.assertEqual(logout.status_code,200)
            release.set();thread.join(8)
        self.assertFalse(thread.is_alive())
        self.assertEqual(result[0].status_code,409)
        self.assertFalse(self.rows())
        self.assertFalse(self.server.local_tod_tools.active)

    def test_actual_same_owner_sibling_end_active_and_retired_no_fabrication(self):
        # Two independent real cookies for the same synthetic owner, not
        # an injected owner argument or a different account.
        creds={"email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(24)}
        def login(action):
            c=httpx.Client(base_url=self.origin,headers={"Origin":self.origin},trust_env=False,timeout=10)
            self.addCleanup(c.close)
            res=c.post("/auth/"+action,json={**creds,**({"name":"Sibling fixture"} if action=="register" else {})})
            self.assertEqual(res.status_code,200,res.text)
            account=json.loads(c.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))
            c.headers["X-Oxygen-Workspace-Context"]=account["sessionContext"]
            self.assertEqual(c.get("/").status_code,200)
            return c
        before={owner for owner,_ in self.server.accounts.workspaces_snapshot()}
        a=login("register");b=login("login")
        [(owner,w)]=[(o,w) for o,w in self.server.accounts.workspaces_snapshot() if o not in before]
        w.state.update_config({"ui_prefs_patch":{"sttEngine":"tinyasr","tinyAsrLanguage":"en","tinyAsrRememberModel":True}})
        r=self.start(client=a)
        def legacy(client,r,status,hints=(),generation=None):
            d={"session":r["session"],"generation":r["generation"] if generation is None else generation,
               "duration":9,"voice":max(1,len(hints)),"typed":7,"threadId":"dot","completedVoiceTurns":list(hints),
               "handoffVoiceTurns":list(hints),"interrupted":{"turn":uid(),"user":"fabricated","assistant":"fabricated reply"}}
            res=client.post("/api/call-end",json=d)
            self.assertEqual(res.status_code,status,res.text)
            return res.json()
        end_body={k:r[k] for k in ("session","generation")}
        legacy(b,r,409);self.post("end",end_body,409,b);legacy(a,r,409,generation=1)
        self.assertFalse(w.state.call_transcript(r["session"])["ended"])
        self.assertEqual(w.state.call_transcript(r["session"])["messages"],[])
        self.post("scope",{**r,"turn":None},client=a)
        t=uid();result=self.post("turn",{**r,"turn":t,"message":"Solve 2x=8"},client=a)
        legacy(b,r,409,[t]);self.post("end",end_body,409,b)
        self.assertEqual(self.post("scope",{**r,"turn":t},client=a),{"ok":True,**result})
        self.post("end",end_body,client=a)
        legacy(b,r,409,[t]);legacy(a,r,409,[t],generation=1)
        ended=legacy(a,r,200,[t])
        self.assertEqual(ended["calls"][0]["voice"],1)
        self.assertEqual(ended["calls"][0]["typed"],0)
        self.assertEqual([row["content"] for row in w.state.call_transcript(r["session"])["messages"]],
                         ["Solve 2x=8",result["answer"]])
        self.assertIsNone(w.state.next_call_recap())
        # Lost in-memory receipt (actual process-local registry replacement)
        # retains owner-authorized durable pairs, never fabricated pending text.
        r2=self.start(client=a);turn=uid()
        result2=self.post("turn",{**r2,"turn":turn,"message":"Solve 3x=15"},client=a)
        self.server.local_tod_tools=pilot.Pilot();w.local_tool_call_guard=lambda _:False
        legacy(b,r2,200,[turn])
        self.assertEqual([m["content"] for m in w.state.call_transcript(r2["session"])["messages"]],
                         ["Solve 3x=15",result2["answer"]])
        self.assertIsNone(w.state.next_call_recap())
        self.post("scope",{**r2,"turn":turn},409,a)
        self.assertEqual(self.adapter.reply.call_count,0)

    def test_exact_pending_start_tombstone_no_sibling_generation_reuse(self):
        sid=uid()
        self.post("end",{"session":sid,"generation":0})
        self.post("start",{"session":sid,"generation":0,"language":"en","consent":True},409)
        self.post("end",{"session":sid,"generation":1},409)
        self.assertFalse(self.rows())
