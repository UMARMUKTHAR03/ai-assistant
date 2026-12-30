"""Synthetic Claude/Groq catalog, transport and tenant tests. No real credentials."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from backend import extra_text_byok as api, deepseek_byok as bounds, providers
from backend.model import ModelError, ReplyCancelled
from tests import test_hosted_byok
from tests.test_deepseek_byok import stream

CLAUDE_KEY="synthetic-claude-key-only"
GROQ_KEY="synthetic-groq-key-only"

def claude_event(kind,**fields):
    return ("event: "+kind+"\ndata: "+json.dumps({"type":kind,**fields})+"\n\n").encode()

def claude_reply(reason="end_turn",delta_kind="text_delta"):
    return b"".join((
        claude_event("message_start",message={"type":"message","role":"assistant","content":[]}),
        claude_event("content_block_start",index=0,content_block={"type":"text","text":""}),
        claude_event("content_block_delta",index=0,delta={"type":delta_kind,"text":"Claude fixture"}),
        claude_event("content_block_stop",index=0),
        claude_event("message_delta",delta={"stop_reason":reason}),
        claude_event("message_stop"),
    ))

def groq_event(delta,reason=None):
    return ("data: "+json.dumps({"choices":[{"delta":delta,"finish_reason":reason}]})+"\n\n").encode()

def groq_reply(reason="stop"):
    return (groq_event({"role":"assistant","content":"Groq fixture","reasoning":"not a visible answer"},reason)
            +b"data: [DONE]\n\n")

def connection(provider):
    key,model=(CLAUDE_KEY,"claude-sonnet-fixture") if provider=="anthropic" else (GROQ_KEY,"openai/gpt-oss-20b")
    return providers.Connection(provider,key,(model,),model=model,search="off")

class AdditionalTypedProviderTransportTests(unittest.TestCase):
    def client(self,handler):
        return httpx.Client(transport=httpx.MockTransport(handler),follow_redirects=False,trust_env=False)

    def test_claude_pagination_account_models_fixed_version_and_key(self):
        expected=["claude-opus-fixture","claude-sonnet-fixture"]
        seen=[]
        def handler(request):
            self.assertEqual(str(request.url).split("?")[0],api.BASE["anthropic"]+"/models")
            self.assertEqual(request.headers["x-api-key"],CLAUDE_KEY)
            self.assertEqual(request.headers["anthropic-version"],"2023-06-01")
            self.assertNotIn("authorization",request.headers)
            self.assertNotIn(CLAUDE_KEY,str(request.url))
            after=request.url.params.get("after_id")
            seen.append(after)
            if after is None:
                data=[{"type":"model","id":"claude-sonnet-fixture","max_tokens":4096,"lifecycle":"active"}]
                result={"data":data,"has_more":True,"last_id":"claude-sonnet-fixture"}
            else:
                self.assertEqual(after,"claude-sonnet-fixture")
                result={"data":[{"type":"model","id":"claude-opus-fixture","lifecycle":"deprecated"},
                                {"type":"model","id":"claude-retired-fixture","lifecycle":"retired"},
                                {"type":"model","id":"https://invalid.example"},
                                {"type":"model","id":"claude-"+CLAUDE_KEY}],
                        "has_more":False}
            return stream(json.dumps(result).encode(),content_type="application/json")
        with patch.object(bounds,"_client",side_effect=lambda:self.client(handler)):
            self.assertEqual(list(providers.discover("anthropic",CLAUDE_KEY)),expected)
        self.assertEqual(seen,[None,"claude-sonnet-fixture"])

    def test_incomplete_paginated_catalog_and_malformed_provider_never_guess(self):
        cursor="claude-sonnet-fixture"
        data={"type":"model","id":cursor}
        body=json.dumps({"data":[data],"has_more":True,"last_id":cursor}).encode()
        with patch.object(bounds,"_client",side_effect=lambda:self.client(lambda _:stream(body,content_type="application/json"))):
            with self.assertRaises(ModelError):providers.discover("anthropic",CLAUDE_KEY)
        with patch.object(bounds,"_client") as client:
            with self.assertRaises(ValueError):providers.discover([],CLAUDE_KEY)
            client.assert_not_called()

    def test_groq_dynamic_account_catalog_and_text_classifier(self):
        data=[
            {"object":"model","id":"openai/gpt-oss-20b","active":True},
            {"object":"model","id":"qwen/qwen3.8-27b","active":True},
            {"object":"model","id":"whisper-large-v3","active":True},
            {"object":"model","id":"groq/compound","active":True},
            {"object":"model","id":"openai/gpt-oss-safeguard-20b","active":True},
            {"object":"model","id":"openai/gpt-oss-120b","active":False},
            {"object":"model","id":"unknown-unclassified","active":True},
            {"object":"model","id":"new-text-model","active":True,"input_modalities":["text"],
             "output_modalities":["text"],"context_window":32768,"max_completion_tokens":4096}
        ]
        def handler(request):
            self.assertEqual(str(request.url),api.BASE["groq"]+"/models")
            self.assertEqual(request.headers["authorization"],"Bearer "+GROQ_KEY)
            self.assertNotIn("x-api-key",request.headers)
            return stream(json.dumps({"object":"list","data":data}).encode(),content_type="application/json")
        with patch.object(bounds,"_client",side_effect=lambda:self.client(handler)):
            self.assertEqual(providers.discover("groq",GROQ_KEY),("new-text-model","openai/gpt-oss-20b","qwen/qwen3.8-27b"))
        # No static list or fallback when catalog is empty.
        empty=stream(b'{"object":"list","data":[]}',content_type="application/json")
        with patch.object(bounds,"_client",side_effect=lambda:self.client(lambda _:empty)):
            with self.assertRaises(ModelError):providers.discover("groq",GROQ_KEY)

    def test_correct_protocol_and_only_current_text_per_providers(self):
        for name in ("anthropic","groq"):
            conn=connection(name)
            def handler(request):
                path="/messages" if name=="anthropic" else "/chat/completions"
                self.assertEqual(str(request.url),api.BASE[name]+path)
                if name=="anthropic":
                    self.assertEqual(request.headers["x-api-key"],CLAUDE_KEY)
                    self.assertNotIn("authorization",request.headers)
                else:
                    self.assertEqual(request.headers["authorization"],"Bearer "+GROQ_KEY)
                    self.assertNotIn("x-api-key",request.headers)
                limit="max_tokens" if name=="anthropic" else "max_completion_tokens"
                self.assertEqual(json.loads(request.content),{"model":conn.model,"stream":True,limit:1024,
                    "messages":[{"role":"user","content":"Current only"}]})
                return stream(claude_reply() if name=="anthropic" else groq_reply())
            adapter=providers.PersonalAdapter(conn,None,[],False,"high")
            progress=[]
            with self.subTest(provider=name),patch.object(bounds,"_client",side_effect=lambda:self.client(handler)) as client:
                answer=adapter.reply([{"role":"assistant","content":"Private older history"},{"role":"user","content":"Current only"}],
                    memory=("private memory",),instructions="Private instruction",articles=("Private article",),progress=progress.append)
                self.assertEqual(answer,("Claude" if name=="anthropic" else "Groq")+" fixture")
                self.assertEqual(progress[0]["fragment"],answer)
                self.assertEqual(client.call_count,1)

    def test_current_claude_default_thinking_is_discarded_without_increasing_budget(self):
        start=claude_event("message_start",message={"type":"message","role":"assistant","content":[]})
        thinking=(claude_event("content_block_start",index=0,content_block={"type":"thinking","thinking":"","signature":""})
            +claude_event("content_block_delta",index=0,delta={"type":"thinking_delta","thinking":""})
            +claude_event("content_block_delta",index=0,delta={"type":"signature_delta","signature":"private-signature"})
            +claude_event("content_block_stop",index=0)
            +claude_event("content_block_start",index=1,content_block={"type":"redacted_thinking","data":"opaque-private"})
            +claude_event("content_block_stop",index=1))
        answer=(claude_event("content_block_start",index=2,content_block={"type":"text","text":""})
            +claude_event("content_block_delta",index=2,delta={"type":"text_delta","text":"Visible reply"})
            +claude_event("content_block_stop",index=2)
            +claude_event("message_delta",delta={"stop_reason":"end_turn"})
            +claude_event("message_stop"))
        for mid in ("claude-fable-5-2","claude-opus-5-6","claude-sonnet-5-6","claude-haiku-5-5"):
            conn=providers.Connection("anthropic",CLAUDE_KEY,(mid,),model=mid,search="off")
            def handler(req):
                self.assertEqual(req.url.path,"/v1/messages")
                self.assertEqual(req.headers["x-api-key"],CLAUDE_KEY)
                self.assertEqual(json.loads(req.content),{"model":mid,"messages":[{"role":"user","content":"Hi"}],
                    "stream":True,"max_tokens":bounds.MAX_TOKENS,"output_config":{"effort":"low"}})
                return stream(start+thinking+answer)
            with self.subTest(model=mid),patch.object(bounds,"_client",side_effect=lambda:self.client(handler)) as upstream:
                self.assertEqual(api.reply(conn,"Hi"),"Visible reply")
                upstream.assert_called_once()
        # A tool or unexpected delta is not made safe by appearing in thinking.
        poisoned=(start+claude_event("content_block_start",index=0,content_block={"type":"thinking","thinking":""})
            +claude_event("content_block_delta",index=0,delta={"type":"input_json_delta","partial_json":"{}"}))
        with patch.object(bounds,"_client",side_effect=lambda:self.client(lambda _:stream(poisoned))):
            with self.assertRaises(ModelError):api.reply(conn,"Hi")

    def test_fail_closed_incomplete_tool_nonstop_and_cancel(self):
        for name,body in (
            ("anthropic",claude_reply("max_tokens")),("anthropic",claude_reply(delta_kind="input_json_delta")),
            ("anthropic",claude_reply()[:-30]),("groq",groq_reply("length")),
            ("groq",groq_event({"tool_calls":[{}]},"stop")+b"data: [DONE]\n\n"),("groq",groq_reply()[:-16])):
            with self.subTest(provider=name),patch.object(bounds,"_client",side_effect=lambda:self.client(lambda _:stream(body))):
                with self.assertRaises(ModelError):api.reply(connection(name),"Hello")
        for name in ("anthropic","groq"):
            with patch.object(bounds,"_client") as client:
                with self.assertRaises(ReplyCancelled):api.reply(connection(name),"Hello",lambda:True)
                with self.assertRaises(ModelError):api.reply(connection(name),"x"*(bounds.MAX_INPUT_BYTES+1))
                client.assert_not_called()
            with patch.object(bounds,"_client",side_effect=lambda:self.client(lambda _:stream(b"",302))):
                with self.assertRaises(ModelError):api.reply(connection(name),"Hello")
        self.assertTrue(bounds.SLOTS.acquire(False));self.assertTrue(bounds.SLOTS.acquire(False))
        try:
            with self.assertRaisesRegex(ModelError,"busy"):api.reply(connection("groq"),"Hello")
        finally:
            bounds.SLOTS.release();bounds.SLOTS.release()

class AdditionalTypedProviderHostedTests(unittest.TestCase):
    setUp=test_hosted_byok.HostedBYOK.setUp
    setup_pilot=test_hosted_byok.HostedBYOK.setup_pilot
    client=test_hosted_byok.HostedBYOK.client
    signup=test_hosted_byok.HostedBYOK.signup

    def test_independent_default_off_consent_owner_and_switch_quota(self):
        self.setup_pilot()
        def lookup(provider,key):
            self.assertEqual(key,CLAUDE_KEY if provider=="anthropic" else GROQ_KEY)
            return connection(provider).models
        def payload(name,key):
            return {"action":"discover","provider":name,"key":key,"activeRevision":"","consent":True}
        with patch("backend.providers.discover",side_effect=lookup) as discover:
            request=payload("anthropic",CLAUDE_KEY)
            self.assertEqual(self.a.post("/api/provider",json=request).status_code,400)
            discover.assert_not_called()
            self.server.hosted_personal_api=providers.HostedPersonalAPI(self.accounts.origin,"first@example.org",anthropic=True)
            script=self.a.get("/account.js").text
            self.assertIn('"hostedAnthropicAPI": true',script)
            self.assertIn('"hostedGroqAPI": false',script)
            self.assertEqual(self.b.post("/api/provider",json=request).status_code,403)
            self.assertEqual(self.a.post("/api/provider",json=payload("groq",GROQ_KEY)).status_code,400)
            discover.assert_not_called()
            pending=self.a.post("/api/provider",json=request).json()["pending"]
            def connect(pending,name):
                r=self.a.post("/api/provider",json={"action":"connect","activeRevision":"","revision":pending["revision"],
                    "model":connection(name).model,"search":"off","speech":"","consent":True})
                self.assertEqual(r.status_code,200,r.text)
                self.assertNotIn(connection(name).key,r.text)
                return r.json()["personal"]["revision"]
            old=connect(pending,"anthropic")
            headers={"X-Oxygen-Provider":old}
            with patch.object(api,"reply",return_value="Synthetic Claude") as upstream:
                result=self.a.post("/api/chat",headers=headers,json={"message":"Hello","anthropicCurrentTurn":True,"requestId":str(uuid4())})
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(upstream.call_args.args[0].provider,"anthropic")
                self.assertEqual(upstream.call_args.args[1],"Hello")
            self.assertEqual(self.a.post("/api/provider",json={"action":"disconnect","activeRevision":old}).status_code,200)
            self.server.hosted_personal_api=providers.HostedPersonalAPI(self.accounts.origin,"first@example.org",anthropic=True,groq=True)
            pending=self.a.post("/api/provider",json=payload("groq",GROQ_KEY)).json()["pending"]
            rev=connect(pending,"groq")
            self.assertNotEqual(rev,old)
            self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"Old","anthropicCurrentTurn":True}).status_code,409)
            headers={"X-Oxygen-Provider":rev}
            self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"Wrong","anthropicCurrentTurn":True}).status_code,409)
            self.assertEqual(self.a.post("/api/transcribe",headers=headers,content=b"fixture").status_code,400)
            with patch.object(api,"reply",return_value="Synthetic Groq") as upstream:
                result=self.a.post("/api/chat",headers=headers,json={"message":"Groq","groqCurrentTurn":True,"requestId":str(uuid4())})
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(upstream.call_args.args[0].provider,"groq")
                self.assertEqual(upstream.call_args.args[0].key,GROQ_KEY)
            with patch.object(api,"reply") as upstream:
                # Quota is shared by these personal typed pilots even after switching.
                for _ in range(3):
                    self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"No explicit turn marker"}).status_code,400)
                self.assertEqual(self.a.post("/api/chat",headers=headers,json={"message":"Rate limited","groqCurrentTurn":True}).status_code,429)
                upstream.assert_not_called()
            self.assertEqual(self.a.post("/api/provider",json={"action":"disconnect","activeRevision":rev}).status_code,200)
            self.assertNotIn("personal",self.a.get("/api/status").json())
            for key in (CLAUDE_KEY,GROQ_KEY):
                self.assertNotIn(key.encode(),self.accounts.db.read_bytes())
                self.assertNotIn(key,self.a.get("/account.js").text)
        self.assertIsNone(providers.HostedPersonalAPI.from_env({"OXYGEN_HOSTED_ANTHROPIC_BYOK":"1","OXYGEN_HOSTED_GROQ_BYOK":"1"}))
