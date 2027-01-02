"""Actual private typed Word literal replacement; no upload/provider."""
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
from backend.docx_device import LITERAL_EDIT_URL
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_docx_literal_edit_device import (
    MIME,EN,CELL,TA,TA_CELL,styled_fixture,para,cell,leaf,rows,exact_expected,assert_output,
)
from docx import Document
import io

RAW=styled_fixture()
DEVICE="Review a private Word literal text copy on this device. No model or upload."
MISSING="Choose one local DOCX for literal text replacement. No model needed."
REFUSE="Use one exact Word literal text replacement and one local DOCX. Nothing uploaded."
def payload(name="styled.docx",raw=RAW):return {"name":name,"mimeType":MIME if name.endswith(".docx") else "application/octet-stream","buffer":raw}
class LiteralQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==LITERAL_EDIT_URL:self.server.literal_http.append(int(code))
        return super().send_response(code,message)
def install_observer(p):
    p.add_init_script("""(()=>{
        const Real=window.Worker;window.literalWorkers={created:0,terminated:0};window.literalResult=null;window.literalProof=null;
        window.Worker=class extends Real{constructor(...a){super(...a);this.wordEdit=String(a[0]).includes('/literal-edit-');
          if(this.wordEdit){literalWorkers.created++;this.addEventListener('message',e=>{
            if(e.data?.ok===true&&e.data.kind==='literal-word-source-proof')literalProof=e.data;
            if(e.data?.ok===true&&e.data.kind==='literal-word-edit'){
              literalResult=e.data;
              if(window.literalTamper==='address'){window.literalTamper=null;literalResult.before[1].address='p99';literalResult.after[1].address='p99';}
              else if(window.literalTamper==='label'){window.literalTamper=null;literalResult.before[1].text='forged unrelated row';literalResult.after[1].text='forged unrelated row';}
              else if(window.literalTamper==='offset'){window.literalTamper=null;literalResult.members[0].dataOffset=99;}
              else if(window.literalTamper==='bytes'){window.literalTamper=null;new Uint8Array(literalResult.output)[0]^=1;}
              else if(window.literalTamper==='member'){window.literalTamper=null;literalResult.members.find(m=>m.name==='word/document.xml').sourceSha256='a'.repeat(64);}
            }
          });}}
          terminate(){if(this.wordEdit){this.wordEdit=false;literalWorkers.terminated++;}return super.terminate();}};
        const make=URL.createObjectURL,issued=new Map();
        URL.createObjectURL=function(blob){
          const url=Reflect.apply(make,this,arguments);
          if(blob instanceof Blob&&blob.type==='application/vnd.openxmlformats-officedocument.wordprocessingml.document'&&literalResult&&blob.size===literalResult.outputSize){
            const sha=literalResult.outputSha256;
            issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>Array.from(new Uint8Array(h),v=>v.toString(16).padStart(2,'0')).join('')===sha).catch(()=>false));
          }return url;
        };
        window.literalVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;try{return await Promise.race([issued.get(url),new Promise(r=>{tm=setTimeout(()=>r(false),2000)})]);}finally{clearTimeout(tm);}};
    })()""")
def oracle_case(op,address,known,old):
    before=dict((a,p.text) for a,p in rows(Document(io.BytesIO(RAW))))[address]
    return dict(address=address,before=before,after=before.replace(op["find"],op["replacement"],1),
                xml=base64.b64encode(exact_expected(RAW,known,old,op["replacement"])).decode())
