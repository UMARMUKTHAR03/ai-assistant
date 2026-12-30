"""Real loopback HTTP handlers with synthetic provider responses only."""
from functools import partial
from pathlib import Path
from threading import Thread
from urllib.parse import urlencode,parse_qs,urlsplit
import http.client
import json
from unittest import TestCase

from app import Chat,Handler,ThreadingHTTPServer
from backend.auth0_email_routes import Auth0EmailRoutes,COOKIE
from backend.accounts import digest
from backend.guest_static import GuestStatic
from backend.hosted_oauth import HostedOAuth
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from tests import test_auth0_email as fixture

ROOT=Path(__file__).resolve().parents[1]
HOST="chattpg.example"
ORIGIN=fixture.ORIGIN


class Quiet(Handler):
    def log_message(self,*_):pass


class HTTPTests(TestCase):
    add_firebase=fixture.EmailFixture.add_firebase
    refresh_firebase=fixture.EmailFixture.refresh_firebase
    register=fixture.EmailFixture.register
    # Test the production handlers, not a simulated redirect response.
    def setUp(self):
        fixture.EmailFixture.setUp(self)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        self.accounts.factory=lambda p:Chat(p,MockAdapter())
        self.accounts.origin=ORIGIN
        self.server.accounts=self.accounts
        self.server.local_personal_keys=False
        self.server.hosted_oauth=HostedOAuth(ORIGIN,drive={"client_id":"fixture-only","client_secret":"fixture-only",
            "picker_key":"fixture-only","project_number":"1"},drive_test_emails=fixture.EMAIL)
        self.server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=None,
            origin=ORIGIN,signup_exchange=self.signup,auth0_email=Auth0EmailRoutes(self.pilot,ORIGIN))
        Thread(target=self.server.serve_forever,daemon=True).start()
        self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)

    def req(self,method,path,*,cookies=None,origin=None,body=None,ctype=None,extra=None):
        headers={"Host":HOST,**(extra or {})}
        if cookies:headers["Cookie"]="; ".join(k+"="+v for k,v in cookies.items())
        if origin is not None:headers["Origin"]=origin
        if ctype:headers["Content-Type"]=ctype
        c=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=10)
        try:
            c.request(method,path,body,headers)
            r=c.getresponse();return r.status,r.headers,r.read()
        finally:c.close()

    def csrf(self,path,prior=""):
        cookies={"bot_session":prior} if prior else {}
        status,headers,body=self.req("GET",path,cookies=cookies)
        self.assertEqual(status,200)
        self.assertIn("no-store",headers["Cache-Control"])
        self.assertEqual(headers["Referrer-Policy"],"same-origin")
        self.assertNotIn(b'autocomplete="one-time-code"',body)
        self.assertNotIn(b'type="password"',body)
        value=next(x for x in headers.get_all("Set-Cookie") if x.startswith(COOKIE+"="))
        self.assertIn("Secure",value);self.assertIn("HttpOnly",value);self.assertIn("SameSite=Lax",value)
        cookies[COOKIE]=fixture.cookie_value(value)
        return cookies

    def post(self,cookies,action,origin=ORIGIN):
        return self.req("POST","/auth/auth0/start",cookies=cookies,origin=origin,
            body=urlencode({"csrf":cookies[COOKIE],"action":action}),ctype="application/x-www-form-urlencoded",
            extra={"Sec-Fetch-Site":"same-origin"})

    def begin_http(self,path,action,prior=""):
        cookies=self.csrf(path,prior)
        status,headers,body=self.post(cookies,action)
        self.assertEqual(status,303)
        self.assertEqual(body,b"")
        url=urlsplit(headers["Location"]);self.assertEqual(url.netloc,"fixture-tenant.us.auth0.com")
        query=parse_qs(url.query)
        self.assertEqual(query["connection"],["email"])
        self.provider.nonce=query["nonce"][0];self.provider.verifier=query["code_challenge"][0]
        cookies[COOKIE]=fixture.cookie_value(headers["Set-Cookie"])
        return cookies,query["state"][0]

    def callback(self,cookies,state,code=None):
        return self.req("GET","/auth/auth0/callback?"+urlencode({"state":state,"code":code or self.provider.code}),
                        cookies=cookies,extra={"Sec-Fetch-Mode":"navigate","Sec-Fetch-Dest":"document"})

    def actual_link(self):
        status,headers,_=self.req("POST","/auth/firebase/session",cookies={"bot_session":self.firebase},origin=ORIGIN,
            body=json.dumps({"idToken":fixture.UID,"emailLink":True}),ctype="application/json",
            extra={"X-Oxygen-Auth":"1","Sec-Fetch-Site":"same-origin"})
        self.assertEqual(status,200);self.firebase=fixture.cookie_value(headers["Set-Cookie"])
        cookies,state=self.begin_http("/auth/auth0/link","link",prior=self.firebase)
        status,headers,_=self.callback(cookies,state)
        self.assertEqual((status,headers["Location"]),(303,"/auth/auth0/linked"))
        self.assertIsNone(headers.get_all("Set-Cookie"))
        status,receipt_headers,receipt=self.req("GET","/auth/auth0/linked",cookies=cookies)
        self.assertEqual(status,200);self.assertIn(b"Email sign-in linked",receipt)
        self.assertTrue(receipt_headers["Set-Cookie"].startswith(COOKIE+"="))
        self.assertEqual(self.req("GET","/auth/auth0/linked",cookies=cookies)[0],303)
        self.assertEqual(self.req("GET","/api/session",cookies={"bot_session":self.firebase})[0],200)

    def actual_login(self):
        cookies,state=self.begin_http("/auth/auth0/email","login")
        status,headers,_=self.callback(cookies,state)
        self.assertEqual((status,headers["Location"]),(303,"/auth/auth0/continue"))
        self.assertIsNone(headers.get_all("Set-Cookie"))
        self.assertEqual(self.req("GET","/auth/auth0/continue",cookies=cookies)[0],200)
        status,headers,_=self.post(cookies,"complete")
        self.assertEqual((status,headers["Location"]),(303,"/"))
        return fixture.cookie_value(next(x for x in headers.get_all("Set-Cookie") if x.startswith("bot_session=")))

    def test_http_existing_link_and_signin_access_gates(self):
        self.actual_link()
        token=self.actual_login();a0={"bot_session":token}
        status,_,body=self.req("GET","/account.js",cookies=a0)
        self.assertEqual(status,200)
        account=json.loads(body.decode().removeprefix("window.account=").removesuffix(";"))
        self.assertEqual(account["email"],fixture.EMAIL)
        self.assertEqual(account["signInMethod"],"email-code")
        for flag in ("driveOAuth","openRouterOAuth","hostedPersonalAPI","hostedVerifiedTextBYOK","hostedOwnerRouterKey","personalAudioBYOK","localTextBYOK"):
            self.assertIs(account[flag],False,flag)
        self.assertFalse(self.accounts.oauth_session_current(digest(token),self.owner,self.signup.project,fixture.EMAIL))
        self.assertEqual(self.req("GET","/chattpg/",cookies=a0)[1]["Location"],"/")
        for path in ("/auth/password","/auth/logout-others","/api/provider","/api/provider/audio"):
            self.assertEqual(self.req("POST",path,cookies=a0,origin=ORIGIN,body="{}",ctype="application/json")[0],403)
        self.assertEqual(self.req("GET","/provider-auth/drive/state",cookies=a0)[0],403)
        self.assertEqual(self.req("GET","/api/session",cookies=a0)[0],200)
        self.assertEqual(self.req("POST","/auth/logout",cookies=a0,origin=ORIGIN,body="{}",ctype="application/json")[0],200)
        self.assertEqual(self.req("GET","/api/session",cookies=a0)[0],401)
        self.assertEqual(self.req("GET","/api/session",cookies={"bot_session":self.firebase})[0],200)

    def test_http_disabled_and_cookie_origin_replay(self):
        cookies=self.csrf("/auth/auth0/email")
        status,headers,_=self.post(cookies,"login",origin="https://unrelated.example")
        self.assertEqual((status,headers["Location"]),(303,"/auth/auth0/failed"))
        self.assertFalse(self.provider.calls)
        self.actual_link();cookies,state=self.begin_http("/auth/auth0/email","login")
        wrong={COOKIE:"A"*43}
        status,headers,_=self.callback(wrong,state)
        self.assertEqual((status,headers["Location"]),(303,"/auth/auth0/failed"))
        # The wrong browser cannot trigger another exchange.
        self.assertEqual(sum(c==("POST","/oauth/token") for c in self.provider.calls),2)
        status,headers,_=self.callback(cookies,state)
        self.assertEqual((status,headers["Location"]),(303,"/auth/auth0/continue"))
        self.assertIsNone(headers.get_all("Set-Cookie"))
        status,headers,_=self.post(cookies,"complete")
        self.assertEqual((status,headers["Location"]),(303,"/"))
        a0=fixture.cookie_value(next(x for x in headers.get_all("Set-Cookie") if x.startswith("bot_session=")))
        status,headers,_=self.callback(cookies,state)
        self.assertEqual((status,headers["Location"]),(303,"/auth/auth0/failed"))
        self.server.oxygen_unified.auth0_email=None
        self.assertEqual(self.req("GET","/auth/auth0/email")[0],404)
        self.assertEqual(self.req("GET","/api/session",cookies={"bot_session":a0})[0],401)
        self.assertEqual(self.req("GET","/api/session",cookies={"bot_session":self.firebase})[0],200)
