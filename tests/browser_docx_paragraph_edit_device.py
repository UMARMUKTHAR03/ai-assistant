"""Actual private normal-chat DOCX paragraph edit copy, no file upload."""
import hashlib,json,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from backend.docx_device import EDIT_URL
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_docx_paragraph_edit_device import (
    MIME,plain_fixture,minimal,formatted_fixture,verify,
    EN_DELETE,EN_REPLACE,EN_INSERT,EN_MOVE,TA_DELETE,TA_REPLACE,TA_INSERT,TA_MOVE,
)
RAW=plain_fixture()
DEVICE="Review a private Word paragraph copy on this device. No model or upload."
MISSING="Choose one local plain DOCX. No model needed."
REFUSE="Use one supported exact DOCX paragraph command and one local DOCX. Nothing uploaded."
OP_DELETE={"kind":"delete","index":2}
OP_REPLACE_EN={"kind":"replace","index":1,"text":"  New & <literal> தமிழ் 😀 "}
OP_REPLACE_TA={"kind":"replace","index":1,"text":"  தமிழில் புதிய பத்தி & <வணக்கம்> "}
OP_INSERT_EN={"kind":"insert","index":2,"position":"before","text":"insert\tblank"}
OP_INSERT_TA={"kind":"insert","index":2,"position":"after","text":"சேர்த்த உரை"}
OP_MOVE_EN={"kind":"move","index":3,"target":1,"position":"before"}
OP_MOVE_TA={"kind":"move","index":3,"target":1,"position":"after"}
def payload(name="notes.docx",raw=RAW):
    return {"name":name,"mimeType":MIME if name.endswith(".docx") else "application/octet-stream","buffer":raw}

class EditQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==EDIT_URL:self.server.edit_http.append(int(code))
        return super().send_response(code,message)

def install_observer(p):
    p.add_init_script("""(()=>{
        const Real=window.Worker;window.paragraphWorkers={created:0,terminated:0};window.paragraphResult=null;
        window.Worker=class extends Real{constructor(...a){super(...a);this.wordEdit=String(a[0]).includes('/paragraph-edit-');
           if(this.wordEdit){paragraphWorkers.created++;this.addEventListener('message',e=>{
             if(e.data?.ok===true&&e.data.kind==='paragraph-edit'){
               paragraphResult=e.data;
               if(window.paragraphTamper==='offset'){window.paragraphTamper=null;paragraphResult.members[0].dataOffset=99;}
               else if(window.paragraphTamper==='text'){window.paragraphTamper=null;paragraphResult.after[0].text='forged reviewed text';}
               else if(window.paragraphTamper==='bytes'){window.paragraphTamper=null;new Uint8Array(paragraphResult.output)[0]^=1;}
               else if(window.paragraphTamper==='removed-label'){window.paragraphTamper=null;paragraphResult.before[1].text='forged removed row';}
               else if(window.paragraphTamper==='retained-label'){window.paragraphTamper=null;paragraphResult.before[0].text='forged retained row';paragraphResult.after[0].text='forged retained row';}
               else if(window.paragraphTamper==='original-member'){window.paragraphTamper=null;paragraphResult.members.find(m=>m.name==='word/document.xml').sourceSha256='a'.repeat(64);}
             }
           });}}
           terminate(){if(this.wordEdit){this.wordEdit=false;paragraphWorkers.terminated++;}return super.terminate();}
        };
        const make=URL.createObjectURL,issued=new Map();
        URL.createObjectURL=function(blob){
           const url=Reflect.apply(make,this,arguments);
           if(blob instanceof Blob&&blob.type==='application/vnd.openxmlformats-officedocument.wordprocessingml.document'&&paragraphResult&&blob.size===paragraphResult.outputSize){
             const sha=paragraphResult.outputSha256;
             issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>Array.from(new Uint8Array(h),v=>v.toString(16).padStart(2,'0')).join('')===sha).catch(()=>false));
           }
           return url;
        };
        window.paragraphVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;try{return await Promise.race([issued.get(url),new Promise(r=>{tm=setTimeout(()=>r(false),2000)})]);}finally{clearTimeout(tm);}};
    })()""")

