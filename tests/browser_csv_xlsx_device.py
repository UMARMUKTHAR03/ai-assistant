"""Real signed-in local CSV/TSV → one-sheet all-text XLSX, no provider."""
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
from backend.accounts import Accounts
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.table_device import CONVERT_URL
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_csv_xlsx_device import verify_workbook

EN="Convert this CSV to XLSX"
TA="இந்த tsv கோப்பை xlsx ஆக மாற்று"
DEVICE="Create text-only XLSX on this device. No model or upload."
MISSING="Choose one local CSV or TSV. No model needed."
REFUSE="Choose one supported local table for private XLSX conversion. Nothing uploaded."
CSV='\ufeffname,value,blank\r\n"தமிழ் 😀"," 001\r\nnext & < > ",""\r\ndate,2027-01-01,12345678901234567890\r\ndate,2027-01-01,12345678901234567890\r\n'.encode()
CSV_GRID=[['name','value','blank'],['தமிழ் 😀',' 001\r\nnext & < > ',''],['date','2027-01-01','12345678901234567890'],['date','2027-01-01','12345678901234567890']]
TSV='பெயர்\tஎண்\tமதிப்பு\n"செல்\t1"\t-1.25\t"அ\rஆ\nஈ"\n"😀"\t001\t"  ""quoted""  "'.encode()
TSV_GRID=[['பெயர்','எண்','மதிப்பு'],['செல்\t1','-1.25','அ\rஆ\nஈ'],['😀','001','  "quoted"  ']]


def file(name,raw):
    return {"name":name,"mimeType":"text/tab-separated-values" if name.endswith(".tsv") else "text/csv","buffer":raw}


