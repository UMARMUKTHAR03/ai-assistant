"""Attested owner/local AgentRouter; synthetic transport, never live."""
import json
import unittest
from unittest.mock import patch

import httpx
from backend import agentrouter_byok as router, deepseek_byok as bounds, providers
from backend.model import ModelError, ReplyCancelled
from tests import test_unified_provider_keys as unified

KEY = unified.SECRET
CATALOG = {"object":"list","data":[{"object":"model","id":"claude-agentrouter-fixture"},{"object":"model","id":"gpt-fixture"},{"object":"model","id":"auto"},{"object":"model","id":"vendor/image"}]}


class Catalog(unittest.TestCase):
    def mock(self, *, data=CATALOG, status=200, headers=None, raw=None, revoke=None):
        self.calls = []
        def send(req):
            self.calls.append((req.method,str(req.url)))
            if req.method=="POST":
                self.assertEqual(str(req.url),"https://agentrouter.org/v1/chat/completions")
                body=json.loads(req.content)
                self.assertEqual(body["model"],"claude-agentrouter-fixture")
                self.assertEqual(body["messages"],[{"role":"user","content":"hello fixture"}])
                self.assertEqual(set(body),{"model","messages","max_tokens","stream"})
                self.assertFalse(body["stream"])
                return httpx.Response(200,headers={"content-type":"application/json"},stream=httpx.ByteStream(json.dumps({"model":body["model"],"choices":[{"index":0,"finish_reason":"stop","message":{"role":"assistant","content":"Synthetic AgentRouter reply"}}]}).encode()))
            self.assertEqual((req.method,str(req.url)),("GET","https://agentrouter.org/v1/models"))
            self.assertEqual(req.headers["authorization"],"Bearer "+KEY)
            self.assertEqual(req.content,b"")
            if revoke:
                revoke()
            return httpx.Response(status,headers=headers or {"content-type":"application/json"},
                stream=httpx.ByteStream(raw if raw is not None else json.dumps(data).encode()))
        return patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(send),trust_env=False,follow_redirects=False))

    def test_catalog_not_claim_of_supported_models_or_paid_eligibility(self):
        with self.mock():
            self.assertEqual(router.discover(KEY),("claude-agentrouter-fixture","gpt-fixture"))
        self.assertEqual(len(self.calls),1)
        with self.mock():
            conn=providers.Connection("agentrouter",KEY,("claude-agentrouter-fixture",),model="claude-agentrouter-fixture",search="off")
            self.assertFalse(conn.status("fast")["ready"])
            self.assertFalse(conn.public()["generationAvailable"])
            self.assertFalse(conn.public()["linkedSpeechSlots"])
            with self.assertRaisesRegex(ModelError,"promotional credits only"):
                router.reply(conn,"fixture")
        self.assertEqual(self.calls,[])

    def test_denial_redirect_invalid_oversized_or_reflected_catalog(self):
        cases=(
            {"status":302,"headers":{"location":"https://co.agentrouter.org/v1/models"}},
            {"status":401},{"status":403},{"status":429},
            {"headers":{"content-type":"text/html"}}, {"headers":{"content-type":"application/json","content-encoding":"gzip"}},
            {"raw":b'{"data":[],"data":[]}'},
            {"raw":b"x"*(bounds.MAX_CATALOG_BYTES+1)},
            {"data":{"data":[{"id":KEY,"object":"model"}]}},
            {"data":{"data":[{"id":"fixture/model","object":"model"}],"has_more":True}},
        )
        for case in cases:
            with self.subTest(case=tuple(case)), self.mock(**case):
                with self.assertRaises(ModelError) as failed:
                    router.discover(KEY)
                self.assertNotIn(KEY,str(failed.exception))
                self.assertEqual(len(self.calls),1)

    def test_fixed_catalog_diagnostics_no_reflection_or_retry(self):
        marker="untrusted upstream diagnostic"
        cases=(
            ("access",{"status":401}), ("access",{"status":403}),
            ("redirect",{"status":302,"headers":{"location":"https://co.agentrouter.org/"+marker}}),
            ("billing",{"status":402}), ("rate",{"status":429}),
            ("request",{"status":404}), ("unavailable",{"status":503}),
            ("non_json",{"headers":{"content-type":"text/html"},"raw":marker.encode()}),
            ("encoding",{"headers":{"content-type":"application/json","content-encoding":"gzip"}}),
            ("shape",{"raw":b'{"data":[], "data":[]}'}),
            ("shape",{"data":{"error":{"message":marker},"data":[]}}),
            ("shape",{"data":{"object":"list","data":marker}}),
            ("shape",{"data":{"data":[{"object":"model","id":KEY}]}}),
            ("bounds",{"raw":b"x"*(bounds.MAX_CATALOG_BYTES+1)}),
            ("bounds",{"data":{"data":[{"object":"model","id":"gpt-fixture"}]*129}}),
            ("bounds",{"data":{"data":[{"object":"model","id":"gpt-fixture"}],"has_more":True}}),
            ("empty",{"data":{"object":"list","data":[]}}),
            ("empty",{"data":{"object":"list","data":[{"object":"model","id":"auto"},{"object":"model","id":"vendor/image"}]}}),
            ("empty",{"data":{"object":"list","data":[{"id":"gpt-fixture"}]}}),
        )
        for category,options in cases:
            with self.subTest(category=category,case=tuple(options)),self.mock(**options):
                with self.assertRaises(ModelError) as failed:
                    router.discover(KEY)
                message=str(failed.exception)
                status_suffix=f" (HTTP {options['status']})." if category in ("access","rate") else ""
                self.assertEqual(message,router._CATALOG_DIAGNOSTICS[category]+status_suffix+" No generation was sent.")
                self.assertNotIn(KEY,message)
                self.assertNotIn(marker,message)
                self.assertNotIn("co.agentrouter.org",message)
                self.assertEqual(self.calls,[("GET","https://agentrouter.org/v1/models")])

    def test_client_denial_is_distinct_from_unknown_key_error(self):
        cases=(
            ({"data":{"error":{"type":"unauthorized_client_error","message":"untrusted raw text"}}},True),
            ({"data":{"type":"unauthorized_client_error","success":False}},True),
            ({"data":{"error":{"message":"unauthorized_client_error"}}},False),
            ({"data":{"error":{"type":"invalid_api_key"}}},False),
            ({"data":{"error":{"type":"unauthorized_client_error","message":KEY}}},False),
            ({"headers":{"content-type":"text/html"},"raw":b"unauthorized_client_error"},False),
            ({"raw":b'{"type":"unauthorized_client_error","type":"unauthorized_client_error"}'},False),
            ({"raw":b"x"*(router.MAX_ERROR_BYTES+1)},False),
        )
        for status in (401,403):
            for options,is_client in cases:
                with self.subTest(status=status,options=tuple(options)),self.mock(status=status,**options):
                    with self.assertRaises(ModelError) as failed:router.discover(KEY)
                    expected=router.CLIENT_ACCESS_ERROR if is_client else router._CATALOG_DIAGNOSTICS["access"]
                    self.assertEqual(str(failed.exception),expected+f" (HTTP {status}). No generation was sent.")
                    self.assertNotIn(KEY,str(failed.exception))
                    self.assertEqual(self.calls,[("GET","https://agentrouter.org/v1/models")])

    def test_reply_client_denial_does_not_try_other_protocol(self):
        conn=providers.Connection("agentrouter",KEY,("gpt-fixture",),model="gpt-fixture",search="off",free_credit_only=True)
        calls=[]
        def send(req):
            calls.append((req.method,str(req.url)))
            return httpx.Response(401,headers={"content-type":"application/json"},stream=httpx.ByteStream(b'{"error":{"type":"unauthorized_client_error"}}'))
        with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(send),trust_env=False,follow_redirects=False)):
            with self.assertRaisesRegex(ModelError,"not an authorized client"):
                router.reply(conn,"hello fixture")
        self.assertEqual(calls,[("POST","https://agentrouter.org/v1/chat/completions")])

    def test_catalog_transport_timeouts_use_fixed_messages(self):
        for error,category in ((httpx.ConnectTimeout,"timeout"),(httpx.ReadTimeout,"timeout"),(httpx.ConnectError,"transport")):
            calls=[]
            def send(req):
                calls.append((req.method,str(req.url)))
                raise error(KEY+" upstream exception marker")
            with self.subTest(error=error.__name__),patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(send),trust_env=False,follow_redirects=False)):
                with self.assertRaises(ModelError) as failed:
                    router.discover(KEY)
                self.assertEqual(str(failed.exception),router._CATALOG_DIAGNOSTICS[category]+" No generation was sent.")
                self.assertNotIn(KEY,str(failed.exception))
                self.assertNotIn("upstream exception marker",str(failed.exception))
            self.assertEqual(calls,[("GET","https://agentrouter.org/v1/models")])
        with patch.object(bounds,"monotonic",side_effect=[0, bounds.DEADLINE]),patch.object(bounds,"_client") as client:
            with self.assertRaises(ModelError) as failed:
                router.discover(KEY)
            self.assertEqual(str(failed.exception),router._CATALOG_DIAGNOSTICS["timeout"]+" No generation was sent.")
            client.assert_not_called()

    def test_generation_errors_never_retry_or_fallback(self):
        conn=providers.Connection("agentrouter",KEY,("claude-agentrouter-fixture",),model="claude-agentrouter-fixture",search="off",free_credit_only=True)
        for code,body in ((402,{}),(429,{}),(302,{}),(200,{"model":"other","choices":[]}),(200,{"error":{"message":KEY}}),(200,{"model":conn.model,"choices":[{"finish_reason":"length","message":{"role":"assistant","content":"partial"}}]})):
            calls=[]
            def send(req):
                calls.append(str(req.url))
                self.assertEqual(req.method,"POST")
                return httpx.Response(code,headers={"content-type":"application/json","location":"https://co.agentrouter.org"},stream=httpx.ByteStream(json.dumps(body).encode()))
            with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(send),trust_env=False,follow_redirects=False)):
                with self.assertRaises(ModelError) as exc:
                    router.reply(conn,"hello fixture")
                self.assertNotIn(KEY,str(exc.exception))
            self.assertEqual(calls,["https://agentrouter.org/v1/chat/completions"])
        with patch.object(bounds,"_client") as client:
            with self.assertRaises(ReplyCancelled):router.reply(conn,"hello fixture",lambda:True)
            client.assert_not_called()

    def test_revocation_stops_catalog_without_metadata(self):
        live=[True]
        with self.mock(revoke=lambda:live.__setitem__(0,False)):
            with self.assertRaises(ReplyCancelled):
                router.discover(KEY,lambda force=False:not live[0])
        self.assertEqual(len(self.calls),1)


