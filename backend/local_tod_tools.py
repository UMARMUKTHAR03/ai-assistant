"""Explicit, loopback-only calculator call. No provider, raw audio or task access."""
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from hmac import compare_digest
import json
import re
import secrets
import sqlite3
from threading import Lock
from time import monotonic

from backend import storage, tool_registry
from backend.assistant_state import AssistantUnavailable, call_uuid

PREFIX = "/api/local-tod-tool/"
ROUTES = frozenset(PREFIX + op for op in ("start", "turn", "scope", "end"))
TTL = 300
MAX_TURNS = 20
CAPACITY = 64
LIMIT = 2048
LANGUAGES = ("en", "ta")

class Denied(Exception):
    pass

def permitted(bind, env):
    return (bind == "127.0.0.1" and not env.get("RENDER") and not env.get("OXYGEN_UNIFIED_ENTRY")
            and env.get("BOT_EPHEMERAL") != "1" and not storage.remote_enabled()
            and (not env.get("BOT_ORIGIN") or bool(re.fullmatch(r"https?://127\.0\.0\.1:[0-9]{1,5}",env["BOT_ORIGIN"]))))

@contextmanager
def locked(lock, deadline):
    remaining=deadline-monotonic()
    if remaining<=0 or not lock.acquire(timeout=remaining):raise Denied
    try:yield
    finally:lock.release()

def digest(value):
    return sha256(value.encode("ascii")).digest()

def canonical(value):
    if type(value) is not str or call_uuid(value) != value:
        raise ValueError
    return value

def marked(db, call):
    return bool(db.execute("SELECT 1 FROM messages WHERE voice_session=? AND local_voice_tool=1 LIMIT 1", (call,)).fetchone())

@dataclass
class Receipt:
    owner: str
    session: str
    chat: object
    call: str
    generation: int
    language: str
    nonce: bytes
    deadline: float
    inflight: object = None
    turns: dict = field(default_factory=dict)

@dataclass(frozen=True)
class Retired:
    owner: str
    session: str
    generation: int
    deadline: float

