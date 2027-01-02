"""Actual private typed Word table cell fill and clear; no upload/provider."""
import base64,hashlib,json,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from backend.docx_device import CELL_VALUE_URL
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_docx_cell_value_device import (
    MIME,EN,CELL,TA,TA_CELL,V,fixture,op,oracle_case,target,assert_output
)
from docx import Document
import io

RAW=fixture()
DEVICE="Review a private Word cell value copy on this device. No model or upload."
MISSING="Choose one local DOCX to fill or clear a table cell. No model needed."
REFUSE="Use one exact Word Set cell or Clear cell command and one local DOCX. Nothing uploaded."
def payload(name="styled.docx",raw=RAW):return {"name":name,"mimeType":MIME if name.endswith(".docx") else "application/octet-stream","buffer":raw}
class CellQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==CELL_VALUE_URL:self.server.cell_http.append(int(code))
        return super().send_response(code,message)
def install_observer(p):
    p.add_init_script("""(()=>{
        const Real=window.Worker;window.cellWorkers={created:0,terminated:0};window.cellResult=null;window.cellProof=null;
        window.Worker=class extends Real{constructor(...a){super(...a);this.wordEdit=String(a[0]).includes('/cell-value-');
          if(this.wordEdit){cellWorkers.created++;this.addEventListener('message',e=>{
            if(e.data?.ok===true&&e.data.kind==='cell-value-word-source-proof')cellProof=e.data;
            if(e.data?.ok===true&&e.data.kind==='cell-value-word-edit'){
              cellResult=e.data;
              if(window.cellTamper==='address'){window.cellTamper=null;cellResult.before[1].address='p99';cellResult.after[1].address='p99';}
              else if(window.cellTamper==='label'){window.cellTamper=null;cellResult.before[1].text='forged unrelated row';cellResult.after[1].text='forged unrelated row';}
              else if(window.cellTamper==='offset'){window.cellTamper=null;cellResult.members[0].dataOffset=99;}
              else if(window.cellTamper==='bytes'){window.cellTamper=null;new Uint8Array(cellResult.output)[0]^=1;}
              else if(window.cellTamper==='member'){window.cellTamper=null;cellResult.members.find(m=>m.name==='word/document.xml').sourceSha256='a'.repeat(64);}
            }
          });}}
          terminate(){if(this.wordEdit){this.wordEdit=false;cellWorkers.terminated++;}return super.terminate();}};
        const make=URL.createObjectURL,issued=new Map();
        URL.createObjectURL=function(blob){
          const url=Reflect.apply(make,this,arguments);
          if(blob instanceof Blob&&blob.type==='application/vnd.openxmlformats-officedocument.wordprocessingml.document'&&cellResult&&blob.size===cellResult.outputSize){
            const sha=cellResult.outputSha256;
            issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>Array.from(new Uint8Array(h),v=>v.toString(16).padStart(2,'0')).join('')===sha).catch(()=>false));
          }return url;
        };
        window.cellVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;try{return await Promise.race([issued.get(url),new Promise(r=>{tm=setTimeout(()=>r(false),2000)})]);}finally{clearTimeout(tm);}};
    })()""")
