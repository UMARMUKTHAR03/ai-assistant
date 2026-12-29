"""Actual existing provider protocol and explicit context/file envelope."""
import json
import os
import unittest
from unittest.mock import patch
import httpx
from backend import deepseek_byok as bounds,providers,gemini_context as context
from tests import test_unified_provider_keys as base
from tests import test_verified_typed_byok as typed
from tests.test_deepseek_byok import stream
from tests import test_public_personal_byok as public

FREE={"is_free_tier":True,"is_management_key":False,"is_provisioning_key":False,"organization_id":None}

class AllTypedContext(unittest.TestCase):
    setUp=base.UnifiedHTTP.setUp
    client=base.UnifiedHTTP.client
    signup=base.UnifiedHTTP.signup
    configure=base.UnifiedHTTP.configure
    setup_pilot=base.UnifiedHTTP.setup_pilot

    def test_six_local_provider_context_protocols_and_downloads(self):
        self.configure(False)
        with patch.object(self.accounts,"allow",return_value=True):
            for provider in sorted(context.SUPPORTED_PROVIDERS):
                with self.subTest(provider=provider):
                    marker="openRouterFreeKeyCurrentTurn" if provider=="openrouter-free-key" else typed.ALL[provider][1]
                    model="openrouter/free" if provider=="openrouter-free-key" else typed.ALL[provider][0]
                    key="synthetic-context-"+provider+"-credential"
                    with patch.object(providers,"discover",return_value=(model,)):
                        r=self.a.post("/api/provider",json=base.discover(provider,key))
                        self.assertEqual(r.status_code,200,r.text)
                    r=self.a.post("/api/provider",json=base.selection(r.json()["pending"]))
                    self.assertEqual(r.status_code,200,r.text)
                    conn=r.json()["personal"];self.assertTrue(conn["contextFiles"])
                    h={"X-Oxygen-Provider":conn["revision"]}
                    seen=[]
                    def upstream(req):
                        self.assertNotIn(key,str(req.url))
                        if provider=="openrouter-free-key":
                            self.assertEqual(req.url.host,"openrouter.ai")
                            self.assertEqual(req.headers["authorization"],"Bearer "+key)
                            if req.method=="GET":
                                seen.append(req.url.path)
                                data=FREE if req.url.path.endswith("/key") else {"total_credits":0,"total_usage":0}
                                return stream(json.dumps({"data":data}).encode(),content_type="application/json")
                        else:self.assertEqual(str(req.url).split("?")[0],typed.ALL[provider][3])
                        body=json.loads(req.content)
                        message=(body["contents"][0]["parts"][0]["text"] if provider=="gemini-typed" else body["messages"][0]["content"])
                        assert len(message.encode())<=8000
                        self.assertNotIn(key,message)
                        self.assertNotIn("tools",body);self.assertNotIn("tool_choice",body)
                        if provider=="openrouter-free-key":
                            self.assertEqual(body["provider"],{"allow_fallbacks":False,"max_price":{"prompt":0,"completion":0,"request":0}})
                            self.assertEqual(body["plugins"],[{"id":"web","enabled":False}])
                        seen.append(message)
                        if provider=="openrouter-free-key":return stream(json.dumps({"choices":[{"message":{"role":"assistant","content":"Fixture"},"finish_reason":"stop"}],"usage":{"cost":0}}).encode(),content_type="application/json")
                        return stream(typed.ALL[provider][4])
                    def send(message,thread="__draft__",attachment=None,consent=True):
                        return self.a.post("/api/chat",headers=h,json={"message":message,"threadId":thread,marker:True,
                            "attachments":[attachment] if attachment else [],**({"typedContextConsent":True} if consent else {})})
                    with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream),trust_env=False,follow_redirects=False)):
                        file=self.a.post("/api/attachments",headers={"X-Chat-Upload":"1","X-File-Name":"fixture.txt"},content=b"Selected BLUEBIRD")
                        self.assertEqual(file.status_code,200,file.text)
                        self.assertEqual(send("Read file",attachment=file.json(),consent=False).status_code,400)
                        self.assertFalse(seen)
                        r=send("Read selected file",attachment=file.json());self.assertEqual(r.status_code,200,r.text)
                        thread=r.json()["threadId"]
                        payload=json.loads(seen[-1].removeprefix(context.HEADER))
                        self.assertEqual(payload["selectedFileExcerpts"][0]["text"],"Selected BLUEBIRD")
                        r=send("Create a DOCX overview",thread=thread);self.assertEqual(r.status_code,200,r.text)
                        self.assertEqual(r.json()["messages"][-1]["files"][0]["name"],"document.docx")
                        payload=json.loads(seen[-1].removeprefix(context.HEADER))
                        self.assertIn("Read selected file",str(payload["recentChat"]))
                        self.assertNotIn("BLUEBIRD",seen[-1])
                        self.assertIn("Create a DOCX",payload["latestUser"])
                    r=self.a.post("/api/provider",json={"action":"disconnect","activeRevision":conn["revision"]})
                    self.assertEqual(r.status_code,200,r.text)

    def test_agentrouter_explicit_consent_does_not_grant_context(self):
        self.configure(False)
        with patch.object(providers,"discover",return_value=("claude-agentrouter-fixture",)):
            r=self.a.post("/api/provider",json={**base.discover("agentrouter",base.SECRET),"freeCreditOnly":True})
        r=self.a.post("/api/provider",json={**base.selection(r.json()["pending"]),"freeCreditOnly":True})
        self.assertEqual(r.status_code,200,r.text)
        conn=r.json()["personal"];self.assertNotIn("contextFiles",conn)
        with patch.object(bounds,"_client") as upstream:
            r=self.a.post("/api/chat",headers={"X-Oxygen-Provider":conn["revision"]},
                json={"message":"Hello","threadId":"__draft__","agentRouterCurrentTurn":True,"typedContextConsent":True})
            self.assertEqual(r.status_code,400,r.text);upstream.assert_not_called()

