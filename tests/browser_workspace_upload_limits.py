"""Signed-in upload caps through actual local UI; simulate only durable capability."""
import os,json,secrets
from pathlib import Path
from functools import partial
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_assistant_controls import ready

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        origin=f'http://127.0.0.1:{srv.server_port}'
        srv.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()));srv.accounts.origin=origin;srv.local_personal_keys=False
        Thread(target=srv.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
            for w,h,durable in ((1363,936,False),(1363,936,True),(390,844,True),(320,568,True)):
                ctx=b.new_context(viewport={'width':w,'height':h},is_mobile=w<672,has_touch=w<672,service_workers='block')
                outside=[];errors=[];writes=[]
                ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else outside.append(r.request.url) or r.abort())
                if durable:
                    # The real account bootstrap normally publishes 25 MiB
                    # here. Simulate the server-advertised existing 1 MiB
                    # durable storage capability without connecting remote DB.
                    def cap(route):
                        res=route.fetch()
                        src=res.text();assert src.startswith('window.account=')
                        account=json.loads(src[len('window.account='):].rstrip(';'))
                        assert account['workspaceUploadMaxBytes']==25*1024*1024
                        account['workspaceUploadMaxBytes']=1024*1024
                        route.fulfill(response=res,body='window.account='+json.dumps(account)+';')
                    ctx.route(origin+'/account.js',cap)
                assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Upload fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(18)}).ok
                p=ctx.new_page();p.set_default_timeout(15000);p.on('pageerror',lambda e:errors.append(str(e)))
                def post(req):
                    if req.method!='POST':return
                    if req.url==origin+'/api/attachments':writes.append('attachment')
                    if req.url==origin+'/api/workspace' and req.post_data_json.get('action') in ('upload','project-file-upload'):writes.append(req.post_data_json['action'])
                p.on('request',post)
                p.goto(origin);ready(p,"window.account && document.querySelector('#message')?.disabled===false")
                assert p.evaluate('window.account.workspaceUploadMaxBytes')==(1024*1024 if durable else 25*1024*1024)
                l=p.locator
                def rail():
                    if w<672 and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):l('#sidebar-toggle').click()
                def side(selector):
                    rail();l(selector).click()
                big={'name':'bound.txt','mimeType':'text/plain','buffer':b'a'*(1024*1024+1)}
                exact={'name':'exact.txt','mimeType':'text/plain','buffer':b'b'*(1024*1024)}
                l('#attachments').set_input_files(big)
                if durable:
                    expect(l('#turn-status')).to_contain_text('1 MiB per file')
                    expect(l('#selected-files > *')).to_have_count(0)
                else:expect(l('#selected-files')).to_contain_text('bound.txt')
                assert not writes
                if durable:
                    l('#attachments').set_input_files(exact);expect(l('#selected-files')).to_contain_text('exact.txt')
                # Keep the ordinary file preview/attach behavior, no automatic send.
                assert not writes
                side('#new-chat-btn')
                side('#sidebar-space-btn');space=l('#space-view');expect(space).to_be_visible()
                space.get_by_role('button',name='Create',exact=True).click()
                alerts=[]
                p.on('dialog',lambda d:(alerts.append(d.message),d.dismiss()))
                with p.expect_file_chooser() as choose:
                    p.get_by_role('dialog',name='Create').get_by_role('button',name='Upload files',exact=True).click()
                choose.value.set_files(big)
                if durable:
                    ready(p,"document.querySelector('#ws-create-picker')===null")
                    for _ in range(100):
                        if alerts:break
                        p.wait_for_timeout(50)
                    assert any('1 MiB per file' in m for m in alerts),alerts
                    assert not writes
                else:
                    expect(space.get_by_role('button',name='bound.txt',exact=True)).to_be_visible()
                    assert writes==['upload']
                data=ctx.request.post(origin+'/api/conversations',headers={'Origin':origin,'X-Oxygen-Workspace-Context':p.evaluate('workspaceSessionContext')},data={'action':'project-create','name':'Upload project'})
                assert data.ok,data.text()
                p.goto(origin);ready(p,"window.account && document.querySelector('#message')?.disabled===false && window.projectCatalog?.length===1")
                rail();project=l('#project-list').get_by_role('button',name='Upload project',exact=True)
                if not project.is_visible():l('#projects-toggle-btn').click()
                project.click();ready(p,"window.draftProject==='Upload project'")
                l('#attach').click();l('#project-files-tool').click()
                dlg=p.get_by_role('dialog',name='Project files — Upload project')
                with p.expect_file_chooser() as choose:dlg.get_by_role('button',name='Upload a project file').click()
                choose.value.set_files(big)
                if durable:
                    expect(dlg.get_by_role('status')).to_contain_text('1 MiB per file')
                    assert not writes
                else:
                    expect(dlg.get_by_role('button',name='Preview bound.txt')).to_be_visible()
                    assert writes==['upload','project-file-upload']
                assert not outside and not errors,(outside,errors)
                print(f'PASS {w}x{h}: '+('synthetic 1 MiB durable signal, exact-boundary attachment and oversize preflight chat/Space/project without upload' if durable else 'actual 25 MiB local signal, >1 MiB chat selection and real local Space/project uploads'),flush=True)
                ctx.close()
            b.close()
        finally:srv.shutdown();srv.server_close()
if __name__=='__main__':
    run()
    from tests.browser_workspace_attachment_ownership import run as check_ownership
    check_ownership()
