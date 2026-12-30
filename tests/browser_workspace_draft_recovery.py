"""Actual durable draft/project routes and scoped recovery; no external provider."""
import json,os,secrets
from pathlib import Path
from functools import partial
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs,urlsplit
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_assistant_controls import ready

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'http://127.0.0.1:{server.server_port}'
        server.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()));server.accounts.origin=origin
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            for w,h in ((1363,936),(390,844),(320,568)):
                ctx=browser.new_context(viewport={'width':w,'height':h},is_mobile=w<672,has_touch=w<672,service_workers='block',reduced_motion='reduce')
                outside=[];errors=[];posts=[]
                ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else outside.append(r.request.url) or r.abort())
                def register(suffix):
                    assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Draft recovery fixture','email':f'draft-{w}-{suffix}@example.test','password':secrets.token_urlsafe(18)}).ok
                register('first')
                p=ctx.new_page();p.set_default_timeout(15000)
                p.on('pageerror',lambda e:errors.append(str(e)))
                p.on('request',lambda r:posts.append(r.post_data_json) if r.url==origin+'/api/chat' and r.method=='POST' else None)
                l=p.locator;editor=l('#message');offer=l('#send-recovery')
                def query():return parse_qs(urlsplit(p.url).query)
                def wait_ready():ready(p,"window.account && document.querySelector('#message')?.disabled===false")
                def go(q=''):
                    p.goto(origin+'/'+q,wait_until='domcontentloaded');wait_ready()
                def reload():
                    p.reload(wait_until='domcontentloaded');wait_ready()
                def rail():
                    if w<672 and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):l('#sidebar-toggle').click()
                def side(selector):
                    rail();l(selector).click()
                def turn(marker):
                    editor.fill(marker);l('#send').click()
                    expect(l('#messages .assistant').last).to_contain_text(marker)
                    ready(p,"pendingTextTurns.size===0 && activeThreadId!=='__draft__'")
                    tid=p.evaluate('activeThreadId')
                    assert query()=={'thread':[tid]},query()
                    return tid
                def projects(action,**kwargs):
                    r=ctx.request.post(origin+'/api/conversations',headers={'Origin':origin,'X-Oxygen-Workspace-Context':p.evaluate('workspaceSessionContext')},data={'action':action,**kwargs})
                    assert r.ok,r.text()
                    return r.json()
                def choose_project(name):
                    rail();ctl=l('#project-list').get_by_role('button',name=name,exact=True)
                    if not ctl.is_visible():l('#projects-toggle-btn').click()
                    ctl.click();ready(p,"window.draftProject==="+json.dumps(name))
                def stored():
                    return p.evaluate("JSON.parse(sessionStorage.getItem('chattpg.send-recovery.v1')||'[]')")
                def fail(marker):
                    def deny(r):
                        if r.request.method=='POST':return r.fulfill(status=503,json={'error':'Synthetic offline interruption'})
                        return r.continue_()
                    p.route('**/api/chat',deny);editor.fill(marker);l('#send').click()
                    expect(l('#messages')).to_contain_text('Synthetic offline interruption')
                    expect(l('#messages').get_by_role('button',name='Retry',exact=False)).to_be_visible()
                    p.unroute('**/api/chat',deny)
                go()
                first='First new reply marker '+str(w);tid=turn(first);reload();expect(l('#messages')).to_contain_text(first)
                assert query()=={'thread':[tid]} and not stored()
                # First-send promotion while another full page is open must
                # preserve that page and restore the same conversation on Back.
                go();side('#sidebar-space-btn');expect(l('#space-view')).to_be_visible();l('#space-view').get_by_role('button',name='Back to chat').click()
                full='Second saved marker '+str(w);tid2=turn(full);side('#sidebar-space-btn')
                assert query().get('thread')==[tid2] and query().get('view')==['space']
                # F9: explicit full-page routes defer private conversation
                # history and leave the hidden composer/capture disabled
                # until the user returns to the actual chat surface.
                p.reload(wait_until='domcontentloaded')
                ready(p,"window.account && chatReady && workspaceStatusResolved")
                expect(l('#space-view')).to_be_visible()
                assert query().get('thread')==[tid2] and query().get('view')==['space']
                assert p.evaluate('activeThreadId')==tid2
                expect(editor).to_be_disabled();expect(l('#mic')).to_be_disabled()
                assert not p.evaluate('canStartWorkspaceCapture()')
                l('#space-view').get_by_role('button',name='Back to chat').click()
                wait_ready()
                expect(l('#messages')).to_contain_text(full)
                print(f'PASS {w}: first send publishes saved URL; reload and full-view Back retain exact reply',flush=True)
                go()
                a,b='Alpha project','Beta project'
                projects('project-create',name=a);projects('project-create',name=b)
                go();wait_ready();ready(p,"window.projectCatalog?.length===2")
                ids={x['name']:x['id'] for x in ctx.request.get(origin+'/api/conversations').json()['projects']}
                editor.fill('General unsent marker')
                choose_project(a);expect(editor).to_have_value('');editor.fill('Alpha unsent marker')
                assert query().get('project')==[ids[a]]
                reload();expect(editor).to_have_value('Alpha unsent marker');assert p.evaluate('window.draftProject')==a
                choose_project(b);expect(editor).to_have_value('');editor.fill('Beta unsent marker')
                choose_project(a);expect(editor).to_have_value('Alpha unsent marker')
                # A transient list failure must retain the project route and
                # block composer/media until the owner-scoped Retry succeeds.
                def reject_list(r):
                    if r.request.method=='GET':return r.fulfill(status=503,json={'error':'Synthetic list outage'})
                    return r.continue_()
                p.route('**/api/conversations',reject_list)
                p.reload(wait_until='domcontentloaded')
                expect(l('#saved-history-status')).to_contain_text('Could not open this project')
                expect(editor).to_be_disabled();expect(l('#mic')).to_be_disabled()
                assert query().get('project')==[ids[a]]
                assert not p.evaluate('canStartWorkspaceCapture()')
                p.unroute('**/api/conversations',reject_list);l('#saved-history-status button').click()
                wait_ready();expect(editor).to_have_value('Alpha unsent marker')
                # Stable UUID, not mutable name, controls draft and destination.
                projects('project-rename',id=ids[a],name='Renamed Alpha')
                reload();expect(editor).to_have_value('Alpha unsent marker');assert p.evaluate('window.draftProject')=='Renamed Alpha'
                fail('Alpha scoped failure');assert len(stored())==1 and stored()[0]['project']==ids[a]
                choose_project(b);expect(offer).to_be_hidden();choose_project('Renamed Alpha')
                expect(offer).to_be_visible();count=len(posts);offer.get_by_role('button',name='Discard').click()
                expect(offer).to_be_hidden();assert not stored() and len(posts)==count
                sent=turn('Alpha saved in intended project')
                row=next(x for x in ctx.request.get(origin+'/api/conversations').json()['conversations'] if x['id']==sent)
                assert row['space']=='Renamed Alpha'
                reload();expect(l('#messages')).to_contain_text('Alpha saved in intended project')
                go();expect(editor).to_have_value('General unsent marker')
                go('?project='+ids[a]);editor.fill('Expiring project draft')
                p.evaluate('''id=>{const k="assistant:"+(window.account.storageKey||window.account.email)+":draft:project:"+id,r=JSON.parse(localStorage.getItem(k));r.at=Date.now()-8*24*60*60*1000;localStorage.setItem(k,JSON.stringify(r))}''',ids[a])
                reload();expect(editor).to_have_value('')
                choose_project(b);expect(editor).to_have_value('Beta unsent marker')
                # Another tab deletes the selected project. No fallback to a
                # General send or another owner's matching project.
                projects('project-delete',id=ids[b],name='General',confirm=True)
                p.reload(wait_until='domcontentloaded')
                expect(l('#saved-history-status')).to_contain_text('Could not open this project')
                expect(editor).to_be_disabled();expect(editor).to_have_value('')
                assert query().get('project')==[ids[b]]
                side('#new-chat-btn');wait_ready();expect(editor).to_have_value('General unsent marker')
                editor.fill('')
                print(f'PASS {w}: General/Alpha/Beta isolated; UUID reload, list failure/retry, rename, actual send destination and deleted route fail closed',flush=True)
                # Pending/failed text is neither an automatic retry nor sent to
                # another provider. Explicit review recovers editable text only.
                go();count=len(posts);fail('Plain failed marker')
                assert len(posts)==count+1 and len(stored())==1 and stored()[0]['text']=='Plain failed marker',(len(posts),count,len(stored()))
                expect(offer).to_be_hidden()
                reload();expect(offer).to_be_visible();expect(editor).to_have_value('')
                assert len(posts)==count+1
                offer.get_by_role('button',name='Recover text').click()
                expect(editor).to_have_value('Plain failed marker');expect(offer).to_be_hidden()
                assert not stored() and len(posts)==count+1
                tid3=turn('Plain failed marker');reload();expect(l('#messages')).to_contain_text('Plain failed marker')
                assert len(posts)==count+2 and not stored()
                # Saved-thread failures only show within their exact route;
                # review can be discarded without any network send.
                go('?thread='+tid3);fail('Saved chat failed marker');assert len(stored())==1
                go();expect(offer).to_be_hidden();go('?thread='+tid3);expect(offer).to_be_visible()
                count=len(posts);offer.get_by_role('button',name='Discard').click()
                expect(offer).to_be_hidden();assert len(posts)==count and not stored()
                # Expired recovery, and Temporary Chat, must not be retained.
                go();fail('Expired recovery marker')
                p.evaluate("()=>{const k='chattpg.send-recovery.v1',rows=JSON.parse(sessionStorage.getItem(k));rows[0].at=Date.now()-31*60*1000;sessionStorage.setItem(k,JSON.stringify(rows))}")
                reload();expect(offer).to_be_hidden();assert not stored()
                l('#temp-chat-btn').click();ready(p,"activeThreadId==='__temp__'")
                fail('Temporary marker');assert not stored()
                go();expect(offer).to_be_hidden()
                l('#attachments').set_input_files({'name':'fixture.txt','mimeType':'text/plain','buffer':b'fixture attachment, never recovery'})
                expect(l('#selected-files')).to_contain_text('fixture.txt')
                fail('Text with attachment');assert not stored()
                go()
                go('?project='+ids[a]);editor.fill('Private first owner project draft')
                go()
                # Same tab/session storage is retired when authenticated owner
                # changes. Neither old recovery nor old project text is visible.
                fail('First owner recovery marker');assert stored()
                old=ids[a];register('second')
                p.goto(origin+'/?project='+old,wait_until='domcontentloaded')
                expect(l('#saved-history-status')).to_contain_text('Could not open this project')
                expect(editor).to_be_disabled();expect(editor).to_have_value('');expect(offer).to_be_hidden();assert not stored()
                side('#new-chat-btn');wait_ready();expect(editor).to_have_value('');expect(offer).to_be_hidden()
                fail('Logout recovery marker');assert stored()
                rail();p.get_by_role("button",name="Account menu",exact=True).click()
                logout=p.locator("#account-menu-panel").get_by_role("button",name="Log out",exact=True)
                logout.click() if w<672 else logout.hover()
                with p.expect_navigation(wait_until='domcontentloaded'):
                    p.locator("#account-submenu-panel").get_by_role("button",name="Log out of this account",exact=True).click()
                assert not p.evaluate("sessionStorage.getItem('chattpg.send-recovery.v1')")
                assert not errors and not outside,(errors,outside)
                print(f'PASS {w}: same-tab recovery requires explicit review, never automatically sends; saved route/discard/expiry/Temporary and replacement-account isolation',flush=True)
                ctx.close()
            browser.close()
        finally:server.shutdown();server.server_close()
if __name__=='__main__':run()
