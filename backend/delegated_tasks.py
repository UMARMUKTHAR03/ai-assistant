"""Reviewed, durable one-shot algebra tasks in separate ordinary chats."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from threading import Event, Thread
from uuid import uuid4

from backend import storage, tool_registry


CAPABILITY = tool_registry.ALGEBRA
SCHEMA = 1
MAX_RECORDS = 128
MAX_ACTIVE = 8
MAX_EXPIRED_RETRIES = 2
LEASE_SECONDS = 30
REVIEW_SECONDS = 300
ACTIVE = ("queued", "running", "paused")
_TERMINAL = ("completed", "failed", "cancelled")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_HEX = re.compile(r"[0-9a-f]{64}")
_PREFIX = re.compile(r"^(?:Create a separate task:|தனி பணி உருவாக்கு:)\s*", re.I)
_LINEAR = re.compile(r"[+-]?[1-9][0-9]{0,3}\s*\*?\s*x\s*(?:[+-]\s*[0-9]{1,4}\s*)?=\s*[+-]?[0-9]{1,4}")
_SECRET = secrets.token_bytes(32)
_TASK_COLUMNS = ("task_id", "request_id", "epoch", "digest", "source_thread", "source_created", "source_revision",
                 "target_thread", "target_created", "message_id", "approved_text", "schema_version",
                 "capability", "state", "due", "fence", "lease_token", "lease_until", "claims",
                 "expired", "reason", "result_message")


class TaskError(ValueError):
    """Fixed user-facing refusal, never raw DB errors."""


def _uuid(value):
    return type(value) is str and bool(_UUID.fullmatch(value))


def _hash(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def _stamp(now):
    return datetime.fromtimestamp(now,timezone.utc).isoformat()


def _now(db):
    return int(db.execute("SELECT CAST(strftime('%s','now') AS INTEGER)").fetchone()[0])


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS durable_task_policy(
        id INTEGER PRIMARY KEY CHECK(id=1), epoch TEXT NOT NULL)""")
    db.execute("INSERT OR IGNORE INTO durable_task_policy(id,epoch) VALUES(1,?)",(str(uuid4()),))
    db.execute("""CREATE TABLE IF NOT EXISTS delegated_tasks(
        task_id TEXT PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, epoch TEXT NOT NULL,
        digest TEXT NOT NULL, source_thread TEXT, source_created TEXT,source_revision TEXT NOT NULL,
        target_thread TEXT NOT NULL UNIQUE, target_created TEXT NOT NULL, message_id INTEGER NOT NULL,
        approved_text TEXT, schema_version INTEGER NOT NULL CHECK(schema_version=1),
        capability TEXT NOT NULL CHECK(capability='local.exact_algebra'),
        state TEXT NOT NULL CHECK(state IN ('queued','running','paused','completed','failed','cancelled')),
        due INTEGER NOT NULL, fence INTEGER NOT NULL DEFAULT 0, lease_token TEXT, lease_until INTEGER,
        claims INTEGER NOT NULL DEFAULT 0, expired INTEGER NOT NULL DEFAULT 0,
        reason TEXT, result_message INTEGER, created INTEGER NOT NULL, updated INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS delegated_task_receipts(
        request_id TEXT PRIMARY KEY, task_id TEXT NOT NULL UNIQUE, epoch TEXT NOT NULL,
        digest TEXT NOT NULL, target_thread TEXT NOT NULL UNIQUE, retired INTEGER NOT NULL DEFAULT 0,
        terminal TEXT CHECK(terminal IN ('completed','failed','cancelled')),
        result_message INTEGER UNIQUE, result_hash TEXT)""")
    db.execute("CREATE INDEX IF NOT EXISTS delegated_due ON delegated_tasks(state,due,lease_until)")
    db.execute("CREATE INDEX IF NOT EXISTS delegated_source ON delegated_tasks(source_thread,state)")


def reset(db):
    """Explicit destructive reset or reviewed task-only policy revocation."""
    db.execute("DELETE FROM delegated_tasks")
    db.execute("DELETE FROM delegated_task_receipts")
    db.execute("UPDATE durable_task_policy SET epoch=? WHERE id=1",(str(uuid4()),))


def global_pause(db):
    # In-flight pure computation loses its authorization, while independently
    # paused tasks stay paused. The existing assistant profile gates claims.
    db.execute("""UPDATE delegated_tasks SET state='queued',fence=fence+1,
        lease_token=NULL,lease_until=NULL,updated=? WHERE state='running'""",(_now(db),))


