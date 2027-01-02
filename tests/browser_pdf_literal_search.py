"""Real pinned PDF.js selectable-text whole-document literal search via ordinary chat.
Synthetic benign PDFs, actual module/resource/CSP path; no real user document,
model/provider or upload. Existing worker creates one nested PDF.js parser.
"""
import hashlib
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
from backend import pdf_device as pd
from backend.accounts import Accounts
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from tests.browser_pdf_device import RecordedQuiet
from tests.browser_current_clock import Adapter
from tests.browser_document_search_device import DEVICE,MISSING,REFUSE,file,install_observer
from tests.test_document_search_device import EN,TA
from tests.test_pdf_literal_search import QUERY,PAGES,generated_pdf,unicode_pdf,pdf_result


class RecordedResponseQuiet(RecordedQuiet):
    def send_response(self,code,message=None):
        if self.command=='GET' and self.path.startswith(pd.PREFIX):
            self.server.pdf_asset_responses.append((self.path,code))
        return super().send_response(code,message)


def exercise(browser,origin,w,h,touch,engine,ready,srv):
    srv.pdf_asset_requests=[];srv.pdf_asset_responses=[]
    c=browser.new_context(viewport={'width':w,'height':h},has_touch=touch,is_mobile=touch,service_workers='block',accept_downloads=True)
    outside=[];sent=[];errors=[];alerts=[];downloads=[];assets=[];held=[];delay=[False]
    def guard(route):
        req=route.request;u=req.url
        if not u.startswith(origin+'/'):outside.append(u);return route.abort()
        if req.method=='POST' and not (u.endswith('/api/workspace') and req.post_data_json.get('action') in {'list','favorite-state'}):sent.append(u);return route.abort()
        if u.startswith(origin+pd.PREFIX):assets.append(u[len(origin+pd.PREFIX):])
        if req.method=='GET' and u.endswith('/api/session') and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    c.route('**/*',guard)
    r=c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic PDF citation fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)});assert r.ok,r.text()
    p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda d:(alerts.append(d.message),d.dismiss()));p.on('download',lambda d:downloads.append(d.suggested_filename));install_observer(p)
    p.goto(origin,wait_until='domcontentloaded');p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&documentSearchAllowed()');assert p.evaluate('()=>chatReady') is ready
    assert not assets and not srv.pdf_asset_requests and not srv.pdf_asset_responses,'PDF worker assets before explicit request'
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click());d=p.get_by_role('dialog',name='Find exact text on device',exact=True)
    field=p.locator('#message');pick=p.locator('#attachments');send=p.get_by_role('button',name='Send message',exact=True);hint=p.locator('#document-search-recipient-description')
    choose=d.get_by_label('Choose local document',exact=True);status=d.get_by_role('status');start=d.get_by_role('button',name='Search document',exact=True);verified=d.get_by_text('Verified literal search',exact=True)
    def close(action=None):
        (action or (lambda:tap(d.get_by_role('button',name='Cancel',exact=True))))();expect(d).to_have_count(0,timeout=10000);p.wait_for_function('()=>searchWorkers.created===searchWorkers.terminated',timeout=10000)
    def clear():p.evaluate('()=>clearAttachments()');field.fill('')
    def begin(command,desc):
        field.fill(command);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute('aria-describedby','document-search-recipient-description');tap(send);expect(d).to_be_visible();assert field.input_value()==command
    def check(raw,records,query,name):
        expect(verified).to_be_visible(timeout=30000);v=p.evaluate('()=>searchTestResult');pdf_result(raw,records,query,v)
        expect(d.get_by_text(re.compile(rf'^{v["total"]} exact literal matches across {len(records)} verified physical PDF pages'))).to_be_visible()
        digest=hashlib.sha256(raw).hexdigest();assert digest in d.inner_text() and name in d.inner_text()
        rows=d.locator('article');assert rows.count()==len(v['hits'])
        for i,x in enumerate(v['hits']):
            row=rows.nth(i);expect(row.locator('strong')).to_have_text(f'Match {i+1} · Physical PDF page {x["record"]}');expect(row.locator('small')).to_contain_text(digest);expect(row.locator('small')).to_contain_text(f'offsets [{x["start"]}, {x["end"]})');expect(row.locator('mark')).to_have_text(query)
        empty=[i+1 for i,t in enumerate(records) if not t.strip()]
        if empty:expect(d.get_by_text('No selectable text on physical page(s) '+', '.join(map(str,empty)),exact=False)).to_be_visible()
        if not v['total']:expect(d.get_by_text('No literal match in the complete verified selectable-text corpus.',exact=False)).to_be_visible()
        assert d.locator('img,a,iframe,script').count()==0 and d.get_by_role('button',name=re.compile('Download|Add to chat')).count()==0
        assert d.evaluate('d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}')
        return v
    def run(raw,records,query,name='sample.pdf',attached=False,command=None):
        command=command or f'Find "{query}" in this document'
        if attached:pick.set_input_files(file(name,raw));begin(command,DEVICE)
        else:begin(command,MISSING);choose.set_input_files(file(name,raw));tap(start)
        v=check(raw,records,query,name)
        if attached:
            digest=p.evaluate('''async()=>{const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}''');assert digest==hashlib.sha256(raw).hexdigest()
        close();clear();return v
    raw=generated_pdf(PAGES)
    v=run(raw,PAGES,QUERY,'contract.pdf',attached=True);assert v['total']==3 and [h['record'] for h in v['hits']]==[1,1,4]
    near=('Find "cancellation fee" in this PDF','Find "cancellation fee" in the attached PDF','Find "cancellation fee" in this attached PDF','Find "cancellation fee" in attached PDF')
    # The shared refusal-only safety net recognizes these exact unsupported
    # local PDF near-matches even without a chosen file. No parser/resource
    # request, upload or provider route is authorized by a refusal.
    shared_hint=p.locator('#private-file-refusal-description')
    for command in near:
        before=p.evaluate('()=>[searchAllWorkers,searchFileReads]')
        asset_counts=(len(assets),len(srv.pdf_asset_requests),len(srv.pdf_asset_responses))
        field.fill(command);expect(hint).to_be_hidden()
        expect(shared_hint).to_have_text('This local file action is not supported. Nothing uploaded or sent to a model.')
        expect(send).to_have_attribute('aria-describedby','private-file-refusal-description')
        expect(send).to_be_enabled();tap(send)
        expect(p.locator('#turn-status')).to_have_text('This local file action is not supported by the private tools. No file or chat sent; your draft and files are retained.')
        assert field.input_value()==command and p.evaluate('()=>selectedFiles.length===0')
        assert p.evaluate('()=>[searchAllWorkers,searchFileReads]')==before
        assert (len(assets),len(srv.pdf_asset_requests),len(srv.pdf_asset_responses))==asset_counts
        assert not p.locator('dialog[open]').count() and not sent and not outside
    pick.set_input_files(file('contract.pdf',raw));before=len(assets);server_before=len(srv.pdf_asset_requests);responses_before=len(srv.pdf_asset_responses)
    for command in near:
        field.fill(command);expect(hint).to_have_text(REFUSE);expect(send).to_be_enabled();tap(send);expect(p.locator('#turn-status')).to_contain_text('No file or chat sent');expect(d).to_have_count(0);assert field.input_value()==command
        digest=p.evaluate('async()=>{const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),x=>x.toString(16).padStart(2,"0")).join("")}')
        assert digest==hashlib.sha256(raw).hexdigest() and len(assets)==before and len(srv.pdf_asset_requests)==server_before and len(srv.pdf_asset_responses)==responses_before and not sent and not outside
    for command in ('What is the cancellation fee in this PDF?','Summarize the attached PDF','Find "news" on the web','Find restaurants nearby'):
        field.fill(command);expect(hint).to_be_hidden()
        if ready:expect(send).to_be_enabled()
    clear()
    # Only actual [Page 99] text matches. Never synthetic page labels or empty
    # notices. The exact Tamil wrapper also routes a literal selectable query.
    assert run(raw,PAGES,'[Page 99]',command='இந்த ஆவணத்தில் "[Page 99]" என்பதைத் தேடு')['total']==1
    assert run(raw,PAGES,'[Page 1]')['total']==0
    assert run(raw,PAGES,'No selectable text')['total']==0
    cross=['cancellation','fee'];assert run(generated_pdf(cross),cross,QUERY)['total']==0
    unicode=['தமிழ் 😀 தமிழ்'];v=run(unicode_pdf(unicode[0]),unicode,'தமிழ்','தமிழ்.pdf',command=TA);assert v['total']==2 and v['hits'][1]['start']==9
    if w==1363:
        many=['a'*85];v=run(generated_pdf(many,page_width=1400),many,'a');assert v['total']==85 and len(v['hits'])==50
        # Compare the unchanged existing extraction worker on exact same
        # generated fixture. Test-only independent old run, not a second parser
        # in the actual production literal-search workflow.
        old=p.evaluate('''async ([url,b])=>{const w=new Worker(url,{type:'module'});try{return await new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('old parser timeout')),20000);w.onmessage=e=>{clearTimeout(t);resolve(e.data)};w.onerror=e=>{clearTimeout(t);reject(Error(e.message))};const buffer=new Uint8Array(b).buffer;w.postMessage({buffer,start:1,end:20},[buffer]);})}finally{w.terminate()}}''',[pd.PREFIX+'extract-worker.mjs',list(raw)])
        expected='\n\n'.join(f'[Page {i+1}]\n'+(text or '[No selectable text on this page.]') for i,text in enumerate(PAGES));assert old['ok'] and old['text']==expected and not old['truncated'] and old['end']==len(PAGES),(old,expected)
    # All-empty, password, >20 pages, late unsupported geometry and complete
    # char budget are refused, even when earlier matching content exists.
    begin(EN,MISSING)
    failures=[(generated_pdf(['','']), 'No selectable text found'),(generated_pdf(PAGES,encrypted='test-only'), 'Encrypted'),(generated_pdf(['cancellation fee']+['']*20), 'at most 20 pages'),(generated_pdf(['cancellation fee','late page'],bad_geometry=True),'could not be completely extracted'),(generated_pdf(['cancellation fee','a'*16000],page_width=20000,font_size=1),'could not be completely extracted'),(b'%PDF-1.7\nnot a document\n%%EOF','could not be completely extracted')]
    for bad,expected in failures:
        choose.set_input_files(file('bad.pdf',bad));tap(start);expect(status).to_contain_text(expected,timeout=30000);expect(verified).to_be_hidden();expect(d.locator('article')).to_have_count(0)
    choose.set_input_files(file('good.pdf',raw));tap(start);check(raw,PAGES,QUERY,'good.pdf');close();clear()
    # The new route must revalidate genuine selected input and current owner
    # after all parser work; held final source reread, temp transition, then
    # real account-cookie swap (including a zero-match result).
    begin(EN,MISSING);choose.set_input_files(file('held.pdf',raw))
    p.evaluate('''()=>{const native=FileReader.prototype.readAsArrayBuffer;window.searchReadNative=native;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.pdf'&&++n===2){window.heldSearchRead={reader:this,file:f};return;}return native.call(this,f)}}''')
    tap(start);p.wait_for_function('()=>Boolean(window.heldSearchRead)');expect(verified).to_be_hidden();delay[0]=True;p.evaluate('()=>searchReadNative.call(heldSearchRead.reader,heldSearchRead.file)')
    until=monotonic()+8
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1;close(lambda:p.evaluate("()=>switchThread('__temp__')"))
    try:held.pop().continue_()
    except Exception:pass
    p.evaluate('()=>{FileReader.prototype.readAsArrayBuffer=searchReadNative;delete window.heldSearchRead;delete window.searchReadNative;}');assert not p.evaluate('()=>documentSearchAllowed()')
    if w in (390,1363):
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function('()=>documentSearchAllowed()');clear();command='Find "[Page 1]" in this document' if w==390 else EN
        begin(command,MISSING);choose.set_input_files(file('held.pdf',raw))
        p.evaluate('''()=>{const node=document.querySelector('.document-search-dialog > section'),hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.pdfRaceVisible=0;Object.defineProperty(node,'hidden',{get(){return hp.get.call(this)},set(v){if(v===false)pdfRaceVisible++;return hp.set.call(this,v)}});const native=FileReader.prototype.readAsArrayBuffer;window.searchReadNative=native;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.pdf'&&++n===2){window.heldSearchRead={reader:this,file:f};return;}return native.call(this,f)}}''')
        tap(start);p.wait_for_function('()=>Boolean(window.heldSearchRead)');expect(verified).to_be_hidden();assert p.evaluate('()=>pdfRaceVisible===0&&searchWorkers.created===searchWorkers.terminated')
        assert p.evaluate('()=>searchTestResult.total')==(0 if w==390 else 3)
        other=browser.new_context()
        try:
            r=other.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Other synthetic owner','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)});assert r.ok,r.text();c.add_cookies(other.cookies());p.evaluate('()=>searchReadNative.call(heldSearchRead.reader,heldSearchRead.file)');expect(d).to_have_count(0,timeout=20000);assert p.evaluate('()=>pdfRaceVisible===0')
        finally:p.evaluate('()=>{FileReader.prototype.readAsArrayBuffer=searchReadNative;delete window.searchReadNative;}');other.close()
    assert not outside and not sent and not errors and not alerts and not downloads,(outside,sent,errors,alerts,downloads)
    # Native nested module-worker requests need not emit Playwright context
    # route events (engine-dependent). Require all exact actual server GETs,
    # including the nested parser, from this freshly observed context. Keep
    # route-level outside/POST and fixed-asset allowlist guards separately.
    expected_assets={pd.SEARCH_NAME,'pdf.min.mjs','pdf.worker.min.mjs','resources.bin'}
    if w==1363:expected_assets.add('extract-worker.mjs')
    server_assets={path[len(pd.PREFIX):] for path in srv.pdf_asset_requests}
    assert server_assets==expected_assets,server_assets
    server_responses={(path[len(pd.PREFIX):],code) for path,code in srv.pdf_asset_responses}
    assert server_responses=={(name,200) for name in expected_assets},server_responses
    assert len(srv.pdf_asset_requests)==len(srv.pdf_asset_responses)
    assert set(assets)<=expected_assets,assets
    assert p.evaluate('()=>searchWorkers.created===searchWorkers.terminated');c.close();print(f'PASS {engine} {"ready" if ready else "keyless"} {w}: actual PDF.js page indices/counts/UTF16 offsets, old label budgets, no synthesized labels/OCR, complete refusal, account/session/Temp, zero upload/provider/external.',flush=True)


def main():
    assert pd.available(),'Pinned PDF.js assets required by the existing ordinary workspace CI gate'
    widths={int(x) for x in os.getenv('PDF_LITERAL_WIDTHS','1363,390,320').split(',')}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv('PDF_LITERAL_ENGINE','chromium,webkit').split(','):
            args={'headless':True};custom=os.getenv('OXYGEN_TEST_'+engine.upper())
            if custom:args['executable_path']=custom
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and (engine!='chromium' or 1363 not in widths):continue
                    adapter=Adapter(ready);srv=ThreadingHTTPServer(('127.0.0.1',0),partial(RecordedResponseQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())));srv.accounts=Accounts(Path(tmp)/(engine+('-ready' if ready else '-keyless')),lambda path:Chat(path,adapter));srv.local_personal_keys=False
                    origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(1363,936,False)] if ready else [(1363,936,False),(390,844,True),(320,640,True)]):
                            if w in widths:exercise(browser,origin,w,h,touch,engine,ready,srv)
                        assert not adapter.calls
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()
if __name__=='__main__':main()