class EntryPoints(unittest.TestCase):
    setUp=unified.UnifiedHTTP.setUp
    client=unified.UnifiedHTTP.client
    signup=unified.UnifiedHTTP.signup
    configure=unified.UnifiedHTTP.configure
    setup_pilot=unified.UnifiedHTTP.setup_pilot

    def exercise(self,hosted):
        self.configure(hosted)
        mock=Catalog(); req={**unified.discover("agentrouter",KEY),"freeCreditOnly":True}
        with mock.mock():
            if hosted:
                self.assertEqual(self.b.post("/api/provider",json=req).status_code,403)
                self.assertEqual(mock.calls,[])
            r=self.a.post("/api/provider",json={**req,"freeCreditOnly":False})
            self.assertEqual(r.status_code,400,r.text);self.assertEqual(mock.calls,[])
            r=self.a.post("/api/provider",json=req)
            self.assertEqual(r.status_code,200,r.text)
            pending=r.json()["pending"]
            self.assertEqual(pending["models"],["claude-agentrouter-fixture","gpt-fixture"])
            self.assertTrue(pending["generationAvailable"])
            self.assertNotIn(KEY,r.text)
            r=self.a.post("/api/provider",json=unified.selection(pending))
            self.assertEqual(r.status_code,400,r.text)
            r=self.a.post("/api/provider",json={**unified.selection(pending),"freeCreditOnly":True})
            self.assertEqual(r.status_code,200,r.text)
            conn=r.json()["personal"]
            self.assertTrue(conn["generationAvailable"])
            self.assertNotIn(KEY,r.text)
            status=self.a.get("/api/status").json()
            self.assertTrue(status["ready"])
            self.assertIn("not independently verified",status["message"])
            self.assertTrue(status["personal"]["generationAvailable"])
            self.assertNotIn("personal",self.b.get("/api/status").json())
            for path in ("/api/skydive","/api/tts","/api/transcribe","/api/transcribe/preview"):
                r=self.a.post(path,headers={"X-Oxygen-Provider":conn["revision"]},json={"message":"do not send","agentRouterCurrentTurn":True})
                self.assertEqual(r.status_code,403,r.text)
                self.assertEqual(r.json()["error"],router.TEXT_ONLY)
            r=self.a.post("/api/chat",headers={"X-Oxygen-Provider":conn["revision"]},json={"message":"hello fixture","agentRouterCurrentTurn":True})
            self.assertEqual(r.status_code,200,r.text)
            self.assertIn("Synthetic AgentRouter reply",r.text)
            r=self.a.post("/api/provider",json={"action":"disconnect","activeRevision":conn["revision"]})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(mock.calls,[("GET","https://agentrouter.org/v1/models"),("POST","https://agentrouter.org/v1/chat/completions")])
        for path in self.root.rglob("*"):
            if path.is_file():
                self.assertNotIn(KEY.encode(),path.read_bytes())

    def test_catalog_diagnostic_reaches_http_without_activating(self):
        self.configure(True)
        req={**unified.discover("agentrouter",KEY),"freeCreditOnly":True}
        mock=Catalog()
        with mock.mock(headers={"content-type":"text/html"},raw=KEY.encode()+b" invalid upstream page"):
            r=self.a.post("/api/provider",json=req)
            self.assertEqual(r.status_code,400,r.text)
            self.assertEqual(r.json()["error"],router._CATALOG_DIAGNOSTICS["non_json"]+" No generation was sent.")
            self.assertNotIn(KEY,r.text)
            self.assertNotIn("invalid upstream page",r.text)
            self.assertEqual(mock.calls,[("GET","https://agentrouter.org/v1/models")])
            self.assertNotIn("personal",self.a.get("/api/status").json())

    def test_owner_only_catalog_and_typed_generation(self):self.exercise(True)
    def test_local_catalog_and_typed_generation(self):self.exercise(False)

    def test_verified_general_and_legacy_owner_flags_cannot_activate(self):
        store=providers.SessionConnections()
        with patch.object(router,"discover") as mock:
            for flags in ({"verified_text":True},{"hosted":True},{}):
                with self.subTest(flags=flags),self.assertRaises(ValueError):
                    store.change(unified.SESSION,unified.OWNER,{**unified.discover("agentrouter",KEY),"freeCreditOnly":True},**flags)
            mock.assert_not_called()


if __name__=="__main__":
    unittest.main()
