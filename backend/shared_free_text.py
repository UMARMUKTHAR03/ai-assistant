"""Default-off authenticated experiment using the existing shared guest text budget.

No keys, attachments, stored context, tools, audio, paid fallback or public UI.
Operator attestation is not a technical guarantee of a free provider allocation.
"""
from contextlib import closing
from http.cookies import SimpleCookie
import json
import re
import sqlite3
from threading import BoundedSemaphore, Event, Lock
from time import monotonic, time
from urllib.parse import urlsplit
from backend import storage
from backend.accounts import digest, workspace_context
from backend.hosted_oauth import test_email_allowlist
from backend.signup_provisioning import VERIFIED_SESSION_PREFIX
from backend.shared_free_budget import DisabledSharedBudget, DurableTextBudget

SHARED_SYSTEM = ("You are ChatTPG's independent shared text assistant, not ChatGPT or an OpenAI service. "
    "Answer briefly and accurately in the user's language. You receive only the submitted message, "
    "not account data, memory, earlier chats or files. If details are missing, ask the user. "
    "This turn cannot invoke tools, search the web or perform actions; do not claim otherwise.")


class SharedFreeText:
    def __init__(self, origin, emails, guest_api, budget):
        from groq_adapter import GroqAdapter
        url = urlsplit(origin)
        if (url.scheme != "https" or not url.hostname or url.username or url.password
                or url.path or url.query or url.fragment or not emails
                or guest_api.origin != origin or type(guest_api.state.provider) is not GroqAdapter):
            raise ValueError("Unavailable shared text configuration.")
        self.origin, self.host, self.api = origin, url.netloc, guest_api
        self.owner_budgets = {email: BoundedSemaphore(1) for email in emails}
        self.visitor_gate=BoundedSemaphore(1)
        self.public_demo_enabled=False
        self.budget = budget
        self.running, self.lock = {}, Lock()

    @classmethod
    def from_env(cls, env, unified, accounts=None):
        if not unified or env.get("OXYGEN_SHARED_FREE_TEXT_PILOT") != "1":
            return None
        # An explicitly requested guarded pilot must not inadvertently leave
        # any of its shared text callers operating on the ephemeral counter.
        try:
            api = unified.guest_api
            active = api.state.quota.active
            api.state.quota = DisabledSharedBudget(active)
            if any(env.get(flag) != "1" for flag in
                   ("OXYGEN_GROQ_FREE_PLAN_REVIEWED","OXYGEN_GROQ_NO_SPEND_CONFIRMED")):
                return None
            emails = test_email_allowlist(env.get("OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS", ""))
            if not emails or accounts is None or not storage.production_ready():
                return None
            budget = DurableTextBudget(accounts.db, active)
            pilot = cls(env.get("BOT_ORIGIN",""),emails,api,budget)
            # Separate reviewed public demo expansion. Owner pilots remain
            # unchanged unless every flag is explicitly enabled. All visitors
            # still pass exact current native/verified-email session checks.
            pilot.public_demo_enabled=all(env.get(f)=="1" for f in (
                "OXYGEN_HOSTED_SHARED_DEMO","OXYGEN_HOSTED_SHARED_DEMO_REVIEWED",
                "OXYGEN_GENERAL_FREE_TEXT_PILOT","OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED",
                "OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED"))
            api.state.quota = budget
            return pilot
        except (AttributeError,ValueError,ImportError,sqlite3.Error):
            return None

    def owner_gate(self,email):
        if email in self.owner_budgets:return self.owner_budgets[email]
        raise ValueError("Shared demo unavailable.")

    def _authorize(self, h, *, separately_reviewed_images=False, owner_image_with_personal=False):
        # Owner pilot authorization must remain exact even when the outer
        # Firebase status validation is cached. All signed-in shared text,
        # voice, TOD and image operations use this same current registry gate.
        image_exception = separately_reviewed_images and owner_image_with_personal
        personal = getattr(h,"personal",None)
        revision = h.headers.get_all("X-Oxygen-Provider")
        if personal is not None:
            if not image_exception or revision != [personal.revision]:return None
        elif revision not in (None,[""]):return None
        unified = getattr(h.server,"oxygen_unified",None)
        validator = getattr(unified,"signup_exchange",None)
        if (not storage.production_ready() or getattr(unified,"origin",None)!=self.origin
                or getattr(validator,"extended_sessions",False) is not True
                or h.headers.get_all("Host")!=[self.host]
                or h.headers.get_all("Origin")!=[self.origin]
                or h.headers.get_all("Sec-Fetch-Site") not in (None,["same-origin"])
                or not (callable(getattr(h.request,"cipher",None)) or self.api.trusted_https_proxy
                        and h.headers.get_all("X-Forwarded-Proto")==["https"])):
            return None
        try:
            if len(h.headers.get_all("Cookie",[]))!=1:
                return None
            cookie = SimpleCookie(h.headers.get("Cookie",""))
            token = cookie["bot_session"].value
            if (not token.startswith(VERIFIED_SESSION_PREFIX) or digest(token)!=h.session_id
                    or not isinstance(h.owner,str) or not re.fullmatch("[0-9a-f]{32}",h.owner)
                    or h.headers.get_all("X-Oxygen-Workspace-Context")!=[workspace_context(token)]):
                return None
            if h.server.accounts.providers.get(h.session_id,h.owner) is not personal:
                return None
            project = getattr(validator,"project",None)
            if not project:
                return None
            now=time()
            with closing(storage.connect(h.server.accounts.db)) as db:
                row = db.execute("""SELECT a.email FROM accounts a JOIN sessions s ON s.owner=a.id
                    JOIN oxygen_verified_workspace_session v ON v.digest=s.digest
                    JOIN oxygen_firebase_native_identity i ON i.project=v.project AND i.uid=v.uid AND i.owner=a.id
                    WHERE s.digest=? AND a.id=? AND s.expires>? AND v.project=? AND length(a.salt)=0
                    AND typeof(v.issued)='integer' AND v.issued>0 AND v.issued<=?""",
                     (h.session_id,h.owner,now,project,now)).fetchone()
            if (not row or not isinstance(row[0],str) or not row[0].isascii() or len(row[0])>254
                    or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",row[0])):
                return None
            email=row[0].casefold()
            if personal is not None and email not in self.owner_budgets:return None
            return email if email in self.owner_budgets or separately_reviewed_images and getattr(self,"public_demo_enabled",False) is True else None
        except Exception:
            # Any unavailable/corrupt registry or ambiguous binding denies the
            # request. Never return provider/session internals or identifiers.
            return None

    @staticmethod
    def _read(h):
        from server import unique_pairs
        lengths = h.headers.get_all("Content-Length",[])
        if (h.headers.get_all("Content-Type")!=["application/json"] or len(lengths)!=1
                or not re.fullmatch(r"[1-9][0-9]{0,3}",lengths[0])
                or int(lengths[0])>4096 or h.headers.get_all("Transfer-Encoding")
                or h.headers.get_all("Content-Encoding")):
            raise ValueError
        length = int(lengths[0])
        body = bytearray()
        deadline = monotonic()+5
        while len(body)<length:
            remaining=deadline-monotonic()
            if remaining<=0: raise TimeoutError
            h.request.settimeout(remaining)
            part=h.rfile.read1(length-len(body))
            if not part: raise ValueError
            body.extend(part)
        value=json.loads(body.decode("utf-8"),object_pairs_hook=unique_pairs)
        if not isinstance(value,dict): raise ValueError
        return value

    def safe_provider_text(self, text):
        # Authenticated final-only callers never disclose a reflected operator
        # credential, even if the provider sends it as ordinary visible text.
        # A missing/unknown credential is also an invalid pilot configuration.
        credential=getattr(self.api.state.provider,"_credential",None)
        return (type(text) is str and type(credential) is str and bool(credential)
                and credential not in text)

    def handle(self,h):
        from groq_adapter import ProviderError,MODEL
        from server import bucket,rows,Turn
        email=self._authorize(h)
        if not email:
            h.close_connection=True
            return h._json(403,{"error":"Shared free text is unavailable for this sign-in."})
        h.close_connection=True
        if h.path=="/api/shared-free-text/status":
            # Eligibility-only, with the same native session/owner checks as a
            # send. Inspect the exact installed reservation schema read-only:
            # this neither charges a request nor contacts the inference model.
            if (h.headers.get_all("Content-Length") not in (None,["0"])
                    or h.headers.get_all("Transfer-Encoding") or h.headers.get_all("Content-Encoding")):
                return h._json(400,{"error":"Invalid shared text status request."})
            from groq_adapter import GroqAdapter
            try:
                if (type(self.budget) is not DurableTextBudget
                        or self.api.state.quota is not self.budget
                        or type(self.api.state.provider) is not GroqAdapter
                        or not storage.production_ready()
                        or self.budget.path != h.server.accounts.db):
                    raise ValueError
                with closing(storage.connect(self.budget.path)) as db:
                    db.execute("SELECT at,peer,owner,request FROM oxygen_shared_text_reservations_v1 LIMIT 0").fetchall()
            except (AttributeError,ValueError,sqlite3.Error):
                return h._json(503,{"error":"Shared free text unavailable. No automatic fallback."})
            return h._json(200,{"available":True,"model":MODEL,"maxChars":500,"currentMessageOnly":True})
        cancel=h.path.endswith("/cancel")
        try:
            value=self._read(h)
            rid=value.get("requestId")
            expected={"requestId"} if cancel else {"requestId","message","consent"}
            if set(value)!=expected or not isinstance(rid,str) or not re.fullmatch(r"[0-9a-f]{32}",rid):
                raise ValueError
            if not cancel:
                if value.get("consent") is not True:
                    raise ValueError
                # Same guest validator, no arbitrary history, instructions, tools or images.
                prompt=rows(json.dumps({"message":value["message"],"context":[]}).encode(),system_prompt=SHARED_SYSTEM)
        except (ValueError,TypeError,OSError,RecursionError):
            return h._json(400,{"error":"Invalid shared text request or missing consent."})
        key=(h.session_id,rid)
        if cancel:
            with self.lock:
                turn=self.running.get(key)
                if turn: turn.stopped.set()
            if turn: turn.break_connection()
            return h._json(200,{"stopped":bool(turn)})
        pilot=self
        class CheckedTurn(Turn):
            def __init__(self):
                self.stopped=Event()
                self.last_check=0
            def cancel(self):
                self.stopped.set()
                self.break_connection()
            def check(self,force=False):
                if self.stopped.is_set():
                    raise ProviderError(409,"Shared text request stopped.")
                if force or monotonic()-self.last_check>.25:
                    self.last_check=monotonic()
                    if pilot._authorize(h)!=email or h._client_disconnected():
                        self.cancel()
                        raise ProviderError(409,"Shared text session changed.")
        turn=CheckedTurn()
        with self.lock:
            denied=key in self.running or len(self.running)>=16
            if not denied:self.running[key]=turn
        if denied:return h._json(409,{"error":"Shared text request already used. Start a new request."})
        owner_budget=self.owner_gate(email)
        shared=self.budget
        acquired=[]
        def limited(wait=30):
            return h._json(429,{"error":"Shared free text limit reached. Try again later.","retryAfter":wait})
        try:
            if self.api.state.quota is not shared:
                return h._json(503,{"error":"Shared free text unavailable. No automatic fallback."})
            for gate in (self.api.workers,owner_budget,shared.active):
                if not gate.acquire(False): return limited()
                acquired.append(gate)
            turn.check(force=True)
            wait=shared.charge(bucket(h.client_address[0]),owner=h.owner,request=rid)
            if wait: return limited(wait)
            turn.check(force=True)
            result=self.api.state.provider.complete(prompt,turn,lambda _:None)
            turn.check(force=True)
            reply=result.get("reply")
            if not self.safe_provider_text(reply) or not reply.strip() or len(reply)>6000 or result.get("model")!=MODEL or result.get("truncated") is True:
                return h._json(503,{"error":"Shared free text did not complete. No automatic fallback."})
            turn.check(force=True)
            with self.lock:
                denied=self.running.get(key) is not turn or turn.stopped.is_set()
                if not denied:del self.running[key]
            if denied:raise ProviderError(409,"Shared text request stopped.")
            return h._json(200,{"reply":reply,"model":MODEL})
        except ProviderError as exc:
            if exc.status==429: return limited(60)
            if exc.status==409: return h._json(409,{"error":"Shared text stopped or session changed."})
            return h._json(503,{"error":"Shared free text unavailable. No automatic fallback."})
        except (ValueError,TypeError,AttributeError,OSError):
            return h._json(503,{"error":"Shared free text unavailable. No automatic fallback."})
        finally:
            for gate in reversed(acquired): gate.release()
            with self.lock:
                if self.running.get(key) is turn:self.running.pop(key,None)