def exercise(browser,server,origin,w,ready):
    touch=w<=390;c=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];assets=[];ordinary=[];allow=[False];held=[];delay=[False];asset_start=len(server.edit_http)
    def guard(route):
        req=route.request;url=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",url):
            try:valid=not req.is_navigation_request() and req.frame.evaluate("url=>window.paragraphVerifiedBlob?.(url)",url) is True
            except Exception:valid=False
            if valid:return route.continue_()
            outside.append("unverified local blob");return route.abort()
        if not url.startswith(origin+"/"):outside.append("outside");return route.abort()
        if req.method=="POST":
            if url.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and allow[0] and url.endswith("/api/attachments"):
                allow[0]=False;ordinary.append("ordinary attachment initiation");return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked before transmission."}))
            else:sent.append(url.removeprefix(origin));return route.abort()
        if req.method=="GET" and "/paragraph-edit-" in url:assets.append(url)
        if req.method=="GET" and url.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic Word edit fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));install_observer(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof docxParagraphEditAllowed==='function'&&docxParagraphEditAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");attach=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True)
    hint=p.locator("#docx-paragraph-edit-recipient-description");fallback=p.locator("#private-file-refusal-description")
    modal=p.get_by_role("dialog",name="Edit Word paragraph on device",exact=True)
    chooser=modal.get_by_label("Choose local DOCX",exact=True);start=modal.get_by_role("button",name="Prepare edited copy",exact=True)
    verified=modal.get_by_text("Verified Word paragraph edit copy",exact=True);status=modal.get_by_role("status")
    tap=lambda loc:loc.tap() if touch else loc.click()
    def clear():p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    def close():
        tap(modal.get_by_role("button",name="Cancel",exact=True));expect(modal).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>paragraphWorkers.created===paragraphWorkers.terminated")
    def begin(q,source=None):
        field.fill(q)
        if source is not None:attach.set_input_files(payload(raw=source))
        expect(hint).to_have_text(MISSING if source is None else DEVICE);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","docx-paragraph-edit-recipient-description")
        expect(fallback).to_be_hidden();tap(send);expect(modal).to_be_visible();assert field.input_value()==q
        assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    def original(raw):
        if p.evaluate("()=>selectedFiles.length"):
            assert p.evaluate("async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),v=>v.toString(16).padStart(2,'0')).join('')")==hashlib.sha256(raw).hexdigest()
    def verify_actual(q,op,source,selected):
        begin(q,source if selected else None)
        if not selected:chooser.set_input_files(payload(raw=source))
        expect(start).to_be_enabled();tap(start);expect(verified).to_be_visible(timeout=35000)
        v=p.evaluate("()=>({...paragraphResult,output:undefined})")
        assert v["sourceSha256"] in modal.inner_text() and v["outputSha256"] in modal.inner_text()
        assert modal.get_by_text("Original stored paragraphs",exact=True).is_visible() and modal.get_by_text("Edited stored paragraphs",exact=True).is_visible()
        assert not modal.locator("iframe,img,script,object,embed").count()
        if ready:assert not outside and not sent
        with p.expect_download(timeout=30000) as got:tap(modal.get_by_role("button",name="Download DOCX copy",exact=True))
        d=got.value;assert d.suggested_filename=="document-edited-copy.docx",d.suggested_filename
        actual=d.path().read_bytes();verify(source,op,v,actual)
        assert field.input_value()==q and p.evaluate("()=>selectedFiles.length")==int(selected);original(source)
        close();clear()
    # Real old private shared provider mode is distinct from a shared
    # conversation: explicit local route doesn't require provider consent.
    if ready:p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
    verify_actual(TA_DELETE if touch else EN_DELETE,OP_DELETE,RAW,True)
    if ready:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    verify_actual(TA_REPLACE if touch else EN_REPLACE,OP_REPLACE_TA if touch else OP_REPLACE_EN,RAW,False)
    verify_actual(TA_INSERT if touch else EN_INSERT,OP_INSERT_TA if touch else OP_INSERT_EN,minimal(["  A & தமிழ் ","","Third","Last😀"]),True)
    verify_actual(TA_MOVE if touch else EN_MOVE,OP_MOVE_TA if touch else OP_MOVE_EN,RAW,False)
    assert len(downloads)==4 and server.edit_http[asset_start:] and all(code==200 for code in server.edit_http[asset_start:]) and all(u==origin+EDIT_URL for u in assets)
    # Actual existing formatted source, tables and unsafe structure refused
    # by the *new* narrower plain-run worker rather than uploaded/converted.
    begin(EN_DELETE);chooser.set_input_files(payload(raw=formatted_fixture()));tap(start)
    expect(status).to_contain_text("plain main-body",timeout=30000);expect(verified).to_be_hidden();close();clear()
    begin(EN_DELETE);chooser.set_input_files(payload(raw=minimal(["Only one"])));tap(start)
    expect(status).to_contain_text("existing original paragraph index",timeout=30000);expect(verified).to_be_hidden();close();clear()
    # Wrong/mixed/forged source and exact invalid index have explicit refusal
    # without ever opening a worker, reading or changing the draft.
    field.fill("Delete paragraph 0 from this DOCX");expect(hint).to_have_text(REFUSE);tap(send)
    expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);clear()
    p.evaluate("()=>{selectedFiles=[new File(['fixture'],'fabricated.docx')];renderAttachments();syncSendButton()}")
    field.fill(EN_DELETE);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    if ready:
        field.fill(EN_DELETE);attach.set_input_files(payload("wrong.txt",b"ordinary"));expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
        field.fill(EN_DELETE);attach.set_input_files([payload(),payload("other.txt",b"literal")]);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    # Unsupported page/rich formatting and compound edit are held by the
    # existing private-file fallback; exact local Word commands never upload.
    field.fill(EN_DELETE);attach.set_input_files(payload())
    for q in ("Delete page 2 from this DOCX","Insert a paragraph in this Word document","Delete paragraph 2 from this DOCX then upload it","Format the headings in this DOCX"):
        field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_visible();expect(send).to_be_enabled();tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0)
        assert field.input_value()==q and not sent;original(RAW)
    if ready:
        field.fill("Summarize this Word document in one short paragraph");expect(hint).to_be_hidden();expect(fallback).to_be_hidden();allow[0]=True;tap(send)
        expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked")
        p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert not allow[0] and len(ordinary)==1;original(RAW)
    clear()
    for kind,needle in (("offset","ZIP layout"),("text","Invalid verified"),("bytes","integrity mismatch"),
                        ("removed-label","Original Word paragraph or member proof mismatch"),
                        ("retained-label","Original Word paragraph or member proof mismatch"),
                        ("original-member","Original Word paragraph or member proof mismatch")):
        p.evaluate("v=>window.paragraphTamper=v",kind);begin(EN_DELETE);chooser.set_input_files(payload());tap(start)
        expect(status).to_contain_text(needle,timeout=35000);expect(verified).to_be_hidden()
        expect(modal.get_by_role("button",name="Download DOCX copy",exact=True,include_hidden=True)).to_be_disabled()
        assert len(downloads)==4;close();clear()
    if ready:
        # A valid preview cannot authorize later inconsistent review labels.
        begin(EN_DELETE);chooser.set_input_files(payload());tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("()=>{paragraphResult.before[0].text='forged after review';paragraphResult.after[0].text='forged after review'}")
        tap(modal.get_by_role("button",name="Download DOCX copy",exact=True))
        expect(status).to_contain_text("Original Word paragraph or member proof mismatch",timeout=15000)
        expect(verified).to_be_hidden();assert len(downloads)==4;close();clear()
        # A verified actual preview is not a download authorization. Recheck
        # the output bytes and original source again on the explicit click.
        begin(EN_DELETE);chooser.set_input_files(payload());tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("()=>{new Uint8Array(paragraphResult.output)[0]^=1}")
        tap(modal.get_by_role("button",name="Download DOCX copy",exact=True))
        expect(status).to_contain_text("integrity mismatch",timeout=15000)
        expect(verified).to_be_hidden();assert len(downloads)==4;close();clear()
        begin(EN_DELETE);chooser.set_input_files(payload("reviewed-source.docx"));tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("""()=>{const real=FileReader.prototype.readAsArrayBuffer;window.editNative=real;
          FileReader.prototype.readAsArrayBuffer=function(f){return real.call(this,f.name==='reviewed-source.docx'?new Blob([new Uint8Array(f.size)]):f)}}""")
        tap(modal.get_by_role("button",name="Download DOCX copy",exact=True))
        expect(status).to_contain_text("selected Word file changed",timeout=15000)
        expect(verified).to_be_hidden();assert len(downloads)==4
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=editNative;delete window.editNative}");close();clear()
    # Real post-worker same-size source replacement is denied; original
    # bytes unchanged. No output until final authenticated scope check.
    begin(EN_DELETE);chooser.set_input_files(payload("mutate.docx"))
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.editNative=native;let n=0;
        FileReader.prototype.readAsArrayBuffer=function(f){return native.call(this,f.name==='mutate.docx'&&++n===2?new Blob([new Uint8Array(f.size)]):f)}}""")
    tap(start);expect(status).to_contain_text("selected Word file changed",timeout=35000);expect(verified).to_be_hidden()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=editNative;delete window.editNative}");close();clear()
    # Cancellation while exact second reread is held; late callback cannot
    # reveal a stale output, and every worker has actually been terminated.
    begin(EN_DELETE);chooser.set_input_files(payload("held.docx"))
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.editNative=native;let n=0;
        FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.docx'&&++n===2){window.editHeld={reader:this,file:f};return;}return native.call(this,f)}}""")
    tap(start);p.wait_for_function("()=>!!window.editHeld");expect(verified).to_be_hidden();close()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=editNative;try{editNative.call(editHeld.reader,editHeld.file)}catch{}delete window.editHeld;delete window.editNative}")
    assert len(downloads)==4 and field.input_value()==EN_DELETE;clear()
    # Actual Temp and task pending priority even when form submitted directly.
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
    p.evaluate("q=>{input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))}",EN_DELETE)
    expect(modal).to_have_count(0);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");clear()
    token=next(c["value"] for c in c.cookies() if c["name"]=="bot_session");task=pending_task(workspace,owner,digest(token))
    p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    before=p.evaluate("()=>paragraphWorkers.created")
    p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN_DELETE)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0);assert p.evaluate("()=>paragraphWorkers.created")==before
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>docxParagraphEditAllowed()");clear()
    # Held latest authenticated final source check plus actual same browser
    # cookie replacement must never reveal the old owner's result.
    begin(EN_DELETE);chooser.set_input_files(payload("account.docx"))
    p.evaluate("""()=>{const row=document.querySelector('.docx-paragraph-edit-dialog > section'),native=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.paragraphReveals=0;
      Object.defineProperty(row,'hidden',{get(){return native.get.call(this)},set(v){if(v===false)paragraphReveals++;return native.set.call(this,v)}});
      const read=FileReader.prototype.readAsArrayBuffer;window.editNative=read;let i=0;
      FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='account.docx'&&++i===2){window.editHeld={reader:this,file:f};return;}return read.call(this,f)};
    }""")
    tap(start);p.wait_for_function("()=>!!window.editHeld");expect(verified).to_be_hidden();delay[0]=True
    p.evaluate("()=>editNative.call(editHeld.reader,editHeld.file)")
    deadline=monotonic()+10
    while not held and monotonic()<deadline:p.wait_for_timeout(20)
    assert len(held)==1
    other=browser.new_context()
    try:
        r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
        c.add_cookies(other.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000)
        assert p.evaluate("()=>paragraphReveals===0")
    finally:other.close()
    p.wait_for_function("()=>paragraphWorkers.created===paragraphWorkers.terminated")
    assert not outside and not sent and not errors,(outside,sent,errors)
    assert len(downloads)==4 and len(ordinary)==int(ready) and not allow[0]
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    assert all(x==200 for x in server.edit_http[asset_start:])
    c.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: four actual private Word edits, EN/TA, independent exact ZIP/XML/source+every preserved member, old ordinary and compound gates, tamper/Cancel/Temp/task/account scope, no upload/provider/external",flush=True)

def main():
    widths={int(x) for x in os.getenv("PARAGRAPH_EDIT_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("PARAGRAPH_EDIT_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and 390 not in widths:continue
                    adapter=Adapter(ready);root=Path(tmp)/(engine+("-ready" if ready else "-keyless"))
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(EditQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False;server.edit_http=[]
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        for w in ([390] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,server,origin,w,ready)
                        assert not adapter.calls,adapter.calls
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
