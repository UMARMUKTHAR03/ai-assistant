"""Public own-key extension: exact verified accounts only, synthetic providers."""
import json
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx

from backend import agentrouter_byok as agentrouter
from backend import deepseek_byok as bounds
from backend import personal_audio as audio, providers
from backend.accounts import digest
from tests import test_verified_typed_byok as fixture
from tests import test_unified_provider_keys as keys
from tests import test_unified_settings as settings
from tests import test_shared_free_text as shared

KEY_A="synthetic-public-key-account-one"
KEY_B="synthetic-public-key-account-two"
ROUTER_MODELS=("claude-public-fixture","gpt-public-fixture")
PUBLIC_ENV={"OXYGEN_UNIFIED_ENTRY":"pilot","BOT_ORIGIN":"https://fixture.example",
            "OXYGEN_HOSTED_VERIFIED_TEXT_BYOK":"1","OXYGEN_HOSTED_VERIFIED_TEXT_BYOK_REVIEWED":"1",
            "OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK":"1","OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK_REVIEWED":"1"}

class PublicConfig(unittest.TestCase):
    def test_independent_default_off_and_review(self):
        for missing in ("OXYGEN_UNIFIED_ENTRY","BOT_ORIGIN","OXYGEN_HOSTED_VERIFIED_TEXT_BYOK",
                        "OXYGEN_HOSTED_VERIFIED_TEXT_BYOK_REVIEWED"):
            self.assertIsNone(providers.HostedVerifiedTextAPI.from_env({**PUBLIC_ENV,missing:""}))
        for missing in ("OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK","OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK_REVIEWED"):
            self.assertFalse(providers.HostedVerifiedTextAPI.from_env({**PUBLIC_ENV,missing:"0"}).public_personal)
        self.assertTrue(providers.HostedVerifiedTextAPI.from_env(PUBLIC_ENV).public_personal)
        self.assertFalse(providers.HostedVerifiedTextAPI(PUBLIC_ENV["BOT_ORIGIN"]).public_personal)
        self.assertIsNone(providers.HostedVerifiedTextAPI.from_env({**PUBLIC_ENV,"BOT_ORIGIN":"http://fixture.example"}))

    def test_catalog_slots_saturated_and_deadline_releases(self):
        self.assertTrue(audio.CATALOG_SLOTS.acquire(False))
        self.assertTrue(audio.CATALOG_SLOTS.acquire(False))
        try:
            with patch.object(audio,"_fetch") as fetch,self.assertRaises(audio.AudioError) as exc:
                audio.catalog("stt","gemini",KEY_A,lambda:True)
            self.assertEqual(exc.exception.status,429);fetch.assert_not_called()
        finally:
            audio.CATALOG_SLOTS.release();audio.CATALOG_SLOTS.release()
        with patch.object(audio,"monotonic",side_effect=[0,36]),patch.object(audio,"_fetch") as fetch,self.assertRaises(audio.AudioError):
            audio.catalog("stt","gemini",KEY_A,lambda:True)
        fetch.assert_not_called()
        self.assertTrue(audio.CATALOG_SLOTS.acquire(False));self.assertTrue(audio.CATALOG_SLOTS.acquire(False))
        audio.CATALOG_SLOTS.release();audio.CATALOG_SLOTS.release()

    def test_no_unauthenticated_switch_or_agentrouter_extension(self):
        store=providers.SessionConnections()
        with patch.object(agentrouter,"discover") as discovery:
            for flags in ({"public_personal":True},{"verified_text":True,"public_personal":True},
                          {"verified_text":True,"public_personal":False,"current":lambda:True}):
                with self.subTest(flags=flags),self.assertRaises(ValueError):
                    store.change(keys.SESSION,keys.OWNER,{**keys.discover("agentrouter",KEY_A),"freeCreditOnly":True},**flags)
            discovery.assert_not_called()

