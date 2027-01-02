"""Real device-only PDF review/download, source privacy and failure paths.
No private documents, provider calls, remote resources, or browser security bypass.
"""
import base64
import hashlib
import io
import os
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from PIL import Image
from pypdf import PdfReader,PdfWriter
from pypdf.actions import JavaScript
from weasyprint import HTML
from playwright.sync_api import sync_playwright,expect
from app import Chat,Handler,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.pdf_device import PREFIX,available
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_local_command_preflight import assert_reviewed_space_return
from tests.test_pdf_device import pdf_blank


def pdf_html(pages):
    body=''.join('<section style="break-after:page"><p>'+text+'</p></section>' for text in pages)
    return HTML(string='<html><style>@page{size:A4} body{font:12pt Noto Sans Tamil,DejaVu Sans,sans-serif}</style>'+body+'</html>').write_pdf()


def fixture_variants():
    invoice=pdf_html(['Invoice 1234 — Total 27.50','Payment reference X19; retain this original.'])
    report=pdf_html(['Research Report: findings &amp; methods.','தமிழ் மொழியில் அறிக்கை — Résumé en français.'])
    notes=pdf_html(['Meeting notes: agree next steps','Second page: task owner and due date','Third page: do not extract unless selected.'])
    bad=PdfWriter();bad.append(PdfReader(io.BytesIO(invoice)));bad.add_open_action(JavaScript("app.alert('synthetic forbidden PDF action'); app.launchURL('https://example.invalid/forbidden-pdf-action',true);"))
    out=io.BytesIO();bad.write(out);action=out.getvalue()
    encrypted=PdfWriter();encrypted.append(PdfReader(io.BytesIO(invoice)));encrypted.encrypt('password-fixture');out=io.BytesIO();encrypted.write(out);locked=out.getvalue()
    empty=PdfWriter();empty.append(PdfReader(io.BytesIO(invoice)));empty.encrypt('',owner_password='owner-fixture');out=io.BytesIO();empty.write(out);empty_locked=out.getvalue()
    image=Image.new('RGB',(120,120),'white');out=io.BytesIO();image.save(out,format='PDF');scanned=out.getvalue()
    return {'invoice':invoice,'report':report,'notes':notes,'action':action,'encrypted':locked,'empty-password':empty_locked,'scanned':scanned,'base14':pdf_blank()}


class RecordedQuiet(Quiet):
    def do_GET(self):
        if self.path.startswith(PREFIX):self.server.pdf_asset_requests.append(self.path)
        return super().do_GET()