class Pilot:
    def __init__(self):
        self.lock = Lock()
        self.active = {}
        self.retired = {}
        self.changing = {}
        self.revoking_sessions = {}
        self.blocked = frozenset()

    def _publish(self):
        # Read-only immutable snapshot; generic chat may already hold its own
        # turn/state locks and must never take the pilot lock in reverse order.
        self.blocked = frozenset((r.chat, r.call) for r in self.active.values()) | frozenset(self.retired)

    def _prune(self):
        now = monotonic()
        for owner, r in tuple(self.active.items()):
            if r.deadline <= now:
                self._retire(owner)
        self.retired = {k: v for k, v in self.retired.items() if v.deadline > now}
        self._publish()

    def _retire(self, owner):
        r = self.active.pop(owner, None)
        if r:
            self.retired[(r.chat, r.call)] = Retired(r.owner,r.session,r.generation,monotonic()+TTL)
        self._publish()

    def revoke(self, session, others_for=None):
        with self.lock:
            for owner, r in tuple(self.active.items()):
                if r.session == session or owner == others_for:
                    self._retire(owner)

    @contextmanager
    def session_revocation(self, session):
        # Serialize exact receipt retirement BEFORE local account deletion.
        # Keep the old digest ineligible until that existing mutation exits.
        with self.lock:
            self.revoking_sessions[session]=self.revoking_sessions.get(session,0)+1
            for owner,r in tuple(self.active.items()):
                if r.session==session:self._retire(owner)
        try:yield
        finally:
            with self.lock:
                n=self.revoking_sessions[session]-1
                if n:self.revoking_sessions[session]=n
                else:del self.revoking_sessions[session]

    @contextmanager
    def provider_change(self, owner):
        with self.lock:
            self._retire(owner)
            self.changing[owner]=self.changing.get(owner,0)+1
        try:yield
        finally:
            with self.lock:
                n=self.changing[owner]-1
                if n:self.changing[owner]=n
                else:del self.changing[owner]

    def revoke_owner(self, owner):
        with self.lock:
            self._retire(owner)

    def _retire_call_locked(self, owner, session, chat, call, generation):
        self._prune()
        r=self.active.get(owner)
        if r and (r.chat,r.call)==(chat,call):
            if (r.session,r.generation)!=(session,generation):raise Denied
            self._retire(owner)
            return True
        retired=self.retired.get((chat,call))
        if retired:
            if (retired.owner,retired.session,retired.generation)!=(owner,session,generation):raise Denied
            return True
        return False

    @contextmanager
    def legacy_end_scope(self,owner,session,chat,call,generation):
        # Classify EXACT known active/retired private call before ordinary End.
        # Keep the same manager -> state order through the existing local
        # call-end commit, including unknown IDs: a late start cannot resurrect
        # an ordinary End or turn a stale sibling End into a fake transcript.
        with locked(self.lock,monotonic()+8):
            yield self._retire_call_locked(owner,session,chat,call,generation)

    def retire_call(self,owner,session,chat,call,generation):
        with self.legacy_end_scope(owner,session,chat,call,generation) as private:
            return private

    def _authorize(self, h):
        accounts = h.server.accounts
        if (storage.remote_enabled() or h.session_id in self.revoking_sessions or not accounts.session_current(h.session_id,h.owner)
                or accounts.providers.get(h.session_id,h.owner)
                or any(accounts.providers.audio.get(h.session_id,h.owner,slot) for slot in ("stt","tts"))):
            raise Denied

    def _eligible(self, h, db, generation, language, call):
        h.chat.state.check_generation(generation)
        row = db.execute("SELECT paused FROM assistant_profile WHERE id=1").fetchone()
        pref = db.execute("SELECT value FROM assistant_config WHERE key='ui_prefs'").fetchone()
        p = json.loads(pref[0]) if pref else {}
        if (not row or row[0] != 0 or not h.chat.state._handoff_tod(db)
                or type(p) is not dict or p.get("sttEngine") != "tinyasr"
                or p.get("tinyAsrLanguage") != language or p.get("tinyAsrRememberModel") is not True
                or db.execute("SELECT 1 FROM call_ends WHERE session=?", (call,)).fetchone()
                or db.execute("SELECT 1 FROM messages WHERE voice_session=? AND (local_voice_tool<>1 OR thread_id<>'dot') LIMIT 1",(call,)).fetchone()):
            raise Denied

    def _receipt(self, h, data):
        self._prune()
        r = self.active.get(h.owner)
        if (not r or (r.session,r.chat,r.call,r.generation) != (h.session_id,h.chat,data["session"],data["generation"])
                or not compare_digest(r.nonce,digest(data["nonce"]))):
            raise Denied
        return r

    def _check(self, h, r, deadline, db):
        if monotonic() >= min(deadline,r.deadline) or h._client_disconnected():
            raise Denied
        try:self._eligible(h, db, r.generation,r.language,r.call)
        except (Denied,AssistantUnavailable):
            # An observed scope retirement is permanent for this nonce; an
            # unlock, renewed selection or resume cannot resurrect it.
            self._retire(r.owner)
            raise

    def start(self, h, d, deadline):
        # Caller cannot reserve a call with existing legacy history, nor
        # start another local tool call while a model turn holds turn_lock.
        with locked(self.lock,deadline):
            self._authorize(h)
            self._prune()
            if (h.owner in self.active or h.owner in self.changing or len(self.active) >= CAPACITY
                    or len(self.retired) >= 4 * CAPACITY or (h.chat,d["session"]) in self.blocked
                    or not h.chat.turn_lock.acquire(False)):
                raise Denied
            try:
                with locked(h.chat.state.lock,deadline), closing(storage.connect(h.chat.database)) as db:
                    self._eligible(h, db, d["generation"],d["language"],d["session"])
                    if db.execute("SELECT 1 FROM messages WHERE voice_session=? LIMIT 1",(d["session"],)).fetchone() or monotonic() >= deadline or h._client_disconnected():
                        raise Denied
                    token = secrets.token_urlsafe(32)
                    r = Receipt(h.owner,h.session_id,h.chat,d["session"],d["generation"],d["language"],digest(token),monotonic()+TTL)
                    self.active[h.owner] = r
                    h.chat.local_tool_call_guard = lambda sid, chat=h.chat: (chat,sid) in self.blocked
                    self._publish()
                    return {"session":r.call,"generation":r.generation,"nonce":token,"seconds":TTL,"turns":MAX_TURNS}
            finally:
                h.chat.turn_lock.release()

    def _pair(self, db, r, turn):
        rows = db.execute("""SELECT role,content,sources FROM messages
            WHERE thread_id='dot' AND voice_session=? AND voice_turn=? AND local_voice_tool=1 ORDER BY id LIMIT 3""",(r.call,turn)).fetchall()
        if len(rows)!=2 or [row[0] for row in rows]!=["user","assistant"]:
            raise Denied
        return rows

    @staticmethod
    def _pair_digest(rows):
        return sha256(json.dumps(rows,ensure_ascii=False,separators=(",",":")).encode("utf-8")).digest()

    def _response(self,r,turn,capability,rows):
        result=tool_registry._validate_output(capability,rows[1][1],json.loads(rows[1][2]))
        return {"session":r.call,"generation":r.generation,"turn":turn,"capability":capability.id,
                "message":rows[0][1],"answer":result.answer,"sources":result.message_sources()}

    def turn(self, h, d, deadline):
        request=tool_registry.prepare_preview(d["message"])
        ticket=object()
        with locked(self.lock,deadline):
            self._authorize(h)
            r=self._receipt(h,d)
            with locked(h.chat.state.lock,deadline), closing(storage.connect(h.chat.database)) as db:
                self._check(h,r,deadline,db)
                if r.inflight is not None:raise Denied
                if d["turn"] in r.turns:
                    rows=self._pair(db,r,d["turn"])
                    if rows[0][1]!=d["message"] or r.turns[d["turn"]]!=(request.capability.id,self._pair_digest(rows)):raise Denied
                    return self._response(r,d["turn"],request.capability,rows)
                if len(r.turns)>=MAX_TURNS:raise Denied
                r.inflight=ticket
        try:
            answer,sources=tool_registry._compute(request)
            result=tool_registry._validate_output(request.capability,answer,sources)
            # Potentially delayed actual auth BEFORE the final metadata fence.
            with locked(self.lock,deadline):
                self._authorize(h)
                if self._receipt(h,d) is not r or r.inflight is not ticket:raise Denied
                with locked(h.chat.state.lock,deadline), closing(storage.connect(h.chat.database)) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    self._check(h,r,deadline,db)
                    if db.execute("SELECT 1 FROM messages WHERE voice_session=? AND voice_turn=?",(r.call,d["turn"])).fetchone():raise Denied
                    stamp=datetime.now(timezone.utc).isoformat()
                    db.executemany("""INSERT INTO messages(role,content,sources,voice_session,voice_turn,thread_id,created_at,local_voice_tool)
                        VALUES(?,?,?,?,?,'dot',?,1)""",[
                        ("user",d["message"],"[]",r.call,d["turn"],stamp),
                        ("assistant",result.answer,json.dumps(result.message_sources()),r.call,d["turn"],stamp)])
                    h.chat.state.touch_conversation(db,"dot")
                    rows=self._pair(db,r,d["turn"])
                    pair_digest=self._pair_digest(rows)
                    response=self._response(r,d["turn"],request.capability,rows)
                r.turns[d["turn"]]=(request.capability.id,pair_digest)
                return response
        finally:
            with self.lock:
                if r.inflight is ticket:r.inflight=None

    def scope(self,h,d,deadline):
        with locked(self.lock,deadline):
            self._authorize(h)
            r=self._receipt(h,d)
            with locked(h.chat.state.lock,deadline), closing(storage.connect(h.chat.database)) as db:
                self._check(h,r,deadline,db)
                if d["turn"] is None:
                    return {"ok":True,"session":r.call,"generation":r.generation,"turn":None}
                recorded=r.turns.get(d["turn"])
                if recorded is None:raise Denied
                rows=self._pair(db,r,d["turn"])
                if self._pair_digest(rows)!=recorded[1]:raise Denied
                capability=next((spec for spec in (tool_registry.CLOCK,tool_registry.ALGEBRA) if spec.id==recorded[0]),None)
                if capability is None:raise Denied
                # Final authoritative readback of this exact receipt pair,
                # never another parser/computation, generic chat or history.
                return {"ok":True,**self._response(r,d["turn"],capability,rows)}

    def end(self,h,d,deadline):
        # Exact revocation only. A cancelled setup may not have received its
        # nonce; use authenticated owner/session/call identity, no disclosure.
        if not h.server.accounts.session_current(h.session_id,h.owner):raise Denied
        with locked(self.lock,deadline):
            known=self._retire_call_locked(h.owner,h.session_id,h.chat,d["session"],d["generation"])
            if not known:
                # Cancel an in-flight start even when no nonce has been returned.
                # Sibling/changed-generation requests cannot overwrite a tombstone.
                if len(self.retired)>=4*CAPACITY:raise Denied
                self.retired[(h.chat,d["session"])]=Retired(h.owner,h.session_id,d["generation"],monotonic()+TTL)
                self._publish()
        return {"ok":True}

    def handle(self,h):
        h.close_connection=True
        port=h.server.server_address[1]
        if (h.server.server_address[0]!="127.0.0.1" or h.client_address[0]!="127.0.0.1"
                or h.headers.get_all("Origin") not in ([f"http://127.0.0.1:{port}"],[f"https://127.0.0.1:{port}"])
                or h.headers.get_all("Host")!=[f"127.0.0.1:{port}"]
                or any(h.headers.get_all(k) for k in ("Forwarded","X-Forwarded-For","X-Forwarded-Host","X-Forwarded-Proto",
                      "X-Oxygen-Provider","X-Oxygen-Audio-STT","X-Oxygen-Audio-TTS"))
                or len(h.headers.get_all("X-Oxygen-Workspace-Context",[]))!=1
                or len(h.headers.get_all("Cookie",[]))!=1
                or h.headers.get_all("Sec-Fetch-Site") not in (None,["same-origin"])
                or not getattr(h,"owner",None) or not getattr(h,"session_id",None)):
            return h._json(403,{"error":"Private calculator calls require the signed-in loopback workspace."})
        op=h.path.removeprefix(PREFIX)
        if h.path not in ROUTES:return h._json(404,{"error":"Unavailable."})
        if not h.server.accounts.allow("local-tod-"+op+":"+h.owner,6 if op=="start" else 60 if op=="scope" else 30):
            return h._json(429,{"error":"Wait before another calculator call request."})
        deadline=monotonic()+8
        try:
            lengths=h.headers.get_all("Content-Length") or []
            if (len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,4}",lengths[0]) or not 0<int(lengths[0])<=LIMIT
                    or h.headers.get_all("Content-Type")!=["application/json"] or h.headers.get_all("Transfer-Encoding") or h.headers.get_all("Content-Encoding")):raise ValueError
            size=int(lengths[0]);raw=bytearray();prev=h.connection.gettimeout()
            try:
                while len(raw)<size:
                    remaining=min(deadline-monotonic(),5)
                    if remaining<=0:raise ValueError
                    h.connection.settimeout(remaining)
                    part=h.rfile.read1(size-len(raw))
                    if not part:raise ValueError
                    raw.extend(part)
            finally:h.connection.settimeout(prev)
            def unique(pairs):
                out={}
                for k,v in pairs:
                    if k in out:raise ValueError
                    out[k]=v
                return out
            d=json.loads(raw.decode("utf-8"),object_pairs_hook=unique)
            required={"session","generation"}|({"consent","language"} if op=="start" else {"nonce","turn","message"} if op=="turn" else {"nonce","turn"} if op=="scope" else set())
            if type(d) is not dict or set(d)!=required or type(d["generation"]) is not int or not 0<=d["generation"]<2**53:raise ValueError
            canonical(d["session"])
            if op=="start" and (d["consent"] is not True or d["language"] not in LANGUAGES):raise ValueError
            if op in ("turn","scope"):
                if op=="turn" or d["turn"] is not None:canonical(d["turn"])
                if type(d["nonce"]) is not str or not re.fullmatch(r"[A-Za-z0-9_-]{43}",d["nonce"]):raise ValueError
            result=getattr(self,op)(h,d,deadline)
            return h._json(200,result)
        except tool_registry.ToolRejected:
            return h._json(400,{"error":"Calculator-only call: recognized speech must form one supported exact clock or algebra question. No model was used."})
        except (Denied,AssistantUnavailable):
            return h._json(409,{"error":"Calculator call changed, expired, or is unavailable. End and start again explicitly."})
        except (ValueError,TypeError,RecursionError,OSError):
            return h._json(400,{"error":"Invalid private calculator call request."})
        except sqlite3.Error:
            return h._json(503,{"error":"Could not confirm the local calculator call. No automatic retry."})
