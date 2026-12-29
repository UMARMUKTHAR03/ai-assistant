"""Verified-hosted typed BYOK: synthetic registry/transport, no real provider."""
import json
import sqlite3
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from backend import providers, deepseek_byok as bounds, verified_og_text as og
from backend.accounts import workspace_context
from backend.model import ModelError, ReplyCancelled
from tests import test_hosted_byok
from tests.test_deepseek_byok import stream, event
from tests.test_local_text_byok import EXTRA
from tests.test_extra_text_byok import groq_event

def sse(value):
    return ("data: "+json.dumps(value)+"\n\n").encode()

def gemini_text(value,finish=None,thought=False):
    candidate={"index":0,"content":{"role":"model","parts":[{"text":value,"thought":thought}]}}
    if finish:candidate["finishReason"]=finish
    return sse({"candidates":[candidate]})

OPENAI_MODEL="gpt-6.2-typed-fixture"
GEMINI_MODEL="gemini-3.8-flash-typed-fixture"
OPENAI_URL=og.BASE["openai-typed"]
GEMINI_URL=og.BASE["gemini-typed"]
OG={
    "openai-typed":(OPENAI_MODEL,"openAITextCurrentTurn",OPENAI_URL+"/models",OPENAI_URL+"/chat/completions",event({"role":"assistant","content":"Typed reply"},"stop")+b"data: [DONE]\n\n",
        {"object":"list","data":[{"object":"model","id":OPENAI_MODEL},{"object":"model","id":"gpt-6-realtime"}],"has_more":False}),
    "gemini-typed":(GEMINI_MODEL,"geminiTextCurrentTurn",GEMINI_URL+"/models",GEMINI_URL+"/models/"+GEMINI_MODEL+":streamGenerateContent",gemini_text("Hidden fixture reasoning",thought=True)+gemini_text("Typed reply","STOP"),
        {"models":[{"name":"models/"+GEMINI_MODEL,"supportedGenerationMethods":["generateContent"],"inputTokenLimit":32768,"outputTokenLimit":4096},{"name":"models/gemini-voice-fixture","supportedGenerationMethods":["generateContent"],"inputTokenLimit":32768,"outputTokenLimit":4096},
         {"name":"models/gemini-nano-banana-3","supportedGenerationMethods":["generateContent"],"inputTokenLimit":32768,"outputTokenLimit":4096},
         {"name":"models/gemini-omni-1.2-flash","supportedGenerationMethods":["generateContent"],"inputTokenLimit":32768,"outputTokenLimit":4096}]})
}
ALL={**EXTRA,**OG}
KEY="synthetic-verified-typed-key-only"

class VerifiedTypedTransport(unittest.TestCase):
    def client(self,handler):
        return httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=False,trust_env=False)

    def test_actual_paged_catalogs_not_static_or_specialty_models(self):
        for provider in OG:
            model,_,url,_,_,_=OG[provider];pages=[]
            def handler(req):
                self.assertEqual(str(req.url).split("?")[0],url);self.assertNotIn(KEY,str(req.url))
                if provider=="openai-typed":
                    pages.append(req.url.params.get("after"))
                    if len(pages)==1:doc={"object":"list","data":[{"object":"model","id":model}],"has_more":True,"last_id":model}
                    else:doc={"object":"list","data":[{"object":"model","id":"gpt-4o-mini"},{"object":"model","id":"gpt-audio-1"}],"has_more":False}
                else:
                    pages.append(req.url.params.get("pageToken"))
                    row={"name":"models/"+model,"supportedGenerationMethods":["generateContent"],"inputTokenLimit":32768,"outputTokenLimit":4096}
                    if len(pages)==1:doc={"models":[row],"nextPageToken":"next_fixture_token"}
                    else:doc={"models":[{**row,"name":"models/gemini-3.5-flash-new-fixture"},{**row,"name":"models/gemini-embedding-fixture"}]}
                return stream(json.dumps(doc).encode(),content_type="application/json")
            with self.subTest(provider=provider),patch.object(bounds,"_client",side_effect=lambda:self.client(handler)):
                result=providers.discover(provider,KEY)
                self.assertIn(model,result);self.assertEqual(len(result),2);self.assertEqual(len(pages),2)
            with patch.object(bounds,"_client",side_effect=lambda:self.client(lambda _:stream(b'{}',content_type="application/json"))):
                with self.assertRaises(ModelError):providers.discover(provider,KEY)

    def test_reflection_split_chunks_tools_incomplete_cancel_and_no_retry(self):
        for provider in OG:
            model,_,_,_,good,_=OG[provider]
            conn=providers.Connection(provider,KEY,(model,),model=model,search="off")
            if provider=="openai-typed":
                reflected=event({"content":KEY[:10]})+event({"content":KEY[10:]},"stop")+b"data: [DONE]\n\n"
                tool=event({"tool_calls":[{}]},"stop")+b"data: [DONE]\n\n"
                incomplete=event({"content":"partial"})
            else:
                reflected=gemini_text(KEY[:10])+gemini_text(KEY[10:],"STOP")
                tool=sse({"candidates":[{"content":{"parts":[{"functionCall":{"name":"fake"}}]},"finishReason":"STOP"}]})
                incomplete=gemini_text("partial")
            for body,status in ((reflected,200),(tool,200),(incomplete,200),(good,302),(good,429),(b"x"*(bounds.MAX_STREAM_BYTES+1),200)):
                with self.subTest(provider=provider,status=status,size=len(body)),patch.object(bounds,"_client",side_effect=lambda:self.client(lambda _:stream(body,status))) as client:
                    with self.assertRaises(ModelError) as e:og.reply(conn,"Current")
                    self.assertNotIn(KEY,str(e.exception));client.assert_called_once()
            with patch.object(bounds,"_client") as upstream:
                with self.assertRaises(ReplyCancelled):og.reply(conn,"Current",lambda:True)
                upstream.assert_not_called()