def exercise(browser,server,origin,w,ready):
    touch=w<=390
    c=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];assets=[];ordinary=[];allow=[False];held=[];delay=[False];asset_start=len(server.cell_http)
    def guard(route):
        req=route.request;url=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",url):
            try:valid=not req.is_navigation_request() and req.frame.evaluate("url=>window.cellVerifiedBlob?.(url)",url) is True
            except Exception:valid=False
            if valid:return route.continue_()
            outside.append("unverified local blob");return route.abort()
        if not url.startswith(origin+"/"):outside.append("outside");return route.abort()
        if req.method=="POST":
            if url.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and allow[0] and url.endswith("/api/attachments"):
                allow[0]=False;ordinary.append("ordinary attachment initiation")
                return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked before transmission."}))
            else:sent.append(url.removeprefix(origin));return route.abort()
        if req.method=="GET" and "/cell-value-" in url:assets.append(url)
        if req.method=="GET" and url.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic Word table cell fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));install_observer(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof docxParagraphEditAllowed==='function'&&docxParagraphEditAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");attach=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True)
    hint=p.locator("#docx-paragraph-edit-recipient-description");fallback=p.locator("#private-file-refusal-description")
    modal=p.get_by_role("dialog",name="Edit Word table cell on device",exact=True)
    chooser=modal.get_by_label("Choose local DOCX",exact=True);start=modal.get_by_role("button",name="Prepare edited copy",exact=True)
    verified=modal.get_by_text("Verified Word cell value copy",exact=True);status=modal.get_by_role("status")
    download=modal.get_by_role("button",name="Download DOCX copy",exact=True,include_hidden=True)
    tap=lambda loc:loc.tap() if touch else loc.click()
    def clear():p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    def close():
        tap(modal.get_by_role("button",name="Cancel",exact=True));expect(modal).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>cellWorkers.created===cellWorkers.terminated")
    def begin(q,source=None):
        field.fill(q)
        if source is not None:attach.set_input_files(payload(raw=source))
        expect(hint).to_have_text(MISSING if source is None else DEVICE);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","docx-paragraph-edit-recipient-description")
        expect(fallback).to_be_hidden();tap(send);expect(modal).to_be_visible();expect(field).to_have_value(q)
        assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    def original():
        if p.evaluate("()=>selectedFiles.length"):
            assert p.evaluate("async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),v=>v.toString(16).padStart(2,'0')).join('')")==hashlib.sha256(RAW).hexdigest()
    def actual(q,operation,selected):
        begin(q,RAW if selected else None)
        if not selected:chooser.set_input_files(payload())
        tap(start);expect(verified).to_be_visible(timeout=35000)
        v=p.evaluate("()=>({...cellResult,output:undefined,sourceProof:cellProof})")
        expect(modal.get_by_text("Original stored paragraphs",exact=True)).to_be_visible()
        expect(modal.get_by_text("Edited stored paragraphs",exact=True)).to_be_visible()
        assert v["sourceSha256"] in modal.inner_text() and v["outputSha256"] in modal.inner_text()
        label=f'Table {operation["table"]} · row {operation["row"]} · column {operation["column"]} · paragraph 1'
        expect(modal.get_by_text(label+" · edited cell value",exact=True)).to_be_visible()
        assert not modal.locator("iframe,img,script,object,embed").count()
        with p.expect_download(timeout=30000) as got:tap(download)
        d=got.value;assert d.suggested_filename=="document-edited-copy.docx"
        assert_output(RAW,oracle_case(RAW,operation),v,d.path().read_bytes())
        expect(field).to_have_value(q);assert p.evaluate("()=>selectedFiles.length")==int(selected);original();close();clear()
    if ready:p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
    actual(TA if touch else EN,op(2 if touch else 1,V),True)
    if ready:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    actual(TA_CELL if touch else CELL,op(3,""),False)
    assert len(downloads)==2 and server.cell_http[asset_start:] and all(code==200 for code in server.cell_http[asset_start:]) and all(u==origin+CELL_VALUE_URL for u in assets)
    for q,needle in (('Clear cell in table 1 row 1 column 1 of this DOCX',"already contains exactly"),
                     ('Set cell in table 1 row 3 column 1 of this DOCX to "New"',"one simple cell"),
                     ('Set cell in table 2 row 1 column 2 of this DOCX to "New"',"one simple cell")):
        begin(q,RAW);tap(start);expect(status).to_contain_text(needle,timeout=35000);expect(verified).to_be_hidden();expect(download).to_be_disabled();original();close();clear()
    # Unsupported explicit local and compound requests must not even open
    # a worker, read selected bytes or initiate an attachment request.
    p.evaluate("""()=>{window.cellReads=0;const readers=FileReader.prototype,blobs=Blob.prototype;
       window.cellRestoreReads=[];
       for(const k of ['readAsArrayBuffer','readAsText','readAsDataURL','readAsBinaryString'])if(typeof readers[k]==='function'){
          const real=readers[k];cellRestoreReads.push(()=>readers[k]=real);
          readers[k]=function(f,...args){if(f instanceof File)cellReads++;return real.call(this,f,...args);};}
       for(const k of ['arrayBuffer','text','stream'])if(typeof blobs[k]==='function'){
          const real=blobs[k];cellRestoreReads.push(()=>blobs[k]=real);
          blobs[k]=function(...args){if(this instanceof File)cellReads++;return real.apply(this,args);};}
    }""")
    attach.set_input_files(payload());created=p.evaluate("()=>cellWorkers.created")
    near=('Fill cell in table 1 row 1 column 1 of this DOCX with "Blue"',
          'Set cell in table 1, row 1, column 1 to "Blue"',
          'Clear cell in table 1 row 1 column 1',
          'அட்டவணை 1 வரிசை 1 நெடுவரிசை 1 இல் உள்ள கலத்தை காலியாக்கு')
    for q in ('Set cell in table 0 row 1 column 1 of this DOCX to "new"',*near):
        field.fill(q);expect(hint).to_have_text(REFUSE);tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
        expect(modal).to_have_count(0);expect(field).to_have_value(q)
        assert p.evaluate("()=>cellWorkers.created")==created and p.evaluate("()=>cellReads")==0 and not sent
    p.evaluate("()=>cellRestoreReads.forEach(fn=>fn())")
    original()
    if ready:
        for q in ("Summarize this Word document in one short paragraph","How do I fill a Word table cell?",
                  'Set cell in table 1 row 2 column 1 of my website to "Blue"'):
            n=len(ordinary);field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_hidden();allow[0]=True;tap(send)
            expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked")
            p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert not allow[0] and len(ordinary)==n+1;original()
    clear()
    for q in near[1:]:
        field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_hidden()
        if ready:expect(send).to_be_enabled()
        else:expect(send).to_be_disabled()
    clear()
    p.evaluate("()=>{selectedFiles=[new File(['fixture'],'fabricated.docx')];renderAttachments();syncSendButton()}")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    if ready:
        for files in ([payload("wrong.txt",b"wrong")],[payload(),payload("other.txt",b"wrong")]):
            attach.set_input_files(files);field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
        for kind,needle in (("address","Original Word paragraph or member proof mismatch"),("label","Original Word paragraph or member proof mismatch"),
                            ("offset","ZIP layout"),("bytes","integrity mismatch"),("member","Original Word paragraph or member proof mismatch")):
            p.evaluate("x=>window.cellTamper=x",kind);begin(EN);chooser.set_input_files(payload());tap(start)
            expect(status).to_contain_text(needle,timeout=35000);expect(verified).to_be_hidden();expect(download).to_be_disabled()
            assert len(downloads)==2;close();clear()
        begin(CELL);chooser.set_input_files(payload());tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("()=>{cellResult.before[1].text='forged after review';cellResult.after[1].text='forged after review'}")
        tap(download);expect(status).to_contain_text("Original Word paragraph or member proof mismatch",timeout=15000);expect(verified).to_be_hidden();assert len(downloads)==2;close();clear()
        begin(EN);chooser.set_input_files(payload("changed.docx"));tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("""()=>{const real=FileReader.prototype.readAsArrayBuffer;window.cellNative=real;
          FileReader.prototype.readAsArrayBuffer=function(f){return real.call(this,f.name==='changed.docx'?new Blob([new Uint8Array(f.size)]):f)}}""")
        tap(download);expect(status).to_contain_text("selected Word file changed",timeout=15000);expect(verified).to_be_hidden()
        p.evaluate("()=>FileReader.prototype.readAsArrayBuffer=cellNative");assert len(downloads)==2;close();clear()
        # Even a programmatic immediate click after a genuine different
        # current draft cannot export the previously reviewed copy.
        begin(EN);chooser.set_input_files(payload());tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("""()=>{input.value='Unrelated draft after review';input.dispatchEvent(new Event('input',{bubbles:true}));
          [...document.querySelectorAll('.docx-paragraph-edit-dialog button')].find(b=>b.textContent==='Download DOCX copy')?.click();}""")
        expect(modal).to_have_count(0,timeout=10000);expect(field).to_have_value('Unrelated draft after review');assert len(downloads)==2;clear()
        # Hold the final source check, cancel, then release. No stale result.
        begin(CELL);chooser.set_input_files(payload("held.docx"))
        p.evaluate("""()=>{const real=FileReader.prototype.readAsArrayBuffer;window.cellNative=real;let n=0;
          FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.docx'&&++n===2){window.cellHeld={reader:this,file:f};return;}return real.call(this,f)}}""")
        tap(start);p.wait_for_function("()=>!!window.cellHeld");expect(verified).to_be_hidden();close()
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=cellNative;try{cellNative.call(cellHeld.reader,cellHeld.file)}catch{}delete window.cellHeld}")
        assert len(downloads)==2;expect(field).to_have_value(CELL);clear()
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
    p.evaluate("q=>{input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))}",EN)
    expect(modal).to_have_count(0);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");clear()
    token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session");task=pending_task(workspace,owner,digest(token))
    p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    before=p.evaluate("()=>cellWorkers.created")
    p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0);assert p.evaluate("()=>cellWorkers.created")==before
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>docxParagraphEditAllowed()");clear()
    # Account replacement after the actual output/source reread but before
    # the final authenticated check must never reveal or export.
    begin(EN);chooser.set_input_files(payload("account.docx"))
    p.evaluate("""()=>{const row=document.querySelector('.docx-paragraph-edit-dialog > section'),hidden=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.cellReveals=0;
      Object.defineProperty(row,'hidden',{get(){return hidden.get.call(this)},set(v){if(v===false)cellReveals++;return hidden.set.call(this,v)}});
      const read=FileReader.prototype.readAsArrayBuffer;window.cellNative=read;let i=0;
      FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='account.docx'&&++i===2){window.cellHeld={reader:this,file:f};return;}return read.call(this,f)};
    }""")
    tap(start);p.wait_for_function("()=>!!window.cellHeld");expect(verified).to_be_hidden();delay[0]=True
    p.evaluate("()=>cellNative.call(cellHeld.reader,cellHeld.file)")
    deadline=monotonic()+10
    while not held and monotonic()<deadline:p.wait_for_timeout(20)
    assert len(held)==1
    new=browser.new_context()
    try:
        r=new.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
        c.add_cookies(new.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000)
        assert p.evaluate("()=>cellReveals===0")
    finally:new.close()
    p.wait_for_function("()=>cellWorkers.created===cellWorkers.terminated")
    assert not outside and not sent and not errors,(outside,sent,errors)
    assert len(downloads)==2 and len(ordinary)==3*int(ready) and not allow[0]
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    assert all(code==200 for code in server.cell_http[asset_start:])
    c.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: actual simple Word table cell fill/clear copy, EN/TA and exact independent ZIP/XML/styles, unsupported/no-read/no-upload and original/scope/cancel/tamper fences",flush=True)
def main():
    widths={int(x) for x in os.getenv("CELL_VALUE_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("CELL_VALUE_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and 390 not in widths:continue
                    adapter=Adapter(ready);root=Path(tmp)/(engine+("-ready" if ready else "-keyless"))
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(CellQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False;server.cell_http=[]
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        for w in ([390] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,server,origin,w,ready)
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
