"""Authenticated, closed reviewed one-shot task endpoint."""
import sqlite3
import json
import re
from contextlib import closing
from time import time
from urllib.parse import parse_qs,urlsplit

from backend import delegated_tasks,storage


def _body(h):
    lengths=h.headers.get_all("Content-Length") or []
    if (len(lengths)!=1 or not re.fullmatch(r"[0-9]{1,4}",lengths[0]) or
            not 0<int(lengths[0])<=2048 or h.headers.get_content_type()!="application/json"
            or h.headers.get_all("Transfer-Encoding") or h.headers.get_all("Content-Encoding")):
        raise delegated_tasks.TaskError("Use a bounded JSON task request.")
    raw=h._read_bounded_body(int(lengths[0]))
    if len(raw)!=int(lengths[0]):
        raise delegated_tasks.TaskError("Incomplete task request.")
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:raise delegated_tasks.TaskError("Duplicate task fields.")
            result[k]=v
        return result
    data=json.loads(raw,object_pairs_hook=unique)
    if type(data) is not dict:
        raise delegated_tasks.TaskError("Use a bounded task object.")
    return data


def _recovery_session_current(accounts,owner,session,policy):
    # Same existing account/session-expiry boundary, but use only the captured
    # durable recovery connector and propagate outage as unavailable instead
    # of conflating a failed DB read with a signed-out account. Account auth,
    # verified workspace context and OAuth gates already run before this API.
    if not policy.ready():raise storage.StorageUnavailable("Durable task recovery unavailable.")
    with closing(policy.connect(accounts.db)) as db:
        result=bool(db.execute("SELECT 1 FROM sessions WHERE digest=? AND owner=? AND expires>?",
                               (session,owner,time())).fetchone())
    if not policy.ready():raise storage.StorageUnavailable("Durable task recovery unavailable.")
    return result


def _recover(h,accounts,owner,session,policy):
    """Recovery-only status or exact cancellation. No dispatch notification."""
    current=lambda:_recovery_session_current(accounts,owner,session,policy)
    mutating=False
    try:
        if h.command=="GET":
            params=parse_qs(urlsplit(h.path).query,keep_blank_values=True)
            if set(params)!={"thread"} or len(params["thread"])!=1 or not delegated_tasks._uuid(params["thread"][0]):
                return h._json(400,{"error":"Choose one ordinary task conversation."})
            target=params["thread"][0]
            if not accounts.allow("delegated-status:"+owner,90):
                return h._json(429,{"error":"Wait before checking another task."})
            if not current():return h._json(409,{"error":"Your workspace session changed."})
            manager=h.chat.delegated_tasks
            generation=manager.state.generation
            result=manager.recover_status(target,generation,policy=policy,session_current=current)
        elif h.command=="POST" and h.path=="/api/delegated-tasks":
            data=_body(h)
            if (set(data)!={"action","taskId","targetThread","generation"} or data.get("action")!="cancel"
                    or not delegated_tasks._uuid(data.get("taskId")) or not delegated_tasks._uuid(data.get("targetThread"))
                    or type(data.get("generation")) is not int):
                return h._json(400,{"error":"Only cancellation of this exact saved task is available while execution is disabled."})
            if not accounts.allow("delegated-task:"+owner,24):
                return h._json(429,{"error":"Wait before another task action."})
            if not current():return h._json(409,{"error":"Your workspace session changed."})
            manager=h.chat.delegated_tasks;generation=data["generation"];mutating=True
            result=manager.recover_cancel(data["taskId"],data["targetThread"],generation,policy=policy,session_current=current)
        else:
            return h._json(405,{"error":"Use a saved task status or exact cancellation request."})
        if manager.state.generation!=generation or not current():
            return h._json(409,{"error":"Your workspace session changed. Recheck the saved task after signing in."})
        return h._json(200,{"enabled":False,"recoveryEnabled":True,"executionEnabled":False,"task":result})
    except delegated_tasks.TaskError as exc:
        return h._json(400,{"error":str(exc)})
    except (ValueError,TypeError,RecursionError):
        return h._json(400,{"error":"Use a valid saved task request."})
    except sqlite3.Error:
        # A commit acknowledgement may be lost. Do not wake a dispatcher,
        # retry a mutation, or fall back to local storage. User rechecks.
        return h._json(503,{"error":("Task cancellation is uncertain. Recheck this saved task manually; no automatic retry. "
            if mutating else "Saved task state is temporarily unavailable. Recheck manually.")})