class PublicTypedContext(unittest.TestCase):
    setUp=public.PublicHTTP.setUp
    client=public.PublicHTTP.client
    signup=public.PublicHTTP.signup
    setup_pilot=public.PublicHTTP.setup_pilot
    configure=public.PublicHTTP.configure
    pending=public.PublicHTTP.pending
    select=public.PublicHTTP.select

    def test_other_public_context_uses_own_review_gate(self):
        self.configure()
        with patch.object(providers,"discover",return_value=("deepseek-new-fixture",)):
            conn=self.select(self.a,self.pending(self.a,"deepseek",public.KEY_A),public.KEY_A)["personal"]
        def send():return self.a.post("/api/chat",headers={"X-Oxygen-Provider":conn["revision"]},
                            json={"message":"First", "threadId":"__draft__","deepSeekCurrentTurn":True,"typedContextConsent":True})
        with patch.dict(os.environ,{"CHATTPG_PUBLIC_GEMINI_CONTEXT_REVIEWED":"1","CHATTPG_PUBLIC_TYPED_CONTEXT_REVIEWED":"0"}),patch("backend.deepseek_byok.reply") as reply:
            self.assertIn('"publicTypedContext": false',self.a.get("/account.js").text)
            self.assertEqual(send().status_code,400);reply.assert_not_called()
        with patch.dict(os.environ,{"CHATTPG_PUBLIC_GEMINI_CONTEXT_REVIEWED":"0","CHATTPG_PUBLIC_TYPED_CONTEXT_REVIEWED":"1"}),patch("backend.deepseek_byok.reply",return_value="Synthetic") as reply:
            self.assertIn('"publicTypedContext": true',self.a.get("/account.js").text)
            self.assertEqual(send().status_code,200);reply.assert_called_once()
            self.assertEqual(reply.call_args.args[0].key,public.KEY_A)

if __name__=="__main__":unittest.main()