def exercise(browser,origin,width,height,touch,local,fixtures,engine,srv):
    srv.pdf_asset_requests=[]
    # Do not intercept and fulfill application responses. The real served
    # worker, pinned module, verified resources and CSP all run as shipped.
    # No outside calls are allowed; any unexpected attempt is a failed test.
    c=browser.new_context(viewport={'width':width,'height':height},has_touch=touch,is_mobile=touch,service_workers='block',accept_downloads=True)
    outside=[];forbidden=[];errors=[];pdfAssets=[];requests=[];dialogs=[]
    def guard(route):
        u=route.request.url
        if not u.startswith(origin+'/'):
            outside.append(u);return route.abort()
        if route.request.method=='POST' and (any(x in u for x in ('/api/chat','/api/attachments','/api/transcribe','/api/tts','/api/image'))):
            forbidden.append(u);return route.abort()
        return route.continue_()
    c.route('**/*',guard)
    if not local:
        r=c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'PDF fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(20)})
        assert r.status==200,r.text()
    p=c.new_page();p.on('pageerror',lambda error:errors.append(str(error)));p.on('dialog',lambda dialog:(dialogs.append(dialog.message),dialog.dismiss()))
    p.on('request',lambda request:(requests.append((request.method,request.url,request.post_data if request.method=='POST' else None)),pdfAssets.append(request.url) if PREFIX in request.url else None))
    # Instrument real Worker. No mock worker message or disabled CSP.
    p.add_init_script('''(()=>{const Original=window.Worker;window.pdfWorkers={created:0,terminated:0};window.Worker=class extends Original{constructor(...args){super(...args);this.pdf=String(args[0]).includes('/pdf-device/');if(this.pdf)pdfWorkers.created++;}terminate(){if(this.pdf)pdfWorkers.terminated++;return super.terminate();}};})();''')
    p.goto(origin,wait_until='domcontentloaded');p.wait_for_function('() => workspaceStatusResolved && !input.disabled && pdfDeviceAllowed()')
    assert not pdfAssets and not srv.pdf_asset_requests,'PDF assets loaded before explicit extraction'
    tap=(lambda locator:locator.tap()) if touch else (lambda locator:locator.click())
    def space(action,**kw):
        r=c.request.post(origin+'/api/workspace',headers={'Origin':origin},data={'action':action,**kw});assert r.status==200,r.text();return r.json()
    def files():return space('list')['files']
    def open_pdf():
        tap(p.get_by_role('button',name='Add files and more',exact=True));tap(p.locator('#pdf-device-file-tool'))
        d=p.get_by_role('dialog',name='Read PDF on device',exact=True);expect(d).to_be_visible();return d
    def pick(d,name,raw):
        d.get_by_label('Choose PDF').set_input_files({'name':name,'mimeType':'application/pdf','buffer':raw})
    def fits(d):
        assert d.evaluate('d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}'),d.evaluate('d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})')
    def extract(d):
        tap(d.get_by_role('button',name='Extract text',exact=True));expect(d.get_by_role('textbox',name='Review extracted text')).to_be_visible(timeout=24000);fits(d);return d.get_by_role('textbox',name='Review extracted text')
    def close(d):tap(d.get_by_role('button',name='Cancel',exact=True));expect(d).to_have_count(0)
    def download(d,label):
        with p.expect_download(timeout=15000) as result:tap(d.get_by_role('button',name=label,exact=True))
        dl=result.value;return dl.suggested_filename,Path(dl.path()).read_text(encoding='utf-8')
    assert files()==[]
    # Desktop/mobile local file: no upload on choosing, parsing or export.
    d=open_pdf();fits(d);pick(d,'invoice.pdf',fixtures['invoice']);assert not pdfAssets
    assert d.get_by_role('button',name='Download TXT').is_disabled()
    review=extract(d);value=review.input_value();assert '[Page 1]' in value and '[Page 2]' in value and 'Invoice 1234' in value and '27.50' in value,value
    assert 'Payment reference X19' in value
    review.fill(value+'\nReviewed & <img src=x onerror=alert(1)>')
    name,text=download(d,'Download TXT');assert name.endswith('.txt') and text.endswith('Reviewed & <img src=x onerror=alert(1)>')
    name,md=download(d,'Download Markdown');assert name.endswith('.md') and '    [Page 1]' in md and '    Reviewed &' in md
    assert files()==[] and p.locator('#message').input_value()=='' and d.locator('img').count()==0
    tap(d.get_by_role('button',name='Add reviewed text to chat draft',exact=True));expect(d).to_have_count(0,timeout=10000);assert 'Reviewed & <img src=x onerror=alert(1)>' in p.locator('#message').input_value();assert files()==[]
    p.locator('#message').fill('')
    # Actual multi-language report and selected-range notes. Page labels are
    # the original page indices, never a fabricated OCR/viewer result.
    d=open_pdf();pick(d,'report.pdf',fixtures['report']);value=extract(d).input_value();assert 'Research Report' in value and 'Résumé en français' in value and 'தமிழ்' in value,value;close(d)
    d=open_pdf();pick(d,'notes.pdf',fixtures['notes']);d.get_by_label('From page').fill('2');d.get_by_label('To page').fill('2');value=extract(d).input_value();assert value.startswith('[Page 2]') and 'Second page' in value and 'Third page' not in value and '[Page 1]' not in value;close(d)
    # No GPL fallback fonts are served; actual common non-embedded Helvetica text works.
    d=open_pdf();pick(d,'base14.pdf',fixtures['base14']);assert 'Private PDF fixture' in extract(d).input_value();close(d)
    # Execute the real parser on a PDF containing an embedded JS action;
    # reading text never runs that action or navigates to its URL.
    d=open_pdf();pick(d,'action.pdf',fixtures['action']);assert 'Invoice 1234' in extract(d).input_value();assert not dialogs and not outside;close(d)
    for k,notice in [('encrypted','Encrypted'),('empty-password','Encrypted'),('scanned','No selectable text')]:
        d=open_pdf();pick(d,k+'.pdf',fixtures[k]);tap(d.get_by_role('button',name='Extract text',exact=True));expect(d.get_by_role('status')).to_contain_text(notice,timeout=24000)
        assert d.get_by_role('button',name='Download TXT').is_disabled() and d.get_by_role('button',name='Add reviewed text to chat draft').is_disabled();close(d)
    d=open_pdf();pick(d,'invalid.pdf',b'not a PDF file');tap(d.get_by_role('button',name='Extract text',exact=True));expect(d.get_by_role('status')).to_contain_text('valid header',timeout=24000);close(d)
    d=open_pdf();pick(d,'large.pdf',b'%PDF-1.4\n'+b'x'*(5*1024*1024));tap(d.get_by_role('button',name='Extract text',exact=True));expect(d.get_by_role('status')).to_contain_text('up to 5 MiB');close(d)
    if engine=='chromium' and width==1363 and not local:
        d=open_pdf();pick(d,'long.pdf',pdf_html([' '.join(['Bounded report content']*200)]*5));value=extract(d).input_value();expect(d.get_by_role('status')).to_contain_text('Text limit reached');assert 15000<len(value)<=16000;close(d)

    # Scope change before processing and after a reviewed result must retire
    # the chooser rather than applying text to a different or temporary chat.
    d=open_pdf();pick(d,'notes.pdf',fixtures['notes']);p.evaluate("async()=>await switchThread('__temp__')");expect(d).to_have_count(0);p.wait_for_function("()=>activeThreadId==='__temp__'")
    tap(p.get_by_role('button',name='Add files and more',exact=True));assert not p.locator('#pdf-device-file-tool').is_visible();p.evaluate("()=>setAttachmentMenu(false)")
    p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    d=open_pdf();pick(d,'invoice.pdf',fixtures['invoice']);extract(d);p.evaluate("async()=>await switchThread('__temp__')");expect(d).to_have_count(0);assert 'Invoice 1234' not in p.locator('#message').input_value()
    p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    # Immediate cancellation across scope while actual worker is initializing.
    d=open_pdf();pick(d,'invoice.pdf',fixtures['invoice']);p.evaluate("async()=>{document.querySelector('.pdf-device-dialog .ws-primary').click();await new Promise(r=>setTimeout(r,10));await switchThread('__temp__');}");expect(d).to_have_count(0)
    p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    # Existing private saved file - explicit acquisition, actual separate
    # download, unchanged original. Then rename invalidates review.
    fid=space('upload',name='saved.pdf',data=base64.b64encode(fixtures['invoice']).decode())['id']
    if touch:tap(p.locator('#sidebar-toggle'))
    tap(p.locator('#sidebar-space-btn'));expect(p.locator('#space-view')).to_be_visible();tap(p.locator('#space-view').get_by_role('button',name='All',exact=True))
    def open_saved(name):
        tap(p.get_by_role('button',name='More options for '+name,exact=True));menu=p.get_by_role('dialog',name=name,exact=True);tap(menu.get_by_role('button',name='Read PDF on device',exact=True));d=p.get_by_role('dialog',name='Read PDF on device',exact=True);expect(d).to_be_visible();return d
    d=open_saved('saved.pdf');v=extract(d).input_value();assert 'Invoice 1234' in v
    name,text=download(d,'Download TXT')
    # Test-only diagnostic for the synthetic saved invoice. Keep both prior
    # filename/content expectations, and compare the complete reviewed text
    # to the actual download. Accept only the observed exact WebKit variant.
    evidence=(f'engine={engine} {width}x{height} filename={name!r} '
              f'expected_preview_chars={len(v)} actual_chars={len(text)} '
              f'expected_sha256={hashlib.sha256(v.encode()).hexdigest()} '
              f'actual_sha256={hashlib.sha256(text.encode()).hexdigest()} '
              f'expected_preview={v[:180]!r} actual_download={text[:180]!r}')
    print('Saved PDF download diagnostic:',evidence,flush=True)
    assert saved_pdf_filename_matches(engine,name),evidence
    assert 'Invoice 1234' in text,evidence
    assert text==v,evidence
    assert len(files())==1
    original=space('download',source='generated',id=fid);assert base64.b64decode(original['data'])==fixtures['invoice']
    if engine=='chromium' and width==1363 and not local:
        # Preserve the actual source API response; delay only its delivery to
        # reproduce the review/scope race deterministically. No mocked data.
        downloads=[];p.on('download',lambda dl:downloads.append(dl.suggested_filename))
        p.evaluate("""()=>{const real=window.fetch;window.pdfReviewGate={mode:'idle'};window.fetch=async(url,opts)=>{
            let target=false;try{const b=JSON.parse(opts?.body||'{}');target=b.action==='pdf-device-source'&&b.includeBytes===false}catch{}
            const gate=window.pdfReviewGate;if(!target||gate.mode==='idle')return real(url,opts);
            const mode=gate.mode;gate.mode='idle';gate.entered=true;
            if(mode==='timeout')return new Promise((resolve,reject)=>{const stop=()=>reject(new DOMException('Abort','AbortError'));if(opts.signal.aborted)stop();else opts.signal.addEventListener('abort',stop,{once:true});});
            const response=await real(url,opts),read=response.json.bind(response);
            response.json=async()=>{const result=await read();await new Promise(resolve=>gate.release=resolve);return result;};return response;
        };}""")
        def arm(mode):p.evaluate("mode=>{window.pdfReviewGate={mode};}",mode)
        def await_gate():p.wait_for_function("()=>typeof window.pdfReviewGate.release==='function'")
        def release():p.evaluate("()=>window.pdfReviewGate.release()")
        baseline=len(downloads);rev=d.get_by_role('textbox',name='Review extracted text');actual=rev.input_value()
        arm('delay');tap(d.get_by_role('button',name='Download TXT',exact=True));await_gate();assert rev.evaluate('el=>el.readOnly')
        rev.evaluate("el=>{el.value='programmatic newer reviewed text';el.dispatchEvent(new Event('input',{bubbles:true}));}");release()
        expect(d.get_by_role('status')).to_contain_text('Review changed');assert len(downloads)==baseline and rev.input_value()=='programmatic newer reviewed text'
        assert not rev.evaluate('el=>el.readOnly');rev.fill(actual)
        # Check the same snapshot guard for Add-to-draft, preserving prior draft.
        arm('delay');tap(d.get_by_role('button',name='Add reviewed text to chat draft',exact=True));await_gate();assert rev.evaluate('el=>el.readOnly')
        rev.evaluate("el=>{el.value='changed during draft check';el.dispatchEvent(new Event('input',{bubbles:true}));}");release()
        expect(d.get_by_role('status')).to_contain_text('Review changed');assert 'changed during draft check' not in p.locator('#message').input_value();rev.fill(actual)
        # An actual fetch waiting for abort must time out under the production
        # 10-second deadline, not leave the dialog frozen or export a copy.
        arm('timeout');tap(d.get_by_role('button',name='Download TXT',exact=True));expect(d.get_by_role('status')).to_contain_text('timed out',timeout=15000);assert len(downloads)==baseline and rev.input_value()==actual and not d.get_by_role('button',name='Download TXT',exact=True).is_disabled()
        # Retire while exact private source metadata delivery is pending.
        arm('delay');tap(d.get_by_role('button',name='Add reviewed text to chat draft',exact=True));await_gate();p.evaluate("async()=>await switchThread('__temp__')");expect(d).to_have_count(0);release();assert 'Invoice 1234' not in p.locator('#message').input_value();assert len(downloads)==baseline
        p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");p.evaluate("async()=>await window.openSpaceView('All')");d=open_saved('saved.pdf');extract(d)
    space('rename',name='renamed.pdf',source='generated',id=fid);tap(d.get_by_role('button',name='Download TXT',exact=True));expect(d.get_by_role('status')).to_contain_text('changed');assert d.get_by_role('button',name='Download TXT').is_disabled();close(d)
    # Reopen Space to refresh a rename performed from the separate API client.
    tap(p.locator('#space-view').get_by_role('button',name='Back to chat',exact=True))
    space_command='Extract text from this PDF'
    p.locator('#message').fill(space_command);assert p.evaluate("()=>selectedFiles.length===0")
    p.evaluate("async()=>await window.openSpaceView('All')")
    # Space source can explicitly return reviewed text to the captured normal draft.
    d=open_saved('renamed.pdf');extract(d);space_view_at_add=p.evaluate("()=>workspaceViewEpoch")
    tap(d.get_by_role('button',name='Add reviewed text to chat draft',exact=True));expect(d).to_have_count(0,timeout=10000)
    assert 'Invoice 1234' in p.locator('#message').input_value() and p.locator('.chat').is_visible()
    assert_reviewed_space_return(p,p.locator('#message'),p.get_by_role('button',name='Send message',exact=True),space_command,space_view_at_add)
    p.locator('#message').fill('')
    # A real account logout invalidates a previously reviewed saved source.
    if not local and width==1363 and engine=='chromium':
        if touch:tap(p.locator('#sidebar-toggle'))
        tap(p.locator('#sidebar-space-btn'));expect(p.locator('#space-view')).to_be_visible();tap(p.locator('#space-view').get_by_role('button',name='All',exact=True));d=open_saved('renamed.pdf');extract(d)
        checked_counters=p.evaluate('pdfWorkers');assert checked_counters['created']==checked_counters['terminated'];
        logout=c.request.post(origin+'/auth/logout',headers={'Origin':origin},data={});assert logout.status==200,logout.text()
        tap(d.get_by_role('button',name='Download TXT',exact=True));
        # A real server session rejection retires the workspace; no export.
        p.wait_for_function("()=>typeof workspaceSessionBlocked!=='undefined'&&workspaceSessionBlocked||!document.querySelector('.pdf-device-dialog[open]')",timeout=10000)

    # Only initial approved raw saved response and exact metadata checks use
    # the owner-scoped endpoint. No local PDF or extracted text went to it.
    for method,url,body in requests:
        if method=='POST' and body and 'pdf-device-source' in body:
            import json
            msg=json.loads(body);assert set(msg)=={'action','id','source','includeBytes'},msg
    asset_names={path[len(PREFIX):] for path in srv.pdf_asset_requests};assert asset_names=={'extract-worker.mjs','pdf.min.mjs','pdf.worker.min.mjs','resources.bin'},asset_names
    counters=checked_counters if not local and width==1363 and engine=='chromium' else p.evaluate('pdfWorkers');assert counters['created']>0 and counters['created']==counters['terminated'],counters
    assert not outside and not forbidden and not errors and not dialogs,(outside,forbidden,errors,dialogs)
    print(f'PASS {engine} {width}x{height} {"local" if local else "signed-in"}: invoice/report Tamil/selected notes, TXT/MD actual downloads, draft-only, encrypted/scanned/malformed/oversize, inert PDF action, scope/cancel, saved source revalidation, immutable original, four fixed assets, workers released',flush=True)
    c.close()