def exercise(browser,server,origin,w,ready):
    touch=w<=390
    c=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];assets=[];ordinary=[];allow=[False];held=[];delay=[False];asset_start=len(server.literal_http)
    def guard(route):
        req=route.request;url=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",url):
            try:valid=not req.is_navigation_request() and req.frame.evaluate("url=>window.literalVerifiedBlob?.(url)",url) is True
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
        if req.method=="GET" and "/literal-edit-" in url:assets.append(url)
        if req.method=="GET" and url.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic styled Word fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));install_observer(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof docxParagraphEditAllowed==='function'&&docxParagraphEditAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");attach=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True)
    hint=p.locator("#docx-paragraph-edit-recipient-description");fallback=p.locator("#private-file-refusal-description")
    modal=p.get_by_role("dialog",name="Edit Word literal text on device",exact=True)
    chooser=modal.get_by_label("Choose local DOCX",exact=True);start=modal.get_by_role("button",name="Prepare edited copy",exact=True)
    verified=modal.get_by_text("Verified Word literal edit copy",exact=True);status=modal.get_by_role("status")
    download=modal.get_by_role("button",name="Download DOCX copy",exact=True,include_hidden=True)
    tap=lambda loc:loc.tap() if touch else loc.click()
    def clear():p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    def close():
        tap(modal.get_by_role("button",name="Cancel",exact=True));expect(modal).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>literalWorkers.created===literalWorkers.terminated")
    def begin(q,source=None):
        field.fill(q)
        if source is not None:attach.set_input_files(payload(raw=source))
        expect(hint).to_have_text(MISSING if source is None else DEVICE);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","docx-paragraph-edit-recipient-description")
        expect(fallback).to_be_hidden();tap(send);expect(modal).to_be_visible();expect(field).to_have_value(q)
        assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    def original():
        if p.evaluate("()=>selectedFiles.length"):
            assert p.evaluate("async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),v=>v.toString(16).padStart(2,'0')).join('')")==hashlib.sha256(RAW).hexdigest()
    def actual(q,op,address,known,old,selected):
        begin(q,RAW if selected else None)
        if not selected:chooser.set_input_files(payload())
        tap(start);expect(verified).to_be_visible(timeout=35000)
        v=p.evaluate("()=>({...literalResult,output:undefined,sourceProof:literalProof})")
        expect(modal.get_by_text("Original stored paragraphs",exact=True)).to_be_visible()
        expect(modal.get_by_text("Edited stored paragraphs",exact=True)).to_be_visible()
        assert v["sourceSha256"] in modal.inner_text() and v["outputSha256"] in modal.inner_text()
        label="Body paragraph 1" if address=="p1" else "Table 1 · row 2 · column 1 · paragraph 1"
        # Full paginated review is available and the addressed target has its
        # actual physical stored body/cell label, never printed page.
        expect(modal.get_by_text(label+" · edited literal",exact=True)).to_be_visible()
        assert not modal.locator("iframe,img,script,object,embed").count()
        with p.expect_download(timeout=30000) as got:tap(download)
        d=got.value;assert d.suggested_filename=="document-edited-copy.docx"
        assert_output(RAW,oracle_case(op,address,known,old),v,d.path().read_bytes())
        expect(field).to_have_value(q);assert p.evaluate("()=>selectedFiles.length")==int(selected);original();close();clear()
    if ready:p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
    actual(TA if touch else EN,para(1,"30 days","தமிழ்" if touch else "60 days & தமிழ்"),"p1",leaf(b"30 days"),b"30 days",True)
    if ready:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    actual(TA_CELL if touch else CELL,cell(1,2,1,"Old & <","தமிழ்" if touch else "New & தமிழ்"),"t1.r2.c1.p1",leaf(b"Old &amp; &lt;"),b"Old &amp; &lt;",False)
    assert len(downloads)==2 and server.literal_http[asset_start:] and all(code==200 for code in server.literal_http[asset_start:]) and all(u==origin+LITERAL_EDIT_URL for u in assets)
    # Genuine cross-run, duplicate and invalid-coordinate sources never
    # produce a verified partial copy.
    for q in ('Replace text "Invoice 30" with "New" in paragraph 1 of this DOCX',
              'Replace text "repeat" with "New" in paragraph 4 of this DOCX',
              'Replace text "30 days" with "New" in paragraph 99 of this DOCX',
              'Replace text "1,1" with "New" in table 1 row 2 column 2 of this DOCX'):
        begin(q,RAW);tap(start);expect(status).to_contain_text("exactly once",timeout=35000);expect(verified).to_be_hidden();expect(download).to_be_disabled();original();close();clear()
    # Unsupported explicit local and compound requests must not even open
    # a worker, read selected bytes or initiate an attachment request.
    p.evaluate("""()=>{window.literalReads=0;const readers=FileReader.prototype,blobs=Blob.prototype;
       window.literalRestoreReads=[];
       for(const k of ['readAsArrayBuffer','readAsText','readAsDataURL','readAsBinaryString'])if(typeof readers[k]==='function'){
          const real=readers[k];literalRestoreReads.push(()=>readers[k]=real);
          readers[k]=function(f,...args){if(f instanceof File)literalReads++;return real.call(this,f,...args);};}
       for(const k of ['arrayBuffer','text','stream'])if(typeof blobs[k]==='function'){
          const real=blobs[k];literalRestoreReads.push(()=>blobs[k]=real);
          blobs[k]=function(...args){if(this instanceof File)literalReads++;return real.apply(this,args);};}
    }""")
    attach.set_input_files(payload());created=p.evaluate("()=>literalWorkers.created")
    near=('Replace text "Old & <" with "New" in table 1 row 2 column 1',
          'Replace text "Old & <" with "New" in table 1 row 2 column 1 then upload it',
          'அட்டவணை 1 வரிசை 2 நெடுவரிசை 1 இல் "Old" என்பதை "New" என மாற்று',
          'Replace text "Old then upload it" with "New" in table 1 row 2 column 1; save it',
          'Replace "Old" with "New" in table 1 row 2 column 1',
          'Replace the text "Old" with "New" in table 1 row 2 column 1',
          'Replace text "Old" with "New" in table 1, row 2, column 1',
          'Replace text "Old" with "New" in table 1 row 2 column 1 and upload it',
          'Replace text "Old" with "New" in table 1 row 2 column 1 and save it',
          'அட்டவணை 1 வரிசை 2 நெடுவரிசை 1 இல் "Old" என்பதை "New" என மாற்று பிறகு அனுப்பு',
          'அட்டவணை 1 வரிசை 2 நெடுவரிசை 1 இல் "Old" என்பதை "New" என மாற்று மற்றும் அனுப்பு')
    for q in ('Replace text "30 days" with "new" in paragraph 0 of this DOCX',
              'Replace text "30 days" with "new" in paragraph 1 of this DOCX then upload it',
              'Replace all text in this DOCX','Format the heading in this DOCX',*near):
        field.fill(q)
        if "paragraph 0" in q or q in near:expect(hint).to_have_text(REFUSE)
        else:expect(fallback).to_be_visible()
        tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
        expect(modal).to_have_count(0);expect(field).to_have_value(q)
        assert p.evaluate("()=>literalWorkers.created")==created and p.evaluate("()=>literalReads")==0 and not sent
    p.evaluate("()=>literalRestoreReads.forEach(fn=>fn())")
    original()
    if ready:
        for q in ("Summarize this Word document in one short paragraph","How do I replace text in table 1 row 2 column 1?",
                  'Replace text "Old" with "New" in table 1 row 2 column 1 of my website'):
            n=len(ordinary);field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_hidden();allow[0]=True;tap(send)
            expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked")
            p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert not allow[0] and len(ordinary)==n+1;original()
    clear()
    for q in near:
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
            p.evaluate("x=>window.literalTamper=x",kind);begin(EN);chooser.set_input_files(payload());tap(start)
            expect(status).to_contain_text(needle,timeout=35000);expect(verified).to_be_hidden();expect(download).to_be_disabled()
            assert len(downloads)==2;close();clear()
        begin(CELL);chooser.set_input_files(payload());tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("()=>{literalResult.before[1].text='forged after review';literalResult.after[1].text='forged after review'}")
        tap(download);expect(status).to_contain_text("Original Word paragraph or member proof mismatch",timeout=15000);expect(verified).to_be_hidden();assert len(downloads)==2;close();clear()
        begin(EN);chooser.set_input_files(payload("changed.docx"));tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("""()=>{const real=FileReader.prototype.readAsArrayBuffer;window.literalNative=real;
          FileReader.prototype.readAsArrayBuffer=function(f){return real.call(this,f.name==='changed.docx'?new Blob([new Uint8Array(f.size)]):f)}}""")
        tap(download);expect(status).to_contain_text("selected Word file changed",timeout=15000);expect(verified).to_be_hidden()
        p.evaluate("()=>FileReader.prototype.readAsArrayBuffer=literalNative");assert len(downloads)==2;close();clear()
        # Even a programmatic immediate click after a genuine different
        # current draft cannot export the previously reviewed copy.
        begin(EN);chooser.set_input_files(payload());tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("""()=>{input.value='Unrelated draft after review';input.dispatchEvent(new Event('input',{bubbles:true}));
          [...document.querySelectorAll('.docx-paragraph-edit-dialog button')].find(b=>b.textContent==='Download DOCX copy')?.click();}""")
        expect(modal).to_have_count(0,timeout=10000);expect(field).to_have_value('Unrelated draft after review');assert len(downloads)==2;clear()
        # Hold the final source check, cancel, then release. No stale result.
        begin(CELL);chooser.set_input_files(payload("held.docx"))
        p.evaluate("""()=>{const real=FileReader.prototype.readAsArrayBuffer;window.literalNative=real;let n=0;
          FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.docx'&&++n===2){window.literalHeld={reader:this,file:f};return;}return real.call(this,f)}}""")
        tap(start);p.wait_for_function("()=>!!window.literalHeld");expect(verified).to_be_hidden();close()
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=literalNative;try{literalNative.call(literalHeld.reader,literalHeld.file)}catch{}delete window.literalHeld}")
        assert len(downloads)==2;expect(field).to_have_value(CELL);clear()
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
    p.evaluate("q=>{input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))}",EN)
    expect(modal).to_have_count(0);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");clear()
    token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session");task=pending_task(workspace,owner,digest(token))
    p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    before=p.evaluate("()=>literalWorkers.created")
    p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0);assert p.evaluate("()=>literalWorkers.created")==before
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>docxParagraphEditAllowed()");clear()
    # Account replacement after the actual output/source reread but before
    # the final authenticated check must never reveal or export.
    begin(EN);chooser.set_input_files(payload("account.docx"))
    p.evaluate("""()=>{const row=document.querySelector('.docx-paragraph-edit-dialog > section'),hidden=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.literalReveals=0;
      Object.defineProperty(row,'hidden',{get(){return hidden.get.call(this)},set(v){if(v===false)literalReveals++;return hidden.set.call(this,v)}});
      const read=FileReader.prototype.readAsArrayBuffer;window.literalNative=read;let i=0;
      FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='account.docx'&&++i===2){window.literalHeld={reader:this,file:f};return;}return read.call(this,f)};
    }""")
    tap(start);p.wait_for_function("()=>!!window.literalHeld");expect(verified).to_be_hidden();delay[0]=True
    p.evaluate("()=>literalNative.call(literalHeld.reader,literalHeld.file)")
    deadline=monotonic()+10
    while not held and monotonic()<deadline:p.wait_for_timeout(20)
    assert len(held)==1
    new=browser.new_context()
    try:
        r=new.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
        c.add_cookies(new.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000)
        assert p.evaluate("()=>literalReveals===0")
    finally:new.close()
    p.wait_for_function("()=>literalWorkers.created===literalWorkers.terminated")
    assert not outside and not sent and not errors,(outside,sent,errors)
    assert len(downloads)==2 and len(ordinary)==3*int(ready) and not allow[0]
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    assert all(code==200 for code in server.literal_http[asset_start:])
    c.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: actual styled body and table literal DOCX copy, EN/TA and exact independent ZIP/XML/styles, unsupported/no-read/no-upload and original/scope/cancel/tamper fences",flush=True)
def main():
    widths={int(x) for x in os.getenv("LITERAL_EDIT_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("LITERAL_EDIT_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and 390 not in widths:continue
                    adapter=Adapter(ready);root=Path(tmp)/(engine+("-ready" if ready else "-keyless"))
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(LiteralQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False;server.literal_http=[]
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        for w in ([390] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,server,origin,w,ready)
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