def handle(h):
    accounts=getattr(h.server,"accounts",None)
    owner=getattr(h,"owner",None);session=getattr(h,"session_id",None)
    if not (accounts and owner and session and len(h.headers.get_all("X-Oxygen-Workspace-Context",[]))==1):
        return h._json(403,{"error":"Open your signed-in workspace for a separate task."})
    pump=getattr(h.server,"delegated_task_pump",None)
    enabled=bool(pump and pump.enabled())
    recovery=getattr(h.server,"delegated_task_recovery",None)
    if not enabled and recovery is not None:
        if getattr(h,"delegated_recovery_auth",None) is not recovery:
            return h._json(503,{"error":"Saved task access is temporarily unavailable. Recheck manually."})
        return _recover(h,accounts,owner,session,recovery)
    current=lambda:accounts.session_current(session,owner)
    if not current():
        return h._json(409,{"error":"Your workspace session changed."})
    if h.command=="GET":
        params=parse_qs(urlsplit(h.path).query,keep_blank_values=True)
        if params and (set(params)!={"thread"} or len(params["thread"])!=1 or not delegated_tasks._uuid(params["thread"][0])):
            return h._json(400,{"error":"Choose an ordinary task conversation."})
        if not enabled:
            return h._json(200,{"enabled":False})
        if not accounts.allow("delegated-status:"+owner,90):
            return h._json(429,{"error":"Wait before checking another task."})
        try:
            result={"enabled":True}
            if params:
                result["task"]=h.chat.delegated_tasks.status(params["thread"][0])
            if not current():return h._json(409,{"error":"Your workspace session changed."})
            return h._json(200,result)
        except sqlite3.Error:
            return h._json(503,{"error":"Task state is temporarily unavailable."})
    if h.command!="POST" or h.path!="/api/delegated-tasks":
        return h._json(405,{"error":"Use a reviewed task request."})
    if not enabled:
        return h._json(503,{"error":"Durable separate tasks are unavailable on this host. Nothing was created."})
    mutating=False
    try:
        data=_body(h)
        action=data.get("action")
        if not accounts.allow("delegated-task:"+owner,24):
            return h._json(429,{"error":"Wait before another task action."})
        manager=h.chat.delegated_tasks
        if type(data.get("generation")) is not int:
            raise delegated_tasks.TaskError("Assistant session changed. Review again.")
        gen=data["generation"]
        if action=="preview":
            if set(data)!={"action","message","sourceThread","requestId","generation"}:
                raise delegated_tasks.TaskError("Use a bounded task review.")
            if type(data["sourceThread"]) is not str:
                raise delegated_tasks.TaskError("Open an active ordinary General chat.")
            result=manager.preview(data["message"],data["sourceThread"],data["requestId"],gen,owner,session)
        elif action=="create":
            if set(data)!={"action","message","sourceThread","requestId","generation","epoch","sourceRevision","digest","expires","proof"} or type(data["sourceThread"]) is not str:
                raise delegated_tasks.TaskError("Review this exact task again.")
            mutating=True
            result=manager.create(message=data["message"],source=data["sourceThread"],request_id=data["requestId"],
                generation=gen,epoch=data["epoch"],revision=data["sourceRevision"],digest=data["digest"],expires=data["expires"],
                proof=data["proof"],owner=owner,session=session,session_current=lambda:current() and pump.enabled())
            delegated_tasks.notify_owner(pump,owner)
        elif action in ("pause","resume","cancel","reset"):
            if set(data)!=( {"action","generation","confirmation"} if action=="reset" else {"action","generation","taskId"} ):
                raise delegated_tasks.TaskError("Choose a reviewed task action.")
            mutating=True
            result=manager.control(action,data.get("taskId"),gen,lambda:current() and pump.enabled(),data.get("confirmation"))
            delegated_tasks.notify_owner(pump,owner)
        else:
            raise delegated_tasks.TaskError("Choose a supported task action.")
        if not current():
            return h._json(409,{"error":"Your workspace session changed. Check your separate chats after signing in."})
        return h._json(200,result)
    except delegated_tasks.TaskError as exc:
        return h._json(400,{"error":str(exc)})
    except (ValueError,TypeError,RecursionError):
        return h._json(400,{"error":"Use a valid reviewed task request."})
    except sqlite3.Error:
        if mutating:
            # The approved mutation may have committed before its ACK was lost.
            # A hosted readback hint is not a second mutation or direct retry.
            delegated_tasks.notify_owner(pump,owner,hosted_only=True)
        return h._json(503,{"error":"Task state is uncertain. Recheck your chats or retry this exact review; do not create another task automatically."})
