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
