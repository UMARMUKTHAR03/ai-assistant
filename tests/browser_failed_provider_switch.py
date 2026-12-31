"""A real browser can switch own-key models after a failed/stopped reply.

All authentication, catalog and response fixtures are local/synthetic.
No real credentials or provider request is made.
"""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import patch
import json
import os
import secrets
import sqlite3
import ssl
import subprocess
import time

import httpx
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts, digest
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.providers import HostedPersonalAPI
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from backend import deepseek_byok as ds
from tests.browser_assistant_controls import ready
from tests.browser_workspace_boot_navigation import TLSFixtureServer, Quiet, ROOT
from tests.test_deepseek_byok import event, stream
from tests.test_verified_typed_byok import gemini_text


def run_case(pw, hosted):
    with TemporaryDirectory() as tmp:
        path = Path(tmp)
        handler = partial(Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter()))
        if hosted:
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                            "-subj", "/CN=localhost", "-keyout", str(path/"tls.key"), "-out", str(path/"tls.crt")],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(path/"tls.crt", path/"tls.key")
            server = TLSFixtureServer(("127.0.0.1", 0), handler, tls)
        else:
            server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        server.accounts = Accounts(path/"data", lambda p: Chat(p, MockAdapter()))
        origin = server.accounts.origin = f"{'https' if hosted else 'http'}://127.0.0.1:{server.server_port}"
        server.local_personal_keys = not hosted
        server.local_text_byok = not hosted
        email, owner, project = "first@example.org", "0"*31+"1", "fixture-project"
        token, now = "v2."+secrets.token_hex(32), int(time.time())
        session = digest(token)
        if hosted:
            server.hosted_verified_text_api = None
            server.hosted_personal_api = HostedPersonalAPI(origin, email)
            server.oxygen_unified = UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"), exchange=None, origin=origin)
            server.oxygen_unified.signup_exchange = SimpleNamespace(project=project, extended_sessions=True,
                                                                     verify_workspace_session=lambda *_: None)
            NativeFirebaseExchange.initialize(server.accounts.db)
        with sqlite3.connect(server.accounts.db) as db:
            db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)", (owner,email,"first",b"",b"",now))
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (session,owner,now+3600))
            if hosted:
                db.execute("CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)")
                db.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)", (project,"first",owner))
                db.execute("INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)", (session,project,"first",now-1,0))
        Thread(target=server.serve_forever,daemon=True).start()
        provider = "gemini-typed" if hosted else "deepseek"
        first, second = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite") if hosted else ("deepseek-flash", "deepseek-v4-pro")
        key = "synthetic-failed-switch-key"
        entered, release = Event(), Event()
        calls, outside, errors = [], [], []
        def upstream(req):
            assert key not in str(req.url)
            assert req.headers["x-goog-api-key" if hosted else "authorization"] == (key if hosted else "Bearer "+key)
            if req.method == "GET":
                calls.append(("catalog", None))
                if hosted:
                    rows = [{"name":"models/"+model,"supportedGenerationMethods":["generateContent"],
                             "inputTokenLimit":32768,"outputTokenLimit":8192} for model in (first,second)]
                    obj = {"models":rows}
                else:
                    obj = {"object":"list","data":[{"object":"model","id":model} for model in (first,second)]}
                return stream(json.dumps(obj).encode(),content_type="application/json")
            data = json.loads(req.content)
            if hosted:
                assert req.url.host == "generativelanguage.googleapis.com"
                model = req.url.path.split("/")[-1].split(":")[0]
                msg = data["contents"][0]["parts"][0]["text"]
            else:
                assert req.url.host == "api.deepseek.com"
                model = data["model"]
                msg = data["messages"][0]["content"]
            calls.append((model,msg))
            if model == first:
                return stream(gemini_text("Incomplete fixture") if hosted else event({"content":"Incomplete fixture"}))
            assert model == second and msg in ("Hello fixture.","Stopped fixture.")
            entered.set()
            assert release.wait(20),"Test did not release in-flight reply"
            return stream(gemini_text("Switched reply","STOP") if hosted
                          else event({"content":"Switched reply"},"stop")+b"data: [DONE]\n\n")
        def open_settings(page):
            page.locator("#composer-model-pill").click()
            page.get_by_role("button",name="Model & API settings",exact=True).click()
            expect(page.locator("#full-settings-view")).to_be_visible()
            expect(page.locator('[data-settings-cat="provider"]')).to_have_attribute("aria-current","page")
            return page.get_by_role("dialog",name="Model & API")
        def model_choice(menu,model):
            return menu.get_by_role("button",name=model+(" Free tier available" if hosted else ""),exact=True)
        def model_menu(page):
            page.locator("#composer-model-pill").click()
            menu=page.locator("#configured-model-menu")
            expect(menu.locator(".compact-model-options")).to_be_visible()
            expect(menu.get_by_label("Response effort")).to_have_count(0)
            expect(menu.get_by_text("Quick replies",exact=True)).to_have_count(0)
            expect(menu.get_by_role("button",name="Change provider",exact=True)).to_be_visible()
            assert menu.evaluate("el=>{const r=el.getBoundingClientRect();return r.width<=289&&r.left>=-1&&r.right<=innerWidth+1}")
            return menu
        try:
            with patch("backend.storage.production_ready",return_value=True), patch.object(ds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream),follow_redirects=False,trust_env=False)):
                browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
                ctx = browser.new_context(ignore_https_errors=True,service_workers="block",viewport={"width":1363,"height":936})
                if hosted:
                    ctx.add_cookies([{"name":"bot_session","value":token,"url":origin,"secure":True,"httpOnly":True}])
                else:
                    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
                        data={"name":"Local fixture","email":"local-switch@example.test","password":secrets.token_urlsafe(16)}).ok
                ctx.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else outside.append(route.request.url) or route.abort())
                p = ctx.new_page()
                p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin)
                ready(p,"window.account && typeof chatReady!=='undefined' && chatReady && (document.querySelector('#message')?.disabled===false)")
                d = open_settings(p)
                d.get_by_label("Provider",exact=True).select_option(provider)
                d.get_by_label("Choose model",exact=True).fill(first)
                d.get_by_placeholder("Paste your API key").fill(key)
                expect(d.locator("#provider-catalog-note")).to_have_text(
                    "Published examples, not account access. Leave model blank and Connect to list models with your key.")
                assert not calls  # Published suggestions are not a key or generation check.
                expect(d.get_by_role("checkbox")).to_have_count(0)
                with p.expect_response(lambda r:r.url==origin+"/api/provider" and r.request.method=="POST" and r.request.post_data_json.get("action")=="connect",timeout=20000) as connected:
                    d.get_by_role("button",name="Connect",exact=True).click()
                assert connected.value.status==200
                ready(p,f"window.personalProvider?.model==='{first}' && (document.querySelector('#message')?.disabled===false)")
                expect(d.get_by_text("Connected",exact=True)).to_be_visible()
                d.get_by_role("button",name="Close",exact=True).click()
                first_revision = p.evaluate("window.personalProvider.revision")
                p.locator("#message").fill("Hello fixture.")
                p.locator("#send").click()
                failed = p.locator("[data-pending-turn]")
                expect(failed.locator(".turn-status.error")).to_be_visible()
                expect(failed.get_by_role("button",name="Retry",exact=True)).to_be_visible()
                original_id = failed.get_attribute("data-pending-turn")
                assert calls == [("catalog",None),(first,"Hello fixture.")],calls

                # Failed text no longer blocks the compact same-key switch.
                menu=model_menu(p)
                expect(model_choice(menu,first)).to_have_attribute("aria-current","true")
                # A successful same-key switch is asynchronous. Wait for
                # the exact select-model response, rather than assuming the
                # menu closes inside a fixed short UI timeout under CI load.
                with p.expect_response(lambda r:r.url==origin+"/api/provider" and r.request.method=="POST" and r.request.post_data_json.get("action")=="select-model",timeout=20000) as switched:
                    model_choice(menu,second).click()
                assert switched.value.status==200
                ready(p,f"window.personalProvider?.model==='{second}'")
                expect(menu).to_be_hidden()
                expect(p.locator("#turn-status")).to_have_text("")
                expect(p.locator("#composer-model-label")).to_have_text(second)
                expect(p.locator("dialog[open]")).to_have_count(0)
                assert p.evaluate("window.personalProvider.revision") != first_revision
                expect(failed).to_have_attribute("data-pending-turn",original_id)
                expect(failed.locator(".turn-status.error")).to_be_visible()
                assert calls == [("catalog",None),(first,"Hello fixture.")],calls

                # Retry is explicit and routed using current selection, never
                # the stale provider key/revision from the failed request.
                failed.get_by_role("button",name="Retry with "+second,exact=True).click()
                assert entered.wait(5)
                menu=model_menu(p)
                model_choice(menu,first).click()
                expect(menu).to_contain_text("Finish your call, recording or reply before switching models.")
                p.locator("#composer-model-pill").click();expect(menu).to_be_hidden()
                release.set()
                ready(p,"document.body.innerText.includes('Switched reply') && !pendingTextTurns.size")
                assert calls == [("catalog",None),(first,"Hello fixture."),(second,"Hello fixture.")],calls
                # Retain an explicitly stopped card as well, without treating
                # it as active work or automatically reissuing the request.
                entered.clear()
                release.clear()
                p.locator("#message").fill("Stopped fixture.")
                p.locator("#send").click()
                assert entered.wait(5)
                p.get_by_role("button",name="Stop",exact=True).click()
                stopped = p.locator("[data-pending-turn]")
                expect(stopped.locator(".turn-status")).to_have_text("Stopped.")
                release.set()
                menu=model_menu(p)
                # A successful same-key switch is asynchronous. Wait for
                # the exact select-model response, rather than assuming the
                # menu closes inside a fixed short UI timeout under CI load.
                with p.expect_response(lambda r:r.url==origin+"/api/provider" and r.request.method=="POST" and r.request.post_data_json.get("action")=="select-model",timeout=20000) as switched:
                    model_choice(menu,first).click()
                assert switched.value.status==200
                ready(p,f"window.personalProvider?.model==='{first}'")
                expect(menu).to_be_hidden()
                expect(p.locator("#turn-status")).to_have_text("")
                expect(p.locator("#composer-model-label")).to_have_text(first)
                expect(stopped.get_by_role("button",name="Retry with "+first,exact=True)).to_be_visible()
                assert calls == [("catalog",None),(first,"Hello fixture."),(second,"Hello fixture."),(second,"Stopped fixture.")],calls
                # Synthetic state only: exercise the real active work predicate
                # for capture and active/pending calls; no hardware access.
                assert p.evaluate("""() => {
                    if (providerWorkBusy()) return false;
                    const oldCapture=capture, oldCall=activeCall, oldPending=pendingCallSetup;
                    try {
                        capture={}; if (!providerWorkBusy()) return false; capture=null;
                        activeCall={}; if (!providerWorkBusy()) return false; activeCall=null;
                        pendingCallSetup={}; return providerWorkBusy();
                    } finally { capture=oldCapture; activeCall=oldCall; pendingCallSetup=oldPending; }
                }""")
                # Same anchored list in TOD, and Change provider opens the
                # central Settings page without needing a new chat or key.
                p.locator("#dot-mode-btn").click()
                ready(p,"activeThreadId==='dot'")
                p.set_viewport_size({"width":390,"height":844})
                expect(p.locator("#composer-model-pill")).to_be_visible()
                menu=model_menu(p)
                expect(model_choice(menu,first)).to_have_attribute("aria-current","true")
                menu.get_by_role("button",name="Change provider",exact=True).click()
                expect(p.locator("#full-settings-view")).to_be_visible()
                d=p.get_by_role("dialog",name="Model & API")
                expect(d.get_by_label("API key",exact=True)).to_be_visible()
                assert d.evaluate("el=>el.closest('#full-settings-view')!==null")
                expect(p.locator("#full-settings-back")).to_be_visible()
                p.locator("#full-settings-back").click()
                expect(d).to_have_count(0)
                assert not outside and not errors,(outside,errors)
                ctx.close()
                browser.close()
                print(f"PASS {'hosted owner HTTPS' if hosted else 'local'} central Settings, compact chat/TOD switch preserves failed/stopped cards, explicit retry uses revised model, active work blocks switch",flush=True)
        finally:
            release.set()
            server.shutdown()
            server.server_close()


def run():
    with sync_playwright() as pw:
        run_case(pw, hosted=True)
        run_case(pw, hosted=False)


if __name__=="__main__":
    run()
