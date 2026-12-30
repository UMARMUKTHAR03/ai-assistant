"""Default-off, Auth0-hosted email sign-in for explicitly linked native owners.

No OTP, passwords, refresh tokens, or provider ID tokens are retained here.
The existing Firebase registry stays authoritative for owner identity. An
Auth0 subject may be bound only by a fresh, verified Firebase reauthentication
and an independent Auth0 passwordless-email completion.
"""
from collections import deque
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from base64 import urlsafe_b64encode
import hmac
import json
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import quote, urlencode, urlsplit

import httpx
import jwt

from cryptography.fernet import Fernet, InvalidToken

from backend import storage
from backend.accounts import digest
from backend.firebase_native import FirebaseExchangeDenied, FirebaseExchangeUnavailable

SESSION_PREFIX = "a0."
TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
ISSUER = re.compile(r"https://[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z]{2})?\.auth0\.com/")
CLIENT_ID = re.compile(r"[A-Za-z0-9_-]{12,128}")
SUBJECT = re.compile(r"email\|[A-Za-z0-9_-]{1,200}")
MAX_RESPONSE = 128 * 1024
MAX_PROOFS = 64
FLOW_TTL = 600
FRESH_REAUTH = 120
SESSION_TTL = 900
STATUS_TTL = 30
CONFIRM_TTL = 90


class EmailLoginDenied(Exception):
    """Return only a generic user-facing failure; never disclose identity."""


class EmailLoginUnavailable(Exception):
    """Provider or authoritative registry temporarily inaccessible."""


