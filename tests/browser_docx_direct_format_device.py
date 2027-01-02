"""Actual private typed Word direct normal/complex-script run formatting."""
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
from backend.docx_device import DIRECT_FORMAT_URL
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_docx_direct_format_device import (
    MIME,EN_BOLD_ON,EN_ITALIC_OFF,TA_BOLD_ON,TA_ITALIC_OFF,styled_fixture,op,verify,
)
RAW=styled_fixture()
DEVICE="Review private direct Word formatting on this device. No model or upload."
MISSING="Choose one local DOCX for direct paragraph formatting. No model needed."
REFUSE="Use one exact Word bold/italic on/off command and one local DOCX. Nothing uploaded."
TA_BOLD_OFF="இந்த DOCX கோப்பில் பத்தி 1 க்கு தடித்த எழுத்தை முடக்கு"
TA_ITALIC_ON="இந்த DOCX கோப்பில் பத்தி 1 க்கு சாய்வு எழுத்தை இயக்கு"
def payload(name="style.docx",raw=RAW):return {"name":name,"mimeType":MIME if name.endswith(".docx") else "application/octet-stream","buffer":raw}
class FormatQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==DIRECT_FORMAT_URL:self.server.format_http.append(int(code))
        return super().send_response(code,message)
def install_observer(p):
    p.add_init_script("""(()=>{
        const Real=window.Worker;window.formatWorkers={created:0,terminated:0};window.formatResult=null;window.formatProof=null;
        window.Worker=class extends Real{constructor(...a){super(...a);this.wordFormat=String(a[0]).includes('/direct-format-');
          if(this.wordFormat){formatWorkers.created++;this.addEventListener('message',e=>{
            if(e.data?.ok===true&&e.data.kind==='direct-word-format-proof')formatProof=e.data;
            if(e.data?.ok===true&&e.data.kind==='direct-word-format'){
              formatResult=e.data;
              if(window.formatTamper==='state'){window.formatTamper=null;formatResult.beforeRuns[0].i=true;formatResult.afterRuns[0].i=true;}
              else if(window.formatTamper==='after'){window.formatTamper=null;formatResult.afterRuns[0].b=false;}
              else if(window.formatTamper==='row'){window.formatTamper=null;formatResult.before[1].text='forged unrelated row';formatResult.after[1].text='forged unrelated row';}
              else if(window.formatTamper==='offset'){window.formatTamper=null;formatResult.members[0].dataOffset=99;}
              else if(window.formatTamper==='bytes'){window.formatTamper=null;new Uint8Array(formatResult.output)[0]^=1;}
            }
          });}}
          terminate(){if(this.wordFormat){this.wordFormat=false;formatWorkers.terminated++;}return super.terminate();}};
        const make=URL.createObjectURL,issued=new Map();
        URL.createObjectURL=function(blob){const url=Reflect.apply(make,this,arguments);
          if(blob instanceof Blob&&blob.type==='application/vnd.openxmlformats-officedocument.wordprocessingml.document'&&formatResult&&blob.size===formatResult.outputSize){
            const sha=formatResult.outputSha256;
            issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>Array.from(new Uint8Array(h),v=>v.toString(16).padStart(2,'0')).join('')===sha).catch(()=>false));
          }return url;};
        window.formatVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;try{return await Promise.race([issued.get(url),new Promise(r=>{tm=setTimeout(()=>r(false),2000)})]);}finally{clearTimeout(tm);}};
    })()""")
