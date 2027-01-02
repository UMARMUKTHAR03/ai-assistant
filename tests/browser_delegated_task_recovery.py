"""Actual local synthetic hosted-task recovery fixture, never production-ready.
Two browser clients and restarted local account store. No live task activation,
provider/model traffic, dispatch, or storage outside disposable synthetic data.
"""
import os
import secrets
import sqlite3
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Thread
from time import monotonic
from unittest.mock import patch
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend import delegated_tasks as t,storage,tool_registry
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_delegated_task_recovery import FixtureRecovery
from tests.browser_delegated_tasks import COMMAND


def create_server(root,enabled,*,recovery=False):
    adapter=Adapter(False);server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
    server.accounts=Accounts(root,lambda path:Chat(path,adapter));server.local_personal_keys=False
    if recovery:server.accounts.resume();server.delegated_task_recovery=FixtureRecovery()
    server.delegated_task_pump=t.TaskPump(server.accounts,lambda:enabled)
    origin=f'http://127.0.0.1:{server.server_port}';Thread(target=server.serve_forever,daemon=True).start();return server,origin,adapter


def exercise(browser,root,width,engine):
    assert not storage.production_ready();server,origin,adapter=create_server(root,True)
    touch=width==390;he=844 if touch else 936;outside=[];forbidden=[];errors=[];posts=[];gets=[];held=[];hold=[None];fail_history=[None];current_origin=[origin]
    def guard(route):
        req=route.request;u=req.url;here=current_origin[0]
        if not u.startswith(here+'/'):outside.append(u);return route.abort()
        if req.method=='POST' and any(u.endswith(x) for x in ('/api/chat','/api/math-solve','/api/current-clock','/api/attachments','/api/provider','/api/transcribe','/api/tts','/api/skydive','/api/shared-free-text','/api/general-free-text/send')):forbidden.append(u);return route.abort()
        if req.method=='GET' and u.startswith(here+'/api/history?') and fail_history[0] is not None and req.frame.page==fail_history[0]:
            fail_history[0]=None;return route.abort()
        if '/api/delegated-tasks' in u:
            if req.method=='POST':posts.append(req.post_data_json);assert 'x-oxygen-provider' not in req.headers
            if req.method=='GET':
                gets.append(u)
                # Hold exactly the next manual GET from one selected page, not
                # another client's history or any ordinary account request.
                if hold[0] is not None and req.frame.page==hold[0]:hold[0]=None;held.append(route);return
        return route.continue_()
    def context(state=None):
        c=browser.new_context(viewport={'width':width,'height':he},has_touch=touch,is_mobile=touch,service_workers='block',storage_state=state);c.route('**/*',guard);return c
    def page_for(c):
        p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));return p
    tap=lambda loc:loc.tap() if touch else loc.click()
    ctx=context();p=page_for(ctx)
    r=ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic recovery owner','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)});assert r.ok,r.text()
    p.goto(origin,wait_until='domcontentloaded');p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled');field=p.locator('#message');send=p.get_by_role('button',name='Send message',exact=True)
    field.fill(COMMAND);tap(send);d=p.get_by_role('dialog',name='Review separate task');expect(d.get_by_text('Solve 2x+5=13',exact=True)).to_be_visible();tap(d.get_by_role('button',name='Create task',exact=True));expect(d).to_have_count(0)
    p.wait_for_function('()=>activeThreadId!=="__draft__"&&activeThreadId!=="dot"&&delegatedTaskPending()');target=p.evaluate('()=>activeThreadId');owner,workspace=server.accounts.workspaces_snapshot()[0]
    tid=workspace.delegated_tasks.status(target)['id'];claim=workspace.delegated_tasks.claim(lambda:True);assert claim and claim.task_id==tid
    assert workspace.delegated_tasks.status(target)['state']=='running';assert [x['action'] for x in posts]==['preview','create']
    # Persisted running task, stop app and recreate actual local account store.
    # Test fixture policy is injected, real production_ready remains False.
    state=ctx.storage_state();p.close();ctx.close();server.delegated_task_pump.stop();server.shutdown();server.server_close();assert adapter.calls==[]
    server,origin,adapter=create_server(root,False,recovery=True);current_origin[0]=origin;policy=server.delegated_task_recovery;workspace=server.accounts.workspaces_snapshot()[0][1]
    assert workspace.delegated_tasks.status(target)['state']=='running' and not storage.production_ready()
    ctx=context(state);ctx2=context(state);p=page_for(ctx);q=page_for(ctx2)
    card=lambda pg:pg.get_by_role('region',name='Separate task status')
    def open_saved(pg):
        pg.goto(origin+'/?thread='+target,wait_until='domcontentloaded');pg.wait_for_function('id=>activeThreadId===id&&delegatedTaskPending()',arg=target)
        cc=card(pg);expect(cc.get_by_role('status')).to_contain_text('Saved state: running');expect(cc.get_by_role('status')).to_contain_text('Task execution disabled');expect(cc.get_by_role('button',name='Cancel task',exact=True)).to_be_visible();expect(cc.get_by_role('button',name='Recheck task',exact=True)).to_be_visible();expect(cc.get_by_role('button',name='Pause task',exact=True)).to_have_count(0);expect(cc.get_by_role('button',name='Resume task',exact=True)).to_have_count(0);expect(cc.get_by_role('button',name='Reset task records…',exact=True)).to_have_count(0);expect(pg.locator('#message')).to_be_disabled();return cc
    try:
        with patch.object(server.delegated_task_pump,'wake',side_effect=AssertionError('No wake')),patch.object(server.delegated_task_pump,'start',side_effect=AssertionError('No start')),patch.object(server.delegated_task_pump,'tick',side_effect=AssertionError('No dispatch')),patch.object(t.DelegatedTasks,'claim',side_effect=AssertionError('No new claim')),patch.object(t.DelegatedTasks,'run_once',side_effect=AssertionError('No execution')):
            cp=open_saved(p);cq=open_saved(q);before=len(gets);p.wait_for_timeout(3200);assert len(gets)==before,'No idle status timer while recovery-only'
            # Actual delayed manual status fetch times out with no guessed
            # result, unlock, poll or automatic retry. A late old request
            # cannot restore/reveal anything; a new manual check can.
            before=len(gets);hold[0]=p;started=monotonic();tap(cp.get_by_role('button',name='Recheck task',exact=True))
            expect(cp.get_by_role('status')).to_contain_text('Recheck the saved task manually. No automatic retry.',timeout=15000)
            assert monotonic()-started>=7.5 and len(held)==1 and len(gets)==before+1
            expect(p.locator('#message')).to_be_disabled();assert p.evaluate('()=>delegatedTaskPending()')
            try:held.pop().continue_()
            except Exception:pass
            p.wait_for_timeout(1700);assert len(gets)==before+1;expect(cp.get_by_role('status')).to_contain_text('saved state retained')
            tap(cp.get_by_role('button',name='Recheck task',exact=True));expect(cp.get_by_role('button',name='Cancel task',exact=True)).to_be_visible();assert len(gets)==before+2
            # A known unavailable recovery store is not a cancellation or an
            # unlock. One explicit manual check, then another after restoration.
            policy.available=False;tap(cp.get_by_role('button',name='Recheck task',exact=True));expect(cp.get_by_role('status')).to_contain_text('saved state retained');expect(cp.get_by_role('button',name='Cancel task',exact=True)).to_have_count(0);expect(p.locator('#message')).to_be_disabled();assert p.evaluate('()=>delegatedTaskPending()');count=len(gets);p.wait_for_timeout(1700);assert len(gets)==count
            policy.available=True;tap(cp.get_by_role('button',name='Recheck task',exact=True));expect(cp.get_by_role('button',name='Cancel task',exact=True)).to_be_visible();expect(p.locator('#message')).to_be_disabled()
            # Late target-specific response after ordinary thread switch must
            # not repopulate card or block the other normal chat.
            hold[0]=q;tap(cq.get_by_role('button',name='Recheck task',exact=True));until=monotonic()+8
            while not held and monotonic()<until:q.wait_for_timeout(20)
            assert len(held)==1;q.evaluate("()=>switchThread('__draft__')");q.wait_for_function("()=>activeThreadId==='__draft__'&&!delegatedTaskPending()");expect(cq).to_be_hidden()
            try:held.pop().continue_()
            except Exception:pass
            q.wait_for_timeout(300);assert q.evaluate('()=>!delegatedTaskPending()');expect(cq).to_be_hidden();cq=open_saved(q)
            # New browser context switches signed-in owner while a saved-task
            # manual status request is held. Real account context mismatch
            # denies it and cannot reveal old metadata under the new account.
            third=context(state);z=page_for(third);cz=open_saved(z);other=browser.new_context()
            try:
                r=other.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Other synthetic owner','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)});assert r.ok,r.text()
                hold[0]=z;tap(cz.get_by_role('button',name='Recheck task',exact=True));until=monotonic()+8
                while not held and monotonic()<until:z.wait_for_timeout(20)
                assert len(held)==1;third.add_cookies(other.cookies());held.pop().continue_();z.wait_for_function('()=>workspaceSessionBlocked');expect(z.locator('#message')).to_be_disabled()
            finally:other.close();third.close()
            # Delay a lost ACK after an actual durable local terminal commit.
            # The client times out before the server answers; no automatic
            # poll, unlock, retry or guessed result even if work committed.
            real=workspace.delegated_tasks.recover_cancel;committed=Event();release_ack=Event();finished_ack=Event()
            def lose(*args,**kw):
                try:
                    real(*args,**kw);committed.set();assert release_ack.wait(25)
                    raise sqlite3.OperationalError('Synthetic delayed ACK loss')
                finally:finished_ack.set()
            before=len(posts);check_before=len(gets);started=monotonic()
            with patch.object(workspace.delegated_tasks,'recover_cancel',side_effect=lose):
                try:
                    tap(cp.get_by_role('button',name='Cancel task',exact=True));expect(cp.get_by_role('status')).to_contain_text('Cancellation status uncertain',timeout=15000);expect(p.locator('#message')).to_be_disabled()
                    assert monotonic()-started>=7.5 and committed.is_set() and not finished_ack.is_set() and workspace.delegated_tasks.status(target)['state']=='cancelled'
                finally:release_ack.set();assert finished_ack.wait(5)
            assert len(posts)==before+1 and posts[-1]=={'action':'cancel','taskId':tid,'targetThread':target,'generation':0},posts[-1]
            assert len(gets)==check_before and p.evaluate('()=>delegatedTaskPending()')
            p.wait_for_timeout(1700);assert len(posts)==before+1 and len(gets)==check_before
            # Another actual client rechecks first and reloads persisted exact
            # terminal history. First client remains locked until its own check.
            tap(cq.get_by_role('button',name='Recheck task',exact=True));expect(cq.get_by_role('status')).to_contain_text('Saved state: cancelled');expect(q.locator('#message')).to_be_enabled();assert not q.evaluate('()=>delegatedTaskPending()') and q.evaluate('()=>visibleMessages.length')==1
            expect(p.locator('#message')).to_be_disabled()
            # A terminal status alone cannot unlock. Interrupt the real next
            # history reload (not the status response); retain the pending
            # lock and require another explicit manual recheck, never a timer.
            fail_history[0]=p;tap(cp.get_by_role('button',name='Recheck task',exact=True));expect(cp.get_by_role('status')).to_contain_text('Saved task history could not be confirmed');assert fail_history[0] is None
            expect(p.locator('#message')).to_be_disabled();assert p.evaluate('()=>delegatedTaskPending()');count=len(gets);p.wait_for_timeout(1700);assert len(gets)==count
            tap(cp.get_by_role('button',name='Recheck task',exact=True));expect(cp.get_by_role('status')).to_contain_text('Saved state: cancelled');expect(p.locator('#message')).to_be_enabled();assert not p.evaluate('()=>delegatedTaskPending()') and p.evaluate('()=>visibleMessages.length')==1
            assert len(posts)==before+1 and workspace.delegated_tasks.status(target)['state']=='cancelled'
        prepared=tool_registry.prepare(t.CAPABILITY,claim.text);answer=tool_registry.execute(prepared,tool_registry.TurnScope(claim.target,claim.task_id,'General'),current=lambda:True);assert not workspace.delegated_tasks.finish(claim,answer,lambda:True)
        assert not outside and not forbidden and not errors and adapter.calls==[],(outside,forbidden,errors)
        print(f'PASS {engine} {width}: synthetic durable policy only; real persisted restart/two clients, disabled recovery-only status, no idle poll, status deadline/outage retention, thread/owner stale response denial, delayed committed ACK deadline/manual GET, failed terminal-history reload retained lock, verified reload unlock and old fenced claim denied; zero provider/upload/external.',flush=True)
    finally:ctx.close();ctx2.close();server.delegated_task_pump.stop();server.shutdown();server.server_close()


def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        widths={int(x) for x in os.getenv('TASK_RECOVERY_WIDTHS','1363,390').split(',')}
        for engine in os.getenv('TASK_RECOVERY_ENGINE','chromium,webkit').split(','):
            args={'headless':True};custom=os.getenv('OXYGEN_TEST_'+engine.upper())
            if custom:args['executable_path']=custom
            browser=getattr(pw,engine).launch(**args)
            try:
                for width in sorted(widths,reverse=True):exercise(browser,Path(tmp)/(engine+str(width)),width,engine)
            finally:browser.close()
if __name__=='__main__':main()