def valid_email(value):
    return isinstance(value,str) and value.isascii() and 0<len(value)<=254 and bool(
        re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+",value))


def exact_https_origin(value):
    u=urlsplit(value)
    return u.scheme=="https" and bool(u.hostname) and not (u.username or u.password or u.path or u.query or u.fragment)


def valid_secret(value):
    return isinstance(value,str) and bool(re.fullmatch(r"[!-~]{16,1024}",value))


def nonce_token():
    return secrets.token_urlsafe(32)


def challenge(verifier):
    return urlsafe_b64encode(sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")


def valid_workspace_token(value):
    return isinstance(value,str) and (value=="" or bool(re.fullmatch(r"(?:(?:v2|a0)\.)?[A-Za-z0-9_-]{43}",value)))


@dataclass(frozen=True,repr=False)
class Principal:
    subject: str
    email: str
    expiry: int


class Auth0OIDC:
    """Exact managed tenant, confidential app, separately scoped M2M status gate."""
    def __init__(self, *, origin, issuer, client_id, client_secret, management_id, management_secret,
                 clock=time.time, transport=None):
        if (not isinstance(issuer,str) or not ISSUER.fullmatch(issuer)
                or not exact_https_origin(origin) or not CLIENT_ID.fullmatch(client_id)
                or not CLIENT_ID.fullmatch(management_id) or client_id==management_id
                or not valid_secret(client_secret) or not valid_secret(management_secret)):
            raise ValueError("Invalid hosted email sign-in configuration.")
        self.origin,self.issuer,self.client_id,self._secret=origin,issuer,client_id,client_secret
        self._management_id,self._management_secret=management_id,management_secret
        self.redirect_uri=origin+"/auth/auth0/callback"
        self.clock,self._transport=clock,transport
        self._lock=threading.RLock()
        self._budget=deque()
        self._upstream_slots=threading.BoundedSemaphore(4)
        self._jwks,self._keys_until=None,0
        self._management,self._management_until=None,0

    def authorize(self,state,verifier,nonce):
        if not all(isinstance(v,str) and TOKEN.fullmatch(v) for v in (state,verifier,nonce)):
            raise EmailLoginDenied()
        return self.issuer+"authorize?"+urlencode({
            "client_id":self.client_id,"response_type":"code","response_mode":"query",
            "scope":"openid email","redirect_uri":self.redirect_uri,"connection":"email",
            "state":state,"nonce":nonce,"code_challenge":challenge(verifier),
            "code_challenge_method":"S256","prompt":"login","max_age":"0"})

    def _request(self,method,path,*,data=None,headers=None,allow_missing=False,invalid_code=False):
        # Only these fixed tenant-relative paths can be called. No caller URL,
        # redirects, proxy environment, unbounded response, or token logging.
        now=self.clock()
        with self._lock:
            while self._budget and self._budget[0]<=now-60:self._budget.popleft()
            if len(self._budget)>=30:raise EmailLoginUnavailable()
            self._budget.append(now)
        if not self._upstream_slots.acquire(blocking=False):raise EmailLoginUnavailable()
        deadline=time.monotonic()+12
        try:
            with httpx.Client(transport=self._transport,follow_redirects=False,trust_env=False,
                              timeout=httpx.Timeout(8,connect=4)) as client:
                with client.stream(method,self.issuer+path, data=data,headers=headers) as res:
                    if res.status_code==404 and allow_missing:raise EmailLoginDenied()
                    if res.status_code in (400,401) and invalid_code:raise EmailLoginDenied()
                    if res.status_code!=200:raise EmailLoginUnavailable()
                    if res.headers.get("content-type","").split(";",1)[0]!="application/json":
                        raise EmailLoginUnavailable()
                    chunks=bytearray()
                    for chunk in res.iter_bytes(chunk_size=8192):
                        if time.monotonic()>deadline or len(chunks)+len(chunk)>MAX_RESPONSE:raise EmailLoginUnavailable()
                        chunks.extend(chunk)
                    value=json.loads(chunks)
                    if type(value) is not dict:raise EmailLoginUnavailable()
                    return value
        except (EmailLoginDenied,EmailLoginUnavailable):raise
        except Exception:raise EmailLoginUnavailable() from None
        finally:self._upstream_slots.release()

    def _keys(self,force=False):
        now=self.clock()
        with self._lock:
            if not force and self._jwks is not None and self._keys_until>now:
                return self._jwks
            data=self._request("GET",".well-known/jwks.json")
            keys=data.get("keys")
            if type(keys) is not list or not 1<=len(keys)<=12 or any(type(k) is not dict for k in keys):
                raise EmailLoginUnavailable()
            self._jwks,self._keys_until=keys,now+300
            return keys

    def _id_token(self,raw,nonce,began):
        if not isinstance(raw,str) or not 1<=len(raw)<=16384:
            raise EmailLoginDenied()
        try:
            header=jwt.get_unverified_header(raw)
            kid=header.get("kid")
            if (header.get("alg")!="RS256" or not isinstance(kid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",kid)
                    or any(k in header for k in ("jku","x5u","crit","jwk"))):
                raise EmailLoginDenied()
            found=[k for k in self._keys() if k.get("kid")==kid]
            if not found:found=[k for k in self._keys(force=True) if k.get("kid")==kid]
            if len(found)!=1 or found[0].get("kty")!="RSA" or found[0].get("use","sig")!="sig" or found[0].get("alg","RS256")!="RS256":
                raise EmailLoginDenied()
            key=jwt.PyJWK.from_dict(found[0],algorithm="RS256").key
            if getattr(key,"key_size",0)<2048:raise EmailLoginDenied()
            claims=jwt.decode(raw,key,algorithms=["RS256"],issuer=self.issuer,audience=self.client_id,
                leeway=30,options={"require":["iss","aud","sub","exp","iat","auth_time","nonce","email","email_verified"],
                                   "strict_aud":True})
            now=int(self.clock());sub=claims["sub"];email=claims["email"]
            if (not isinstance(sub,str) or not SUBJECT.fullmatch(sub) or not valid_email(email)
                    or claims["email_verified"] is not True or claims.get("azp",self.client_id)!=self.client_id
                    or not isinstance(claims["nonce"],str) or not hmac.compare_digest(claims["nonce"],nonce)
                    or any(type(claims[k]) is not int for k in ("exp","iat","auth_time"))
                    or claims["exp"]<=now or not max(began-30,now-FRESH_REAUTH)<=claims["auth_time"]<=claims["iat"]<=now+30):
                raise EmailLoginDenied()
            return Principal(sub,email.casefold(),claims["exp"])
        except (EmailLoginDenied,EmailLoginUnavailable):raise
        except Exception:raise EmailLoginDenied() from None

    def exchange(self,code,verifier,nonce,began):
        if not isinstance(code,str) or not re.fullmatch(r"[!-~]{1,2048}",code):
            raise EmailLoginDenied()
        value=self._request("POST","oauth/token",invalid_code=True,data={
            "grant_type":"authorization_code","client_id":self.client_id,"client_secret":self._secret,
            "redirect_uri":self.redirect_uri,"code":code,"code_verifier":verifier})
        # Discard access/refresh token data; request no offline scope.
        principal=self._id_token(value.get("id_token"),nonce,began)
        self.current(principal.subject,principal.email)
        return principal

    def _management_token(self):
        now=self.clock()
        with self._lock:
            if self._management and self._management_until>now:return self._management
            value=self._request("POST","oauth/token",data={"grant_type":"client_credentials",
                "client_id":self._management_id,"client_secret":self._management_secret,
                "audience":self.issuer+"api/v2/","scope":"read:users"})
            access=value.get("access_token");expires=value.get("expires_in")
            if (not isinstance(access,str) or not re.fullmatch(r"[!-~]{1,16384}",access)
                    or str(value.get("token_type","")).lower()!="bearer" or value.get("scope")!="read:users"
                    or type(expires) is not int or not 60<expires<=86400):
                raise EmailLoginUnavailable()
            self._management,self._management_until=access,now+min(expires-30,3600)
            return access

    def current(self,subject,email):
        if not isinstance(subject,str) or not SUBJECT.fullmatch(subject) or not valid_email(email):raise EmailLoginDenied()
        token=self._management_token()
        # Exact subject only, not an address search or broad user list.
        path="api/v2/users/"+quote(subject,safe="")+"?"+urlencode({
            "fields":"user_id,email,email_verified,blocked,identities","include_fields":"true"})
        user=self._request("GET",path,headers={"Authorization":"Bearer "+token},allow_missing=True)
        identities=user.get("identities")
        # A dedicated email-only application: reject merged/other connections,
        # changed addresses and administrative blocks. Auth0 omits 'blocked'
        # for some unblocked profiles; an explicit value may only be false.
        if (user.get("user_id")!=subject or user.get("email_verified") is not True
                or not valid_email(user.get("email")) or user["email"].casefold()!=email
                or ("blocked" in user and user["blocked"] is not False)
                or type(identities) is not list or len(identities)!=1 or type(identities[0]) is not dict
                or identities[0].get("provider")!="email" or identities[0].get("connection")!="email"
                or identities[0].get("user_id")!=subject.split("|",1)[1]
                or identities[0].get("isSocial") is not False):
            raise EmailLoginDenied()


@dataclass(frozen=True,repr=False)
class Attempt:
    kind: str
    prior_digest: str
    owner: str
    uid: str
    email: str
    issued: int
    verifier: str
    nonce: str
    began: int
    expires: int
    browser: str


@dataclass(frozen=True,repr=False)
class LoginConfirmation:
    """Provider proof accepted; still no ChatTPG session cookie."""


@dataclass(frozen=True,repr=False)
class LinkResult:
    revoked: tuple


class Auth0EmailPilot:
    """Link verified existing native owners. No account creation or email auto-link."""
    def __init__(self,*,db,signup,oidc,state_key,allowed_emails,clock=time.time):
        if (not isinstance(allowed_emails,(tuple,list,set,frozenset)) or not 1<=len(allowed_emails)<=10
            or any(not valid_email(e) or "*" in e or "," in e for e in allowed_emails)):
            raise ValueError("Managed email pilot requires explicit exact test accounts.")
        self.allowed_emails=frozenset(e.casefold() for e in allowed_emails)
        if not getattr(signup,"extended_sessions",False) or not callable(getattr(signup,"get_user",None)):
            raise ValueError("Managed email sign-in requires verified durable Firebase sessions.")
        self.db,self.signup,self.oidc,self.clock=db,signup,oidc,clock
        try:self._cipher=Fernet(state_key)
        except Exception:raise ValueError("Managed sign-in requires reviewed state encryption.") from None
        self.issuer=oidc.issuer
        self.project=signup.project
        self._lock=threading.Lock()
        self._status={}
        # Tables are only initialized when explicitly enabled. No changes to
        # existing ownership or Firebase session schema.
        with closing(storage.connect(db)) as cn,cn:
            cn.execute("PRAGMA foreign_keys=ON")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_auth0_email_identity(
                issuer TEXT NOT NULL, subject TEXT NOT NULL,
                project TEXT NOT NULL, uid TEXT NOT NULL,
                owner TEXT NOT NULL UNIQUE REFERENCES accounts(id) ON DELETE CASCADE,
                firebase_issued INTEGER NOT NULL,
                enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
                PRIMARY KEY(issuer,subject),
                FOREIGN KEY(project,uid) REFERENCES oxygen_firebase_native_identity(project,uid) ON DELETE CASCADE)""")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_auth0_email_session(
                digest TEXT PRIMARY KEY REFERENCES sessions(digest) ON DELETE CASCADE,
                issuer TEXT NOT NULL, subject TEXT NOT NULL,browser TEXT NOT NULL,
                FOREIGN KEY(issuer,subject) REFERENCES oxygen_auth0_email_identity(issuer,subject) ON DELETE CASCADE)""")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_auth0_link_proof(
                digest TEXT PRIMARY KEY REFERENCES sessions(digest) ON DELETE CASCADE,
                owner TEXT NOT NULL, project TEXT NOT NULL, uid TEXT NOT NULL,
                issued INTEGER NOT NULL, expires INTEGER NOT NULL)""")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_auth0_email_attempt(
                state TEXT PRIMARY KEY, browser TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL, prior_digest TEXT NOT NULL,
                owner TEXT NOT NULL, uid TEXT NOT NULL,email TEXT NOT NULL,issued INTEGER NOT NULL,
                verifier TEXT NOT NULL, nonce TEXT NOT NULL,began INTEGER NOT NULL,expires INTEGER NOT NULL)""")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_auth0_email_inflight(
                browser TEXT PRIMARY KEY, prior_digest TEXT NOT NULL, kind TEXT NOT NULL,expires INTEGER NOT NULL)""")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_auth0_login_confirmation(
                browser TEXT PRIMARY KEY, prior_digest TEXT NOT NULL, subject TEXT NOT NULL,
                owner TEXT NOT NULL, uid TEXT NOT NULL, email TEXT NOT NULL,
                issued INTEGER NOT NULL, id_expiry INTEGER NOT NULL,expires INTEGER NOT NULL)""")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_auth0_email_outcome(
                browser TEXT PRIMARY KEY, prior_digest TEXT NOT NULL, outcome TEXT NOT NULL,
                expires INTEGER NOT NULL)""")
            if cn.execute("SELECT 1 FROM oxygen_auth0_email_identity WHERE issuer<>? OR project<>?",(self.issuer,self.project)).fetchone():
                raise ValueError("Changing managed email issuer or Firebase project requires reviewed migration.")

    def _now(self):return int(self.clock())

    def _native(self,cn,session_digest,owner=None):
        now=self._now()
        row=cn.execute("""SELECT s.owner,v.uid,a.email,v.issued,s.expires
            FROM sessions s JOIN oxygen_verified_workspace_session v ON v.digest=s.digest
            JOIN oxygen_firebase_native_identity f ON f.project=v.project AND f.uid=v.uid AND f.owner=s.owner
            JOIN accounts a ON a.id=s.owner
            WHERE s.digest=? AND v.project=? AND s.expires>? AND length(a.salt)=0""",
            (session_digest,self.project,now)).fetchone()
        if (not row or owner is not None and row[0]!=owner or not valid_email(row[2])
                or type(row[3]) is not int or row[3]>now):
            raise EmailLoginDenied()
        return row

    def _firebase_status(self,uid,email,issued):
        try:
            user=self.signup.get_user(uid)
            self.signup._verify_current_user(user,uid,email,issued)
        except FirebaseExchangeDenied:raise EmailLoginDenied() from None
        except Exception:raise EmailLoginUnavailable() from None

    def record_firebase_proof(self,cn,token_digest,owner,uid,issued,auth_time):
        # Invoke only inside SignupProvisioning's already verified existing-
        # owner transaction. Never record ordinary login or initial signup.
        now=self._now()
        if type(auth_time) is not int or not now-FRESH_REAUTH<=auth_time<=issued<=now:
            raise FirebaseExchangeDenied()
        try:
            row=self._native(cn,token_digest,owner)
            if row[1]!=uid or row[3]!=issued:raise EmailLoginDenied()
            # A removed pilot account can still unlink its old binding after
            # fresh reauth, but cannot establish or use an email-code session.
            if (row[2].casefold() not in self.allowed_emails and not cn.execute(
                "SELECT 1 FROM oxygen_auth0_email_identity WHERE issuer=? AND project=? AND uid=? AND owner=?",
                (self.issuer,self.project,uid,owner)).fetchone()):
                raise EmailLoginDenied()
            cn.execute("DELETE FROM oxygen_auth0_link_proof WHERE expires<=?",(now,))
            if cn.execute("SELECT count(*) FROM oxygen_auth0_link_proof").fetchone()[0]>=MAX_PROOFS:
                raise EmailLoginDenied()
            cn.execute("INSERT INTO oxygen_auth0_link_proof VALUES(?,?,?,?,?,?)",
                       (token_digest,owner,self.project,uid,issued,min(now+FLOW_TTL,row[4])))
        except EmailLoginDenied:raise FirebaseExchangeDenied() from None

    def _proof(self,cn,prior):
        if not prior.startswith("v2."):raise EmailLoginDenied()
        d=digest(prior)
        row=self._native(cn,d)
        proof=cn.execute("SELECT owner,uid,issued FROM oxygen_auth0_link_proof WHERE digest=? AND project=? AND expires>?",
                         (d,self.project,self._now())).fetchone()
        if proof!=(row[0],row[1],row[3]):raise EmailLoginDenied()
        return row

    def link_ready(self,prior):
        try:
            if not valid_workspace_token(prior):return False
            with closing(storage.connect(self.db)) as cn:self._proof(cn,prior)
            return True
        except EmailLoginDenied:return False
        except sqlite3.Error:raise EmailLoginUnavailable() from None

    def start(self,kind,prior,browser):
        if kind not in ("login","link") or not valid_workspace_token(prior) or not isinstance(browser,str) or not TOKEN.fullmatch(browser):
            raise EmailLoginDenied()
        state,verifier,nonce=nonce_token(),nonce_token(),nonce_token()
        now=self._now();pd=digest(prior)
        try:
            with closing(storage.connect(self.db)) as cn,cn:
                cn.execute("PRAGMA foreign_keys=ON")
                cn.execute("BEGIN IMMEDIATE")
                owner=uid=email="";issued=0;expires=now+FLOW_TTL
                if kind=="link":
                    owner,uid,email,issued,native_until=self._proof(cn,prior)
                    if email.casefold() not in self.allowed_emails:raise EmailLoginDenied()
                    proof_until=cn.execute("SELECT expires FROM oxygen_auth0_link_proof WHERE digest=?",(pd,)).fetchone()[0]
                    expires=min(expires,native_until,proof_until)
                    cn.execute("DELETE FROM oxygen_auth0_link_proof WHERE digest=?",(pd,))
                elif prior and cn.execute("SELECT 1 FROM sessions WHERE digest=? AND expires>?",(pd,now)).fetchone():
                    raise EmailLoginDenied() # never silently replace an active account
                cn.execute("DELETE FROM oxygen_auth0_email_attempt WHERE expires<=? OR browser=?",(now,digest(browser)))
                cn.execute("DELETE FROM oxygen_auth0_email_inflight WHERE expires<=?",(now,))
                if cn.execute("SELECT count(*) FROM oxygen_auth0_email_attempt").fetchone()[0]>=MAX_PROOFS:
                    raise EmailLoginUnavailable()
                cn.execute("INSERT INTO oxygen_auth0_email_attempt VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                           (digest(state),digest(browser),kind,pd,owner,uid,email,issued,self._cipher.encrypt(verifier.encode()).decode(),nonce,now,expires))
        except (EmailLoginDenied,EmailLoginUnavailable):raise
        except sqlite3.Error:raise EmailLoginUnavailable() from None
        return self.oidc.authorize(state,verifier,nonce)

    def take(self,state,browser,prior):
        if (not isinstance(state,str) or not TOKEN.fullmatch(state) or not isinstance(browser,str)
                or not TOKEN.fullmatch(browser) or not valid_workspace_token(prior)):
            raise EmailLoginDenied()
        try:
            with closing(storage.connect(self.db)) as cn,cn:
                cn.execute("BEGIN IMMEDIATE")
                row=cn.execute("""SELECT kind,prior_digest,owner,uid,email,issued,verifier,nonce,began,expires
                    FROM oxygen_auth0_email_attempt WHERE state=? AND browser=?""",
                    (digest(state),digest(browser))).fetchone()
                if row:
                    cn.execute("DELETE FROM oxygen_auth0_email_attempt WHERE state=?",(digest(state),))
                    if row[1]==digest(prior) and row[-1]>self._now():
                        cn.execute("DELETE FROM oxygen_auth0_email_inflight WHERE expires<=?",(self._now(),))
                        if cn.execute("SELECT count(*) FROM oxygen_auth0_email_inflight").fetchone()[0]>=MAX_PROOFS:
                            row=None
                        else:
                            cn.execute("INSERT INTO oxygen_auth0_email_inflight VALUES(?,?,?,?)",
                                       (digest(browser),row[1],row[0],row[-1]))
            # A successful browser binding consumes even a cancelled or stale
            # transaction before any network call. Wrong browser cannot burn it.
            if not row or row[1]!=digest(prior) or row[-1]<=self._now():raise EmailLoginDenied()
            try:plain=self._cipher.decrypt(row[6].encode()).decode("ascii")
            except (InvalidToken,AttributeError,UnicodeError):raise EmailLoginDenied() from None
            if not TOKEN.fullmatch(plain):raise EmailLoginDenied()
            return Attempt(*row[:6],plain,*row[7:],digest(browser))
        except (EmailLoginDenied,EmailLoginUnavailable):raise
        except sqlite3.Error:raise EmailLoginUnavailable() from None

    def _linked(self,cn,subject):
        row=cn.execute("""SELECT i.owner,i.uid,a.email,i.firebase_issued
             FROM oxygen_auth0_email_identity i
             JOIN oxygen_firebase_native_identity f ON f.project=i.project AND f.uid=i.uid AND f.owner=i.owner
             JOIN accounts a ON a.id=i.owner
             WHERE i.issuer=? AND i.subject=? AND i.project=? AND i.enabled=1 AND length(a.salt)=0""",
             (self.issuer,subject,self.project)).fetchone()
        if not row or not valid_email(row[2]) or row[2].casefold() not in self.allowed_emails or type(row[3]) is not int:return None
        return row

    def _consume_inflight(self,cn,attempt):
        if not cn.execute("""SELECT 1 FROM oxygen_auth0_email_inflight
            WHERE browser=? AND prior_digest=? AND kind=? AND expires>?""",
            (attempt.browser,attempt.prior_digest,attempt.kind,self._now())).fetchone():
            raise EmailLoginDenied()
        cn.execute("DELETE FROM oxygen_auth0_email_inflight WHERE browser=?",(attempt.browser,))

    def _finish_link(self,attempt,principal):
        # Both independent provider checks have already completed. The
        # auth0 profile must match the exact freshly proved native address.
        if principal.email!=attempt.email.casefold():raise EmailLoginDenied()
        self._firebase_status(attempt.uid,attempt.email,attempt.issued)
        with closing(storage.connect(self.db)) as cn,cn:
            cn.execute("PRAGMA foreign_keys=ON");cn.execute("BEGIN IMMEDIATE")
            self._consume_inflight(cn,attempt)
            row=self._native(cn,attempt.prior_digest,attempt.owner)
            if (row[1],row[2],row[3])!=(attempt.uid,attempt.email,attempt.issued) or attempt.expires<=self._now():
                raise EmailLoginDenied()
            same=cn.execute("""SELECT owner,project,uid FROM oxygen_auth0_email_identity
                WHERE issuer=? AND subject=?""",(self.issuer,principal.subject)).fetchone()
            other=cn.execute("SELECT issuer,subject FROM oxygen_auth0_email_identity WHERE owner=?",(row[0],)).fetchone()
            if (same is not None and same!=(row[0],self.project,row[1])) or (other is not None and other!=(self.issuer,principal.subject)):
                raise EmailLoginDenied()
            sessions=tuple(d for d, in cn.execute("""SELECT v.digest FROM oxygen_auth0_email_session v
                JOIN sessions s ON s.digest=v.digest WHERE s.owner=? AND v.issuer=?""",(row[0],self.issuer)))
            # A fresh relink does not resurrect sessions from a prior link.
            for d in sessions:cn.execute("DELETE FROM sessions WHERE digest=?",(d,))
            if same:
                cn.execute("""UPDATE oxygen_auth0_email_identity SET enabled=1,firebase_issued=?
                    WHERE issuer=? AND subject=? AND owner=? AND project=? AND uid=?""",
                    (row[3],self.issuer,principal.subject,row[0],self.project,row[1]))
            else:
                cn.execute("INSERT INTO oxygen_auth0_email_identity VALUES(?,?,?,?,?,?,1)",
                           (self.issuer,principal.subject,self.project,row[1],row[0],row[3]))
        # Do not rotate or replace Firebase's v2 cookie upon link completion.
        with self._lock:self._status.clear()
        return LinkResult(sessions)

    def _prepare_login(self,attempt,principal):
        with closing(storage.connect(self.db)) as cn:
            row=self._linked(cn,principal.subject)
        if not row or row[2].casefold()!=principal.email:raise EmailLoginDenied()
        self._firebase_status(row[1],row[2],row[3])
        now=self._now()
        if principal.expiry<=now or attempt.expires<=now:raise EmailLoginDenied()
        with closing(storage.connect(self.db)) as cn,cn:
            cn.execute("PRAGMA foreign_keys=ON");cn.execute("BEGIN IMMEDIATE")
            self._consume_inflight(cn,attempt)
            if self._linked(cn,principal.subject)!=row or cn.execute("SELECT 1 FROM sessions WHERE digest=? AND expires>?",(attempt.prior_digest,now)).fetchone():
                raise EmailLoginDenied()
            cn.execute("DELETE FROM oxygen_auth0_login_confirmation WHERE expires<=? OR browser=?",(now,attempt.browser))
            if cn.execute("SELECT count(*) FROM oxygen_auth0_login_confirmation").fetchone()[0]>=MAX_PROOFS:
                raise EmailLoginUnavailable()
            cn.execute("INSERT INTO oxygen_auth0_login_confirmation VALUES(?,?,?,?,?,?,?,?,?)",
                       (attempt.browser,attempt.prior_digest,principal.subject,*row,principal.expiry,
                        min(now+CONFIRM_TTL,principal.expiry)))
        # Never write bot_session in a provider callback. A different tab can
        # have signed in while the upstream exchange was in flight.
        return LoginConfirmation()

    def _confirmation(self,cn,browser,prior):
        if not valid_workspace_token(prior) or not isinstance(browser,str) or not TOKEN.fullmatch(browser):
            return None
        return cn.execute("""SELECT prior_digest,subject,owner,uid,email,issued,id_expiry,expires
            FROM oxygen_auth0_login_confirmation WHERE browser=?""",(digest(browser),)).fetchone()

    def _confirmation_valid(self,cn,row,prior):
        now=self._now()
        return bool(row and row[0]==digest(prior) and row[6]>now and row[7]>now
                    and self._linked(cn,row[1])==row[2:6]
                    and not cn.execute("SELECT 1 FROM sessions WHERE digest=? AND expires>?",(row[0],now)).fetchone())

    def confirm_ready(self,browser,prior):
        try:
            with closing(storage.connect(self.db)) as cn:
                return self._confirmation_valid(cn,self._confirmation(cn,browser,prior),prior)
        except sqlite3.Error:raise EmailLoginUnavailable() from None

    def complete_login(self,browser,prior):
        # Own-origin explicit final confirmation, without upstream/network
        # work before setting the cookie. The next workspace request checks
        # both current provider identities again under its distinct scope.
        if not isinstance(browser,str) or not TOKEN.fullmatch(browser) or not valid_workspace_token(prior):
            raise EmailLoginDenied()
        token=SESSION_PREFIX+nonce_token();age=0;now=self._now()
        try:
            with closing(storage.connect(self.db)) as cn,cn:
                cn.execute("PRAGMA foreign_keys=ON");cn.execute("BEGIN IMMEDIATE")
                row=self._confirmation(cn,browser,prior)
                if row:cn.execute("DELETE FROM oxygen_auth0_login_confirmation WHERE browser=?",(digest(browser),))
                if self._confirmation_valid(cn,row,prior):
                    age=min(SESSION_TTL,row[6]-now)
                    if age>0:
                        cn.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),row[2],now+age))
                        cn.execute("INSERT INTO oxygen_auth0_email_session VALUES(?,?,?,?)",(digest(token),self.issuer,row[1],digest(browser)))
            if age<=0:raise EmailLoginDenied()
            return f"bot_session={token}; Max-Age={age}; HttpOnly; SameSite=Lax; Path=/; Secure"
        except (EmailLoginDenied,EmailLoginUnavailable):raise
        except sqlite3.Error:raise EmailLoginUnavailable() from None

    def cancel_browser_flows(self,cn,browser):
        """Atomically end pending managed-email work on a fresh native login."""
        if not isinstance(browser,str) or not TOKEN.fullmatch(browser):raise FirebaseExchangeDenied()
        bd=digest(browser)
        # A native login may have started concurrently with a final confirm.
        # If the confirm committed first, invalidate that browser's a0 row so
        # an out-of-order cookie response can never access the wrong account.
        sessions=[d for d, in cn.execute("SELECT digest FROM oxygen_auth0_email_session WHERE browser=?",(bd,))]
        for d in sessions:cn.execute("DELETE FROM sessions WHERE digest=?",(d,))
        cn.execute("DELETE FROM oxygen_auth0_email_attempt WHERE browser=?",(bd,))
        cn.execute("DELETE FROM oxygen_auth0_email_inflight WHERE browser=?",(bd,))
        cn.execute("DELETE FROM oxygen_auth0_login_confirmation WHERE browser=?",(bd,))
        cn.execute("DELETE FROM oxygen_auth0_email_outcome WHERE browser=?",(bd,))

    def report_outcome(self,browser,prior,outcome):
        if outcome not in ("linked","unlinked") or not valid_workspace_token(prior) or not prior.startswith("v2.") or not TOKEN.fullmatch(browser):
            raise EmailLoginDenied()
        now=self._now()
        try:
            with closing(storage.connect(self.db)) as cn,cn:
                cn.execute("BEGIN IMMEDIATE")
                self._native(cn,digest(prior))
                cn.execute("DELETE FROM oxygen_auth0_email_outcome WHERE expires<=? OR browser=?",(now,digest(browser)))
                if cn.execute("SELECT count(*) FROM oxygen_auth0_email_outcome").fetchone()[0]>=MAX_PROOFS:
                    raise EmailLoginUnavailable()
                cn.execute("INSERT INTO oxygen_auth0_email_outcome VALUES(?,?,?,?)",(digest(browser),digest(prior),outcome,now+CONFIRM_TTL))
        except (EmailLoginDenied,EmailLoginUnavailable):raise
        except sqlite3.Error:raise EmailLoginUnavailable() from None

    def consume_outcome(self,browser,prior,outcome):
        if not isinstance(browser,str) or not TOKEN.fullmatch(browser) or not valid_workspace_token(prior):
            return False
        try:
            with closing(storage.connect(self.db)) as cn,cn:
                cn.execute("BEGIN IMMEDIATE")
                row=cn.execute("SELECT prior_digest,outcome,expires FROM oxygen_auth0_email_outcome WHERE browser=?",(digest(browser),)).fetchone()
                if row:cn.execute("DELETE FROM oxygen_auth0_email_outcome WHERE browser=?",(digest(browser),))
                if not row or row[0]!=digest(prior) or row[1]!=outcome or row[2]<=self._now():return False
                try:self._native(cn,digest(prior))
                except EmailLoginDenied:return False
                return True
        except sqlite3.Error:raise EmailLoginUnavailable() from None

    def finish(self,attempt,code):
        if attempt.kind not in ("link","login") or attempt.expires<=self._now():raise EmailLoginDenied()
        principal=self.oidc.exchange(code,attempt.verifier,attempt.nonce,attempt.began)
        try:
            return self._finish_link(attempt,principal) if attempt.kind=="link" else self._prepare_login(attempt,principal)
        except EmailLoginDenied:raise
        except sqlite3.IntegrityError:raise EmailLoginDenied() from None
        except sqlite3.Error:raise EmailLoginUnavailable() from None

    def _session_row(self,cn,session,owner,email):
        marker=cn.execute("""SELECT v.subject FROM oxygen_auth0_email_session v
            JOIN sessions s ON s.digest=v.digest WHERE s.digest=? AND s.owner=? AND s.expires>? AND v.issuer=?""",
            (session,owner,self._now(),self.issuer)).fetchone()
        if not marker:raise EmailLoginDenied()
        row=self._linked(cn,marker[0])
        if not row or row[0]!=owner or row[2]!=email:raise EmailLoginDenied()
        return (marker[0],*row)

    def verify_session(self,session,owner,email):
        # Always require current durable session and immutable binding, even
        # on a cached provider status. Only exact subject+owner+UID+email
        # checks may be reused for a bounded 30 seconds.
        try:
            with closing(storage.connect(self.db)) as cn:row=self._session_row(cn,session,owner,email)
            now=self._now()
            with self._lock:cached=self._status.get(row,0)>now
            if not cached:
                self.oidc.current(row[0],row[3].casefold())
                self._firebase_status(row[2],row[3],row[4])
            with closing(storage.connect(self.db)) as cn:
                if self._session_row(cn,session,owner,email)!=row:raise EmailLoginDenied()
            if not cached:
                with self._lock:
                    self._status={k:v for k,v in self._status.items() if v>now}
                    if len(self._status)>=128:self._status.clear()
                    self._status[row]=now+STATUS_TTL
        except (EmailLoginDenied,EmailLoginUnavailable):raise
        except sqlite3.Error:raise EmailLoginUnavailable() from None

    def unlink(self,prior):
        # Requires fresh reauthentication again. Preserve immutable tombstone;
        # disable mapping and revoke only email-code sessions for that owner.
        if not valid_workspace_token(prior):raise EmailLoginDenied()
        try:
            with closing(storage.connect(self.db)) as cn:row=self._proof(cn,prior)
            self._firebase_status(row[1],row[2],row[3])
            with closing(storage.connect(self.db)) as cn,cn:
                cn.execute("PRAGMA foreign_keys=ON");cn.execute("BEGIN IMMEDIATE")
                if self._proof(cn,prior)!=row:raise EmailLoginDenied()
                cn.execute("DELETE FROM oxygen_auth0_link_proof WHERE digest=?",(digest(prior),))
                sessions=[d for d, in cn.execute("""SELECT v.digest FROM oxygen_auth0_email_session v
                    JOIN sessions s ON s.digest=v.digest WHERE s.owner=? AND v.issuer=?""",(row[0],self.issuer))]
                cn.execute("UPDATE oxygen_auth0_email_identity SET enabled=0 WHERE owner=? AND issuer=?",(row[0],self.issuer))
                for d in sessions:cn.execute("DELETE FROM sessions WHERE digest=?",(d,))
            with self._lock:self._status.clear()
            return sessions
        except EmailLoginDenied:raise
        except sqlite3.Error:raise EmailLoginUnavailable() from None