def retire_thread(db, thread, *, deleted=False):
    ids = [row[0] for row in db.execute("""SELECT task_id FROM delegated_tasks
        WHERE (source_thread=? OR target_thread=?) AND state IN ('queued','running','paused')""",(thread,thread))]
    for tid in ids:
        _terminal(db,tid,"cancelled","conversation_changed",retire=True)
    if deleted:
        # Retain only bounded identifier/digest tombstones; no approved input
        # or result payload in task tables. Ordinary independently created
        # target chat history remains subject to its own user deletion.
        db.execute("""UPDATE delegated_task_receipts SET retired=1
            WHERE task_id IN (SELECT task_id FROM delegated_tasks
                WHERE source_thread=? OR target_thread=?)""",(thread,thread))
        db.execute("""UPDATE delegated_tasks SET approved_text=NULL
            WHERE source_thread=? OR target_thread=?""",(thread,thread))


def pending(db, thread):
    return bool(db.execute("""SELECT 1 FROM delegated_tasks WHERE target_thread=?
        AND state IN ('queued','running','paused')""",(thread,)).fetchone())


def metadata(db):
    rows=db.execute("""SELECT t.task_id,t.target_thread,t.state,t.reason
        FROM delegated_tasks t JOIN conversations c ON t.target_thread=c.id
        WHERE c.mode='chat' AND c.space='General' AND c.locked=0 AND c.archived=0 AND c.study=0""").fetchall()
    if not rows:
        return {}
    paused = bool(db.execute("SELECT paused FROM assistant_profile WHERE id=1").fetchone()[0])
    return {target:{"id":tid,"state":state,"reason":reason,"globalPaused":paused}
            for tid,target,state,reason in rows}


def is_command(message):
    return isinstance(message,str) and bool(_PREFIX.match(message.strip()))


def _prepare(message):
    if type(message) is not str or len(message)>240:
        raise TaskError("Enter one supported separate algebra task.")
    match=_PREFIX.match(message.strip())
    if not match:
        raise TaskError("Use Create a separate task: Solve 2x+5=13.")
    text=message.strip()[match.end():].strip()
    try:
        prepared=tool_registry.prepare(CAPABILITY,text)
    except tool_registry.ToolRejected:
        raise TaskError("Enter one exact linear equation in x.") from None
    if not _LINEAR.fullmatch(prepared.arguments.expression):
        raise TaskError("For this task, use a linear integer equation in x with up to four-digit numbers.")
    return text


def _policy(db):
    return db.execute("SELECT epoch FROM durable_task_policy WHERE id=1").fetchone()[0]


def _scope(db, thread):
    if thread=="__draft__":
        return None,"draft"
    if not _uuid(thread) or pending(db,thread):
        raise TaskError("Open an active ordinary General chat without a pending separate task.")
    row=db.execute("""SELECT id,created_at,updated_at FROM conversations
        WHERE id=? AND mode='chat' AND space='General' AND locked=0 AND archived=0 AND study=0""",(thread,)).fetchone()
    if not row:
        raise TaskError("Open an active ordinary General chat.")
    return row[1],_hash(list(row))


def _digest(epoch,request_id,source,revision,text):
    return _hash([SCHEMA,CAPABILITY.id,epoch,request_id,source,revision,text])


def _proof(digest,owner,session,generation,expires):
    framed=json.dumps([digest,owner,session,generation,expires],separators=(",",":")).encode()
    return hmac.new(_SECRET,framed,hashlib.sha256).hexdigest()


def _task(db,tid):
    row=db.execute("SELECT "+",".join(_TASK_COLUMNS)+" FROM delegated_tasks WHERE task_id=?",(tid,)).fetchone()
    return dict(zip(_TASK_COLUMNS,row)) if row else None


def _eligible(db, task):
    if (not isinstance(task["approved_text"],str) or
            _digest(task["epoch"],task["request_id"],task["source_thread"] or "__draft__",
                    task["source_revision"],task["approved_text"])!=task["digest"]):
        return False
    if task["source_thread"]:
        source=db.execute("""SELECT 1 FROM conversations WHERE id=? AND created_at=?
            AND mode='chat' AND space='General' AND locked=0 AND archived=0 AND study=0""",
            (task["source_thread"],task["source_created"])).fetchone()
        if not source:
            return False
    if not db.execute("""SELECT 1 FROM conversations WHERE id=? AND created_at=?
        AND mode='chat' AND space='General' AND locked=0 AND archived=0 AND study=0""",
        (task["target_thread"],task["target_created"])).fetchone():
        return False
    rows=db.execute("""SELECT id,role,content,client_turn,voice_session,attachments,sources,files
        FROM messages WHERE thread_id=? ORDER BY id LIMIT 2""",(task["target_thread"],)).fetchall()
    expected=(task["message_id"],"user",task["approved_text"],"delegated:"+task["task_id"],None,"[]","[]","[]")
    return len(rows)==1 and tuple(rows[0])==expected