def exercise_warm_offline(browser,origin,srv,fixture):
    # Keep the actual browser HTTP cache enabled (route interception disables
    # it). The workspace is already open; only immutable PUBLIC tool bytes
    # can be in the cache. Then force network offline for another local file.
    c=browser.new_context(viewport={'width':390,'height':844},accept_downloads=True)
    p=c.new_page();p.goto(origin);p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&pdfDeviceAllowed()')
    def read():
        p.get_by_role('button',name='Add files and more',exact=True).click();p.locator('#pdf-device-file-tool').click()
        d=p.get_by_role('dialog',name='Read PDF on device');d.get_by_label('Choose PDF').set_input_files({'name':'base14.pdf','mimeType':'application/pdf','buffer':fixture})
        d.get_by_role('button',name='Extract text').click();expect(d.get_by_role('textbox',name='Review extracted text')).to_be_visible(timeout=24000)
        assert 'Private PDF fixture' in d.get_by_role('textbox',name='Review extracted text').input_value();return d
    d=read();d.get_by_role('button',name='Cancel',exact=True).click();count=len(srv.pdf_asset_requests);c.set_offline(True)
    d=read()
    with p.expect_download() as download:d.get_by_role('button',name='Download TXT',exact=True).click()
    assert 'Private PDF fixture' in Path(download.value.path()).read_text(encoding='utf-8')
    assert len(srv.pdf_asset_requests)==count
    print('PASS chromium warm open local workspace, network offline: actual PDF to TXT, zero server asset requests; no private cache',flush=True)
    c.close()


