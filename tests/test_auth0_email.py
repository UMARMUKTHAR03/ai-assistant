"""Offline signed JWT/management fixtures; no real email or network."""
from contextlib import closing
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest import TestCase
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.accounts import Accounts,digest
from backend import storage
from backend.auth0_email import (Auth0OIDC,Auth0EmailPilot,EmailLoginDenied,EmailLoginUnavailable,
                                LinkResult,LoginConfirmation,SESSION_PREFIX,nonce_token,challenge)
from backend.firebase_native import FirebaseExchangeDenied
from backend.signup_provisioning import SignupProvisioning
from backend.unified_runtime import confirm_fresh_registry

ISSUER="https://fixture-tenant.us.auth0.com/"
ORIGIN="https://chattpg.example"
APP_ID="fixture_application_id_123"
MGMT_ID="fixture_management_id_456"
UID="existing-first-owner"
EMAIL="first@example.test"
SUB="email|original-subject"
KEY=rsa.generate_private_key(public_exponent=65537,key_size=2048)
JWK=json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(KEY.public_key()))
JWK.update({"kid":"fixture-key","alg":"RS256","use":"sig"})


def cookie_value(value):
    return value.split("=",1)[1].split(";",1)[0]


class Provider:
    def __init__(self,clock):
        self.clock=clock
        self.origin=ORIGIN
        self.code="fixture-exchange-code"
        self.email=EMAIL
        self.sub=SUB
        self.nonce=""
        self.verifier=""
        self.replacements={}
        self.profile_replacements={}
        self.status=200
        self.calls=[]

    def transport(self,request):
        url=request.url
        assert str(url).startswith(ISSUER) and url.host=="fixture-tenant.us.auth0.com"
        self.calls.append((request.method,url.path))
        if url.path=="/oauth/token":
            args={k:v[0] for k,v in parse_qs(request.content.decode()).items()}
            if args.get("grant_type")=="client_credentials":
                assert args["client_id"]==MGMT_ID and args["scope"]=="read:users"
                assert args["audience"]==ISSUER+"api/v2/"
                return httpx.Response(200,json={"access_token":"fixture-management-token",
                    "token_type":"Bearer","expires_in":600,"scope":"read:users"})
            assert args["grant_type"]=="authorization_code" and args["client_id"]==APP_ID
            assert args["redirect_uri"]==self.origin+"/auth/auth0/callback"
            if args["code"]!=self.code:return httpx.Response(400,json={"error":"invalid_grant"})
            assert challenge(args["code_verifier"])==self.verifier
            now=int(self.clock())
            claims={"iss":ISSUER,"aud":APP_ID,"sub":self.sub,"email":self.email,
                    "email_verified":True,"nonce":self.nonce,"auth_time":now,"iat":now,"exp":now+900}
            claims.update(self.replacements)
            return httpx.Response(200,json={"id_token":jwt.encode(claims,KEY,algorithm="RS256",headers={"kid":"fixture-key"}),
                    "access_token":"discarded-not-persisted"})
        if url.path=="/.well-known/jwks.json":return httpx.Response(200,json={"keys":[JWK]})
        assert url.path=="/api/v2/users/"+self.sub
        assert request.headers["Authorization"]=="Bearer fixture-management-token"
        assert url.params.get("fields")=="user_id,email,email_verified,blocked,identities"
        body={"user_id":self.sub,"email":self.email,"email_verified":True,"blocked":False,
              "identities":[{"provider":"email","connection":"email","isSocial":False,
                             "user_id":self.sub.split("|",1)[1]}]}
        body.update(self.profile_replacements)
        return httpx.Response(self.status,json=body)


