"""Actual guest and owned sign-in UI with synthetic Auth0/Firebase services.

No real provider request, email, OTP collection, third-party auth page
replica, or private user data. The sole external navigation is intercepted
by an unmistakable test-only confirmation page.
"""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from urllib.parse import parse_qs,urlsplit,urlencode
from html import escape
from http.server import BaseHTTPRequestHandler
import json,os,ssl,subprocess,time
import httpx
from cryptography.fernet import Fernet
from playwright.sync_api import expect,sync_playwright
from app import Chat
from backend.accounts import Accounts
from backend.auth0_email import Auth0OIDC,Auth0EmailPilot
from backend.auth0_email_routes import Auth0EmailRoutes
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.signup_provisioning import SignupProvisioning
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.unified_entry import UnifiedEntry,auth_art_pages
from tests.browser_workspace_boot_navigation import TLSFixtureServer,Quiet
from tests.test_auth0_email import Provider,ISSUER,APP_ID,MGMT_ID,UID,EMAIL
ROOT=Path(__file__).resolve().parents[1]
BRIDGE=b"""import {nativeFirebaseFlow} from '/auth/firebase/flow.mjs';
export function createOxygenFirebaseBridge(config){
  const user={emailVerified:true};const auth={currentUser:null};
  const sdk={
    async signInWithEmailAndPassword(a,email,password){
      if(email!=='first@example.test'||password!=='fixture-password-only')throw Error('Fixture only');
      auth.currentUser=user;return {user}
    },
    async reload(){},
    async getIdTokenResult(){return {signInProvider:'password',token:'existing-first-owner'}},
    async signOut(){auth.currentUser=null}
  };
  return nativeFirebaseFlow({...config,auth,sdk,location,request:window.fetch.bind(window)});
}"""


def screen(page,name):
    if target:=os.getenv("CHATTPG_AUTH0_EVIDENCE"):
        page.screenshot(path=str(Path(target)/name),animations="disabled",caret="hide")