class VerifiedTypedHTTP(unittest.TestCase):
    setUp=test_hosted_byok.HostedBYOK.setUp
    client=test_hosted_byok.HostedBYOK.client
    signup=test_hosted_byok.HostedBYOK.signup
    setup_pilot=test_hosted_byok.HostedBYOK.setup_pilot

    def configure(self):
        ready=patch("backend.storage.production_ready",return_value=True);ready.start();self.addCleanup(ready.stop)
        self.setup_pilot()
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)")
            db.execute("INSERT INTO oxygen_verified_workspace_session SELECT s.digest,i.project,i.uid,?,0 FROM sessions s JOIN oxygen_firebase_native_identity i ON i.owner=s.owner",(int(time.time())-1,))
        self.server.hosted_personal_api=None
        self.server.hosted_verified_text_api=providers.HostedVerifiedTextAPI(self.accounts.origin)

    def req(self,provider,**extra):
        return {"action":"discover","activeRevision":"","provider":provider,"key":KEY,"consent":True,**extra}

    def connect(self,provider,model,client=None):
        client=client or self.a
        r=client.post("/api/provider",json=self.req(provider))
        self.assertEqual(r.status_code,200,r.text);self.assertNotIn(KEY,r.text)
        pending=r.json()["pending"];self.assertEqual(pending["models"],[model])
        payload={"action":"connect","activeRevision":"","revision":pending["revision"],"model":model,"search":"off","speech":"","consent":True}
        other=self.b if client is self.a else self.a
        self.assertEqual(other.post("/api/provider",json=payload).status_code,400)
        r=client.post("/api/provider",json=payload)
        self.assertEqual(r.status_code,200,r.text);self.assertNotIn(KEY,r.text)
        return r.json()["personal"]["revision"]

    def exercise(self,provider):
        self.configure()
        model,marker,list_url,reply_url,reply,catalog=ALL[provider];seen=[]
        def handler(req):
            seen.append(req);self.assertNotIn(KEY,str(req.url))
            if provider=="anthropic":self.assertEqual(req.headers["x-api-key"],KEY)
            elif provider=="gemini-typed":self.assertEqual(req.headers["x-goog-api-key"],KEY)
            else:self.assertEqual(req.headers["authorization"],"Bearer "+KEY)
            if req.method=="GET":
                self.assertEqual(str(req.url).split("?")[0],list_url)
                return stream(json.dumps(catalog).encode(),content_type="application/json")
            self.assertEqual(str(req.url).split("?")[0],reply_url)
            body=json.loads(req.content)
            self.assertNotIn("tools",body);self.assertNotIn("systemInstruction",body)
            if provider=="gemini-typed":
                self.assertEqual(body["contents"],[{"role":"user","parts":[{"text":"Current approved text"}]}])
            else:
                self.assertEqual(body["model"],model);self.assertEqual(body["messages"],[{"role":"user","content":"Current approved text"}])
            if provider=="openai-typed":
                self.assertFalse(body["store"]);self.assertEqual(body["max_completion_tokens"],1024);self.assertEqual(body["modalities"],["text"])
            if provider=="gemini-typed":self.assertEqual(body["generationConfig"]["responseModalities"],["TEXT"])
            return stream(reply)
        with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=False,trust_env=False)):
            rev=self.connect(provider,model)
            self.assertNotIn("personal",self.b.get("/api/status").json())
            self.assertEqual(self.a.get("/api/status").json()["personal"]["model"],model)
            headers={"X-Oxygen-Provider":rev}
            self.assertEqual(self.b.post("/api/chat",headers=headers,json={"message":"Foreign",marker:True}).status_code,409)
            self.assertEqual(self.a.post("/api/tts",headers=headers,json={"text":"No voice"}).status_code,400)
            self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"No explicit marker"}).status_code,400)
            self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"No file",marker:True,"attachments":[{"name":"x.txt","content":"private"}]}).status_code,400)
            self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"No voice",marker:True,"voice":{"session":str(uuid4()),"turn":str(uuid4())}}).status_code,400)
            r=self.a.post("/api/chat",headers=headers,json={"message":"Current approved text",marker:True,"requestId":str(uuid4())})
            self.assertEqual(r.status_code,200,r.text);self.assertNotIn(KEY,r.text);self.assertNotIn("Hidden fixture reasoning",r.text);self.assertEqual(len(seen),2)
            self.assertEqual(self.a.post("/api/provider",json={"action":"disconnect","activeRevision":rev}).status_code,200)
            self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"Stale",marker:True}).status_code,409)
        self.assertNotIn(KEY,repr(self.accounts.providers.entries))
        for path in self.root.rglob("*"):
            if path.is_file():self.assertNotIn(KEY.encode(),path.read_bytes())

    def test_openai(self):self.exercise("openai-typed")
    def test_gemini(self):self.exercise("gemini-typed")
    def test_deepseek(self):self.exercise("deepseek")
    def test_claude(self):self.exercise("anthropic")
    def test_groq(self):self.exercise("groq")

    def test_default_off_verified_native_and_owner_advanced_gate_unchanged(self):
        e={"OXYGEN_HOSTED_VERIFIED_TEXT_BYOK":"1","OXYGEN_UNIFIED_ENTRY":"pilot","BOT_ORIGIN":"https://example.org"}
        self.assertIsNone(providers.HostedVerifiedTextAPI.from_env(e))
        self.assertIsNotNone(providers.HostedVerifiedTextAPI.from_env({**e,"OXYGEN_HOSTED_VERIFIED_TEXT_BYOK_REVIEWED":"1"}))
        legacy=self.client();self.signup(legacy,"legacy-fixture")
        self.configure()
        # Legacy password account and unverified context never get this mode.
        token=legacy.cookies.get("bot_session");legacy.headers.update({"Origin":self.accounts.origin,"Host":self.accounts.origin.removeprefix("https://"),
            "Sec-Fetch-Site":"same-origin","X-Forwarded-Proto":"https","X-Oxygen-Workspace-Context":workspace_context(token)})
        with patch.object(providers,"discover") as discover:
            self.assertEqual(legacy.post("/api/provider",json=self.req("openai-typed")).status_code,403)
            self.assertIn('"hostedVerifiedTextBYOK": false',legacy.get("/account.js").text)
            self.assertIn('"hostedVerifiedTextBYOK": true',self.a.get("/account.js").text)
            for legacy_provider in ("openai","gemini"):
                self.assertEqual(self.a.post("/api/provider",json=self.req(legacy_provider)).status_code,400)
            self.assertEqual(self.a.post("/api/provider",json=self.req("openai-typed",consent=False)).status_code,400)
            self.assertEqual(self.a.post("/api/provider",headers={"X-Forwarded-Proto":"http"},json=self.req("openai-typed")).status_code,403)
            self.assertEqual(self.a.post("/api/provider",headers={"X-Oxygen-Workspace-Context":"stale"},json=self.req("openai-typed")).status_code,401)
            with patch("backend.storage.production_ready",return_value=False):
                self.assertEqual(self.b.post("/api/provider",json=self.req("openai-typed")).status_code,403)
            discover.assert_not_called()
        # Owner advanced gate remains exact: only that account has the old path.
        self.server.hosted_personal_api=providers.HostedPersonalAPI(self.accounts.origin,"first@example.org")
        with patch.object(providers,"discover",return_value=("gpt-advanced-fixture",)) as discover:
            self.assertEqual(self.b.post("/api/provider",json=self.req("openai")).status_code,400)
            self.assertEqual(self.a.post("/api/provider",json=self.req("openai")).status_code,200)
            discover.assert_called_once()

    def test_initial_exact_verified_registry_row_missing_or_mismatched_is_denied(self):
        self.configure()
        with patch.object(providers,"discover") as discover:
            with sqlite3.connect(self.accounts.db) as db:
                row=db.execute("SELECT v.digest,v.project,v.uid,v.issued,v.qr_until FROM oxygen_verified_workspace_session v JOIN sessions s ON s.digest=v.digest JOIN accounts a ON a.id=s.owner WHERE a.email='first@example.org'").fetchone()
                db.execute("DELETE FROM oxygen_verified_workspace_session WHERE digest=?",(row[0],))
            self.assertIn('"hostedVerifiedTextBYOK": false',self.a.get("/account.js").text)
            self.assertEqual(self.a.post("/api/provider",json=self.req("openai-typed")).status_code,403)
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)",(row[0],row[1],"other",row[3],row[4]))
            self.assertEqual(self.a.post("/api/provider",json=self.req("openai-typed")).status_code,403)
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("UPDATE oxygen_verified_workspace_session SET uid=?,issued=? WHERE digest=?",(row[2],int(time.time())+60,row[0]))
            self.assertEqual(self.a.post("/api/provider",json=self.req("openai-typed")).status_code,403)
            discover.assert_not_called()

    def test_disconnecting_pending_paginated_catalog_never_starts_another_get(self):
        self.configure()
        entered=threading.Event();release=threading.Event();out=[];requests=[]
        def handler(req):
            requests.append(req);entered.set();self.assertTrue(release.wait(5))
            return stream(json.dumps({"object":"list","data":[{"object":"model","id":OPENAI_MODEL}],
                    "has_more":True,"last_id":OPENAI_MODEL}).encode(),content_type="application/json")
        with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=False,trust_env=False)):
            worker=threading.Thread(target=lambda:out.append(self.a.post("/api/provider",json=self.req("openai-typed"))))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.a.post("/api/provider",json={"action":"disconnect","activeRevision":""}).status_code,200)
            finally:release.set();worker.join(8)
            self.assertFalse(worker.is_alive());self.assertEqual(len(requests),1)
            self.assertEqual(out[0].status_code,400);self.assertNotIn(KEY,out[0].text)
            self.assertFalse(self.accounts.providers.entries)

    def test_expiry_during_catalog_and_typed_reply(self):
        self.configure()
        entered=threading.Event();release=threading.Event();out=[]
        def blocked(*args):
            entered.set();self.assertTrue(release.wait(5));return (OPENAI_MODEL,)
        with patch.object(providers,"discover",side_effect=blocked):
            worker=threading.Thread(target=lambda:out.append(self.a.post("/api/provider",json=self.req("openai-typed"))))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                with sqlite3.connect(self.accounts.db) as db:db.execute("UPDATE sessions SET expires=?",(time.time()-1,))
            finally:release.set();worker.join(8)
            self.assertFalse(worker.is_alive());self.assertEqual(out[0].status_code,400)
            self.assertNotIn(KEY,out[0].text);self.assertFalse(self.accounts.providers.entries)

    def test_verified_registry_row_remapped_during_reply_suppresses_output(self):
        self.configure()
        with patch.object(providers,"discover",return_value=(OPENAI_MODEL,)):
            rev=self.connect("openai-typed",OPENAI_MODEL)
        entered=threading.Event();release=threading.Event();out=[]
        def blocked(*args):
            entered.set();self.assertTrue(release.wait(5));return "Stale native binding reply"
        with patch.object(og,"reply",side_effect=blocked):
            worker=threading.Thread(target=lambda:out.append(self.a.post("/api/chat",headers={"X-Oxygen-Provider":rev},json={"message":"Current text","openAITextCurrentTurn":True,"stream":True})))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                with sqlite3.connect(self.accounts.db) as db:
                    db.execute("UPDATE oxygen_verified_workspace_session SET uid='other' WHERE digest IN (SELECT s.digest FROM sessions s JOIN accounts a ON a.id=s.owner WHERE a.email=?)",("first@example.org",))
                self.assertTrue(self.accounts.providers.entries)
            finally:release.set();worker.join(8)
            self.assertFalse(worker.is_alive())
        self.assertEqual(len(out),1);self.assertNotIn("Stale native binding reply",out[0].text)
        self.assertIn("Stopped.",out[0].text)
        self.assertNotIn("Stale native binding reply",self.a.get("/api/history").text)

