"""Explicit opt-in verified-password provisioning. Existing account ownership unchanged."""
from contextlib import closing
from datetime import date,datetime,timezone
import re,secrets,sqlite3,time,unicodedata,threading
from backend import storage
from backend.accounts import digest
from backend.firebase_native import NativeFirebaseExchange,FirebaseExchangeDenied,FirebaseExchangeUnavailable,FRESHNESS,TTL

# Extended browser sessions retain only an opaque server session cookie, never
# a Firebase token. They may live until the signed ID token's real expiration.
# The distinct prefix is outside token_urlsafe's alphabet and prevents an
# extended cookie from falling back to the pre-existing short-session path.
VERIFIED_SESSION_PREFIX = "v2."
VERIFIED_SESSION_TTL = 3600
VERIFIED_STATUS_SECONDS = 30


class NeedsOnboarding(Exception):pass
class InvalidOnboarding(ValueError):pass


def profile(payload, now, minimum_age):
    if type(payload) is not dict or set(payload)!={"name","birthday","acknowledged"} or payload["acknowledged"] is not True:
        raise InvalidOnboarding()
    name=payload["name"];raw=payload["birthday"]
    if not isinstance(name,str) or any(unicodedata.category(c).startswith("C") or c in "<>" for c in name):
        raise InvalidOnboarding()
    name=" ".join(name.split())
    if not 1<=len(name)<=80 or not isinstance(raw,str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",raw):
        raise InvalidOnboarding()
    try:born=date.fromisoformat(raw)
    except ValueError:raise InvalidOnboarding() from None
    today=datetime.fromtimestamp(now,timezone.utc).date()
    age=today.year-born.year-((today.month,today.day)<(born.month,born.day))
    if not minimum_age<=age<=120:raise InvalidOnboarding()
    return name


class SignupProvisioning:
    def __init__(self,*,db,project,verifier,get_user,limit,minimum_age,clock=time.time,google_enabled=False,apple_enabled=False,phone_enabled=False,qr_enabled=False,extended_sessions=False):
        if (not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]",project) or not callable(verifier) or not callable(get_user)
            or type(limit) is not int or limit<1 or type(minimum_age) is not int or not 13<=minimum_age<=110):
            raise ValueError("Invalid signup configuration.")
        self.db,self.project,self.verify,self.get_user,self.limit,self.minimum_age,self.clock=db,project,verifier,get_user,limit,minimum_age,clock
        NativeFirebaseExchange.initialize(db)
        self.google_enabled = google_enabled is True
        self.apple_enabled = apple_enabled is True
        self.phone_enabled = phone_enabled is True
        self.qr_enabled = qr_enabled is True
        self.extended_sessions = extended_sessions is True
        # Set only by the separately reviewed managed-email pilot at startup.
        self.email_link_recorder = None
        self.email_browser_revoker = None
        self._verified_sessions = {}
        self._verified_sessions_lock = threading.Lock()
        if self.qr_enabled:
            from backend.qr_signin import QRSignIn
            QRSignIn.initialize(db)
        if self.phone_enabled:
            from backend.phone_identity import initialize_phone_storage
            initialize_phone_storage(db)
        with closing(storage.connect(db)) as cn,cn:
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_google_identity (
                project TEXT NOT NULL, uid TEXT NOT NULL, subject TEXT NOT NULL,
                PRIMARY KEY(project,uid), UNIQUE(project,subject),
                FOREIGN KEY(project,uid) REFERENCES oxygen_firebase_native_identity(project,uid) ON DELETE CASCADE)""")
            cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_apple_identity (
                project TEXT NOT NULL, uid TEXT NOT NULL, subject TEXT NOT NULL,
                PRIMARY KEY(project,uid), UNIQUE(project,subject),
                FOREIGN KEY(project,uid) REFERENCES oxygen_firebase_native_identity(project,uid) ON DELETE CASCADE)""")
            if self.extended_sessions:
                cn.execute("""CREATE TABLE IF NOT EXISTS oxygen_verified_workspace_session (
                    digest TEXT PRIMARY KEY REFERENCES sessions(digest) ON DELETE CASCADE,
                    project TEXT NOT NULL,
                    uid TEXT NOT NULL,
                    issued INTEGER NOT NULL,
                    qr_until INTEGER NOT NULL)""")

    @staticmethod
    def _verify_current_user(user, uid, email, issued):
        if (getattr(user,"uid",None)!=uid or getattr(user,"disabled",None) is not False
                or email is None or not isinstance(getattr(user,"email",None),str) or user.email.casefold()!=email.casefold()
                or getattr(user,"email_verified",None) is not True):
            raise FirebaseExchangeDenied()
        cutoff = getattr(user,"tokens_valid_after_timestamp",None)
        if type(cutoff) is not int or cutoff < 0:
            raise FirebaseExchangeUnavailable()
        # Match Firebase Admin's check_revoked comparison to its verified iat.
        if issued * 1000 < cutoff:
            raise FirebaseExchangeDenied()

    def _remember_status(self, key, now):
        with self._verified_sessions_lock:
            self._verified_sessions = {k:v for k,v in self._verified_sessions.items() if v>now}
            # Bounded and never stored in the browser or durable database.
            if len(self._verified_sessions)>=512:
                self._verified_sessions.clear()
            self._verified_sessions[key] = now + VERIFIED_STATUS_SECONDS

    def verify_workspace_session(self, session, owner, email):
        """Recheck a long session on top of the live native session registry.
        A failure to contact Firebase is not a logout or permission to continue."""
        if not self.extended_sessions:
            raise FirebaseExchangeDenied()
        now = int(self.clock())
        key = (session,owner,email)
        with self._verified_sessions_lock:
            if self._verified_sessions.get(key,0)>now:
                return
        try:
            with closing(storage.connect(self.db)) as cn:
                row = cn.execute("""SELECT v.uid,v.issued,a.email FROM oxygen_verified_workspace_session v
                    JOIN sessions s ON s.digest=v.digest
                    JOIN oxygen_firebase_native_identity i ON i.project=v.project AND i.uid=v.uid AND i.owner=s.owner
                    JOIN accounts a ON a.id=s.owner
                    WHERE v.digest=? AND v.project=? AND s.owner=? AND s.expires>?""",
                    (session,self.project,owner,now)).fetchone()
            if not row or row[2]!=email or type(row[1]) is not int or row[1]>now:
                raise FirebaseExchangeDenied()
            uid,issued,_ = row
            user = self.get_user(uid)
            self._verify_current_user(user,uid,email,issued)
            # Do not cache a check made after the registry session expired.
            with closing(storage.connect(self.db)) as cn:
                if not cn.execute("SELECT 1 FROM sessions WHERE digest=? AND owner=? AND expires>?",
                    (session,owner,int(self.clock()))).fetchone():
                    raise FirebaseExchangeDenied()
            self._remember_status(key,now)
        except (FirebaseExchangeDenied,FirebaseExchangeUnavailable):
            raise
        except Exception:
            raise FirebaseExchangeUnavailable() from None

    def exchange(self,*,id_token,prior_token="",onboarding=None,email_link=False,email_browser=""):
        if not isinstance(email_browser,str) or email_browser and self.email_browser_revoker is None:
            raise FirebaseExchangeDenied()
        if type(email_link) is not bool or email_link and (not self.extended_sessions or
                self.email_link_recorder is None or onboarding is not None):
            raise FirebaseExchangeDenied()
        if not isinstance(id_token,str) or not 1<=len(id_token)<=8192:raise FirebaseExchangeDenied()
        try:
            claims=self.verify(id_token);now=int(self.clock())
            if type(claims) is not dict:raise FirebaseExchangeDenied()
            uid,email,source=claims.get("sub"),claims.get("email"),claims.get("firebase")
            if (claims.get("aud")!=self.project or claims.get("iss")!="https://securetoken.google.com/"+self.project
                or not isinstance(uid,str) or not 1<=len(uid)<=128 or any(unicodedata.category(c).startswith("C") for c in uid)
                or claims.get("uid",uid)!=uid
                or type(source) is not dict or source.get("sign_in_provider") not in ({"password"} | ({"google.com"} if self.google_enabled else set()) | ({"apple.com"} if self.apple_enabled else set()) | ({"phone"} if self.phone_enabled else set())) or source.get("tenant") is not None
                or type(claims.get("auth_time")) is not int or not now-FRESHNESS<=claims["auth_time"]<=now
                or type(claims.get("exp")) is not int or claims["exp"]<=now):
                raise FirebaseExchangeDenied()
            user=self.get_user(uid)
            provider=source["sign_in_provider"]
            if email_link and (provider not in ("password","google.com") or now-claims["auth_time"]>120):
                raise FirebaseExchangeDenied()
            phone=None
            if provider=="phone":
                from backend.phone_identity import verified_phone
                phone=verified_phone(claims,user)
            elif (not isinstance(email,str) or not email.isascii() or len(email)>254
                  or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",email) or claims.get("email_verified") is not True
                  or user.uid!=uid or user.email!=email or user.email_verified is not True or user.disabled):
                raise FirebaseExchangeDenied()
            subject=None
            if provider in ("google.com","apple.com"):
                identities=source.get("identities")
                subjects=identities.get(provider) if isinstance(identities,dict) else None
                providers=getattr(user,"provider_data",None) or []
                matching=[p for p in providers if p.provider_id==provider]
                allowed_providers={"google.com","password"} if provider=="google.com" else {"apple.com"}
                provider_ids=[p.provider_id for p in providers]
                if (not isinstance(subjects,list) or len(subjects)!=1 or not isinstance(subjects[0],str)
                    or not 1<=len(subjects[0])<=256 or len(matching)!=1
                    or len(provider_ids)!=len(set(provider_ids)) or not set(provider_ids)<=allowed_providers
                    or matching[0].uid!=subjects[0] or matching[0].email!=email):
                    raise FirebaseExchangeDenied()
                subject=subjects[0]
            normalized=email.casefold() if phone is None else None
            with closing(storage.connect(self.db)) as db,db:
                db.execute("PRAGMA foreign_keys=ON")
                db.execute("BEGIN IMMEDIATE")
                row=db.execute("""SELECT a.id,a.email FROM oxygen_firebase_native_identity i
                    JOIN accounts a ON a.id=i.owner WHERE i.project=? AND i.uid=?""",(self.project,uid)).fetchone()
                google=db.execute("SELECT subject FROM oxygen_google_identity WHERE project=? AND uid=?",(self.project,uid)).fetchone()
                apple=db.execute("SELECT subject FROM oxygen_apple_identity WHERE project=? AND uid=?",(self.project,uid)).fetchone()
                bound_phone=db.execute("SELECT number FROM oxygen_phone_identity WHERE project=? AND uid=?",(self.project,uid)).fetchone() if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='oxygen_phone_identity'").fetchone() else None
                if row:
                    if (bound_phone is not None and (phone is None or bound_phone[0]!=phone or row[1] is not None)
                        or bound_phone is None and phone is not None):
                        raise FirebaseExchangeDenied()
                    if (google is not None and apple is not None
                        or apple is not None and (provider!="apple.com" or apple[0]!=subject)
                        or apple is None and provider=="apple.com"):
                        raise FirebaseExchangeDenied()
                    if phone is None and (row[1] is None or row[1].casefold()!=normalized):raise FirebaseExchangeDenied()
                    if google is not None:
                        if provider=="google.com":
                            if google[0]!=subject:raise FirebaseExchangeDenied()
                        elif provider=="password":
                            # Require the same registered Google subject and a real linked password provider.
                            linked=getattr(user,"provider_data",None) or []
                            gids=[p for p in linked if p.provider_id=="google.com"]
                            passwords=[p for p in linked if p.provider_id=="password"]
                            if (len(linked)!=2 or len(gids)!=1 or len(passwords)!=1
                                or gids[0].uid!=google[0] or gids[0].email!=email
                                or getattr(passwords[0],"email",None)!=email):
                                raise FirebaseExchangeDenied()
                        else:raise FirebaseExchangeDenied()
                    elif provider=="google.com":
                        # This row was found by a verified project+UID, never by email.
                        # Require the Firebase account to explicitly contain the linked password provider.
                        linked=getattr(user,"provider_data",None) or []
                        passwords=[p for p in linked if p.provider_id=="password"]
                        if (len(passwords)!=1 or getattr(passwords[0],"email",None)!=email
                            or db.execute("SELECT 1 FROM oxygen_google_identity WHERE project=? AND subject=?",(self.project,subject)).fetchone()):
                            raise FirebaseExchangeDenied()
                        db.execute("INSERT INTO oxygen_google_identity VALUES(?,?,?)",(self.project,uid,subject))
                    owner=row[0]
                else:
                    # A link reauthentication must already own an exact
                    # Firebase mapping. It cannot create an account.
                    if email_link:raise FirebaseExchangeDenied()
                    # Never bind a new provider UID to an existing native email.
                    if normalized is not None and any(old.casefold()==normalized for old, in db.execute("SELECT email FROM accounts WHERE email IS NOT NULL")):
                        raise FirebaseExchangeDenied()
                    if db.execute("SELECT count(*) FROM accounts").fetchone()[0]>=self.limit:
                        raise FirebaseExchangeDenied()
                    table = "oxygen_apple_identity" if provider=="apple.com" else "oxygen_google_identity"
                    if subject is not None and db.execute(f"SELECT 1 FROM {table} WHERE project=? AND subject=?",(self.project,subject)).fetchone():
                        raise FirebaseExchangeDenied()
                    if phone is not None and db.execute("SELECT 1 FROM oxygen_phone_identity WHERE project=? AND number=?",(self.project,phone)).fetchone():raise FirebaseExchangeDenied()
                    if onboarding is None:raise NeedsOnboarding()
                    name=profile(onboarding,now,self.minimum_age)
                    owner=secrets.token_hex(16)
                    # Same established marker: empty salt disables legacy native password login.
                    db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",(owner,normalized,name,b"",secrets.token_bytes(64),now))
                    storage.reserve_workspace(db,owner)
                    db.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",(self.project,uid,owner))
                    if subject is not None:
                        db.execute(f"INSERT INTO {table} VALUES(?,?,?)",(self.project,uid,subject))
                    if phone is not None:
                        db.execute("INSERT INTO oxygen_phone_identity VALUES(?,?,?)",(self.project,uid,phone))
                token=secrets.token_urlsafe(32);age=min(TTL,claims["exp"]-now)
                if self.extended_sessions:
                    issued = claims.get("iat")
                    if type(issued) is not int or not claims["auth_time"]<=issued<=now:
                        raise FirebaseExchangeDenied()
                    self._verify_current_user(user,uid,email,issued)
                    token = VERIFIED_SESSION_PREFIX + token
                    age=min(VERIFIED_SESSION_TTL,claims["exp"]-now)
                if isinstance(prior_token,str) and 1<=len(prior_token)<=128:
                    db.execute("DELETE FROM sessions WHERE digest=?",(digest(prior_token),))
                db.execute("INSERT INTO sessions VALUES(?,?,?)",(digest(token),owner,now+age))
                if self.extended_sessions:
                    # Keep the previous QR approval window; a longer direct
                    # workspace session must never silently widen it.
                    db.execute("DELETE FROM oxygen_verified_workspace_session WHERE digest NOT IN (SELECT digest FROM sessions WHERE expires>?)",(now,))
                    db.execute("INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)",
                               (digest(token),self.project,uid,issued,now+min(TTL,age)))
                if email_browser:
                    self.email_browser_revoker(db,email_browser)
                if email_link:
                    self.email_link_recorder(db,digest(token),owner,uid,issued,claims["auth_time"])
                if self.qr_enabled:
                    db.execute("DELETE FROM oxygen_qr_direct_session WHERE digest NOT IN (SELECT digest FROM sessions WHERE expires>?)",(now,))
                    db.execute("INSERT INTO oxygen_qr_direct_session VALUES(?,?,?,?)",(digest(token),self.project,uid,provider))
            if self.extended_sessions:
                self._remember_status((digest(token),owner,normalized),now)
            return f"bot_session={token}; Max-Age={age}; HttpOnly; SameSite=Lax; Path=/; Secure"
        except (NeedsOnboarding,InvalidOnboarding,FirebaseExchangeDenied,FirebaseExchangeUnavailable):raise
        except Exception:raise FirebaseExchangeUnavailable() from None