def run():
    with TemporaryDirectory() as folder,sync_playwright() as pw:
        tmp=Path(folder)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost",
                        "-keyout",str(tmp/"tls.key"),"-out",str(tmp/"tls.crt")],
                      stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(tmp/"tls.crt",tmp/"tls.key")
        server=TLSFixtureServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())),tls)
        server.accounts=Accounts(tmp/"data",lambda path:Chat(path,MockAdapter()))
        origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
        server.local_personal_keys=False
        user=SimpleNamespace(uid=UID,email=EMAIL,email_verified=True,disabled=False,tokens_valid_after_timestamp=0,provider_data=[])
        def verify(token):
            if token!=UID:return None
            now=int(time.time())
            return {"iss":"https://securetoken.google.com/oxygen-test","aud":"oxygen-test","sub":UID,"uid":UID,
                    "email":EMAIL,"email_verified":True,"auth_time":now,"iat":now,"exp":now+3600,
                    "firebase":{"sign_in_provider":"password"}}
        signup=SignupProvisioning(db=server.accounts.db,project="oxygen-test",verifier=verify,
            get_user=lambda uid:user,limit=10,minimum_age=13,extended_sessions=True)
        # Existing owner already verified through normal first-party signup.
        signup.exchange(id_token=UID,onboarding={"name":"Existing fixture","birthday":"2000-01-01","acknowledged":True})
        provider=Provider(time.time);provider.origin=origin
        oidc=Auth0OIDC(origin=origin,issuer=ISSUER,client_id=APP_ID,client_secret="fixture_app_secret_123",
            management_id=MGMT_ID,management_secret="fixture_management_secret_123",transport=httpx.MockTransport(provider.transport))
        pilot=Auth0EmailPilot(db=server.accounts.db,signup=signup,oidc=oidc,state_key=Fernet.generate_key(),allowed_emails=(EMAIL,))
        routes=Auth0EmailRoutes(pilot,origin)
        auth=ROOT/"guest/unified-auth-ui"
        pages={
          "/auth/firebase/login":("text/html; charset=utf-8",(auth/"login.html").read_bytes()),
          "/auth/firebase/login.js":("text/javascript; charset=utf-8",(auth/"login.mjs").read_bytes()),
          "/auth/firebase/flow.mjs":("text/javascript; charset=utf-8",(auth/"native-firebase-flow.mjs").read_bytes()),
          "/auth/firebase/bridge.mjs":("text/javascript; charset=utf-8",BRIDGE),
          **auth_art_pages(auth)}
        def configure(enabled):
            pages["/auth/firebase/config"]=("application/json; charset=utf-8",json.dumps({
                "enabled":True,"expectedOrigin":origin,"signupEnabled":True,
                **({"auth0EmailEnabled":True} if enabled else {})
            }).encode())
            server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=None,
                origin=origin,signup_exchange=signup,pages=pages,auth0_email=routes if enabled else None)
            signup.email_link_recorder=pilot.record_firebase_proof if enabled else None
            signup.email_browser_revoker=pilot.cancel_browser_flows if enabled else None
        configure(False)
        Thread(target=server.serve_forever,daemon=True).start()
        # Playwright does not intercept some redirected navigations. Map this
        # exact fake issuer hostname to a second local TLS listener, never a
        # real tenant. It serves one unmistakably synthetic action only.
        provider_visits=[]
        class SyntheticConsent(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def do_GET(self):
                parts=urlsplit(self.path)
                print("local synthetic TLS request:",parts.path,flush=True)
                if self.headers.get("Host")!="fixture-tenant.us.auth0.com" or parts.path!="/authorize":
                    self.send_error(404);return
                args=parse_qs(parts.query)
                assert args["connection"]==["email"] and args["prompt"]==["login"] and args["max_age"]==["0"]
                assert args["redirect_uri"]==[origin+"/auth/auth0/callback"]
                assert "client_secret" not in args and "login_hint" not in args
                provider.nonce=args["nonce"][0];provider.verifier=args["code_challenge"][0]
                provider_visits.append(parts.path)
                callback=origin+"/auth/auth0/callback?"+urlencode({"state":args["state"][0],"code":provider.code})
                body=('<title>Synthetic fixture only</title><h1>Synthetic authorization; no email sent</h1><a href="'+
                      escape(callback,quote=True)+'">Complete fixture consent</a>').encode()
                self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
                self.send_header("Content-Length",str(len(body)));self.send_header("Cache-Control","no-store")
                self.end_headers();self.wfile.write(body)
        synthetic=TLSFixtureServer(("127.0.0.1",0),SyntheticConsent,tls)
        Thread(target=synthetic.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking","--no-proxy-server","--disable-quic",
                f"--host-resolver-rules=MAP fixture-tenant.us.auth0.com 127.0.0.1:{synthetic.server_port}"],
                env={k:v for k,v in os.environ.items() if k.lower() not in ("http_proxy","https_proxy","all_proxy","no_proxy")})
            for w,h in ((1363,936),(390,844)):
                denied=[];provider_visits.clear();errors=[]
                ctx=browser.new_context(viewport={"width":w,"height":h},is_mobile=w<500,has_touch=w<500,
                                        ignore_https_errors=True,service_workers="block",reduced_motion="reduce")
                def guard(route):
                    url=route.request.url
                    if url.startswith(origin+"/"):
                        if url==origin+"/auth/auth0/start":
                            headers=route.request.headers
                            print("own consent POST origin matches:",headers.get("origin")==origin,
                                  "site:",headers.get("sec-fetch-site"),flush=True)
                        return route.continue_()
                    parts=urlsplit(url)
                    if (parts.scheme,parts.netloc,parts.path)==("https","fixture-tenant.us.auth0.com","/authorize") and route.request.method=="GET":
                        return route.continue_()
                    denied.append((route.request.method,parts.netloc));route.abort()
                ctx.route("**/*",guard);p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
                p.on("requestfailed",lambda req:print("failed request",urlsplit(req.url).netloc,urlsplit(req.url).path,req.failure,flush=True))
                p.set_default_timeout(15000)
                # Default off: own before-login and full auth don't advertise
                # an unsupported method and routed feature itself is 404.
                configure(False);p.goto(origin+"/chattpg/")
                p.locator("#demo-account-actions a:visible").first.click()
                d=p.locator("#info.guest-auth-chooser");expect(d).to_be_visible()
                expect(d.get_by_role("button",name="Continue with email code",exact=True)).to_have_count(0)
                expect(d.get_by_role("button",name="Continue with password",exact=True)).to_have_count(0)
                p.goto(origin+"/auth/firebase/login")
                expect(p.get_by_role("button",name="Continue with email",exact=True)).to_be_visible()
                expect(p.get_by_role("button",name="Continue with email code",exact=True)).to_have_count(0)
                expect(p.get_by_role("button",name="Continue with password",exact=True)).to_have_count(0)
                assert ctx.request.get(origin+"/auth/auth0/email").status==404 and not provider_visits
                p.get_by_label("Email address",exact=True).fill(EMAIL)
                p.get_by_role("button",name="Continue with email",exact=True).click()
                expect(p.locator("#auth-password")).to_be_visible()
                assert not provider_visits
                # Enabled entry path, with no provider call until explicit
                # own consent and actual existing account reauthentication.
                # The fixture asserts the actual hydrated chooser below. Waiting for
                # all image/resource load events when swapping synthetic config
                # can stall locally even after the document is ready.
                configure(True);p.goto(origin+"/chattpg/",wait_until="domcontentloaded",timeout=45000)
                p.locator("#demo-account-actions a:visible").first.click()
                expect(d.get_by_role("button",name="Use an email code (Auth0)")).to_have_count(0)
                expect(d.locator("input[type=email]")).to_have_count(1)
                expect(d.get_by_role("button",name="Continue with password",exact=True)).to_have_count(0)
                expect(d.get_by_role("button",name="Continue with email code",exact=True)).to_have_count(0)
                expect(d.locator(".guest-email-provider-note")).to_have_count(0)
                expect(d.locator(".guest-email-continue")).to_have_text("Continue")
                field=d.get_by_label("Email address",exact=True)
                expect(d.locator('label[for="guest-auth-email"]')).to_have_text("Email address")
                d.get_by_role("button",name="Continue with email",exact=True).click()
                expect(d.locator('[role="status"]')).to_have_text("Enter a valid email address")
                assert not provider_visits and p.url==origin+"/chattpg/"
                field.fill(EMAIL);expect(d.locator('[role="status"]')).to_be_empty()
                d.get_by_role("button",name="Continue with email",exact=True).click()
                expect(p).to_have_url(origin+"/auth/firebase/login")
                expect(p.locator("#auth-email")).to_have_value(EMAIL)
                expect(p.locator("#auth-password")).to_be_visible()
                expect(p.locator("#auth-title")).to_have_text("Enter your password")
                expect(p.locator(".auth-code-divider")).to_have_count(0)
                expect(p.locator(".auth-password-choice")).to_have_count(0)
                expect(p.get_by_role("button",name="Use an email code (existing accounts)",exact=True)).to_have_count(0)
                expect(p.get_by_role("heading",name="Confirm your existing account")).to_have_count(0)
                screen(p,f"pilot-choice-{w}.png")
                expect(p.locator("#auth-email")).not_to_be_editable()
                expect(p.locator("input[autocomplete=one-time-code]:visible")).to_have_count(0)
                assert not provider_visits
                p.goto(origin+"/auth/auth0/email")  # Explicit restricted pilot entry only; not ordinary login.
                expect(p).to_have_url(origin+"/auth/auth0/email")
                expect(p.get_by_role("heading",name="Sign in with an email code")).to_be_visible()
                assert not provider_visits
                expect(p.locator("input:visible")).to_have_count(0)
                screen(p,f"entry-{w}.png")
                p.get_by_role("link",name="Link email sign-in to your existing account").click()
                expect(p.get_by_role("heading",name="Confirm your existing account")).to_be_visible()
                expect(p.locator("#auth0-link-instructions")).to_be_visible()
                p.locator("#auth-email").fill(EMAIL)
                p.get_by_role("button",name="Continue with email",exact=True).click()
                expect(p.locator("#auth-password")).to_be_visible()
                p.locator("#auth-password").fill("fixture-password-only")
                p.locator("#auth-form button[type=submit]").click()
                expect(p).to_have_url(origin+"/auth/auth0/link")
                expect(p.get_by_role("heading",name="Link your email sign-in")).to_be_visible()
                v2_before=next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session")
                assert v2_before.startswith("v2.") and not provider_visits
                screen(p,f"link-consent-{w}.png")
                p.get_by_role("button",name="Verify with Auth0 and link",exact=True).click()
                expect(p.get_by_role("heading",name="Synthetic authorization; no email sent")).to_be_visible()
                p.get_by_role("link",name="Complete fixture consent").click()
                expect(p).to_have_url(origin+"/auth/auth0/linked")
                assert next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session")==v2_before
                screen(p,f"linked-{w}.png")
                assert ctx.request.post(origin+"/auth/logout",headers={"Origin":origin},data={}).ok
                # Subsequent sign-in via full-page login, not link again.
                p.goto(origin+"/auth/firebase/login")
                expect(p.locator("#auth0-email-login")).to_have_count(0)
                expect(p.get_by_role("button",name="Continue with email",exact=True)).to_have_text("Continue")
                expect(p.get_by_role("button",name="Use an email code (existing accounts)",exact=True)).to_have_count(0)
                expect(p.locator(".auth-email-provider-note")).to_have_count(0)
                expect(p.locator("#status")).to_be_empty()
                p.get_by_role("button",name="Continue with email",exact=True).click()
                expect(p.locator("#status")).to_have_text("Enter a valid email address")
                assert len(provider_visits)==1
                p.get_by_label("Email address",exact=True).fill(EMAIL)
                expect(p.locator("#status")).to_be_empty()
                p.get_by_role("button",name="Continue with email",exact=True).click()
                expect(p.get_by_role("button",name="Use an email code (existing accounts)",exact=True)).to_have_count(0)
                expect(p.locator("#auth-password")).to_be_visible()
                assert len(provider_visits)==1
                p.get_by_role("button",name="Edit email",exact=True).click()
                expect(p.locator("#auth-password")).to_be_visible()
                expect(p.locator("#auth-password")).to_have_value("")
                expect(p.get_by_role("button",name="Use an email code (existing accounts)",exact=True)).to_have_count(0)
                expect(p.locator(".auth-email-provider-note")).to_have_count(0)
                p.get_by_role("button",name="Done editing email").click()
                expect(p.get_by_role("button",name="Use an email code (existing accounts)",exact=True)).to_have_count(0)
                p.goto(origin+"/auth/auth0/email")  # Explicit restricted pilot entry only; not ordinary login.
                expect(p).to_have_url(origin+"/auth/auth0/email")
                p.get_by_role("button",name="Continue to Auth0").click()
                expect(p.get_by_role("heading",name="Synthetic authorization; no email sent")).to_be_visible()
                p.get_by_role("link",name="Complete fixture consent").click()
                expect(p).to_have_url(origin+"/auth/auth0/continue")
                assert not any(c["name"]=="bot_session" for c in ctx.cookies())
                screen(p,f"final-consent-{w}.png")
                # A prior opt-in Google routing datum survives a pending
                # consent but not a successful different-method session.
                p.evaluate("sessionStorage.setItem('chattpg.google-remember-hint.v1','fixture-match')")
                p.get_by_role("button",name="Continue to ChatTPG",exact=True).click()
                expect(p).to_have_url(origin+"/")
                p.wait_for_function("() => window.account?.signInMethod==='email-code'")
                p.wait_for_function("() => sessionStorage.getItem('chattpg.google-remember-hint.v1')===null")
                assert next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session").startswith("a0.")
                assert p.evaluate("!account.driveOAuth&&!account.openRouterOAuth&&!account.hostedVerifiedTextBYOK&&!account.hostedPersonalAPI")
                assert not denied and not errors,(denied,errors)
                assert len(provider_visits)==2
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                assert ctx.request.post(origin+"/auth/logout",headers={"Origin":origin},data={}).ok
                ctx.close()
                print(f"PASS {w}x{h}: disabled hidden, guest and full entry, explicit Firebase reauth/link, hosted redirect+callback cookies, same existing owner, distinct limited session, logout. No real provider or email.",flush=True)
            browser.close()
        finally:
            synthetic.shutdown();synthetic.server_close()
            server.shutdown();server.server_close()
if __name__=="__main__":run()
