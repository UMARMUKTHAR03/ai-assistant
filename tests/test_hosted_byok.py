"""Synthetic hosted BYOK gate: no real users, keys, or upstream requests."""
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from backend.accounts import digest, workspace_context
from backend.firebase_native import NativeFirebaseExchange
from backend.providers import HostedPersonalAPI, SessionConnections
from tests import test_accounts


class HostedBYOK(unittest.TestCase):
    setUp = test_accounts.HostedTests.setUp
    client = test_accounts.HostedTests.client
    signup = test_accounts.HostedTests.signup

    def setup_pilot(self):
        for client,name in ((self.a,"first"),(self.b,"other")):
            self.signup(client,name)
        origin = self.origin.replace("http:", "https:")
        host = origin.removeprefix("https://")
        self.accounts.origin = origin
        NativeFirebaseExchange.initialize(self.accounts.db)
        project = "fixture-project"
        for client,name in ((self.a,"first"),(self.b,"other")):
            token = client.cookies.get("bot_session")
            verified = "v2."+token
            with sqlite3.connect(self.accounts.db) as db:
                owner,=db.execute("SELECT id FROM accounts WHERE email=?",(name+"@example.org",)).fetchone()
                db.execute("UPDATE accounts SET salt=?,password_hash=? WHERE id=?",(b"",b"",owner))
                db.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",(project,name,owner))
                db.execute("UPDATE sessions SET digest=? WHERE digest=?",(digest(verified),digest(token)))
            client.cookies.clear()
            client.headers.update({"Cookie":"bot_session="+verified,"Origin":origin,"Host":host,
                                   "X-Forwarded-Proto":"https","Sec-Fetch-Site":"same-origin",
                                   "X-Oxygen-Workspace-Context":workspace_context(verified)})
        self.server.oxygen_unified = SimpleNamespace(handle=lambda _:False, origin=origin,host=host,
            guest_api=SimpleNamespace(trusted_https_proxy=True),
            signup_exchange=SimpleNamespace(project=project,extended_sessions=True,verify_workspace_session=lambda *_:None))
        self.server.hosted_personal_api = HostedPersonalAPI(origin,"first@example.org,other@example.org")

    def test_default_config(self):
        self.assertIsNone(HostedPersonalAPI.from_env({}))
        env={"OXYGEN_HOSTED_BYOK":"1","OXYGEN_UNIFIED_ENTRY":"pilot","BOT_ORIGIN":"https://fixture.example",
             "OXYGEN_HOSTED_BYOK_TEST_EMAILS":"*@example.org"}
        self.assertIsNone(HostedPersonalAPI.from_env(env))
        self.assertIsNotNone(HostedPersonalAPI.from_env({**env,"OXYGEN_HOSTED_BYOK_TEST_EMAILS":"a@example.org"}))

    def test_https_and_context_and_allowlist(self):
        self.setup_pilot()
        data={"action":"discover","provider":"openai","key":"synthetic-fixture-key","activeRevision":"","consent":True}
        with patch("backend.providers.discover") as discover:
            self.a.headers.pop("X-Oxygen-Workspace-Context")
            self.assertEqual(self.a.post("/api/provider",json=data).status_code,403)
            self.a.headers["X-Oxygen-Workspace-Context"]="stale"
            self.assertEqual(self.a.post("/api/provider",json=data).status_code,401)
            self.b.headers["X-Forwarded-Proto"]="http"
            self.assertEqual(self.b.post("/api/provider",json=data).status_code,403)
            discover.assert_not_called()

    def test_two_tenant_replay_consent_disconnect(self):
        self.setup_pilot()
        secret="synthetic-fixture-key"
        data={"action":"discover","provider":"openai","key":secret,"activeRevision":"","consent":True}
        with patch("backend.providers.discover",return_value=("gpt-fixture",)) as discover:
            self.assertEqual(self.a.post("/api/provider",json={**data,"consent":False}).status_code,400)
            self.assertEqual(self.a.post("/api/provider",json={**data,"base_url":"https://evil.example"}).status_code,400)
            discover.assert_not_called()
            response=self.a.post("/api/provider",json=data)
            self.assertEqual(response.status_code,200,response.text)
            self.assertNotIn(secret,response.text)
            pending=response.json()["pending"]
            self.assertEqual(pending["search"],"off")
            connect={"action":"connect","activeRevision":"","revision":pending["revision"],"model":"gpt-fixture",
                     "search":"off","speech":"","consent":True}
            self.assertEqual(self.b.post("/api/provider",json=connect).status_code,400)
            result=self.a.post("/api/provider",json=connect)
            self.assertEqual(result.status_code,200,result.text)
            revision=result.json()["personal"]["revision"]
            self.assertNotIn(secret,result.text)
            self.assertNotIn("personal",self.b.get("/api/status").json())
            self.assertNotIn(secret,self.a.get("/account.js").text)
            self.assertNotIn(secret.encode(),self.accounts.db.read_bytes())
            self.assertEqual(self.a.post("/api/provider",json=connect).status_code,400)
            self.assertEqual(self.a.post("/api/chat",json={}).status_code,409)
            self.assertEqual(self.b.post("/api/chat",json={},headers={"X-Oxygen-Provider":revision}).status_code,409)
            self.assertEqual(self.a.post("/api/provider",json={"action":"disconnect","activeRevision":""}).status_code,400)
            self.assertEqual(self.a.post("/api/provider",json={"action":"disconnect","activeRevision":revision}).status_code,200)
            self.assertNotIn("personal",self.a.get("/api/status").json())

    def test_rate_limit_and_fixed_provider_endpoint(self):
        from backend.providers import discover
        from unittest.mock import Mock
        secret="synthetic-fixture-key"
        response=Mock(status_code=200)
        response.json.return_value={"data":[{"id":"gpt-fixture"},{"id":"gpt-"+secret}]}
        with patch("backend.providers.httpx.get",return_value=response) as upstream:
            self.assertEqual(discover("openai",secret),("gpt-fixture",))
            args,kwargs=upstream.call_args
            self.assertEqual(args[0],"https://api.openai.com/v1/models")
            self.assertNotIn(secret,args[0])
            self.assertTrue(kwargs["headers"]["Authorization"].endswith(secret))
            self.assertFalse(kwargs["follow_redirects"])
        self.setup_pilot()
        data={"action":"discover","provider":"gemini","key":secret,"activeRevision":"","consent":True}
        with patch("backend.providers.discover",return_value=("gemini-fixture",)) as upstream:
            for _ in range(6):
                self.assertEqual(self.a.post("/api/provider",json=data).status_code,200)
            self.assertEqual(self.a.post("/api/provider",json=data).status_code,429)
            self.assertEqual(upstream.call_count,6)
            self.assertEqual(self.a.post("/api/provider",json={"action":"disconnect","activeRevision":""}).status_code,200)
        self.assertIn('"hostedPersonalAPI": true',self.a.get("/account.js").text)
        self.server.hosted_personal_api=HostedPersonalAPI(self.accounts.origin,"first@example.org")
        self.assertIn('"hostedPersonalAPI": false',self.b.get("/account.js").text)
        self.assertEqual(self.b.post("/api/provider",json=data).status_code,403)

    def test_exact_native_owner_manual_router_with_oauth_choice(self):
        import time
        from backend.hosted_oauth import HostedOAuth
        from backend import providers, openrouter_free_byok
        self.setup_pilot()
        self.server.hosted_personal_api=HostedPersonalAPI(self.accounts.origin,"first@example.org")
        self.server.hosted_oauth=HostedOAuth(self.accounts.origin,openrouter=True,
                                           openrouter_test_emails="first@example.org,other@example.org")
        self.server.hosted_verified_text_api=None
        secret="synthetic-manual-router-key"
        data={"action":"discover","provider":"openrouter-free-key","key":secret,"activeRevision":"","consent":True}
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)")
            db.execute("INSERT INTO oxygen_verified_workspace_session SELECT s.digest,i.project,i.uid,?,0 FROM sessions s JOIN oxygen_firebase_native_identity i ON i.owner=s.owner",(int(time.time())-1,))
            owner,=db.execute("SELECT id FROM accounts WHERE email='first@example.org'").fetchone()
        session=digest(self.a.headers["Cookie"].split("=",1)[1])
        with patch("backend.storage.production_ready",return_value=True), patch.object(providers,"discover",return_value=("openrouter/free",)) as discover:
            account=self.a.get("/account.js").text
            self.assertIn('"hostedOwnerRouterKey": true',account)
            self.assertIn('"hostedPersonalAPI": false',account)
            self.assertIn('"openRouterOAuth": true',account)
            self.assertIn('"hostedOwnerRouterKey": false',self.b.get("/account.js").text)
            self.assertEqual(self.b.post("/api/provider",json=data).status_code,403)
            self.assertEqual(self.a.post("/api/provider",json={**data,"provider":"gemini"}).status_code,400)
            self.assertEqual(self.a.post("/api/provider",json={**data,"consent":False}).status_code,400)
            active=self.accounts.providers.connect_authorized_openrouter(session,owner,"synthetic-oauth-key")
            self.assertEqual(self.a.post("/api/provider",json={**data,"activeRevision":active.revision}).status_code,400)
            discover.assert_not_called()
            self.accounts.providers.disconnect_authorized_openrouter(session,owner)
            response=self.a.post("/api/provider",json=data)
            self.assertEqual(response.status_code,200,response.text)
            pending=response.json()["pending"]
            self.assertNotIn(secret,response.text)
            discover.assert_called_once()
            self.assertEqual(discover.call_args.args[:2],("openrouter-free-key",secret))
            self.assertTrue(callable(discover.call_args.args[2]))
            connect={"action":"connect","activeRevision":"","revision":pending["revision"],"model":"openrouter/free",
                     "search":"off","speech":"","consent":True}
            self.assertEqual(self.b.post("/api/provider",json=connect).status_code,403)
            result=self.a.post("/api/provider",json=connect)
            self.assertEqual(result.status_code,200,result.text)
            revision=result.json()["personal"]["revision"]
            self.assertNotIn(secret,result.text)
            self.assertNotIn(secret.encode(),self.accounts.db.read_bytes())
            self.assertNotIn("personal",self.b.get("/api/status").json())
            headers={"X-Oxygen-Provider":revision}
            with patch.object(openrouter_free_byok,"usage",return_value={"quotaKnown":False}) as usage:
                self.assertEqual(self.b.post("/api/provider/usage",headers=headers).status_code,403)
                self.assertEqual(self.a.post("/api/provider/usage",headers=headers).status_code,200)
                usage.assert_called_once()
            with patch.object(openrouter_free_byok,"reply",return_value="Synthetic owner reply") as reply:
                payload={"message":"Hello","threadId":"dot","openRouterFreeKeyCurrentTurn":True}
                self.assertEqual(self.b.post("/api/chat",json=payload,headers=headers).status_code,409)
                r=self.a.post("/api/chat",json=payload,headers=headers)
                self.assertEqual(r.status_code,200,r.text)
                self.assertIn("Synthetic owner reply",r.text)
                self.assertEqual(reply.call_args.args[0].key,secret)
                reply.assert_called_once()
            # Stale native verified login can no longer use this key.
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("DELETE FROM oxygen_verified_workspace_session WHERE digest=?",(session,))
            self.assertIn('"hostedOwnerRouterKey": false',self.a.get("/account.js").text)
            self.assertEqual(self.a.post("/api/provider/usage",headers=headers).status_code,403)
            self.assertEqual(self.a.post("/api/chat",json=payload,headers=headers).status_code,409)

    def test_exact_native_owner_gemini_and_independent_audio_not_public(self):
        import time
        from backend.hosted_oauth import HostedOAuth
        from backend import providers, personal_audio
        from uuid import uuid4
        self.setup_pilot()
        self.server.hosted_personal_api=HostedPersonalAPI(self.accounts.origin,"first@example.org")
        self.server.hosted_oauth=HostedOAuth(self.accounts.origin,openrouter=True,
                                           openrouter_test_emails="first@example.org,other@example.org")
        self.server.hosted_verified_text_api=None
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)")
            db.execute("INSERT INTO oxygen_verified_workspace_session SELECT s.digest,i.project,i.uid,?,0 FROM sessions s JOIN oxygen_firebase_native_identity i ON i.owner=s.owner",(int(time.time())-1,))
        data={"action":"discover","provider":"gemini-typed","key":"synthetic-gemini-key","activeRevision":"","consent":True}
        with patch("backend.storage.production_ready",return_value=True), patch.dict("os.environ",{"OXYGEN_HOSTED_AUDIO_BYOK":"1","OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED":"1"}):
            self.assertIn('"personalAudioBYOK": true',self.a.get("/account.js").text)
            self.assertIn('"personalAudioBYOK": false',self.b.get("/account.js").text)
            with patch.object(providers,"discover",return_value=("gemini-fixture",)) as discover:
                self.assertEqual(self.b.post("/api/provider",json=data).status_code,403)
                r=self.a.post("/api/provider",json=data)
                self.assertEqual(r.status_code,200,r.text)
                p=r.json()["pending"]
                self.assertEqual(discover.call_count,1)
                r=self.a.post("/api/provider",json={"action":"connect","activeRevision":"","revision":p["revision"],"model":"gemini-fixture","search":"off","speech":"","consent":True})
                self.assertEqual(r.status_code,200,r.text)
                headers={"X-Oxygen-Provider":r.json()["personal"]["revision"]}
            for slot,model,voice in (("stt","gemini-transcribe-1",""),("tts","gemini-3.8-flash-tts","Charon")):
                audio={"action":"discover","slot":slot,"activeRevision":"","provider":"gemini","key":"synthetic-speech-key-"+slot,"consent":True,"version":personal_audio.VERSION}
                with patch.object(personal_audio,"catalog",return_value=(model,)) as catalog:
                    self.assertEqual(self.b.post("/api/provider/audio",json=audio).status_code,403)
                    r=self.a.post("/api/provider/audio",json=audio)
                    self.assertEqual(r.status_code,200,r.text)
                    catalog.assert_called_once()
                p=r.json()["pending"]
                r=self.a.post("/api/provider/audio",json={"action":"connect","slot":slot,"activeRevision":"","revision":p["revision"],"model":model,"voice":voice,"consent":True,"version":personal_audio.VERSION})
                self.assertEqual(r.status_code,200,r.text)
                headers["X-Oxygen-Audio-"+slot.upper()]=r.json()["personalSpeech"][slot]["revision"]
            self.assertIsNone(self.b.get("/api/mic").json()["personalSpeech"]["stt"])
            with patch("backend.verified_og_text.reply",return_value="Synthetic Gemini reply") as reply:
                call={"message":"Hello","threadId":"dot","personalVoice":True,"voice":{"session":str(uuid4()),"turn":str(uuid4())}}
                r=self.a.post("/api/chat",json=call,headers=headers)
                self.assertEqual(r.status_code,200,r.text)
                self.assertIn("Synthetic Gemini reply",r.text)
                reply.assert_called_once()

    def test_oauth_callback_never_overwrites_new_manual_key(self):
        import time
        from backend.hosted_oauth import HostedOAuth
        from backend import providers
        from urllib.parse import urlsplit,parse_qs
        from unittest.mock import Mock
        self.setup_pilot()
        self.server.hosted_personal_api=HostedPersonalAPI(self.accounts.origin,"first@example.org")
        upstream=Mock()
        upstream.post.return_value.status_code=200
        upstream.post.return_value.json.return_value={"key":"synthetic-oauth-returned-key"}
        manager=self.server.hosted_oauth=HostedOAuth(self.accounts.origin,openrouter=True,
                       openrouter_test_emails="first@example.org",client=upstream)
        self.server.hosted_verified_text_api=None
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)")
            db.execute("INSERT INTO oxygen_verified_workspace_session SELECT s.digest,i.project,i.uid,?,0 FROM sessions s JOIN oxygen_firebase_native_identity i ON i.owner=s.owner",(int(time.time())-1,))
            owner,=db.execute("SELECT id FROM accounts WHERE email='first@example.org'").fetchone()
        session=digest(self.a.headers["Cookie"].split("=",1)[1])
        manual=self.client();manual.headers.update(dict(self.a.headers))
        def start():
            r=self.a.post("/provider-auth/openrouter/start",json={})
            self.assertEqual(r.status_code,200,r.text)
            return parse_qs(urlsplit(r.json()["url"]).query)["state"][0]
        def choose_manual():
            r=manual.post("/api/provider",json={"action":"discover","provider":"openrouter-free-key","key":"synthetic-manual-selected-key","activeRevision":"","consent":True})
            self.assertEqual(r.status_code,200,r.text)
            pending=r.json()["pending"]
            r=manual.post("/api/provider",json={"action":"connect","activeRevision":"","revision":pending["revision"],"model":"openrouter/free","search":"off","speech":"","consent":True})
            self.assertEqual(r.status_code,200,r.text)
            return r.json()["personal"]["revision"]
        def callback(state):
            r=self.a.get("/provider-auth/openrouter/callback",params={"state":state,"code":"synthetic-oauth-code"},follow_redirects=False)
            self.assertEqual(r.status_code,303,r.text)
            self.assertEqual(r.headers["location"],"/provider-auth/openrouter/failed")
            self.assertNotIn("synthetic-oauth-returned-key",str(r.headers)+r.text)
            self.assertIsNone(manager.store.get((session,"openrouter","pending"),owner))
            self.assertIsNone(manager.store.get((session,"openrouter","credential"),owner))
        with patch("backend.storage.production_ready",return_value=True),patch.object(providers,"discover",return_value=("openrouter/free",)):
            # Stale tab after completed manual connection: no upstream exchange.
            state=start()
            revision=choose_manual()
            self.assertEqual(self.a.post("/provider-auth/openrouter/start",json={}).status_code,400)
            callback(state)
            upstream.post.assert_not_called()
            conn=self.accounts.providers.get(session,owner)
            self.assertEqual((conn.provider,conn.revision,conn.key),("openrouter-free-key",revision,"synthetic-manual-selected-key"))
            self.assertEqual(manual.post("/api/provider",json={"action":"disconnect","activeRevision":revision}).status_code,200)
            # Token exchange already dispatched: select manual during the mocked
            # upstream exchange, before final callback installation.
            state=start()
            selected=[]
            def exchange(*args,**kw):
                selected.append(choose_manual())
                return upstream.post.return_value
            upstream.post.side_effect=exchange
            callback(state)
            upstream.post.assert_called_once()
            conn=self.accounts.providers.get(session,owner)
            self.assertEqual((conn.provider,conn.revision,conn.key),("openrouter-free-key",selected[0],"synthetic-manual-selected-key"))
            self.assertNotIn("synthetic-oauth-returned-key",self.a.get("/api/status").text)
            self.assertNotIn(b"synthetic-oauth-returned-key",self.accounts.db.read_bytes())

    def test_revocation_during_discovery(self):
        store=SessionConnections()
        def lookup(*_):
            store.revoke("session")
            return ("gpt-fixture",)
        with patch("backend.providers.discover",side_effect=lookup):
            with self.assertRaises(ValueError):
                store.change("session","owner",{"action":"discover","provider":"openai","key":"synthetic-key"})
        self.assertEqual(store.entries,{})



