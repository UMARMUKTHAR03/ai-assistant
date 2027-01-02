"""Account and session registry. User workspace filenames use only server-generated IDs."""
from collections import OrderedDict, deque
from contextlib import closing
from hashlib import scrypt, sha256
from http.cookies import SimpleCookie, CookieError
import json
import os
import re
import secrets
import sqlite3
from backend import storage
from backend.local_images import loopback_origin
import threading
from backend.providers import local_text_byok_enabled, SessionConnections, TEXT_PILOTS, text_pilot_name, text_pilot_only
import time
from urllib.parse import urlsplit

TTL = 7 * 86400
# Rate-limit histories live for one minute. Bound the number of keys even when
# many distinct peers reach the same process. Never evict a live history to
# admit a new key: full capacity denies the new key until expiry.
MAX_RATE_LIMIT_KEYS = 4096


def workspace_upload_limit_bytes():
    """Expose the actual durable/local signed-in attachment and Space cap."""
    from backend.attachments import MAX_UPLOAD_BYTES
    return storage.REMOTE_BLOB_MAX if storage.remote_enabled() else MAX_UPLOAD_BYTES


def digest(token):
    return sha256(token.encode()).hexdigest()


def workspace_context(token):
    # A non-credential correlation tag, distinct from the stored session digest.
    # It guards a workspace document against cookie changes in another tab.
    return digest("oxygen-workspace-context-v1:" + digest(token))


def hash_password(password, salt):
    return scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 << 20)


