"""Reviewed, durable one-shot algebra tasks in separate ordinary chats."""

from collections import OrderedDict, deque
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from threading import Condition, Event, Thread
from time import monotonic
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


def _recovery_meta(db,target):
    """One exact eligible owned target metadata row, not owner-wide metadata.

    The caller has the already-authenticated owner's database. No approved
    text, proof, lease, message contents or unrelated target is selected.
    A receipt must bind the exact task, epoch, request, digest and target.
    """
    row=db.execute("""SELECT t.task_id,t.state,t.reason,p.paused
        FROM delegated_tasks t
        JOIN conversations c ON c.id=t.target_thread AND c.created_at=t.target_created
        JOIN durable_task_policy e ON e.id=1 AND e.epoch=t.epoch
        JOIN delegated_task_receipts r ON r.task_id=t.task_id AND r.request_id=t.request_id
            AND r.epoch=t.epoch AND r.digest=t.digest AND r.target_thread=t.target_thread
        CROSS JOIN assistant_profile p
        WHERE t.target_thread=? AND p.id=1 AND r.retired=0
            AND c.mode='chat' AND c.space='General' AND c.locked=0 AND c.archived=0 AND c.study=0
            AND t.schema_version=? AND t.capability=?
            AND ((t.state IN ('queued','running','paused') AND r.terminal IS NULL)
                OR (t.state IN ('completed','failed','cancelled') AND r.terminal=t.state))
        LIMIT 1""",(target,SCHEMA,CAPABILITY.id)).fetchone()
    if not row:return None
    tid,state,reason,paused=row
    if not _uuid(tid) or state not in ACTIVE+_TERMINAL or paused not in (0,1):
        raise storage.StorageUnavailable("Task recovery state unavailable.")
    reason=reason if reason in (None,"conversation_changed","user_cancelled","interrupted","invalid_task","solver_failed") else None
    return {"id":tid,"state":state,"reason":reason,"globalPaused":bool(paused)}


class HostedRecoveryPolicy:
    """Server-owned recovery authorization; cannot enable execution.

    Created only at reviewed hosted startup with real remote storage,
    explicit operator execution OFF, and no ephemeral configuration.
    Recheck these conditions for each operation and each connection.
    """
    def __init__(self,env):
        self._env=env

    def ready(self):
        return bool(self._env.get("OXYGEN_DELEGATED_TASKS_APPROVED")=="0"
                    and self._env.get("BOT_EPHEMERAL")!="1"
                    and storage.remote_enabled() and storage.production_ready())

    def connect(self,path):
        if not self.ready():raise storage.StorageUnavailable("Durable task recovery unavailable.")
        cn=storage.connect_durable_ready(path)
        if not self.ready():
            try:cn.close()
            finally:raise storage.StorageUnavailable("Durable task recovery unavailable.")
        return cn


