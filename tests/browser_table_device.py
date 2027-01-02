"""Real CSV/TSV device analysis, chart bytes, owner scope, no-provider and offline."""
import base64
import hashlib
import io
import json
import os
import re
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from PIL import Image
from playwright.sync_api import sync_playwright,expect
from tests.browser_local_command_preflight import not_local, prepare_local, assert_reviewed_space_return
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from backend.table_device import PREFIX

SALES='பிரிவு,தொகை\n"தமிழ், A",1.25\n"தமிழ், A",-0.25\nB,2.50\nB,\n'.encode()
TSV='\ufeffname\tname\r\n"தமிழ்\r\nவரி"\t-0.000001\r\n"<img src=x onerror=alert(1)>"\t0\r\n'.encode()

class RecordedQuiet(Quiet):
    def do_GET(self):
        if self.path.startswith(PREFIX):self.server.asset_requests.append(self.path)
        return super().do_GET()

def exercise(browser,origin,w,h,touch,local,srv,engine,model_ready):
    c=browser.new_context(viewport={'width':w,'height':h},has_touch=touch,is_mobile=touch,service_workers='block',accept_downloads=True)
    outside=[];sent=[];errors=[];dialogs=[]
    def guard(route):
        u=route.request.url
        if route.request.method=='GET' and re.fullmatch(re.escape('blob:'+origin+'/')+r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}',u):return route.continue_()
        if not u.startswith(origin+'/'):outside.append(u);return route.abort()
        if route.request.method=='POST' and any(x in u for x in ('/api/chat','/api/attachments','/api/provider','/api/transcribe','/api/tts','/api/image','/api/current-clock')):
            sent.append(u);return route.abort()
        return route.continue_()
    c.route('**/*',guard)
    if not local:
        r=c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Table fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)})
        assert r.status==200,r.text()
    p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda d:(dialogs.append(d.message),d.dismiss()))
    p.add_init_script('''(()=>{const Real=window.Worker;window.tableWorkers={created:0,terminated:0};window.Worker=class extends Real{constructor(...a){super(...a);this.table=String(a[0]).includes('/table-device/');if(this.table)tableWorkers.created++;}terminate(){if(this.table){this.table=false;tableWorkers.terminated++;}return super.terminate();}};})();''')
    p.goto(origin,wait_until='domcontentloaded');p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&tableDeviceAllowed()')
    assert p.evaluate('()=>chatReady') is model_ready
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role('dialog',name='Analyze table on device',exact=True)
    field=p.locator('#message');send=p.get_by_role('button',name='Send message',exact=True)
    def api(action,**kw):
        r=c.request.post(origin+'/api/workspace',headers={'Origin':origin},data={'action':action,**kw});assert r.ok,r.text();return r.json()
    def files():return api('list')['files']
    def fits():
        assert d.evaluate('d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}'),d.evaluate('d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})')
    def open_tool():
        tap(p.get_by_role('button',name='Add files and more',exact=True));tap(p.locator('#table-device-file-tool'));expect(d).to_be_visible();fits()
    def pick(name,raw):d.get_by_label('Choose CSV, TSV or XLSX').set_input_files({'name':name,'mimeType':'text/csv' if name.endswith('.csv') else 'text/tab-separated-values','buffer':raw})
    def start():
        tap(d.get_by_role('button',name='Open table',exact=True));expect(d.get_by_label('Numeric column (required)')).to_be_visible(timeout=20000);fits()
    def analyze(numeric='1',category='0'):
        d.get_by_label('Numeric column (required)').select_option(numeric)
        d.get_by_label('Group by (optional)').select_option(category)
        tap(d.get_by_role('button',name='Analyze selected columns',exact=True));expect(d.get_by_text('Reviewed analysis',exact=True)).to_be_visible(timeout=24000);fits()
    def download(label,ext):
        with p.expect_download(timeout=15000) as event:tap(d.get_by_role('button',name=label,exact=True))
        dl=event.value;raw=Path(dl.path()).read_bytes();assert dl.suggested_filename.endswith('.'+ext),dl.suggested_filename;return raw,dl.suggested_filename
    def verify_report():
        raw,name=download('Download JSON report','json');r=json.loads(raw)
        assert r['format']=='chattpg-table-analysis-v1' and [r[k] for k in ('rows','valid','missing','invalid','sum','min','max','mean','median','meanRounded')]==[4,3,1,0,'3.5','-0.25','2.5','1.166667','1.25',True],r
        assert r['groups']==[{'label':'தமிழ், A','kind':'category','sum':'1','count':2},{'label':'B','kind':'category','sum':'2.5','count':1}],r
        assert r['numericColumn']=={'index':2,'label':'தொகை'}
        expect(d.get_by_text('1.166667',exact=True)).to_be_visible()
        return r
    def verify_png(expected=(1024,288)):
        raw,name=download('Download PNG chart','png')
        with Image.open(io.BytesIO(raw)) as im:
            assert im.format=='PNG' and im.size==expected,(im.format,im.size)
            rgb=im.convert('RGB')
            # Exact blue bar interior and white gap; bar data 1 and 2.5.
            if expected==(1024,288):
                assert rgb.getpixel((350,105))==(35,101,168)
                assert rgb.getpixel((600,105))==(255,255,255)
                assert rgb.getpixel((600,153))==(35,101,168)
            assert rgb.getpixel((1008,220))==(255,255,255)
        # Actual downloaded bytes equal image source from the exact reviewed canvas.
        rendered=p.evaluate('''async()=>{const c=document.querySelector('.table-device-dialog canvas');const b=await new Promise(r=>c.toBlob(r,'image/png'));return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await b.arrayBuffer())),v=>v.toString(16).padStart(2,'0')).join('')}''')
        assert hashlib.sha256(raw).hexdigest()==rendered
    # Dialog.close() hides the accessible role synchronously, but the native
    # close event (which terminates the worker and removes the DOM node) runs
    # in a subsequent browser task. Require the actual terminal state, not
    # only hidden role count. When the browser exposes the live Worker target,
    # arm its close event before initiating cancellation/scope retirement.
    native_closes=0
    def closed(transition_timeout=5000):
        expect(d).to_have_count(0,timeout=transition_timeout)
        expect(p.locator('.table-device-dialog')).to_have_count(0,timeout=5000)
        p.wait_for_function('()=>tableWorkers.created===tableWorkers.terminated',timeout=5000)
        assert p.evaluate('()=>tableWorkers.created===tableWorkers.terminated'),p.evaluate('()=>({...tableWorkers})')
    def close_table(action,transition_timeout=5000,*,explicit_cancel=False):
        nonlocal native_closes
        targets=[worker for worker in p.workers if worker.url==origin+PREFIX+'worker.js']
        assert len(targets)<=1,len(targets)
        # Direct Cancel has no network transition to await. For Add/scope
        # transitions preserve their existing action and visibility timeout.
        if targets and explicit_cancel:
            with targets[0].expect_event('close',timeout=10000):
                action()
                closed(transition_timeout)
            native_closes+=1
        else:
            action()
            closed(transition_timeout)
    def cancel():close_table(lambda:tap(d.get_by_role('button',name='Cancel',exact=True)),explicit_cancel=True)
    assert files()==[] and not srv.asset_requests
    open_tool();pick('sales.csv',SALES);assert not srv.asset_requests
    assert d.get_by_role('button',name='Download JSON report').is_disabled();start()
    assert d.get_by_label('Numeric column (required)').input_value()=='' and d.get_by_role('button',name='Analyze selected columns').is_disabled()
    analyze();verify_report();verify_png()
    if not local and engine=='chromium' and w==1363:
        # An actual signed-in session response delayed at JSON delivery must
        # not append a result from a retired local file selection.
        before=field.input_value()
        p.evaluate("""()=>{const real=window.fetch;window.tableLocalGate={armed:true};
            window.fetch=async(url,opts)=>{
                const gate=window.tableLocalGate;
                if(!gate.armed||!String(url).split('?')[0].endsWith('/api/session'))return real(url,opts);
                gate.armed=false;const response=await real(url,opts),read=response.json.bind(response);
                response.json=async()=>{const value=await read();await new Promise(r=>gate.release=r);return value;};return response;
            };}""")
        tap(d.get_by_role('button',name='Add reviewed summary to chat draft',exact=True))
        p.wait_for_function("()=>typeof tableLocalGate.release==='function'")
        assert d.get_by_label('Choose CSV, TSV or XLSX').is_disabled()
        d.get_by_label('Choose CSV, TSV or XLSX').evaluate(r"""el=>{const dt=new DataTransfer();dt.items.add(new File(['a,b\n3,4'],'new.csv',{type:'text/csv'}));el.files=dt.files;el.dispatchEvent(new Event('change',{bubbles:true}));}""")
        p.evaluate("()=>tableLocalGate.release()")
        expect(d.get_by_role('status')).to_contain_text('selected table changed')
        assert field.input_value()==before and d.get_by_role('button',name='Download JSON report').is_disabled()
    cancel();assert files()==[]
    assert p.evaluate('()=>tableWorkers.created===tableWorkers.terminated'),p.evaluate('()=>({...tableWorkers})')
    # Real negative values, duplicate heading index, BOM and multiline quote.
    open_tool();pick('negative.tsv',TSV);start()
    expect(d.get_by_label('Numeric column (required)').locator('option').nth(2)).to_have_text('2. name')
    analyze();r=json.loads(download('Download JSON report','json')[0])
    assert [r['mean'],r['median'],r['groups'][0]['label']]==['-0.000001','-0.0000005','தமிழ்\r\nவரி'] and r['numericColumn']['index']==2
    expect(d.get_by_text('<img src=x onerror=alert(1)>',exact=True).first).to_be_visible()
    assert not d.locator('img').count() and not dialogs
    png=download('Download PNG chart','png')[0]
    with Image.open(io.BytesIO(png)) as im:
        assert im.convert('RGB').getpixel((350,105))==(198,83,76)
    cancel()
    # Invalid nonblank rows counted honestly; never silently omitted.
    open_tool();pick('invalid.csv',b'code,value\nA,$1.2\nB,001\nC,=1+1\nD,\nE,2\n');start()
    d.get_by_label('Numeric column (required)').select_option('1');tap(d.get_by_role('button',name='Analyze selected columns',exact=True))
    expect(d.get_by_role('status')).to_contain_text('1 valid numbers, 1 missing, 3 invalid')
    assert d.get_by_role('button',name='Download JSON report').is_disabled() and d.get_by_role('button',name='Download PNG chart').is_disabled();cancel()
    for name,raw,notice in [('bad.csv',b'a,b\n"unterminated,1','Unclosed'),('invalid.csv',b'a,b\n1','same number'),('bytes.csv',b'\xff\xff','valid UTF-8'),('too-large.csv',b'a'*(2*1024*1024+1),'2 MiB'),('data.json',b'{}','CSV or TSV')]:
        open_tool();pick(name,raw);tap(d.get_by_role('button',name='Open table',exact=True));expect(d.get_by_role('status')).to_contain_text(notice,timeout=20000);assert d.get_by_role('button',name='Download JSON report').is_disabled();cancel()
    if local:
        open_tool();pick('groups.csv',('category,value\n'+'\n'.join('C'+str(i)+','+str(i+1) for i in range(15))).encode());start();analyze()
        grouped=json.loads(download('Download JSON report','json')[0])
        assert len(grouped['groups'])==13 and grouped['groups'][-1]=={'label':None,'kind':'other','groups':3,'sum':'42','count':3}
        with Image.open(io.BytesIO(download('Download PNG chart','png')[0])) as im:assert im.size==(1024,711) and im.format=='PNG'
        cancel()
    # Actual composer routing before provider/upload, with unavailable-model
    # account in three viewport rows. Ordinary question is never intercepted.
    not_local(p,field,send,'\nAnalyze this CSV\n','table-recipient-description',private_hold=True)
    p.locator('#attachments').set_input_files({'name':'auto.csv','mimeType':'text/csv','buffer':SALES})
    assert p.evaluate('()=>selectedFiles.length===1')
    field.fill('What is in this file?')
    if not model_ready:expect(send).to_be_disabled()
    assert p.evaluate("()=>routeDeviceTableAnalysis('What is in this file?',selectedFiles)===false")
    assert p.evaluate("()=>tableDeviceMatches('Analyze this table','sample.xlsx')===true")
    assert p.evaluate("()=>routeDeviceTableAnalysis('Analyze this CSV',[new File(['fixture'],'sample.xlsx')])===false")
    assert p.evaluate("()=>routeDeviceTableAnalysis('Analyze this CSV and forecast next month',selectedFiles)===false")
    wrapped=prepare_local(p,field,send,'Analyze this CSV','table-recipient-description',overlong_refusal=True);tap(send);expect(d).to_be_visible()
    assert field.input_value()==wrapped and p.evaluate('()=>selectedFiles[0].name')=='auto.csv'
    start();analyze();verify_report();cancel()
    assert field.input_value()==wrapped and p.evaluate('()=>selectedFiles.length')==1
    # Tamil exact command (not general translated model intent).
    wrapped=prepare_local(p,field,send,'இந்த csv கோப்பை பகுப்பாய்வு செய்','table-recipient-description',overlong_refusal=True);tap(send);expect(d).to_be_visible();start();analyze()
    close_table(lambda:tap(d.get_by_role('button',name='Add summary and remove original attachment',exact=True)),transition_timeout=10000)
    assert field.input_value().startswith(wrapped) and 'Sum: 3.5' in field.input_value()
    assert p.evaluate('()=>selectedFiles.length')==0 and not sent and files()==[]
    if not model_ready:expect(send).to_be_disabled()
    else:expect(send).to_be_enabled()
    private_hint=p.locator("#private-file-refusal-description")
    expect(private_hint).to_be_hidden()
    exact_review=field.input_value()
    assert p.evaluate("()=>privateReviewedDraft?.text===input.value&&selectedFiles.length===0")
    # A real user edit revokes the ephemeral marker even if the exact prior
    # text is manually restored. No typed report header grants an exception.
    field.fill(exact_review+" changed");expect(private_hint).to_be_visible()
    field.fill(exact_review);expect(private_hint).to_be_visible();expect(send).to_be_enabled()
    assert p.evaluate("()=>privateReviewedDraft===null")
    tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
    assert field.input_value()==exact_review and not sent
    # A second genuine Add establishes a new marker. Selecting a different
    # source revokes it immediately and cannot be used to upload that source.
    field.fill('Analyze this CSV')
    p.locator("#attachments").set_input_files({"name":"second.csv","mimeType":"text/csv","buffer":SALES})
    tap(send);expect(d).to_be_visible();start();analyze()
    close_table(lambda:tap(d.get_by_role("button",name="Add summary and remove original attachment",exact=True)),transition_timeout=10000)
    second_review=field.input_value();expect(private_hint).to_be_hidden()
    assert p.evaluate("()=>privateReviewedDraft?.text===input.value&&selectedFiles.length===0")
    p.locator("#attachments").set_input_files({"name":"new-source.csv","mimeType":"text/csv","buffer":SALES})
    expect(private_hint).to_be_visible();expect(send).to_be_enabled()
    assert p.evaluate("()=>privateReviewedDraft===null&&selectedFiles.length===1")
    tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
    assert field.input_value()==second_review and p.evaluate("()=>selectedFiles[0].name")=="new-source.csv" and not sent
    p.evaluate("()=>clearAttachments()");expect(private_hint).to_be_visible()
    assert p.evaluate("()=>privateReviewedDraft===null")
    field.fill('')
    # Retire while source worker starts and after review; no temp carry-over.
    open_tool();pick('cancel.csv',SALES)
    close_table(lambda:p.evaluate("async()=>{document.querySelector('.table-device-dialog .ws-primary').click();await switchThread('__temp__');}"))
    tap(p.get_by_role('button',name='Add files and more',exact=True));assert not p.locator('#table-device-file-tool').is_visible();p.evaluate("()=>setAttachmentMenu(false)")
    p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    open_tool();pick('review.csv',SALES);start();analyze();close_table(lambda:p.evaluate("async()=>await switchThread('__temp__')"))
    assert 'Sum: 3.5' not in field.input_value()
    p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    # Saved Space original; explicit exact source read, unchanged raw.
    fid=api('upload',name='saved.csv',data=base64.b64encode(SALES).decode())['id']
    if touch:tap(p.locator('#sidebar-toggle'))
    tap(p.locator('#sidebar-space-btn'));expect(p.locator('#space-view')).to_be_visible()
    tap(p.locator('#space-view').get_by_role('button',name='All',exact=True))
    def saved(name):
        tap(p.get_by_role('button',name='More options for '+name,exact=True))
        tap(p.get_by_role('dialog',name=name,exact=True).get_by_role('button',name='Analyze table on device',exact=True));expect(d).to_be_visible()
    saved('saved.csv');start();analyze();verify_report()
    assert len(files())==1 and base64.b64decode(api('download',source='generated',id=fid)['data'])==SALES
    if not local and engine=='chromium' and w==1363:
        # A second account cannot read even the exact known saved identifier.
        other=browser.new_context()
        assert other.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Other fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)}).ok
        assert other.request.post(origin+'/api/workspace',headers={'Origin':origin},data={'action':'table-device-source','id':fid,'source':'generated','includeBytes':True}).status==400
        other.close()
        # Delayed real source revalidation cannot export stale selected columns or
        # follow the opening dialog into a new temporary scope.
        dl_events=[];p.on('download',lambda dl:dl_events.append(dl.suggested_filename))
        p.evaluate("""()=>{const real=window.fetch;window.tableGate={armed:false};window.fetch=async(url,opts)=>{
            let target=false;try{const b=JSON.parse(opts?.body||'{}');target=b.action==='table-device-source'&&b.includeBytes===false}catch{}
            const gate=window.tableGate;if(!target||!gate.armed)return real(url,opts);gate.armed=false;
            const response=await real(url,opts),read=response.json.bind(response);
            response.json=async()=>{const value=await read();await new Promise(r=>gate.release=r);return value;};return response;
        };}""")
        def arm():p.evaluate("()=>{window.tableGate={armed:true}}")
        def gate():p.wait_for_function("()=>typeof tableGate.release==='function'")
        def release():p.evaluate("()=>tableGate.release()")
        arm();tap(d.get_by_role('button',name='Download JSON report',exact=True));gate()
        d.get_by_label('Group by (optional)').evaluate("el=>{el.value='';el.dispatchEvent(new Event('change',{bubbles:true}))}");release()
        expect(d.get_by_role('status')).to_contain_text('Selected columns changed');assert not dl_events and d.get_by_role('button',name='Download JSON report').is_disabled()
        analyze();arm();tap(d.get_by_role('button',name='Add reviewed summary to chat draft',exact=True));gate()
        close_table(lambda:p.evaluate("async()=>await switchThread('__temp__')"));release()
        assert not dl_events and 'Sum: 3.5' not in field.input_value()
        p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");p.evaluate("async()=>await window.openSpaceView('All')")
        saved('saved.csv');start();analyze()
    api('rename',name='renamed.csv',source='generated',id=fid)
    tap(d.get_by_role('button',name='Download JSON report',exact=True));expect(d.get_by_role('status')).to_contain_text('changed');assert d.get_by_role('button',name='Download JSON report').is_disabled();cancel()
    # The saved Space Add returns to the exact existing typed draft. This
    # was previously falsely intercepted by the new refusal-only fallback.
    tap(p.locator("#space-view").get_by_role("button",name="Back to chat",exact=True))
    space_command="Analyze this CSV"
    field.fill(space_command);assert p.evaluate("()=>selectedFiles.length===0")
    p.evaluate("async()=>await window.openSpaceView('All')");saved('renamed.csv');start();analyze()
    view_at_add=p.evaluate("()=>workspaceViewEpoch")
    close_table(lambda:tap(d.get_by_role('button',name='Add reviewed summary to chat draft',exact=True)),transition_timeout=10000)
    assert 'Sum: 3.5' in field.input_value() and p.evaluate('()=>selectedFiles.length')==0
    assert_reviewed_space_return(p,field,send,space_command,view_at_add)
    # An unrelated real Space round trip (no Add) must NOT refresh the
    # marker. Exact unchanged text is again treated as an unreviewed draft.
    old_review=field.input_value()
    p.evaluate("async()=>await window.openSpaceView('All')")
    tap(p.locator("#space-view").get_by_role("button",name="Back to chat",exact=True))
    assert field.input_value()==old_review and p.evaluate("()=>!privateReviewedTextOnly(composerCommand(),selectedFiles)&&privateReviewedDraft===null")
    p.evaluate("()=>syncSendButton()");expect(private_hint).to_be_visible();expect(send).to_be_enabled()
    tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
    assert field.input_value()==old_review and p.evaluate("()=>selectedFiles.length===0") and not sent
    assert not outside and not sent and not dialogs and not errors,(outside,sent,dialogs,errors)
    assert p.evaluate('()=>tableWorkers.created===tableWorkers.terminated'),p.evaluate('()=>({...tableWorkers})')
    if engine=='chromium':assert native_closes>0,'No native table Worker target close observed.'
    print(f'PASS {engine} {w} {"local" if local else "signed-in"} model_ready={model_ready}: exact table/PNG, literal Tamil/multiline/duplicates, invalid/unsupported, EN/Tamil composer, scope retirement and immutable saved source; zero uploads/provider/external; {native_closes} actual Worker close events',flush=True)
    c.close()

