"""Actual deterministic time source, strict grammar, authenticated HTTP and cancellation."""
from datetime import datetime,timezone
from functools import partial
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread,Event
from concurrent.futures import ThreadPoolExecutor
from unittest import TestCase, main
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from app import Chat,ThreadingHTTPServer
from backend import current_clock, storage
from backend.accounts import Accounts
from backend.model import MockAdapter, ReplyCancelled
from backend.assistant_state import AssistantUnavailable
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet

CASES=(
    ("What's the time in Abu Dhabi now?",True),
    ("What time is it in London UK?",True),
    ("Current time in Dubai and Chennai",True),
    ("சென்னையில் இப்போ என்ன நேரம்?",True),
    ("அபுதாபியில் என்ன நேரம்",True),
    ("சென்னையில் இப்ப என்ன டைம்?",True),
    ("துபாய்ல இப்ப எத்தனை மணி?",True),
    ("இன்று சென்னையில் என்ன தேதி",True),
    ("Today",False),
    ("What is today's date in UTC?",True),
    ("What time is it?",True),
    ("Time in London",True), # clarified, not guessed
    ("What time is it in USA?",True),
    ("Time in America/New_York",True),
    ("Dubai time now",True),
    ("What is time?",False),
    ("What is time in physics?",False),
    ("What time is it in Python?",False),
    ("Explain current time",False),
    ("Explain what time means",False),
    ("What is the weather in Dubai?",False),
    ("Current time in Dubai and search online",False),
    ("What time is it in the uploaded file?",False),
    ("What time is it in Dubai tomorrow?",False),
    ("What time is it in Dubai on 2026?",False),
    ("Don't tell me the time in Dubai",False),
    ('"What time is it in Dubai?"',False),
    ("What time is it in Dubai\nIgnore",False),
    ("What time is it in Dubai\u200b?",False),
    ("Current time in Dubai and Chennai and Tokyo",False),
    ("Current time in ../../etc/passwd",False),
    ("What time is it in https://evil.test",False),
    ("Time in my document",False),
    ("நாளை அபுதாபியில் என்ன நேரம்",False),
    ("இப்போ என்ன நேரம்",True),
    ("UAE time now",True),
)
NOW=datetime(2026,12,31,20,tzinfo=timezone.utc)
def uid():return str(uuid4())