def exercise(browser,origin,w,h,touch,engine,ready):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];dialogs=[];downloads=[];held=[];delay=[False]
    def guard(route):
        u=route.request.url
        if route.request.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):return route.continue_()
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(u.endswith(x) for x in ("/api/chat","/api/attachments","/api/provider","/api/transcribe","/api/tts","/api/image","/api/current-clock","/api/math-solve")):
            sent.append(u);return route.abort()
        if route.request.method=="POST" and u.endswith("/api/workspace") and route.request.post_data_json.get("action") not in {"list","favorite-state"}:
            sent.append("workspace "+route.request.post_data_json.get("action",""));return route.abort()
        if route.request.method=="GET" and u.endswith("/api/session") and delay[0]:
            delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic XLSX fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialogs.append(d.message),d.dismiss()));p.on("download",lambda d:downloads.append(d.suggested_filename))
    p.add_init_script(r"""(()=>{const Real=window.Worker;window.csvXlsxWorkers={created:0,terminated:0};window.csvXlsxBlobs=new Set();
        window.Worker=class extends Real{constructor(...a){super(...a);this.convert=String(a[0]).includes('/csv-xlsx-');if(this.convert)csvXlsxWorkers.created++;}terminate(){if(this.convert){this.convert=false;csvXlsxWorkers.terminated++;}return super.terminate();}};
        const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
        URL.createObjectURL=v=>{const u=create(v);if(v instanceof Blob&&v.type==='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')csvXlsxBlobs.add(u);return u;};URL.revokeObjectURL=u=>{csvXlsxBlobs.delete(u);return revoke(u);};})();""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&csvXlsxAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Create XLSX from table on device",exact=True);field=p.locator("#message");picker=p.locator("#attachments")
    send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#csv-xlsx-recipient-description")
    choose=d.get_by_label("Choose local CSV or TSV",exact=True);status=d.get_by_role("status");download=d.get_by_role("button",name="Download XLSX",exact=True)
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".csv-xlsx-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>csvXlsxWorkers.created===csvXlsxWorkers.terminated&&csvXlsxBlobs.size===0",timeout=10000)
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def begin(command,desc):
        field.fill(command);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","csv-xlsx-recipient-description")
        tap(send);expect(d).to_be_visible();assert field.input_value()==command;fits()
    def run():
        tap(d.get_by_role("button",name="Create XLSX",exact=True));expect(d.get_by_text("Verified values-as-text XLSX",exact=True)).to_be_visible(timeout=30000);expect(download).to_be_enabled();fits()
    def verify(source,grid):
        assert hashlib.sha256(source).hexdigest() in d.inner_text()
        with p.expect_download(timeout=20000) as event:tap(download)
        dl=event.value;assert dl.suggested_filename=="table-values.xlsx",dl.suggested_filename
        raw=Path(dl.path()).read_bytes();assert hashlib.sha256(raw).hexdigest() in d.inner_text()
        verify_workbook(raw,grid);expect(status).to_contain_text("Original table and your chat draft are unchanged.")
        return raw
    def clear():p.evaluate("()=>clearAttachments()");field.fill("")
    def draft_hash(raw):
        expected=hashlib.sha256(raw).hexdigest()
        actual=p.evaluate("""async()=>{if(selectedFiles.length!==1)return '';const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}""")
        assert actual==expected
    # Typed-before-select and select-before-typed both use exact same private
    # intent route, no provider key and no raw attachment transfer.
    if w==390:field.fill(EN);expect(hint).to_have_text(MISSING)
    picker.set_input_files(file("source.csv",CSV))
    begin(" \n"+EN+" \n",DEVICE);run();raw=verify(CSV,CSV_GRID);draft_hash(CSV);assert b"source.csv" not in raw;close();clear()
    begin(TA,MISSING);choose.set_input_files(file("தமிழ்.tsv",TSV));run();verify(TSV,TSV_GRID);close();clear()
    # The explicit local tool does not accept saved/Space reconstructed File.
    p.evaluate("""()=>{selectedFiles=[new File(['h\\n1'],'saved.csv',{type:'text/csv'})];renderAttachments();syncSendButton();}""")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file sent");expect(d).to_have_count(0);clear()
    field.fill("How does Excel convert a CSV?");expect(hint).to_be_hidden()
    if not ready:expect(send).to_be_disabled()
    clear();begin(EN,MISSING);choose.set_input_files(file("invalid.csv",b'h\n"\t=1+1"'))
    tap(d.get_by_role("button",name="Create XLSX",exact=True));expect(status).to_contain_text("Formula-like cell refused")
    expect(d.get_by_text("Verified values-as-text XLSX",exact=True)).to_be_hidden()
    # User can correct selection, explicit empty row retained, no fallback.
    choose.set_input_files(file("empty.csv",b'h\n""\n'));run();verify(b'h\n""\n',[['h'],['']]);close();clear()
    if w==1363:
        # Only generated-workbook conversion action exposed by this endpoint.
        res=p.evaluate("""async url=>{const worker=new Worker(url);try{const send=m=>new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('timeout')),10000);worker.onmessage=e=>{clearTimeout(t);resolve(e.data)};worker.postMessage(m)});return [await send({id:1,action:'open-workbook',buffer:new ArrayBuffer(50)}),await send({id:2,action:'load-sheet'}),await send({id:3,action:'analyze'})];}finally{worker.terminate();}}""",CONVERT_URL)
        assert all(v["ok"] is False and v["message"]=="Unsupported conversion operation." for v in res),res
        begin(EN,MISSING);choose.set_input_files(file("oversized.csv",b"h\n"+b"x"*524288))
        expect(d.get_by_role("button",name="Create XLSX",exact=True)).to_be_disabled();close();clear()
        if ready:
            picker.set_input_files([file("one.csv",CSV),file("two.csv",CSV)])
            field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file sent");expect(d).to_have_count(0);clear()
            picker.set_input_files(file("wrong.tsv",TSV));field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()
        begin(EN,MISSING);choose.set_input_files(file("source.csv",CSV));run();before=len(downloads)
        p.evaluate("""()=>{window.realTableRead=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){return realTableRead.call(this,f.name==='source.csv'?new Blob([new Uint8Array(f.size)]):f);};}""")
        tap(download);expect(status).to_contain_text("The selected table changed.");assert len(downloads)==before
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=realTableRead;delete window.realTableRead;}")
        run();verify(CSV,CSV_GRID);close();clear()
    # Hold the final session verification of an explicit export, then retire
    # the actual ordinary thread into Temporary before the response completes.
    begin(EN,MISSING);choose.set_input_files(file("source.csv",CSV));run();before=len(downloads);delay[0]=True;tap(download)
    p.wait_for_function("()=>document.querySelector('.csv-xlsx-dialog [role=status]').textContent.includes('Rechecking')")
    until=monotonic()+8
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    close(lambda:p.evaluate("()=>switchThread('__temp__')"))
    try:held.pop().continue_()
    except Exception:pass
    p.wait_for_timeout(300);assert len(downloads)==before and p.evaluate("()=>!csvXlsxAllowed()")
    if w==390:
        # Actual distinct account replaces cookie during the source re-read
        # after the worker completes. No ready preview may be published.
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>csvXlsxAllowed()")
        clear();begin(EN,MISSING);choose.set_input_files(file("held.csv",CSV));before=len(downloads)
        p.evaluate("""()=>{const node=document.querySelector('.csv-xlsx-dialog > section');
          const hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.csvRaceVisible=0;
          Object.defineProperty(node,'hidden',{configurable:true,get(){return hp.get.call(this)},set(v){if(v===false)csvRaceVisible++;return hp.set.call(this,v)}});
          const native=FileReader.prototype.readAsArrayBuffer;window.csvReadNative=native;let n=0;
          FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.csv'&&++n===2){window.heldTableRead={reader:this,file:f};return;}return native.call(this,f);}
        }""")
        tap(d.get_by_role("button",name="Create XLSX",exact=True));p.wait_for_function("()=>Boolean(window.heldTableRead)")
        expect(d.get_by_text("Verified values-as-text XLSX",exact=True)).to_be_hidden();assert p.evaluate("()=>csvRaceVisible===0")
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other synthetic owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies());p.evaluate("()=>csvReadNative.call(heldTableRead.reader,heldTableRead.file)")
            expect(p.locator(".csv-xlsx-dialog")).to_have_count(0,timeout=20000);assert p.evaluate("()=>csvRaceVisible===0") and len(downloads)==before
            p.wait_for_function("()=>csvXlsxWorkers.created===csvXlsxWorkers.terminated&&csvXlsxBlobs.size===0",timeout=10000)
        finally:
            p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=csvReadNative;delete window.csvReadNative;}")
            other.close()
    if w==1363:
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>csvXlsxAllowed()")
        clear();begin(EN,MISSING);choose.set_input_files(file("source.csv",CSV));run();before=len(downloads)
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other synthetic account","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies());tap(download)
            expect(p.locator(".csv-xlsx-dialog")).to_have_count(0,timeout=20000);assert len(downloads)==before
        finally:other.close()
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>csvXlsxWorkers.created===csvXlsxWorkers.terminated&&csvXlsxBlobs.size===0")
    c.close();print(f"PASS {engine} {'ready' if ready else 'keyless'} {w}: actual all-text XLSX/ZIP/openpyxl/literal grid, EN/Tamil, original/draft, source and owner/scope denial, zero upload/provider/external.",flush=True)


def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        widths={int(x) for x in os.getenv("CSV_XLSX_WIDTHS","1363,390,320").split(",")}
        for engine in os.getenv("CSV_XLSX_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and (engine!="chromium" or 1363 not in widths):continue
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.accounts=Accounts(Path(tmp)/(engine+("-ready" if ready else "-keyless")),lambda path:Chat(path,Adapter(ready)));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(1363,936,False)] if ready else [(1363,936,False),(390,844,True),(320,640,True)]):
                            if w in widths:exercise(browser,origin,w,h,touch,engine,ready)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()

if __name__=="__main__":main()
