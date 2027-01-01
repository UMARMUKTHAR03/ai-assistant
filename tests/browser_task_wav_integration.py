"""Actual same-owner pending task boundaries and private pinned WAV review.
Uses original scripted English speech and pre-existing exact public ASR bytes.
No provider, physical microphone, real recording, network download or upload.
"""
import hashlib,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic,sleep
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.delegated_tasks import TaskPump
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_current_clock import Adapter
from tests.browser_delegated_tasks import COMMAND
from tests.browser_private_speech_file import clip,data,sha,EN,CORRECTED
from tests.browser_tinyasr_file import Live,assets,catalog,DIRECT
from tests.browser_text_docx_device import TXT, TXT_LINES, EN as WORD_COMMAND, file as word_file
from tests.browser_csv_xlsx_device import CSV, CSV_GRID, EN as XLSX_COMMAND, file as xlsx_file
from tests.test_text_docx_device import verify_document
from tests.test_csv_xlsx_device import verify_workbook


def exercise(browser,server,origin,engine):
    c=browser.new_context(viewport={'width':390,'height':844},has_touch=True,is_mobile=True,service_workers='block',accept_downloads=True)
    outside,forbidden,posts,workers,errors,downloads=[],[],[],[],[],[]
    raw,_=clip('en')
    def guard(route):
        r=route.request;u=r.url
        if r.method=='GET' and re.fullmatch(re.escape('blob:'+origin+'/')+r'[0-9a-fA-F-]{36}',u):return route.continue_()
        if not u.startswith(origin+'/'):outside.append('external');return route.abort()
        if r.method=='POST':
            posts.append(u.removeprefix(origin))
            if u.endswith('/api/delegated-tasks'):assert 'x-oxygen-provider' not in r.headers
            elif not (u.endswith('/api/workspace') and r.post_data_json.get('action') in {'list','favorite-state'}):forbidden.append(u.removeprefix(origin));return route.abort()
        route.continue_()
    c.route('**/*',guard)
    registration=c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic task WAV QA','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(24)});assert registration.status==200
    def openpage(thread=None):
        p=c.new_page();p.set_default_timeout(20000);p.on('pageerror',lambda e:errors.append(str(e)));p.on('worker',lambda w:workers.append(w.url));p.on('download',lambda d:downloads.append(d.suggested_filename))
        p.goto(origin+('/?thread='+thread if thread else '/'),wait_until='domcontentloaded')
        p.wait_for_function('()=>workspaceStatusResolved&&window.speechFileDraftRoute&&window.prefsReady&&window.delegatedTaskPending')
        if thread:p.wait_for_function('id=>activeThreadId===id&&!workspaceThreadHistoryBlocked()',arg=thread)
        p.evaluate('()=>window.prefsReady');return p
    def select(p):
        # The test simulates an explicitly selected known existing language;
        # no real preference/account/installer is changed outside fixture.
        p.evaluate('()=>{window.prefs.sttEngine="tinyasr";window.prefs.tinyAsrLanguage="en";window.prefs.tinyAsrRememberModel=false;syncSendButton();window.syncAttachmentChoices();}')
        assert p.evaluate('()=>chatReady&&window.tinyAsrSelected()&&window.tinyAsrLanguage()==="en"')
    p=openpage();select(p);field=p.locator('#message');send=p.get_by_role('button',name='Send message',exact=True)
    task=p.get_by_role('dialog',name='Review separate task',exact=True)
    card=p.get_by_role('region',name='Separate task status')
    wav=lambda page:page.get_by_role('dialog',name='Transcribe audio on this device',exact=True)
    def safe_counts():return len(posts),len(workers),len(assets),len(downloads)
    # Task takes route precedence even when a genuine WAV is selected. No
    # task created, model or worker called, nor payload uploaded to provider.
    p.locator('#attachments').set_input_files(data('fixture.wav',raw));field.fill(COMMAND);expect(send).to_have_attribute('aria-describedby','delegated-task-recipient-description');before=safe_counts()
    p.evaluate('()=>form.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}))');expect(p.locator('#turn-status')).to_contain_text('Separate algebra tasks do not take files');expect(task).to_have_count(0);expect(wav(p)).to_have_count(0);assert safe_counts()==before
    p.evaluate('()=>{clearAttachments();syncSendButton()}');send.tap();expect(task.get_by_text('Solve 2x+5=13',exact=True)).to_be_visible();task.get_by_role('button',name='Create task',exact=True).tap();expect(task).to_have_count(0)
    p.wait_for_function('()=>activeThreadId!=="__draft__"&&activeThreadId!=="dot"&&delegatedTaskPending()');tid=p.evaluate('()=>activeThreadId');_,workspace=server.accounts.workspaces_snapshot()[0]
    def assert_pending(state,notice):
        expect(card.get_by_role('status')).to_contain_text(notice);expect(field).to_be_disabled();expect(send).to_be_disabled();assert workspace.delegated_tasks.status(tid)['state']==state
        # The known pre-merge bug could reach legacyScope if this composer
        # had a ready model, a selected engine and a stale disabled flag.
        assert p.evaluate('()=>chatReady&&window.tinyAsrSelected()&&delegatedTaskPending()')
        p.locator('#attach').tap();expect(p.locator('#tinyasr-file-tool')).to_be_hidden();p.evaluate('()=>setAttachmentMenu(false)')
        baseline=safe_counts();p.evaluate('()=>{input.disabled=false;input.value="Transcribe this WAV recording";}')
        p.locator('#attachments').set_input_files(data('fixture.wav',raw))
        assert p.evaluate('()=>selectedFiles.length===0')
        result=p.evaluate('''()=>{
           const f=new File([new Uint8Array(48)],"fixture.wav",{type:"audio/wav"});
           const tr=new DataTransfer();tr.items.add(f);
           // Invoke actual event handlers with synthetic clipboard/drop events
           // while the intentionally stale enabled composer is visible.
           const paste=new Event("paste",{bubbles:true,cancelable:true});Object.defineProperty(paste,"clipboardData",{value:tr});input.dispatchEvent(paste);
           const drop=new Event("drop",{bubbles:true,cancelable:true});Object.defineProperty(drop,"dataTransfer",{value:tr});chatRootEl.dispatchEvent(drop);
           const noSelection=selectedFiles.length===0&&!speechFileSelection([f])&&!speechFileDraftRoute(composerCommand(),[f]);
           document.querySelector("#tinyasr-file-tool").click();openTinyAudioFile();
           const blocked=routeDeviceSpeechFile(composerCommand(),[f])===true;
           form.dispatchEvent(new Event("submit",{bubbles:true,cancelable:true}));syncLockState();
           return noSelection&&blocked&&delegatedTaskPending()&&input.disabled&&document.querySelector("#tinyasr-file-tool").hidden;
        }''');assert result
        expect(p.locator('#turn-status')).to_contain_text('Wait for the separate task or cancel it first');expect(wav(p)).to_have_count(0);expect(field).to_be_disabled();expect(send).to_be_disabled();assert safe_counts()==baseline,(baseline,safe_counts());assert not outside and not forbidden and not errors
        # The exact same actual ready-model task target also blocks the two
        # generated-only document/table conversions, independent of stale
        # input.disabled. Keep all preceding WAV assertions and accounting.
        for command,payload,tool in ((WORD_COMMAND,word_file('source.txt',TXT),'word'),(XLSX_COMMAND,xlsx_file('source.csv',CSV),'xlsx')):
            p.evaluate('()=>{input.disabled=false;}');p.locator('#attachments').set_input_files(payload);assert p.evaluate('()=>selectedFiles.length===0')
            result=p.evaluate("""([command,tool])=>{input.value=command;
                const word=tool==='word',f=new File(['synthetic'],'source.'+(word?'txt':'csv'));
                const tr=new DataTransfer();tr.items.add(f);
                const paste=new Event('paste',{bubbles:true,cancelable:true});Object.defineProperty(paste,'clipboardData',{value:tr});input.dispatchEvent(paste);
                const drop=new Event('drop',{bubbles:true,cancelable:true});Object.defineProperty(drop,'dataTransfer',{value:tr});chatRootEl.dispatchEvent(drop);
                const denied=selectedFiles.length===0&&(word?!textDocxAllowed()&&!textDocxSelection([f])&&openTextDocxDevice()===false&&routeDeviceTextDocx(command,[f])===true:!csvXlsxAllowed()&&!csvXlsxSelection([f])&&openCsvXlsxDevice()===false&&routeDeviceCsvXlsx(command,[f])===true);
                form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied&&input.disabled&&delegatedTaskPending();
            }""",[command,tool]);assert result
            expect(p.get_by_role('dialog',name='Create Word from text on device',exact=True)).to_have_count(0);expect(p.get_by_role('dialog',name='Create XLSX from table on device',exact=True)).to_have_count(0)
            assert safe_counts()==baseline and not outside and not forbidden and not errors
        print(f'PASS {engine} 390 pending {state}: hidden manual/direct/forced submit/picker/paste/drop all refuse with ready model, stale enabled input, zero worker/assets/download/upload; same target DOCX/XLSX also deny.',flush=True)
    assert_pending('queued','Queued');card.get_by_role('button',name='Pause task').tap();assert_pending('paused','Task paused')
    other=workspace.state.create_conversation('Synthetic ordinary WAV review')['id']
    # Use an actual same-owner ordinary chat while the task is paused.
    p.close();p=openpage(other);select(p)
    def review(page):
        f=page.locator('#message');s=page.get_by_role('button',name='Send message',exact=True);d=wav(page);f.fill(EN);page.locator('#attachments').set_input_files(data('fixture.wav',raw));expect(s).to_have_attribute('aria-describedby','speech-file-recipient-description');expect(s).to_be_enabled();s.tap();expect(d).to_be_visible();
        before=len(assets);d.get_by_role('button',name='Transcribe on device',exact=True).tap();out=d.get_by_label('Review audio transcript')
        expect(out).to_be_visible(timeout=115000);text=out.input_value();assert 'meeting' in text.lower() and 'draft' in text.lower(),text
        assert hashlib.sha256(raw).hexdigest() in d.inner_text() and page.evaluate('()=>selectedFiles.length===1');assert len(assets)>before;out.fill(CORRECTED);return d
    # Actual reviewed text from other chat cannot be reused when the task
    # becomes the active target. Retain old DOM button handles deliberately,
    # navigate with the real router, then try old actions programmatically.
    d=review(p);p.evaluate('''()=>{window.oldWavReview=document.querySelector(".private-speech-file-dialog");window.oldWavActions=[...oldWavReview.querySelectorAll("button")].filter(b=>["Download reviewed TXT","Add reviewed text and remove WAV attachment"].includes(b.textContent));}''')
    before=safe_counts();p.evaluate('id=>switchThread(id)',tid);p.wait_for_function('id=>activeThreadId===id&&delegatedTaskPending()',arg=tid);expect(wav(p)).to_have_count(0)
    p.evaluate('()=>oldWavActions.forEach(b=>b.click())');assert len(downloads)==before[3] and len(assets)==before[2] and len(workers)==before[1] and not forbidden
    assert not p.evaluate('()=>visibleMessages.some(m=>m.content?.includes("Corrected original draft"))')
    p.evaluate('id=>switchThread(id)',other);p.wait_for_function('id=>activeThreadId===id&&!workspaceThreadHistoryBlocked()&&!input.disabled',arg=other);p.evaluate('()=>{clearAttachments();input.value="";syncSendButton()}')
    def download_add(page):
        before=len(posts);d=review(page)
        with page.expect_download(timeout=20000) as event:d.get_by_role('button',name='Download reviewed TXT',exact=True).tap()
        dl=event.value;assert dl.suggested_filename=='reviewed-transcript.txt' and Path(dl.path()).read_bytes()==CORRECTED.encode()
        assert page.evaluate('()=>selectedFiles.length===1');expect(page.locator('#message')).to_have_value(EN)
        d.get_by_role('button',name='Add reviewed text and remove WAV attachment',exact=True).tap();expect(wav(page)).to_have_count(0);expect(page.locator('#message')).to_have_value(EN+'\n'+CORRECTED);assert page.evaluate('()=>selectedFiles.length===0')
        assert len(posts)==before and not outside and not forbidden and not errors
    def download_artifacts(page):
        before=len(posts)
        for command,payload,desc,title,action,label,download_name,filename,verify,expected in (
            (WORD_COMMAND,word_file('source.txt',TXT),'text-docx-recipient-description','Create Word from text on device','Create DOCX','Verified literal-text DOCX','Download DOCX','text-document.docx',verify_document,TXT_LINES),
            (XLSX_COMMAND,xlsx_file('source.csv',CSV),'csv-xlsx-recipient-description','Create XLSX from table on device','Create XLSX','Verified values-as-text XLSX','Download XLSX','table-values.xlsx',verify_workbook,CSV_GRID)):
            field=page.locator('#message');send=page.get_by_role('button',name='Send message',exact=True);field.fill(command);page.locator('#attachments').set_input_files(payload);expect(send).to_have_attribute('aria-describedby',desc);expect(send).to_be_enabled();send.tap()
            dlg=page.get_by_role('dialog',name=title,exact=True);expect(dlg).to_be_visible();dlg.get_by_role('button',name=action,exact=True).tap();expect(dlg.get_by_text(label,exact=True)).to_be_visible(timeout=30000)
            with page.expect_download(timeout=20000) as result:dlg.get_by_role('button',name=download_name,exact=True).tap()
            assert result.value.suggested_filename==filename;verify(Path(result.value.path()).read_bytes(),expected)
            expect(field).to_have_value(command);assert page.evaluate('()=>selectedFiles.length===1');dlg.get_by_role('button',name='Cancel',exact=True).tap();expect(dlg).to_have_count(0);page.evaluate('()=>clearAttachments()')
        assert len(posts)==before and not outside and not forbidden and not errors
    download_add(p);assert workspace.delegated_tasks.status(tid)['state']=='paused' and not p.evaluate('()=>visibleMessages.length');download_artifacts(p)
    assert workspace.delegated_tasks.status(tid)['state']=='paused' and not p.evaluate('()=>visibleMessages.length')
    print(f'PASS {engine} 390 other ordinary chat real TinyASR reviewed TXT + exact Add, old review retired when switching to paused task, actual DOCX/XLSX artifacts, zero provider/upload.',flush=True)
    p.close();p=openpage(tid);select(p);card=p.get_by_role('region',name='Separate task status');card.get_by_role('button',name='Resume task').tap();expect(card.get_by_role('status')).to_contain_text('Queued');assert workspace.delegated_tasks.status(tid)['state']=='queued'
    p.close();server.delegated_task_pump.start();until=monotonic()+8
    while monotonic()<until and workspace.delegated_tasks.status(tid)['state']!='completed':sleep(.03)
    assert workspace.delegated_tasks.status(tid)['state']=='completed'
    p=openpage(tid);select(p);p.wait_for_function('()=>visibleMessages.some(m=>m.role==="assistant"&&m.content.includes("x = 4"))');expect(p.get_by_role('region',name='Separate task status').get_by_role('status')).to_contain_text('Task completed');download_add(p)
    assert downloads.count('reviewed-transcript.txt')==2;download_artifacts(p)
    assert p.evaluate('()=>visibleMessages.length===2&&visibleMessages.filter(m=>m.role==="assistant"&&m.content.includes("x = 4")).length===1');assert len(downloads)==6 and downloads.count('reviewed-transcript.txt')==2 and downloads.count('text-document.docx')==2 and downloads.count('table-values.xlsx')==2 and not any(cookie for _,cookie in assets) and not outside and not forbidden and not errors,(outside,forbidden,errors,downloads)
    print(f'PASS {engine} 390 terminal exact unique saved x = 4 and real WAV review/download/Add and actual DOCX/XLSX permitted; no upload/provider/external.',flush=True);c.close()


def main():
    engine=os.getenv('TASK_WAV_ENGINE','chromium')
    if DIRECT:
        for name in ('tinyasr.wasm','silero_vad.onnx.gz','en-ru-uk.tzf.gz'):
            b=(DIRECT/name).read_bytes();m=catalog['assets'][name];assert len(b)==m['bytes'] and sha(b)==m['sha256'],name
    with TemporaryDirectory() as temp,sync_playwright() as pw:
        args={'headless':True};custom=os.getenv('OXYGEN_TEST_'+engine.upper())
        if custom:args['executable_path']=custom
        if engine=='chromium':args['args']=['--disable-background-networking']
        browser=getattr(pw,engine).launch(**args);adapter=Adapter(True)
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Live,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(temp),lambda path:Chat(path,adapter));server.local_personal_keys=False;server.delegated_task_pump=TaskPump(server.accounts,lambda:True)
        origin=f'http://127.0.0.1:{server.server_port}';Thread(target=server.serve_forever,daemon=True).start()
        try:exercise(browser,server,origin,engine);assert adapter.calls==[]
        finally:server.delegated_task_pump.stop();server.shutdown();server.server_close();browser.close()

if __name__=='__main__':main()