def hosted_recovery_policy(hosted,accounts,env):
    if hosted is not True or accounts is None:return None
    policy=HostedRecoveryPolicy(env)
    return policy if policy.ready() else None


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

    def recover_status(self,target,generation,*,policy,session_current):
        if not _uuid(target):raise TaskError("Choose an ordinary task conversation.")
        with self.state.lock,closing(policy.connect(self.state.database)) as db:
            self._generation(generation)
            if not session_current():raise TaskError("Your workspace session changed.")
            result=_recovery_meta(db,target)
            self._generation(generation)
            if not session_current():raise TaskError("Your workspace session changed.")
            return result

    def recover_cancel(self,tid,target,generation,*,policy,session_current):
        """Only cancellation of this exact existing durable target. No wake,
        claim, execution, reset, creation, resume, or owner-wide readback.
        """
        if not _uuid(tid) or not _uuid(target):raise TaskError("Choose an existing task conversation.")
        with self.state.lock,closing(policy.connect(self.state.database)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            self._generation(generation)
            if not session_current():raise TaskError("Your workspace session changed.")
            meta=_recovery_meta(db,target)
            if not meta or meta["id"]!=tid:raise TaskError("This task is unavailable.")
            if meta["state"] in _TERMINAL:
                # Exact replay or an already completed/failed task is read-only.
                # No second terminal write, result, or fence increment.
                if not session_current():raise TaskError("Your workspace session changed.")
                self._generation(generation)
                return meta
            task=_task(db,tid)
            if (not task or task["target_thread"]!=target or task["epoch"]!=_policy(db)
                    or task["state"] not in ACTIVE or task["schema_version"]!=SCHEMA
                    or task["capability"]!=CAPABILITY.id or not _eligible(db,task)):
                # Recovery is not an authority to retire a changed task or
                # repair a mismatched receipt/target. Refuse without mutation.
                raise TaskError("Task conversation changed. Recheck the saved task.")
            if not db.execute("""SELECT 1 FROM delegated_task_receipts WHERE task_id=? AND request_id=?
                AND epoch=? AND digest=? AND target_thread=? AND terminal IS NULL AND retired=0""",
                (tid,task["request_id"],task["epoch"],task["digest"],target)).fetchone():
                raise TaskError("This task is unavailable.")
            self._generation(generation)
            if not session_current():raise TaskError("Your workspace session changed.")
            _terminal(db,tid,"cancelled","user_cancelled")
            # _terminal is the existing fenced authoritative transition. A
            # partial/inconsistent row update cannot commit recovery.
            settled=db.execute("""SELECT state,reason,approved_text,lease_token,lease_until,fence
                FROM delegated_tasks WHERE task_id=?""",(tid,)).fetchone()
            expected=("cancelled","user_cancelled",None,None,None,task["fence"]+1)
            result=_recovery_meta(db,target)
            if not settled or tuple(settled)!=expected or not result or result["id"]!=tid or result["state"]!="cancelled":
                raise storage.StorageUnavailable("Task cancellation state is uncertain.")
            self._generation(generation)
            if not session_current():raise TaskError("Your workspace session changed.")
            return result

    def status(self,thread):
        with self.state.lock,closing(storage.connect(self.state.database)) as db:
            return metadata(db).get(thread)

    def hosted_due_delay(self):
        """Read only: scheduler hint, never authority to claim or publish."""
        with self.state.lock,closing(storage.connect(self.state.database)) as db:
            row=db.execute("""SELECT CAST(strftime('%s','now') AS INTEGER), p.paused,
                (SELECT MIN(t.due) FROM delegated_tasks t
                    WHERE t.epoch=e.epoch AND t.state='queued'),
                (SELECT MIN(t.lease_until) FROM delegated_tasks t
                    WHERE t.epoch=e.epoch AND t.state='running')
                FROM assistant_profile p CROSS JOIN durable_task_policy e
                WHERE p.id=1 AND e.id=1""").fetchone()
        if (not row or type(row[0]) is not int or row[1] not in (0,1)
                or any(v is not None and type(v) is not int for v in row[2:])):
            raise storage.StorageUnavailable("Task eligibility unavailable.")
        if row[1]:
            return None
        dates=[value for value in row[2:] if value is not None]
        return max(0,min(dates)-row[0]) if dates else None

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


# Provisional test-only bounds for an INACTIVE hosted prototype. These limit
# dispatcher cycles, not individual SQL operations, service quotas or cost.
# Do not activate until authoritative single-writer topology, actual durable
# storage and whole-service free-budget/load gates have all been reviewed.
HOSTED_MIN_SCAN_SECONDS = 15
HOSTED_MAX_SCANS_PER_HOUR = 120
HOSTED_MAX_OWNER_HINTS = 98  # existing storage.parse_config slot cap
_HOSTED_BACKOFF_SECONDS = (30, 60, 120, 300)


class HostedTaskPump:
    """One paced process-local hint dispatcher; workspace DB remains authority.

    Empty owners are removed after one startup scan. Only trusted owner
    mutation notifications or this process restarting rediscover work. This
    is not a cross-instance queue or a service keepalive.
    """
    def __init__(self,accounts,allowed,*,clock=monotonic):
        self.accounts,self.allowed,self._clock=accounts,allowed,clock
        self._cv=Condition()
        self._stop=Event()
        self._hints=OrderedDict()
        self._scans=deque()
        self._seeded=False
        self._capacity_bad=False
        self._inflight=False
        self._not_before=0.0
        self._backoff_until=0.0
        self._failures=0
        self._thread=None

    def enabled(self):
        # Startup readiness and explicit activation only. A successful probe
        # is not cached as a guarantee of continued storage availability.
        return bool(self.allowed() and not self._stop.is_set() and not self._capacity_bad)

    def wake(self,owner):
        # Owner comes only from authenticated server endpoints. Never open a
        # DB or admit arbitrary owner identifiers in response to a wake.
        if not self.enabled() or not isinstance(owner,str) or not storage.OWNER.fullmatch(owner):
            return False
        if not any(uid==owner for uid,_ in self.accounts.workspaces_snapshot()):
            return False
        with self._cv:
            if not self.enabled():
                return False
            now=self._clock()
            old=self._hints.get(owner)
            if old is None:
                if len(self._hints)>=HOSTED_MAX_OWNER_HINTS:
                    self._capacity_bad=True
                    self._cv.notify_all()
                    return False
                self._hints[owner]=now
                self._cv.notify()
            elif old>now:
                self._hints[owner]=now
                self._cv.notify()
            # Same-owner repeated wakes are coalesced, never reset a throttle.
            return True

    def _seed(self,now):
        if self._seeded:
            return
        self._seeded=True
        owners=tuple(uid for uid,_ in self.accounts.workspaces_snapshot())
        if (len(set(owners)|set(self._hints))>HOSTED_MAX_OWNER_HINTS or
                any(not isinstance(uid,str) or not storage.OWNER.fullmatch(uid) for uid in owners)):
            self._capacity_bad=True
            return
        for owner in owners:
            self._hints.setdefault(owner,now)

    def _deadline(self,now):
        # Caller holds _cv. No polling if there are no hints, and no busy
        # wait while a cycle is in flight, throttled or in outage backoff.
        if not self.enabled() or self._inflight:
            return None
        if not self._seeded:
            return now
        if not self._hints:
            return None
        while self._scans and now-self._scans[0]>=3600:
            self._scans.popleft()
        hourly=self._scans[0]+3600 if len(self._scans)>=HOSTED_MAX_SCANS_PER_HOUR else 0.0
        return max(min(self._hints.values()),self._not_before,self._backoff_until,hourly)

    def tick(self):
        with self._cv:
            if not self.enabled():
                return False
            now=self._clock()
            self._seed(now)
            due=self._deadline(now)
            if due is None or now<due:
                return False
            # Insertion order among eligible owners; a busy owner requeues at
            # the tail. A wake received during an in-flight cycle is a separate
            # coalesced hint which the completed readback cannot erase.
            owner=next(uid for uid,when in self._hints.items() if when<=now)
            del self._hints[owner]
            self._scans.append(now)
            self._not_before=now+HOSTED_MIN_SCAN_SECONDS
            self._inflight=True
        retry=None
        failed=False
        completed=False
        try:
            if not self.enabled():
                retry=0
                return False
            workspace=next((ws for uid,ws in self.accounts.workspaces_snapshot() if uid==owner),None)
            if workspace is None or not self.accounts.owner_current(owner,strict=True):
                return False
            if not self.enabled():
                retry=0
                return False
            delay=workspace.delegated_tasks.hosted_due_delay()
            if delay is None:
                return False
            if delay>0:
                retry=delay
                return False
            if not self.enabled():
                retry=0
                return False
            # Existing DB claim/fence/epoch/receipt/solver path unchanged.
            # A false result can mean a race, cancellation, retirement or DB
            # uncertainty; reconcile the owner later, conservatively paced.
            current=lambda:self.enabled() and self.accounts.owner_current(owner)
            retry=0
            completed=workspace.delegated_tasks.run_once(current)
            failed=not completed
            return completed
        except (sqlite3.Error,TaskError):
            failed=True
            retry=0  # unknown commit: never assume rollback or replay directly
            return False
        finally:
            with self._cv:
                now=self._clock()
                # Pace from completion too: a slow DB operation cannot make
                # the next scan start immediately after it finally returns.
                self._not_before=max(self._not_before,now+HOSTED_MIN_SCAN_SECONDS)
                if failed:
                    self._failures=min(self._failures+1,len(_HOSTED_BACKOFF_SECONDS))
                    self._backoff_until=now+_HOSTED_BACKOFF_SECONDS[self._failures-1]
                else:
                    self._failures=0
                    self._backoff_until=0.0
                if retry is not None and not self._stop.is_set():
                    old=self._hints.get(owner)
                    if old is None and len(self._hints)>=HOSTED_MAX_OWNER_HINTS:
                        self._capacity_bad=True
                    else:
                        self._hints[owner]=now+retry if old is None else min(old,now+retry)
                self._inflight=False
                self._cv.notify_all()

    def start(self):
        with self._cv:
            if self._thread is not None or not self.enabled():
                return
            def loop():
                while not self._stop.is_set():
                    self.tick()
                    with self._cv:
                        if self._stop.is_set():
                            return
                        now=self._clock()
                        deadline=self._deadline(now)
                        self._cv.wait(None if deadline is None else max(0,deadline-now))
            self._thread=Thread(target=loop,daemon=True,name="hosted-delegated-task-pump")
            self._thread.start()

    def stop(self):
        self._stop.set()
        with self._cv:
            self._cv.notify_all()
        if self._thread:
            self._thread.join(1.0)


def notify_owner(pump,owner,*,hosted_only=False):
    """Preserve local wake semantics; hosted hints never query storage here."""
    if isinstance(pump,HostedTaskPump):
        pump.wake(owner)
    elif not hosted_only and pump:
        pump.wake()


def hosted_startup_status(storage_verified,execution_enabled):
    """Fixed nonsecret startup observation, not ongoing persistence proof."""
    return ("hosted-delegated-task-startup storage="+("verified" if storage_verified is True else "unavailable")+
            " execution="+("enabled" if storage_verified is True and execution_enabled is True else "disabled"))