class PublicHTTP(unittest.TestCase):
    setUp=fixture.VerifiedTypedHTTP.setUp
    client=fixture.VerifiedTypedHTTP.client
    signup=fixture.VerifiedTypedHTTP.signup
    setup_pilot=fixture.VerifiedTypedHTTP.setup_pilot

    def configure(self):
        fixture.VerifiedTypedHTTP.configure(self)
        self.server.hosted_verified_text_api=providers.HostedVerifiedTextAPI.from_env({**PUBLIC_ENV,"BOT_ORIGIN":self.accounts.origin})

    def pending(self,c,provider,key,**extra):
        r=c.post("/api/provider",json={**keys.discover(provider,key),**extra})
        self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn(key,r.text)
        return r.json()["pending"]

    def select(self,c,pending,key,**extra):
        r=c.post("/api/provider",json={**keys.selection(pending),**extra})
        self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn(key,r.text)
        return r.json()

    def test_public_table_projection_requires_independent_current_gate(self):
        self.configure()
        with patch.dict("os.environ",{"CHATTPG_PUBLIC_LOCAL_TABLE_TOOLS_REVIEWED":"0"}):
            for client in (self.a,self.b):
                self.assertIn('"publicLocalTableTools": false',client.get("/account.js").text)
        with patch.dict("os.environ",{"CHATTPG_PUBLIC_LOCAL_TABLE_TOOLS_REVIEWED":"1"}):
            for client in (self.a,self.b):
                self.assertIn('"publicLocalTableTools": true',client.get("/account.js").text)
            self.server.hosted_verified_text_api.public_personal=False
            self.assertIn('"publicLocalTableTools": false',self.a.get("/account.js").text)
            self.assertIn('"publicLocalTableTools": false',self.b.get("/account.js").text)

    def test_two_nonowner_accounts_own_agentrouter_keys_only(self):
        self.configure()
        calls=[]
        def upstream(req):
            key=req.headers["authorization"].removeprefix("Bearer ")
            self.assertIn(key,(KEY_A,KEY_B));self.assertNotIn(key,str(req.url))
            host=str(req.url);self.assertTrue(host.startswith("https://agentrouter.org/v1/"))
            if req.method=="GET":
                calls.append((key,"catalog"))
                data={"object":"list","data":[{"object":"model","id":m} for m in ROUTER_MODELS]}
            else:
                body=json.loads(req.content)
                own_message="first public message" if key==KEY_A else "second public message"
                self.assertEqual(body["messages"],[{"role":"user","content":own_message}])
                self.assertEqual(body["stream"],False)
                calls.append((key,"reply"))
                data={"model":body["model"],"choices":[{"index":0,"finish_reason":"stop",
                    "message":{"role":"assistant","content":"First result" if key==KEY_A else "Second result"}}]}
            return httpx.Response(200,headers={"content-type":"application/json"},stream=httpx.ByteStream(json.dumps(data).encode()))
        with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream),trust_env=False,follow_redirects=False)):
            for c in (self.a,self.b):
                account=c.get("/account.js").text
                self.assertIn('"hostedPublicPersonalBYOK": true',account)
                self.assertIn('"hostedOwnerRouterKey": false',account)
                self.assertIn('"hostedPersonalAPI": false',account)
            self.assertEqual(self.a.post("/api/provider",json=keys.discover("agentrouter",KEY_A)).status_code,400)
            self.assertEqual(calls,[])
            pa=self.pending(self.a,"agentrouter",KEY_A,freeCreditOnly=True)
            self.assertEqual(self.b.post("/api/provider",json={**keys.selection(pa),"freeCreditOnly":True}).status_code,400)
            pb=self.pending(self.b,"agentrouter",KEY_B,freeCreditOnly=True)
            ca=self.select(self.a,pa,KEY_A,freeCreditOnly=True)["personal"]
            cb=self.select(self.b,pb,KEY_B,freeCreditOnly=True)["personal"]
            self.assertNotEqual(ca["revision"],cb["revision"])
            self.assertEqual(ca["linkedSpeechSlots"],[]);self.assertEqual(cb["linkedSpeechSlots"],[])
            self.assertEqual(self.b.post("/api/provider",json={"action":"select-model","activeRevision":ca["revision"],"model":ROUTER_MODELS[1]}).status_code,400)
            self.assertEqual(self.b.post("/api/chat",headers={"X-Oxygen-Provider":ca["revision"]},json={"message":"bad","agentRouterCurrentTurn":True}).status_code,409)
            for c,conn,key,msg,expected in ((self.a,ca,KEY_A,"first public message","First result"),(self.b,cb,KEY_B,"second public message","Second result")):
                for path in ("/api/tts","/api/transcribe","/api/skydive"):
                    self.assertEqual(c.post(path,headers={"X-Oxygen-Provider":conn["revision"]},json={}).status_code,403)
                r=c.post("/api/chat",headers={"X-Oxygen-Provider":conn["revision"]},json={"message":msg,"agentRouterCurrentTurn":True})
                self.assertEqual(r.status_code,200,r.text);self.assertIn(expected,r.text)
                self.assertNotIn(key,r.text)
            self.assertEqual(calls,[(KEY_A,"catalog"),(KEY_B,"catalog"),(KEY_A,"reply"),(KEY_B,"reply")])
            self.assertNotIn("Second result",self.a.get("/api/history").text)
            self.assertNotIn("First result",self.b.get("/api/history").text)
            # The new public gate can be revoked without retaining a stale
            # AgentRouter credential or granting owner access.
            self.server.hosted_verified_text_api.public_personal=False
            self.assertNotIn("personal",self.a.get("/api/status").json())
            self.assertEqual(self.a.post("/api/chat",headers={"X-Oxygen-Provider":ca["revision"]},json={"message":"must not send","agentRouterCurrentTurn":True}).status_code,409)
            self.assertNotIn("personal",self.b.get("/api/status").json())
            self.assertEqual(len(calls),4)
            self.assertFalse(self.accounts.providers.entries)
        for path in self.root.rglob("*"):
            if path.is_file():
                raw=path.read_bytes();self.assertNotIn(KEY_A.encode(),raw);self.assertNotIn(KEY_B.encode(),raw)

    def test_verified_public_auto_speech_two_accounts_and_revoked_binding(self):
        self.configure()
        with patch.dict("os.environ",{"OXYGEN_HOSTED_AUDIO_BYOK":"1","OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED":"1"}),patch.object(providers,"discover",return_value=("gemini-3.8-flash-lite","gemini-3.8-flash")),patch.object(audio,"catalog",side_effect=settings.catalog) as catalog:
            pa=self.pending(self.a,"gemini-typed",KEY_A)
            pb=self.pending(self.b,"gemini-typed",KEY_B)
            a=self.select(self.a,pa,KEY_A,autoSpeech=True)
            b=self.select(self.b,pb,KEY_B,autoSpeech=True)
            self.assertEqual(a["speechSetup"],{"stt":"connected","tts":"connected"})
            self.assertEqual(b["speechSetup"],{"stt":"connected","tts":"connected"})
            self.assertEqual([c.args[2] for c in catalog.call_args_list],[KEY_A,KEY_A,KEY_B,KEY_B])
            ar,br=a["personal"]["revision"],b["personal"]["revision"]
            self.assertNotEqual(a["personalSpeech"]["stt"]["revision"],b["personalSpeech"]["stt"]["revision"])
            r=self.b.post("/api/provider",json={"action":"auto-speech","activeRevision":ar,"consent":True});self.assertEqual(r.status_code,400)
            r=self.a.post("/api/provider",json={"action":"select-model","activeRevision":ar,"model":"gemini-3.8-flash"})
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()["personalSpeech"],a["personalSpeech"])
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("DELETE FROM oxygen_verified_workspace_session WHERE uid='first'")
            speech_calls=catalog.call_count
            r=self.a.post("/api/provider",json={"action":"auto-speech","activeRevision":r.json()["personal"]["revision"],"consent":True})
            self.assertEqual(r.status_code,403,r.text);self.assertEqual(catalog.call_count,speech_calls)
            self.assertEqual(self.a.get("/api/mic").json()["personalSpeech"],{"stt":None,"tts":None})
            self.assertEqual(self.b.get("/api/mic").json()["personalSpeech"],b["personalSpeech"])
            self.assertEqual(self.b.post("/api/provider",json={"action":"disconnect","activeRevision":br}).status_code,200)
            self.assertEqual(self.b.get("/api/mic").json()["personalSpeech"],{"stt":None,"tts":None})

    def test_public_flag_does_not_expose_owner_shared_quota(self):
        # Explicitly configure the separate owner-only shared pilot to prove
        # a public own-key verified user cannot inherit the owner's quota.
        shared.SharedFreeTests.configure(self)
        self.server.shared_free_text=shared.SharedFreeText.from_env(
            {**self.env,"OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS":"first@example.org"},self.server.oxygen_unified,self.accounts)
        self.server.hosted_verified_text_api=providers.HostedVerifiedTextAPI.from_env({**PUBLIC_ENV,"BOT_ORIGIN":self.accounts.origin})
        with patch.object(self.api.state.provider,"complete") as model,patch.object(self.server.shared_free_text.budget,"charge") as charge:
            self.assertEqual(self.a.post("/api/shared-free-text/status").status_code,200)
            self.assertEqual(self.b.post("/api/shared-free-text/status").status_code,403)
            self.assertEqual(self.b.post("/api/shared-free-text",json={"requestId":uuid4().hex,"message":"must not send","consent":True}).status_code,403)
            for path in ("/api/general-free-text/status","/api/shared-free-voice/status","/api/shared-free-image/status","/api/shared-tod-call/start"):
                self.assertIn(self.b.post(path).status_code,(403,404))
            # This existing GET reports configuration only. Its separate
            # authenticated eligibility POST above correctly denies this user.
            self.assertTrue(self.b.get("/api/status").json()["ownerSharedTextConfigured"])
            model.assert_not_called();charge.assert_not_called()

    def test_exact_registry_wrong_origin_and_store_unavailable_fail_closed(self):
        self.configure()
        req={**keys.discover("agentrouter",KEY_A),"freeCreditOnly":True}
        with patch.object(agentrouter,"discover") as discovery:
            self.assertEqual(self.a.post("/api/provider",json=req,headers={"Origin":"https://wrong.example"}).status_code,403)
            self.assertEqual(self.a.post("/api/provider",json=req,headers={"X-Oxygen-Workspace-Context":"stale"}).status_code,401)
            self.assertEqual(self.a.post("/api/provider",json=req,headers={"X-Forwarded-Proto":"http"}).status_code,403)
            with patch("backend.storage.production_ready",return_value=False):
                self.assertEqual(self.a.post("/api/provider",json=req).status_code,403)
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("DELETE FROM oxygen_verified_workspace_session WHERE uid='first'")
            self.assertEqual(self.a.post("/api/provider",json=req).status_code,403)
            discovery.assert_not_called()

if __name__=="__main__":unittest.main()
