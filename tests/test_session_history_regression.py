"""Regression for the abrupt 15-minute Firebase workspace cutoff and hosted
saved-data deletion. Only disposable local accounts/DBs and fake providers.
"""
from contextlib import closing
from functools import partial
import http.client
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Thread
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app import Chat, Handler, ThreadingHTTPServer
from backend import storage
from backend.accounts import Accounts, digest, workspace_context
from backend.firebase_native import FirebaseExchangeUnavailable
from backend.model import MockAdapter
from backend.qr_signin import QRSignIn, Denied
from backend.signup_provisioning import SignupProvisioning
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.unified_entry import UnifiedEntry


class LocalGuest:
    def enable_signup(self):
        pass


class VerifiedSessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.hostname = "oxygen.test"
        self.origin = "https://" + self.hostname
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(
            Handler, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        self.addCleanup(self.server.server_close)
        self.accounts = self.server.accounts = Accounts(Path(folder.name), lambda path: Chat(path, MockAdapter()))
        self.accounts.origin = self.origin
        self.now = int(time.time())
        self.users = {u:SimpleNamespace(uid=u, email=u+"@example.test", email_verified=True,
                      disabled=False, provider_data=[], tokens_valid_after_timestamp=(self.now-100)*1000)
                      for u in ("fixture-alice", "fixture-bob")}
        self.down = False
        self.life = 3600
        self.claims = {}
        self.issuer = SignupProvisioning(db=self.accounts.db, project="oxygen-test",
            verifier=lambda tok:self.claims.get(tok), get_user=self.user, limit=10, minimum_age=13,
            clock=lambda:self.now, qr_enabled=True, extended_sessions=True)
        self.server.oxygen_unified = UnifiedEntry(guest=LocalGuest(), exchange=None, origin=self.origin,
            signup_exchange=self.issuer)
        Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def user(self, uid):
        if self.down:
            raise FirebaseExchangeUnavailable()
        return self.users[uid]

    def req(self, method, route, body=None, token=None, context=None):
        headers = {"Host":self.hostname, "Origin":self.origin, "X-Oxygen-Auth":"1"}
        if token:
            headers["Cookie"] = "bot_session="+token
        if context:
            headers["X-Oxygen-Workspace-Context"] = context
        if body is not None:
            headers["Content-Type"] = "application/json"
        c = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=8)
        with closing(c):
            c.request(method, route, json.dumps(body) if body is not None else None, headers)
            response=c.getresponse()
            return response.status, response.headers, response.read()

    def login(self, uid="fixture-alice", *, prior=None, life=3600):
        user = self.users[uid]
        self.claims[uid] = dict(aud="oxygen-test", iss="https://securetoken.google.com/oxygen-test",
            sub=uid, uid=uid, email=user.email, email_verified=True, auth_time=self.now, iat=self.now,
            exp=self.now+life, firebase={"sign_in_provider":"password"})
        data={"idToken":uid,"onboarding":{"name":"Fixture","birthday":"2000-01-01","acknowledged":True}}
        status,headers,body=self.req("POST","/auth/firebase/session",data,token=prior)
        self.assertEqual(status,200,body)
        cookie=headers["Set-Cookie"]
        self.assertIn("HttpOnly; SameSite=Lax; Path=/; Secure",cookie)
        return cookie.split(";",1)[0].split("=",1)[1],cookie

    def session(self, token, context=None):
        return self.req("GET","/api/session",token=token,context=context or workspace_context(token))

    def test_return_after_old_cap_and_real_expiry(self):
        token,cookie=self.login()
        self.assertTrue(token.startswith("v2."))
        self.assertIn("Max-Age=3600",cookie)
        with sqlite3.connect(self.accounts.db) as db:
            start=self.now
            self.assertEqual(db.execute("SELECT expires FROM sessions WHERE digest=?",(digest(token),)).fetchone()[0],start+3600)
        self.assertEqual(self.session(token)[0],200)
        # The original bug happened upon returning after the old fixed 900s
        # cutoff. Advance the injected provider clock without waiting.
        self.now+=960
        self.assertEqual(self.session(token)[0],200)
        self.assertEqual(self.req("GET","/",token=token)[0],200)
        self.assertEqual(self.req("GET","/account.js",token=token)[0],200)
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("UPDATE sessions SET expires=0 WHERE digest=?",(digest(token),))
        status,headers,_=self.session(token)
        self.assertEqual(status,401)
        self.assertEqual(headers["X-Oxygen-Sign-In"],"/auth/firebase/login")

    def test_bookmarked_guest_entry_resumes_existing_session_not_an_expired_one(self):
        from backend.guest_static import GuestStatic
        guest=GuestStatic(Path(__file__).resolve().parents[1]/"public-preview-dist")
        self.server.oxygen_unified.guest=guest
        token,_=self.login()
        # Simulate leaving and returning to a bookmark at the public landing
        # URL, with the same durable registry but no in-process verifier cache.
        self.now+=1200
        self.issuer=SignupProvisioning(db=self.accounts.db, project="oxygen-test",
            verifier=lambda tok:self.claims.get(tok), get_user=self.user, limit=10,
            minimum_age=13,clock=lambda:self.now,qr_enabled=True,extended_sessions=True)
        self.server.oxygen_unified.signup_exchange=self.issuer
        with patch("time.time",return_value=self.now):
            for method,path in (("GET","/chattpg/"),("HEAD","/chattpg"),("GET","/chattpg/index.html"),("GET","/oxygen-app/"),("HEAD","/oxygen-app"),("GET","/oxygen-app/index.html")):
                status,headers,body=self.req(method,path,token=token)
                self.assertEqual((status,headers.get("Location"),body),(303,"/",b""))
                self.assertEqual(headers["Cache-Control"],"no-store")
                self.assertNotIn("Set-Cookie",headers)
            self.down=True
            self.assertEqual(self.req("GET","/",token=token)[0],503)
            self.down=False
            self.assertEqual(self.req("GET","/",token=token)[0],200)
            self.assertEqual(self.session(token)[0],200)
            with patch.object(storage,"connect",side_effect=storage.StorageUnavailable("fixture")):
                self.assertEqual(self.req("GET","/chattpg/",token=None)[0],200)
                self.assertEqual(self.req("GET","/oxygen-app/",token=None)[0],308)
                status,headers,_=self.req("GET","/oxygen-app/",token=token)
                self.assertEqual(status,503)
                self.assertNotIn("Set-Cookie",headers)
                self.assertNotIn("X-Oxygen-Sign-In",headers)
            self.assertEqual(self.req("GET","/oxygen-app/scripts/guest-auth-startup.js",token=token)[0],200)
        # The return path must not renew or recreate the cookie, even at expiry.
        self.now+=2401
        with patch("time.time",return_value=self.now):
            status,headers,body=self.req("GET","/oxygen-app/",token=token)
            self.assertEqual((status,headers["Location"],body),(308,"/chattpg/",b""))
            self.assertNotIn("Set-Cookie",headers)
            status,headers,body=self.req("GET","/chattpg/",token=token)
            self.assertEqual(status,200)
            self.assertNotIn("Set-Cookie",headers)
            self.assertIn(b"Guest chat",body)
            self.assertEqual(self.session(token)[0],401)
            self.assertEqual(self.req("GET","/account.js",token=token)[0],401)

    def test_provider_expiry_logout_replacement_outage_revocation(self):
        token,cookie=self.login(life=120)
        self.assertIn("Max-Age=120",cookie)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT expires FROM sessions WHERE digest=?",(digest(token),)).fetchone()[0],self.now+120)
        replacement,_=self.login("fixture-bob",prior=token)
        self.assertEqual(self.session(token)[0],401)
        self.assertEqual(self.session(replacement,workspace_context(token))[0],401)
        self.assertEqual(self.session(replacement)[0],200)
        self.now+=31
        self.down=True
        status,headers,_=self.session(replacement)
        self.assertEqual(status,503)
        self.assertNotIn("X-Oxygen-Sign-In",headers)
        self.down=False
        self.assertEqual(self.session(replacement)[0],200)
        # Once Firebase invalidates the original token, the next bounded
        # provider recheck must reject and revoke the native session.
        self.now+=31
        self.users["fixture-bob"].tokens_valid_after_timestamp=self.now*1000
        self.assertEqual(self.session(replacement)[0],401)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertIsNone(db.execute("SELECT 1 FROM sessions WHERE digest=?",(digest(replacement),)).fetchone())
        from backend.guest_static import GuestStatic
        self.server.oxygen_unified.guest=GuestStatic(Path(__file__).resolve().parents[1]/"public-preview-dist")
        for stale in (token,replacement):
            for path,destination,code in (("/oxygen-app/","/chattpg/",308),("/chattpg/",None,200)):
                status,headers,_=self.req("GET",path,token=stale)
                self.assertEqual((status,headers.get("Location")),(code,destination))
                self.assertNotIn("Set-Cookie",headers)
        another,_=self.login("fixture-alice")
        self.assertEqual(self.req("POST","/auth/logout",{},token=another,context=workspace_context(another))[0],200)
        self.assertEqual(self.session(another)[0],401)

    def test_old_qr_window_is_not_extended(self):
        token,_=self.login()
        qr=QRSignIn(self.accounts.db,"oxygen-test",self.origin,clock=lambda:self.now,
            verified_session_gate=self.issuer.verify_workspace_session)
        with closing(storage.connect(self.accounts.db)) as db:
            _,expires=qr._direct(db,digest(token))
            self.assertEqual(expires,self.now+900)
            self.now+=901
            with self.assertRaises(Denied):
                qr._direct(db,digest(token))
        self.assertEqual(self.session(token)[0],200)
        token,_=self.login()
        self.now+=31
        self.users["fixture-alice"].tokens_valid_after_timestamp=self.now*1000
        with closing(storage.connect(self.accounts.db)) as db:
            with self.assertRaises(Denied):
                qr._direct(db,digest(token))


