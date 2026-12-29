"""Owned localhost fixtures for hosted ingress and recipient boundaries."""
import base64
import json
import sqlite3
from datetime import datetime, timedelta, timezone
import secrets
import tempfile
import threading
import unittest
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
from http.client import HTTPConnection

import httpx
from app import Chat, Handler, PublicWorkspaceHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs, TestTranscriptionAdapter


class HostedIngressTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        server = PublicWorkspaceHTTPServer(("127.0.0.1", 0), partial(Handler, chat=None,
            transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(self.root, lambda path: Chat(path, MockAdapter(), public_hosted=True))
        self.server = server
        self.origin = f"http://127.0.0.1:{server.server_port}"
        server.accounts.origin = self.origin
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.client = httpx.Client(base_url=self.origin, headers={"Origin":self.origin}, trust_env=False)
        self.addCleanup(self.client.close)
        self.credentials = {"name":"Fixture","email":"fixture@example.test","password":secrets.token_urlsafe(18)}
        assert self.client.post("/auth/register",json=self.credentials).status_code==200
        self.unified = SimpleNamespace(handle=lambda h:False, host=f"127.0.0.1:{server.server_port}", origin=self.origin)
        self.server.oxygen_unified = self.unified

    def test_unified_legacy_login_denied_before_password_hashing_and_local_remains(self):
        assert self.client.post("/auth/logout",json={}).status_code==200
        with patch("backend.accounts.hash_password",side_effect=AssertionError("No legacy hash on unified")):
            for path in ("/auth/login","/auth/register"):
                denied=self.client.post(path,json=self.credentials)
                self.assertEqual(denied.status_code,410)
                self.assertNotIn("Set-Cookie",denied.headers)
            self.assertEqual(self.client.get("/api/history").status_code,401)
        self.server.oxygen_unified=None
        self.assertEqual(self.client.post("/auth/login",json=self.credentials).status_code,200)

    def test_private_identity_and_resource_policy(self):
        for route in ("/account.js","/api/settings"):
            for site in ("same-site","cross-site"):
                response=self.client.get(route,headers={"Sec-Fetch-Site":site})
                self.assertEqual(response.status_code,403)
                self.assertNotIn("fixture@example.test",response.text)
            for site in ("same-origin","none"):
                response=self.client.get(route,headers={"Sec-Fetch-Site":site})
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.headers["Cross-Origin-Resource-Policy"],"same-origin")
                self.assertEqual(response.headers["Cache-Control"],"no-store")
        self.assertEqual(self.client.get("/chat.js").headers["Cross-Origin-Resource-Policy"],"same-origin")
        # Opaque worker loading /runner.js must not inherit a private-resource policy.
        self.assertNotIn("Cross-Origin-Resource-Policy",self.client.get("/runner.js").headers)

    def test_oversized_body_denied_before_read_and_busy_capacity_recovers(self):
        # Header-only, owned local requests: rejection must happen before any
        # allocation or wait for the bodies being declared.
        with patch("app.storage.remote_enabled",return_value=True):
            conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
            try:
                conn.putrequest("POST","/api/workspace")
                conn.putheader("Content-Length",str(2*1024*1024+1))
                conn.endheaders()
                self.assertEqual(conn.getresponse().status,413)
            finally:conn.close()
            # A real 1 MiB durable file fits its base64 JSON envelope. The
            # cap must not silently shrink the supported upload size.
            data=base64.b64encode(b"x"*(1024*1024)).decode("ascii")
            upload=self.client.post("/api/workspace",json={"action":"upload","name":"large-fixture.txt","data":data})
            self.assertEqual(upload.status_code,200,upload.text[:150])
            recovered=self.client.get("/api/files/"+upload.json()["id"])
            self.assertEqual(recovered.content,b"x"*(1024*1024))
            self.assertEqual(recovered.headers["Cross-Origin-Resource-Policy"],"same-origin")
        conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
        try:
            conn.putrequest("POST","/api/workspace")
            conn.putheader("Content-Length","0")
            conn.putheader("Content-Length","0")
            conn.endheaders()
            self.assertEqual(conn.getresponse().status,400)
        finally:conn.close()
        self.server.large_body_slots.acquire();self.server.large_body_slots.acquire()
        try:
            response=self.client.post("/api/workspace",json={"action":"list","fixture":"x"*(256*1024)})
            self.assertEqual(response.status_code,429)
        finally:
            self.server.large_body_slots.release();self.server.large_body_slots.release()
        self.assertEqual(self.client.post("/api/workspace",json={"action":"list"}).status_code,200)
        self.server.expensive_work_slot.acquire()
        try:
            self.assertEqual(self.client.post("/api/workspace",json={"action":"create","name":"fixture.txt","text":"test"}).status_code,429)
            self.assertEqual(self.client.post("/api/workspace",json={"mode":"code","action":"open","name":"main.js"}).status_code,429)
            self.assertEqual(self.client.get("/api/history").status_code,200)
        finally:self.server.expensive_work_slot.release()
        self.assertEqual(self.client.post("/api/workspace",json={"action":"create","name":"fixture.txt","text":"test"}).status_code,200)
        # Acquire admission slots in process rather than burdening even this
        # fixture with concurrent network traffic.
        for _ in range(self.server.worker_limit):self.server._workers.acquire()
        try:
            self.assertEqual(self.client.get("/api/health").status_code,503)
        finally:
            for _ in range(self.server.worker_limit):self.server._workers.release()
        self.assertEqual(self.client.get("/api/health").status_code,200)

    def test_body_deadline_and_truncation_fail_closed_without_waiting_on_network(self):
        handler=SimpleNamespace(server=self.server,connection=Mock(),rfile=Mock())
        handler.rfile.read1.side_effect=[b"a",b""]
        with self.assertRaisesRegex(ValueError,"Incomplete request"):
            Handler._read_bounded_body(handler,2)
        handler.rfile.read1.reset_mock()
        with patch("app.perf_counter",side_effect=[0,16]):
            with self.assertRaisesRegex(ValueError,"timed out"):
                Handler._read_bounded_body(handler,2)
        handler.rfile.read1.assert_not_called()

    def test_unauthenticated_auth_bodies_share_absolute_deadline(self):
        from backend.unified_entry import UnifiedEntry
        from backend.qr_signin import QRSignIn
        from backend.firebase_redirect import FirebaseRedirectHelpers
        origin="https://fixture.test"
        self.server.accounts.origin=origin
        exchange=Mock()
        exchange.exchange.return_value="bot_session=fixture-only; HttpOnly; SameSite=Lax; Path=/; Secure"
        verification=Mock()
        qr=QRSignIn(self.server.accounts.db,"fixture-auth",origin)
        qr.create=Mock(return_value=({"code":"12345678"},"fixture-browser"))
        helpers=FirebaseRedirectHelpers("fixture-auth")
        self.server.oxygen_unified=UnifiedEntry(guest=Mock(),exchange=exchange,origin=origin,
            verification_mail=verification,qr=qr,google_helpers=helpers)
        def post(path,value,*,source=origin,mime="application/json"):
            raw=json.dumps(value).encode() if mime=="application/json" else value
            conn=HTTPConnection("127.0.0.1",self.server.server_port,timeout=4)
            try:
                conn.request("POST",path,raw,headers={"Host":"fixture.test","Origin":source,
                    "X-Oxygen-Auth":"1","Content-Type":mime})
                result=conn.getresponse()
                return result.status,result.getheader("Set-Cookie"),result.read()
            finally:conn.close()
        endpoints=[
            ("/auth/firebase/session",{"idToken":"synthetic-id"},400,{}),
            ("/auth/firebase/verification-email",{"idToken":"synthetic-id"},400,{}),
            ("/auth/qr/create",{},403,{}),
            # The real Google form return is cross-origin. Do not accidentally
            # require a same-origin Origin on this exact official helper.
            ("/__/auth/handler",b"fixture=only",400,{"source":"https://accounts.google.com","mime":"application/x-www-form-urlencoded"}),
        ]
        with patch("backend.firebase_redirect.HTTPSConnection") as upstream:
            for error in ("Request body timed out.","Incomplete request body."):
                with patch.object(Handler,"_read_bounded_body",side_effect=ValueError(error)) as bounded:
                    for path,body,status,kwargs in endpoints:
                        observed,cookie,response=post(path,body,**kwargs)
                        self.assertEqual(observed,status)
                        self.assertIsNone(cookie)
                        self.assertNotIn(b"synthetic-id",response)
                    self.assertEqual(bounded.call_count,len(endpoints))
            exchange.exchange.assert_not_called()
            verification.issue.assert_not_called()
            qr.create.assert_not_called()
            upstream.assert_not_called()
            # Release the synthetic deadline and verify all normal outcomes.
            r=upstream.return_value.getresponse.return_value
            r.status=200
            r.getheader.side_effect=lambda key:{"Content-Type":"text/html","Content-Encoding":"identity"}.get(key)
            r.getheaders.return_value=[]
            r.read.return_value=b"<!doctype html><title>Fixture helper</title>"
            for path,body,_,kwargs in endpoints:
                observed,cookie,_=post(path,body,**kwargs)
                self.assertEqual(observed,200)
                if path.endswith("/session") or path.endswith("/create"):
                    self.assertIsNotNone(cookie)
            exchange.exchange.assert_called_once_with(id_token="synthetic-id",prior_token="")
            verification.issue.assert_called_once_with("synthetic-id")
            qr.create.assert_called_once_with("")
            upstream.assert_called_once_with("fixture-auth.firebaseapp.com",timeout=6)
            sent=upstream.return_value.request.call_args
            self.assertEqual(sent.args,("POST","/__/auth/handler"))
            self.assertEqual(sent.kwargs["body"],b"fixture=only")
            self.assertEqual(set(sent.kwargs["headers"]),{"Accept-Encoding","Content-Type"})

    def test_legacy_hosted_network_rule_pauses_before_lookup_and_retains_edit_resume(self):
        now=datetime.now(timezone.utc)
        due=(now-timedelta(minutes=1)).isoformat()
        def fixture(path,hosted):
            chat=Chat(path,MockAdapter(),public_hosted=hosted)
            with sqlite3.connect(chat.database) as db:
                db.execute("""INSERT INTO scheduled_tasks
                    (title,prompt,kind,interval_minutes,next_run_at,enabled,created_at)
                    VALUES(?,?,?,?,?,1,?)""",("Legacy fixture","original prompt","monitor",1,due,now.isoformat()))
            chat.scheduler.on_due=Mock(return_value=("Synthetic source",[]))
            return chat.scheduler
        scheduler=fixture(self.root/"legacy-hosted.sqlite3",True)
        self.assertEqual(scheduler.run_due_once(),1)
        scheduler.on_due.assert_not_called()
        row=scheduler.list_tasks()[0]
        self.assertFalse(row["enabled"])
        self.assertEqual((row["prompt"],row["intervalMinutes"],row["nextRunAt"]),("original prompt",1,due))
        self.assertIsNone(row["lastRunAt"])
        self.assertEqual(row["runs"][0]["status"],"Paused")
        self.assertIn("15 minutes",row["runs"][0]["detail"])
        with self.assertRaisesRegex(ValueError,"15 minutes"):
            scheduler.toggle_task(row["id"],True)
        scheduler.edit_task(row["id"],row["revision"],row["title"],row["prompt"],kind="monitor",
            interval_minutes=15,next_run_at=due)
        scheduler.toggle_task(row["id"],True)
        self.assertEqual(scheduler.run_due_once(),1)
        scheduler.on_due.assert_called_once()
        row=scheduler.list_tasks()[0]
        self.assertTrue(row["enabled"])
        self.assertEqual(row["intervalMinutes"],15)
        self.assertGreaterEqual(datetime.fromisoformat(row["nextRunAt"])-datetime.fromisoformat(row["lastRunAt"]),timedelta(minutes=15))
        # Retry of a failed hosted one-shot network task obeys the same floor.
        task=next(r for r in scheduler.add_task("One-shot research","fixture",kind="research") if r["title"]=="One-shot research")
        with sqlite3.connect(scheduler.database) as db:
            db.execute("UPDATE scheduled_tasks SET next_run_at=? WHERE id=?",(due,task["id"]))
        scheduler.on_due.side_effect=RuntimeError("Synthetic failure")
        self.assertEqual(scheduler.run_due_once(),1)
        retry=next(r for r in scheduler.list_tasks() if r["id"]==task["id"])
        self.assertEqual(retry["runs"][0]["status"],"Retry")
        self.assertGreaterEqual(datetime.fromisoformat(retry["nextRunAt"])-datetime.fromisoformat(retry["lastRunAt"]),timedelta(minutes=15))
        local=fixture(self.root/"legacy-local.sqlite3",False)
        self.assertEqual(local.run_due_once(),1)
        local.on_due.assert_called_once()
        self.assertTrue(local.list_tasks()[0]["enabled"])

    def test_hosted_coding_ask_never_uses_unselected_adapter(self):
        with patch.object(MockAdapter,"reply",side_effect=AssertionError("No host adapter")):
            denied=self.client.post("/api/workspace",json={"mode":"code","action":"ask","name":"main.js","prompt":"fixture"})
            self.assertEqual(denied.status_code,403)
            self.assertIn("No source code or prompt was sent",denied.json()["error"])
        self.assertEqual(self.client.post("/api/workspace",json={"mode":"code","action":"save","name":"main.js","text":"console.log(1);"}).status_code,200)
        self.assertEqual(self.client.post("/api/workspace",json={"mode":"code","action":"command","name":"main.js","command":"git status"}).status_code,200)
        self.server.oxygen_unified=None
        self.assertEqual(self.client.post("/api/workspace",json={"mode":"code","action":"ask","name":"main.js","prompt":"fixture"}).status_code,200)

    def test_hosted_scheduled_recipient_and_task_capacity(self):
        chat=Chat(self.root/"isolated-schedule.sqlite3",MockAdapter(),public_hosted=True)
        chat.turn("Synthetic recent TOD marker")
        with patch.object(MockAdapter,"reply",side_effect=AssertionError("No unselected model for hosted schedule")):
            report,sources=chat._on_scheduled_due(1,"Summary","fixture","summary")
            self.assertIn("Recent TOD excerpts (private, no AI provider)",report)
            self.assertIn("Synthetic recent TOD marker",report)
            self.assertEqual(sources,[])
            # Explicit research enabled; no network is performed by the fixture.
            chat.state.change({"action":"online-research","enabled":True})
            article={"title":"Fixture source","publisher":"Fixture","url":"https://example.test","detail":"Fixture detail"}
            with patch("app.find_sources",return_value=[article]) as find:
                report,sources=chat._on_scheduled_due(2,"Research","fixture","research")
                self.assertIn("Public source results (no AI synthesis)",report)
                self.assertIn("Fixture detail",report)
                self.assertEqual(sources,[{k:v for k,v in article.items() if k!="detail"}])
                find.assert_called_once()
            self.assertIn("Scheduled Reminder",chat._on_scheduled_due(3,"Reminder","fixture","reminder")[0])
        with self.assertRaisesRegex(ValueError,"at least 15 minutes"):
            chat.scheduler.add_task("Research","fixture",kind="research",interval_minutes=1)
        for i in range(24):chat.scheduler.add_task(f"Fixture {i}","fixture")
        with self.assertRaisesRegex(ValueError,"task limit"):
            chat.scheduler.add_task("Extra","fixture")
        local=Chat(self.root/"isolated-local-schedule.sqlite3",MockAdapter())
        self.assertEqual(len(local.scheduler.add_task("Local research","fixture",kind="research",interval_minutes=1)),1)


if __name__=="__main__":
    unittest.main()