class Accounts:
    def __init__(self, folder, factory):
        self.folder = folder
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = folder / "accounts.sqlite3"
        self.factory = factory
        self.workspaces = {}
        self.providers = SessionConnections()
        self.lock = threading.Lock()
        self.buckets = OrderedDict()
        self.limit = int(os.getenv("BOT_ACCOUNT_LIMIT", "50"))
        if storage.capacity() is not None:self.limit=min(self.limit,storage.capacity())
        self.origin = os.getenv("BOT_ORIGIN", "").rstrip("/")
        with closing(storage.connect(self.db)) as db, db:
            db.executescript("""
                PRAGMA foreign_keys=ON;
                CREATE TABLE IF NOT EXISTS accounts(
                    id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL,
                    salt BLOB NOT NULL, password_hash BLOB NOT NULL, created INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(
                    digest TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                    expires INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS owner_sessions ON sessions(owner,expires);
            """)
            storage.initialize_registry(db)

    def resume(self):
        with closing(storage.connect(self.db)) as db:
            for uid, in db.execute("SELECT id FROM accounts"):
                self.workspace(uid)

    def workspace(self, uid):
        with self.lock:
            if uid not in self.workspaces:
                if storage.recovery_connection_active():
                    raise storage.StorageUnavailable("Saved task workspace unavailable.")
                self.workspaces[uid] = self.factory(self.folder / f"{uid}.sqlite3")
            return self.workspaces[uid]

    def workspaces_snapshot(self):
        with self.lock:
            return tuple(self.workspaces.items())

    def owner_current(self, owner, *, strict=False):
        try:
            with closing(storage.connect(self.db)) as db:
                return bool(db.execute("SELECT 1 FROM accounts WHERE id=?",(owner,)).fetchone())
        except sqlite3.Error:
            if strict:
                raise
            return False

    def allow(self, key, limit):
        with self.lock:
            # Read the monotonic clock while holding the lock. OrderedDict is
            # maintained by last *accepted* event; denials never extend a
            # history. Remove only histories whose newest event is expired.
            now = time.monotonic()
            cutoff = now - 60
            while self.buckets:
                oldest, oldest_events = next(iter(self.buckets.items()))
                if oldest_events[-1] >= cutoff:
                    break
                del self.buckets[oldest]
            if limit <= 0:
                return False
            events = self.buckets.get(key)
            if events is None:
                if len(self.buckets) >= MAX_RATE_LIMIT_KEYS:
                    return False
                events = self.buckets[key] = deque()
            while events and events[0] < cutoff:
                events.popleft()
            if len(events) >= limit:
                return False
            events.append(now)
            self.buckets.move_to_end(key)
            return True

    def session_current(self, session, owner, project=None, email=None):
        # Do not confuse a still-present provider connection with an active
        # account login. A vanished/expired row or registry failure is denial.
        try:
            with closing(storage.connect(self.db)) as db:
                if project is not None:
                    # The Firebase validation cache is not an authorization
                    # substitute. Require its exact current durable digest,
                    # project and native uid mapping at every forced check.
                    now=time.time()
                    row=db.execute("""SELECT a.email FROM accounts a JOIN sessions s ON s.owner=a.id
                        JOIN oxygen_verified_workspace_session v ON v.digest=s.digest
                        JOIN oxygen_firebase_native_identity i ON i.project=v.project AND i.uid=v.uid AND i.owner=a.id
                        WHERE s.digest=? AND a.id=? AND s.expires>? AND v.project=? AND length(a.salt)=0
                        AND typeof(v.issued)='integer' AND v.issued>0 AND v.issued<=?""",
                        (session,owner,now,project,now)).fetchone()
                    return bool(row and isinstance(row[0],str) and isinstance(email,str) and row[0].isascii()
                                and len(row[0])<=254 and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",row[0])
                                and row[0].casefold()==email.casefold())
                return bool(db.execute("SELECT 1 FROM sessions WHERE digest=? AND owner=? AND expires>?",
                                       (session,owner,time.time())).fetchone())
        except Exception:
            return False

    def oauth_session_current(self, session, owner, project, email):
        # Older OAuth native logins need the same session/native-registry
        # boundary as initial OAuth authorization. Do not grant by email alone.
        if not isinstance(project,str) or not project or not isinstance(email,str):return False
        try:
            with closing(storage.connect(self.db)) as db:
                if (db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='oxygen_auth0_email_session'").fetchone()
                    and db.execute("SELECT 1 FROM oxygen_auth0_email_session WHERE digest=?",(session,)).fetchone()):
                    return False
                row=db.execute("""SELECT a.email FROM accounts a JOIN sessions s ON s.owner=a.id
                    JOIN oxygen_firebase_native_identity i ON i.owner=a.id AND i.project=?
                    WHERE s.digest=? AND a.id=? AND s.expires>? AND length(a.salt)=0""",
                    (project,session,owner,time.time())).fetchone()
                return bool(row and isinstance(row[0],str) and row[0].casefold()==email.casefold())
        except Exception:return False

    def revoke_session_connections(self, server, session, others_for=None):
        """Invalidate in-flight provider exchanges and installed local keys together."""
        local_tools=getattr(server,"local_tod_tools",None)
        if local_tools:local_tools.revoke(session,others_for=others_for)
        general=getattr(server,"general_free_text",None)
        if general:general.revoke(session,others_for=others_for)
        tod=getattr(server,"shared_tod_call",None)
        if tod:tod.revoke(session,others_for=others_for)
        oauth=getattr(server,"hosted_oauth",None)
        if oauth:
            with oauth.store.lock:
                oauth.store.revoke(session,others_for=others_for)
                self.providers.revoke(session,others_for=others_for)
        else:
            self.providers.revoke(session,others_for=others_for)

    def handle(self, h):
        path = urlsplit(h.path).path
        if path == "/api/health":
            h._json(200, {"status": "ok"})
            return False
        # In a configured deployment, only its own authority is valid.
        # Reject ambiguous singleton security headers before reading a cookie
        # or body. Ordinary navigations can omit Origin; POST cannot.
        hosts = h.headers.get_all("Host", [])
        origins = h.headers.get_all("Origin", [])
        fetch_sites = h.headers.get_all("Sec-Fetch-Site", [])
        host = hosts[0] if len(hosts) == 1 else ""
        allowed = [self.origin] if self.origin else ["https://" + host, "http://" + host]
        expected_host = urlsplit(self.origin).netloc if self.origin else host
        if (not host or host != expected_host or len(origins) > 1 or len(fetch_sites) > 1
                or origins and origins[0] not in allowed
                or h.command == "POST" and (len(origins) != 1 or fetch_sites == ["cross-site"])):
            h.close_connection = True
            h._json(403, {"error": "Open the assistant from its own site."})
            return False
        if path in ("/login.css", "/login.js", "/favicon.ico", "/manifest.webmanifest", "/sw.js",
                    "/icon-180.png", "/icon-192.png", "/icon-512.png"):
            return True
        jar = SimpleCookie()
        try:
            jar.load(h.headers.get("Cookie", ""))
        except CookieError:
            jar.clear()
        token = jar["bot_session"].value if "bot_session" in jar else ""
        unified = getattr(h.server, "oxygen_unified", None)
        def sign_in_required():
            # The client distinguishes account-session failures from unrelated
            # provider errors. It never tries to silently renew credentials.
            h.workspace_sign_in = "/auth/firebase/login" if unified else "/"
            # OAuth top-level returns need a safe recovery page if the
            # external navigation omitted the session cookie. API 401s still
            # lock a stale workspace, and a different login cannot claim state.
            if unified and context is None and path == "/provider-auth/openrouter/callback":
                from backend.hosted_oauth import callback_session_required
                if callback_session_required(h):
                    return False
            if h.command == "POST":
                h.close_connection = True
            h._json(401, {"error": "Sign in to continue."})
            return False

        context = h.headers.get_all("X-Oxygen-Workspace-Context")
        if context is not None and (not token or len(context) != 1 or
                context[0] != workspace_context(token)):
            return sign_in_required()
        # The existing origin/context checks above remain authoritative. No
        # session cookie can be denied without touching even an unavailable
        # durable registry; no recovery readiness or account data disclosed.
        if storage.recovery_connection_active() and not token:
            return sign_in_required()
        if unified and path in ("/auth/register", "/auth/login") and h.command == "POST":
            h.close_connection = True
            h._json(410, {"error": "Use ChatTPG sign-in or sign-up from the start page."})
            return False
        with closing(storage.connect(self.db)) as db, db:
            if path in ("/auth/register","/auth/login","/auth/logout") and h.command == "POST":
                self.authenticate(h, db, token, path)
                return False
            account = db.execute("""SELECT id,name,email,CASE WHEN length(salt)>0 THEN 1 ELSE 0 END FROM sessions JOIN accounts ON owner=id
                                    WHERE digest=? AND expires>?""", (digest(token), time.time())).fetchone()
        if not account:
            if path == "/" and h.command in ("GET", "HEAD"):
                if unified:
                    h.send_response(303)
                    from backend.guest_static import PREFIX
                    h.send_header("Location", PREFIX)
                    h.send_header("Cache-Control", "no-store")
                    h.send_header("Content-Length", "0")
                    h.end_headers()
                    return False
                from pathlib import Path
                page = (Path(__file__).resolve().parents[1] / "web/login.html").read_bytes()
                if os.getenv("BOT_EPHEMERAL") == "1" and not storage.production_ready():
                    page = page.replace(b"Your own workspace for chats, files, and Dot.",
                        b"Free server. Accounts, files and chats may disappear after sleep or restart. Use a unique password and avoid sensitive data.")
                h._send(200, page, "text/html; charset=utf-8")
            else:
                return sign_in_required()
            return False
        uid, name, email, legacy_password = account
        # Private account JavaScript and APIs are not cross-origin resources.
        # Keep top-level workspace and provider-return navigations usable, and
        # keep the missing Fetch Metadata case for supported native clients.
        if h.command in ("GET", "HEAD") and fetch_sites and fetch_sites not in (["same-origin"], ["none"]) and (
                path == "/account.js" or path.startswith("/api/")):
            h._json(403, {"error": "Open the assistant from its own site."})
            return False
        h.private_workspace_response = True
        # Extended verified Firebase sessions have a distinct token format.
        # Always check their current provider status, in addition to the
        # unexpired server session and matching workspace-context gate above.
        # A provider outage returns 503, never falsely tells the user to log in.
        from backend.signup_provisioning import VERIFIED_SESSION_PREFIX
        h.extended_native_session=token.startswith(VERIFIED_SESSION_PREFIX)
        if h.extended_native_session:
            from backend.firebase_native import FirebaseExchangeDenied, FirebaseExchangeUnavailable
            validator = getattr(unified, "signup_exchange", None)
            try:
                if legacy_password or not getattr(validator,"extended_sessions",False):
                    raise FirebaseExchangeDenied()
                validator.verify_workspace_session(digest(token),uid,email)
            except FirebaseExchangeDenied:
                try:
                    with closing(storage.connect(self.db)) as db, db:
                        db.execute("DELETE FROM sessions WHERE digest=?",(digest(token),))
                except sqlite3.Error:
                    pass
                self.revoke_session_connections(h.server,digest(token))
                return sign_in_required()
            except FirebaseExchangeUnavailable:
                h._json(503, {"error":"Account access is temporarily unavailable. Try again shortly."})
                return False
        # Auth0 is an additional explicitly bound sign-in method, never
        # a legacy password or Firebase-issued workspace session. Keep the
        # existing provider/QR/security gates distinct.
        h.auth0_email_session=token.startswith("a0.")
        if h.auth0_email_session:
            from backend.auth0_email import EmailLoginDenied,EmailLoginUnavailable
            manager=getattr(unified,"auth0_email",None)
            try:
                if legacy_password or manager is None:raise EmailLoginDenied()
                manager.pilot.verify_session(digest(token),uid,email)
            except EmailLoginDenied:
                try:
                    with closing(storage.connect(self.db)) as db,db:
                        db.execute("DELETE FROM sessions WHERE digest=?",(digest(token),))
                except sqlite3.Error:pass
                self.revoke_session_connections(h.server,digest(token))
                return sign_in_required()
            except EmailLoginUnavailable:
                h._json(503,{"error":"Account access is temporarily unavailable. Try again shortly."})
                return False
            if path.startswith("/provider-auth/") or (h.command=="POST" and path in (
                "/auth/password","/auth/logout-others","/api/provider","/api/provider/audio")):
                h.close_connection=True
                h._json(403,{"error":"Use your original sign-in method to manage this connection or account security."})
                return False
        from backend.local_tod_tools import ROUTES as private_calculator_routes
        if path in ("/api/local-tool-preview", "/api/local-tool-preview-scope") or path in private_calculator_routes:
            if h.command != "POST" or h.path != path:
                h.close_connection = True
                h._json(404, {"error": "Not found."})
                return False
            # All existing cookie, origin, verified/native and Auth0 checks
            # above remain mandatory. This read-only lane needs no provider
            # selection, connection lookup/revocation, or new workspace.
            if (context is None or len(context) != 1 or len(h.headers.get_all("Cookie", [])) != 1
                    or fetch_sites not in ([], ["same-origin"])
                    or any(h.headers.get_all(name) for name in (
                        "X-Oxygen-Provider", "X-Oxygen-Audio-STT", "X-Oxygen-Audio-TTS"))):
                h.close_connection = True
                h._json(403, {"error": "Open the signed-in workspace to use a private read-only preview."})
                return False
            if not self.allow(uid, 100):
                h.close_connection = True
                h._json(429, {"error": "Too many requests. Try again in a minute."})
                return False
            with self.lock:
                workspace = self.workspaces.get(uid)
            if workspace is None:
                h.close_connection = True
                h._json(409, {"error": "Open an active saved ordinary chat before using a read-only preview."})
                return False
            h.session_id, h.owner, h.chat = digest(token), uid, workspace
            return True
        oauth = getattr(h.server, "hosted_oauth", None)
        # The provider test cohort is limited to verified email principals
        # already provisioned in the current unified Firebase registry.
        # Legacy local-password and phone-only accounts do not qualify.
        h.oauth_email = None
        if (oauth and unified and not legacy_password and not h.auth0_email_session and isinstance(email,str)
                and any(oauth.authorized(provider,email) for provider in ("drive","openrouter"))):
            identity = getattr(unified,"signup_exchange",None) or getattr(unified,"exchange",None)
            project = getattr(identity,"project",None)
            if project:
                try:
                    with closing(storage.connect(self.db)) as db:
                        bound = db.execute("SELECT 1 FROM oxygen_firebase_native_identity WHERE owner=? AND project=?",(uid,project)).fetchone()
                    if bound: h.oauth_email = email
                except Exception:
                    pass # registry unavailable means feature OFF, not an email-only grant
        pilot = getattr(h.server,"hosted_personal_api",None)
        h.hosted_personal_keys = False
        if (pilot and unified and not legacy_password and token.startswith(VERIFIED_SESSION_PREFIX)
                and pilot.authorized(h,unified,email)
                and not (oauth and oauth.authorized("openrouter",email))):
            project = getattr(getattr(unified,"signup_exchange",None),"project",None)
            if project:
                try:
                    with closing(storage.connect(self.db)) as db:
                        h.hosted_personal_keys = bool(db.execute(
                            "SELECT 1 FROM oxygen_firebase_native_identity WHERE owner=? AND project=?",(uid,project)).fetchone())
                except sqlite3.Error:
                    pass
        h.hosted_deepseek = bool(h.hosted_personal_keys and getattr(pilot,"deepseek",False))
        h.hosted_anthropic = bool(h.hosted_personal_keys and getattr(pilot,"anthropic",False))
        h.hosted_groq = bool(h.hosted_personal_keys and getattr(pilot,"groq",False))
        verified_text=getattr(h.server,"hosted_verified_text_api",None)
        validator=getattr(unified,"signup_exchange",None)
        h.hosted_verified_text_byok=False
        h.hosted_verified_text_email=None
        if (verified_text and unified and not legacy_password and token.startswith(VERIFIED_SESSION_PREFIX)
                and len(h.headers.get_all("Cookie",[]))==1 and getattr(validator,"extended_sessions",False) is True
                and verified_text.authorized(h,unified)):
            project=getattr(validator,"project",None)
            if project and self.session_current(digest(token),uid,project,email):
                h.hosted_verified_text_byok=True
                h.hosted_verified_text_email=email
        # Separately reviewed public-personal features are attached to the
        # exact current durable verified-login gate, not the owner allowlist.
        h.hosted_public_personal_byok=bool(h.hosted_verified_text_byok and getattr(verified_text,"public_personal",False) is True)
        # A direct typed manual-key option for the exact native owner pilot,
        # including OAuth-eligible accounts. An active OAuth connection must
        # be explicitly disconnected; never replace it implicitly.
        h.hosted_owner_router_key=False
        h.hosted_owner_router_email=None
        if (pilot and unified and not legacy_password and token.startswith(VERIFIED_SESSION_PREFIX)
                and len(h.headers.get_all("Cookie",[]))==1 and getattr(validator,"extended_sessions",False) is True
                and storage.production_ready() and pilot.authorized(h,unified,email)):
            project=getattr(validator,"project",None)
            if project and self.session_current(digest(token),uid,project,email):
                h.hosted_owner_router_key=True
                h.hosted_owner_router_email=email
        h.local_text_byok = not h.auth0_email_session and local_text_byok_enabled(h.server)
        from backend import personal_audio
        h.audio_enabled = personal_audio.enabled(h,unified,h.hosted_verified_text_byok or h.hosted_personal_keys or (h.hosted_owner_router_key and
                                                  getattr(self.providers.get(digest(token),uid),"provider",None)!="openrouter"),
                                                  getattr(h.server,"local_personal_keys",False) is True)
        h.audio_verified_email = email if h.audio_enabled and unified else None
        allowed_text={"deepseek":h.hosted_deepseek or h.local_text_byok or h.hosted_verified_text_byok or h.hosted_owner_router_key,
                      "anthropic":h.hosted_anthropic or h.local_text_byok or h.hosted_verified_text_byok or h.hosted_owner_router_key,
                      "groq":h.hosted_groq or h.local_text_byok or h.hosted_verified_text_byok or h.hosted_owner_router_key,
                      "openai-typed":h.hosted_verified_text_byok or h.hosted_owner_router_key or h.local_text_byok,
                      "gemini-typed":h.hosted_verified_text_byok or h.hosted_owner_router_key or h.local_text_byok,
                      "openrouter-free-key":h.local_text_byok or h.hosted_verified_text_byok or h.hosted_owner_router_key,
                      "agentrouter":h.local_text_byok or h.hosted_owner_router_key or h.hosted_public_personal_byok}
        if path in ("/auth/password", "/auth/logout-others") and h.command == "POST":
            if not self.allow("security:" + uid, 6):
                return h._json(429, {"error": "Try again in a minute."})
            with closing(storage.connect(self.db)) as db, db:
                if path == "/auth/password":
                    try:
                        fields = h._read_json_body(4096)
                        current, new = fields["current"], fields["new"]
                        if not all(isinstance(v, str) and 10 <= len(v) <= 256 for v in (current,new)) or current == new:
                            raise ValueError
                        salt, expected = db.execute("SELECT salt,password_hash FROM accounts WHERE id=?", (uid,)).fetchone()
                        if not salt or not secrets.compare_digest(hash_password(current, salt), expected):
                            return h._json(403, {"error": "Current password is incorrect."})
                        fresh = secrets.token_bytes(16)
                        changed = db.execute("UPDATE accounts SET salt=?,password_hash=? WHERE id=? AND password_hash=?",
                                             (fresh,hash_password(new,fresh),uid,expected))
                        if not changed.rowcount:
                            return h._json(409, {"error": "Account changed. Sign in again."})
                    except (KeyError, ValueError, RecursionError):
                        return h._json(400, {"error": "Use a different password of 10–256 characters."})
                pilot=getattr(h.server,"local_tod_tools",None)
                if pilot:
                    with pilot.provider_change(uid):
                        db.execute("DELETE FROM sessions WHERE owner=? AND digest<>?", (uid,digest(token)))
                        db.commit()
                else:db.execute("DELETE FROM sessions WHERE owner=? AND digest<>?", (uid,digest(token)))
            self.revoke_session_connections(h.server,digest(token),others_for=uid)
            h._json(200, {"ok":True})
            return False
        if path == "/account.js":
            body = "window.account=" + json.dumps(dict(name=name, email=email, passwordManagement="local" if legacy_password and not unified else "sign-in-provider", referenceCatalog=bool(unified), driveOAuth=bool(oauth and oauth.authorized("drive",h.oauth_email)), openRouterOAuth=bool(oauth and oauth.authorized("openrouter",h.oauth_email)), hostedPersonalAPI=h.hosted_personal_keys, hostedDeepSeekAPI=h.hosted_deepseek, hostedAnthropicAPI=h.hosted_anthropic, hostedGroqAPI=h.hosted_groq, localTextBYOK=h.local_text_byok, hostedVerifiedTextBYOK=h.hosted_verified_text_byok, hostedPublicPersonalBYOK=h.hosted_public_personal_byok, publicGeminiContext=bool(h.hosted_public_personal_byok and os.getenv("CHATTPG_PUBLIC_GEMINI_CONTEXT_REVIEWED")=="1"), publicTypedContext=bool(h.hosted_public_personal_byok and os.getenv("CHATTPG_PUBLIC_TYPED_CONTEXT_REVIEWED")=="1"), publicLocalImageTools=bool(h.hosted_public_personal_byok and os.getenv("CHATTPG_PUBLIC_LOCAL_IMAGE_TOOLS_REVIEWED")=="1"), publicLocalTableTools=bool(h.hosted_public_personal_byok and os.getenv("CHATTPG_PUBLIC_LOCAL_TABLE_TOOLS_REVIEWED")=="1"), hostedOwnerRouterKey=h.hosted_owner_router_key, personalAudioBYOK=h.audio_enabled, sessionContext=workspace_context(token), workspaceUploadMaxBytes=workspace_upload_limit_bytes(), **({"storageKey":"phone-"+uid,"signInMethod":"phone"} if email is None else {"signInMethod":"email-code"} if h.auth0_email_session else {}))) + ";"
            h._send(200, body.encode(), "text/javascript; charset=utf-8")
            return False
        if path == "/api/session" and h.command == "GET":
            h._json(200, {"ok": True})
            return False
        if h.command == "POST" and not self.allow(uid, 100):
            h._json(429, {"error": "Too many requests. Try again in a minute."})
            return False
        h.session_id, h.owner = digest(token), uid
        connection = None if h.auth0_email_session else self.providers.get(h.session_id, uid)
        # Avoid retaining a now-ineligible extended-only key in a still
        # valid login. A stale client revision will still be rejected.
        if connection and connection.provider=="agentrouter" and not allowed_text["agentrouter"]:
            self.providers.revoke(h.session_id)
            connection=None
        h.personal = connection if (connection and (
            (connection.provider == "openrouter" and oauth and oauth.authorized("openrouter",h.oauth_email)) or
            (connection.provider in TEXT_PILOTS and allowed_text[connection.provider]) or
            (connection.provider not in TEXT_PILOTS and connection.provider!="openrouter" and (getattr(h.server,"local_personal_keys",False) is True or h.hosted_personal_keys)))) else None
        if path in ("/api/skydive", "/api/chat", "/api/tts", "/api/transcribe", "/api/transcribe/preview") and h.command == "POST":
            if h.personal and ((h.hosted_personal_keys and (context is None or h.headers.get_all("Origin") != [pilot.origin]
                        or h.headers.get_all("Sec-Fetch-Site") not in (None,["same-origin"]))) or
                    (h.local_text_byok and (context is None or not loopback_origin(origins[0]) or fetch_sites not in ([],["same-origin"]))) or
                    (h.hosted_owner_router_key and h.personal.provider in TEXT_PILOTS and
                        (context is None or origins!=[pilot.origin] or fetch_sites not in ([],["same-origin"]))) or
                    (h.hosted_verified_text_byok and h.personal.provider in TEXT_PILOTS and
                        (context is None or origins!=[verified_text.origin] or fetch_sites not in ([],["same-origin"])))):
                h.close_connection = True
                h._json(403, {"error":"Open the assistant from its own site."})
                return False
            if h.headers.get("X-Oxygen-Provider", "") != (h.personal.revision if h.personal else ""):
                h._json(409, {"error": "API connection changed or expired. Refresh before sending."})
                return False
        if h.personal and h.personal.provider in TEXT_PILOTS and h.command=="POST":
            if path in ("/api/chat","/api/skydive","/api/tts","/api/transcribe","/api/transcribe/preview") and h.headers.get_all("X-Oxygen-Provider") != [h.personal.revision]:
                h.close_connection=True
                h._json(409,{"error":"API connection changed or expired. Refresh before sending."})
                return False
            if h.personal.provider=="agentrouter" and path in ("/api/skydive","/api/tts","/api/transcribe","/api/transcribe/preview"):
                h.close_connection=True
                h._json(403,{"error":text_pilot_only(h.personal.provider)})
                return False
            # Independent explicit audio slot does not grant voice-chat access to a typed provider.
            own_audio = (path=="/api/tts" and personal_audio.get(h,"tts") or
                         path in ("/api/transcribe","/api/transcribe/preview") and personal_audio.get(h,"stt"))
            if path in ("/api/skydive","/api/tts","/api/transcribe","/api/transcribe/preview") and not own_audio:
                h.close_connection=True
                h._json(400,{"error":text_pilot_name(h.personal.provider)+" pilot supports typed text only. Disconnect for voice or Sky Dive."})
                return False
            if path=="/api/chat" and not self.allow("typed-pilot:"+uid,6):
                h.close_connection=True
                h._json(429,{"error":"Personal text pilot request limit reached. Retry in a minute."})
                return False
        h.chat = self.workspace(uid)
        return True

    def authenticate(self, h, db, token, path):
        secure = "; Secure" if h.headers["Origin"].startswith("https://") else ""
        flags = "; HttpOnly; SameSite=Lax; Path=/" + secure
        if path == "/auth/logout":
            pilot=getattr(h.server,"local_tod_tools",None)
            if pilot:
                with pilot.session_revocation(digest(token)):
                    db.execute("DELETE FROM sessions WHERE digest=?", (digest(token),))
                    db.commit()
            else:
                db.execute("DELETE FROM sessions WHERE digest=?", (digest(token),))
                db.commit()
            self.revoke_session_connections(h.server,digest(token))
            h.session_cookie = "bot_session=; Max-Age=0" + flags
            h._json(200, {"ok": True})
            return
        if path not in ("/auth/register", "/auth/login"):
            return h._json(404, {"error": "Unknown action."})
        if not self.allow("login:" + h.client_address[0], 24):
            return h._json(429, {"error": "Try again in one minute."})
        try:
            size = int(h.headers.get("Content-Length", 0))
            if not 0 < size <= 4096 or h.headers.get_content_type() != "application/json":
                raise ValueError
            data = json.loads(h.rfile.read(size))
            email = data["email"].strip().casefold()
            password = data["password"]
            name = " ".join(data.get("name", "").split())
            if (len(email) > 254 or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", email)
                    or not isinstance(password, str) or not 10 <= len(password) <= 256
                    or path == "/auth/register" and (not 1 <= len(name) <= 50 or re.search(r"[<>]", name))):
                raise ValueError
            (email + password + name).encode()
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
            return h._json(400, {"error": "Check your name, email and password (10–256 characters)."})
        now = int(time.time())
        if path == "/auth/register":
            uid = secrets.token_hex(16)
            salt = secrets.token_bytes(16)
            hashed = hash_password(password, salt)
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] >= self.limit:
                return h._json(503, {"error": "Registration capacity reached."})
            try:
                db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)", (uid, email, name, salt, hashed, now))
                storage.reserve_workspace(db,uid)
            except sqlite3.IntegrityError:
                return h._json(409, {"error": "This email is already registered. Try signing in."})
        else:
            row = db.execute("SELECT id,salt,password_hash FROM accounts WHERE email=?", (email,)).fetchone()
            candidate = hash_password(password, row[1] if row and row[1] else bytes(16))
            if not row or not row[1] or not secrets.compare_digest(candidate, row[2]):
                return h._json(401, {"error": "Incorrect email or password."})
            uid = row[0]
        self.revoke_session_connections(h.server,digest(token))
        new_token = secrets.token_urlsafe(32)
        pilot=getattr(h.server,"local_tod_tools",None)
        if pilot:
            with pilot.session_revocation(digest(token)):
                db.execute("DELETE FROM sessions WHERE expires<=? OR digest=?", (now, digest(token)))
                db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(new_token), uid, now + TTL))
                db.commit()
        else:
            db.execute("DELETE FROM sessions WHERE expires<=? OR digest=?", (now, digest(token)))
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(new_token), uid, now + TTL))
            db.commit()
        h.session_cookie = f"bot_session={new_token}; Max-Age={TTL}" + flags
        h._json(200, {"ok": True})
