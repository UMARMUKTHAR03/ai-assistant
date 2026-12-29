"""Local account settings browser flow, synthetic provider catalog and response only."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
import json
import os
import secrets

import httpx
from playwright.sync_api import sync_playwright, expect
from app import Chat, Handler, ThreadingHTTPServer, local_personal_keys_allowed
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs, TestTranscriptionAdapter
from backend import deepseek_byok as ds, personal_audio as audio
from tests.test_deepseek_byok import stream, GOOD
from tests.browser_assistant_controls import ready
from tests.browser_unified_picker import linked_picker,agentrouter_picker,auto_voice_picker

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw,patch.dict(os.environ,{"OXYGEN_LOCAL_AUDIO_BYOK":"1"}):
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f"http://127.0.0.1:{server.server_port}"
        server.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()))
        server.local_personal_keys=local_personal_keys_allowed("127.0.0.1",{})
        server.local_text_byok=False
        Thread(target=server.serve_forever,daemon=True).start()
        key="synthetic-ui-local-key-only";model="deepseek-browser-fixture"
        seen=[];blocked=[];errors=[];gemini_seen=[];audio_seen=[]
        voice_key="synthetic-local-linked-gemini-key"
        def mock_voice(method,provider,secret,path,check,**kwargs):
            assert (method,provider,secret,path)==("GET","gemini",voice_key,"/models") and check()
            audio_seen.append("GET")
            return "application/json",json.dumps({"models":[{"name":"models/gemini-transcribe-1"},{"name":"models/gemini-3.8-flash-tts"}]}).encode()
        agentrouter_key="synthetic-ui-agentrouter-key";agentrouter_seen=[]
        def upstream(req):
            if req.url.host=="agentrouter.org":
                assert req.headers["authorization"]=="Bearer "+agentrouter_key and agentrouter_key not in str(req.url)
                agentrouter_seen.append((req.method,req.url.path))
                if req.method=="GET":
                    assert req.url.path=="/v1/models"
                    value={"object":"list","data":[{"id":"claude-agentrouter-fixture","object":"model"}]}
                else:
                    assert req.method=="POST" and req.url.path=="/v1/chat/completions"
                    assert json.loads(req.content)=={"model":"claude-agentrouter-fixture","messages":[{"role":"user","content":"One manually authorized AgentRouter message"}],"stream":False,"max_tokens":1024}
                    value={"model":"claude-agentrouter-fixture","choices":[{"index":0,"finish_reason":"stop","message":{"role":"assistant","content":"AgentRouter fixture reply"}}]}
                return stream(json.dumps(value).encode(),content_type="application/json")
            if req.url.host=="generativelanguage.googleapis.com":
                assert req.method=="GET" and req.url.path.endswith("/models") and req.headers["x-goog-api-key"]==voice_key and voice_key not in str(req.url)
                gemini_seen.append("GET")
                return stream(json.dumps({"models":[{"name":"models/gemini-3.5-flash-lite","supportedGenerationMethods":["generateContent"],"inputTokenLimit":32768,"outputTokenLimit":8192}]}).encode(),content_type="application/json")
            seen.append(req)
            assert req.headers["authorization"]=="Bearer "+key and key not in str(req.url)
            if req.url.host=="openrouter.ai":
                if req.url.path=="/api/v1/key":
                    return stream(json.dumps({"data":{"is_free_tier":True,"is_management_key":False,"is_provisioning_key":False,"organization_id":None,"free_model_daily_requests":{"limit":10,"remaining":9,"used":1}}}).encode(),content_type="application/json")
                if req.url.path=="/api/v1/credits":
                    return stream(json.dumps({"data":{"total_credits":0,"total_usage":0}}).encode(),content_type="application/json")
                if req.url.path=="/api/v1/models":
                    return stream(json.dumps({"data":[{"id":"openrouter/free"},{"id":"vendor/notfree","pricing":{"prompt":"1","completion":"1"}}]}).encode(),content_type="application/json")
                data=json.loads(req.content)
                assert req.url.path=="/api/v1/chat/completions" and data["model"]=="openrouter/free"
                assert data["provider"]=={"allow_fallbacks":False,"max_price":{"prompt":0,"completion":0,"request":0}}
                assert data["messages"]==[{"role":"user","content":"One free key message"}]
                assert data["plugins"]==[{"id":"web","enabled":False}]
                return stream(json.dumps({"choices":[{"finish_reason":"stop","message":{"content":"Router free reply"}}],"usage":{"cost":0}}).encode(),content_type="application/json")
            if req.method=="GET":
                assert str(req.url)==ds.BASE+"/models"
                value={"object":"list","data":[{"object":"model","id":model,"input_modalities":["text"],
                       "output_modalities":["text"],"context_window":32768,"max_output_tokens":4096},
                       {"object":"model","id":"deepseek-embedding"}]}
                return stream(json.dumps(value).encode(),content_type="application/json")
            assert str(req.url)==ds.BASE+"/chat/completions"
            data=json.loads(req.content)
            assert data["model"]==model and data["messages"]==[{"role":"user","content":"One reviewed local typed message"}]
            return stream(GOOD)
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            ctx=browser.new_context(service_workers="block",viewport={"width":1363,"height":936})
            def route(r):
                if r.request.url.startswith(origin+"/"):return r.continue_()
                blocked.append(r.request.url);return r.abort()
            ctx.route("**/*",route)
            assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Local fixture","email":secrets.token_hex(5)+"@example.test","password":secrets.token_urlsafe(16)}).ok
            page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(origin);ready(page,"window.account && typeof window.openProvider==='function' && (document.querySelector('#message')?.disabled===false)")
            page.evaluate("window.openProvider()")
            d=page.get_by_role("dialog",name="Model & API")
            expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
            expect(d.get_by_role("combobox")).to_have_count(1)
            assert d.get_by_role("combobox").locator("option").evaluate_all("xs=>xs.map(x=>x.value)")==["openai","gemini"]
            d.get_by_role("button",name="Close",exact=True).click()
            server.local_text_byok=True
            page.reload();ready(page,"window.account?.localTextBYOK && (document.querySelector('#message')?.disabled===false) && typeof window.openProvider==='function'")
            with patch.object(ds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream),follow_redirects=False,trust_env=False)):
                page.evaluate("window.openProvider()")
                expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                choose=d.get_by_role("combobox")
                assert choose.locator("option").evaluate_all("xs=>xs.map(x=>x.value)")==["openai-typed","gemini-typed","deepseek","anthropic","groq","openrouter-free-key","agentrouter"]
                choose.select_option("deepseek")
                keyfield=d.get_by_placeholder("Paste your API key");keyfield.fill(key)
                d.get_by_role("button",name="Get models").click();assert not seen
                expect(keyfield).to_have_value(key)
                d.get_by_role("checkbox").check()
                d.get_by_role("button",name="Get models").click()
                expect(d.get_by_role("button",name="Connect",exact=True)).to_be_visible()
                assert len(seen)==1 and key not in d.inner_text()
                assert d.get_by_role("combobox").first.locator("option").evaluate_all("xs=>xs.map(x=>x.value)")==[model]
                d.get_by_role("button",name="Connect",exact=True).click()
                assert not page.evaluate("Boolean(window.personalProvider)")
                d.get_by_role("checkbox").check();d.get_by_role("button",name="Connect",exact=True).click()
                expect(d).to_have_count(0)
                ready(page,"window.personalProvider?.model==='deepseek-browser-fixture' && (document.querySelector('#message')?.disabled===false)")
                page.locator("#message").fill("One reviewed local typed message")
                page.locator("#send").click()
                ready(page,"document.body.innerText.includes('Reply only') && !pendingTextTurns.size")
                assert len(seen)==2
                page.evaluate("window.openProvider()")
                expect(d.get_by_role("button",name="Disconnect",exact=True)).to_be_visible()
                d.get_by_role("button",name="Disconnect",exact=True).click()
                expect(d).to_have_count(0)
                ready(page,"!window.personalProvider")
                page.evaluate("window.openProvider()")
                expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                d.get_by_role("combobox").select_option("openrouter-free-key")
                d.get_by_placeholder("Paste your API key").fill(key)
                d.get_by_role("checkbox").check();d.get_by_role("button",name="Get models").click()
                expect(d.get_by_role("button",name="Connect",exact=True)).to_be_visible()
                assert d.get_by_role("combobox").first.locator("option").evaluate_all("xs=>xs.map(x=>x.value)")==["openrouter/free"]
                d.get_by_role("checkbox").check();d.get_by_role("button",name="Connect",exact=True).click()
                expect(d).to_have_count(0)
                ready(page,"window.personalProvider?.model==='openrouter/free' && (document.querySelector('#message')?.disabled===false)")
                page.locator("#message").fill("One free key message");page.locator("#send").click()
                ready(page,"document.body.innerText.includes('Router free reply') && !pendingTextTurns.size")
                page.evaluate("window.openProvider()");expect(d.get_by_role("button",name="Check free quota")).to_be_visible()
                d.get_by_role("button",name="Check free quota").click()
                expect(d.get_by_role("status")).to_contain_text("9 of 10 daily free requests remaining")
                d.get_by_role("button",name="Disconnect",exact=True).click();expect(d).to_have_count(0);ready(page,"!window.personalProvider")
                router_paths=[req.url.path for req in seen if req.url.host=="openrouter.ai"]
                assert router_paths==["/api/v1/key","/api/v1/models","/api/v1/key","/api/v1/credits","/api/v1/chat/completions","/api/v1/key"],router_paths
                with patch.object(audio,"_fetch",side_effect=mock_voice):
                    linked_picker(page,voice_key)
                assert gemini_seen==["GET"] and audio_seen==["GET","GET"]
                with patch.object(audio,"_fetch",side_effect=mock_voice):
                    auto_voice_picker(page,voice_key,server.accounts)
                assert gemini_seen==["GET","GET"] and audio_seen==["GET","GET","GET","GET"]
                agentrouter_picker(page,agentrouter_key,agentrouter_seen,server.accounts)
                assert not blocked and not errors,(blocked,errors)
            ctx.close();browser.close()
            print("PASS: default-off two existing choices; explicit enabled seven choices, no request on consent refusal, authentic dynamic compatible catalog, typed current message only, disconnect, manual OpenRouter free key with price preflight, same unified picker and linked mic/speech without duplicate keys, AgentRouter attested manual typed-only mode; synthetic provider.",flush=True)
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