class HostedBYOKUI(unittest.TestCase):
    setUp = HostedBYOK.setUp
    client = HostedBYOK.client
    signup = HostedBYOK.signup
    setup_pilot = HostedBYOK.setup_pilot

    def test_pilot_consent_and_key_cleanup(self):
        import os
        from playwright.sync_api import sync_playwright, expect
        self.setup_pilot()
        self.server.oxygen_unified.guest=SimpleNamespace(assets={})
        proxy_headers=dict(self.a.headers)
        token=proxy_headers.pop("cookie").split("=",1)[1]
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"))
            page=browser.new_page(viewport={"width":390,"height":844},has_touch=True,service_workers="block")
            page.context.add_cookies([{"name":"bot_session","value":token,"url":self.origin}])
            page.route("**/*",lambda route: route.fulfill(response=route.fetch(headers={**route.request.headers,**proxy_headers})))
            page.goto(self.origin)
            page.wait_for_selector("#message")
            page.evaluate("window.openProvider()")
            dialog=page.locator(".api-panel")
            key="synthetic-browser-pilot-key"
            expect(dialog.locator("input[type=password]")).to_be_visible()
            dialog.locator("input[type=password]").fill(key)
            dialog.get_by_text("Get models",exact=True).click()
            expect(dialog.locator("input[type=password]")).to_have_value(key)
            dialog.locator("input[type=checkbox]").check()
            with patch("backend.providers.discover",return_value=("gpt-fixture",)):
                dialog.get_by_text("Get models",exact=True).click()
                expect(dialog.get_by_label("OpenAI model")).to_be_visible()
            expect(dialog.get_by_label("Web search")).to_have_value("off")
            expect(dialog.get_by_label("Dictation & voice")).to_have_value("")
            dialog.get_by_text("Connect",exact=True).click()
            expect(dialog).to_be_visible()
            dialog.locator("input[type=checkbox]").check()
            dialog.get_by_text("Connect",exact=True).click()
            expect(dialog).to_have_count(0)
            self.assertFalse(page.evaluate("k => [localStorage,sessionStorage].some(s=>JSON.stringify(s).includes(k))",key))
            page.evaluate("window.openProvider()")
            dialog.get_by_text("Disconnect",exact=True).click()
            expect(dialog).to_have_count(0)
            self.assertNotIn("personal",self.a.get("/api/status").json())
            browser.close()

if __name__=="__main__":
    unittest.main()
