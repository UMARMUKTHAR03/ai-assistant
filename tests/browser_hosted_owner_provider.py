"""Exact HTTPS hosted owner provider settings, native session registry and mocked upstream only."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
import json, os, secrets, sqlite3, ssl, subprocess, time
import httpx
from playwright.sync_api import expect,sync_playwright
from app import Chat
from backend.accounts import Accounts,digest
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.hosted_oauth import HostedOAuth
from backend.model import MockAdapter
from backend.providers import HostedPersonalAPI
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from backend import deepseek_byok as ds
from tests.browser_assistant_controls import ready
from tests.browser_workspace_boot_navigation import TLSFixtureServer,Quiet,ROOT
from tests.test_deepseek_byok import stream

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        path=Path(tmp)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-keyout",str(path/"tls.key"),"-out",str(path/"tls.crt")],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(path/"tls.crt",path/"tls.key")
        server=TLSFixtureServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())),tls)
        server.accounts=Accounts(path/"data",lambda p:Chat(p,MockAdapter()))
        origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
        server.local_personal_keys=False;server.hosted_verified_text_api=None
        server.hosted_personal_api=HostedPersonalAPI(origin,"first@example.org")
        server.hosted_oauth=HostedOAuth(origin,openrouter=True,openrouter_test_emails="first@example.org,other@example.org")
        project="fixture-project"
        server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=None,origin=origin)
        server.oxygen_unified.signup_exchange=SimpleNamespace(project=project,extended_sessions=True,verify_workspace_session=lambda *_:None)
        NativeFirebaseExchange.initialize(server.accounts.db)
        with sqlite3.connect(server.accounts.db) as db:
            db.execute("CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)")
        Thread(target=server.serve_forever,daemon=True).start()
        key="synthetic-ui-hosted-router-key";seen=[];outside=[];errors=[]
        def upstream(req):
            assert req.url.host=="openrouter.ai" and req.headers["authorization"]=="Bearer "+key and key not in str(req.url)
            seen.append((req.method,req.url.path))
            if req.url.path=="/api/v1/key":value={"data":{"free_model_daily_requests":{"limit":10,"remaining":9,"used":1}}}
            elif req.url.path=="/api/v1/models":value={"data":[{"id":"openrouter/free"},{"id":"vendor/paid","pricing":{"prompt":"1","completion":"1"}}]}
            else:
                assert req.url.path=="/api/v1/chat/completions"
                data=json.loads(req.content)
                assert data["model"]=="openrouter/free" and data["messages"]==[{"role":"user","content":"Owner manual key message"}]
                assert data["provider"]=={"allow_fallbacks":False,"max_price":{"prompt":0,"completion":0,"request":0}}
                value={"choices":[{"finish_reason":"stop","message":{"content":"Owner manual router reply"}}],"usage":{"cost":0}}
            return stream(json.dumps(value).encode(),content_type="application/json")
        def context(browser,name,owner):
            ctx=browser.new_context(ignore_https_errors=True,service_workers="block",viewport={"width":1363,"height":936})
            token="v2."+secrets.token_hex(32);session=digest(token);now=int(time.time())
            with sqlite3.connect(server.accounts.db) as db:
                db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",(owner,name+"@example.org",name,b"",b"",now))
                db.execute("INSERT INTO sessions VALUES(?,?,?)",(session,owner,now+3600))
                db.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",(project,name,owner))
                db.execute("INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)",(session,project,name,now-1,0))
            ctx.add_cookies([{"name":"bot_session","value":token,"url":origin,"secure":True,"httpOnly":True}])
            ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else outside.append(r.request.url) or r.abort())
            page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
            return ctx,page,session
        try:
            with patch("backend.storage.production_ready",return_value=True),patch.dict(os.environ,{"OXYGEN_HOSTED_AUDIO_BYOK":"1","OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED":"1"}),patch.object(ds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream),follow_redirects=False,trust_env=False)):
                browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
                uid="0"*31+"1";ctx,p,session=context(browser,"first",uid)
                server.accounts.providers.connect_authorized_openrouter(session,uid,"synthetic-oauth-key")
                p.goto(origin);ready(p,"window.account?.hostedOwnerRouterKey && !input.disabled && window.personalProvider?.provider==='openrouter'")
                assert not p.evaluate("window.account.personalAudioBYOK")
                p.evaluate("window.openProvider()");d=p.get_by_role("dialog",name="Model & API")
                expect(d.get_by_role("button",name="Disconnect",exact=True)).to_be_visible()
                assert d.get_by_placeholder("Paste your API key").count()==0 and not seen
                with p.expect_navigation(wait_until="domcontentloaded"):
                    d.get_by_role("button",name="Disconnect",exact=True).click()
                ready(p,"window.account?.hostedOwnerRouterKey && !window.personalProvider && !input.disabled")
                assert p.evaluate("window.account.personalAudioBYOK")
                p.evaluate("window.openProvider()")
                expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                choose=d.get_by_role("combobox")
                assert choose.locator("option").evaluate_all("xs=>xs.map(x=>x.value)")==["gemini-typed","openrouter-free-key"]
                expect(d.get_by_role("button",name="Separate speech API keys")).to_be_visible()
                choose.select_option("openrouter-free-key");d.get_by_placeholder("Paste your API key").fill(key)
                d.get_by_role("button",name="Get models").click();assert not seen
                d.get_by_role("checkbox").check();d.get_by_role("button",name="Get models").click()
                expect(d.get_by_role("button",name="Connect",exact=True)).to_be_visible()
                assert d.get_by_role("combobox").first.locator("option").evaluate_all("xs=>xs.map(x=>x.value)")==["openrouter/free"]
                d.get_by_role("checkbox").check();d.get_by_role("button",name="Connect",exact=True).click();expect(d).to_have_count(0)
                ready(p,"window.personalProvider?.provider==='openrouter-free-key' && !input.disabled")
                p.locator("#message").fill("Owner manual key message");p.locator("#send").click()
                ready(p,"document.body.innerText.includes('Owner manual router reply') && !pendingTextTurns.size")
                assert seen==[("GET","/api/v1/key"),("GET","/api/v1/models"),("POST","/api/v1/chat/completions")]
                p.evaluate("window.openProvider()");d.get_by_role("button",name="Check free quota").click()
                expect(d.get_by_role("status")).to_contain_text("9 of 10 daily free requests remaining")
                d.get_by_role("button",name="Close",exact=True).click()
                other,q,_=context(browser,"other","0"*31+"2")
                q.goto(origin);ready(q,"window.account && !input.disabled")
                assert not q.evaluate("window.account.hostedOwnerRouterKey || window.account.personalAudioBYOK")
                q.evaluate("window.openProvider()")
                expect(q.get_by_role("button",name="Connect with OpenRouter")).to_be_visible()
                assert q.get_by_placeholder("Paste your API key").count()==0
                other.close()
                with sqlite3.connect(server.accounts.db) as db:db.execute("DELETE FROM oxygen_verified_workspace_session WHERE digest=?",(session,))
                p.reload();ready(p,"window.account && !input.disabled")
                assert not p.evaluate("window.account.hostedOwnerRouterKey || window.account.personalAudioBYOK")
                p.evaluate("window.openProvider()")
                expect(p.get_by_role("dialog",name="Model & API")).to_be_visible()
                assert p.get_by_placeholder("Paste your API key").count()==0
                assert len(seen)==4 and not outside and not errors,(seen,outside,errors)
                ctx.close();browser.close()
                print("PASS hosted native owner OAuth conflict/disconnect, own-key choices/consent, free catalog + selected typed request and quota, other account and registry revocation blocked; synthetic upstream only",flush=True)
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
