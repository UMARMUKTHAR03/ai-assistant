"""Synthetic current-account shared free text pilot. No network model calls."""
import json
import sqlite3
import sys
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"guest/public-text-backend"))
from guest_api import GuestAPI
from groq_adapter import GroqAdapter,ProviderError,MODEL
from backend.shared_free_text import SharedFreeText
from tests import test_hosted_byok

ROUTE="/api/shared-free-text"

def seed_verified_registry(accounts):
    """Synthetic durable native workspace rows; outer cached validation is mocked."""
    with sqlite3.connect(accounts.db) as db:
        db.execute("""CREATE TABLE oxygen_verified_workspace_session (
            digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)""")
        db.execute("""INSERT INTO oxygen_verified_workspace_session
            SELECT s.digest,i.project,i.uid,?,0 FROM sessions s JOIN oxygen_firebase_native_identity i ON i.owner=s.owner""",
            (int(time.time())-1,))

class SharedFreeTests(unittest.TestCase):
    setUp=test_hosted_byok.HostedBYOK.setUp
    client=test_hosted_byok.HostedBYOK.client
    signup=test_hosted_byok.HostedBYOK.signup
    setup_pilot=test_hosted_byok.HostedBYOK.setup_pilot

    def configure(self):
        # Production activation never accepts local SQLite; mock the preflight
        # status for isolated SQL/HTTP tests, never for a real provider call.
        ready=patch("backend.storage.production_ready",return_value=True)
        ready.start()
        self.addCleanup(ready.stop)
        self.setup_pilot()
        seed_verified_registry(self.accounts)
        self.server.hosted_personal_api=None
        unified=self.server.oxygen_unified
        api=GuestAPI(unified.origin,provider=GroqAdapter("fixture-only-key"),trusted_https_proxy=True)
        unified.guest_api=api
        self.api=api
        self.env={"BOT_ORIGIN":unified.origin,"OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS":"first@example.org,other@example.org",
                  "OXYGEN_SHARED_FREE_TEXT_PILOT":"1","OXYGEN_GROQ_FREE_PLAN_REVIEWED":"1","OXYGEN_GROQ_NO_SPEND_CONFIRMED":"1"}
        self.server.shared_free_text=SharedFreeText.from_env(self.env,unified,self.accounts)

    def payload(self, **options):
        return {"requestId":uuid.uuid4().hex,"message":"வணக்கம்!","consent":True,**options}
    def wait_owner_cleanup(self,email="first@example.org"):
        # The socket can deliver the verified response just before finally
        # releases this account's single permit. Sequential assertions test
        # quota/replay, not intentional concurrent busy refusal.
        gate=self.server.shared_free_text.owner_gate(email)
        self.assertTrue(gate.acquire(timeout=5), "Previous owner request did not release its permit")
        gate.release()
        pilot=self.server.shared_free_text
        deadline=time.monotonic()+5
        while True:
            with pilot.lock:
                idle=not pilot.running
            if idle:break
            self.assertLess(time.monotonic(),deadline,"Previous owner request retained its running turn")
            time.sleep(.005)

    def test_disabled_and_exact_operator_gate(self):
        self.configure()
        for flag in ("OXYGEN_SHARED_FREE_TEXT_PILOT","OXYGEN_GROQ_FREE_PLAN_REVIEWED","OXYGEN_GROQ_NO_SPEND_CONFIRMED"):
            self.assertIsNone(SharedFreeText.from_env({**self.env,flag:"0"},self.server.oxygen_unified,self.accounts))
        self.assertIsNone(SharedFreeText.from_env({**self.env,"OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS":"*"},self.server.oxygen_unified,self.accounts))
        self.server.shared_free_text=None
        self.assertEqual(self.a.post(ROUTE,json=self.payload()).status_code,404)

    def test_owner_typed_status_is_read_only_and_does_not_broaden(self):
        self.configure()
        self.server.shared_free_text=SharedFreeText.from_env(
            {**self.env,"OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS":"first@example.org"},
            self.server.oxygen_unified,self.accounts)
        pilot=self.server.shared_free_text
        status=ROUTE+"/status"
        with patch.object(self.api.state.provider,"complete") as model,patch.object(pilot.budget,"charge") as charge:
            self.assertEqual(self.a.post(status).json(),{"available":True,"model":MODEL,"maxChars":500,"currentMessageOnly":True})
            self.assertEqual(self.b.post(status).status_code,403)
            self.assertEqual(self.a.post(status,json={"message":"do not send"}).status_code,400)
            self.assertEqual(self.a.post(status,headers={"Content-Encoding":"gzip"}).status_code,400)
            self.assertEqual(self.a.post(status,headers={"X-Oxygen-Workspace-Context":"stale"}).status_code,401)
            self.assertEqual(self.a.post(status,headers={"Origin":"https://wrong.invalid"}).status_code,403)
            self.assertEqual(self.a.post(status,headers={"X-Oxygen-Provider":"connected"}).status_code,403)
            # Even a server-side connection with no currently authorized
            # frontend provider indication blocks the owner no-key route.
            with patch.object(self.accounts.providers,"get",return_value=SimpleNamespace(provider="openrouter")):
                self.assertEqual(self.a.post(status).status_code,403)
            self.assertEqual(self.a.get(status).status_code,404)
            self.assertEqual(self.a.post("/api/general-free-text/status").status_code,404)
            self.assertTrue(self.a.get("/api/status").json()["ownerSharedTextConfigured"])
            self.assertNotIn("generalFreeTextConfigured",self.a.get("/api/status").json())
            with sqlite3.connect(self.accounts.db) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM oxygen_shared_text_reservations_v1").fetchone()[0],0)
                # Current verified-session loss is denied even if the outer
                # identity validation cache hasn't noticed yet.
                db.execute("DELETE FROM oxygen_verified_workspace_session WHERE uid='first'")
            self.assertEqual(self.a.post(status).status_code,403)
            model.assert_not_called();charge.assert_not_called()

    def test_owner_typed_status_requires_actual_durable_quota_and_schema(self):
        self.configure()
        pilot=self.server.shared_free_text
        status=ROUTE+"/status"
        with patch.object(self.api.state.provider,"complete") as model,patch.object(pilot.budget,"charge") as charge:
            with patch("backend.storage.production_ready",return_value=False):
                self.assertEqual(self.a.post(status).status_code,403)
            with patch.object(self.api.state,"quota",object()):
                self.assertEqual(self.a.post(status).status_code,503)
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("DROP TABLE oxygen_shared_text_reservations_v1")
            self.assertEqual(self.a.post(status).status_code,503)
            self.server.shared_free_text=None
            self.assertEqual(self.a.post(status).status_code,404)
            model.assert_not_called();charge.assert_not_called()

    def test_owner_typed_current_message_boundary_no_history_or_refill(self):
        self.configure()
        with patch.object(self.api.state.provider,"complete",return_value={"reply":"ok","model":MODEL}) as model:
            self.assertEqual(self.a.post(ROUTE,json=self.payload(message="x"*501)).status_code,400)
            self.assertEqual(self.a.post(ROUTE,json=self.payload(message="x"*500,consent=False)).status_code,400)
            self.assertEqual(self.a.post(ROUTE,json=self.payload(message="x"*500,history=[])).status_code,400)
            model.assert_not_called()
            msg="x"*500
            self.assertEqual(self.a.post(ROUTE,json=self.payload(message=msg)).status_code,200)
            self.wait_owner_cleanup()
            self.assertEqual(model.call_args.args[0][-1],{"role":"user","content":msg})
            self.assertEqual(len(model.call_args.args[0]),2)
            self.assertEqual(self.a.post(ROUTE,json=self.payload(message="second")).status_code,200)
            self.wait_owner_cleanup()
            self.assertEqual(model.call_args.args[0][-1],{"role":"user","content":"second"})
            self.assertEqual(len(model.call_args.args[0]),2)
            self.assertEqual(self.a.post(ROUTE,json=self.payload(message="third")).status_code,429)
            self.assertEqual(model.call_count,2)

    def test_consent_context_origin_and_replay(self):
        self.configure()
        with patch.object(self.api.state.provider,"complete",return_value={"reply":"Tamil reply","model":MODEL}) as model:
            self.assertEqual(self.a.post(ROUTE,json=self.payload(consent=False)).status_code,400)
            self.assertEqual(self.a.post(ROUTE,json=self.payload(context=[{"private":"fixture"}])).status_code,400)
            self.assertEqual(self.a.post(ROUTE,json=self.payload(url="https://bad.invalid")).status_code,400)
            self.assertEqual(self.a.post(ROUTE,json=self.payload(),headers={"X-Oxygen-Workspace-Context":"stale"}).status_code,401)
            self.assertEqual(self.a.post(ROUTE,json=self.payload(),headers={"Origin":"https://bad.invalid"}).status_code,403)
            self.assertEqual(self.a.post(ROUTE,json=self.payload(),headers={"X-Forwarded-Proto":"http"}).status_code,403)
            model.assert_not_called()
            data=self.payload()
            response=self.a.post(ROUTE,json=data)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json(),{"reply":"Tamil reply","model":MODEL})
            rows=model.call_args.args[0]
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[-1],{"role":"user","content":"வணக்கம்!"})
            self.assertNotIn("fixture-only-key",response.text)
            self.wait_owner_cleanup()
            self.assertEqual(self.a.post(ROUTE,json=data).status_code,409)
            model.assert_called_once()

    def test_owner_and_guest_share_budget_no_fallback(self):
        self.configure()
        # Guest has already consumed one of the shared peer's three hourly calls.
        from server import bucket
        self.api.state.quota.charge(bucket("127.0.0.1"))
        with patch.object(self.api.state.provider,"complete",return_value={"reply":"ok","model":MODEL}) as model:
            self.assertEqual(self.a.post(ROUTE,json=self.payload()).status_code,200)
            self.wait_owner_cleanup()
            self.assertEqual(self.b.post(ROUTE,json=self.payload()).status_code,200)
            self.wait_owner_cleanup("other@example.org")
            self.assertEqual(self.b.post(ROUTE,json=self.payload()).status_code,429)
            self.assertEqual(model.call_count,2)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM oxygen_shared_text_reservations_v1").fetchone()[0],3)

    def test_provider_failure_and_incomplete_are_not_fallback(self):
        self.configure()
        with patch.object(self.api.state.provider,"complete",side_effect=ProviderError(429,"private upstream details")) as model:
            res=self.a.post(ROUTE,json=self.payload())
            self.assertEqual(res.status_code,429)
            self.assertNotIn("private",res.text)
            model.assert_called_once()
        with patch.object(self.api.state.provider,"complete",return_value={"reply":"partial","model":MODEL,"truncated":True}):
            res=self.b.post(ROUTE,json=self.payload())
            self.assertEqual(res.status_code,503)
            self.assertNotIn("partial",res.text)

    def test_reflected_operator_key_is_not_a_final_reply(self):
        self.configure()
        key=self.api.state.provider._credential
        with patch.object(self.api.state.provider,"complete",return_value={"reply":"Synthetic "+key,"model":MODEL}) as model:
            res=self.a.post(ROUTE,json=self.payload())
            self.assertEqual(res.status_code,503)
            self.assertNotIn(key,res.text)
            self.assertNotIn("reply",res.json())
            model.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM oxygen_shared_text_reservations_v1").fetchone()[0],1)

    def test_owner_quota_and_cross_account_cancel(self):
        self.configure()
        with patch.object(self.api.state.provider,"complete",return_value={"reply":"ok","model":MODEL}):
            for _ in range(2):
                self.assertEqual(self.a.post(ROUTE,json=self.payload()).status_code,200)
                self.wait_owner_cleanup()
            self.assertEqual(self.a.post(ROUTE,json=self.payload()).status_code,429)
            self.assertEqual(self.b.post(ROUTE,json=self.payload()).status_code,200)
        # A completed or foreign request cannot be falsely claimed stopped.
        self.assertEqual(self.b.post(ROUTE+"/cancel",json={"requestId":uuid.uuid4().hex}).json(),{"stopped":False})

    def test_real_inflight_cancel_is_session_bound_and_no_partial_reply(self):
        import threading
        from queue import Queue
        self.configure()
        entered=threading.Event()
        data=self.payload()
        responses=Queue()
        def provider(rows,turn,emit):
            entered.set()
            # The mocked provider cooperates with the same cancellation hook
            # used by its real SSE transport. No partial response is returned.
            self.assertTrue(turn.stopped.wait(4))
            turn.check()
            raise AssertionError("Cancelled request cannot deliver a result")
        with patch.object(self.api.state.provider,"complete",side_effect=provider):
            worker=threading.Thread(target=lambda:responses.put(self.a.post(ROUTE,json=data)))
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(self.b.post(ROUTE+"/cancel",json={"requestId":data["requestId"]}).json(),{"stopped":False})
                self.assertEqual(self.a.post(ROUTE+"/cancel",json={"requestId":data["requestId"]}).json(),{"stopped":True})
                worker.join(5)
                self.assertFalse(worker.is_alive())
                res=responses.get_nowait()
                self.assertEqual(res.status_code,409)
                self.assertNotIn("reply",res.json())
            finally: worker.join(5)

    def test_durable_activation_failure_blocks_shared_guest_transport(self):
        from server import bucket
        self.configure()
        with patch("backend.storage.production_ready",return_value=False):
            self.assertIsNone(SharedFreeText.from_env(self.env,self.server.oxygen_unified,self.accounts))
            with self.assertRaises(ProviderError) as exc:
                self.api.state.quota.charge(bucket("127.0.0.1"))
            self.assertEqual(exc.exception.status,503)
            with patch.object(self.api.state.provider,"complete") as model:
                self.assertEqual(self.a.post(ROUTE,json=self.payload()).status_code,403)
                model.assert_not_called()

    def test_reservations_and_replay_survive_new_pilot_instance(self):
        self.configure()
        with patch.object(self.api.state.provider,"complete",return_value={"reply":"ok","model":MODEL}) as model:
            data=self.payload()
            self.assertEqual(self.a.post(ROUTE,json=data).status_code,200)
            self.wait_owner_cleanup()
            self.server.shared_free_text=SharedFreeText.from_env(self.env,self.server.oxygen_unified,self.accounts)
            self.assertEqual(self.a.post(ROUTE,json=data).status_code,409)
            self.wait_owner_cleanup()
            self.assertEqual(self.a.post(ROUTE,json=self.payload()).status_code,200)
            self.wait_owner_cleanup()
            self.assertEqual(self.a.post(ROUTE,json=self.payload()).status_code,429)
            self.assertEqual(model.call_count,2)

    def test_registry_failure_prevents_provider_call(self):
        self.configure()
        with patch.object(self.api.state.provider,"complete") as model:
            # Authorization uses independent registry reads, so isolate failure
            # of the reservation write rather than just failing authorization.
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("DROP TABLE oxygen_shared_text_reservations_v1")
            self.assertEqual(self.a.post(ROUTE,json=self.payload()).status_code,503)
            model.assert_not_called()

    def test_real_guest_text_handler_and_signed_in_share_same_ledger(self):
        self.configure()
        self.server.oxygen_unified.handle=self.api.handle
        with patch.object(self.api.state.provider,"complete",return_value={"reply":"ok","model":MODEL}) as model:
            self.assertEqual(self.a.post("/v1/text",json={"message":"guest fixture","context":[]}).status_code,200)
            self.assertEqual(self.a.post(ROUTE,json=self.payload()).status_code,200)
            self.wait_owner_cleanup()
            self.assertEqual(self.b.post(ROUTE,json=self.payload()).status_code,200)
            self.assertEqual(self.b.post("/v1/text",json={"message":"another guest","context":[]}).status_code,429)
            self.assertEqual(model.call_count,3)
        with patch("backend.storage.production_ready",return_value=False):
            self.assertIsNone(SharedFreeText.from_env(self.env,self.server.oxygen_unified,self.accounts))
        with patch.object(self.api.state.provider,"complete") as model:
            self.assertEqual(self.a.post("/v1/text",json={"message":"guest fixture","context":[]}).status_code,503)
            model.assert_not_called()