def exercise(browser,server,origin,w,ready):
    touch=w<=390;c=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];assets=[];ordinary=[];allow=[False];held=[];delay=[False];asset_start=len(server.format_http)
    def guard(route):
        req=route.request;url=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",url):
            try:valid=not req.is_navigation_request() and req.frame.evaluate("url=>window.formatVerifiedBlob?.(url)",url) is True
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
        if req.method=="GET" and "/direct-format-" in url:assets.append(url)
        if req.method=="GET" and url.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic Word direct format fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));install_observer(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof docxParagraphEditAllowed==='function'&&docxParagraphEditAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");attach=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True)
    hint=p.locator("#docx-paragraph-edit-recipient-description");fallback=p.locator("#private-file-refusal-description")
    modal=p.get_by_role("dialog",name="Set direct Word formatting on device",exact=True)
    chooser=modal.get_by_label("Choose local DOCX",exact=True);start=modal.get_by_role("button",name="Prepare edited copy",exact=True)
    verified=modal.get_by_text("Verified Word direct format copy",exact=True);status=modal.get_by_role("status")
    download=modal.get_by_role("button",name="Download DOCX copy",exact=True,include_hidden=True)
    tap=lambda loc:loc.tap() if touch else loc.click()
    def clear():p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    def close():
        tap(modal.get_by_role("button",name="Cancel",exact=True));expect(modal).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>formatWorkers.created===formatWorkers.terminated")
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
        v=p.evaluate("()=>({...formatResult,output:undefined,sourceProof:formatProof})")
        expect(modal.get_by_text("Direct run properties before and after",exact=True)).to_be_visible()
        expect(modal.get_by_text("Body paragraph 1 · edited direct format",exact=True)).to_be_visible()
        expect(modal).to_contain_text("all stored text unchanged")
        text=modal.inner_text();name=operation["property"];flag="on" if operation["enabled"] else "off"
        assert f"normal {name} explicit {flag}" in text and f"complex-script {name} explicit {flag}" in text
        assert "inherited" in text and v["sourceSha256"] in text and v["outputSha256"] in text
        assert not modal.locator("iframe,img,script,object,embed").count()
        with p.expect_download(timeout=30000) as got:tap(download)
        d=got.value;assert d.suggested_filename=="document-edited-copy.docx"
        verify(RAW,operation,v,d.path().read_bytes())
        expect(field).to_have_value(q);assert p.evaluate("()=>selectedFiles.length")==int(selected);original();close();clear()
    if ready:p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
    if touch and not ready:
        actual(TA_BOLD_OFF,op("bold",False),True);actual(TA_ITALIC_ON,op("italic",True),False)
    else:
        actual(TA_BOLD_ON if touch else EN_BOLD_ON,op("bold",True),True)
        if ready:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
        actual(TA_ITALIC_OFF if touch else EN_ITALIC_OFF,op("italic",False),False)
    assert len(downloads)==2 and server.format_http[asset_start:] and all(x==200 for x in server.format_http[asset_start:]) and all(u==origin+DIRECT_FORMAT_URL for u in assets)
    # Unsupported addresses refuse with actual worker, never partial output.
    begin("Set bold on for paragraph 99 in this DOCX",RAW);tap(start)
    expect(status).to_contain_text("existing nonempty main-body paragraph",timeout=35000);expect(verified).to_be_hidden();expect(download).to_be_disabled();original();close();clear()
    p.evaluate("""()=>{window.formatReads=0;const readers=FileReader.prototype,blobs=Blob.prototype;window.formatRestoreReads=[];
       for(const k of ['readAsArrayBuffer','readAsText','readAsDataURL','readAsBinaryString'])if(typeof readers[k]==='function'){
         const real=readers[k];formatRestoreReads.push(()=>readers[k]=real);readers[k]=function(f,...a){if(f instanceof File)formatReads++;return real.call(this,f,...a);};}
       for(const k of ['arrayBuffer','text','stream'])if(typeof blobs[k]==='function'){
         const real=blobs[k];formatRestoreReads.push(()=>blobs[k]=real);blobs[k]=function(...a){if(this instanceof File)formatReads++;return real.apply(this,a);};}
    }""")
    attach.set_input_files(payload());created=p.evaluate("()=>formatWorkers.created")
    for q in ("Set bold on for paragraph 0 in this DOCX","Bold paragraph 1 in this DOCX","Make paragraph 1 italic in this Word document",
              "Make paragraph 1 bold","Set bold on for paragraph 1 in this DOCX then upload it","Format paragraph 1 as bold in this DOCX",
              "Make paragraph 1 bold in attached DOCX","Bold the first paragraph in this DOCX","Set paragraph 1 to bold in this DOCX","Make the first paragraph italic in this DOCX",
              "முதல் பத்திக்கு தடித்த எழுத்தை இயக்கு","இணைத்த DOCX கோப்பில் முதல் பத்திக்கு தடித்த எழுத்தை இயக்கு"):
        field.fill(q);expect(hint).to_have_text(REFUSE);tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);expect(field).to_have_value(q)
        assert p.evaluate("()=>formatReads")==0 and p.evaluate("()=>formatWorkers.created")==created and not sent
    p.evaluate("()=>formatRestoreReads.forEach(fn=>fn())");original()
    if ready:
        for q in ("How do I make paragraph 1 bold in Word?","Make the first paragraph italic on my website","Summarize this Word document"):
            n=len(ordinary);field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_hidden();allow[0]=True;tap(send)
            expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked");p.wait_for_function("()=>!readingFiles&&!input.readOnly")
            assert len(ordinary)==n+1 and not allow[0];original()
    clear()
    for q in ("Make paragraph 1 bold","Bold the first paragraph","முதல் பத்திக்கு தடித்த எழுத்தை இயக்கு"):
        field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_hidden()
        if ready:expect(send).to_be_enabled()
        else:expect(send).to_be_disabled()
    clear()
    field.fill("Bold paragraph 1 in this DOCX");expect(hint).to_have_text(REFUSE);tap(send)
    expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);clear()
    p.evaluate("()=>{selectedFiles=[new File(['fixture'],'fabricated.docx')];renderAttachments();syncSendButton()}")
    field.fill(EN_BOLD_ON);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    if ready:
        for kind,needle in (("state","Original Word paragraph or member proof mismatch"),("after","Invalid verified"),
                            ("row","Original Word paragraph or member proof mismatch"),("offset","ZIP layout"),("bytes","integrity mismatch")):
            p.evaluate("x=>window.formatTamper=x",kind);begin(EN_BOLD_ON);chooser.set_input_files(payload());tap(start)
            expect(status).to_contain_text(needle,timeout=35000);expect(verified).to_be_hidden();expect(download).to_be_disabled()
            assert len(downloads)==2;close();clear()
        begin(EN_BOLD_ON);chooser.set_input_files(payload());tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("()=>{formatResult.beforeRuns[0].i=true;formatResult.afterRuns[0].i=true}")
        tap(download);expect(status).to_contain_text("Original Word paragraph or member proof mismatch",timeout=15000);expect(verified).to_be_hidden()
        assert len(downloads)==2;close();clear()
        begin(EN_ITALIC_OFF);chooser.set_input_files(payload("changed.docx"));tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("""()=>{const real=FileReader.prototype.readAsArrayBuffer;window.formatNative=real;
          FileReader.prototype.readAsArrayBuffer=function(f){return real.call(this,f.name==='changed.docx'?new Blob([new Uint8Array(f.size)]):f)}}""")
        tap(download);expect(status).to_contain_text("selected Word file changed",timeout=15000);expect(verified).to_be_hidden()
        p.evaluate("()=>FileReader.prototype.readAsArrayBuffer=formatNative");assert len(downloads)==2;close();clear()
        begin(EN_BOLD_ON);chooser.set_input_files(payload());tap(start);expect(verified).to_be_visible(timeout=35000)
        p.evaluate("""()=>{input.value='Different draft';input.dispatchEvent(new Event('input',{bubbles:true}));
          [...document.querySelectorAll('.docx-paragraph-edit-dialog button')].find(b=>b.textContent==='Download DOCX copy')?.click();}""")
        expect(modal).to_have_count(0,timeout=10000);expect(field).to_have_value("Different draft");assert len(downloads)==2;clear()
        begin(EN_BOLD_ON);chooser.set_input_files(payload("held.docx"))
        p.evaluate("""()=>{const real=FileReader.prototype.readAsArrayBuffer;window.formatNative=real;let n=0;
          FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.docx'&&++n===2){window.formatHeld={reader:this,file:f};return;}return real.call(this,f)}}""")
        tap(start);p.wait_for_function("()=>!!window.formatHeld");expect(verified).to_be_hidden();close()
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=formatNative;try{formatNative.call(formatHeld.reader,formatHeld.file)}catch{}delete window.formatHeld}")
        assert len(downloads)==2;expect(field).to_have_value(EN_BOLD_ON);clear()
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
    p.evaluate("q=>{input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))}",EN_BOLD_ON)
    expect(modal).to_have_count(0);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");clear()
    token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session");task=pending_task(workspace,owner,digest(token))
    p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    before=p.evaluate("()=>formatWorkers.created")
    p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN_BOLD_ON)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0);assert p.evaluate("()=>formatWorkers.created")==before
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>docxParagraphEditAllowed()");clear()
    begin(EN_BOLD_ON);chooser.set_input_files(payload("account.docx"))
    p.evaluate("""()=>{const row=document.querySelector('.docx-paragraph-edit-dialog > section'),hidden=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.formatReveals=0;
      Object.defineProperty(row,'hidden',{get(){return hidden.get.call(this)},set(v){if(v===false)formatReveals++;return hidden.set.call(this,v)}});
      const read=FileReader.prototype.readAsArrayBuffer;window.formatNative=read;let i=0;
      FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='account.docx'&&++i===2){window.formatHeld={reader:this,file:f};return;}return read.call(this,f)};
    }""")
    tap(start);p.wait_for_function("()=>!!window.formatHeld");expect(verified).to_be_hidden();delay[0]=True
    p.evaluate("()=>formatNative.call(formatHeld.reader,formatHeld.file)")
    deadline=monotonic()+10
    while not held and monotonic()<deadline:p.wait_for_timeout(20)
    assert len(held)==1
    new=browser.new_context()
    try:
        r=new.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
        c.add_cookies(new.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000)
        assert p.evaluate("()=>formatReveals===0")
    finally:new.close()
    p.wait_for_function("()=>formatWorkers.created===formatWorkers.terminated")
    assert not outside and not sent and not errors,(outside,sent,errors)
    assert len(downloads)==2 and len(ordinary)==3*int(ready) and not allow[0]
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued" and all(code==200 for code in server.format_http[asset_start:])
    c.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: actual editable direct normal/complex-script Word bold/italic on/off, independent text/XML/other style and member preservation, EN/TA scope/refusal/Cancel/tamper, no upload/provider/external.",flush=True)
def main():
    widths={int(x) for x in os.getenv("DIRECT_FORMAT_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("DIRECT_FORMAT_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and 390 not in widths:continue
                    adapter=Adapter(ready);root=Path(tmp)/(engine+("-ready" if ready else "-keyless"))
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(FormatQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False;server.format_http=[]
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        for w in ([390] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,server,origin,w,ready)
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