def _terminal(db,tid,state,reason,*,retire=False):
    now=_now(db)
    db.execute("""UPDATE delegated_tasks SET state=?,reason=?,approved_text=NULL,
        lease_token=NULL,lease_until=NULL,fence=fence+1,updated=?
        WHERE task_id=? AND state IN ('queued','running','paused')""",(state,reason,now,tid))
    db.execute("""UPDATE delegated_task_receipts SET terminal=?,retired=CASE WHEN ? THEN 1 ELSE retired END
        WHERE task_id=? AND terminal IS NULL""",(state,int(retire),tid))


@dataclass(frozen=True)
class Claim:
    task_id: str
    epoch: str
    digest: str
    target: str
    text: str
    fence: int
    token: str


class DelegatedTasks:
    def __init__(self,state):
        self.state=state

    def _generation(self,generation):
        if type(generation) is not int or generation!=self.state.generation:
            raise TaskError("Assistant session changed. Review again.")

    def _paused(self,db):
        return bool(db.execute("SELECT paused FROM assistant_profile WHERE id=1").fetchone()[0])

    def preview(self,message,source,request_id,generation,owner,session):
        text=_prepare(message)
        if not _uuid(request_id):
            raise TaskError("Choose a new task review.")
        with self.state.lock,closing(storage.connect(self.state.database)) as db:
            self._generation(generation)
            if self._paused(db):
                raise TaskError("Resume the assistant before reviewing a task.")
            _,revision=_scope(db,source)
            epoch=_policy(db);expires=_now(db)+REVIEW_SECONDS
            digest=_digest(epoch,request_id,source,revision,text)
            return {"text":text,"sourceRevision":revision,"epoch":epoch,"digest":digest,
                    "expires":expires,"proof":_proof(digest,owner,session,generation,expires)}

    def create(self,*,message,source,request_id,generation,epoch,revision,digest,expires,proof,owner,session,session_current):
        text=_prepare(message)
        if (not _uuid(request_id) or not _uuid(epoch) or type(revision) is not str
                or (revision!="draft" and not _HEX.fullmatch(revision)) or type(digest) is not str
                or not _HEX.fullmatch(digest) or type(proof) is not str or not _HEX.fullmatch(proof)
                or type(expires) is not int or not callable(session_current)):
            raise TaskError("Review this exact task again.")
        if digest!=_digest(epoch,request_id,source,revision,text):
            raise TaskError("Task review changed. Review again.")
        with self.state.lock,closing(storage.connect(self.state.database)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            self._generation(generation)
            if not session_current():
                raise TaskError("Your workspace session changed.")
            if epoch!=_policy(db):
                raise TaskError("Task approvals were reset. Review again.")
            receipt=db.execute("""SELECT task_id,digest,epoch,target_thread,retired FROM delegated_task_receipts
                WHERE request_id=?""",(request_id,)).fetchone()
            if receipt:
                tid,old_digest,old_epoch,target,retired=receipt
                if old_digest!=digest or old_epoch!=epoch:
                    raise TaskError("This request ID belongs to another reviewed task.")
                if retired or target not in metadata(db):
                    return {"retired":True}
                return {"id":tid,"threadId":target,"replayed":True}
            now=_now(db)
            if self._paused(db) or not now<expires<=now+REVIEW_SECONDS:
                raise TaskError("Task review expired. Review again.")
            if not hmac.compare_digest(proof,_proof(digest,owner,session,generation,expires)):
                raise TaskError("Task review changed. Review again.")
            created,actual_revision=_scope(db,source)
            if actual_revision!=revision:
                raise TaskError("Source conversation changed. Review again.")
            if db.execute("SELECT count(*) FROM delegated_task_receipts").fetchone()[0]>=MAX_RECORDS:
                raise TaskError("Task record limit reached. Reset task records if you want to create more.")
            if db.execute("SELECT count(*) FROM delegated_tasks WHERE state IN ('queued','running','paused')").fetchone()[0]>=MAX_ACTIVE:
                raise TaskError("Finish or cancel an existing task first.")
            if not session_current():
                raise TaskError("Your workspace session changed.")
            tid,target=str(uuid4()),str(uuid4())
            stamp=datetime.now(timezone.utc).isoformat()
            db.execute("""INSERT INTO conversations(id,title,mode,space,pinned,locked,archived,study,created_at,updated_at)
                VALUES(?,?,'chat','General',0,0,0,0,?,?)""",(target,("Task · "+text)[:80],stamp,stamp))
            db.execute("""INSERT INTO messages(thread_id,role,content,client_turn,created_at)
                VALUES(?,'user',?,?,?)""",(target,text,"delegated:"+tid,stamp))
            row=db.execute("SELECT id FROM messages WHERE client_turn=? AND role='user'",("delegated:"+tid,)).fetchone()
            db.execute("""INSERT INTO delegated_tasks(task_id,request_id,epoch,digest,source_thread,source_created,source_revision,
                target_thread,target_created,message_id,approved_text,schema_version,capability,state,due,created,updated)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?, 'queued',?,?,?)""",(tid,request_id,epoch,digest,None if source=="__draft__" else source,created,revision,target,stamp,row[0],text,SCHEMA,CAPABILITY.id,now,now,now))
            db.execute("""INSERT INTO delegated_task_receipts(request_id,task_id,epoch,digest,target_thread)
                VALUES(?,?,?,?,?)""",(request_id,tid,epoch,digest,target))
            if not session_current():
                raise TaskError("Your workspace session changed.")
            return {"id":tid,"threadId":target,"replayed":False}

    def control(self,action,tid,generation,session_current,confirmation=None):
        with self.state.lock,closing(storage.connect(self.state.database)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            self._generation(generation)
            if not session_current():
                raise TaskError("Your workspace session changed.")
            if action=="reset":
                if confirmation!="RESET TASKS":
                    raise TaskError("Confirm resetting the task records. Ordinary chats are kept.")
                reset(db)
                if not session_current():
                    raise TaskError("Your workspace session changed.")
                return {"reset":True}
            if not _uuid(tid):
                raise TaskError("Choose an existing task.")
            task=_task(db,tid)
            if not task or task["epoch"]!=_policy(db) or task["target_thread"] not in metadata(db):
                raise TaskError("This task is unavailable.")
            state=task["state"]
            if state in ACTIVE and not _eligible(db,task):
                _terminal(db,tid,"cancelled","conversation_changed",retire=True)
                return {"state":"cancelled"}
            if action=="cancel" and state in ACTIVE:
                _terminal(db,tid,"cancelled","user_cancelled")
            elif action=="pause" and state in ("queued","running"):
                db.execute("""UPDATE delegated_tasks SET state='paused',fence=fence+1,lease_token=NULL,
                    lease_until=NULL,updated=? WHERE task_id=?""",(_now(db),tid))
            elif action=="resume" and state=="paused":
                now=_now(db)
                db.execute("""UPDATE delegated_tasks SET state='queued',fence=fence+1,due=?,updated=?
                    WHERE task_id=?""",(now,now,tid))
            elif (action,state) not in (("pause","paused"),("resume","queued"),("resume","running"),("cancel","cancelled")):
                raise TaskError("This task cannot change state.")
            if not session_current():
                raise TaskError("Your workspace session changed.")
            return {"state":_task(db,tid)["state"]}

    def status(self,thread):
        with self.state.lock,closing(storage.connect(self.state.database)) as db:
            return metadata(db).get(thread)

    def claim(self,owner_current):
        if not owner_current():
            return None
        with self.state.lock,closing(storage.connect(self.state.database)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            if self._paused(db) or not owner_current():
                return None
            now=_now(db);epoch=_policy(db)
            row=db.execute("""SELECT task_id FROM delegated_tasks WHERE epoch=? AND
                ((state='queued' AND due<=?) OR (state='running' AND lease_until<=?))
                ORDER BY due,task_id LIMIT 1""",(epoch,now,now)).fetchone()
            if not row:
                return None
            task=_task(db,row[0]);tid=task["task_id"]
            if not _eligible(db,task):
                _terminal(db,tid,"cancelled","conversation_changed",retire=True)
                return None
            expired=task["expired"]+int(task["state"]=="running")
            if expired>MAX_EXPIRED_RETRIES:
                _terminal(db,tid,"failed","interrupted")
                return None
            if task["schema_version"]!=SCHEMA or task["capability"]!=CAPABILITY.id:
                _terminal(db,tid,"failed","invalid_task")
                return None
            token=str(uuid4());fence=task["fence"]+1
            updated=db.execute("""UPDATE delegated_tasks SET state='running',lease_token=?,lease_until=?,fence=?,
                claims=claims+1,expired=?,updated=? WHERE task_id=? AND fence=? AND state=?""",
                (token,now+LEASE_SECONDS,fence,expired,now,tid,task["fence"],task["state"]))
            if updated.rowcount!=1:
                return None
            return Claim(tid,epoch,task["digest"],task["target_thread"],task["approved_text"],fence,token)

    def _current(self,db,claim):
        task=_task(db,claim.task_id)
        return bool(task and task["state"]=="running" and task["epoch"]==claim.epoch==_policy(db)
            and task["digest"]==claim.digest and task["target_thread"]==claim.target
            and task["approved_text"]==claim.text and task["schema_version"]==SCHEMA and task["capability"]==CAPABILITY.id
            and task["fence"]==claim.fence and task["lease_token"]==claim.token
            and task["lease_until"]>_now(db) and not self._paused(db) and _eligible(db,task)
            and db.execute("""SELECT 1 FROM delegated_task_receipts WHERE task_id=? AND epoch=?
                AND digest=? AND target_thread=? AND terminal IS NULL AND retired=0""",
                (claim.task_id,claim.epoch,claim.digest,claim.target)).fetchone())

    def current(self,claim,owner_current):
        if not owner_current():
            return False
        try:
            with self.state.lock,closing(storage.connect(self.state.database)) as db:
                return self._current(db,claim)
        except sqlite3.Error:
            return False

    def finish(self,claim,result,owner_current):
        if not owner_current():
            return False
        with self.state.lock,closing(storage.connect(self.state.database)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            if not owner_current() or not self._current(db,claim):
                return False
            if (type(result) is not tool_registry.ToolResult or result.sources or
                not isinstance(result.answer,str) or not 1<=len(result.answer)<=CAPABILITY.max_answer_chars):
                _terminal(db,claim.task_id,"failed","solver_failed")
                return False
            now=_now(db);stamp=_stamp(now)
            key="delegated:"+claim.task_id
            db.execute("""INSERT INTO messages(thread_id,role,content,client_turn,created_at)
                VALUES(?,'assistant',?,?,?)""",(claim.target,result.answer,key,stamp))
            mid=db.execute("SELECT id FROM messages WHERE client_turn=? AND role='assistant'",(key,)).fetchone()[0]
            if db.execute("UPDATE conversations SET updated_at=? WHERE id=?",(stamp,claim.target)).rowcount!=1:
                raise TaskError("Task conversation changed.")
            db.execute("""UPDATE delegated_tasks SET state='completed',approved_text=NULL,result_message=?,
                fence=fence+1,lease_token=NULL,lease_until=NULL,updated=? WHERE task_id=?""",(mid,now,claim.task_id))
            if db.execute("""UPDATE delegated_task_receipts SET terminal='completed',result_message=?,result_hash=?
                WHERE task_id=? AND terminal IS NULL AND retired=0""",
                (mid,hashlib.sha256(result.answer.encode()).hexdigest(),claim.task_id)).rowcount!=1:
                raise TaskError("Task receipt changed.")
            if not owner_current():
                raise TaskError("Task owner is unavailable.")
            return True

    def run_once(self,owner_current):
        claim=self.claim(owner_current)
        if not claim:
            return False
        try:
            text=_prepare("Create a separate task: "+claim.text)
            tool=tool_registry.prepare(CAPABILITY,text)
            scope=tool_registry.TurnScope(claim.target,claim.task_id,"General")
            result=tool_registry.execute(tool,scope,current=lambda:self.current(claim,owner_current))
        except tool_registry.ToolCancelled:
            return False
        except Exception:
            result=None
        # Any uncertain DB write/commit is left for lease recovery/readback;
        # never re-execute against an assumed rollback.
        return self.finish(claim,result,owner_current)


class TaskPump:
    """One cooperative server-owned loop; no browser or service keepalive."""
    def __init__(self,accounts,allowed):
        self.accounts,self.allowed=accounts,allowed
        self._stop=Event();self._wake=Event();self._index=0;self._thread=None

    def enabled(self):
        return bool(self.allowed() and not self._stop.is_set())

    def wake(self):
        self._wake.set()

    def tick(self):
        if not self.enabled():
            return False
        rows=self.accounts.workspaces_snapshot()
        if not rows:
            return False
        self._index%=len(rows)
        owner,workspace=rows[self._index];self._index+=1
        current=lambda:self.enabled() and self.accounts.owner_current(owner)
        return workspace.delegated_tasks.run_once(current)

    def start(self):
        if self._thread is not None:return
        def loop():
            while not self._stop.is_set():
                try:self.tick()
                except (sqlite3.Error,TaskError):pass
                self._wake.wait(1.0);self._wake.clear()
        self._thread=Thread(target=loop,daemon=True,name="delegated-task-pump")
        self._thread.start()

    def stop(self):
        self._stop.set();self._wake.set()
        if self._thread:self._thread.join(1.0)