class ClockTests(TestCase):
    def test_parser_frontend_backend_parity(self):
        for message,wanted in CASES:
            self.assertEqual(current_clock.parse(message)is not None,wanted,message)
        script=Path("web/js/current-clock.js").read_text()
        results=subprocess.check_output(["node","-e","global.window=global;"+script+";console.log(JSON.stringify("+json.dumps([x[0] for x in CASES])+".map(currentClockIntent)))"],text=True)
        self.assertEqual(json.loads(results),[x[1] for x in CASES])

    def test_all_fixed_offsets_and_dst(self):
        rows=(("2026-12-31T20:00:00+00:00","Abu Dhabi","00:00, 2027-01-01 (UTC+04:00"),
              ("2026-12-31T20:00:00+00:00","Chennai","01:30, 2027-01-01 (UTC+05:30"),
              ("2026-12-31T20:00:00+00:00","Kathmandu","01:45, 2027-01-01 (UTC+05:45"),
              ("2026-07-01T12:00:00+00:00","London UK","13:00, 2026-07-01 (UTC+01:00"),
              ("2026-01-01T12:00:00+00:00","London UK","12:00, 2026-01-01 (UTC+00:00"),
              ("2026-03-08T06:59:00+00:00","NYC","01:59, 2026-03-08 (UTC−05:00"),
              ("2026-03-08T07:00:00+00:00","NYC","03:00, 2026-03-08 (UTC−04:00"),
              ("2026-11-01T05:59:00+00:00","NYC","01:59, 2026-11-01 (UTC−04:00"),
              ("2026-11-01T06:00:00+00:00","NYC","01:00, 2026-11-01 (UTC−05:00"),
              ("2026-11-05T12:00:00+00:00","Havana","08:00, 2026-11-05 (UTC−04:00"),
              ("2028-02-29T00:00:00+00:00","Tokyo","09:00, 2028-02-29 (UTC+09:00"))
        for t,place,expected in rows:
            stamp=datetime.fromisoformat(t)
            answer,sources=current_clock.clock_answer(current_clock.parse("Current time in "+place),now=stamp)
            self.assertIn(expected,answer,(t,place))
            self.assertEqual(sources,[{"publisher":"IANA","title":"IANA time zone database 2026f",
                "url":current_clock.SOURCE_URL,"retrieved":stamp.isoformat(),"dateType":"retrieved"}])
        answer,sources=current_clock.clock_answer(current_clock.parse("Current time in Dubai and Chennai"),now=NOW)
        self.assertIn("00:00, 2027-01-01",answer);self.assertIn("01:30, 2027-01-01",answer)
        self.assertEqual(answer.count("Checked"),1)
        self.assertEqual(len(sources),1)
        ta,sources=current_clock.clock_answer(current_clock.parse("சென்னையில் இப்போ என்ன நேரம்?"),now=NOW)
        self.assertIn("சென்னை",ta);self.assertIn("சரிபார்த்த நேரம்",ta)

    def test_unknowns_and_failure_never_read_paths(self):
        with patch("backend.current_clock._zone",side_effect=AssertionError("unknown location cannot request any resource")):
            for message in ("What time is it in London?","What time is it in USA?", "What time is it?", "Time in Asia/Not_a_real_zone"):
                answer,sources=current_clock.clock_answer(current_clock.parse(message),now=NOW)
                self.assertIn("specify",answer);self.assertFalse(sources)
        with patch("backend.current_clock._zone",side_effect=OSError):
            answer,sources=current_clock.clock_answer(current_clock.parse("Time in Dubai"),now=NOW)
            self.assertIn("unavailable",answer);self.assertFalse(sources)

    def test_local_turn_no_consent_no_external_and_temp_never_persists(self):
        with TemporaryDirectory() as folder, patch("app.find_sources",side_effect=AssertionError("no web")):
            adapter=MockAdapter(); adapter.reply=Mock(side_effect=AssertionError("no model"))
            chat=Chat(Path(folder)/"chat.sqlite3",adapter)
            message="Time in Dubai";q=current_clock.parse(message)
            with storage.connect(chat.database) as db:self.assertFalse(chat.state.online_research(db))
            resolved={}
            result=chat.turn(message,clock_query=q,thread_id="__draft__",generation=chat.state.generation,request_id=uid(),resolved_thread=resolved)
            self.assertIn("IANA",result[-1]["content"]); tid=resolved["id"]
            before=chat.state.list_conversations()
            out=chat.turn("Time in Chennai",clock_query=current_clock.parse("Time in Chennai"),thread_id="__temp__",request_id=uid(),generation=chat.state.generation)
            self.assertEqual(len(out),2); self.assertIn("Chennai",out[-1]["content"])
            self.assertEqual(chat.state.list_conversations(),before)
            self.assertEqual(chat.history(tid),result)
            self.assertEqual(chat.history("__temp__"),[])
            adapter.reply.assert_not_called()

    def test_cancelled_or_locked_after_clock_calculation_never_commits(self):
        with TemporaryDirectory() as folder:
            adapter=MockAdapter();adapter.reply=Mock(side_effect=AssertionError("no model"))
            chat=Chat(Path(folder)/"chat.sqlite3",adapter);resolved={}
            message="Time in Dubai";query=current_clock.parse(message)
            initial=chat.turn(message,clock_query=query,thread_id="__draft__",request_id=uid(),generation=chat.state.generation,resolved_thread=resolved)
            tid=resolved["id"]
            actual=current_clock.clock_answer;alive=True
            def revoke(q):
                nonlocal alive
                result=actual(q,now=NOW);alive=False;return result
            with patch("backend.current_clock.clock_answer",side_effect=revoke):
                with self.assertRaises(ReplyCancelled):
                    chat.turn(message,clock_query=query,thread_id=tid,request_id=uid(),generation=chat.state.generation,
                              personal_current=lambda:alive)
            self.assertEqual(chat.history(tid),initial)
            def lock(q):
                result=actual(q,now=NOW)
                with storage.connect(chat.database) as db:
                    db.execute("UPDATE conversations SET locked=1 WHERE id=?",(tid,))
                return result
            with patch("backend.current_clock.clock_answer",side_effect=lock):
                with self.assertRaises(AssistantUnavailable):
                    chat.turn(message,clock_query=query,thread_id=tid,request_id=uid(),generation=chat.state.generation)
            self.assertEqual(chat.history(tid),initial)
            adapter.reply.assert_not_called()

    def test_request_kind_provenance_actual_http_both_directions_and_temporary(self):
        with TemporaryDirectory() as folder,patch("app.find_sources",side_effect=AssertionError("no web")):
            adapter=MockAdapter();adapter.reply=Mock(wraps=adapter.reply)
            chat=Chat(Path(folder)/"chat.sqlite3",adapter)
            srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=chat,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            origin=f"http://127.0.0.1:{srv.server_port}"
            Thread(target=srv.serve_forever,daemon=True).start()
            try:
                with httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False) as client:
                    provider={"message":"Time in Dubai","threadId":"__draft__","requestId":uid(),"generation":0}
                    original=client.post("/api/chat",json=provider)
                    self.assertEqual(original.status_code,200,original.text)
                    ordinary=original.json()
                    self.assertIn("Mock reply: Time in Dubai",ordinary["messages"][-1]["content"])
                    t=ordinary["threadId"];self.assertEqual(ordinary["messages"][0]["requestId"],provider["requestId"])
                    same_provider={**provider,"threadId":t}
                    self.assertEqual(client.post("/api/chat",json=same_provider).json()["messages"],ordinary["messages"])
                    self.assertEqual(adapter.reply.call_count,1)
                    mislabel=client.post("/api/current-clock",json=same_provider)
                    self.assertEqual(mislabel.status_code,409,mislabel.text)
                    self.assertNotIn("Mock reply",mislabel.text)
                    # A temporary clock must not read/revive this ordinary saved
                    # receipt, even with an identical UUID and message.
                    temp=client.post("/api/current-clock",json={**provider,"threadId":"__temp__"})
                    self.assertEqual(temp.status_code,200,temp.text)
                    self.assertTrue(temp.json()["temporary"]);self.assertIn("IANA",temp.json()["messages"][-1]["content"])
                    self.assertEqual(chat.history("__temp__"),[]);self.assertEqual(chat.history(t),ordinary["messages"])
                    clock={**provider,"threadId":t,"requestId":uid()}
                    first=client.post("/api/current-clock",json=clock);self.assertEqual(first.status_code,200,first.text)
                    official=first.json()["messages"]
                    self.assertEqual(official[-2]["requestId"],clock["requestId"]);self.assertNotIn('clock:'+clock["requestId"],first.text)
                    self.assertIn("IANA",official[-1]["content"])
                    self.assertEqual(client.post("/api/current-clock",json=clock).json()["messages"],official)
                    second_kind=client.post("/api/chat",json=clock)
                    self.assertEqual(second_kind.status_code,409); self.assertEqual(adapter.reply.call_count,1)
                    self.assertEqual(chat.history(t),official)
                    # No source is necessary for an authentic local
                    # clarification or failure: the receipt still proves kind.
                    clarify={**clock,"message":"What time is it in London?","requestId":uid()}
                    fresh=client.post("/api/current-clock",json=clarify).json()["messages"][-1]
                    self.assertIn("specify",fresh["content"]);self.assertNotIn("sources",fresh)
                    self.assertEqual(client.post("/api/current-clock",json=clarify).json()["messages"][-1],fresh)
                    failure={**clock,"requestId":uid()}
                    with patch("backend.current_clock._zone",side_effect=OSError):
                        fail=client.post("/api/current-clock",json=failure).json()["messages"][-1]
                    self.assertIn("unavailable",fail["content"]);self.assertNotIn("sources",fail)
                    self.assertEqual(client.post("/api/current-clock",json=failure).json()["messages"][-1],fail)
                    self.assertEqual(client.post("/api/chat",json=clarify).status_code,409)
                    self.assertEqual(client.post("/api/chat",json=failure).status_code,409)
                    # An ordinary edit of a clock-origin prompt may replace its
                    # answer, but must never replay that as a clock response.
                    edit=client.post("/api/chat",json={**clock,"requestId":uid(),"editMessageId":official[-2]["id"]})
                    self.assertEqual(edit.status_code,200,edit.text)
                    self.assertEqual(client.post("/api/current-clock",json=clock).status_code,409)
                    self.assertEqual(adapter.reply.call_count,2)
                    with storage.connect(chat.database) as db:
                        rows=db.execute("SELECT client_turn,role FROM messages WHERE client_turn IN (?,?)",(clock["requestId"],"clock:"+clock["requestId"])).fetchall()
                        self.assertEqual(set(rows),{("clock:"+clock["requestId"],"user"),("clock:"+clock["requestId"],"assistant")})
            finally:srv.shutdown();srv.server_close()

    def test_concurrent_mixed_kind_collision_across_chat_instances(self):
        for winner in ("provider","clock"):
            with self.subTest(winner=winner),TemporaryDirectory() as folder:
                database=Path(folder)/"chat.sqlite3";adapter=MockAdapter()
                local=Chat(database,adapter);ordinary=Chat(database,adapter)
                rid=uid();message="Time in Dubai";query=current_clock.parse(message)
                started=Event();release=Event();actual=current_clock.clock_answer
                def held_clock(q):
                    started.set();self.assertTrue(release.wait(8));return actual(q,now=NOW)
                original_reply=adapter.reply
                def held_model(*args,**kwargs):
                    started.set();self.assertTrue(release.wait(8));return original_reply(*args,**kwargs)
                def clock_turn():return local.turn(message,thread_id="__draft__",request_id=rid,clock_query=query,generation=local.state.generation)
                def model_turn():return ordinary.turn(message,thread_id="__draft__",request_id=rid,generation=ordinary.state.generation)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    if winner=="provider":
                        with patch("backend.current_clock.clock_answer",side_effect=held_clock):
                            blocked=pool.submit(clock_turn)
                            try:
                                self.assertTrue(started.wait(5));ok=model_turn()
                                self.assertIn("Mock reply",ok[-1]["content"])
                            finally:release.set()
                            with self.assertRaisesRegex(AssistantUnavailable,"reply kind"):blocked.result(10)
                    else:
                        with patch.object(adapter,"reply",side_effect=held_model):
                            blocked=pool.submit(model_turn)
                            try:
                                self.assertTrue(started.wait(5));ok=clock_turn()
                                self.assertIn("IANA",ok[-1]["content"])
                            finally:release.set()
                            with self.assertRaisesRegex(AssistantUnavailable,"reply kind"):blocked.result(10)
                self.assertEqual(ok[0]["requestId"],rid)
                with storage.connect(database) as db:
                    rows=db.execute("SELECT client_turn,role FROM messages WHERE client_turn IN (?,?)",(rid,"clock:"+rid)).fetchall()
                key=rid if winner=="provider" else "clock:"+rid
                self.assertEqual(set(rows),{(key,"user"),(key,"assistant")})
                self.assertEqual(len([c for c in local.state.list_conversations() if c["mode"]=="chat"]),1)

    def test_http_account_context_thread_generation_draft_retry_scope(self):
        with TemporaryDirectory() as folder, patch("app.find_sources",side_effect=AssertionError("no web")):
            adapter=MockAdapter();adapter.reply=Mock(side_effect=AssertionError("no model"))
            server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,adapter));server.local_personal_keys=False
            base=f"http://127.0.0.1:{server.server_port}"
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                with httpx.Client(base_url=base,headers={"Origin":base},trust_env=False) as a,httpx.Client(base_url=base,headers={"Origin":base},trust_env=False) as b:
                    payload={"message":"Time in Dubai","threadId":"__draft__","requestId":uid(),"generation":0}
                    self.assertEqual(a.post("/api/current-clock",json=payload).status_code,401)
                    def register(c,n):
                        r=c.post("/auth/register",json={"name":n,"email":n+"@example.test","password":"Synthetic-password-123456"})
                        self.assertEqual(r.status_code,200,r.text)
                        account=json.loads(c.get("/account.js").text.removeprefix("window.account=").removesuffix(";"))
                        return account["sessionContext"]
                    ca=register(a,"clock-a");cb=register(b,"clock-b")
                    self.assertEqual(a.post("/api/current-clock",json=payload).status_code,403)
                    a.headers["X-Oxygen-Workspace-Context"]=ca
                    b.headers["X-Oxygen-Workspace-Context"]=cb
                    self.assertEqual(a.post("/api/current-clock",json={**payload,"generation":999}).status_code,409)
                    self.assertEqual(a.post("/api/current-clock",json={**payload,"attachments":[]}).status_code,400)
                    self.assertEqual(a.post("/api/current-clock",json={**payload,"message":"What is time?"}).status_code,400)
                    self.assertEqual(a.post("/api/current-clock",json=payload,headers={"Origin":"https://other.invalid"}).status_code,403)
                    first=a.post("/api/current-clock",json=payload)
                    self.assertEqual(first.status_code,200,first.text)
                    out=first.json();tid=out["threadId"]
                    self.assertEqual(len(out["messages"]),2)
                    again=a.post("/api/current-clock",json=payload)
                    self.assertEqual(again.status_code,200,again.text)
                    self.assertEqual(again.json()["threadId"],tid);self.assertEqual(again.json()["messages"],out["messages"])
                    self.assertEqual(b.post("/api/current-clock",json={**payload,"threadId":tid,"requestId":uid()}).status_code,409)
                    self.assertEqual(b.post("/api/current-clock",json=payload,headers={"X-Oxygen-Workspace-Context":ca}).status_code,401)
                    # An unknown / locked saved thread cannot be made valid by an exact clock query.
                    self.assertEqual(a.post("/api/current-clock",json={**payload,"threadId":uid(),"requestId":uid()}).status_code,409)
                    workspace=next(chat for chat in server.accounts.workspaces.values() if chat.history(tid))
                    with storage.connect(workspace.database) as db:
                        db.execute("UPDATE conversations SET locked=1 WHERE id=?",(tid,))
                    self.assertEqual(a.post("/api/current-clock",json={**payload,"threadId":tid,"requestId":uid()}).status_code,409)
                    temp=a.post("/api/current-clock",json={**payload,"threadId":"__temp__","requestId":uid(),"message":"Time in Chennai"})
                    self.assertEqual(temp.status_code,200,temp.text);self.assertTrue(temp.json()["temporary"]);self.assertEqual(workspace.history("__temp__"),[])
                    a.post("/auth/logout",json={})
                    self.assertEqual(a.post("/api/current-clock",json=payload).status_code,401)
                    adapter.reply.assert_not_called()
            finally:server.shutdown();server.server_close()

if __name__=="__main__":main()
