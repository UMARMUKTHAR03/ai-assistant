"""Ordinary shared text app-ledger availability; synthetic native TLS fixture."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
import os,re,secrets,sqlite3,ssl,subprocess,time,sys
from playwright.sync_api import expect,sync_playwright
from app import Chat
from backend.accounts import Accounts,digest
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.providers import HostedPersonalAPI
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from backend.shared_free_text import SharedFreeText
from backend.general_free_text import GeneralFreeText
from tests.browser_workspace_boot_navigation import TLSFixtureServer,Quiet,ROOT
from tests.test_shared_text_capacity import TABLES,seed_rows,HEADER
sys.path.insert(0,str(ROOT/'guest/public-text-backend'))
from guest_api import GuestAPI
from groq_adapter import GroqAdapter,MODEL

HOLD="""()=>{
    const original=window.fetch.bind(window);
    window.capacityHold="";
    window.fetch=(url,options)=>{
        const result=original(url,options),mode=new Headers(options?.headers).get("X-Oxygen-Shared-Text-Status");
        if(mode&&mode===window.capacityHold){
            window.capacityHold="";
            return result.then(response=>new Promise(resolve=>{window.releaseCapacity=()=>{window.releaseCapacity=null;resolve(response);};}));
        }
        return result;
    };
}"""
def promotion_probe(p,ctx,origin,server,owner,other_token,case,posts,checks,allow_synthetic_retry,synthetic_failures,allow_commit,actual_commits,model_calls):
    """Real held first-turn receipt, explicit retry, verified saved scope."""
    field=p.locator('#message');send=p.locator('#send');status=p.locator('#turn-status')
    old_text='Old failed ordinary fixture';edited=' \nPromotion held edited fixture\n '
    p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    deny_recovery_read="""()=>{const real=Storage.prototype.getItem;window.restoreObservedRead=()=>{Storage.prototype.getItem=real;};
      Storage.prototype.getItem=function(k){if(this===sessionStorage&&k==='chattpg.send-recovery.v1')throw new DOMException('Synthetic observed recovery read denied','SecurityError');return real.call(this,k);};}"""
    if case=='promotion-recover':
        # Unknown storage isn't a new blanket ordinary-chat restriction.
        # No held record was ever observed in this isolated page.
        assert not p.evaluate('()=>observedHeldDraftRecovery?.records.length')
        p.evaluate(deny_recovery_read)
    field.fill(old_text);send.click();review=p.get_by_role('dialog',name='Free demo',exact=True)
    expect(review).to_be_visible();allow_synthetic_retry[0]=old_text
    review.get_by_role('button',name='Send message',exact=True).click()
    retry=p.locator('[data-provider-retry]');expect(retry).to_be_visible(timeout=15000)
    assert len(synthetic_failures)==1 and not actual_commits and not model_calls
    if case=='promotion-recover':p.evaluate('()=>window.restoreObservedRead()')
    old_id=synthetic_failures[0][0];card=p.locator(f'[data-pending-turn="{old_id}"]')
    seed_rows(server.accounts,owner,[0,0])
    p.locator('#composer-model-pill').click();menu=p.locator('#configured-model-menu')
    expect(menu.get_by_role('button',name='Qwen · Free demo')).to_be_visible();menu.get_by_role('button',name='Qwen · Free demo').click()
    card.locator('.reply-actions').get_by_role('button',name='Edit',exact=True).click()
    editor=card.get_by_role('textbox',name='Edit message');editor.fill(edited)
    card.get_by_role('button',name='Resubmit',exact=True).click()
    expect(status).to_contain_text('Your unsent edited text can also be recovered')
    expect(editor).to_have_value(edited)
    record=lambda:p.evaluate("id=>readSendRecoveries().find(r=>r.id===id)",old_id)
    original=record();assert original['thread']=='__draft__' and original['heldEdit']==edited and original['text']==old_text
    field.fill(old_text);retry.click();expect(status.get_by_role('button',name='Recheck availability',exact=True)).to_be_visible()
    with sqlite3.connect(server.accounts.db) as db:
        for table in TABLES:db.execute(f'UPDATE {table} SET at=at-3700')
    status.get_by_role('button',name='Recheck availability',exact=True).click()
    expect(status).to_contain_text('Send your draft explicitly when ready',timeout=12000)
    assert not model_calls and not actual_commits
    # A different new request would otherwise promote the generic draft
    # and leave this unrelated, explicitly retained edit under New Chat.
    before_posts=list(posts);before_checks=list(checks)
    for distinct in ('Distinct ordinary fixture','Time in Abu Dhabi'):
        field.fill(distinct);send.click()
        expect(status).to_contain_text('An unsent edit belongs to an earlier failed message')
        expect(field).to_have_value(distinct);expect(editor).to_have_value(edited)
        assert posts==before_posts and checks==before_checks and record()==original
        assert not model_calls and not actual_commits
    # Scope before disclosure or local tool dispatch. A genuine private
    # review/download that does not promote the chat remains available.
    p.locator('#attachments').set_input_files({'name':'private.csv','mimeType':'text/csv','buffer':b'Name,Value\nA,1\n'})
    field.fill('Analyze this CSV');send.click()
    modal=p.get_by_role('dialog',name='Analyze table on device',exact=True)
    expect(modal).to_be_visible();modal.get_by_role('button',name='Cancel',exact=True).click()
    expect(modal).to_have_count(0);p.evaluate('()=>clearAttachments()')
    assert posts==before_posts and checks==before_checks and record()==original
    field.fill(old_text)
    if case in ('promotion-discard','promotion-edit-resubmit','promotion-recover'):
        distinct='Distinct ordinary fixture';field.fill(distinct)
        if case=='promotion-recover':
            # On a genuine return to the draft, the card is no longer
            # live. Its same-owner retained recovery is still explicit.
            p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
            p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
            recovery=p.locator('#send-recovery')
            expect(recovery).to_contain_text('Recover your unsent edited text?')
            assert p.evaluate('()=>pendingTextTurns.size')==0
            observed=p.evaluate('()=>observedHeldDraftRecovery')
            assert set(observed)=={'owner','context','records'} and observed['records']==[{'id':old_id,'at':original['at']}]
            assert edited not in str(observed) and old_text not in str(observed)
            p.evaluate(deny_recovery_read)
            # Real same-owner navigation to other scopes must not attach
            # the known generic receipt or its hold to those conversations.
            from backend import projects
            workspace=dict(server.accounts.workspaces_snapshot())[owner]
            project=projects.mutate(workspace.state,'project-create',{'name':'Synthetic separate project'})['projects'][0]
            unrelated=workspace.state.create_conversation('Synthetic unrelated saved')['id']
            p.evaluate("project=>switchThread('__draft__',{draftProject:project})",project)
            p.wait_for_function("id=>activeThreadId==='__draft__'&&window.draftProjectId===id&&!input.disabled",arg=project['id'])
            expect(recovery).to_be_hidden();assert not p.evaluate('()=>unresolvedHeldDraftPromotion()')
            p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'&&!input.disabled")
            expect(recovery).to_be_hidden();assert not p.evaluate('()=>unresolvedHeldDraftPromotion()')
            p.evaluate('id=>switchThread(id)',unrelated)
            p.wait_for_function("id=>activeThreadId===id&&savedHistoryState==='confirmed'&&!input.disabled",arg=unrelated)
            expect(recovery).to_be_hidden();assert not p.evaluate('()=>unresolvedHeldDraftPromotion()')
            p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!window.draftProjectId&&!input.disabled")
            assert p.evaluate('()=>observedHeldDraftRecovery')==observed
            for unreadable in (distinct,'Time in Abu Dhabi'):
                field.fill(unreadable);send.click()
                expect(status).to_contain_text('An unsent edit belongs to an earlier failed message')
                expect(field).to_have_value(unreadable)
                assert posts==before_posts and checks==before_checks and not model_calls and not actual_commits
                assert p.evaluate('()=>observedHeldDraftRecovery')==observed
            p.evaluate('()=>window.restoreObservedRead()')
            field.fill(distinct);expect(recovery).to_contain_text('Recover your unsent edited text?')
            send.click();expect(status).to_contain_text('An unsent edit belongs to an earlier failed message')
            assert posts==before_posts and checks==before_checks and record()==original
            field.fill('');recovery.get_by_role('button',name='Recover edited text',exact=True).click()
            expect(field).to_have_value(edited);expect(recovery).to_be_hidden()
            assert record() is None and not p.evaluate('()=>observedHeldDraftRecovery?.records.length')
            expected=edited.strip();allow_commit[0]=expected;send.click()
        elif case=='promotion-discard':
            card.get_by_role('button',name='Cancel',exact=True).click()
            assert not record().get('heldEdit')
            expect(field).to_have_value(distinct)
            expected=distinct;allow_commit[0]=expected;send.click()
        else:
            # A real inline Resubmit alone may replace its exact held
            # card. Fail closed if that replacement cannot be secured.
            p.evaluate("""id=>{const set=Storage.prototype.setItem;
                window.restoreReplacementStorage=()=>{Storage.prototype.setItem=set;};
                Storage.prototype.setItem=function(k,v){if(this===sessionStorage&&k==='chattpg.send-recovery.v1'&&
                  !JSON.parse(v).some(r=>r.id===id))throw new DOMException('Synthetic replacement write denied','QuotaExceededError');
                  return set.call(this,k,v);};}""",old_id)
            card.get_by_role('button',name='Resubmit',exact=True).click()
            expect(status).to_contain_text('Could not secure the edited replacement')
            expect(editor).to_have_value(edited);expect(field).to_have_value(distinct)
            assert record()==original and posts==before_posts and checks==before_checks
            p.evaluate('()=>window.restoreReplacementStorage()')
            expected=edited.strip();allow_commit[0]=expected
            card.get_by_role('button',name='Resubmit',exact=True).click()
        p.wait_for_function("a=>savedRouteId(activeThreadId)&&!activeSendingTurn()&&visibleMessages.some(m=>m.role==='user'&&m.content===a)&&visibleMessages.some(m=>m.role==='assistant'&&m.content==='Synthetic original committed')",arg=expected,timeout=20000)
        saved=p.evaluate('()=>activeThreadId');assert saved!='__draft__' and len(actual_commits)==1
        new_id=actual_commits[0][0];assert new_id!=old_id and actual_commits==[(new_id,expected)] and model_calls==[expected]
        assert not any(r.get('heldEdit') for r in p.evaluate('()=>readSendRecoveries()'))
        field.fill('');after_posts=list(posts)
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
        assert not p.evaluate('()=>Boolean(currentSendRecovery()?.heldEdit)') and posts==after_posts
        expect(field).to_have_value('')
        print(f'PASS {case}: distinct ordinary/local promotion held before dispatch; exact explicit resolution then one fresh receipt, no retained text in unrelated New Chat',flush=True)
        return
    native_storage="""(arg)=>{const real=Storage.prototype.setItem;window.restorePromotionStorage=()=>{Storage.prototype.setItem=real;};
        Storage.prototype.setItem=function(k,v){if(this===sessionStorage&&k==="chattpg.send-recovery.v1"){
          let row;try{row=JSON.parse(v).find(x=>x.id===arg.id&&x.heldEdit)}catch{}
          if(row&&(arg.phase==="quarantine"?row.heldEditPendingPromotion===true:row.thread!=="__draft__"))throw new DOMException("Synthetic recovery write denied","QuotaExceededError");
        }return real.call(this,k,v);};}"""
    before_posts=list(posts);before_checks=list(checks)
    if case=='promotion':
        # Real attempted pre-dispatch storage denial: no old-ID network
        # request until the held edit has been secured in the same session.
        # Storage read denial is not treated as an absence of the known
        # live-card held edit, nor does it authorize the old-ID retry.
        p.evaluate("""()=>{const real=Storage.prototype.getItem;window.restorePromotionRead=()=>{Storage.prototype.getItem=real;};
            Storage.prototype.getItem=function(k){if(this===sessionStorage&&k==="chattpg.send-recovery.v1")throw new DOMException("Synthetic recovery read denied","SecurityError");return real.call(this,k);};}""")
        retry.click();expect(status).to_contain_text('Could not secure the unsent edit before retrying')
        assert posts==before_posts and checks==before_checks and not actual_commits and not model_calls
        expect(editor).to_have_value(edited)
        p.evaluate('()=>window.restorePromotionRead()');assert record()['heldEdit']==edited
        p.evaluate(native_storage,{'id':old_id,'phase':'quarantine'})
        retry.click();expect(status).to_contain_text('Could not secure the unsent edit before retrying')
        assert posts==before_posts and checks==before_checks and not actual_commits and not model_calls
        expect(editor).to_have_value(edited);assert not record().get('heldEditPendingPromotion')
        p.evaluate('()=>window.restorePromotionStorage()')
        # A separately attempted failed retry keeps the old card and exact
        # unsent edit recoverable from its own Edit UI; never from New Chat.
        allow_synthetic_retry[0]=old_text;retry.click();expect(retry).to_be_visible(timeout=15000)
        assert len(synthetic_failures)==2 and synthetic_failures[0]==synthetic_failures[1]
        assert record()['heldEditPendingPromotion'] is True and record()['heldEdit']==edited
        card.locator('.reply-actions').get_by_role('button',name='Edit',exact=True).click()
        expect(card.get_by_role('textbox',name='Edit message')).to_have_value(edited)
    elif case=='promotion-write-failure':
        p.evaluate(native_storage,{'id':old_id,'phase':'rebind'})
    elif case=='promotion-read-failure':
        # Allow pre-dispatch quarantine to be durably written, then deny
        # access to this existing recovery key until actual commit returns.
        p.evaluate("""id=>{const get=Storage.prototype.getItem,set=Storage.prototype.setItem;let armed=false;
          window.restorePromotionRead=()=>{Storage.prototype.getItem=get;Storage.prototype.setItem=set;};
          Storage.prototype.setItem=function(k,v){const result=set.call(this,k,v);
            if(this===sessionStorage&&k==="chattpg.send-recovery.v1"&&JSON.parse(v).some(r=>r.id===id&&r.heldEditPendingPromotion===true))armed=true;return result;};
          Storage.prototype.getItem=function(k){if(armed&&this===sessionStorage&&k==="chattpg.send-recovery.v1")throw new DOMException("Synthetic post-dispatch read denied","SecurityError");return get.call(this,k);};}""",old_id)
    # Exactly one explicit old-ID retry is now allowed to reach the actual
    # local authenticated handler. Only its upstream model is mocked.
    expect(field).to_have_value(old_text);allow_commit[0]=old_text
    retry.click()
    p.wait_for_function("()=>savedRouteId(activeThreadId)&&!pendingTextTurns.size&&visibleMessages.some(m=>m.content==='Synthetic original committed')",timeout=20000)
    saved=p.evaluate('()=>activeThreadId');assert saved!='__draft__' and actual_commits==[(old_id,old_text)] and model_calls==[old_text]
    expect(card).to_have_count(0);expect(retry).to_have_count(0)
    if case=='promotion-read-failure':
        expect(status).to_contain_text('The original reply completed')
        p.evaluate('()=>window.restorePromotionRead()')
    got=record();assert got['id']==old_id and got['heldEdit']==edited and got['text']==old_text and got['at']==original['at']
    if case in ('promotion-write-failure','promotion-read-failure'):
        expect(status).to_contain_text('The original reply completed')
        assert got['thread']=='__draft__' and got['heldEditPendingPromotion'] is True
        if case=='promotion-write-failure':p.evaluate('()=>window.restorePromotionStorage()')
    else:
        assert got['thread']==saved and 'heldEditPendingPromotion' not in got
    # The exact saved response owns the original receipt. The edit has never
    # been transmitted. No second automatic request on promotion or navigation.
    workspace=dict(server.accounts.workspaces_snapshot())[owner]
    wrong=workspace.state.create_conversation('Unrelated synthetic thread')['id']
    field.fill('');after_posts=list(posts)
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    expect(p.locator('#send-recovery')).to_be_hidden();assert p.evaluate('()=>currentSendRecovery()===null')
    p.evaluate('id=>switchThread(id)',wrong);p.wait_for_function("id=>activeThreadId===id&&savedHistoryState==='confirmed'",arg=wrong)
    expect(p.locator('#send-recovery')).to_be_hidden();assert p.evaluate('()=>currentSendRecovery()===null')
    p.evaluate('id=>switchThread(id)',saved);p.wait_for_function("id=>activeThreadId===id&&savedHistoryState==='confirmed'",arg=saved)
    expect(field).to_have_value('');recovery=p.locator('#send-recovery')
    expect(recovery).to_contain_text('Recover your unsent edited text?')
    assert p.evaluate('()=>currentSendRecovery()?.heldEdit')==edited and posts==after_posts
    if case=='promotion-account':
        # Same tab/storage, actual replacement owner: no old draft or
        # recovered text may be made available to the new account.
        ctx.add_cookies([{'name':'bot_session','value':other_token,'url':origin,'secure':True,'httpOnly':True}])
        p.goto(origin+'/?thread='+saved,wait_until='domcontentloaded')
        p.wait_for_function("()=>window.account?.email==='different@example.org'&&workspaceStatusResolved")
        expect(recovery).to_be_hidden();expect(field).to_have_value('')
        assert p.evaluate("()=>!readSendRecoveries().length") and posts==after_posts
    else:
        recovery.get_by_role('button',name='Recover edited text',exact=True).click();expect(field).to_have_value(edited)
        expect(recovery).to_be_hidden();assert posts==after_posts and record() is None
    print(f'PASS {case}: actual original receipt promotion, held edit exact/TTL, separate saved-thread recovery, unrelated draft/thread/account isolation, no duplicate/automatic send',flush=True)


def exercise(browser,width,height,case):
    with TemporaryDirectory() as tmp:
        path=Path(tmp)
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-keyout',str(path/'tls.key'),'-out',str(path/'tls.crt')],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(path/'tls.crt',path/'tls.key')
        server=TLSFixtureServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())),tls)
        server.accounts=Accounts(path/'data',lambda p:Chat(p,MockAdapter()))
        origin=server.accounts.origin=f'https://127.0.0.1:{server.server_port}'
        server.local_personal_keys=False;server.hosted_verified_text_api=None
        server.hosted_personal_api=HostedPersonalAPI(origin,'first@example.org')
        project='fixture-project';server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/'public-preview-dist'),exchange=None,origin=origin)
        server.oxygen_unified.signup_exchange=SimpleNamespace(project=project,extended_sessions=True,verify_workspace_session=lambda *_:None)
        api=GuestAPI(origin,provider=GroqAdapter('synthetic-server-key'),trusted_https_proxy=True);server.oxygen_unified.guest_api=api
        NativeFirebaseExchange.initialize(server.accounts.db)
        token='v2.'+secrets.token_hex(32);session=digest(token);owner='0'*31+'2';now=int(time.time())
        other_token='v2.'+secrets.token_hex(32);other_session=digest(other_token);other_owner='0'*31+'3'
        with sqlite3.connect(server.accounts.db) as db:
            db.execute('CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)')
            for uid,account,session_id in ((owner,'other',session),(other_owner,'different',other_session)):
                db.execute('INSERT INTO accounts VALUES(?,?,?,?,?,?)',(uid,account+'@example.org',account,b'',b'',now))
                db.execute('INSERT INTO sessions VALUES(?,?,?)',(session_id,uid,now+3600))
                db.execute('INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)',(project,account,uid))
                db.execute('INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)',(session_id,project,account,now-1,0))
        env={'BOT_ORIGIN':origin,'OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS':'first@example.org',**{flag:'1' for flag in ('OXYGEN_SHARED_FREE_TEXT_PILOT','OXYGEN_GENERAL_FREE_TEXT_PILOT','OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED','OXYGEN_GROQ_FREE_PLAN_REVIEWED','OXYGEN_GROQ_NO_SPEND_CONFIRMED','OXYGEN_HOSTED_SHARED_DEMO','OXYGEN_HOSTED_SHARED_DEMO_REVIEWED','OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED')}}
        outside=[];errors=[];posts=[];checks=[];hold_request=[False];held_routes=[];allow_synthetic_retry=[None];synthetic_failures=[]
        allow_commit=[None];actual_commits=[];model_calls=[]
        def synthetic_commit(prompt,turn,progress):
            assert case.startswith('promotion') and len(actual_commits)==1 and not model_calls
            message=prompt[-1]['content'];assert message==actual_commits[0][1]
            model_calls.append(message)
            return {'reply':'Synthetic original committed','model':MODEL}
        ready_storage=[True]
        try:
            with patch('backend.storage.production_ready',side_effect=lambda:ready_storage[0]),patch.object(api.state.provider,'complete',side_effect=synthetic_commit) as model,patch('backend.providers.discover',side_effect=AssertionError('no discovery')) as discover:
                server.shared_free_text=SharedFreeText.from_env(env,server.oxygen_unified,server.accounts)
                general=server.general_free_text=GeneralFreeText.from_env(env,server.oxygen_unified,server.shared_free_text)
                assert general
                if case=='cooldown':seed_rows(server.accounts,owner,[0,0])
                elif case=='daily':seed_rows(server.accounts,owner,[0,0,3700,3700])
                elif case=='unknown':seed_rows(server.accounts,owner,[-999])
                elif case=='null':ready_storage[0]=False
                Thread(target=server.serve_forever,daemon=True).start()
                ctx=browser.new_context(ignore_https_errors=True,service_workers='block',viewport={'width':width,'height':height})
                ctx.add_cookies([{'name':'bot_session','value':token,'url':origin,'secure':True,'httpOnly':True}])
                def guard(r):
                    req=r.request
                    if not req.url.startswith(origin+'/'):outside.append('external');return r.abort()
                    if req.method=='POST':
                        posts.append(req.url.removeprefix(origin))
                        if req.url==origin+'/api/chat' and allow_synthetic_retry[0]:
                            body=req.post_data_json
                            assert body['message']==allow_synthetic_retry[0] and body['sharedDemoCurrentTurn'] is True
                            allow_synthetic_retry[0]=None;synthetic_failures.append((body['requestId'],body['message']))
                            # Test-only interception before request transmission.
                            return r.fulfill(status=503,content_type='application/json',body='{"error":"Synthetic ordinary failure before transmission"}')
                        if req.url==origin+'/api/chat' and allow_commit[0] and case.startswith('promotion'):
                            body=req.post_data_json;assert body['message']==allow_commit[0] and body['sharedDemoCurrentTurn'] is True
                            if case not in ('promotion-edit-resubmit','promotion-recover'):assert 'Promotion held edited fixture' not in str(body)
                            allow_commit[0]=None;actual_commits.append((body['requestId'],body['message']));return r.continue_()
                        if not(req.url.endswith('/api/current-clock') or req.url.endswith('/api/workspace') and req.post_data_json.get('action') in ('list','favorite-state')):return r.abort()
                    mode=req.headers.get(HEADER.lower())
                    if mode:
                        assert req.method=='GET' and req.url==origin+'/api/status'
                        assert req.headers.get('x-oxygen-provider')=='' and req.headers.get('x-oxygen-workspace-context')
                        assert not req.post_data
                        checks.append(mode)
                        if hold_request[0] and mode=='recheck-v1':
                            hold_request[0]=False;held_routes.append(r);return
                    r.continue_()
                ctx.route('**/*',guard);p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(origin,wait_until='domcontentloaded')
                p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&window.sharedDemoSelected()')
                if case.startswith('promotion'):
                    promotion_probe(p,ctx,origin,server,owner,other_token,case,posts,checks,allow_synthetic_retry,synthetic_failures,allow_commit,actual_commits,model_calls)
                    assert model.call_count==1 and not outside and not errors and '/api/attachments' not in posts
                    assert posts.count('/api/chat')==len(synthetic_failures)+1
                    discover.assert_not_called();ctx.close();return
                p.evaluate(HOLD);field=p.locator('#message');send=p.locator('#send');status=p.locator('#turn-status')
                label={'cooldown':'App quota temporarily limited','daily':'App daily limit reached','unknown':'App quota could not be verified','null':'Shared text unavailable for this sign-in'}[case]
                expect(p.locator('#composer-model-label')).to_have_text('Qwen')
                expect(p.locator('#composer-model-pill')).to_have_attribute('title',re.compile(label))
                original='Keep this original private draft'
                field.fill(original);before=list(posts);send.click()
                expect(status).to_contain_text(label);expect(field).to_have_value(original)
                expect(p.get_by_role('dialog',name='Free demo',exact=True)).to_have_count(0)
                assert posts==before and not checks
                # Real unresponded native fetch, not a fake server success.
                # The bounded AbortController must retire the explicit check
                # without retry or dispatch and keep the draft available.
                if case=='unknown':
                    hold_request[0]=True
                    status.get_by_role('button',name='Recheck availability',exact=True).click()
                    expect(status).to_contain_text('Checking shared text app availability')
                    expect(status).to_contain_text('App quota could not be verified',timeout=12000)
                    assert len(held_routes)==1 and checks==['recheck-v1'] and posts==before
                    expect(field).to_have_value(original)
                    assert p.evaluate('()=>sharedTextRecheck===null')
                    # Release the test's held routing callback after the
                    # genuine application AbortController deadline, without
                    # forwarding the canceled request or retrying it.
                    held_routes.pop().abort("aborted")
                check_prefix=list(checks)
                # Existing exact local lane is still independent of app quota.
                field.fill('Time in Abu Dhabi')
                expect(status.get_by_role('button',name='Recheck availability',exact=True)).to_have_count(0)
                expect(send).to_have_attribute('aria-describedby','clock-recipient-description')
                assert checks==check_prefix and posts==before
                send.click()
                p.wait_for_function("()=>!pendingTextTurns.size&&visibleMessages.at(-1)?.content.includes('Abu Dhabi, UAE')")
                assert posts[-1]=='/api/current-clock';assert checks==check_prefix
                field.fill(original);send.click();expect(status).to_contain_text(label)
                if case=='cooldown':
                    # Common local file lane must not inherit the ordinary
                    # quota action, even if the earlier unavailable draft
                    # was never sent. No quota GET or raw model transmission.
                    before_private=list(posts)
                    p.locator('#attachments').set_input_files({'name':'source.csv','mimeType':'text/csv','buffer':b'Name,Value\nA,1\n'})
                    field.fill('Analyze this CSV')
                    expect(status.get_by_role('button',name='Recheck availability',exact=True)).to_have_count(0)
                    expect(send).to_have_attribute('aria-describedby','table-recipient-description')
                    send.click();modal=p.get_by_role('dialog',name='Analyze table on device',exact=True)
                    expect(modal).to_be_visible();modal.get_by_role('button',name='Cancel',exact=True).click();expect(modal).to_have_count(0)
                    assert posts==before_private and checks==check_prefix
                    p.evaluate('()=>clearAttachments()');field.fill(original);send.click();expect(status).to_contain_text(label)
                # Repair only synthetic isolated reservations after the previous real check.
                with sqlite3.connect(server.accounts.db) as db:
                    for table in TABLES:
                        if case=='cooldown':db.execute(f'UPDATE {table} SET at=at-3700')
                        else:db.execute(f'DELETE FROM {table}')
                ready_storage[0]=True
                before=list(posts)
                legacy=p.evaluate('()=>JSON.stringify([window.sharedMain,window.sharedDemoReady(),chatReady,sharedModeScope,sharedConsentIdentity(),window.sharedDemoAudioLocked()])')
                # Real delayed response followed by a draft edit and restore. No
                # stale capacity publication or extra confirmation/read.
                p.evaluate("()=>{window.capacityHold='recheck-v1';}")
                status.get_by_role('button',name='Recheck availability',exact=True).click()
                p.wait_for_function('()=>typeof window.releaseCapacity==="function"')
                field.fill('Changed text');field.fill(original);p.evaluate('()=>window.releaseCapacity()')
                expect(p.locator('#composer-model-pill')).to_have_attribute('title',re.compile(label))
                assert checks==check_prefix+['recheck-v1'] and posts==before
                send.click();expect(status).to_contain_text(label)
                # Actual user click makes exactly two read-only GETs. Adapter
                # status and provider discovery/completion are all forbidden.
                with patch('backend.model.MockAdapter.status',side_effect=AssertionError('no adapter.status during explicit recheck')) as adapter:
                    status.get_by_role('button',name='Recheck availability',exact=True).click()
                    wanted='Send your draft explicitly when ready' if case in ('cooldown','daily') else 'App quota available; refresh the model connection'
                    expect(status).to_contain_text(wanted,timeout=12000)
                    adapter.assert_not_called()
                assert checks==check_prefix+['recheck-v1','recheck-v1','confirm-v1'],checks
                expect(field).to_have_value(original);assert posts==before
                assert p.evaluate('()=>JSON.stringify([window.sharedMain,window.sharedDemoReady(),chatReady,sharedModeScope,sharedConsentIdentity(),window.sharedDemoAudioLocked()])')==legacy
                send.click();review=p.get_by_role('dialog',name='Free demo',exact=True)
                if case in ('cooldown','daily'):
                    expect(review).to_be_visible();review.get_by_role('button',name='Cancel',exact=True).click();expect(review).to_have_count(0)
                else:
                    expect(review).to_have_count(0);expect(status).to_contain_text('refresh the model connection')
                    p.locator('#composer-model-pill').click();menu=p.locator('#configured-model-menu');expect(menu.get_by_role('button',name='Qwen · Free demo')).to_be_visible()
                    menu.get_by_role('button',name='Qwen · Free demo').click()
                    p.wait_for_function('()=>window.sharedDemoReady()');send.click();expect(review).to_be_visible();review.get_by_role('button',name='Cancel',exact=True).click()
                expect(field).to_have_value(original);assert posts==before
                # A failed prior ordinary card must not recreate a quota
                # action for a different current private/computation draft.
                if case=='cooldown':
                    old_text='Old failed ordinary fixture';field.fill(old_text);send.click()
                    expect(review).to_be_visible()
                    allow_synthetic_retry[0]=old_text;review.get_by_role('button',name='Send message',exact=True).click()
                    retry=p.locator('[data-provider-retry]')
                    expect(retry).to_be_visible(timeout=15000);assert len(synthetic_failures)==1
                    with sqlite3.connect(server.accounts.db) as db:
                        for table in TABLES:db.execute(f'DELETE FROM {table}')
                    seed_rows(server.accounts,owner,[0,0])
                    p.locator('#composer-model-pill').click();menu=p.locator('#configured-model-menu');expect(menu.get_by_role('button',name='Qwen · Free demo')).to_be_visible()
                    menu.get_by_role('button',name='Qwen · Free demo').click()
                    old_checks=list(checks);old_posts=list(posts)
                    field.fill('Time in Abu Dhabi');expect(send).to_have_attribute('aria-describedby','clock-recipient-description')
                    retry.click();expect(status).to_contain_text('App quota temporarily limited')
                    expect(status.get_by_role('button',name='Recheck availability',exact=True)).to_have_count(0)
                    expect(field).to_have_value('Time in Abu Dhabi');expect(retry).to_be_visible()
                    assert checks==old_checks and posts==old_posts
                    p.locator('#attachments').set_input_files({'name':'retry-fixture.csv','mimeType':'text/csv','buffer':b'h\n1\n'})
                    p.evaluate('()=>{window.retryLocalSource=selectedFiles[0]}')
                    field.fill('Analyze this CSV');expect(send).to_have_attribute('aria-describedby','table-recipient-description')
                    retry.click();expect(status).to_contain_text('App quota temporarily limited')
                    expect(status.get_by_role('button',name='Recheck availability',exact=True)).to_have_count(0)
                    expect(field).to_have_value('Analyze this CSV');assert p.evaluate('()=>selectedFiles[0]===retryLocalSource')
                    assert checks==old_checks and posts==old_posts;expect(retry).to_be_visible()
                    p.evaluate('()=>clearAttachments()');field.fill(old_text)
                    retry.click();expect(status.get_by_role('button',name='Recheck availability',exact=True)).to_be_visible()
                    with sqlite3.connect(server.accounts.db) as db:
                        for table in TABLES:db.execute(f'UPDATE {table} SET at=at-3700')
                    status.get_by_role('button',name='Recheck availability',exact=True).click()
                    expect(status).to_contain_text('Send your draft explicitly when ready',timeout=12000)
                    assert checks==old_checks+['recheck-v1','confirm-v1'] and posts==old_posts
                    expect(field).to_have_value(old_text);expect(retry).to_be_visible()
                    # Only the next explicit Retry reaches the old route,
                    # retaining its original request/receipt identity.
                    allow_synthetic_retry[0]=old_text;retry.click();expect(retry).to_be_visible(timeout=15000)
                    assert len(synthetic_failures)==2 and synthetic_failures[0]==synthetic_failures[1]
                    expect(field).to_have_value(old_text)
                    # Inline Resubmit under a new actual app cooldown must
                    # not delete the original failed card or unsent edit.
                    with sqlite3.connect(server.accounts.db) as db:
                        for table in TABLES:db.execute(f'DELETE FROM {table}')
                    seed_rows(server.accounts,owner,[0,0])
                    p.locator('#composer-model-pill').click();menu=p.locator('#configured-model-menu');expect(menu.get_by_role('button',name='Qwen · Free demo')).to_be_visible()
                    menu.get_by_role('button',name='Qwen · Free demo').click()
                    field.fill('')
                    old_id=synthetic_failures[0][0];card=p.locator(f'[data-pending-turn="{old_id}"]')
                    card.locator('.reply-actions').get_by_role('button',name='Edit',exact=True).click()
                    editor=card.get_by_role('textbox',name='Edit message');edited=' \nEdited ordinary held fixture\n '
                    editor.fill(edited);before_edit=list(posts);before_check=list(checks)
                    card.get_by_role('button',name='Resubmit',exact=True).click()
                    expect(status).to_contain_text('App quota temporarily limited')
                    expect(status).to_contain_text('Your unsent edited text can also be recovered')
                    expect(status.get_by_role('button',name='Recheck availability',exact=True)).to_have_count(0)
                    expect(editor).to_have_value(edited);expect(card).to_be_visible();expect(field).to_have_value('')
                    assert p.evaluate('id=>pendingTextTurns.get(id)?.message',old_id)==old_text and posts==before_edit and checks==before_check
                    source_thread=p.evaluate('()=>activeThreadId')
                    # Shared demo deliberately hides its Temporary UI.
                    # Exercise the existing real route directly, as the
                    # cross-thread privacy regression fixtures do.
                    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
                    expect(p.locator('#send-recovery')).to_be_hidden();expect(field).to_have_value('')
                    p.evaluate('id=>switchThread(id)',source_thread);p.wait_for_function('id=>activeThreadId===id&&!workspaceThreadHistoryBlocked()',arg=source_thread)
                    recovery=p.locator('#send-recovery');expect(recovery).to_contain_text('Recover your unsent edited text?')
                    expect(field).to_have_value('');recovery.get_by_role('button',name='Recover edited text',exact=True).click()
                    expect(field).to_have_value(edited);expect(recovery).to_be_hidden()
                    assert posts==before_edit and checks==before_check
                    # Explicit fresh Send first holds. Recheck after synthetic
                    # aging, then explicit Send admits the recovered edit with
                    # a fresh call ID, no automatic retry of the old receipt.
                    send.click();expect(status).to_contain_text('App quota temporarily limited')
                    with sqlite3.connect(server.accounts.db) as db:
                        for table in TABLES:db.execute(f'UPDATE {table} SET at=at-3700')
                    status.get_by_role('button',name='Recheck availability',exact=True).click()
                    expect(status).to_contain_text('Send your draft explicitly when ready',timeout=12000)
                    assert posts==before_edit and checks==before_check+['recheck-v1','confirm-v1']
                    allow_synthetic_retry[0]=edited.strip();send.click();expect(retry).to_be_visible(timeout=15000)
                    assert synthetic_failures[2][0]!=old_id and synthetic_failures[2][1]==edited.strip()
                    expect(field).to_have_value('')
                    # Valid admitted inline replacement is still a genuine
                    # new request: retire old failed card only on admission.
                    recovered_id=synthetic_failures[2][0];recovered=p.locator(f'[data-pending-turn="{recovered_id}"]')
                    recovered.locator('.reply-actions').get_by_role('button',name='Edit',exact=True).click()
                    accepted_text='Edited ordinary admitted replacement'
                    recovered.get_by_role('textbox',name='Edit message').fill(accepted_text)
                    allow_synthetic_retry[0]=accepted_text;recovered.get_by_role('button',name='Resubmit',exact=True).click()
                    expect(retry).to_be_visible(timeout=15000);expect(recovered).to_have_count(0)
                    assert len(synthetic_failures)==4 and synthetic_failures[3][0]!=recovered_id and synthetic_failures[3][1]==accepted_text
                    expect(field).to_have_value('')
                    field.fill(original);before=list(posts)
                # A new manual check cannot publish stale eligible capacity
                # when the real session cookie is replaced before confirmation.
                if case=='cooldown':
                    with sqlite3.connect(server.accounts.db) as db:
                        for table in TABLES:db.execute(f'DELETE FROM {table}')
                    seed_rows(server.accounts,owner,[0,0,3700,3700])
                    p.locator('#composer-model-pill').click();menu=p.locator('#configured-model-menu');expect(menu.get_by_role('button',name='Qwen · Free demo')).to_be_visible()
                    menu.get_by_role('button',name='Qwen · Free demo').click();send.click();expect(status).to_contain_text('App daily limit reached')
                    with sqlite3.connect(server.accounts.db) as db:
                        for table in TABLES:db.execute(f'DELETE FROM {table}')
                    p.evaluate("()=>{window.capacityHold='recheck-v1';}")
                    status.get_by_role('button',name='Recheck availability',exact=True).click();p.wait_for_function('()=>typeof window.releaseCapacity==="function"')
                    ctx.add_cookies([{'name':'bot_session','value':other_token,'url':origin,'secure':True,'httpOnly':True}])
                    p.evaluate('()=>window.releaseCapacity()');p.wait_for_function("()=>workspaceSessionBlocked||!sharedTextRecheck")
                    assert not p.evaluate("()=>sharedTextCapacity.kind==='available'") and posts==before
                if case=='daily':
                    # Same owner cookie remains valid; revoke its independent
                    # native registry binding after a real eligible snapshot.
                    seed_rows(server.accounts,owner,[0,0])
                    p.locator('#composer-model-pill').click();menu=p.locator('#configured-model-menu');expect(menu.get_by_role('button',name='Qwen · Free demo')).to_be_visible()
                    menu.get_by_role('button',name='Qwen · Free demo').click();send.click();expect(status).to_contain_text('App quota temporarily limited')
                    with sqlite3.connect(server.accounts.db) as db:
                        for table in TABLES:db.execute(f'DELETE FROM {table}')
                    p.evaluate("()=>{window.capacityHold='recheck-v1';}")
                    status.get_by_role('button',name='Recheck availability',exact=True).click();p.wait_for_function('()=>typeof window.releaseCapacity==="function"')
                    with sqlite3.connect(server.accounts.db) as db:db.execute('DELETE FROM oxygen_verified_workspace_session WHERE digest=?',(session,))
                    p.evaluate('()=>window.releaseCapacity()');expect(status).to_contain_text('Shared text connection needs refresh')
                    expect(field).to_have_value(original)
                    assert not p.evaluate("()=>sharedTextCapacity.kind==='available'") and posts==before
                assert not outside and not errors,(outside,errors)
                assert '/api/attachments' not in posts and posts.count('/api/chat')==len(synthetic_failures)==(4 if case=='cooldown' else 0),posts
                model.assert_not_called();discover.assert_not_called();ctx.close()
                print(f'PASS {width}x{height} {case}: real quota snapshot; one explicit recheck/confirm, draft and legacy/audio preserved, zero provider/upload',flush=True)
        finally:server.shutdown();server.server_close()
if __name__=='__main__':
    with sync_playwright() as p:
        engine=os.getenv('OXYGEN_TEST_ENGINE','chromium')
        browser=getattr(p,engine).launch(**({'executable_path':os.getenv('OXYGEN_TEST_CHROMIUM'),'args':['--disable-background-networking']} if engine=='chromium' else {}))
        for w,h,case in ((1363,936,'cooldown'),(390,844,'daily'),(390,844,'unknown'),(320,720,'null'),(390,844,'promotion'),(390,844,'promotion-write-failure'),(390,844,'promotion-read-failure'),(390,844,'promotion-account'),(390,844,'promotion-discard'),(390,844,'promotion-edit-resubmit'),(390,844,'promotion-recover')):exercise(browser,w,h,case)
        browser.close()
