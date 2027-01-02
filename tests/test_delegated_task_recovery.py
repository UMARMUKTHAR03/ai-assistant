"""Synthetic pre-existing hosted tasks, recovery-only policy; no production activation.
Direct local SQLite and staged libSQL plus actual local account HTTP. No real
remote accounts, provider, source, execution activation or network lookup.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from types import SimpleNamespace
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4
from app import Chat,MockAdapter
from backend import delegated_tasks as t,storage
from backend.accounts import workspace_context
from tests import test_accounts,test_delegated_tasks as old

class FixtureRecovery:
    """Explicit synthetic connector, never claim a production-ready router."""
    def __init__(self,connector=sqlite3.connect):self.connector=connector;self.available=True;self.calls=[];self.opened=[]
    def ready(self):return self.available
    def connect(self,path):
        self.calls.append(Path(path).name)
        if not self.ready():raise storage.StorageUnavailable('Synthetic storage offline.')
        conn=self.connector(path);self.opened.append(Path(path).name);return conn

class PolicyTests(unittest.TestCase):
    def test_exact_explicit_off_non_ephemeral_and_no_local_fallback(self):
        self.assertFalse(storage.production_ready());self.assertIsNone(t.hosted_recovery_policy(True,object(),{'OXYGEN_DELEGATED_TASKS_APPROVED':'0'}))
        router=SimpleNamespace(production=True,ready=True,connect=lambda path:None)
        # Control-flow stubs only, not a real remotely verified store.
        with patch.object(storage,'_router',router):
            env={'OXYGEN_DELEGATED_TASKS_APPROVED':'0'};p=t.hosted_recovery_policy(True,object(),env);self.assertIsNotNone(p);self.assertTrue(p.ready())
            for cfg in ({},{'OXYGEN_DELEGATED_TASKS_APPROVED':'1'},{'OXYGEN_DELEGATED_TASKS_APPROVED':'false'},{'OXYGEN_DELEGATED_TASKS_APPROVED':'0','BOT_EPHEMERAL':'1'}):
                self.assertIsNone(t.hosted_recovery_policy(True,object(),cfg))
            self.assertIsNone(t.hosted_recovery_policy(False,object(),env));self.assertIsNone(t.hosted_recovery_policy(True,None,env))
            env['OXYGEN_DELEGATED_TASKS_APPROVED']='1';self.assertFalse(p.ready());env['OXYGEN_DELEGATED_TASKS_APPROVED']='0';router.ready=False;self.assertFalse(p.ready());self.assertIsNone(t.hosted_recovery_policy(True,object(),env))
        self.assertFalse(storage.production_ready())
        with patch.object(sqlite3,'connect',side_effect=AssertionError('No local fallback')):
            with self.assertRaises(storage.StorageUnavailable):storage.connect_durable_ready('would-be-local.sqlite3')
        closed=[];conn=SimpleNamespace(close=lambda:closed.append(True));router=SimpleNamespace(production=True,ready=True)
        def lose(path):storage._router=None;return conn
        router.connect=lose
        with patch.object(storage,'_router',router),patch.object(sqlite3,'connect',side_effect=AssertionError('No local fallback after capture')):
            with self.assertRaises(storage.StorageUnavailable):storage.connect_durable_ready('would-be-local.sqlite3')
        self.assertEqual(closed,[True]);self.assertFalse(storage.production_ready())

    def test_request_connector_nested_reset_exception_and_thread_isolation(self):
        sentinel,inner=object(),object();self.assertFalse(storage.recovery_connection_active())
        with storage.task_recovery_connection_scope(lambda path:sentinel):
            self.assertTrue(storage.recovery_connection_active());self.assertIs(storage.connect('not-opened'),sentinel)
            with self.assertRaises(RuntimeError):
                with storage.task_recovery_connection_scope(lambda path:inner):
                    self.assertIs(storage.connect('not-opened'),inner);raise RuntimeError('synthetic unwind')
            self.assertIs(storage.connect('not-opened'),sentinel)
            # Thread context is independent, never globally patch generic storage.
            with ThreadPoolExecutor(1) as pool:self.assertFalse(pool.submit(storage.recovery_connection_active).result())
        self.assertFalse(storage.recovery_connection_active())
        barrier=Barrier(2)
        def compete(x):
            with storage.task_recovery_connection_scope(lambda path:x):
                barrier.wait(timeout=5);return storage.connect('not-opened')
        with ThreadPoolExecutor(2) as pool:self.assertEqual(list(pool.map(compete,(sentinel,inner))),[sentinel,inner])
        self.assertFalse(storage.recovery_connection_active())

class ManagerTests(unittest.TestCase):
    setUp=old.TaskLifecycleTests.setUp
    review=old.TaskLifecycleTests.review
    create=old.TaskLifecycleTests.create
    query=old.TaskLifecycleTests.query
    change_db=old.TaskLifecycleTests.change_db
    valid_result=old.TaskLifecycleTests.valid_result
    result=old.TaskLifecycleTests.result
    def snapshot(self,tid):return self.query('SELECT state,fence,approved_text,lease_token,lease_until,result_message FROM delegated_tasks WHERE task_id=?',(tid,)),self.query('SELECT terminal,retired,result_message FROM delegated_task_receipts WHERE task_id=?',(tid,))
    def test_exact_cancel_active_and_terminal_read_only_replay(self):
        self.assertFalse(storage.production_ready());policy=FixtureRecovery()
        for state in ('queued','paused','running','completed','failed'):
            created,_=self.create();tid,target=created['id'],created['threadId'];claim=None
            if state=='paused':self.manager.control('pause',tid,0,lambda:True)
            elif state in ('running','completed','failed'):
                claim=self.manager.claim(lambda:True);self.assertEqual(claim.task_id,tid)
                if state=='completed':self.assertTrue(self.manager.finish(claim,self.valid_result(claim),lambda:True))
                elif state=='failed':self.assertFalse(self.manager.finish(claim,None,lambda:True))
            prior=self.snapshot(tid)
            with patch.object(t,'metadata',side_effect=AssertionError('No owner scan')):
                meta=self.manager.recover_status(target,0,policy=policy,session_current=lambda:True);self.assertEqual(meta['state'],state);self.assertEqual(set(meta),{'id','state','reason','globalPaused'})
                final=self.manager.recover_cancel(tid,target,0,policy=policy,session_current=lambda:True)
                self.assertEqual(final['state'],'cancelled' if state in t.ACTIVE else state)
                settled=self.snapshot(tid)
                self.assertEqual(self.manager.recover_cancel(tid,target,0,policy=policy,session_current=lambda:True),final)
                self.assertEqual(self.snapshot(tid),settled)
            if state in t.ACTIVE:
                self.assertEqual(settled[0][0],('cancelled',prior[0][0][1]+1,None,None,None,None));self.assertEqual(settled[1],[('cancelled',0,None)])
                self.assertEqual(len(self.result(target)),1)
            else:self.assertEqual(settled,prior)
            if state=='running':self.assertFalse(self.manager.finish(claim,self.valid_result(claim),lambda:True));self.assertEqual(self.snapshot(tid),settled)

    def test_target_receipt_eligibility_generation_and_unavailable_no_mutation(self):
        p=FixtureRecovery();c,_=self.create();tid,target=c['id'],c['threadId'];old_row=self.snapshot(tid)
        for t2,g in ((str(uuid4()),0),(target,99)):
            with self.assertRaises(t.TaskError):self.manager.recover_cancel(tid,t2,g,policy=p,session_current=lambda:True)
            self.assertEqual(self.snapshot(tid),old_row)
        # Changed target message invalidates _eligible and must not retire it.
        self.change_db("UPDATE messages SET content='changed' WHERE thread_id=?",(target,))
        with self.assertRaises(t.TaskError):self.manager.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)
        self.assertEqual(self.snapshot(tid),old_row)
        self.change_db("UPDATE conversations SET locked=1 WHERE id=?",(target,));self.assertIsNone(self.manager.recover_status(target,0,policy=p,session_current=lambda:True))
        with self.assertRaises(t.TaskError):self.manager.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)
        self.change_db('UPDATE conversations SET locked=0 WHERE id=?',(target,));self.change_db("UPDATE delegated_task_receipts SET digest='changed' WHERE task_id=?",(tid,));self.assertIsNone(self.manager.recover_status(target,0,policy=p,session_current=lambda:True))
        with self.assertRaises(t.TaskError):self.manager.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)
        self.assertEqual(self.snapshot(tid),old_row);p.available=False
        with self.assertRaises(storage.StorageUnavailable):self.manager.recover_status(target,0,policy=p,session_current=lambda:True)
        with self.assertRaises(storage.StorageUnavailable):self.manager.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)
        self.assertEqual(self.snapshot(tid),old_row)

    def test_mid_transition_outage_rolls_back_no_partial_receipt(self):
        p=FixtureRecovery();c,_=self.create();tid,target=c["id"],c["threadId"];claim=self.manager.claim(lambda:True);before=self.snapshot(tid)
        real=t._terminal
        def fail(*args,**kw):real(*args,**kw);raise storage.StorageUnavailable("Synthetic interruption before commit.")
        with patch.object(t,"_terminal",side_effect=fail):
            with self.assertRaises(storage.StorageUnavailable):self.manager.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)
        self.assertEqual(self.snapshot(tid),before);self.assertEqual(len(self.result(target)),1)
        # Policy/session readiness lost after eligibility but before write.
        checks=[]
        def lose():
            checks.append(True)
            if len(checks)>=2:raise storage.StorageUnavailable("Synthetic readiness lost.")
            return True
        with self.assertRaises(storage.StorageUnavailable):self.manager.recover_cancel(tid,target,0,policy=p,session_current=lose)
        self.assertEqual(self.snapshot(tid),before)
        self.assertEqual(self.manager.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)["state"],"cancelled")
        self.assertFalse(self.manager.finish(claim,self.valid_result(claim),lambda:True))

    def test_single_target_metadata_and_commit_race_no_extra_execution(self):
        statements=[]
        def connect(path):
            cn=sqlite3.connect(path);cn.set_trace_callback(statements.append);return cn
        p=FixtureRecovery(connect);c,_=self.create();tid,target=c['id'],c['threadId'];claim=self.manager.claim(lambda:True);answer=self.valid_result(claim)
        meta=self.manager.recover_status(target,0,policy=p,session_current=lambda:True);self.assertEqual(meta['state'],'running')
        self.assertEqual(len(statements),1);self.assertIn('WHERE t.target_thread=',statements[0]);self.assertNotIn('approved_text',statements[0]);self.assertNotIn('lease_token',statements[0])
        other=Chat(self.path,MockAdapter()).delegated_tasks;barrier=Barrier(2)
        def compete(i):
            barrier.wait(timeout=5)
            if i==0:return self.manager.finish(claim,answer,lambda:True)
            return other.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)['state']
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(compete,[0,1]))
        state=other.recover_status(target,0,policy=p,session_current=lambda:True)['state'];self.assertIn(state,('cancelled','completed'));self.assertEqual(results[1],state)
        self.assertEqual(len(self.result(target)),2 if state=='completed' else 1);self.assertEqual(self.snapshot(tid)[1][0][0],state)
        self.assertFalse(self.manager.finish(claim,answer,lambda:True));self.assertEqual(other.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)['state'],state)

    def test_direct_staged_libsql_recovery_and_old_claim_restart(self):
        import libsql
        connector=lambda path:storage.Connection(libsql.connect(database=str(path)))
        p=FixtureRecovery(connector);path=self.path.parent/'direct-recovery.db'
        self.assertFalse(storage.production_ready())
        with patch.object(storage,'connect',connector):
            chat=Chat(path,MockAdapter());manager=chat.delegated_tasks;rid=str(uuid4());r=manager.preview(old.COMMAND,'__draft__',rid,0,old.OWNER,old.SESSION)
            c=manager.create(message=old.COMMAND,source='__draft__',request_id=rid,generation=0,epoch=r['epoch'],revision=r['sourceRevision'],digest=r['digest'],expires=r['expires'],proof=r['proof'],owner=old.OWNER,session=old.SESSION,session_current=lambda:True)
            claim=manager.claim(lambda:True);tid,target=c['id'],c['threadId'];other=Chat(path,MockAdapter()).delegated_tasks
            self.assertEqual(other.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)['state'],'cancelled');self.assertFalse(manager.finish(claim,self.valid_result(claim),lambda:True));reopened=Chat(path,MockAdapter()).delegated_tasks
            self.assertEqual(reopened.recover_cancel(tid,target,0,policy=p,session_current=lambda:True)['state'],'cancelled')
            with closing(connector(path)) as db:self.assertEqual(db.execute('SELECT terminal FROM delegated_task_receipts').fetchall(),[('cancelled',)]);self.assertEqual(db.execute('SELECT count(*) FROM messages').fetchone()[0],1)
        self.assertFalse(storage.production_ready())

class HTTPRecoveryTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    auth=old.TaskHTTPTests.auth
    def start(self):
        self.signup(self.a,'RecoveryOwner');self.signup(self.b,'RecoveryOther');self.auth(self.a);self.auth(self.b)
        self.server.delegated_task_pump=t.TaskPump(self.accounts,lambda:True)
        data={'action':'preview','message':old.COMMAND,'sourceThread':'__draft__','requestId':str(uuid4()),'generation':0}
        r=self.a.post('/api/delegated-tasks',json=data);self.assertEqual(r.status_code,200,r.text);review=r.json();review.pop('text');c=self.a.post('/api/delegated-tasks',json=data|review|{'action':'create'});self.assertEqual(c.status_code,200,c.text)
        # Load the second ordinary workspace while normal account access is
        # enabled. Recovery is not allowed to provision a missing workspace.
        self.assertEqual(self.b.get('/api/conversations').status_code,200)
        self.server.delegated_task_pump.allowed=lambda:False
        self.assertFalse(storage.production_ready());self.policy=FixtureRecovery();self.server.delegated_task_recovery=self.policy
        c=c.json();self.tid,self.target=c['id'],c['threadId'];return c
    def url(self):return '/api/delegated-tasks?thread='+self.target
    def payload(self):return {'action':'cancel','taskId':self.tid,'targetThread':self.target,'generation':0}
    def test_actual_recovery_lost_ack_auth_scope_and_no_wake(self):
        self.start();workspace=self.accounts.workspaces_snapshot()[0][1];real=workspace.delegated_tasks.recover_cancel
        with patch.object(t,'notify_owner',side_effect=AssertionError('No dispatch')),patch.object(t,'metadata',side_effect=AssertionError('No owner scan')),patch.object(t.TaskPump,'wake',side_effect=AssertionError('No wake')),patch.object(t.TaskPump,'tick',side_effect=AssertionError('No tick')),patch.object(t.DelegatedTasks,'claim',side_effect=AssertionError('No claim')),patch.object(t.DelegatedTasks,'run_once',side_effect=AssertionError('No run')),patch.object(self.accounts,'workspaces_snapshot',side_effect=AssertionError('No owner scan')):
            r=self.a.get(self.url());self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json(),{'enabled':False,'recoveryEnabled':True,'executionEnabled':False,'task':{'id':self.tid,'state':'queued','reason':None,'globalPaused':False}})
            self.assertIsNone(self.b.get(self.url()).json()['task']);self.assertEqual(self.b.post('/api/delegated-tasks',json=self.payload()).status_code,400)
            for action in ('preview','create','pause','resume','reset','unknown'):
                self.assertEqual(self.a.post('/api/delegated-tasks',json=self.payload()|{'action':action}).status_code,400)
            self.assertEqual(self.a.post('/api/delegated-tasks',json=self.payload()|{'targetThread':str(uuid4())}).status_code,400);self.assertEqual(self.a.post('/api/delegated-tasks',json=self.payload()|{'generation':99}).status_code,400)
            self.assertEqual(self.a.get('/api/delegated-tasks').status_code,400)
            # Simulated committed cancellation with lost ACK: no implicit retry.
            def lose(*args,**kw):real(*args,**kw);raise sqlite3.OperationalError('Synthetic ACK lost')
            with patch.object(workspace.delegated_tasks,'recover_cancel',side_effect=lose):
                r=self.a.post('/api/delegated-tasks',json=self.payload());self.assertEqual(r.status_code,503,r.text);self.assertIn('uncertain',r.json()['error'])
            r=self.a.get(self.url());self.assertEqual(r.json()['task']['state'],'cancelled')
            self.assertEqual(self.a.post('/api/delegated-tasks',json=self.payload()).json()['task']['state'],'cancelled')
        with closing(storage.connect(workspace.state.database)) as db:
            self.assertEqual(db.execute('SELECT state,fence,approved_text,lease_token,lease_until FROM delegated_tasks WHERE task_id=?',(self.tid,)).fetchone(),('cancelled',1,None,None,None))
            self.assertEqual(db.execute('SELECT terminal FROM delegated_task_receipts WHERE task_id=?',(self.tid,)).fetchone(),('cancelled',))

    def test_recovery_rate_limits_before_lookup_or_mutation(self):
        self.start();workspace=self.accounts.workspaces_snapshot()[0][1];manager=workspace.delegated_tasks
        original=self.accounts.allow
        def limited(key,limit):
            if key.startswith(('delegated-status:','delegated-task:')):
                self.assertEqual(limit,90 if key.startswith('delegated-status:') else 24)
                return False
            return original(key,limit)
        with patch.object(self.accounts,'allow',side_effect=limited),patch.object(manager,'recover_status',side_effect=AssertionError('No task lookup')),patch.object(manager,'recover_cancel',side_effect=AssertionError('No mutation')):
            self.assertEqual(self.a.get(self.url()).status_code,429)
            self.assertEqual(self.a.post('/api/delegated-tasks',json=self.payload()).status_code,429)
        self.assertEqual(manager.status(self.target)['state'],'queued')

    def test_no_cookie_invalid_expired_unavailable_no_lookup_or_provision(self):
        self.start();opened=len(self.policy.opened);self.policy.available=False
        # No-cookie/context denial does not probe an unavailable registry.
        blank=self.client();r=blank.get(self.url());self.assertEqual(r.status_code,401,r.text);self.assertEqual(len(self.policy.opened),opened)
        bad_origin=self.client();bad_origin.headers['Origin']='https://example.invalid';r=bad_origin.post('/api/delegated-tasks',json=self.payload());self.assertEqual(r.status_code,403,r.text);self.assertEqual(len(self.policy.opened),opened)
        r=self.a.get(self.url());self.assertEqual(r.status_code,503,r.text);self.assertEqual(len(self.policy.opened),opened);self.assertNotIn('task',r.json())
        r=self.a.post('/api/delegated-tasks',json=self.payload());self.assertEqual(r.status_code,503,r.text);self.assertEqual(len(self.policy.opened),opened)
        self.policy.available=True
        wrong=self.client();wrong.cookies.set('bot_session','invalid-synthetic');wrong.headers['X-Oxygen-Workspace-Context']=workspace_context('invalid-synthetic');self.assertEqual(wrong.get(self.url()).status_code,401)
        stale=self.client();stale.cookies.update(self.a.cookies);stale.headers['X-Oxygen-Workspace-Context']='wrong';self.assertEqual(stale.get(self.url()).status_code,401)
        workspace=self.accounts.workspaces_snapshot()[0];uid,ws=workspace;self.accounts.workspaces.pop(uid)
        try:
            with patch.object(self.accounts,'factory',side_effect=AssertionError('No new workspace')):
                r=self.a.get(self.url());self.assertEqual(r.status_code,503,r.text)
        finally:self.accounts.workspaces[uid]=ws
        with closing(sqlite3.connect(self.accounts.db)) as db,db:db.execute('UPDATE sessions SET expires=0 WHERE owner=?',(uid,))
        self.assertEqual(self.a.get(self.url()).status_code,401)
        self.assertFalse(storage.recovery_connection_active());self.assertFalse(storage.production_ready())