class VerifiedTypedUI(unittest.TestCase):
    setUp=test_hosted_byok.HostedBYOK.setUp
    client=test_hosted_byok.HostedBYOK.client
    signup=test_hosted_byok.HostedBYOK.signup
    setup_pilot=test_hosted_byok.HostedBYOK.setup_pilot
    configure=VerifiedTypedHTTP.configure

    def test_verified_five_choices_consent_dynamic_model_disconnect(self):
        import os
        from types import SimpleNamespace
        from playwright.sync_api import sync_playwright,expect
        self.configure();self.server.oxygen_unified.guest=SimpleNamespace(assets={})
        proxy_headers=dict(self.a.headers);token=proxy_headers.pop("cookie").split("=",1)[1]
        seen=[]
        def handler(req):
            seen.append(req)
            provider="openai-typed" if req.url.host=="api.openai.com" else "gemini-typed"
            model,_,list_url,reply_url,reply,catalog=OG[provider]
            auth="authorization" if provider=="openai-typed" else "x-goog-api-key"
            self.assertEqual(req.headers[auth],"Bearer "+KEY if provider=="openai-typed" else KEY)
            if req.method=="GET":
                self.assertEqual(str(req.url).split("?")[0],list_url)
                return stream(json.dumps(catalog).encode(),content_type="application/json")
            self.assertEqual(str(req.url).split("?")[0],reply_url)
            body=json.loads(req.content)
            self.assertEqual(body.get("messages") if provider=="openai-typed" else body.get("contents"),
                [{"role":"user","content":"Current browser typed text"}] if provider=="openai-typed" else
                [{"role":"user","parts":[{"text":"Current browser typed text"}]}])
            return stream(reply)
        with sync_playwright() as pw,patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=False,trust_env=False)):
            browser=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"))
            page=browser.new_page(viewport={"width":390,"height":844},has_touch=True,service_workers="block")
            page.context.add_cookies([{"name":"bot_session","value":token,"url":self.origin}])
            page.route("**/*",lambda route:route.fulfill(response=route.fetch(headers={**route.request.headers,**proxy_headers})) if route.request.url.startswith(self.origin+"/") else route.abort())
            page.goto(self.origin);page.wait_for_selector("#message")
            for provider,model,label in (("openai-typed",OPENAI_MODEL,"OpenAI model"),("gemini-typed",GEMINI_MODEL,"Google Gemini model")):
                before=len(seen)
                page.evaluate("window.openProvider()")
                d=page.locator(".api-panel");expect(d.locator("input[type=password]")).to_be_visible()
                picker=d.get_by_role("combobox")
                self.assertEqual(picker.locator("option").evaluate_all("xs=>xs.map(x=>x.value)"),["openai-typed","gemini-typed","deepseek","anthropic","groq","openrouter-free-key"])
                picker.select_option(provider)
                d.locator("input[type=password]").fill(KEY);d.get_by_text("Get models",exact=True).click();self.assertEqual(len(seen),before)
                d.locator("input[type=checkbox]").check();d.get_by_text("Get models",exact=True).click()
                expect(d.get_by_label(label)).to_have_value(model);self.assertEqual(len(seen),before+1)
                self.assertEqual(d.get_by_label("Dictation & voice").count(),0)
                d.get_by_text("Connect",exact=True).click();expect(d).to_be_visible()
                d.locator("input[type=checkbox]").check();d.get_by_text("Connect",exact=True).click();expect(d).to_have_count(0)
                page.wait_for_function("model=>window.personalProvider?.model===model && !input.disabled",arg=model)
                self.assertFalse(page.evaluate("k=>[localStorage,sessionStorage].some(s=>JSON.stringify(s).includes(k))",KEY))
                page.locator("#message").fill("Current browser typed text");page.locator("#send").click()
                page.wait_for_function("()=>!pendingTextTurns.size && document.body.innerText.includes('Typed reply')")
                self.assertEqual(len(seen),before+2)
                page.evaluate("window.openProvider()");d.get_by_text("Disconnect",exact=True).click();expect(d).to_have_count(0)
                self.assertNotIn("personal",self.a.get("/api/status").json())
            browser.close()