def saved_pdf_filename_matches(engine,name):
    # Ubuntu WebKit 27.2 normalizes spaces in the suggested filename (CI
    # job 164300628863); it still downloads the same complete text bytes.
    # Only these two exact filenames, and the second only on WebKit.
    return name=='saved - extracted text.txt' or (engine=='webkit' and name=='saved_-_extracted_text.txt')


def check_saved_pdf_filename_contract():
    canonical='saved - extracted text.txt'
    normalized='saved_-_extracted_text.txt'
    assert saved_pdf_filename_matches('chromium',canonical)
    assert saved_pdf_filename_matches('webkit',canonical)
    assert saved_pdf_filename_matches('webkit',normalized)
    assert not saved_pdf_filename_matches('chromium',normalized)
    for invalid in ('saved_-_extracted_text.md','saved - extracted text.txt.exe',
                    'other - extracted text.txt','prefix-saved - extracted text.txt',
                    'saved - extracted text (1).txt','saved_extracted_text.txt','unknown.txt'):
        assert not saved_pdf_filename_matches('webkit',invalid),invalid
        assert not saved_pdf_filename_matches('chromium',invalid),invalid


def main():
    check_saved_pdf_filename_contract()
    assert available(),'Run scripts/prepare_pdf_device.py before this exact browser test.'
    fixtures=fixture_variants()
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp)
        for engine in ('chromium','webkit'):
            kwargs={'headless':True}
            if engine=='chromium' and os.getenv('OXYGEN_TEST_CHROMIUM'):kwargs['executable_path']=os.environ['OXYGEN_TEST_CHROMIUM']
            browser=getattr(pw,engine).launch(**kwargs)
            try:
                for local in (False,True) if engine=='chromium' else (False,):
                    srv=ThreadingHTTPServer(('127.0.0.1',0),partial(RecordedQuiet,chat=Chat(root/'local.sqlite3',MockAdapter()) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    if not local:srv.accounts=Accounts(root/(engine+'-accounts'),lambda path:Chat(path,MockAdapter()));srv.local_personal_keys=False
                    origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        sizes=[(1363,936,False),(390,844,True),(320,640,True)] if engine=='chromium' and not local else [(1363,936,False)] if local else [(390,844,True)]
                        for w,h,touch in sizes:exercise(browser,origin,w,h,touch,local,fixtures,engine,srv)
                        if local and engine=='chromium':exercise_warm_offline(browser,origin,srv,fixtures['base14'])
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()

if __name__=='__main__':main()
