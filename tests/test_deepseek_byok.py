"""Synthetic direct provider transport and hosted pilot boundary. No real provider calls."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from backend import deepseek_byok as ds, providers
from backend.model import ModelError, ReplyCancelled
from tests import test_hosted_byok


KEY="synthetic-test-key-only"

class RawStream(httpx.SyncByteStream):
    def __init__(self,body): self.body=body
    def __iter__(self):
        for i in range(0,len(self.body),91): yield self.body[i:i+91]

def stream(body,status=200,content_type="text/event-stream",headers=None):
    return httpx.Response(status,headers={"Content-Type":content_type,**(headers or {})},stream=RawStream(body))

def event(delta,reason=None):
    return ("data: "+json.dumps({"choices":[{"delta":delta,"finish_reason":reason}]})+"\n\n").encode()
GOOD=event({"content":"Reply ","reasoning_content":"synthetic private reasoning"})+event({"content":"only"},"stop")+b"data: [DONE]\n\n"

class DeepSeekTransportTests(unittest.TestCase):
    def client(self,handler):
        return httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=False,trust_env=False)

    def test_catalog_from_authenticated_result_and_fixed_origin(self):
        rows=[
            {"object":"model","id":"deepseek-flash"},
            {"object":"model","id":"deepseek-v4-pro"},
            {"object":"model","id":"deepseek-new-text","context_window":32768,
             "max_output_tokens":4096,"input_modalities":["text","image"],"output_modalities":["text"]},
            {"object":"model","id":"deepseek-embedding"},
            {"object":"model","id":"deepseek-unverified-new"},
            {"object":"model","id":"https://invalid.example"},
            {"object":"model","id":"deepseek-"+KEY},
        ]
        def handler(request):
            self.assertEqual(str(request.url),ds.BASE+"/models")
            self.assertEqual(request.headers["authorization"],"Bearer "+KEY)
            return stream(json.dumps({"object":"list","data":rows}).encode(),content_type="application/json")
        with patch.object(ds,"_client",side_effect=lambda:self.client(handler)):
            self.assertEqual(providers.discover("deepseek",KEY),("deepseek-flash","deepseek-new-text","deepseek-v4-pro"))
        # An empty account list must not invent any model.
        with self.assertRaises(ModelError):ds._catalog(b'{"object":"list","data":[]}',KEY)

    def test_valid_reply_only_current_text_no_tools_reasoning_or_fallback(self):
        conn=providers.Connection("deepseek",KEY,("deepseek-flash",),model="deepseek-flash",search="off")
        def handler(request):
            self.assertEqual(str(request.url),ds.BASE+"/chat/completions")
            self.assertEqual(request.headers["authorization"],"Bearer "+KEY)
            self.assertEqual(json.loads(request.content),{
                "model":"deepseek-flash","messages":[{"role":"user","content":"Current only"}],
                "stream":True,"max_tokens":1024,"thinking":{"type":"disabled"}})
            return stream(GOOD)
        progress=[]
        adapter=providers.PersonalAdapter(conn,None,[],False,"high")
        with patch.object(ds,"_client",side_effect=lambda:self.client(handler)) as transport:
            reply=adapter.reply([{"role":"user","content":"Old private"},{"role":"user","content":"Current only"}],
                instructions="Private instruction",memory=("Private memory",),articles=("Private source",),progress=progress.append)
        self.assertEqual(reply,"Reply only")
        self.assertEqual(transport.call_count,1)
        self.assertEqual(progress[0]["fragment"],"Reply only")

    def test_incomplete_redirect_output_and_cancel_are_fail_closed(self):
        conn=providers.Connection("deepseek",KEY,("deepseek-flash",),model="deepseek-flash",search="off")
        for body,status in ((event({"content":"incomplete"}),200),
                            (event({"content":"partial"},"length")+b"data: [DONE]\n\n",200),
                            (GOOD,302),(GOOD,429),(event({"content":KEY},"stop")+b"data: [DONE]\n\n",200),
                            (b"x"*(ds.MAX_STREAM_BYTES+1),200)):
            with self.subTest(status=status,size=len(body)),patch.object(ds,"_client",side_effect=lambda:self.client(lambda _:stream(body,status))):
                with self.assertRaises(ModelError):ds.reply(conn,"Hello")
        with patch.object(ds,"_client") as client:
            with self.assertRaises(ReplyCancelled):ds.reply(conn,"Hello",lambda:True)
            client.assert_not_called()
        self.assertTrue(ds.SLOTS.acquire(False)); self.assertTrue(ds.SLOTS.acquire(False))
        try:
            with self.assertRaisesRegex(ModelError,"busy"):ds.reply(conn,"Hello")
        finally:
            ds.SLOTS.release();ds.SLOTS.release()

    def test_time_and_input_guard(self):
        conn=providers.Connection("deepseek",KEY,("deepseek-flash",),model="deepseek-flash",search="off")
        with patch.object(ds,"_client") as client:
            with self.assertRaises(ModelError):ds.reply(conn,"a"*(ds.MAX_INPUT_BYTES+1))
            client.assert_not_called()
        with patch.object(ds,"monotonic",side_effect=[0,ds.DEADLINE+1]), patch.object(ds,"_client") as client:
            with self.assertRaisesRegex(ModelError,"time limit"):ds.reply(conn,"Hello")
            client.assert_not_called()


class DeepSeekHostedGateTests(unittest.TestCase):
    setUp=test_hosted_byok.HostedBYOK.setUp
    client=test_hosted_byok.HostedBYOK.client
    signup=test_hosted_byok.HostedBYOK.signup
    setup_pilot=test_hosted_byok.HostedBYOK.setup_pilot

    def test_off_allowlist_consent_models_storage_selection_revoke(self):
        self.setup_pilot()
        request={"action":"discover","provider":"deepseek","key":KEY,"activeRevision":"","consent":True}
        with patch("backend.providers.discover",return_value=("deepseek-flash","deepseek-v4-pro")) as discover:
            self.assertEqual(self.a.post("/api/provider",json=request).status_code,400)
            discover.assert_not_called()
            self.server.hosted_personal_api=providers.HostedPersonalAPI(self.accounts.origin,"first@example.org",deepseek=True)
            self.assertIn('"hostedDeepSeekAPI": true',self.a.get("/account.js").text)
            self.assertIn('"hostedDeepSeekAPI": false',self.b.get("/account.js").text)
            self.assertEqual(self.b.post("/api/provider",json=request).status_code,403)
            self.assertEqual(self.a.post("/api/provider",json={**request,"consent":False}).status_code,400)
            discover.assert_not_called()
            res=self.a.post("/api/provider",json=request)
            self.assertEqual(res.status_code,200)
            pending=res.json()["pending"]
            self.assertEqual(pending["models"],["deepseek-flash","deepseek-v4-pro"])
            self.assertNotIn(KEY,res.text)
            connect={"action":"connect","activeRevision":"","revision":pending["revision"],"model":"deepseek-v4-pro","search":"off","speech":"","consent":True}
            self.assertEqual(self.a.post("/api/provider",json={**connect,"search":"auto"}).status_code,400)
            response=self.a.post("/api/provider",json=connect)
            self.assertEqual(response.status_code,200)
            active=response.json()["personal"]; rev=active["revision"]
            self.assertNotIn(KEY,response.text)
            self.assertNotIn(KEY,self.a.get("/account.js").text)
            self.assertNotIn(KEY.encode(),self.accounts.db.read_bytes())
            headers={"X-Oxygen-Provider":rev}
            self.assertEqual(self.b.post("/api/chat",headers=headers,json={"message":"Hello","deepSeekCurrentTurn":True}).status_code,409)
            self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"Hello"}).status_code,400)
            self.assertEqual(self.a.post("/api/skydive",headers=headers,json={}).status_code,400)
            self.assertEqual(self.a.post("/api/transcribe",headers=headers,content=b"fixture").status_code,400)
            with patch.object(ds,"reply",return_value="Synthetic DeepSeek answer") as mocked:
                result=self.a.post("/api/chat",headers=headers,json={"message":"Hello","deepSeekCurrentTurn":True,"requestId":str(uuid4())})
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(mocked.call_args.args[1],"Hello")
                self.assertNotIn(KEY,result.text)
            update={"action":"update","activeRevision":rev,"revision":rev,"model":"deepseek-flash","search":"off","speech":"","consent":True}
            response=self.a.post("/api/provider",json=update)
            self.assertEqual(response.status_code,200,response.text)
            new_rev=response.json()["personal"]["revision"]
            self.assertEqual(response.json()["personal"]["model"],"deepseek-flash")
            self.assertNotEqual(new_rev,rev)
            self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"Stale","deepSeekCurrentTurn":True}).status_code,409)
            self.assertEqual(self.a.post("/api/provider",json={"action":"disconnect","activeRevision":new_rev}).status_code,200)
            self.assertNotIn("personal",self.a.get("/api/status").json())
        self.assertIsNone(providers.HostedPersonalAPI.from_env({"OXYGEN_HOSTED_DEEPSEEK_BYOK":"1"}))

    def test_per_owner_quota_and_revocation_during_discovery(self):
        self.setup_pilot()
        self.server.hosted_personal_api=providers.HostedPersonalAPI(self.accounts.origin,"first@example.org,other@example.org",deepseek=True)
        request={"action":"discover","provider":"deepseek","key":KEY,"activeRevision":"","consent":True}
        revisions=[]
        with patch("backend.providers.discover",return_value=("deepseek-flash",)):
            for client in (self.a,self.b):
                pending=client.post("/api/provider",json=request).json()["pending"]
                result=client.post("/api/provider",json={"action":"connect","activeRevision":"","revision":pending["revision"],"model":"deepseek-flash","search":"off","speech":"","consent":True})
                self.assertEqual(result.status_code,200)
                revisions.append(result.json()["personal"]["revision"])
        with patch.object(ds,"reply") as upstream:
            for _ in range(6):
                self.assertEqual(self.a.post("/api/chat",headers={"X-Oxygen-Provider":revisions[0]},json={"message":"Not explicitly submitted"}).status_code,400)
            self.assertEqual(self.a.post("/api/chat",headers={"X-Oxygen-Provider":revisions[0]},json={"message":"Limited"}).status_code,429)
            self.assertEqual(self.b.post("/api/chat",headers={"X-Oxygen-Provider":revisions[1]},json={"message":"Other account"}).status_code,400)
            upstream.assert_not_called()
        store=providers.SessionConnections()
        def lookup(*_):
            store.revoke("session")
            return ("deepseek-flash",)
        with patch("backend.providers.discover",side_effect=lookup):
            with self.assertRaises(ValueError):
                store.change("session","owner",request,hosted=True,allow_deepseek=True)
        self.assertEqual(store.entries,{})
