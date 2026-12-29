"""Synthetic general verified-account native registry and mock model only."""
import sqlite3
import sys
import time
import uuid
from pathlib import Path
from queue import Queue
from threading import Event,Thread
from unittest.mock import patch
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'guest/public-text-backend'))
from backend.general_free_text import GeneralFreeText
from backend.shared_free_text import SharedFreeText
from backend.shared_free_speech import SharedFreeSpeech
from tests import test_shared_free_text as fixture
from groq_adapter import MODEL

ROUTE='/api/general-free-text/'
OWNER='/api/shared-free-text'

class GeneralTextTests(unittest.TestCase):
    setUp=fixture.SharedFreeTests.setUp
    client=fixture.SharedFreeTests.client
    signup=fixture.SharedFreeTests.signup
    setup_pilot=fixture.SharedFreeTests.setup_pilot
    configure=fixture.SharedFreeTests.configure
    def setup_general(self):
        self.configure()
        # Second verified user deliberately NOT in any owner cohort.
        self.env['OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS']='first@example.org'
        self.env.update({'OXYGEN_GENERAL_FREE_TEXT_PILOT':'1','OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED':'1',
            'OXYGEN_HOSTED_SHARED_DEMO':'1','OXYGEN_HOSTED_SHARED_DEMO_REVIEWED':'1','OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED':'1'})
        self.server.shared_free_text=SharedFreeText.from_env(self.env,self.server.oxygen_unified,self.accounts)
        self.owner=self.server.shared_free_text
        self.env.update({'OXYGEN_GENERAL_FREE_TEXT_PILOT':'1','OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED':'1'})
        self.general=self.server.general_free_text=GeneralFreeText.from_env(self.env,self.server.oxygen_unified,self.owner)
        self.assertIsNotNone(self.general)
    def start(self,client=None,recent=False,consent=True):
        client=client or self.b;sid=uuid.uuid4().hex
        return sid,client.post(ROUTE+'start',json={'sessionId':sid,'recent':recent,'consent':consent})
    def payload(self,sid,message='Hello',rid=None,**kw):
        return {'sessionId':sid,'requestId':rid or uuid.uuid4().hex,'message':message,'consent':True,**kw}
    def wait_visitor_cleanup(self):
        # An HTTP reply can reach the fixture before the server's finally
        # returns its single visitor permit. Sequential test turns intend an
        # idle previous handler, not simultaneous requests. Check the actual
        # permit, never change the durable quota or sleep/retry a request.
        gate=self.owner.visitor_gate
        self.assertTrue(gate.acquire(timeout=5), "Previous shared visitor request did not release its permit")
        gate.release()
        # Replay/cancel responses clear the active turn after returning the
        # permit. Observe that real state too before the next fixture request.
        deadline=time.monotonic()+5
        while True:
            with self.general.lock:
                idle=all(panel.active is None and not panel.request for panel in self.general.panels.values())
            if idle:break
            self.assertLess(time.monotonic(),deadline,"Previous visitor handler retained its active turn")
            Event().wait(.005)
    def test_default_off_and_verified_non_owner_eligibility(self):
        self.setup_general();self.assertIsNone(GeneralFreeText.from_env({},self.server.oxygen_unified,self.owner))
        self.assertIsNone(GeneralFreeText.from_env({**self.env,'OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED':'0'},self.server.oxygen_unified,self.owner))
        with patch('backend.storage.production_ready',return_value=False):self.assertIsNone(GeneralFreeText.from_env(self.env,self.server.oxygen_unified,self.owner))
        self.assertEqual(self.b.post(ROUTE+'status').status_code,200)
        self.assertEqual(self.b.post(OWNER,json={'requestId':uuid.uuid4().hex,'message':'Hello','consent':True}).status_code,403)
        self.api.state.mic=(9600,1920000,192000,lambda *_:self.fail('No real speech'))
        self.server.shared_free_speech=SharedFreeSpeech.from_env({**self.env,'OXYGEN_SHARED_FREE_SPEECH_PILOT':'1','OXYGEN_GROQ_SPEECH_LIMITS_REVIEWED':'1','OXYGEN_PUBLIC_GROQ_KEY':'synthetic-fixture-key-only'},self.server.oxygen_unified,self.accounts,self.owner)
        self.assertIsNotNone(self.server.shared_free_speech)
        self.assertEqual(self.b.post('/api/shared-free-voice/status').status_code,403)
        self.assertEqual(self.start(consent=False)[1].status_code,400)
        self.server.general_free_text=None;self.assertEqual(self.b.post(ROUTE+'status').status_code,404)
    def test_public_quota_subset_is_atomic_and_preserves_owner_capacity(self):
        self.setup_general()
        self.assertIsNone(GeneralFreeText.from_env({**self.env,'OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED':'0'},self.server.oxygen_unified,self.owner))
        budget=self.owner.budget
        owners=[uuid.uuid4().hex for _ in range(5)]
        rid=uuid.uuid4().hex
        def age():
            with sqlite3.connect(self.accounts.db) as db:
                for table in ('oxygen_shared_text_reservations_v1','oxygen_public_text_demo_reservations_v1'):
                    db.execute(f"UPDATE {table} SET at=CAST(strftime('%s','now') AS INTEGER)-3601")
        # Four rolling-day attempts per account, no peer/account bypass.
        for i in range(4):
            self.assertEqual(budget.charge(f"192.0.2.{i+1}",owner=owners[0],request=uuid.uuid4().hex,public_demo=True),0)
            age()
        self.assertGreater(budget.charge("192.0.2.8",owner=owners[0],request=rid,public_demo=True),0)
        for i in range(1,5):
            self.assertEqual(budget.charge(f"192.0.2.{i+10}",owner=owners[i],request=uuid.uuid4().hex,public_demo=True),0)
            age()
        self.assertGreater(budget.charge("192.0.2.99",owner=uuid.uuid4().hex,request=rid,public_demo=True),0)
        self.assertEqual(budget.charge("192.0.2.98",owner=uuid.uuid4().hex,request=rid),0)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM oxygen_public_text_demo_reservations_v1").fetchone()[0],8)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM oxygen_shared_text_reservations_v1").fetchone()[0],9)
        snap=self.b.post('/api/demo/status').json()['features']['chat']
        self.assertEqual(snap['sharedDailyRemaining'],0);self.assertFalse(snap['providerQuotaKnown'])

    def test_current_message_default_and_optional_context(self):
        self.setup_general();sid,r=self.start();self.assertEqual(r.status_code,200,r.text);self.assertFalse(r.json()['recent'])
        first='Private fixture first question';second='Another question'
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Short reply','model':MODEL}) as model:
            for msg in (first,second):
                r=self.b.post(ROUTE+'send',json=self.payload(sid,msg));self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['recentPairsUsed'],0)
                self.wait_visitor_cleanup()
            self.assertEqual(model.call_args_list[0].args[0][1:],[{'role':'user','content':first}]);self.assertEqual(model.call_args_list[1].args[0][1:],[{'role':'user','content':second}])
            self.assertEqual(self.b.post(ROUTE+'end',json={'sessionId':sid}).status_code,200)
        self.assertNotIn(first.encode(),self.accounts.db.read_bytes())
        # Simulate an elapsed quota hour in this fixture only; no real limit changes.
        with sqlite3.connect(self.accounts.db) as db:
            for table in ('oxygen_shared_text_reservations_v1','oxygen_public_text_demo_reservations_v1'):
                db.execute(f"UPDATE {table} SET at=CAST(strftime('%s','now') AS INTEGER)-3601")
        sid,r=self.start(recent=True);self.assertEqual(r.status_code,200,r.text);self.assertTrue(r.json()['recent'])
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Context reply','model':MODEL}) as model:
            r=self.b.post(ROUTE+'send',json=self.payload(sid,first));self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['recentPairsUsed'],0)
            self.wait_visitor_cleanup()
            r=self.b.post(ROUTE+'send',json=self.payload(sid,second));self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['recentPairsUsed'],1)
            self.wait_visitor_cleanup()
            self.assertEqual(model.call_args.args[0][1:],[{'role':'user','content':first},{'role':'assistant','content':'Context reply'},{'role':'user','content':second}])
            self.assertEqual(self.b.post(ROUTE+'send',json=self.payload(sid,'x',context=[{'hidden':'private'}])).status_code,400)
            self.assertEqual(model.call_count,2)
        panel=next(iter(self.general.panels.values()));self.assertEqual(self.b.post(ROUTE+'end',json={'sessionId':sid}).status_code,200);self.assertFalse(panel.context)
        self.assertNotIn(b'Context reply',self.accounts.db.read_bytes())
    def test_guest_owner_general_share_durable_budget_and_replay(self):
        self.setup_general();from server import bucket
        self.api.state.quota.charge(bucket('127.0.0.1'))
        sid,r=self.start();self.assertEqual(r.status_code,200)
        rid=uuid.uuid4().hex;payload=self.payload(sid,'hello',rid)
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'ok','model':MODEL}) as model:
            self.assertEqual(self.a.post(OWNER,json={'requestId':uuid.uuid4().hex,'message':'owner','consent':True}).status_code,200)
            fixture.SharedFreeTests.wait_owner_cleanup(self)
            self.assertEqual(self.b.post(ROUTE+'send',json=payload).status_code,200)
            self.wait_visitor_cleanup()
            self.assertEqual(self.b.post(ROUTE+'send',json=payload).status_code,409)
            self.wait_visitor_cleanup()
            self.assertEqual(self.b.post(ROUTE+'send',json=self.payload(sid)).status_code,429)
            self.assertEqual(model.call_count,2)
        with sqlite3.connect(self.accounts.db) as db:self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_text_reservations_v1').fetchone()[0],3)
    def test_consent_identity_expiry_and_reflection(self):
        self.setup_general();sid,r=self.start(recent=True);self.assertEqual(r.status_code,200)
        key='fixture-only-key'
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'reflected '+key,'model':MODEL}) as model:
            self.assertEqual(self.b.post(ROUTE+'send',json=self.payload(sid,consent=False)).status_code,400)
            self.assertEqual(self.b.post(ROUTE+'send',json=self.payload(sid,key)).status_code,400)
            self.assertEqual(self.b.post(ROUTE+'send',json=self.payload(sid),headers={'Origin':'https://bad.invalid'}).status_code,403)
            model.assert_not_called()
            result=self.b.post(ROUTE+'send',json=self.payload(sid));self.assertEqual(result.status_code,503);self.assertNotIn(key,result.text)
            self.assertEqual(next(iter(self.general.panels.values())).context,[])
            with sqlite3.connect(self.accounts.db) as db:db.execute('DELETE FROM oxygen_verified_workspace_session')
            self.assertEqual(self.b.post(ROUTE+'send',json=self.payload(sid)).status_code,403);model.assert_called_once()
        self.assertNotIn(key.encode(),self.accounts.db.read_bytes())
    def test_cancel_cross_account_and_logout_inflight(self):
        self.setup_general();sid,r=self.start(recent=True);self.assertEqual(r.status_code,200)
        rid=uuid.uuid4().hex;entered=Event();results=Queue()
        def blocking(prompt,turn,emit):
            entered.set();self.assertTrue(turn.stopped.wait(4));turn.check()
        with patch.object(self.api.state.provider,'complete',side_effect=blocking):
            worker=Thread(target=lambda:results.put(self.b.post(ROUTE+'send',json=self.payload(sid,rid=rid))))
            worker.start()
            try:
                self.assertTrue(entered.wait(4));self.assertEqual(self.a.post(ROUTE+'cancel',json={'sessionId':sid,'requestId':rid}).status_code,409)
                self.assertTrue(self.b.post(ROUTE+'cancel',json={'sessionId':sid,'requestId':rid}).json()['stopped'])
                worker.join(5);self.assertFalse(worker.is_alive());self.assertEqual(results.get_nowait().status_code,409)
            finally:worker.join(5)
            self.wait_visitor_cleanup()
            entered.clear();worker=Thread(target=lambda:results.put(self.b.post(ROUTE+'send',json=self.payload(sid))))
            worker.start()
            try:
                self.assertTrue(entered.wait(4));panel=next(iter(self.general.panels.values()));self.assertEqual(self.b.post('/auth/logout').status_code,200)
                worker.join(5);self.assertFalse(worker.is_alive());self.assertEqual(results.get_nowait().status_code,409);self.assertFalse(panel.context);self.assertFalse(self.general.panels)
            finally:worker.join(5)

    def test_same_owner_other_session_expiry_and_restart_replay(self):
        from backend.accounts import digest,workspace_context
        self.setup_general();sid,r=self.start(recent=True);self.assertEqual(r.status_code,200)
        panel=next(iter(self.general.panels.values()))
        second=self.client();token='v2.'+uuid.uuid4().hex+uuid.uuid4().hex;login=digest(token)
        with sqlite3.connect(self.accounts.db) as db:
            db.execute('INSERT INTO sessions VALUES(?,?,?)',(login,panel.owner,int(time.time())+120))
            db.execute('INSERT INTO oxygen_verified_workspace_session SELECT ?,project,uid,issued,0 FROM oxygen_verified_workspace_session WHERE digest=?',(login,panel.login))
        second.headers.update({'Origin':self.b.headers['Origin'],'Host':self.b.headers['Host'],'Cookie':'bot_session='+token,'X-Forwarded-Proto':'https','Sec-Fetch-Site':'same-origin','X-Oxygen-Workspace-Context':workspace_context(token)})
        self.assertEqual(second.post(ROUTE+'status').status_code,200)
        self.assertEqual(second.post(ROUTE+'send',json=self.payload(sid)).status_code,409)
        self.assertEqual(self.start(client=second)[1].status_code,409)
        rid=uuid.uuid4().hex
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'first reply','model':MODEL}) as model:
            self.assertEqual(self.b.post(ROUTE+'send',json=self.payload(sid,rid=rid)).status_code,200)
            self.wait_visitor_cleanup()
            self.assertTrue(panel.context);panel.deadline=time.monotonic()-1
            self.assertEqual(self.b.post(ROUTE+'send',json=self.payload(sid)).status_code,409);self.assertFalse(panel.context)
            self.general=self.server.general_free_text=GeneralFreeText.from_env(self.env,self.server.oxygen_unified,self.owner)
            sid,r=self.start(client=second);self.assertEqual(r.status_code,200)
            self.assertEqual(second.post(ROUTE+'send',json=self.payload(sid,rid=rid)).status_code,409);model.assert_called_once()
            self.accounts.providers.connect_authorized_openrouter(login,panel.owner,'synthetic-not-real-key')
            self.assertEqual(second.post(ROUTE+'status').status_code,403)

    def test_denied_socket_writer_does_not_hold_global_panel_lock(self):
        """Deliberately block the denial's response while another thread revokes."""
        from app import Handler
        from types import SimpleNamespace
        self.setup_general();sid,r=self.start(recent=True);self.assertEqual(r.status_code,200)
        panel=next(iter(self.general.panels.values()))
        panel.active=SimpleNamespace(stopped=Event(),break_connection=lambda:None)
        panel.context=[{'role':'user','content':'temporary fixture'}]
        entered=Event();release=Event();revoked=Event();results=Queue()
        original=Handler._json
        def slow_response(handler,status,payload):
            if handler.path==ROUTE+'send' and status==409:
                entered.set()
                if not release.wait(4):raise AssertionError('Fixture release not delivered')
            return original(handler,status,payload)
        def revoke():
            self.general.revoke(panel.login);revoked.set()
        with patch.object(Handler,'_json',slow_response):
            denied=Thread(target=lambda:results.put(self.b.post(ROUTE+'send',json=self.payload(sid))))
            stopped=Thread(target=revoke);denied.start()
            try:
                self.assertTrue(entered.wait(4))
                stopped.start()
                # If the server writes under its panel lock, this cannot finish
                # until the denial socket is released: a deterministic failure.
                self.assertTrue(revoked.wait(2),'Slow error write held the shared panel lock')
                self.assertFalse(panel.context);self.assertFalse(self.general.panels)
            finally:
                release.set();denied.join(5)
                if stopped.ident is not None:stopped.join(5)
            self.assertFalse(denied.is_alive());self.assertEqual(results.get_nowait().status_code,409)

    def test_final_registry_expiry_during_candidate_validation(self):
        """Expire native verification after upstream return, during context build."""
        import json
        import server
        self.setup_general();sid,r=self.start(recent=True);self.assertEqual(r.status_code,200)
        panel=next(iter(self.general.panels.values()));original=server.rows;expired=Event()
        def expire_after_validation(raw,**kwargs):
            result=original(raw,**kwargs)
            if json.loads(raw).get('message')=='check':
                with sqlite3.connect(self.accounts.db) as db:
                    db.execute('DELETE FROM oxygen_verified_workspace_session WHERE digest=?',(panel.login,))
                expired.set()
            return result
        with patch.object(server,'rows',side_effect=expire_after_validation),patch.object(self.api.state.provider,'complete',return_value={'reply':'late private reply','model':MODEL}) as model:
            reply=self.b.post(ROUTE+'send',json=self.payload(sid))
            self.assertTrue(expired.is_set());self.assertEqual(reply.status_code,409,reply.text)
            self.assertNotIn('late private reply',reply.text);self.assertFalse(panel.context);model.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_text_reservations_v1').fetchone()[0],1)

    def test_cancel_during_candidate_validation_never_publishes(self):
        import json
        import server
        self.setup_general();sid,r=self.start(recent=True);self.assertEqual(r.status_code,200)
        panel=next(iter(self.general.panels.values()));original=server.rows
        entered=Event();release=Event();results=Queue();rid=uuid.uuid4().hex
        def pause_validation(raw,**kwargs):
            result=original(raw,**kwargs)
            if json.loads(raw).get('message')=='check':
                entered.set()
                if not release.wait(4):raise AssertionError('Fixture release not delivered')
            return result
        with patch.object(server,'rows',side_effect=pause_validation),patch.object(self.api.state.provider,'complete',return_value={'reply':'late canceled reply','model':MODEL}) as model:
            worker=Thread(target=lambda:results.put(self.b.post(ROUTE+'send',json=self.payload(sid,rid=rid))))
            worker.start()
            try:
                self.assertTrue(entered.wait(4))
                self.assertTrue(self.b.post(ROUTE+'cancel',json={'sessionId':sid,'requestId':rid}).json()['stopped'])
            finally:release.set();worker.join(5)
            self.assertFalse(worker.is_alive());response=results.get_nowait()
            self.assertEqual(response.status_code,409);self.assertNotIn('late canceled reply',response.text)
            self.assertFalse(panel.context);model.assert_called_once()
