"""Local signed-in extra text providers; real HTTP/catalog parsers, synthetic transport only."""
import json
import threading
import sqlite3
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from app import local_personal_keys_allowed
from backend import deepseek_byok as bounds, extra_text_byok as extra, providers
from backend.accounts import workspace_context
from tests import test_accounts
from tests.test_deepseek_byok import stream, GOOD
from tests.test_extra_text_byok import claude_reply, groq_reply

EXTRA={
    "deepseek":("deepseek-new-fixture","deepSeekCurrentTurn",bounds.BASE+"/models",bounds.BASE+"/chat/completions",GOOD,
        {"object":"list","data":[{"object":"model","id":"deepseek-new-fixture","input_modalities":["text"],"output_modalities":["text"],"context_window":32768,"max_output_tokens":4096},{"object":"model","id":"deepseek-embedding"},{"object":"model","id":"deepseek-unverified-model"}]}),
    "anthropic":("claude-new-fixture","anthropicCurrentTurn",extra.BASE["anthropic"]+"/models",extra.BASE["anthropic"]+"/messages",claude_reply(),
        {"data":[{"type":"model","id":"claude-new-fixture","max_tokens":4096,"lifecycle":"active"},{"type":"model","id":"claude-retired-fixture","lifecycle":"retired"}],"has_more":False}),
    "groq":("new-fixture-text","groqCurrentTurn",extra.BASE["groq"]+"/models",extra.BASE["groq"]+"/chat/completions",groq_reply(),
        {"object":"list","data":[{"object":"model","id":"new-fixture-text","active":True,"input_modalities":["text"],"output_modalities":["text"],"context_window":32768,"max_completion_tokens":4096},{"object":"model","id":"whisper-large-v3","active":True},{"object":"model","id":"unknown-no-capability","active":True}]})
}