def ordinary_and_locked_origin(browser,origin):
    """Actually send an unrelated fixture question to the configured local
    mock, then prove a newly locked persisted origin denies a reviewed export."""
    c=browser.new_context(viewport={'width':1363,'height':936},accept_downloads=True)
    outside=[];writes=[]
    def guard(route):
        u=route.request.url
        if not u.startswith(origin+'/'):outside.append(u);return route.abort()
        if route.request.method=='POST' and any(x in u for x in ('/api/chat','/api/attachments')):
            writes.append(u.removeprefix(origin))
        return route.continue_()
    c.route('**/*',guard)
    p=c.new_page();p.goto(origin);p.wait_for_function('()=>workspaceStatusResolved&&chatReady&&!input.disabled')
    p.evaluate("async()=>await switchThread('__draft__')")
    p.locator('#attachments').set_input_files({'name':'ordinary.csv','mimeType':'text/csv','buffer':SALES})
    p.locator('#message').fill('What is in this file?');p.get_by_role('button',name='Send message',exact=True).click()
    p.wait_for_function("()=>visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('Mock reply'))")
    thread=p.evaluate('()=>activeThreadId')
    assert re.fullmatch(r'[0-9a-f-]{36}',thread) and writes==['/api/attachments','/api/chat'],writes
    assert not p.get_by_role('dialog',name='Analyze table on device',exact=True).count()
    p.locator('#sidebar-space-btn').click();expect(p.locator('#space-view')).to_be_visible();p.locator('#space-view').get_by_role('button',name='All',exact=True).click()
    p.get_by_role('button',name='More options for ordinary.csv',exact=True).click()
    p.get_by_role('dialog',name='ordinary.csv',exact=True).get_by_role('button',name='Analyze table on device',exact=True).click()
    d=p.get_by_role('dialog',name='Analyze table on device',exact=True)
    d.get_by_role('button',name='Open table',exact=True).click();expect(d.get_by_label('Numeric column (required)')).to_be_visible()
    d.get_by_label('Numeric column (required)').select_option('1');d.get_by_role('button',name='Analyze selected columns',exact=True).click();expect(d.get_by_text('Reviewed analysis',exact=True)).to_be_visible()
    # Actual source originally bound to this conversation. Later lock applies
    # even if the analysis panel is open and has an earlier reviewed result.
    assert c.request.post(origin+'/api/conversations',headers={'Origin':origin},data={'action':'lock','id':thread,'locked':True}).ok
    downloads=[];p.on('download',lambda dl:downloads.append(dl.suggested_filename))
    d.get_by_role('button',name='Download JSON report',exact=True).click()
    expect(d.get_by_role('status')).to_contain_text('Unlock')
    assert d.get_by_role('button',name='Download JSON report').is_disabled() and not downloads
    d.get_by_role('button',name='Cancel',exact=True).click()
    expect(p.locator('.table-device-dialog')).to_have_count(0,timeout=5000)
    assert not outside and writes==['/api/attachments','/api/chat']
    print('PASS Chromium local ordinary model-backed attachment question unchanged; actual persisted file lock prevents reviewed export.',flush=True)
    c.close()

