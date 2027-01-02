"""Actual private formula-free visible-sheet XLSX→CSV, no model/upload or numeric analysis."""
import hashlib,json,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.table_device import XLSX_CSV_URL
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_sky_local_tool_preview import pending_task
from tests.test_xlsx_csv_device import EN,TA,fixture,book_bytes,verify
RAW=fixture()
DEVICE="Review a selected Excel worksheet CSV on this device. No model or upload."
MISSING="Choose one local XLSX for worksheet CSV export. No model needed."
REFUSE="Choose one genuine supported local XLSX. Nothing uploaded."
MIME="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
def file(name="source.xlsx",raw=RAW):return {"name":name,"mimeType":MIME,"buffer":raw}
class SheetQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==XLSX_CSV_URL:self.server.sheet_http.append(int(code))
        return super().send_response(code,message)
def observe(p):
    p.add_init_script(r"""(()=>{
      const Real=window.Worker;window.sheetWorkers={created:0,terminated:0};window.sheetResult=null;
      window.Worker=class extends Real{constructor(...a){super(...a);this.sheet=String(a[0]).includes('/xlsx-csv-');
       if(this.sheet){sheetWorkers.created++;this.addEventListener('message',e=>{
         if(e.data?.ok===true&&e.data.kind==='xlsx-csv-list'&&window.sheetTamper==='list'){window.sheetTamper=null;e.data.sheets[0].label='Wrong';}
         if(e.data?.ok===true&&e.data.kind==='xlsx-csv-proof'&&window.sheetTamper==='proof'){window.sheetTamper=null;e.data.gridSha256='a'.repeat(64);}
         if(e.data?.ok===true&&e.data.kind==='xlsx-csv-export'){
           sheetResult=e.data;
           if(window.sheetTamper==='label'){window.sheetTamper=null;sheetResult.sheet.label='Wrong';}
           else if(window.sheetTamper==='grid'){window.sheetTamper=null;sheetResult.grid[1][0]='Wrong';}
           else if(window.sheetTamper==='bytes'){window.sheetTamper=null;new Uint8Array(sheetResult.output)[0]^=1;}
         }
       });}}
       terminate(){if(this.sheet){this.sheet=false;sheetWorkers.terminated++;}return super.terminate();}};
      const make=URL.createObjectURL,revoke=URL.revokeObjectURL,issued=new Map();window.sheetBlobs=new Set();
      URL.createObjectURL=function(blob){
        const url=Reflect.apply(make,this,arguments);
        if(blob instanceof Blob&&/^text\/csv/.test(blob.type)&&sheetResult&&blob.size===sheetResult.outputSize){
          sheetBlobs.add(url);const sha=sheetResult.outputSha256;
          issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>Array.from(new Uint8Array(h),x=>x.toString(16).padStart(2,'0')).join('')===sha).catch(()=>false));
        }return url;
      };
      URL.revokeObjectURL=u=>{sheetBlobs.delete(u);return revoke.call(URL,u);};
      window.sheetVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;try{return await Promise.race([issued.get(url),new Promise(r=>tm=setTimeout(()=>r(false),2000))]);}finally{clearTimeout(tm);}};
    })()""")
