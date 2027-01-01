"""Synthetic reviewed algebra task lifecycle, SQLite and direct local libSQL."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
import sqlite3
import hashlib
from unittest.mock import patch
from uuid import uuid4

from app import Chat,MockAdapter
from backend import delegated_tasks as t,storage,tool_registry
from backend.accounts import workspace_context
from tests import test_accounts

COMMAND="Create a separate task: Solve 2x+5=13"
OWNER="synthetic-owner"
SESSION="synthetic-session"


class TaskLifecycleTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"workspace.sqlite3"
        self.chat=Chat(self.path,MockAdapter())
        self.manager=self.chat.delegated_tasks
        self.enterContext(patch.object(self.chat.adapter,"reply",side_effect=AssertionError("No model")))
        self.enterContext(patch("backend.research._public_read",side_effect=AssertionError("No public lookup")))

    def review(self,source="__draft__",message=COMMAND,rid=None):
        rid=rid or str(uuid4());gen=self.chat.state.generation
        r=self.manager.preview(message,source,rid,gen,OWNER,SESSION)
        return dict(message=message,source=source,request_id=rid,generation=gen,epoch=r["epoch"],
                    revision=r["sourceRevision"],digest=r["digest"],expires=r["expires"],proof=r["proof"],
                    owner=OWNER,session=SESSION,session_current=lambda:True)

    def create(self,source="__draft__"):
        payload=self.review(source)
        result=self.manager.create(**payload)
        self.assertFalse(result["replayed"])
        return result,payload

    def query(self,sql,args=()):
        with closing(storage.connect(self.path)) as db:return db.execute(sql,args).fetchall()

    def change_db(self,sql,args=()):
        with closing(storage.connect(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE");db.execute(sql,args)

    def result(self,target):
        return self.query("SELECT role,content FROM messages WHERE thread_id=? ORDER BY id",(target,))

    def valid_result(self,claim):
        prepared=tool_registry.prepare(tool_registry.ALGEBRA,claim.text)
        return tool_registry.execute(prepared,tool_registry.TurnScope(claim.target,claim.task_id,"General"),current=lambda:True)

    def test_review_cancel_exact_replay_and_actual_algebra_thread(self):
        self.review()
        self.assertEqual(self.query("SELECT task_id FROM delegated_tasks"),[])
        self.assertEqual(self.query("SELECT id FROM conversations WHERE id!='dot'"),[])
        created,payload=self.create();tid=created["threadId"]
        self.assertEqual(self.manager.create(**payload),{"id":created["id"],"threadId":tid,"replayed":True})
        self.assertEqual(self.chat.state.conversation_meta(tid)["delegatedTask"]["state"],"queued")
        with self.assertRaises(t.TaskError):self.review(tid)
        with self.assertRaises(Exception):
            self.chat.turn("Solve 3x=9",thread_id=tid)
        self.assertTrue(self.manager.run_once(lambda:True))
        self.assertFalse(self.manager.run_once(lambda:True))
        rows=self.result(tid)
        self.assertEqual(rows[0],("user","Solve 2x+5=13"))
        self.assertIn("x = 4",rows[1][1]);self.assertEqual(len(rows),2)
        receipt=self.query("SELECT terminal,result_message,result_hash FROM delegated_task_receipts")[0]
        self.assertEqual(receipt[0],"completed");self.assertEqual(receipt[2],hashlib.sha256(rows[1][1].encode()).hexdigest())
        self.assertIsNone(self.query("SELECT approved_text FROM delegated_tasks")[0][0])
        self.assertEqual(self.manager.status(tid)["state"],"completed")

    def test_closed_review_and_proof_current_session_generation(self):
        for bad in ("Summarize my history","Create a separate task: visit example.com","Create a separate task: solve x^2=4",
                    "Create a separate task: Solve 2x+5=13 and send it","Create a separate task: Solve 0x=4"):
            with self.subTest(bad=bad),self.assertRaises(t.TaskError):
                self.review(message=bad)
        for source in ("dot","__temp__",str(uuid4())):
            with self.assertRaises(t.TaskError):self.review(source)
        payload=self.review()
        for changes in ({"proof":"0"*64},{"session":"different-session"},{"owner":"other-owner"},
                        {"generation":99},{"message":"Create a separate task: Solve 2x=8"},
                        {"session_current":lambda:False}):
            with self.subTest(changes=changes),self.assertRaises(t.TaskError):self.manager.create(**(payload|changes))
        self.assertEqual(self.query("SELECT task_id FROM delegated_tasks"),[])

    def test_lost_response_replay_restart_and_reboot_epoch(self):
        created,payload=self.create();tid=created["threadId"]
        epoch=payload["epoch"]
        self.chat.state.change({"action":"reboot"})
        self.assertEqual(self.query("SELECT epoch FROM durable_task_policy"),[(epoch,)])
        reopened=Chat(self.path,MockAdapter());manager=reopened.delegated_tasks
        self.assertEqual(manager.create(**(payload|{"generation":reopened.state.generation,"session":"new-session"}))["threadId"],tid)
        self.assertTrue(manager.run_once(lambda:True))
        self.assertEqual(len(self.result(tid)),2)
        # Explicit reset rotates; an old approval cannot recreate a task.
        manager.control("reset",None,reopened.state.generation,lambda:True,confirmation="RESET TASKS")
        self.assertNotEqual(self.query("SELECT epoch FROM durable_task_policy"),[(epoch,)])
        self.assertEqual(len(self.result(tid)),2)
        with self.assertRaises(t.TaskError):manager.create(**(payload|{"generation":reopened.state.generation}))

    def test_competing_claims_expired_fence_and_no_duplicate_commit(self):
        created,_=self.create()
        m2=Chat(self.path,MockAdapter()).delegated_tasks
        barrier=Barrier(2)
        def claim(manager):
            barrier.wait(timeout=5)
            return manager.claim(lambda:True)
        with ThreadPoolExecutor(2) as pool:
            claims=list(pool.map(claim,(self.manager,m2)))
        valid=[c for c in claims if c is not None]
        self.assertEqual(len(valid),1)
        old=valid[0];old_result=self.valid_result(old)
        self.change_db("UPDATE delegated_tasks SET lease_until=0 WHERE task_id=?",(old.task_id,))
        fresh=m2.claim(lambda:True)
        self.assertIsNotNone(fresh);self.assertNotEqual(fresh.token,old.token);self.assertGreater(fresh.fence,old.fence)
        self.assertFalse(self.manager.finish(old,old_result,lambda:True))
        self.assertTrue(m2.finish(fresh,self.valid_result(fresh),lambda:True))
        self.assertFalse(m2.finish(fresh,self.valid_result(fresh),lambda:True))
        self.assertEqual(len(self.result(created["threadId"])),2)

    def test_expired_recovery_bound_and_restart_queued(self):
        created,_=self.create();tid=created["id"]
        for _ in range(t.MAX_EXPIRED_RETRIES+1):
            m=Chat(self.path,MockAdapter()).delegated_tasks
            self.assertIsNotNone(m.claim(lambda:True))
            self.change_db("UPDATE delegated_tasks SET lease_until=0 WHERE task_id=?",(tid,))
        self.assertIsNone(self.manager.claim(lambda:True))
        self.assertEqual(self.manager.status(created["threadId"])["state"],"failed")
        self.assertEqual(len(self.result(created["threadId"])),1)
        self.assertEqual(self.query("SELECT terminal FROM delegated_task_receipts"),[("failed",)])

    def test_pause_cancel_global_pause_and_owner_retirement(self):
        a,_=self.create();b,_=self.create()
        self.manager.control("pause",b["id"],self.chat.state.generation,lambda:True)
        old=self.manager.claim(lambda:True);self.assertEqual(old.task_id,a["id"])
        self.chat.state.change({"action":"pause"})
        self.assertFalse(self.manager.finish(old,self.valid_result(old),lambda:True))
        self.assertIsNone(self.manager.claim(lambda:True))
        self.chat.state.change({"action":"resume"})
        self.assertEqual(self.manager.status(b["threadId"])["state"],"paused")
        fresh=self.manager.claim(lambda:True);self.assertEqual(fresh.task_id,a["id"])
        self.assertFalse(self.manager.finish(fresh,self.valid_result(fresh),lambda:False))
        self.manager.control("cancel",a["id"],self.chat.state.generation,lambda:True)
        self.assertFalse(self.manager.finish(fresh,self.valid_result(fresh),lambda:True))
        self.manager.control("resume",b["id"],self.chat.state.generation,lambda:True)
        self.assertTrue(self.manager.run_once(lambda:True))
        self.assertEqual(len(self.result(a["threadId"])),1)
        self.assertEqual(len(self.result(b["threadId"])),2)

    def test_source_and_target_scope_retirement_tombstones(self):
        for target_side,action in ((False,"delete"),(True,"delete"),(False,"lock"),(True,"archive"),(True,"study"),(False,"move")):
            with self.subTest(target_side=target_side,action=action):
                src=self.chat.state.create_conversation()["id"]
                created,payload=self.create(src)
                target=created["threadId"];side=target if target_side else src
                claim=self.manager.claim(lambda:True)
                self.assertEqual(claim.task_id,created["id"])
                if action=="delete":self.chat.state.delete_conversation(side)
                elif action=="lock":self.chat.state.update_conversation_meta(side,locked=True)
                elif action=="archive":self.chat.state.update_conversation_meta(side,archived=True)
                elif action=="study":self.chat.state.set_study(side,True)
                elif action=="move":self.chat.state.update_conversation_meta(side,space="Other")
                self.assertFalse(self.manager.finish(claim,self.valid_result(claim),lambda:True))
                self.assertEqual(self.query("SELECT state,approved_text FROM delegated_tasks WHERE task_id=?",(created["id"],)),[("cancelled",None)])
                self.assertEqual(self.manager.create(**payload),{"retired":True})
                self.assertNotIn("assistant",[m[0] for m in self.result(target)])

    def test_stale_review_source_and_tampered_target(self):
        src=self.chat.state.create_conversation()["id"]
        payload=self.review(src)
        self.chat.state.update_conversation_meta(src,locked=True)
        self.chat.state.update_conversation_meta(src,locked=False)
        with self.assertRaises(t.TaskError):self.manager.create(**payload)
        created,_=self.create(src)
        claim=self.manager.claim(lambda:True)
        self.change_db("UPDATE messages SET content='tampered' WHERE thread_id=?",(created["threadId"],))
        self.assertFalse(self.manager.finish(claim,self.valid_result(claim),lambda:True))
        self.change_db("UPDATE delegated_tasks SET lease_until=0 WHERE task_id=?",(created["id"],))
        self.assertIsNone(self.manager.claim(lambda:True))
        self.assertEqual(self.manager.status(created["threadId"])["state"],"cancelled")

    def test_data_delete_epoch_and_transaction_rollback(self):
        created,payload=self.create();claim=self.manager.claim(lambda:True)
        epoch=payload["epoch"]
        # A constraint abort after the result insert must roll back output.
        with closing(storage.connect(self.path)) as db,db:
            db.execute("""CREATE TRIGGER fixture_abort BEFORE UPDATE OF terminal ON delegated_task_receipts
                WHEN NEW.terminal='completed' BEGIN SELECT RAISE(ABORT,'fixture'); END""")
        with self.assertRaises(Exception):self.manager.finish(claim,self.valid_result(claim),lambda:True)
        self.assertEqual(len(self.result(created["threadId"])),1)
        self.assertEqual(self.manager.status(created["threadId"])["state"],"running")
        self.chat.state.change({"action":"delete","confirmation":"DELETE"})
        self.assertNotEqual(self.query("SELECT epoch FROM durable_task_policy"),[(epoch,)])
        self.assertEqual(self.query("SELECT task_id FROM delegated_task_receipts"),[])
        self.assertEqual(self.result(created["threadId"]),[])
        self.assertFalse(self.manager.finish(claim,self.valid_result(claim),lambda:True))
        with self.assertRaises(t.TaskError):
            self.manager.create(**(payload|{"generation":self.chat.state.generation}))

    def test_commit_acknowledgment_lost_replay_does_not_duplicate(self):
        payload=self.review()
        real=storage.connect
        class CommitLost(storage.Connection):
            def commit(self):
                super().commit()
                raise sqlite3.OperationalError("synthetic lost commit acknowledgment")
        with patch.object(storage,"connect",lambda p:CommitLost(real(p))):
            with self.assertRaises(sqlite3.Error):self.manager.create(**payload)
        self.assertEqual(len(self.query("SELECT task_id FROM delegated_tasks")),1)
        receipt=self.manager.create(**payload)
        self.assertTrue(receipt["replayed"])
        self.assertTrue(self.manager.run_once(lambda:True))
        self.assertEqual(len(self.result(receipt["threadId"])),2)

    def test_result_commit_acknowledgment_lost_reopen_never_duplicates(self):
        created,_=self.create();claim=self.manager.claim(lambda:True)
        result=self.valid_result(claim)
        real=storage.connect
        class CommitLost(storage.Connection):
            def commit(self):
                super().commit()
                raise sqlite3.OperationalError("synthetic lost result commit acknowledgment")
        with patch.object(storage,"connect",lambda p:CommitLost(real(p))):
            with self.assertRaises(sqlite3.Error):self.manager.finish(claim,result,lambda:True)
        reopened=Chat(self.path,MockAdapter()).delegated_tasks
        self.assertEqual(reopened.status(created["threadId"])["state"],"completed")
        self.assertFalse(reopened.run_once(lambda:True))
        self.assertFalse(reopened.finish(claim,result,lambda:True))
        self.assertEqual(len(self.result(created["threadId"])),2)

    def test_receipt_limit_never_evicts_and_owner_databases_separate(self):
        with patch.object(t,"MAX_RECORDS",1):
            created,payload=self.create()
            self.manager.control("cancel",created["id"],self.chat.state.generation,lambda:True)
            with self.assertRaises(t.TaskError):self.create()
            self.assertTrue(self.manager.create(**payload)["replayed"])
        other=Chat(self.path.parent/"other.sqlite3",MockAdapter()).delegated_tasks
        self.assertIsNone(other.status(created["threadId"]))
        with self.assertRaises(t.TaskError):other.control("cancel",created["id"],0,lambda:True)

    def test_already_staged_direct_local_libsql_atomic_unique_restart(self):
        try:import libsql
        except ImportError:self.fail("Pinned staged libSQL driver required for this verification")
        path=self.path.parent/"direct-libsql.db"
        with patch.object(storage,"connect",lambda p:storage.Connection(libsql.connect(database=str(p)))):
            a=Chat(path,MockAdapter());m=a.delegated_tasks;rid=str(uuid4());review=m.preview(COMMAND,"__draft__",rid,0,OWNER,SESSION)
            kwargs=dict(message=COMMAND,source="__draft__",request_id=rid,generation=0,epoch=review["epoch"],revision=review["sourceRevision"],
                        digest=review["digest"],expires=review["expires"],proof=review["proof"],owner=OWNER,session=SESSION,session_current=lambda:True)
            created=m.create(**kwargs);self.assertTrue(m.create(**kwargs)["replayed"])
            b=Chat(path,MockAdapter()).delegated_tasks
            barrier=Barrier(2)
            def compete(manager):
                barrier.wait(timeout=5)
                try:return manager.claim(lambda:True)
                except sqlite3.Error:return None # bounded DB contention is denial, never a second claim
            with ThreadPoolExecutor(2) as pool:
                claims=[x for x in pool.map(compete,(m,b)) if x is not None]
            self.assertEqual(len(claims),1)
            old=claims[0];result=self.valid_result(old)
            with closing(storage.connect(path)) as db,db:
                db.execute("BEGIN IMMEDIATE");db.execute("UPDATE delegated_tasks SET lease_until=0")
            fresh=b.claim(lambda:True);self.assertIsNotNone(fresh)
            self.assertFalse(m.finish(old,result,lambda:True))
            real=storage.Connection.execute
            def interrupted(conn,sql,args=()):
                if "UPDATE delegated_task_receipts SET terminal='completed'" in sql:
                    raise sqlite3.OperationalError("synthetic rollback")
                return real(conn,sql,args)
            with patch.object(storage.Connection,"execute",interrupted):
                with self.assertRaises(sqlite3.Error):b.finish(fresh,self.valid_result(fresh),lambda:True)
            with closing(storage.connect(path)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM messages WHERE thread_id=?",(created["threadId"],)).fetchone()[0],1)
            self.assertTrue(b.finish(fresh,self.valid_result(fresh),lambda:True))
            self.assertEqual(b.status(created["threadId"])["state"],"completed")
            with closing(storage.connect(path)) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM messages WHERE thread_id=?",(created["threadId"],)).fetchone()[0],2)
                self.assertEqual(db.execute("SELECT terminal FROM delegated_task_receipts").fetchone()[0],"completed")


class TaskHTTPTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def auth(self,client):
        client.headers["X-Oxygen-Workspace-Context"]=workspace_context(client.cookies["bot_session"])

    def test_account_context_readiness_and_actual_endpoint(self):
        self.signup(self.a,"TaskOwner"); self.signup(self.b,"TaskOther")
        self.server.delegated_task_pump=t.TaskPump(self.accounts,lambda:True)
        payload={"action":"preview","message":COMMAND,"sourceThread":"__draft__","requestId":str(uuid4()),"generation":0}
        self.assertEqual(self.a.post("/api/delegated-tasks",json=payload).status_code,403)
        self.auth(self.a);self.auth(self.b)
        with patch.object(self.server.delegated_task_pump,"allowed",return_value=False):
            self.assertEqual(self.a.post("/api/delegated-tasks",json=payload).status_code,503)
        duplicate=self.a.post("/api/delegated-tasks",content=b'{"action":"preview","action":"create"}',headers={"Content-Type":"application/json"})
        self.assertEqual(duplicate.status_code,400)
        review=self.a.post("/api/delegated-tasks",json=payload)
        self.assertEqual(review.status_code,200,review.text)
        proof=review.json();proof.pop("text")
        confirm=payload|proof|{"action":"create"}
        denied=self.b.post("/api/delegated-tasks",json=confirm)
        self.assertEqual(denied.status_code,400)
        create=self.a.post("/api/delegated-tasks",json=confirm)
        self.assertEqual(create.status_code,200,create.text)
        tid=create.json()["threadId"]
        self.assertEqual(self.a.post("/api/delegated-tasks",json=confirm).json()["threadId"],tid)
        altered=payload|{"message":"Create a separate task: Solve 2x=10"}
        second=self.a.post("/api/delegated-tasks",json=altered).json();second.pop("text")
        self.assertEqual(self.a.post("/api/delegated-tasks",json=altered|second|{"action":"create"}).status_code,400)
        self.assertIsNone(self.b.get("/api/delegated-tasks",params={"thread":tid}).json()["task"])
        self.assertEqual(self.b.get("/api/history",params={"thread":tid,"route":"1"}).status_code,404)
        self.assertEqual(self.b.post("/api/delegated-tasks",json={"action":"cancel","taskId":create.json()["id"],"generation":0}).status_code,400)
        self.assertTrue(self.server.delegated_task_pump.tick())
        history=self.a.get("/api/history",params={"thread":tid,"route":"1"}).json()
        self.assertEqual(len(history["messages"]),2);self.assertIn("x = 4",history["messages"][-1]["content"])
        self.assertEqual(history["conversationMeta"]["delegatedTask"]["state"],"completed")
