"""Actual signed-in private outline TXT/MD -> editable PowerPoint PPTX."""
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
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.pptx_device import OUTLINE_URL
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_outline_pptx_device import TXT, MD, SLIDES, MD_SLIDES, EN, TA, MIME, verify_deck

DEVICE="Create editable outline PPTX on this device. No model or upload."
MISSING="Choose one local TXT or Markdown outline. No model needed."
REFUSE="Use the exact outline-to-PowerPoint command and one supported local text file. Nothing uploaded."

def file(name,raw):return {"name":name,"mimeType":"text/markdown" if name.endswith(".md") else "text/plain","buffer":raw}
def download_deck(page,modal,tap,source,slides):
    assert hashlib.sha256(source).hexdigest() in modal.inner_text()
    with page.expect_download(timeout=20000) as event:tap(modal.get_by_role("button",name="Download PPTX",exact=True))
    dl=event.value;assert dl.suggested_filename=="outline-slides.pptx",dl.suggested_filename
    raw=Path(dl.path()).read_bytes();assert hashlib.sha256(raw).hexdigest() in modal.inner_text()
    verify_deck(raw,slides);expect(modal.get_by_role("status")).to_contain_text("Original outline and your chat draft are unchanged.")
    return raw

def exercise(browser,origin,w,h,touch,engine,ready):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];dialogs=[];downloads=[];held=[];delay=[False]
    def guard(route):
        req=route.request;u=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):return route.continue_()
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if req.method=="POST" and not (u.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}):
            sent.append(u);return route.abort()
        if req.method=="GET" and u.endswith("/api/session") and delay[0]:
            delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic outline fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialogs.append(d.message),d.dismiss()));p.on("download",lambda d:downloads.append(d.suggested_filename))
    p.add_init_script(r"""(()=>{const Real=window.Worker;window.outlineWorkers={created:0,terminated:0};window.outlineBlobs=new Set();
        window.Worker=class extends Real{constructor(...a){super(...a);this.outline=String(a[0]).includes('/outline-pptx-');if(this.outline)outlineWorkers.created++;}terminate(){if(this.outline){this.outline=false;outlineWorkers.terminated++;}return super.terminate();}};
        const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
        URL.createObjectURL=v=>{const u=create(v);if(v instanceof Blob&&v.type==='application/vnd.openxmlformats-officedocument.presentationml.presentation')outlineBlobs.add(u);return u;};URL.revokeObjectURL=u=>{outlineBlobs.delete(u);return revoke(u);};})();""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&outlinePptxAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Create PowerPoint from outline on device",exact=True);field=p.locator("#message");picker=p.locator("#attachments")
    send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#outline-pptx-recipient-description")
    choose=d.get_by_label("Choose local TXT or Markdown",exact=True);status=d.get_by_role("status");create=d.get_by_role("button",name="Create PPTX",exact=True);verified=d.get_by_text("Verified editable outline PPTX",exact=True)
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".outline-pptx-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>outlineWorkers.created===outlineWorkers.terminated&&outlineBlobs.size===0",timeout=10000)
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def begin(command,desc):
        field.fill(command);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","outline-pptx-recipient-description")
        tap(send);expect(d).to_be_visible();assert field.input_value()==command;fits()
    def ready_deck():
        expect(verified).to_be_visible(timeout=30000);expect(d.get_by_role("button",name="Download PPTX",exact=True)).to_be_enabled();fits()
    def clear():p.evaluate("()=>clearAttachments()");field.fill("")
    def check_review(slides):
        rows=d.get_by_label("Literal slides",exact=True).locator(":scope > div");assert rows.count()==len(slides)
        q=lambda s:json.dumps(s,ensure_ascii=False)
        for i,(title,body) in enumerate(slides):
            assert rows.nth(i).locator("pre").all_text_contents()==[q(title),*[q(v) for v in body]]
        assert d.locator("img").count()==0 and not dialogs
    def draft_hash(raw):
        actual=p.evaluate("""async()=>{if(selectedFiles.length!==1)return '';const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}""")
        assert actual==hashlib.sha256(raw).hexdigest()
    if w==390:field.fill(EN);expect(hint).to_have_text(MISSING)
    picker.set_input_files(file("source.txt",TXT));begin(" \n"+EN+" \n",DEVICE);ready_deck()
    check_review(SLIDES);raw=download_deck(p,d,tap,TXT,SLIDES);assert b"source.txt" not in raw;draft_hash(TXT);close();clear()
    begin(TA,MISSING);choose.set_input_files(file("தமிழ்.md",MD));tap(create);ready_deck();check_review(MD_SLIDES);download_deck(p,d,tap,MD,MD_SLIDES);close();clear()
    # Actual refusal of malformed inputs and correction in the same picker.
    begin(EN,MISSING)
    for source,msg in [(b"preamble\n# Title","first line must be # Title"),(b"# Title\n\tbad","unsupported control"),(b"# ","nonblank"),(b"# Title\n"+b"x"*73,"six body paragraphs"),(b"# Title\r\na\nb","consistent LF or CRLF")]:
        choose.set_input_files(file("bad.txt",source));tap(create);expect(status).to_contain_text(msg);expect(verified).to_be_hidden();expect(d.get_by_role("button",name="Download PPTX",exact=True,include_hidden=True)).to_be_disabled()
    valid=b"# Title\n";choose.set_input_files(file("valid.txt",valid));tap(create);ready_deck();check_review([("Title",[""])]);download_deck(p,d,tap,valid,[("Title",[""])]);close();clear()
    # Recognition of malformed explicit local requests is refusal only, no
    # broad claiming unrelated AI-created deck requests/reader questions.
    for cmd in (EN+" and send it",EN.replace("outline to","outline\nto"),EN.replace("this outline","this\toutline"),
                TA.replace("கோப்பை ","கோப்பை\n"),"Convert this outline to PPTX",EN+" மற்றும் அனுப்பு"):
        field.fill(cmd);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(d).to_have_count(0)
    for cmd in ("Create a PowerPoint presentation about science","How do I convert an outline to PowerPoint?","Create a presentation","Summarize this presentation"):
        field.fill(cmd);expect(hint).to_be_hidden()
        if not ready:expect(send).to_be_disabled()
        else:expect(send).to_be_enabled()
    clear()
    # Actual selected text cannot be uploaded by malformed local command.
    picker.set_input_files(file("source.txt",TXT));field.fill(EN.replace("to PowerPoint","to\nPowerPoint"));expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");draft_hash(TXT);clear()
    # An app-reconstructed File is not genuine selected local data.
    p.evaluate("""()=>{selectedFiles=[new File(['# Title'],'saved.txt',{type:'text/plain'})];renderAttachments();syncSendButton();}""")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()
    if w==1363:
        v=p.evaluate("""async url=>{const worker=new Worker(url);try{return await new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('timeout')),10000);worker.onmessage=e=>{clearTimeout(t);resolve(e.data)};worker.postMessage({id:1,action:'read',buffer:new ArrayBuffer(50)});});}finally{worker.terminate();}}""",OUTLINE_URL)
        assert v["ok"] is False and "Unsupported" in v["message"]
        begin(EN,MISSING);choose.set_input_files(file("oversized.txt",b"x"*32769));expect(create).to_be_disabled();close();clear()
        if ready:
            picker.set_input_files([file("one.txt",TXT),file("two.md",MD)]);field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()
            picker.set_input_files(file("wrong.csv",b"h\n1"));field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()
        begin(EN,MISSING);choose.set_input_files(file("source.txt",TXT));tap(create);ready_deck();before=len(downloads)
        p.evaluate("""()=>{window.nativeOutlineRead=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){return nativeOutlineRead.call(this,f.name==='source.txt'?new Blob([new Uint8Array(f.size)]):f);};}""")
        tap(d.get_by_role("button",name="Download PPTX",exact=True));expect(status).to_contain_text("The selected outline changed.");assert len(downloads)==before;expect(verified).to_be_hidden()
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=nativeOutlineRead;delete window.nativeOutlineRead;}")
        tap(create);ready_deck();download_deck(p,d,tap,TXT,SLIDES);close();clear()
    # Hold the final current-session check at explicit download, retire the
    # exact thread into Temporary before allowing a late response.
    begin(EN,MISSING);choose.set_input_files(file("source.txt",TXT));tap(create);ready_deck();before=len(downloads);delay[0]=True;tap(d.get_by_role("button",name="Download PPTX",exact=True))
    until=monotonic()+8
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    close(lambda:p.evaluate("()=>switchThread('__temp__')"))
    try:held.pop().continue_()
    except Exception:pass
    assert len(downloads)==before and p.evaluate("()=>!outlinePptxAllowed()")
    if w==390:
        # Actual cookie swap after worker/output digest and while second
        # original-source read is held; the old owner's preview never reveals.
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>outlinePptxAllowed()");clear()
        begin(EN,MISSING);choose.set_input_files(file("held.txt",TXT));before=len(downloads)
        p.evaluate("""()=>{const node=document.querySelector('.outline-pptx-dialog > section'),hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');
          window.outlineRaceVisible=0;Object.defineProperty(node,'hidden',{get(){return hp.get.call(this)},set(v){if(v===false)outlineRaceVisible++;return hp.set.call(this,v)}});
          const native=FileReader.prototype.readAsArrayBuffer;window.outlineReadNative=native;let n=0;
          FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.txt'&&++n===2){window.heldOutlineRead={reader:this,file:f};return;}return native.call(this,f);}
        }""")
        tap(create);p.wait_for_function("()=>Boolean(window.heldOutlineRead)")
        expect(verified).to_be_hidden();assert p.evaluate("()=>outlineRaceVisible===0&&outlineWorkers.created===outlineWorkers.terminated&&outlineBlobs.size===0")
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other synthetic owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies());p.evaluate("()=>outlineReadNative.call(heldOutlineRead.reader,heldOutlineRead.file)")
            expect(p.locator(".outline-pptx-dialog")).to_have_count(0,timeout=20000);assert p.evaluate("()=>outlineRaceVisible===0") and len(downloads)==before
            p.wait_for_function("()=>outlineWorkers.created===outlineWorkers.terminated&&outlineBlobs.size===0",timeout=10000)
        finally:
            p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=outlineReadNative;delete window.outlineReadNative;}");other.close()
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>outlineWorkers.created===outlineWorkers.terminated&&outlineBlobs.size===0")
    c.close();print(f"PASS {engine} {'ready' if ready else 'keyless'} {w}: exact editable PPTX/ZIP/graph/Unicode paragraphs, EN/Tamil, invalid/refusal and old Q&A, owner/source/draft/cancel, no provider/upload/external.",flush=True)

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        widths={int(x) for x in os.getenv("OUTLINE_PPTX_WIDTHS","1363,390,320").split(",")}
        for engine in os.getenv("OUTLINE_PPTX_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and (engine!="chromium" or 1363 not in widths):continue
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    adapter=Adapter(ready);srv.accounts=Accounts(Path(tmp)/(engine+("-ready" if ready else "-keyless")),lambda path:Chat(path,adapter));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(1363,936,False)] if ready else [(1363,936,False),(390,844,True),(320,640,True)]):
                            if w in widths:exercise(browser,origin,w,h,touch,engine,ready)
                        assert not adapter.calls
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()
if __name__=="__main__":main()