class LocalTypedBYOK(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def local(self,enabled=True):
        self.server.local_personal_keys=local_personal_keys_allowed("127.0.0.1",{})
        self.server.local_text_byok=enabled

    def account(self,client,name):
        fields=self.signup(client,name)
        token=client.cookies.get("bot_session")
        client.headers.update({"X-Oxygen-Workspace-Context":workspace_context(token),"Sec-Fetch-Site":"same-origin"})
        return fields

    @staticmethod
    def request(provider,key,**override):
        return {"action":"discover","provider":provider,"key":key,"activeRevision":"","consent":True,**override}

    def connect(self,client,provider,key,model):
        r=client.post("/api/provider",json=self.request(provider,key))
        self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn(key,r.text)
        pending=r.json()["pending"]
        self.assertEqual(pending["models"],[model])
        r=client.post("/api/provider",json={"action":"connect","activeRevision":"","revision":pending["revision"],"model":model,"search":"off","speech":"","consent":True})
        self.assertEqual(r.status_code,200,r.text);self.assertNotIn(key,r.text)
        return r.json()["personal"]["revision"]

    def test_default_off_remote_and_strict_local_context_consent(self):
        self.local(False);self.account(self.a,"local-default")
        self.assertIn('"localTextBYOK": false',self.a.get("/account.js").text)
        key="fixture-local-key-only"
        with patch.object(providers,"discover") as discover:
            self.assertEqual(self.a.post("/api/provider",json=self.request("deepseek",key)).status_code,400)
            self.server.local_text_byok=True
            self.server.local_personal_keys=False
            self.assertIn('"localTextBYOK": false',self.a.get("/account.js").text)
            self.assertEqual(self.a.post("/api/provider",json=self.request("deepseek",key)).status_code,403)
            self.local(True)
            self.assertIn('"localTextBYOK": true',self.a.get("/account.js").text)
            self.assertEqual(self.a.post("/api/provider",headers={"Sec-Fetch-Site":"same-site"},json=self.request("deepseek",key)).status_code,403)
            self.assertEqual(self.a.post("/api/provider",json=self.request("deepseek",key,consent=False)).status_code,400)
            self.assertEqual(self.a.post("/api/provider",headers={"X-Oxygen-Workspace-Context":"stale"},json=self.request("deepseek",key)).status_code,401)
            raw=json.dumps(self.request("deepseek",key)).removesuffix("}")+', "consent":true}'
            self.assertEqual(self.a.post("/api/provider",content=raw,headers={"Content-Type":"application/json"}).status_code,400)
            context=self.a.headers.pop("X-Oxygen-Workspace-Context")
            self.assertEqual(self.a.post("/api/provider",json=self.request("deepseek",key)).status_code,403)
            self.a.headers["X-Oxygen-Workspace-Context"]=context
            discover.assert_not_called()

    def test_actual_dynamic_catalogs_current_text_and_isolation(self):
        self.local()
        for provider,(model,marker,list_url,reply_url,answer,catalog) in EXTRA.items():
            with self.subTest(provider=provider):
                a=self.client();b=self.client()
                self.account(a,provider+"-one");self.account(b,provider+"-other")
                key="synthetic-"+provider+"-fixture-key-only";sent=[]
                def upstream(req):
                    sent.append(req)
                    self.assertNotIn(key,str(req.url))
                    auth="x-api-key" if provider=="anthropic" else "authorization"
                    self.assertEqual(req.headers[auth],key if provider=="anthropic" else "Bearer "+key)
                    if req.method=="GET":
                        self.assertEqual(str(req.url).split("?")[0],list_url)
                        return stream(json.dumps(catalog).encode(),content_type="application/json")
                    self.assertEqual(str(req.url),reply_url)
                    data=json.loads(req.content)
                    self.assertEqual(data["model"],model)
                    self.assertEqual(data["messages"],[{"role":"user","content":"Only this new typed message"}])
                    self.assertNotIn("tools",data)
                    return stream(answer)
                with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream),follow_redirects=False,trust_env=False)):
                    rev=self.connect(a,provider,key,model)
                    status=a.get("/api/status").json()
                    self.assertEqual(status["personal"]["model"],model);self.assertNotIn("personal",b.get("/api/status").json())
                    headers={"X-Oxygen-Provider":rev}
                    self.assertEqual(b.post("/api/chat",headers=headers,json={"message":"Other",marker:True}).status_code,409)
                    self.assertEqual(a.post("/api/transcribe",headers=headers,content=b"no audio").status_code,400)
                    self.assertEqual(a.post("/api/chat",headers=headers,json={"message":"Not approved"}).status_code,400)
                    r=a.post("/api/chat",headers=headers,json={"message":"Only this new typed message",marker:True,"requestId":str(uuid4())})
                    self.assertEqual(r.status_code,200,r.text);self.assertNotIn(key,r.text)
                    self.assertEqual(len(sent),2)
                    self.assertEqual(a.post("/api/provider",json={"action":"disconnect","activeRevision":rev}).status_code,200)
                    self.assertNotIn("personal",a.get("/api/status").json())
                    self.assertEqual(a.post("/api/chat",headers=headers,json={"message":"Stale",marker:True}).status_code,409)
                self.assertNotIn(key,repr(self.accounts.providers.entries))
                for f in self.root.rglob("*"):
                    if f.is_file():self.assertNotIn(key.encode(),f.read_bytes())

    def test_local_revocation_cancels_inflight_before_reply_or_history(self):
        self.local();self.account(self.a,"revocation")
        key="fixture-local-revocation-key-only";model="deepseek-flash"
        with patch.object(providers,"discover",return_value=(model,)):
            rev=self.connect(self.a,"deepseek",key,model)
        entered=threading.Event();release=threading.Event();cancelled_seen=[];out=[]
        def blocked(conn,msg,cancelled):
            entered.set();self.assertTrue(release.wait(5))
            cancelled_seen.append(cancelled())
            return "Late revoked fixture result"
        with patch.object(bounds,"reply",side_effect=blocked):
            worker=threading.Thread(target=lambda:out.append(self.a.post("/api/chat",headers={"X-Oxygen-Provider":rev},json={"message":"Revoked text","deepSeekCurrentTurn":True,"stream":True})))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.a.post("/api/provider",json={"action":"disconnect","activeRevision":rev}).status_code,200)
            finally:release.set();worker.join(8)
            self.assertFalse(worker.is_alive());self.assertEqual(cancelled_seen,[True])
            self.assertEqual(len(out),1);self.assertNotIn("Late revoked fixture result",out[0].text)
            self.assertNotIn("Late revoked fixture result",self.a.get("/api/history").text)

    def test_expired_login_row_stops_late_reply_even_if_key_remains_in_memory(self):
        self.local();fields=self.account(self.a,"expiry-race")
        key="fixture-local-expiry-key-only";model="deepseek-flash"
        with patch.object(providers,"discover",return_value=(model,)):
            rev=self.connect(self.a,"deepseek",key,model)
        entered=threading.Event();release=threading.Event();out=[]
        def late(conn,msg,cancelled):
            entered.set();self.assertTrue(release.wait(5))
            return "Late expired fixture result"
        with patch.object(bounds,"reply",side_effect=late):
            worker=threading.Thread(target=lambda:out.append(self.a.post("/api/chat",headers={"X-Oxygen-Provider":rev},json={"message":"Expired text","deepSeekCurrentTurn":True,"stream":True})))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                with sqlite3.connect(self.accounts.db) as db:
                    db.execute("UPDATE sessions SET expires=?",(time.time()-1,))
                self.assertTrue(self.accounts.providers.entries)  # separate key TTL remains
            finally:release.set();worker.join(8)
            self.assertFalse(worker.is_alive())
        self.assertEqual(len(out),1);self.assertNotIn("Late expired fixture result",out[0].text)
        self.assertIn("Stopped.",out[0].text)
        self.a.headers.pop("X-Oxygen-Workspace-Context",None)
        self.assertEqual(self.a.post("/auth/login",json=fields).status_code,200)
        self.assertNotIn("Late expired fixture result",self.a.get("/api/history").text)

    def test_transport_reflected_key_never_reaches_progress_or_history(self):
        self.local();self.account(self.a,"reflection")
        key="fixture-local-reflected-key-only";model="deepseek-flash"
        with patch.object(providers,"discover",return_value=(model,)):
            rev=self.connect(self.a,"deepseek",key,model)
        with patch.object(bounds,"reply",return_value="Reflected "+key):
            r=self.a.post("/api/chat",headers={"X-Oxygen-Provider":rev},json={"message":"Synthetic","deepSeekCurrentTurn":True,"stream":True})
            self.assertNotIn(key,r.text);self.assertIn("error",r.text)
        self.assertNotIn(key,self.a.get("/api/history").text)