def exercise(browser,server,origin,w,ready):
    touch=w<=390
    c=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];ordinary=[];allow=[False];held=[];delay=[False];asset_start=len(server.sheet_http);assets=[]
    def guard(route):
        req=route.request;url=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",url):
            try:valid=not req.is_navigation_request() and req.frame.evaluate("url=>window.sheetVerifiedBlob?.(url)",url) is True
            except Exception:valid=False
            if valid:return route.continue_()
            outside.append("unverified local blob");return route.abort()
        if not url.startswith(origin+"/"):outside.append("outside");return route.abort()
        if req.method=="POST":
            if url.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and allow[0] and url.endswith("/api/attachments"):
                allow[0]=False;ordinary.append("ordinary attachment initiation");return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked before transmission."}))
            else:sent.append(url.removeprefix(origin));return route.abort()
        if req.method=="GET" and url.endswith(XLSX_CSV_URL):assets.append(url)
        if req.method=="GET" and url.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic workbook export fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));observe(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof xlsxCsvDraftRoute==='function'&&tableDeviceAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");attach=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True)
    hint=p.locator("#csv-xlsx-recipient-description");fallback=p.locator("#private-file-refusal-description")
    modal=p.get_by_role("dialog",name="Export Excel worksheet CSV on device",exact=True)
    chooser=modal.get_by_label("Choose local XLSX",exact=True);sheet=modal.get_by_label("Choose visible worksheet",exact=True)
    start=modal.get_by_role("button",name="Open workbook",exact=True);prepare=modal.get_by_role("button",name="Prepare worksheet CSV",exact=True)
    download=modal.get_by_role("button",name="Download worksheet CSV",exact=True,include_hidden=True)
    verified=modal.get_by_text("Verified worksheet CSV",exact=True);status=modal.get_by_role("status")
    tap=lambda loc:loc.tap() if touch else loc.click()
    def fits():assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    def clear():p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    def close(action=None):
        (action or (lambda:tap(modal.get_by_role("button",name="Cancel",exact=True))))()
        expect(modal).to_have_count(0,timeout=10000);p.wait_for_function("()=>sheetWorkers.created===sheetWorkers.terminated&&sheetBlobs.size===0",timeout=10000)
    def begin(q,source=None):
        field.fill(q)
        if source is not None:attach.set_input_files(file(raw=source))
        expect(hint).to_have_text(MISSING if source is None else DEVICE);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","csv-xlsx-recipient-description")
        expect(fallback).to_be_hidden();tap(send);expect(modal).to_be_visible();expect(field).to_have_value(q);fits()
    def open_book():
        tap(start);expect(sheet).to_be_visible(timeout=25000);expect(sheet).to_have_value("");expect(prepare).to_be_disabled()
    def select(name):sheet.select_option(label=name);expect(prepare).to_be_enabled()
    def run(name):select(name);tap(prepare);expect(verified).to_be_visible(timeout=30000);expect(download).to_be_enabled();fits()
    def actual(raw,name,index):
        v=p.evaluate("()=>({...sheetResult,output:undefined})")
        assert v["sheet"]["label"]==name and v["sheet"]["cached"]==0
        assert v["sourceSha256"] in modal.inner_text() and v["outputSha256"] in modal.inner_text()
        assert "numeric column" not in modal.inner_text().lower() and modal.get_by_text("HIDDEN ONLY",exact=True).count()==0
        assert not modal.locator("img,iframe,object,embed,script").count()
        with p.expect_download(timeout=25000) as got:tap(download)
        d=got.value;assert d.suggested_filename=="selected-worksheet.csv"
        verify(raw,name,index,v,d.path().read_bytes());expect(status).to_contain_text("Original and chat draft unchanged")
    def original(raw=RAW):
        if p.evaluate("()=>selectedFiles.length"):
            assert p.evaluate("async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('')")==hashlib.sha256(raw).hexdigest()
    if ready:p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
    q=TA if touch else EN;begin(q,RAW);open_book()
    assert sheet.locator("option").all_text_contents()==["Choose worksheet","Contacts","Mixed","Extra"]
    run("Contacts");actual(RAW,"Contacts",0);original();expect(field).to_have_value(q)
    select("Mixed");expect(verified).to_be_hidden();expect(download).to_be_disabled();tap(prepare);expect(verified).to_be_visible(timeout=30000)
    actual(RAW,"Mixed",1);original();close();clear()
    if ready:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    begin(EN);chooser.set_input_files(file());open_book();run("Extra");actual(RAW,"Extra",2);close();assert p.evaluate("()=>selectedFiles.length")==0;clear()
    # Actual ordinary acquisition event handlers for both new file paths.
    if w==390:
        for path in ("paste","drop"):
            p.evaluate("""([path,raw])=>{const dt=new DataTransfer();dt.items.add(new File([new Uint8Array(raw)],'source.xlsx',{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}));const e=new Event(path,{bubbles:true,cancelable:true});Object.defineProperty(e,path==='drop'?'dataTransfer':'clipboardData',{value:dt});(path==='drop'?chatRootEl:input).dispatchEvent(e);}""",[path,list(RAW)])
            field.fill(EN);expect(hint).to_have_text(DEVICE);tap(send);expect(modal).to_be_visible();open_book();run("Contacts");actual(RAW,"Contacts",0);original();close();clear()
    expected_downloads=5 if w==390 else 3
    assert len(downloads)==expected_downloads and assets and all(code==200 for code in server.sheet_http[asset_start:])
    # Formula-containing selected sheet and unsafe literal formulas are
    # separately refused. No cached-value opt-in or numeric analysis.
    for raw,needle in ((fixture(formula=True),"formulas"),(fixture(danger=True),"unsafe for CSV")):
        begin(EN);chooser.set_input_files(file(raw=raw));open_book();select("Contacts");tap(prepare)
        expect(status).to_contain_text(needle,timeout=25000);expect(verified).to_be_hidden();expect(download).to_be_disabled();close();clear()
    begin(EN);chooser.set_input_files(file(raw=b"not a workbook"));tap(start);expect(status).to_contain_text("XLSX",timeout=25000);expect(sheet).to_be_hidden();expect(verified).to_be_hidden();close();clear()
    # Preserve old generic local refusal and ordinary Q&A, no file reads on
    # unsupported or wrong-source typed route.
    attach.set_input_files(file("source.xlsx",RAW))
    p.evaluate("""()=>{window.sheetReads=0;window.sheetRestore=[];for(const [obj,keys] of [[FileReader.prototype,['readAsArrayBuffer','readAsText','readAsDataURL']],[Blob.prototype,['arrayBuffer','text','stream']]])for(const k of keys){const old=obj[k];if(typeof old!=='function')continue;sheetRestore.push(()=>obj[k]=old);obj[k]=function(...args){if(this instanceof File||args[0] instanceof File)sheetReads++;return old.apply(this,args);};}}""")
    created=p.evaluate("()=>sheetWorkers.created")
    field.fill("Export this XLSX as CSV");expect(hint).to_be_hidden();expect(fallback).to_be_visible();tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
    expect(modal).to_have_count(0);assert p.evaluate("()=>sheetWorkers.created")==created and p.evaluate("()=>sheetReads")==0 and not sent
    p.evaluate("()=>sheetRestore.forEach(fn=>fn())");original()
    q="What is in this Excel workbook?";field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_hidden()
    if ready:
        allow[0]=True;tap(send);expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked");p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert len(ordinary)==1 and not allow[0];original()
    else:expect(send).to_be_disabled()
    clear()
    p.evaluate("()=>{selectedFiles=[new File(['fixture'],'saved.xlsx')];renderAttachments();syncSendButton()}")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    if ready:
        attach.set_input_files(file("wrong.csv",b"H\n1"));field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
        begin(EN);chooser.set_input_files(file());p.evaluate("()=>window.sheetTamper='list'");tap(start)
        expect(status).to_contain_text("sheet list proof mismatch",timeout=30000);expect(sheet).to_be_hidden();expect(verified).to_be_hidden();close();clear()
        for bad in ("proof","label","grid","bytes"):
            begin(EN);chooser.set_input_files(file());open_book();p.evaluate("x=>window.sheetTamper=x",bad);select("Contacts");tap(prepare)
            expect(status).to_contain_text("proof mismatch",timeout=30000);expect(verified).to_be_hidden();expect(download).to_be_disabled();close();clear()
        begin(EN);chooser.set_input_files(file("changed.xlsx"));open_book();run("Contacts")
        p.evaluate("""()=>{window.sheetNative=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){return sheetNative.call(this,f.name==='changed.xlsx'?new Blob([new Uint8Array(f.size)]):f);}}""")
        tap(download);expect(status).to_contain_text("selected workbook changed");expect(verified).to_be_hidden();p.evaluate("()=>FileReader.prototype.readAsArrayBuffer=sheetNative");close();clear()
    assert len(downloads)==expected_downloads
    # Cancel actual second source reread, then release a late read.
    begin(EN);chooser.set_input_files(file("held.xlsx"));open_book();select("Contacts")
    p.evaluate("""()=>{window.sheetNative=FileReader.prototype.readAsArrayBuffer;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.xlsx'&&++n===2){window.sheetHeld={reader:this,file:f};return;}return sheetNative.call(this,f);};}""")
    tap(prepare);p.wait_for_function("()=>!!window.sheetHeld");expect(verified).to_be_hidden();close()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=sheetNative;try{sheetNative.call(sheetHeld.reader,sheetHeld.file)}catch{}delete window.sheetHeld}")
    assert len(downloads)==expected_downloads;clear()
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
    p.evaluate("q=>{input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))}",EN);expect(modal).to_have_count(0)
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");clear()
    token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session");task=pending_task(workspace,owner,digest(token))
    p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    created=p.evaluate("()=>sheetWorkers.created");p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0);assert p.evaluate("()=>sheetWorkers.created")==created
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableDeviceAllowed()");clear()
    # Account replacement after actual final source reread: no visible result.
    begin(EN);chooser.set_input_files(file("account.xlsx"));open_book();select("Contacts")
    p.evaluate("""()=>{const row=[...document.querySelectorAll('.xlsx-csv-dialog > section')].find(x=>x.querySelector('strong')?.textContent==='Verified worksheet CSV'),hidden=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.sheetReveals=0;
      Object.defineProperty(row,'hidden',{get(){return hidden.get.call(this)},set(v){if(v===false)sheetReveals++;return hidden.set.call(this,v)}});
      const read=FileReader.prototype.readAsArrayBuffer;window.sheetNative=read;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='account.xlsx'&&++n===2){window.sheetHeld={reader:this,file:f};return;}return read.call(this,f);};}""")
    tap(prepare);p.wait_for_function("()=>!!window.sheetHeld");expect(verified).to_be_hidden();delay[0]=True;p.evaluate("()=>sheetNative.call(sheetHeld.reader,sheetHeld.file)")
    until=monotonic()+10
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    other=browser.new_context()
    try:
        r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
        c.add_cookies(other.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000);assert p.evaluate("()=>sheetReveals===0")
    finally:other.close()
    p.wait_for_function("()=>sheetWorkers.created===sheetWorkers.terminated&&sheetBlobs.size===0",timeout=10000)
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    assert not outside and not sent and not errors and len(downloads)==expected_downloads and len(ordinary)==int(ready),(outside,sent,errors,downloads,ordinary)
    assert all(code==200 for code in server.sheet_http[asset_start:])
    c.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: actual visible all-text/mixed XLSX sheet exact CSV, explicit selection, no numeric analysis/upload/provider, original/source/account/pending/Cancel/refusal fences",flush=True)
def main():
    widths={int(x) for x in os.getenv("XLSX_CSV_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("XLSX_CSV_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and 390 not in widths:continue
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(SheetQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.accounts=Accounts(Path(tmp)/(engine+("-ready" if ready else "-keyless")),lambda path:Chat(path,Adapter(ready)));srv.local_personal_keys=False;srv.sheet_http=[]
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w in ([390] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,srv,origin,w,ready)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()
if __name__=="__main__":main()
