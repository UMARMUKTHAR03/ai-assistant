"""Actual private exact duplicate-row review, downloaded canonical CSV/TSV, and scope fences."""
import hashlib
import json
import os
import re
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_table_dedup_device import EN,TSV_EN,TA,TSV_TA,CSV,TSV,HEADER,ROWS,encoded,verify_result,reference

DEVICE='Review exact duplicate rows on this device. No model or upload.'
MISSING='Choose one local CSV or TSV. No model needed.'
REFUSE='Use the exact duplicate-row command and one supported local table. Nothing uploaded.'

def file(name,raw):return {'name':name,'mimeType':'text/tab-separated-values' if name.endswith('.tsv') else 'text/csv','buffer':raw}

def install_observer(page):
    page.add_init_script('''(()=>{const Real=window.Worker;window.dedupWorkers={created:0,terminated:0};window.dedupResult=null;
        window.Worker=class extends Real{constructor(...a){super(...a);this.dedup=String(a[0]).includes('/dedup-');if(this.dedup){dedupWorkers.created++;this.addEventListener('message',e=>{if(e.data?.ok===true)dedupResult=e.data.data;});}}
        terminate(){if(this.dedup){this.dedup=false;dedupWorkers.terminated++;}return super.terminate();}};})();''')

def literal(s):return json.dumps(s,ensure_ascii=False)

def verify_review(page,modal,raw,fmt,tap,download=True):
    expect(modal.get_by_text('Verified duplicate-row review',exact=True)).to_be_visible(timeout=30000)
    observed=page.evaluate('()=>({data:{...dedupResult,output:undefined},output:Array.from(new Uint8Array(dedupResult.output))})');v=observed['data'];output=bytes(observed['output']);kept,removed=verify_result(raw,fmt,v,output)
    expect(modal.get_by_text(re.compile(rf'^{v["source"]["rows"]} original data rows · {len(kept)} retained · {len(removed)} exact duplicate rows removed'))).to_be_visible()
    assert v['source']['sha256'] in modal.inner_text() and v['outputSha256'] in modal.inner_text()
    tables=modal.locator('.table-dedup-scroll');assert tables.count()==2
    counts=tables.nth(0).locator('tbody tr');assert counts.count()==2
    for i,values in enumerate([['Before',*map(str,v['emptyBefore'])],['After',*map(str,v['emptyAfter'])]]):assert counts.nth(i).locator('td').all_text_contents()==[literal(s) for s in values]
    expected={}
    for i,m in enumerate(v['retained']):expected[m['sourceRecord']]=[str(m['sourceRecord']),'Keep → output record '+str(m['outputRecord']),*kept[i]]
    for m in removed:expected[m['sourceRecord']]=[str(m['sourceRecord']),'Remove duplicate of source record '+str(m['keptSourceRecord'])+' → output record '+str(m['keptOutputRecord']),*m['values']]
    next=modal.get_by_role('button',name='Next 10 records',exact=True);prev=modal.get_by_role('button',name='Previous 10 records',exact=True);expect(prev).to_be_disabled()
    seen=[]
    while True:
        rows=tables.nth(1).locator('tbody tr');assert rows.count()<=10
        for i in range(rows.count()):
            cells=rows.nth(i).locator('td').all_text_contents();record=int(json.loads(cells[0]));seen.append(record);assert cells==[literal(s) for s in expected[record]],(cells,expected[record])
        if next.is_disabled():break
        tap(next)
    assert seen==list(range(2,v['source']['rows']+2)),seen
    while prev.is_enabled():tap(prev)
    expect(prev).to_be_disabled();assert modal.locator('img,a,iframe,script').count()==0
    if download:
        with page.expect_download() as got:tap(modal.get_by_role('button',name='Download reviewed table',exact=True))
        result=got.value;assert result.suggested_filename==f'deduplicated-table.{fmt}';actual=result.path().read_bytes();assert actual==output;verify_result(raw,fmt,v,actual)
    return v

