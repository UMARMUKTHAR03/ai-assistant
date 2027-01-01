"""Inactive hosted dispatcher: real disposable storage, no hosted connection."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing,redirect_stdout
from io import StringIO
import os
import sys
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import unittest
from unittest.mock import patch
from uuid import uuid4

from app import Chat, MockAdapter
from backend import delegated_tasks as t, storage, tool_registry
from backend.accounts import Accounts, workspace_context
from tests import test_accounts
from tests.test_delegated_tasks import COMMAND


class Clock:
    def __init__(self):
        self.now=0.0
    def __call__(self):
        return self.now
    def advance(self,seconds):
        self.now+=seconds


class Recorder:
    """Count actual connection opens and SQL verb attempts, no values."""
    def __init__(self,connect):
        self.real=connect
        self.counts=Counter()
    def connect(self,path):
        self.counts["opens"]+=1
        raw=self.real(path)
        counts=self.counts
        class Counted:
            def execute(self,sql,args=()):
                counts[sql.lstrip().split()[0].upper()]+=1
                return raw.execute(sql,args)
            def close(self):
                return raw.close()
            def __enter__(self):
                raw.__enter__()
                return self
            def __exit__(self,*args):
                return raw.__exit__(*args)
            def __getattr__(self,key):
                return getattr(raw,key)
        return Counted()


class DispatcherTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.clock=Clock()
        self.enterContext(patch("backend.research._public_read",side_effect=AssertionError("No public lookup")))
        self.enterContext(patch.object(MockAdapter,"reply",side_effect=AssertionError("No model")))
        self.real_connect=storage.connect

    def accounts(self,count=1,folder=None):
        accounts=Accounts(folder or self.root,lambda path:Chat(path,MockAdapter()))
        owners=[f"{i+1:032x}" for i in range(count)]
        with closing(storage.connect(accounts.db)) as db,db:
            for i,owner in enumerate(owners):
                db.execute("INSERT INTO accounts(id,email,name,salt,password_hash,created) VALUES(?,?,?,?,?,?)",
                    (owner,f"fixture-{i}@example.test","Synthetic",b"",b"",0))
        accounts.resume()
        return accounts,owners

    def pump(self,accounts,allowed=lambda:True):
        pump=t.HostedTaskPump(accounts,allowed,clock=self.clock)
        self.addCleanup(pump.stop)
        return pump

    def create(self,accounts,owner,message=COMMAND):
        m=accounts.workspace(owner).delegated_tasks
        rid=str(uuid4());gen=m.state.generation
        r=m.preview(message,"__draft__",rid,gen,owner,"synthetic-session")
        kwargs=dict(message=message,source="__draft__",request_id=rid,generation=gen,
            epoch=r["epoch"],revision=r["sourceRevision"],digest=r["digest"],expires=r["expires"],proof=r["proof"],
            owner=owner,session="synthetic-session",session_current=lambda:True)
        return m,m.create(**kwargs),kwargs

    def rows(self,m,target):
        with closing(storage.connect(m.state.database)) as db:
            return db.execute("SELECT role,content FROM messages WHERE thread_id=? ORDER BY id",(target,)).fetchall()

    def assert_result(self,m,created):
        self.assertEqual(m.status(created["threadId"])["state"],"completed")
        rows=self.rows(m,created["threadId"])
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0][0],"user")
        self.assertIn("x = 4",rows[1][1])

    def test_no_owners_and_readiness_false_zero_db_work(self):
        empty,_=self.accounts(0)
        pump=self.pump(empty)
        rec=Recorder(storage.connect)
        with patch.object(storage,"connect",rec.connect):
            self.assertFalse(pump.tick())
            for _ in range(1000):
                self.assertFalse(pump.wake("f"*32))
                self.assertFalse(pump.tick())
            self.assertEqual(rec.counts,Counter())
            self.assertIsNone(pump._deadline(self.clock()))
        real,owners=self.accounts(1,self.root/"disabled")
        disabled=self.pump(real,lambda:False)
        with patch.object(storage,"connect",rec.connect):
            disabled.start()
            self.assertIsNone(disabled._thread)
            for _ in range(1000):
                self.assertFalse(disabled.wake(owners[0]))
                self.assertFalse(disabled.tick())
        self.assertEqual(rec.counts,Counter())

    def test_fifty_empty_owners_paced_read_only_then_zero_work(self):
        accounts,owners=self.accounts(50)
        pump=self.pump(accounts);rec=Recorder(storage.connect)
        with patch.object(storage,"connect",rec.connect):
            for i in range(50):
                self.assertFalse(pump.tick())
                self.assertEqual(rec.counts["opens"],2*(i+1))  # registry + workspace
                self.assertEqual(rec.counts["SELECT"],2*(i+1))
                self.assertEqual(rec.counts["BEGIN"],0)
                for _ in range(4):self.assertFalse(pump.tick())
                self.clock.advance(t.HOSTED_MIN_SCAN_SECONDS)
            self.assertEqual(len(pump._hints),0)
            for _ in range(1000):
                self.clock.advance(60)
                self.assertFalse(pump.tick())
            self.assertEqual(rec.counts,Counter(opens=100,SELECT=100))
        self.assertEqual(len(owners),50)

    def test_wake_burst_fairness_and_rolling_hour_no_bypass(self):
        accounts,owners=self.accounts(3);pump=self.pump(accounts)
        rec=Recorder(storage.connect)
        with patch.object(storage,"connect",rec.connect):
            self.assertFalse(pump.tick())
            # The first owner floods; startup's other two owners stay ahead.
            for _ in range(1000):
                self.assertTrue(pump.wake(owners[0]))
                self.assertFalse(pump.tick())
            self.assertEqual(rec.counts["opens"],2)
            self.assertEqual(list(pump._hints),[owners[1],owners[2],owners[0]])
            for owner in (owners[1],owners[2],owners[0]):
                self.clock.advance(t.HOSTED_MIN_SCAN_SECONDS)
                self.assertFalse(pump.tick())
                self.assertNotIn(owner,pump._hints)
            now=4
            while now<t.HOSTED_MAX_SCANS_PER_HOUR:
                self.clock.advance(t.HOSTED_MIN_SCAN_SECONDS)
                pump.wake(owners[0])
                self.assertFalse(pump.tick());now+=1
            opened=rec.counts["opens"]
            self.assertEqual(opened,2*t.HOSTED_MAX_SCANS_PER_HOUR)
            self.clock.advance(t.HOSTED_MIN_SCAN_SECONDS)
            for _ in range(1000):
                pump.wake(owners[0]);self.assertFalse(pump.tick())
            self.assertEqual(rec.counts["opens"],opened)
            self.clock.advance(3600-self.clock())
            self.assertFalse(pump.tick())
            self.assertEqual(rec.counts["opens"],opened+2)

    def test_wake_during_probe_is_not_lost(self):
        accounts,owners=self.accounts();owner=owners[0]
        pump=self.pump(accounts);m=accounts.workspace(owner).delegated_tasks
        read=m.hosted_due_delay;read_done=Event();release=Event()
        def overlap():
            value=read()
            read_done.set()
            if not release.wait(5):
                raise AssertionError("Synthetic readback race did not resolve")
            return value
        with patch.object(m,"hosted_due_delay",side_effect=overlap),ThreadPoolExecutor(1) as pool:
            future=pool.submit(pump.tick)
            try:
                self.assertTrue(read_done.wait(5))
                # Concurrent real mutation after the dispatcher's empty read:
                # the newer coalesced owner hint must not be erased.
                self.create(accounts,owner)
                self.assertTrue(pump.wake(owner))
            finally:
                release.set()
            self.assertFalse(future.result(timeout=5))
        self.assertIn(owner,pump._hints)
        self.clock.advance(t.HOSTED_MIN_SCAN_SECONDS)
        self.assertTrue(pump.tick())
        tasks=[x for x in m.state.list_conversations() if x.get("delegatedTask")]
        self.assertEqual(len(tasks),1)
        self.assert_result(m,{"threadId":tasks[0]["id"]})

    def test_new_known_owner_after_idle_adopted_and_retired_owner_not_scanned(self):
        accounts,_=self.accounts(0);pump=self.pump(accounts)
        self.assertFalse(pump.tick())
        owner="1"*32
        with closing(storage.connect(accounts.db)) as db,db:
            db.execute("INSERT INTO accounts(id,email,name,salt,password_hash,created) VALUES(?,?,?,?,?,?)",
                (owner,"later-fixture@example.test","Synthetic",b"",b"",0))
        accounts.workspace(owner)
        m,created,_=self.create(accounts,owner)
        self.assertTrue(pump.wake(owner));self.assertTrue(pump.tick())
        self.assert_result(m,created)
        # A cached workspace is not enough: actual registry owner must exist.
        with closing(storage.connect(accounts.db)) as db,db:
            db.execute("DELETE FROM accounts WHERE id=?",(owner,))
        self.clock.advance(15);rec=Recorder(storage.connect)
        with patch.object(storage,"connect",rec.connect):
            self.assertFalse(pump.tick())
            self.assertEqual(rec.counts,Counter(opens=1,SELECT=1))
        self.assertEqual(len(pump._hints),0)

    def test_global_and_individual_pause_probes_read_only(self):
        accounts,owners=self.accounts();owner=owners[0];pump=self.pump(accounts)
        m,created,_=self.create(accounts,owner)
        m.state.change({"action":"pause"})
        rec=Recorder(storage.connect)
        with patch.object(storage,"connect",rec.connect):
            self.assertFalse(pump.tick())
            self.assertEqual(rec.counts,Counter(opens=2,SELECT=2))
            self.assertFalse(pump.tick())
        m.control("pause",created["id"],m.state.generation,lambda:True)
        m.state.change({"action":"resume"})
        pump.wake(owner);self.clock.advance(t.HOSTED_MIN_SCAN_SECONDS)
        rec=Recorder(storage.connect)
        with patch.object(storage,"connect",rec.connect):
            self.assertFalse(pump.tick())
            self.assertEqual(rec.counts,Counter(opens=2,SELECT=2))
        self.assertEqual(m.status(created["threadId"])["state"],"paused")
        m.control("resume",created["id"],m.state.generation,lambda:True)
        pump.wake(owner);self.clock.advance(t.HOSTED_MIN_SCAN_SECONDS)
        self.assertTrue(pump.tick())
        self.assert_result(m,created)

    def test_restart_future_lease_and_expiry_fencing(self):
        accounts,owners=self.accounts();owner=owners[0]
        m,created,_=self.create(accounts,owner)
        claim=m.claim(lambda:True)
        self.assertIsNotNone(claim)
        # Actual durable workspace DB reopened as on process restart.
        reopened=Accounts(self.root,lambda path:Chat(path,MockAdapter()));reopened.resume()
        pump=self.pump(reopened)
        fresh=reopened.workspace(owner).delegated_tasks
        rec=Recorder(storage.connect)
        with patch.object(storage,"connect",rec.connect):
            self.assertFalse(pump.tick())
            self.assertEqual(rec.counts,Counter(opens=2,SELECT=2))
        self.assertGreater(pump._hints[owner],self.clock())
        with closing(storage.connect(fresh.state.database)) as db,db:
            db.execute("UPDATE delegated_tasks SET lease_until=0 WHERE task_id=?",(claim.task_id,))
        self.clock.advance(t.LEASE_SECONDS+1)
        self.assertTrue(pump.tick())
        result=tool_registry.execute(tool_registry.prepare(t.CAPABILITY,claim.text),
            tool_registry.TurnScope(claim.target,claim.task_id,"General"),current=lambda:True)
        self.assertFalse(m.finish(claim,result,lambda:True))
        self.assert_result(fresh,created)

    def test_registry_unavailable_global_backoff_and_recovery_no_fallback(self):
        accounts,owners=self.accounts(2);pump=self.pump(accounts)
        rec=Recorder(storage.connect)
        attempts=[]
        def unavailable(path):
            attempts.append(Path(path).name=="accounts.sqlite3")
            raise storage.StorageUnavailable("Synthetic unavailable")
        with patch.object(storage,"connect",unavailable):
            self.assertFalse(pump.tick())
            self.assertEqual(attempts,[True])
            for _ in range(1000):
                pump.wake(owners[0]);pump.wake(owners[1]);self.assertFalse(pump.tick())
            self.clock.advance(29);self.assertFalse(pump.tick());self.assertEqual(len(attempts),1)
            self.clock.advance(1);self.assertFalse(pump.tick());self.assertEqual(len(attempts),2)
            self.clock.advance(59);self.assertFalse(pump.tick());self.assertEqual(len(attempts),2)
        self.clock.advance(1)
        with patch.object(storage,"connect",rec.connect):
            self.assertFalse(pump.tick())
            self.assertEqual(rec.counts,Counter(opens=2,SELECT=2))
        self.assertEqual(pump._failures,0)

    def test_owner_storage_probe_failure_never_claims(self):
        accounts,owners=self.accounts();owner=owners[0];pump=self.pump(accounts)
        m,created,_=self.create(accounts,owner)
        real=storage.connect;attempts=[]
        def unavailable(path):
            attempts.append(Path(path)==m.state.database)
            if attempts[-1]:
                raise storage.StorageUnavailable("Synthetic owner storage unavailable")
            return real(path)
        with patch.object(storage,"connect",unavailable),patch.object(m,"claim",side_effect=AssertionError("No claim after unavailable probe")):
            self.assertFalse(pump.tick())
            self.assertEqual(attempts,[False,True])
            for _ in range(1000):
                pump.wake(owner);self.assertFalse(pump.tick())
            self.assertEqual(attempts,[False,True])
        self.assertEqual(m.status(created["threadId"])["state"],"queued")
        self.clock.advance(30);self.assertTrue(pump.tick());self.assert_result(m,created)

    def test_result_commit_acknowledgment_lost_readback_no_duplicate(self):
        accounts,owners=self.accounts();owner=owners[0];pump=self.pump(accounts)
        m,created,_=self.create(accounts,owner);finish=m.finish;real=storage.connect
        class CommitLost(storage.Connection):
            def commit(self):
                super().commit()
                raise sqlite3.OperationalError("Synthetic lost acknowledgment")
        def lost(*a):
            with patch.object(storage,"connect",lambda path:CommitLost(real(path)) if Path(path)==m.state.database else real(path)):
                return finish(*a)
        with patch.object(m,"finish",side_effect=lost):
            self.assertFalse(pump.tick())
        self.assert_result(m,created)
        self.assertIn(owner,pump._hints)
        self.assertEqual(pump._failures,1)
        self.clock.advance(30);rec=Recorder(storage.connect)
        with patch.object(storage,"connect",rec.connect):
            self.assertFalse(pump.tick())
            self.assertEqual(rec.counts,Counter(opens=2,SELECT=2))
        self.assertEqual(len(pump._hints),0)
        self.assert_result(m,created)

    def test_actual_direct_libsql_idle_and_competing_dispatchers(self):
        try:
            import libsql
        except ImportError:
            self.fail("Pinned staged libSQL driver required for verification")
        driver=lambda path:storage.Connection(libsql.connect(database=str(path)))
        with patch.object(storage,"connect",driver):
            accounts,owners=self.accounts();owner=owners[0]
            pump=self.pump(accounts);rec=Recorder(storage.connect)
            with patch.object(storage,"connect",rec.connect):
                self.assertFalse(pump.tick())
                self.assertEqual(rec.counts,Counter(opens=2,SELECT=2))
                self.assertFalse(pump.tick())
            m,created,_=self.create(accounts,owner)
            pump.wake(owner);self.clock.advance(15)
            other=Accounts(self.root,lambda path:Chat(path,MockAdapter()));other.resume()
            p2=self.pump(other);barrier=Barrier(2)
            def compete(p):
                barrier.wait(timeout=5)
                return p.tick()
            with ThreadPoolExecutor(2) as pool:
                outcomes=list(pool.map(compete,(pump,p2)))
            self.assertEqual(sum(outcomes),1)
            self.assert_result(m,created)
            self.assert_result(other.workspace(owner).delegated_tasks,created)

    def test_actual_condition_wait_coalesces_repeated_wakes(self):
        accounts,owners=self.accounts();owner=owners[0];pump=self.pump(accounts)
        rec=Recorder(storage.connect);ready=Event();calls=[];tick=pump.tick
        def observed_tick():
            result=tick();calls.append(result);ready.set()
            return result
        with patch.object(storage,"connect",rec.connect),patch.object(pump,"tick",side_effect=observed_tick):
            pump.start()
            self.assertTrue(ready.wait(5))
            for _ in range(1000):
                self.assertTrue(pump.wake(owner))
            # The real dispatcher thread is parked behind monotonic pacing.
            # Same-owner duplicate notification cannot create a spin loop.
            Event().wait(0.1)
            pump.stop()
            self.assertEqual(rec.counts,Counter(opens=2,SELECT=2))
            self.assertLessEqual(len(calls),3)
            self.assertFalse(pump._thread.is_alive())

    def test_startup_enum_no_secrets_and_local_wake_unchanged(self):
        self.assertEqual(t.hosted_startup_status(True,True),"hosted-delegated-task-startup storage=verified execution=enabled")
        self.assertEqual(t.hosted_startup_status(True,False),"hosted-delegated-task-startup storage=verified execution=disabled")
        self.assertEqual(t.hosted_startup_status("synthetic-secret",True),"hosted-delegated-task-startup storage=unavailable execution=disabled")
        accounts,_=self.accounts(0)
        local=t.TaskPump(accounts,lambda:True)
        with patch.object(local,"wake") as wake:
            t.notify_owner(local,"synthetic",hosted_only=True)
            wake.assert_not_called()
            t.notify_owner(local,"synthetic")
            wake.assert_called_once_with()

    def test_slow_probe_still_has_minimum_post_completion_gap(self):
        accounts,owners=self.accounts();pump=self.pump(accounts);owner=owners[0]
        m=accounts.workspace(owner).delegated_tasks;real=m.hosted_due_delay
        def slow():
            self.clock.advance(90)
            return real()
        with patch.object(m,"hosted_due_delay",side_effect=slow):
            self.assertFalse(pump.tick())
        pump.wake(owner);rec=Recorder(storage.connect)
        with patch.object(storage,"connect",rec.connect):
            self.clock.advance(14);self.assertFalse(pump.tick());self.assertEqual(rec.counts,Counter())
            self.clock.advance(1);self.assertFalse(pump.tick());self.assertEqual(rec.counts,Counter(opens=2,SELECT=2))

    def test_actual_verified_startup_flag_off_selects_inactive_hosted_path(self):
        from app import main,ThreadingHTTPServer
        out=StringIO();seen=[]
        def serve(server):
            seen.append(server.delegated_task_pump)
            self.assertIsInstance(seen[-1],t.HostedTaskPump)
            self.assertFalse(seen[-1].enabled())
            self.assertIsNone(seen[-1]._thread)
        # Synthetic startup booleans only: actual DB stays disposable SQLite,
        # no libSQL router, service, production storage or activation claim.
        with patch.dict(os.environ,{},clear=True),patch.object(sys,"argv",["app.py","--accounts","--host","127.0.0.1",
                "--port","0","--data-dir",str(self.root/"synthetic-startup")]),patch.object(storage,"configure"),patch.object(storage,"verify_startup"),patch.object(storage,"remote_enabled",return_value=True),patch.object(storage,"production_ready",return_value=True),patch.object(ThreadingHTTPServer,"serve_forever",serve),redirect_stdout(out):
            main()
        self.assertEqual(len(seen),1)
        self.assertEqual([l for l in out.getvalue().splitlines() if l.startswith("hosted-delegated-task-startup")],
            ["hosted-delegated-task-startup storage=verified execution=disabled"])

    def test_actual_failed_startup_emits_fixed_enum_once(self):
        from app import main
        out=StringIO()
        with patch.dict(os.environ,{},clear=True),patch.object(sys,"argv",["app.py","--accounts","--host","127.0.0.1",
                "--data-dir",str(self.root/"unused")]),patch.object(storage,"configure",side_effect=storage.StorageUnavailable("Synthetic private detail")),redirect_stdout(out):
            with self.assertRaises(storage.StorageUnavailable):
                main()
        self.assertEqual(out.getvalue().splitlines(),["hosted-delegated-task-startup storage=unavailable execution=disabled"])


class ActualEndpointTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def test_actual_readiness_false_denies_admission(self):
        self.signup(self.a,"DispatchDisabledFixture")
        self.a.headers["X-Oxygen-Workspace-Context"]=workspace_context(self.a.cookies["bot_session"])
        self.assertEqual(self.a.get("/api/conversations").status_code,200)
        pump=t.HostedTaskPump(self.accounts,lambda:False,clock=Clock())
        self.server.delegated_task_pump=pump;self.addCleanup(pump.stop)
        self.assertEqual(self.a.get("/api/delegated-tasks").json(),{"enabled":False})
        payload={"action":"preview","message":COMMAND,"sourceThread":"__draft__","requestId":str(uuid4()),"generation":0}
        self.assertEqual(self.a.post("/api/delegated-tasks",json=payload).status_code,503)
        self.assertFalse(pump.tick());self.assertFalse(pump._hints)
        self.assertEqual([c["id"] for c in self.accounts.workspaces_snapshot()[0][1].state.list_conversations()],["dot"])

    def test_actual_lost_create_ack_and_global_resume_hint(self):
        self.signup(self.a,"DispatchFixture")
        self.a.headers["X-Oxygen-Workspace-Context"]=workspace_context(self.a.cookies["bot_session"])
        # Registration itself does not instantiate the private workspace.
        # Open the actual signed-in conversation endpoint first.
        self.assertEqual(self.a.get("/api/conversations").status_code,200)
        owner,workspace=self.accounts.workspaces_snapshot()[0]
        m=workspace.delegated_tasks
        clock=Clock()
        pump=t.HostedTaskPump(self.accounts,lambda:True,clock=clock)
        self.server.delegated_task_pump=pump;self.addCleanup(pump.stop)
        self.assertFalse(pump.tick())
        payload={"action":"preview","message":COMMAND,"sourceThread":"__draft__","requestId":str(uuid4()),"generation":0}
        review=self.a.post("/api/delegated-tasks",json=payload)
        self.assertEqual(review.status_code,200,review.text)
        proof=review.json();proof.pop("text")
        confirm=payload|proof|{"action":"create"}
        real=storage.connect;create=m.create
        class CommitLost(storage.Connection):
            def commit(self):
                super().commit()
                raise sqlite3.OperationalError("Synthetic lost acknowledgment")
        def lost(**kwargs):
            with patch.object(storage,"connect",lambda path:CommitLost(real(path)) if Path(path)==m.state.database else real(path)):
                return create(**kwargs)
        with patch.object(m,"create",side_effect=lost):
            response=self.a.post("/api/delegated-tasks",json=confirm)
        self.assertEqual(response.status_code,503)
        self.assertIn(owner,pump._hints)
        tasks=[x for x in m.state.list_conversations() if x.get("delegatedTask")]
        self.assertEqual(len(tasks),1);tid=tasks[0]["id"]
        paused=self.a.post("/api/profile",json={"action":"pause"})
        self.assertEqual(paused.status_code,200,paused.text)
        clock.advance(15);self.assertFalse(pump.tick())
        self.assertEqual(len(pump._hints),0)
        self.assertEqual(self.a.post("/api/profile",json={"action":"resume"}).status_code,200)
        self.assertIn(owner,pump._hints)
        clock.advance(15);self.assertTrue(pump.tick())
        # Exact lost review replay only after the pump's real completion.
        self.assertEqual(self.a.post("/api/delegated-tasks",json=confirm).status_code,400)
        again=self.a.post("/api/delegated-tasks",json=confirm|{"generation":m.state.generation})
        self.assertEqual(again.status_code,200,again.text)
        self.assertEqual(again.json()["threadId"],tid)
        history=self.a.get("/api/history",params={"thread":tid,"route":"1"})
        self.assertEqual(history.status_code,200)
        self.assertEqual(len(history.json()["messages"]),2)
        self.assertIn("x = 4",history.json()["messages"][-1]["content"])


if __name__=="__main__":unittest.main()
