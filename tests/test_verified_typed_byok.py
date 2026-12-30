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

    def test_retired_gemini_ids_filtered_without_silent_substitution(self):
        # Dec 2026 Google aliases can change model/price; catalog is not proof
        # of access. Do not advertise retired IDs or synthesize replacements.
        current=("gemini-3.5-flash-lite","gemini-3.6-flash","gemini-helium")
        retired=("gemini-2.5-flash","gemini-3.5-flash","gemini-3.7-flash","gemini-3-pro-preview","gemini-3.1-flash-lite-preview")
        def row(mid):
            return {"name":"models/"+mid,"supportedGenerationMethods":["generateContent"],
                    "inputTokenLimit":32768,"outputTokenLimit":65536}
        response={"models":[row(x) for x in (*retired,*current,"gemini-nano-banana-3")]}
        with patch.object(bounds,"_client",side_effect=lambda:self.client(lambda _:stream(json.dumps(response).encode(),content_type="application/json"))):
            self.assertEqual(og.discover("gemini-typed",KEY),current)
        with patch.object(bounds,"_client") as upstream:
            for mid in retired:
                stale=providers.Connection("gemini-typed",KEY,(mid,),model=mid,search="off")
                with self.assertRaisesRegex(ModelError,"model is retired"):og.reply(stale,"hello")
            upstream.assert_not_called()

    def test_current_gemini_metadata_and_reasoning_bounds(self):
        # Documented SSE envelopes, split answer, hidden thoughts, opaque
        # signatures, and separate provider metadata. Nothing but final text.
        for mid,thinking in (
                ("gemini-3.5-flash-lite",{"thinkingLevel":"MINIMAL","includeThoughts":False}),
                ("gemini-3.6-flash",{"thinkingLevel":"MINIMAL","includeThoughts":False}),
                ("gemini-3.8-flash",{"thinkingLevel":"LOW","includeThoughts":False}),
                ("gemini-helium",{"thinkingLevel":"MINIMAL","includeThoughts":False}),
                ("gemini-4-hydrogen",{"thinkingLevel":"LOW","includeThoughts":False}),
                ("gemini-4-neon",{"thinkingLevel":"LOW","includeThoughts":False}),
                ("gemini-4-carbon",{"thinkingLevel":"LOW","includeThoughts":False}),
                ("gemini-3.1-flash-lite",{"thinkingLevel":"MINIMAL","includeThoughts":False}),
                ("gemini-2.5-flash-lite",{"thinkingBudget":0,"includeThoughts":False})):
            conn=providers.Connection("gemini-typed",KEY,(mid,),model=mid,search="off")
            chunks=(sse({"modelVersion":mid,"responseId":"fixture-response"})
                    +gemini_text("hidden fixture thought",thought=True)
                    +sse({"candidates":[{"index":0,"content":{"role":"model","parts":[{"text":"Hello ","partMetadata":{"fixture":"discard"},"thoughtSignature":"opaque-fixture"}]},"finishReason":""}]})
                    +gemini_text("Umar")
                    +sse({"candidates":[{"index":0,"finishReason":"STOP"}],"usageMetadata":{"candidatesTokenCount":2}})
                    +sse({"usageMetadata":{"totalTokenCount":5},"modelVersion":mid}))
            seen=[]
            def handler(req):
                seen.append(req)
                self.assertEqual(req.method,"POST")
                self.assertEqual(str(req.url).split("?")[0],GEMINI_URL+"/models/"+mid+":streamGenerateContent")
                self.assertEqual(req.url.params["alt"],"sse")
                self.assertEqual(req.headers["x-goog-api-key"],KEY)
                self.assertNotIn(KEY,str(req.url))
                self.assertEqual(json.loads(req.content),{"contents":[{"role":"user","parts":[{"text":"hello"}]}],
                    "generationConfig":{"maxOutputTokens":1024,"candidateCount":1,"responseModalities":["TEXT"],"thinkingConfig":thinking}})
                self.assertEqual(req.extensions["timeout"]["read"],og.GEMINI_IDLE_SECONDS)
                return stream(chunks)
            with self.subTest(mid=mid),patch.object(bounds,"_client",side_effect=lambda:self.client(handler)):
                self.assertEqual(og.reply(conn,"hello"),"Hello Umar")
                self.assertEqual(len(seen),1)
        # Unknown API-returned IDs don't get guessed thinking parameters.
        config=og._gemini_generation_config("gemini-3.8-flash-new-fixture")
        self.assertNotIn("thinkingConfig",config)

    def test_gemini_distinct_safe_failures_no_retry_or_partial(self):
        mid="gemini-3.5-flash-lite"
        conn=providers.Connection("gemini-typed",KEY,(mid,),model=mid,search="off")
        poison=KEY+" should never be in an error"
        incomplete=gemini_text("Partial not published")
        rows=[
            (400,b"", "HTTP 400"),
            (404,b"", "HTTP 404"),
            (403,b"", "free-tier eligibility"),
            (429,b"", "quota"),
            (503,b"", "temporarily unavailable"),
            (200,incomplete+gemini_text("more","MAX_TOKENS"),"response limit"),
            (200,incomplete+gemini_text("more","CONTINUATION"),"response limit"),
            (200,incomplete+gemini_text("more","SAFETY"),"content or account policy"),
            (200,sse({"promptFeedback":{"blockReason":"SAFETY"}}),"blocked this request"),
            (200,sse({"modelStatus":{"modelStage":"RETIRED"}}),"selected model is retired"),
            (200,incomplete,"before completing"),
            (200,gemini_text("", "STOP"),"without visible text"),
            (200,sse({"candidates":[{"content":{"parts":[{"inlineData":{"data":"not-text"}}]},"finishReason":"STOP"}]}),"complete supported response"),
            (200,gemini_text(KEY[:10])+gemini_text(KEY[10:],"STOP"),"complete supported response"),
        ]
        for status,raw,reason in rows:
            with self.subTest(status=status,reason=reason),patch.object(bounds,"_client",side_effect=lambda:self.client(lambda _:stream(raw if status==200 else poison.encode(),status))) as upstream:
                with self.assertRaisesRegex(ModelError,reason) as e:og.reply(conn,"hello")
                self.assertNotIn(KEY,str(e.exception));self.assertNotIn("Partial not published",str(e.exception))
                self.assertIn("No other provider was used",str(e.exception));upstream.assert_called_once()
        def timeout(req):
            raise httpx.ReadTimeout(poison,request=req)
        with patch.object(bounds,"_client",side_effect=lambda:self.client(timeout)) as upstream:
            with self.assertRaisesRegex(ModelError,"time limit") as e:og.reply(conn,"hello")
            self.assertNotIn(KEY,str(e.exception));upstream.assert_called_once()

    def test_manual_model_errors_keep_exact_key_and_endpoint_without_fallback(self):
        cases=(("gemini-4-neon",429,"paid tier, not the Free tier"),
               ("gemini-2.5-flash-lite",404,"previous access"),
               ("gemini-3.6-flash","timeout","15-second response idle time limit"),
               ("gemini-helium","timeout","15-second response idle time limit"),
               ("gemini-3.5-flash-lite",200,None))
        for mid,status,error in cases:
            seen=[]
            conn=providers.Connection("gemini-typed",KEY,(mid,),model=mid,search="off")
            def handler(req):
                seen.append(req)
                self.assertEqual(str(req.url).split("?")[0],GEMINI_URL+"/models/"+mid+":streamGenerateContent")
                self.assertEqual(req.headers["x-goog-api-key"],KEY)
                self.assertNotIn(KEY,str(req.url))
                self.assertEqual(json.loads(req.content)["generationConfig"]["maxOutputTokens"],bounds.MAX_TOKENS)
                self.assertEqual(req.extensions["timeout"]["read"],og.GEMINI_IDLE_SECONDS)
                if status=="timeout":raise httpx.ReadTimeout(KEY,request=req)
                return stream(gemini_text("Hello","STOP") if status==200 else KEY.encode(),status)
            with self.subTest(model=mid),patch.object(bounds,"_client",side_effect=lambda:self.client(handler)):
                if error:
                    with self.assertRaisesRegex(ModelError,error) as exc:og.reply(conn,"Hi")
                    self.assertNotIn(KEY,str(exc.exception))
                    self.assertIn("No other provider was used",str(exc.exception))
                else:self.assertEqual(og.reply(conn,"Hi"),"Hello")
            self.assertEqual(len(seen),1)

    def test_current_openai_general_models_use_bounded_low_effort_and_specialty_not_listed(self):
        listed=("gpt-6.3-astra","gpt-6.2-sol","gpt-6.1-terra","gpt-6-luna")
        catalog={"object":"list","data":[{"object":"model","id":mid} for mid in (*listed,"gpt-6.2-cyber","gpt-6-live-1","gpt-6-codex")]}
        seen=[]
        def handler(req):
            seen.append(req)
            self.assertEqual(req.headers["authorization"],"Bearer "+KEY)
            if req.method=="GET":
                self.assertEqual(req.url.path,"/v1/models")
                return stream(json.dumps(catalog).encode(),content_type="application/json")
            self.assertEqual(req.url.path,"/v1/chat/completions")
            body=json.loads(req.content)
            self.assertIn(body["model"],listed)
            self.assertEqual(body["reasoning_effort"],"low")
            self.assertEqual(body["max_completion_tokens"],bounds.MAX_TOKENS)
            self.assertEqual(body["service_tier"],"default")
            self.assertEqual(body["messages"],[{"role":"user","content":"Hi"}])
            self.assertFalse(body["store"])
            return stream(event({"content":"Hello"},"stop")+b"data: [DONE]\n\n")
        with patch.object(bounds,"_client",side_effect=lambda:self.client(handler)):
            models=og.discover("openai-typed",KEY)
            self.assertEqual(models,tuple(sorted(listed)))
            for mid in listed:
                self.assertEqual(og.reply(providers.Connection("openai-typed",KEY,models,model=mid,search="off"),"Hi"),"Hello")
        self.assertEqual(len(seen),5)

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

    def test_owner_gemini_catalog_connect_real_adapter_error_and_reply(self):
        # Reproduce the user's actual owner-only hosted route. Upstream wires
        # are synthetic; every request uses the real HTTP application handler.
        from backend.hosted_oauth import HostedOAuth
        self.configure()
        self.server.hosted_verified_text_api=None
        self.server.hosted_personal_api=providers.HostedPersonalAPI(self.accounts.origin,"first@example.org")
        self.server.hosted_oauth=HostedOAuth(self.accounts.origin,openrouter=True,
                                           openrouter_test_emails="first@example.org,other@example.org")
        self.assertIn('"hostedOwnerRouterKey": true',self.a.get("/account.js").text)
        self.assertIn('"hostedOwnerRouterKey": false',self.b.get("/account.js").text)
        mid="gemini-3.5-flash-lite"
        model_row={"name":"models/"+mid,"supportedGenerationMethods":["generateContent"],
                    "inputTokenLimit":32768,"outputTokenLimit":65536}
        seen=[]
        def handler(req):
            self.assertEqual(req.headers["x-goog-api-key"],KEY)
            self.assertNotIn(KEY,str(req.url))
            seen.append(req.method)
            if req.method=="GET":
                self.assertEqual(str(req.url).split("?")[0],GEMINI_URL+"/models")
                catalog={"models":[model_row,{**model_row,"name":"models/gemini-2.5-flash"},
                                   {**model_row,"name":"models/gemini-3.5-flash"}]}
                return stream(json.dumps(catalog).encode(),content_type="application/json")
            self.assertEqual(str(req.url).split("?")[0],GEMINI_URL+"/models/"+mid+":streamGenerateContent")
            self.assertEqual(json.loads(req.content)["contents"],[{"role":"user","parts":[{"text":"hello"}]}])
            if seen.count("POST")==1:
                return stream(json.dumps({"error":{"code":404,"message":KEY}}).encode(),404,content_type="application/json")
            return stream(sse({"modelVersion":mid})+gemini_text("Owner hello","STOP"))
        with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=False,trust_env=False)):
            r=self.b.post("/api/provider",json=self.req("gemini-typed"))
            self.assertEqual(r.status_code,403);self.assertEqual(seen,[])
            r=self.a.post("/api/provider",json=self.req("gemini-typed"))
            self.assertEqual(r.status_code,200,r.text)
            pending=r.json()["pending"]
            self.assertEqual(pending["models"],[mid])
            r=self.a.post("/api/provider",json={"action":"connect","activeRevision":"","revision":pending["revision"],"model":mid,"search":"off","speech":"","consent":True})
            self.assertEqual(r.status_code,200,r.text)
            headers={"X-Oxygen-Provider":r.json()["personal"]["revision"]}
            payload={"message":"hello","geminiTextCurrentTurn":True,"requestId":str(uuid4())}
            err=self.a.post("/api/chat",headers=headers,json=payload)
            self.assertEqual(seen,["GET","POST"])
            self.assertIn("HTTP 404",err.text);self.assertNotIn(KEY,err.text)
            self.assertIn("No other provider was used",err.text)
            self.assertNotIn("Owner hello",self.a.get("/api/history").text)
            # Only this explicitly user-initiated second request may call upstream.
            reply=self.a.post("/api/chat",headers=headers,json={**payload,"requestId":str(uuid4())})
            self.assertEqual(reply.status_code,200,reply.text);self.assertIn("Owner hello",reply.text)
            self.assertNotIn(KEY,reply.text);self.assertEqual(seen,["GET","POST","POST"])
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
            # The broad reviewed native gate alone retains the existing menu.
            # Both explicit public-personal flags add the seventh provider to
            # a verified non-owner account; no provider traffic is triggered.
            baseline=len(seen)
            flags={"OXYGEN_UNIFIED_ENTRY":"pilot","BOT_ORIGIN":self.accounts.origin,
                   "OXYGEN_HOSTED_VERIFIED_TEXT_BYOK":"1","OXYGEN_HOSTED_VERIFIED_TEXT_BYOK_REVIEWED":"1",
                   "OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK":"1","OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK_REVIEWED":"1"}
            # Production loads reviewed flags on service startup. Reconstruct
            # that exact gate in this fixture rather than pretending an env edit
            # changes the already-created server object during a page reload.
            with patch.dict(os.environ,flags),patch.object(self.server,"hosted_verified_text_api",providers.HostedVerifiedTextAPI.from_env(flags)):
                page.reload()
                page.wait_for_function("()=>window.account?.hostedPublicPersonalBYOK===true && !window.account.hostedOwnerRouterKey && !input.disabled")
                page.locator("#composer-model-pill").click()
                page.get_by_role("button",name="Model & API settings",exact=True).click()
                d=page.get_by_role("dialog",name="Model & API")
                expect(page.locator("#full-settings-view")).to_be_visible()
                picker=d.get_by_label("Provider",exact=True)
                expect(picker).to_be_visible()
                self.assertEqual(picker.locator("option").evaluate_all("xs=>xs.map(x=>x.value)"),["openai-typed","gemini-typed","deepseek","anthropic","groq","openrouter-free-key","agentrouter"])
                picker.select_option("agentrouter")
                expect(d.get_by_role("checkbox")).to_have_count(0)
                expect(d).to_contain_text("Balance is not independently verified")
                d.get_by_role("button",name="Close",exact=True).click()
                expect(d).to_have_count(0)
                self.assertEqual(len(seen),baseline)
            browser.close()