class EmailFixture(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.accounts=Accounts(Path(self.tmp.name),lambda p: None)
        self.now=int(time.time())
        self.clock=lambda:self.now
        self.users={}
        self.claims={}
        self.signup=SignupProvisioning(db=self.accounts.db,project="oxygen-test",verifier=self.claims.__getitem__,
            get_user=self.users.__getitem__,limit=10,minimum_age=13,clock=self.clock,extended_sessions=True)
        confirm_fresh_registry(self.accounts.db,self.signup.project)
        self.add_firebase(UID,EMAIL)
        self.firebase=self.register(UID)
        with closing(storage.connect(self.accounts.db)) as cn:
            self.owner=cn.execute("SELECT id FROM accounts WHERE email=?",(EMAIL,)).fetchone()[0]
        self.provider=Provider(self.clock)
        self.oidc=Auth0OIDC(origin=ORIGIN,issuer=ISSUER,client_id=APP_ID,client_secret="fixture_app_secret_123",
            management_id=MGMT_ID,management_secret="fixture_management_secret_123",clock=self.clock,
            transport=httpx.MockTransport(self.provider.transport))
        self.pilot=Auth0EmailPilot(db=self.accounts.db,signup=self.signup,oidc=self.oidc,state_key=Fernet.generate_key(),allowed_emails=(EMAIL,"second@example.test"),clock=self.clock)
        self.signup.email_link_recorder=self.pilot.record_firebase_proof
        self.signup.email_browser_revoker=self.pilot.cancel_browser_flows

    def add_firebase(self,uid,email):
        self.users[uid]=SimpleNamespace(uid=uid,email=email,email_verified=True,disabled=False,
                                       tokens_valid_after_timestamp=0,provider_data=[])
        self.refresh_firebase(uid)

    def refresh_firebase(self,uid):
        self.claims[uid]={"iss":"https://securetoken.google.com/oxygen-test","aud":"oxygen-test",
                          "sub":uid,"uid":uid,"email":self.users[uid].email,"email_verified":True,
                          "auth_time":self.now,"iat":self.now,"exp":self.now+3600,
                          "firebase":{"sign_in_provider":"password"}}

    def register(self,uid):
        return cookie_value(self.signup.exchange(id_token=uid,onboarding={"name":"Fixture person","birthday":"2000-01-01","acknowledged":True}))

    def reauth(self,uid=UID,prior=None):
        self.refresh_firebase(uid)
        return cookie_value(self.signup.exchange(id_token=uid,prior_token=self.firebase if prior is None else prior,email_link=True))

    def start(self,kind="link",prior=None,browser=None):
        prior=self.firebase if prior is None else prior
        browser=browser or nonce_token()
        result=self.pilot.start(kind,prior,browser)
        parts=urlsplit(result);args={k:v[0] for k,v in parse_qs(parts.query).items()}
        assert parts.scheme=="https" and parts.netloc=="fixture-tenant.us.auth0.com" and parts.path=="/authorize"
        assert args["connection"]=="email" and args["prompt"]=="login" and args["max_age"]=="0"
        assert args["scope"]=="openid email" and args["code_challenge_method"]=="S256"
        assert args["client_id"]==APP_ID and args["redirect_uri"]==ORIGIN+"/auth/auth0/callback"
        assert "client_secret" not in args and "login_hint" not in args and "audience" not in args
        self.provider.nonce=args["nonce"];self.provider.verifier=args["code_challenge"]
        return args["state"],browser,prior

    def link(self):
        self.firebase=self.reauth()
        state,browser,prior=self.start()
        result=self.pilot.finish(self.pilot.take(state,browser,prior),self.provider.code)
        self.assertIsInstance(result,LinkResult)
        self.assertEqual(result.revoked,())
        return self.firebase

    def sign_in(self):
        state,browser,prior=self.start("login","")
        result=self.pilot.finish(self.pilot.take(state,browser,prior),self.provider.code)
        self.assertIsInstance(result,LoginConfirmation)
        with closing(storage.connect(self.accounts.db)) as cn:
            self.assertEqual(cn.execute("SELECT count(*) FROM oxygen_auth0_email_session").fetchone()[0],0)
        self.assertTrue(self.pilot.confirm_ready(browser,prior))
        raw=self.pilot.complete_login(browser,prior)
        token=cookie_value(raw)
        self.assertTrue(token.startswith(SESSION_PREFIX))
        self.assertIn("Secure",raw)
        self.assertIn("HttpOnly",raw)
        self.pilot.verify_session(digest(token),self.owner,EMAIL)
        return token

    def test_link_requires_explicit_fresh_proof_then_existing_identity_only(self):
        self.assertFalse(self.pilot.link_ready(self.firebase))
        with self.assertRaises(EmailLoginDenied):self.start()
        self.firebase=self.reauth()
        self.assertTrue(self.pilot.link_ready(self.firebase))
        state,browser,prior=self.start()
        self.assertFalse(self.pilot.link_ready(self.firebase))
        with self.assertRaises(EmailLoginDenied):self.pilot.take(state,nonce_token(),prior)
        attempt=self.pilot.take(state,browser,prior)
        with self.assertRaises(EmailLoginDenied):self.pilot.take(state,browser,prior)
        result=self.pilot.finish(attempt,self.provider.code)
        self.assertIsInstance(result,LinkResult)
        self.assertTrue(self.accounts.session_current(digest(self.firebase),self.owner))
        token=self.sign_in()
        self.assertFalse(self.accounts.session_current(digest(token),self.owner,self.signup.project,EMAIL))
        confirm_fresh_registry(self.accounts.db,self.signup.project) # unchanged after adding binding
        with closing(storage.connect(self.accounts.db)) as cn:
            self.assertEqual(cn.execute("SELECT count(*) FROM accounts").fetchone()[0],1)
            self.assertEqual(cn.execute("SELECT subject,owner FROM oxygen_auth0_email_identity").fetchone(),(SUB,self.owner))
            self.assertIsNone(cn.execute("SELECT 1 FROM oxygen_verified_workspace_session WHERE digest=?",(digest(token),)).fetchone())
            self.assertEqual(cn.execute("SELECT count(*) FROM oxygen_auth0_email_attempt").fetchone()[0],0)

    def test_no_email_only_link_or_new_owner(self):
        state,browser,prior=self.start("login","")
        with self.assertRaises(EmailLoginDenied):
            self.pilot.finish(self.pilot.take(state,browser,prior),self.provider.code)
        self.add_firebase("another-unprovisioned","new@example.test")
        with self.assertRaises(FirebaseExchangeDenied):
            self.signup.exchange(id_token="another-unprovisioned",email_link=True)
        with closing(storage.connect(self.accounts.db)) as cn:
            self.assertEqual(cn.execute("SELECT count(*) FROM accounts").fetchone()[0],1)
            self.assertEqual(cn.execute("SELECT count(*) FROM oxygen_auth0_email_identity").fetchone()[0],0)

    def test_reauth_must_be_fresh_and_not_onboarding(self):
        self.claims[UID]["auth_time"]=self.now-121
        with self.assertRaises(FirebaseExchangeDenied):
            self.signup.exchange(id_token=UID,prior_token=self.firebase,email_link=True)
        self.assertTrue(self.accounts.session_current(digest(self.firebase),self.owner))
        self.refresh_firebase(UID)
        with self.assertRaises(FirebaseExchangeDenied):
            self.signup.exchange(id_token=UID,email_link=True,onboarding={})
        self.signup.email_link_recorder=None
        with self.assertRaises(FirebaseExchangeDenied):
            self.signup.exchange(id_token=UID,email_link=True)

    def test_callback_wrong_browser_wrong_session_consumes_only_own_attempt(self):
        self.firebase=self.reauth()
        state,browser,prior=self.start()
        with self.assertRaises(EmailLoginDenied):self.pilot.take(state,nonce_token(),prior)
        with self.assertRaises(EmailLoginDenied):self.pilot.take(state,browser,"")
        with self.assertRaises(EmailLoginDenied):self.pilot.take(state,browser,prior)
        self.assertFalse(self.pilot.link_ready(prior))

    def test_callback_reauth_session_revoked_before_link(self):
        self.firebase=self.reauth()
        state,browser,prior=self.start()
        with closing(storage.connect(self.accounts.db)) as cn,cn:
            cn.execute("DELETE FROM sessions WHERE digest=?",(digest(prior),))
        with self.assertRaises(EmailLoginDenied):
            self.pilot.finish(self.pilot.take(state,browser,prior),self.provider.code)

    def test_expired_link_and_cancel_not_reusable_and_verifier_encrypted(self):
        self.firebase=self.reauth()
        state,browser,prior=self.start()
        with closing(storage.connect(self.accounts.db)) as cn:
            encrypted=cn.execute("SELECT verifier FROM oxygen_auth0_email_attempt WHERE state=?",(digest(state),)).fetchone()[0]
            self.assertTrue(encrypted.startswith("gAAAA"))
            self.assertNotEqual(encrypted,self.provider.verifier)
        self.now+=601
        with self.assertRaises(EmailLoginDenied):self.pilot.take(state,browser,prior)
        self.assertEqual(self.provider.calls,[])

    def test_wrong_provider_claims_denied_without_binding(self):
        for bad in ({"iss":"https://other.auth0.com/"},{"aud":"other-app"},{"aud":[APP_ID,"other-app"]},
                    {"nonce":"wrong"},{"email_verified":False},{"sub":"google-oauth2|not-email"},
                    {"auth_time":self.now-180},{"exp":self.now-1}):
            self.firebase=self.reauth()
            state,browser,prior=self.start()
            self.provider.replacements=bad
            with self.assertRaises(EmailLoginDenied):
                self.pilot.finish(self.pilot.take(state,browser,prior),self.provider.code)
            with closing(storage.connect(self.accounts.db)) as cn:
                self.assertEqual(cn.execute("SELECT count(*) FROM oxygen_auth0_email_identity").fetchone()[0],0)
        self.provider.replacements={}

    def test_different_verified_email_not_linked(self):
        self.firebase=self.reauth()
        state,browser,prior=self.start()
        self.provider.email="other@example.test"
        with self.assertRaises(EmailLoginDenied):
            self.pilot.finish(self.pilot.take(state,browser,prior),self.provider.code)

    def test_subject_cannot_rebind_and_unlink_tombstone_is_immutable(self):
        self.link()
        a0=self.sign_in()
        self.firebase=self.reauth()
        self.assertEqual(self.pilot.unlink(self.firebase),[digest(a0)])
        with self.assertRaises(EmailLoginDenied):self.pilot.verify_session(digest(a0),self.owner,EMAIL)
        self.add_firebase("second-owner","second@example.test")
        second=self.register("second-owner")
        fresh=self.reauth("second-owner",second)
        state,browser,prior=self.start("link",fresh)
        self.provider.email="second@example.test"
        with self.assertRaises(EmailLoginDenied):
            self.pilot.finish(self.pilot.take(state,browser,prior),self.provider.code)
        with closing(storage.connect(self.accounts.db)) as cn:
            self.assertEqual(cn.execute("SELECT owner,enabled FROM oxygen_auth0_email_identity").fetchone(),(self.owner,0))

    def test_firebase_revocation_and_auth0_current_profile_status(self):
        self.link();a0=self.sign_in()
        self.now+=31
        self.provider.profile_replacements={"blocked":True}
        with self.assertRaises(EmailLoginDenied):self.pilot.verify_session(digest(a0),self.owner,EMAIL)
        self.provider.profile_replacements={}
        self.provider.status=503
        with self.assertRaises(EmailLoginUnavailable):self.pilot.verify_session(digest(a0),self.owner,EMAIL)
        self.provider.status=200
        self.users[UID].tokens_valid_after_timestamp=self.now*1000
        with self.assertRaises(EmailLoginDenied):self.pilot.verify_session(digest(a0),self.owner,EMAIL)

    def test_login_does_not_replace_active_session_and_expiration(self):
        self.link()
        with self.assertRaises(EmailLoginDenied):self.start("login",self.firebase)
        a0=self.sign_in()
        self.now+=901
        with self.assertRaises(EmailLoginDenied):self.pilot.verify_session(digest(a0),self.owner,EMAIL)

    def test_original_signin_cancels_inflight_confirmation_and_completed_browser_session(self):
        self.link()
        state,browser,prior=self.start("login","")
        attempt=self.pilot.take(state,browser,prior)
        self.add_firebase("second-owner","second@example.test")
        second=self.register("second-owner")
        newer=cookie_value(self.signup.exchange(id_token="second-owner",prior_token=second,email_browser=browser))
        with self.assertRaises(EmailLoginDenied):self.pilot.finish(attempt,self.provider.code)
        self.assertFalse(self.pilot.confirm_ready(browser,""))
        self.assertTrue(newer.startswith("v2."))
        state,browser,prior=self.start("login","")
        self.assertIsInstance(self.pilot.finish(self.pilot.take(state,browser,prior),self.provider.code),LoginConfirmation)
        with self.assertRaises(EmailLoginDenied):self.pilot.complete_login(browser,newer)
        with self.assertRaises(EmailLoginDenied):self.pilot.complete_login(browser,"")
        state,browser,prior=self.start("login","")
        self.pilot.finish(self.pilot.take(state,browser,prior),self.provider.code)
        a0=cookie_value(self.pilot.complete_login(browser,""))
        self.pilot.verify_session(digest(a0),self.owner,EMAIL)
        self.signup.exchange(id_token="second-owner",prior_token=newer,email_browser=browser)
        with self.assertRaises(EmailLoginDenied):self.pilot.verify_session(digest(a0),self.owner,EMAIL)

    def test_unreviewed_existing_account_cannot_start_link(self):
        self.add_firebase("unreviewed-fixture","unreviewed@example.test")
        token=self.register("unreviewed-fixture")
        with self.assertRaises(FirebaseExchangeDenied):self.reauth("unreviewed-fixture",token)
        self.assertFalse(self.pilot.link_ready(token))