class HostedDeleteTests(unittest.TestCase):
    def test_scoped_atomic_delete_via_http_with_strict_remote_driver(self):
        # A pinned local libSQL driver exercises legacy-compatible SQL and
        # transactions. A strict adapter rejects unsupported connection-local
        # PRAGMA writes as a hosted server may. No actual hosted data touched.
        try:
            import libsql
        except ImportError:
            self.skipTest("Pinned optional libSQL driver is not installed.")
        from tests import test_accounts
        flags={"failure":False}
        class StrictRemote(storage.Connection):
            def execute(self,sql,args=()):
                if sql.startswith("PRAGMA secure_delete"):
                    raise storage.StorageUnavailable("Remote storage operation failed.")
                if flags["failure"] and sql=="DELETE FROM generated_files":
                    raise storage.StorageUnavailable("Remote storage operation failed.")
                return super().execute(sql,args)
        def connect(path):
            c=StrictRemote(libsql.connect(database=str(path)))
            c.execute("PRAGMA foreign_keys=ON")
            return c
        with patch.object(storage,"connect",connect),patch.object(storage,"remote_enabled",return_value=True):
            fixture=test_accounts.HostedTests("test_isolation_and_temp")
            fixture.setUp()
            try:
                a,b=fixture.a,fixture.b
                fixture.signup(a,"DeleteA")
                fixture.signup(b,"DeleteB")
                # Seed disposable accounts with confidential synthetic owner
                # markers and verify that deletion touches only the caller.
                for client, marker in ((a,"A marker"),(b,"B marker")):
                    client.post("/api/profile",json={"action":"instructions","instructions":marker}).raise_for_status()
                    client.post("/api/chat",json={"threadId":"dot","message":marker}).raise_for_status()
                    client.post("/api/workspace",json={"action":"create","name":marker+".txt","text":marker}).raise_for_status()
                tag=workspace_context(a.cookies.get("bot_session"))
                context={"X-Oxygen-Workspace-Context":tag}
                denied=a.post("/api/profile",json={"action":"delete","confirmation":"wrong"},headers=context)
                self.assertEqual(denied.status_code,400)
                # Simulate an error after early DELETE statements; all must roll back.
                flags["failure"]=True
                failed=a.post("/api/profile",json={"action":"delete","confirmation":"DELETE"},headers=context)
                self.assertEqual(failed.status_code,500)
                self.assertIn("Could not confirm deletion",failed.json()["error"])
                flags["failure"]=False
                self.assertIn("A marker",a.get("/api/history").text)
                self.assertIn("A marker",a.get("/api/profile").text)
                self.assertIn("A marker",a.post("/api/workspace",json={"action":"list"}).text)
                completed=a.post("/api/profile",json={"action":"delete","confirmation":"DELETE"},headers=context)
                self.assertEqual(completed.status_code,200,completed.text)
                self.assertGreater(completed.json()["generation"],0)
                self.assertEqual(a.get("/api/history").json()["messages"],[])
                self.assertEqual(a.get("/api/profile").json()["instructions"],"")
                self.assertEqual(a.post("/api/workspace",json={"action":"list"}).json()["files"],[])
                self.assertEqual(a.get("/api/session",headers=context).status_code,200)
                self.assertIn("B marker",b.get("/api/profile").text)
                self.assertIn("B marker",b.get("/api/history").text)
                self.assertIn("B marker",b.post("/api/workspace",json={"action":"list"}).text)
            finally:
                fixture.doCleanups()


if __name__=="__main__":
    unittest.main()
