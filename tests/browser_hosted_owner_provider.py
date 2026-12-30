"""Exact HTTPS hosted owner provider settings, native session registry and mocked upstream only."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
import json, os, secrets, sqlite3, ssl, subprocess, time
from urllib.parse import parse_qs,urlsplit
import httpx
from playwright.sync_api import Error as PlaywrightError,expect,sync_playwright
from app import Chat
from backend.accounts import Accounts,digest
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.hosted_oauth import HostedOAuth
from backend.model import MockAdapter
from backend.providers import HostedPersonalAPI
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from backend import deepseek_byok as ds, personal_audio as audio
from tests.browser_assistant_controls import ready
from tests.browser_workspace_boot_navigation import TLSFixtureServer,Quiet,ROOT
from tests.test_deepseek_byok import stream
from tests.browser_unified_picker import linked_picker,agentrouter_picker,auto_voice_picker

def close_and_reload(page,dialog,thread=None,keyboard=False):
    # Capture the durable route in the original click task, before the
    # asynchronous native close event, then immediately reload that URL.
    close=dialog.get_by_role("button",name="Close",exact=True)
    close.evaluate("""button=>button.addEventListener('click',()=>{
        const params=new URL(location.href).searchParams;
        sessionStorage.setItem('provider-close-route',JSON.stringify({
            view:params.get('view'),thread:params.get('thread'),
            chatHidden:document.querySelector('.chat').hidden,
            settingsHidden:document.querySelector('#full-settings-view').hidden
        }));
        location.reload();
    },{once:true})""")
    with page.expect_navigation(wait_until="domcontentloaded"):
        close.press("Enter") if keyboard else close.click()
    actual=json.loads(page.evaluate("sessionStorage.getItem('provider-close-route')"))
    assert actual=={"view":None,"thread":thread,"chatHidden":False,"settingsHidden":True},actual
    expect(page.locator("#full-settings-view")).to_be_hidden()
    expect(page.locator(".chat")).to_be_visible()
    ready(page,"window.account && (document.querySelector('#message')?.disabled===false)")
    assert parse_qs(urlsplit(page.url).query)==({"thread":[thread]} if thread else {})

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
        key="synthetic-ui-hosted-router-key";voice_key="synthetic-ui-linked-gemini-key";seen=[];outside=[];errors=[];gemini_seen=[];audio_seen=[]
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
            assert req.url.host=="openrouter.ai" and req.headers["authorization"]=="Bearer "+key and key not in str(req.url)
            seen.append((req.method,req.url.path))
            if req.url.path=="/api/v1/key":value={"data":{"is_free_tier":True,"is_management_key":False,"is_provisioning_key":False,"organization_id":None,"free_model_daily_requests":{"limit":10,"remaining":9,"used":1}}}
            elif req.url.path=="/api/v1/credits":value={"data":{"total_credits":0,"total_usage":0}}
            elif req.url.path=="/api/v1/models":value={"data":[{"id":"openrouter/free"},{"id":"vendor/paid","pricing":{"prompt":"1","completion":"1"}}]}
            else:
                assert req.url.path=="/api/v1/chat/completions"
                data=json.loads(req.content)
                assert data["model"]=="openrouter/free" and data["messages"]==[{"role":"user","content":"Owner manual key message"}]
                assert data["provider"]=={"allow_fallbacks":False,"max_price":{"prompt":0,"completion":0,"request":0}}
                assert data["plugins"]==[{"id":"web","enabled":False}]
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
                # Deliberately pause the deferred chat script after account.js
                # has hydrated the verified session. This is the actual CI101
                # observation window: the HTML composer exists but its global
                # lexical binding does not. Prove polling remains false until
                # the real application enables the textarea.
                held=[]
                def hold_chat_script(route):held.append(route)
                ctx.route(origin+"/chat.js",hold_chat_script)
                p.goto(origin,wait_until="commit")
                ready(p,"window.account?.hostedOwnerRouterKey && typeof input==='undefined' && document.querySelector('#message')?.disabled===true")
                assert len(held)==1
                try:
                    p.evaluate("Boolean(window.account && !input.disabled)")
                except PlaywrightError as error:
                    assert "ReferenceError" in str(error) and "input is not defined" in str(error),str(error)
                else:
                    raise AssertionError("Expected the exact early lexical-binding race")
                assert not p.evaluate("Boolean(window.account && document.querySelector('#message')?.disabled===false)")
                held.pop().continue_()
                ctx.unroute(origin+"/chat.js",hold_chat_script)
                p.wait_for_load_state("domcontentloaded")
                ready(p,"window.account?.hostedOwnerRouterKey && (document.querySelector('#message')?.disabled===false) && window.personalProvider?.provider==='openrouter'")
                print("PASS held deferred chat.js reproduces CI101 early input ReferenceError; DOM readiness remains false until actual enabled composer",flush=True)
                assert not p.evaluate("window.account.personalAudioBYOK")
                p.evaluate("window.openProvider()");d=p.get_by_role("dialog",name="Model & API")
                expect(d.get_by_role("button",name="Disconnect",exact=True)).to_be_visible()
                assert d.get_by_placeholder("Paste your API key").count()==0 and not seen
                with p.expect_navigation(wait_until="domcontentloaded"):
                    d.get_by_role("button",name="Disconnect",exact=True).click()
                ready(p,"window.account?.hostedOwnerRouterKey && !window.personalProvider && (document.querySelector('#message')?.disabled===false)")
                assert p.evaluate("window.account.personalAudioBYOK")
                # Render the actual embedded form through its picker entry, first
                # without an audio entitlement, then with it restored server-side.
                with patch.dict(os.environ,{"OXYGEN_HOSTED_AUDIO_BYOK":"0"}):
                    p.reload();ready(p,"window.account?.hostedOwnerRouterKey && !window.account.personalAudioBYOK && (document.querySelector('#message')?.disabled===false)")
                    p.locator("#composer-model-pill").click();p.get_by_role("button",name="Model & API settings",exact=True).click()
                    expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                    expect(d.locator("summary").filter(has_text="Advanced voice settings")).to_have_count(0)
                    d.get_by_label("Provider",exact=True).select_option("gemini-typed")
                    expect(d.locator("summary").filter(has_text="Advanced voice settings")).to_have_count(0)
                    close_and_reload(p,d)
                    expect(p.locator("#composer-model-pill")).to_be_visible()
                p.reload();ready(p,"window.account?.personalAudioBYOK && (document.querySelector('#message')?.disabled===false)")
                p.locator("#composer-model-pill").click();p.get_by_role("button",name="Model & API settings",exact=True).click()
                expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                expect(d.locator("summary").filter(has_text="More settings")).to_have_count(0)
                expect(d.locator("summary").filter(has_text="Advanced voice settings")).to_have_count(0)
                expect(d.get_by_label("Choose model",exact=True)).to_be_visible()
                # Reload while the Model & API settings are still explicitly
                # open: the durable Settings URL must remain supported.
                assert parse_qs(urlsplit(p.url).query)=={"view":["settings"],"section":["provider"]}
                p.reload();ready(p,"window.account?.personalAudioBYOK && (document.querySelector('#message')?.disabled===false)")
                expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                # Retiring the old embedded dialog on a category switch must
                # not let its asynchronous close hide the successor page.
                p.locator('[data-settings-cat="appearance"]').click()
                expect(p.locator("#settings-page-heading")).to_have_text("Appearance")
                expect(d).to_have_count(0)
                p.reload();expect(p.locator("#settings-page-heading")).to_have_text("Appearance")
                p.locator('[data-settings-cat="provider"]').click()
                expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                close_and_reload(p,d,keyboard=True)
                # The same one-click return must preserve the selected TOD or
                # saved conversation, including from the mobile right panel.
                chat=server.accounts.workspace(uid)
                saved=chat.state.create_conversation("Provider return fixture")["id"]
                chat.turn("Provider return saved marker",thread_id=saved)
                chat.turn("Provider return TOD marker",thread_id="dot")
                for thread,marker,size,keyboard in (("dot","Provider return TOD marker",(1363,936),True),
                                        (saved,"Provider return saved marker",(390,844),False)):
                    p.set_viewport_size({"width":size[0],"height":size[1]})
                    p.goto(origin+"/?thread="+thread+"&view=settings&section=provider")
                    # A full Settings route intentionally keeps the hidden
                    # composer disabled; its selected-chat state is restored
                    # only on Back/Close. Verify both gates independently.
                    ready(p,"window.account?.personalAudioBYOK && workspaceStatusResolved && chatReady")
                    expect(p.locator("#full-settings-view")).to_be_visible()
                    expect(p.locator("#message")).to_be_disabled()
                    expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                    close_and_reload(p,d,thread,keyboard)
                    expect(p.locator("#conversation")).to_contain_text(marker)
                p.set_viewport_size({"width":1363,"height":936})
                p.goto(origin);ready(p,"window.account?.personalAudioBYOK && (document.querySelector('#message')?.disabled===false)")
                print("PASS immediate embedded provider close/reload, keyboard, retained open Settings, category switch, TOD and mobile saved chat route",flush=True)
                p.evaluate("window.openProvider()")
                expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                choose=d.get_by_role("combobox")
                assert choose.locator("option").evaluate_all("xs=>xs.map(x=>x.value)")==["openai-typed","gemini-typed","deepseek","anthropic","groq","openrouter-free-key","agentrouter"]
                expect(d.locator("summary").filter(has_text="Advanced voice settings")).to_be_visible()
                # The same dialog is used for both sections. Returning to
                # chat does not close the modal or wipe a user's key draft.
                for size in ((320,568),(390,844),(1363,936)):
                    p.set_viewport_size({"width":size[0],"height":size[1]})
                    assert d.evaluate("el=>el.scrollWidth <= el.clientWidth + 1"),size
                    ck=d.get_by_role("checkbox")
                    assert ck.evaluate("el=>el.getBoundingClientRect().width < 24")
                same_dialog=d.element_handle()
                with p.expect_response(lambda r: r.url==origin+"/api/mic" and r.request.method=="GET") as voice_settings:
                    d.locator("summary").filter(has_text="Advanced voice settings").click()
                assert voice_settings.value.ok
                expect(d.get_by_text("Mic & dictation",exact=True).first).to_be_visible()
                assert d.element_handle().evaluate("(el,other)=>el===other",same_dialog)
                d.locator("summary").filter(has_text="Advanced voice settings").click()
                expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
                choose.select_option("openrouter-free-key");d.get_by_placeholder("Paste your API key").fill(key)
                d.get_by_role("button",name="Get models").click();assert not seen
                d.get_by_role("checkbox").check();d.get_by_role("button",name="Get models").click()
                expect(d.get_by_role("button",name="Connect",exact=True)).to_be_visible()
                # Pending catalog stays live when the user inspects voice
                # settings; no second dialog or automatic discard.
                d.locator("summary").filter(has_text="Advanced voice settings").click()
                expect(d.get_by_text("Mic & dictation",exact=True).first).to_be_visible()
                d.locator("summary").filter(has_text="Advanced voice settings").click()
                expect(d.get_by_role("button",name="Connect",exact=True)).to_be_visible()
                assert d.get_by_role("combobox").first.locator("option").evaluate_all("xs=>xs.map(x=>x.value)")==["openrouter/free"]
                d.get_by_role("checkbox").check();d.get_by_role("button",name="Connect",exact=True).click();expect(d).to_have_count(0)
                ready(p,"window.personalProvider?.provider==='openrouter-free-key' && (document.querySelector('#message')?.disabled===false)")
                p.locator("#message").fill("Owner manual key message");p.locator("#send").click()
                ready(p,"document.body.innerText.includes('Owner manual router reply') && !pendingTextTurns.size")
                assert seen==[("GET","/api/v1/key"),("GET","/api/v1/models"),("GET","/api/v1/key"),("GET","/api/v1/credits"),("POST","/api/v1/chat/completions")]
                p.evaluate("window.openProvider()");d.get_by_role("button",name="Check free quota").click()
                expect(d.get_by_role("status")).to_contain_text("9 of 10 daily free requests remaining")
                d.get_by_role("button",name="Disconnect",exact=True).click()
                expect(d).to_have_count(0)
                ready(p,"!window.personalProvider")
                with patch.object(audio,"_fetch",side_effect=mock_voice):
                    linked_picker(p,voice_key)
                assert gemini_seen==["GET"] and audio_seen==["GET","GET"]
                with patch.object(audio,"_fetch",side_effect=mock_voice):
                    auto_voice_picker(p,voice_key,server.accounts)
                assert gemini_seen==["GET","GET"] and audio_seen==["GET","GET","GET","GET"]
                agentrouter_picker(p,agentrouter_key,agentrouter_seen,server.accounts)
                other,q,_=context(browser,"other","0"*31+"2")
                q.goto(origin);ready(q,"window.account && (document.querySelector('#message')?.disabled===false)")
                assert not q.evaluate("window.account.hostedOwnerRouterKey || window.account.personalAudioBYOK")
                q.evaluate("window.openProvider()")
                expect(q.get_by_role("button",name="Connect with OpenRouter")).to_be_visible()
                assert q.get_by_placeholder("Paste your API key").count()==0
                other.close()
                with sqlite3.connect(server.accounts.db) as db:db.execute("DELETE FROM oxygen_verified_workspace_session WHERE digest=?",(session,))
                p.reload();ready(p,"window.account && (document.querySelector('#message')?.disabled===false)")
                assert not p.evaluate("window.account.hostedOwnerRouterKey || window.account.personalAudioBYOK")
                p.evaluate("window.openProvider()")
                expect(p.get_by_role("dialog",name="Model & API")).to_be_visible()
                assert p.get_by_placeholder("Paste your API key").count()==0
                assert len(seen)==6 and not outside and not errors,(seen,outside,errors)
                ctx.close();browser.close()
                print("PASS hosted native owner OAuth conflict/disconnect, own-key choices/consent, free price preflight + selected typed request and quota, responsive unified picker, linked mic and speech without duplicate keys, AgentRouter attested manual typed-only mode, other account and registry revocation blocked; synthetic upstream only",flush=True)
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