def warm_offline(browser,origin,srv):
    c=browser.new_context(viewport={'width':390,'height':844},accept_downloads=True)
    p=c.new_page();p.goto(origin);p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&tableDeviceAllowed()')
    def review():
        p.get_by_role('button',name='Add files and more',exact=True).click();p.locator('#table-device-file-tool').click()
        d=p.get_by_role('dialog',name='Analyze table on device',exact=True);d.get_by_label('Choose CSV, TSV or XLSX').set_input_files({'name':'local.csv','mimeType':'text/csv','buffer':SALES})
        d.get_by_role('button',name='Open table',exact=True).click();expect(d.get_by_label('Numeric column (required)')).to_be_visible(timeout=20000)
        d.get_by_label('Numeric column (required)').select_option('1');d.get_by_role('button',name='Analyze selected columns',exact=True).click();expect(d.get_by_text('Reviewed analysis',exact=True)).to_be_visible(timeout=20000)
        return d
    d=review();d.get_by_role('button',name='Cancel',exact=True).click();expect(p.locator('.table-device-dialog')).to_have_count(0,timeout=5000);count=len(srv.asset_requests);c.set_offline(True);d=review()
    with p.expect_download() as event:d.get_by_role('button',name='Download JSON report',exact=True).click()
    assert json.loads(Path(event.value.path()).read_bytes())['sum']=='3.5'
    with p.expect_download() as event:d.get_by_role('button',name='Download PNG chart',exact=True).click()
    with Image.open(event.value.path()) as im:assert im.format=='PNG' and im.size==(1024,288)
    assert len(srv.asset_requests)==count
    print('PASS Chromium warm cache local offline: real JSON and PNG; zero new worker requests.',flush=True)
    c.close()

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp)
        for engine in ('chromium','webkit'):
            kwargs={'headless':True}
            if engine=='chromium' and os.getenv('OXYGEN_TEST_CHROMIUM'):kwargs['executable_path']=os.environ['OXYGEN_TEST_CHROMIUM']
            browser=getattr(pw,engine).launch(**kwargs)
            try:
                for local in (False,True) if engine=='chromium' else (False,):
                    ready=local
                    srv=ThreadingHTTPServer(('127.0.0.1',0),partial(RecordedQuiet,chat=Chat(root/'local.sqlite3',MockAdapter()) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.asset_requests=[]
                    if not local:srv.accounts=Accounts(root/(engine+'-accounts'),lambda path:Chat(path,Adapter(False)));srv.local_personal_keys=False
                    origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        sizes=[(1363,936,False),(390,844,True),(320,640,True)] if not local else [(1363,936,False)]
                        for w,h,touch in sizes:
                            srv.asset_requests=[];exercise(browser,origin,w,h,touch,local,srv,engine,ready)
                        if local:warm_offline(browser,origin,srv);ordinary_and_locked_origin(browser,origin)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()

if __name__=='__main__':main()