def exercise(browser,origin,w,h,touch,engine,ready):
    ctx=browser.new_context(viewport={'width':w,'height':h},has_touch=touch,is_mobile=touch,service_workers='block',accept_downloads=True);outside=[];sent=[];errors=[];downloads=[];held=[];delay=[False]
    def guard(route):
        req=route.request;u=req.url
        if req.method=='GET' and u.startswith('blob:'+origin+'/'):return route.continue_()
        if not u.startswith(origin+'/'):outside.append(u);return route.abort()
        if req.method=='POST' and not (u.endswith('/api/workspace') and req.post_data_json.get('action') in {'list','favorite-state'}):sent.append(u);return route.abort()
        if req.method=='GET' and u.endswith('/api/session') and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    ctx.route('**/*',guard);r=ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic dedup fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)});assert r.ok,r.text()
    page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on('download',lambda d:downloads.append(d.suggested_filename));install_observer(page)
    page.goto(origin,wait_until='domcontentloaded');page.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&tableDedupAllowed()');assert page.evaluate('()=>chatReady') is ready
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click());field=page.locator('#message');picker=page.locator('#attachments');send=page.get_by_role('button',name='Send message',exact=True);hint=page.locator('#table-dedup-recipient-description')
    dialog=page.get_by_role('dialog',name='Remove duplicate rows on device',exact=True);choose=dialog.get_by_label('Choose local CSV or TSV',exact=True);status=dialog.get_by_role('status');start=dialog.get_by_role('button',name='Review duplicates',exact=True);review=dialog.get_by_text('Verified duplicate-row review',exact=True)
    def close(action=None):
        (action or (lambda:tap(dialog.get_by_role('button',name='Cancel',exact=True))))();expect(dialog).to_have_count(0,timeout=10000);page.wait_for_function('()=>dedupWorkers.created===dedupWorkers.terminated',timeout=10000)
    def clear():page.evaluate('()=>clearAttachments()');field.fill('')
    def begin(command,desc):
        field.fill(command);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute('aria-describedby','table-dedup-recipient-description');tap(send);expect(dialog).to_be_visible();assert field.input_value()==command
    def fits():assert dialog.evaluate('d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}')
    def draft_sha(raw):
        digest=page.evaluate('''async()=>{const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}''');assert digest==hashlib.sha256(raw).hexdigest()
    picker.set_input_files(file('input.csv',CSV));begin(' \n'+EN+' \n',DEVICE);v=verify_review(page,dialog,CSV,'csv',tap);assert len(v['removed'])==4;draft_sha(CSV);fits();close();clear()
    begin(TSV_TA,MISSING);choose.set_input_files(file('தமிழ்.tsv',TSV));tap(start);verify_review(page,dialog,TSV,'tsv',tap);fits();close();clear()
    # Zero duplicates and header-only are complete reviewed canonical copies.
    for raw in (b'h\nfirst\nsecond',b'h'):
        begin(EN,MISSING);choose.set_input_files(file('none.csv',raw));tap(start);v=verify_review(page,dialog,raw,'csv',tap);assert not v['removed'];close();clear()
    # All formula-like cells, even duplicates, fail. No partial review/output.
    begin(TA,MISSING)
    for bad in (b'h\n"=1"\n"=1"',b'h\n"\t=1"',b'h,h\n1,2',b'h\na\n\nb',b'h\n"a"x',b'h\n'+b'x'*2001):
        choose.set_input_files(file('bad.csv',bad));tap(start);expect(status).to_contain_text('No copy downloaded');expect(review).to_be_hidden();expect(dialog.get_by_role('button',name='Download reviewed table',exact=True)).to_be_hidden()
    choose.set_input_files(file('good.csv',CSV));tap(start);verify_review(page,dialog,CSV,'csv',tap,False);close();clear()
    # Explicit selected near-match cannot upload to ready provider. No-source
    # generic or ordinary semantic questions retain their existing route.
    picker.set_input_files(file('input.csv',CSV))
    for command in ('Remove duplicate rows from the attached CSV','Remove duplicate rows from this "CSV"','Remove duplicate rows from this CSV and upload','Remove duplicate rows from this\nCSV','Remove duplicate rows','Remove duplicates from this CSV','Delete duplicates in the attached CSV','Remove duplicates','Remove duplicate rows and summarize this CSV','Remove duplicate rows, then download the table','Remove duplicate rows by ID in this CSV','Remove duplicates from my CSV','இந்த "csv" கோப்பில் உள்ள ஒரே மாதிரியான வரிசைகளை நீக்கு',TSV_EN):
        field.fill(command);expect(hint).to_have_text(REFUSE);expect(send).to_be_enabled();tap(send);expect(page.locator('#turn-status')).to_contain_text('No file or chat sent');expect(dialog).to_have_count(0);draft_sha(CSV);assert field.input_value()==command
    for q in ('How do I remove duplicates?','What duplicate rows are in the CSV?','Find "news" on the web','Remove duplicates from my contacts','Remove duplicate rows from my SQL database','Remove duplicate rows from this image'):
        field.fill(q);expect(hint).to_be_hidden()
        if ready:expect(send).to_be_enabled()
    clear()
    # Fake reconstructed non-genuine File is refused, not uploaded.
    page.evaluate('''()=>{selectedFiles=[new File(['h\\na\\na'],'saved.csv',{type:'text/csv'})];renderAttachments();syncSendButton();}''');field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(dialog).to_have_count(0);clear()
    if w==1363:
        begin(EN,MISSING);choose.set_input_files(file('big.csv',b'a'*524289));expect(start).to_be_disabled();close();clear()
        begin(EN,MISSING);choose.set_input_files(file('output-mutate.csv',CSV));tap(start);verify_review(page,dialog,CSV,'csv',tap,False)
        before=len(downloads);page.evaluate('()=>{new Uint8Array(dedupResult.output)[0]^=1;}');tap(dialog.get_by_role('button',name='Download reviewed table',exact=True));expect(status).to_contain_text('Generated copy integrity mismatch');expect(review).to_be_hidden();assert len(downloads)==before;close();clear()
        large=encoded(['h'],[['\t'*2000]]*260);begin(EN,MISSING);choose.set_input_files(file('review-cap.csv',large));tap(start);expect(status).to_contain_text('Full review exceeds 1 MiB');expect(review).to_be_hidden();close();clear()
        if ready:
            picker.set_input_files([file('a.csv',CSV),file('b.csv',CSV)]);field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(dialog).to_have_count(0);clear()
        # Real source reread mutation after worker completion refuses reveal.
        begin(EN,MISSING);choose.set_input_files(file('mutate.csv',CSV));page.evaluate('''()=>{window.dedupReadNative=FileReader.prototype.readAsArrayBuffer;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){return dedupReadNative.call(this,f.name==='mutate.csv'&&++n===2?new Blob([new Uint8Array(f.size)]):f)}}''');tap(start);expect(status).to_contain_text('The selected table changed');expect(review).to_be_hidden();page.evaluate('()=>{FileReader.prototype.readAsArrayBuffer=dedupReadNative;delete window.dedupReadNative;}');tap(start);verify_review(page,dialog,CSV,'csv',tap,False);close();clear()
    # Hold final source read then current session check; retire into Temp.
    begin(EN,MISSING);choose.set_input_files(file('held.csv',CSV));page.evaluate('''()=>{const native=FileReader.prototype.readAsArrayBuffer;window.dedupReadNative=native;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.csv'&&++n===2){window.dedupHeld={reader:this,file:f};return;}return native.call(this,f)}}''');tap(start);page.wait_for_function('()=>Boolean(window.dedupHeld)');expect(review).to_be_hidden();delay[0]=True;page.evaluate('()=>dedupReadNative.call(dedupHeld.reader,dedupHeld.file)');until=monotonic()+8
    while not held and monotonic()<until:page.wait_for_timeout(20)
    assert len(held)==1;close(lambda:page.evaluate("()=>switchThread('__temp__')"))
    try:held.pop().continue_()
    except Exception:pass
    page.evaluate('()=>{FileReader.prototype.readAsArrayBuffer=dedupReadNative;delete window.dedupHeld;delete window.dedupReadNative;}');assert not page.evaluate('()=>tableDedupAllowed()')
    if ready:
        page.evaluate("()=>switchThread('__draft__')");page.wait_for_function('()=>tableDedupAllowed()');clear();begin(EN,MISSING);choose.set_input_files(file('export-race.csv',CSV));tap(start);verify_review(page,dialog,CSV,'csv',tap,False)
        before=len(downloads);delay[0]=True;tap(dialog.get_by_role('button',name='Download reviewed table',exact=True));until=monotonic()+8
        while not held and monotonic()<until:page.wait_for_timeout(20)
        assert len(held)==1;other=browser.new_context()
        try:
            r=other.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Other synthetic export owner','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)});assert r.ok,r.text();ctx.add_cookies(other.cookies());held.pop().continue_();expect(dialog).to_have_count(0,timeout=20000);assert len(downloads)==before
        finally:other.close()
    elif w in (390,1363):
        page.evaluate("()=>switchThread('__draft__')");page.wait_for_function('()=>tableDedupAllowed()');clear();begin(EN,MISSING);choose.set_input_files(file('held.csv',CSV))
        page.evaluate('''()=>{const node=document.querySelector('.table-dedup-dialog > section'),hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.dedupRaceVisible=0;Object.defineProperty(node,'hidden',{get(){return hp.get.call(this)},set(v){if(v===false)dedupRaceVisible++;return hp.set.call(this,v)}});const native=FileReader.prototype.readAsArrayBuffer;window.dedupReadNative=native;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.csv'&&++n===2){window.dedupHeld={reader:this,file:f};return;}return native.call(this,f)}}''')
        tap(start);page.wait_for_function('()=>Boolean(window.dedupHeld)');expect(review).to_be_hidden();assert page.evaluate('()=>dedupRaceVisible===0&&dedupWorkers.created===dedupWorkers.terminated');other=browser.new_context()
        try:
            r=other.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Other synthetic owner','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)});assert r.ok,r.text();ctx.add_cookies(other.cookies());page.evaluate('()=>dedupReadNative.call(dedupHeld.reader,dedupHeld.file)');expect(dialog).to_have_count(0,timeout=20000);assert page.evaluate('()=>dedupRaceVisible===0')
        finally:page.evaluate('()=>{FileReader.prototype.readAsArrayBuffer=dedupReadNative;delete window.dedupHeld;delete window.dedupReadNative;}');other.close()
    assert not outside and not sent and not errors,(outside,sent,errors);assert len(downloads)==4,downloads;assert page.evaluate('()=>dedupWorkers.created===dedupWorkers.terminated');ctx.close();print(f'PASS {engine} {"ready" if ready else "keyless"} {w}: actual exact CSV/TSV full rows and mappings, paginated review, canonical downloaded copy, Unicode and empty counts, all refusal/source/owner/Temp scope, no provider/upload/external.',flush=True)


def main():
    widths={int(x) for x in os.getenv('DEDUP_WIDTHS','1363,390,320').split(',')}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv('DEDUP_ENGINE','chromium,webkit').split(','):
            args={'headless':True};custom=os.getenv('OXYGEN_TEST_'+engine.upper())
            if custom:args['executable_path']=custom
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and (engine!='chromium' or 1363 not in widths):continue
                    adapter=Adapter(ready);srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())));srv.accounts=Accounts(Path(tmp)/(engine+('-ready' if ready else '-keyless')),lambda path:Chat(path,adapter));srv.local_personal_keys=False
                    origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(1363,936,False)] if ready else [(1363,936,False),(390,844,True),(320,640,True)]):
                            if w in widths:exercise(browser,origin,w,h,touch,engine,ready)
                        assert not adapter.calls
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()
if __name__=='__main__':main()
