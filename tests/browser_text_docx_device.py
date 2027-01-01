"""Real signed-in local TXT/Markdown → literal Word DOCX, no provider."""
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
from backend.docx_device import TEXT_URL as CONVERT_URL
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_text_docx_device import verify_document

EN="Convert this text file to DOCX"
TA="இந்த md கோப்பை docx ஆக மாற்று"
DEVICE="Create literal DOCX on this device. No model or upload."
MISSING="Choose one local TXT or Markdown. No model needed."
REFUSE="Choose one supported local text file for private Word conversion. Nothing uploaded."
TXT_LINES=['  heading **literal**  ','','தமிழ்\tالعربية\t日本語 😀','<img src=x onerror=alert(1)> & [link](https://example.invalid) ',' \t  ',*[f"line {i}" for i in range(6)],'last  ','']
TXT=('\ufeff'+'\r\n'.join(TXT_LINES)).encode()
MD_LINES=['```','#  title','\t**  00** & < > ]]>','\u202eabc\u200d','A\u0301']
MD='\n'.join(MD_LINES).encode()

def file(name,raw):return {"name":name,"mimeType":"text/markdown" if name.endswith(".md") else "text/plain","buffer":raw}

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
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic Word fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialogs.append(d.message),d.dismiss()));p.on("download",lambda d:downloads.append(d.suggested_filename))
    p.add_init_script(r"""(()=>{const Real=window.Worker;window.textDocxWorkers={created:0,terminated:0};window.textDocxBlobs=new Set();
        window.Worker=class extends Real{constructor(...a){super(...a);this.convert=String(a[0]).includes('/text-docx-');if(this.convert)textDocxWorkers.created++;}terminate(){if(this.convert){this.convert=false;textDocxWorkers.terminated++;}return super.terminate();}};
        const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
        URL.createObjectURL=v=>{const u=create(v);if(v instanceof Blob&&v.type==='application/vnd.openxmlformats-officedocument.wordprocessingml.document')textDocxBlobs.add(u);return u;};URL.revokeObjectURL=u=>{textDocxBlobs.delete(u);return revoke(u);};})();""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&textDocxAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Create Word from text on device",exact=True);field=p.locator("#message");picker=p.locator("#attachments")
    send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#text-docx-recipient-description")
    choose=d.get_by_label("Choose local TXT or Markdown",exact=True);status=d.get_by_role("status");download=d.get_by_role("button",name="Download DOCX",exact=True)
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".text-docx-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>textDocxWorkers.created===textDocxWorkers.terminated&&textDocxBlobs.size===0",timeout=10000)
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def begin(command,desc):
        field.fill(command);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","text-docx-recipient-description")
        tap(send);expect(d).to_be_visible();assert field.input_value()==command;fits()
    def run():
        tap(d.get_by_role("button",name="Create DOCX",exact=True));expect(d.get_by_text("Verified literal-text DOCX",exact=True)).to_be_visible(timeout=30000);expect(download).to_be_enabled();fits()
    def verify(source,grid):
        assert hashlib.sha256(source).hexdigest() in d.inner_text()
        with p.expect_download(timeout=20000) as event:tap(download)
        dl=event.value;assert dl.suggested_filename=="text-document.docx",dl.suggested_filename
        raw=Path(dl.path()).read_bytes();assert hashlib.sha256(raw).hexdigest() in d.inner_text()
        verify_document(raw,grid);expect(status).to_contain_text("Original text and your chat draft are unchanged.")
        return raw
    def clear():p.evaluate("()=>clearAttachments()");field.fill("")
    def draft_hash(raw):
        expected=hashlib.sha256(raw).hexdigest()
        actual=p.evaluate("""async()=>{if(selectedFiles.length!==1)return '';const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}""")
        assert actual==expected
    # Typed-before-select and select-before-typed both use exact same private
    # intent route, no provider key and no raw attachment transfer.
    if w==390:field.fill(EN);expect(hint).to_have_text(MISSING)
    picker.set_input_files(file("source.txt",TXT))
    begin(" \n"+EN+" \n",DEVICE);run();expect(d.get_by_text("1–10 of "+str(len(TXT_LINES)),exact=True)).to_be_visible();tap(d.get_by_role("button",name="Next paragraphs"));expect(d.get_by_text("11–"+str(len(TXT_LINES))+" of "+str(len(TXT_LINES)),exact=True)).to_be_visible();expect(d.get_by_text("Paragraph "+str(len(TXT_LINES)),exact=True)).to_be_visible();tap(d.get_by_role("button",name="Previous paragraphs"));raw=verify(TXT,TXT_LINES);draft_hash(TXT);assert b"source.txt" not in raw;close();clear()
    begin(TA,MISSING);choose.set_input_files(file("தமிழ்.md",MD));run();verify(MD,MD_LINES);close();clear()
    # The explicit local tool does not accept saved/Space reconstructed File.
    p.evaluate("""()=>{selectedFiles=[new File(['h\\n1'],'saved.txt',{type:'text/plain'})];renderAttachments();syncSendButton();}""")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(d).to_have_count(0);clear()
    for general in ("How do you convert text to a Word document?","Save this text as Word","Create a Word document","Export Markdown to Word"):
        field.fill(general);expect(hint).to_be_hidden()
        if not ready:expect(send).to_be_disabled()
        else:expect(send).to_be_enabled()
    clear();begin(EN,MISSING);choose.set_input_files(file("invalid.txt",b'h\n\x00bad'))
    tap(d.get_by_role("button",name="Create DOCX",exact=True));expect(status).to_contain_text("Source contains unsupported control")
    expect(d.get_by_text("Verified literal-text DOCX",exact=True)).to_be_hidden()
    # User can correct selection, explicit empty row retained, no fallback.
    choose.set_input_files(file("valid.txt",b'h\n\n'));run();verify(b'h\n\n',['h','','']);close();clear()
    if w==1363:
        # Only generated-workbook conversion action exposed by this endpoint.
        res=p.evaluate("""async url=>{const worker=new Worker(url);try{const send=m=>new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('timeout')),10000);worker.onmessage=e=>{clearTimeout(t);resolve(e.data)};worker.postMessage(m)});return [await send({id:1,action:'open-document',buffer:new ArrayBuffer(50)}),await send({id:2,action:'read-docx'}),await send({id:3,action:'analyze'})];}finally{worker.terminate();}}""",CONVERT_URL)
        assert all(v["ok"] is False and v["message"]=="Unsupported conversion operation or source size." for v in res),res
        begin(EN,MISSING);choose.set_input_files(file("oversized.txt",b"h\n"+b"x"*262144))
        expect(d.get_by_role("button",name="Create DOCX",exact=True)).to_be_disabled();close();clear()
        if ready:
            picker.set_input_files([file("one.txt",TXT),file("two.txt",TXT)])
            field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(d).to_have_count(0);clear()
            picker.set_input_files(file("wrong.md",MD));field.fill("Convert this TXT to DOCX");expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()
        begin(EN,MISSING);choose.set_input_files(file("source.txt",TXT));run();before=len(downloads)
        p.evaluate("""()=>{window.realTextRead=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){return realTextRead.call(this,f.name==='source.txt'?new Blob([new Uint8Array(f.size)]):f);};}""")
        tap(download);expect(status).to_contain_text("The selected text changed.");assert len(downloads)==before
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=realTextRead;delete window.realTextRead;}")
        run();verify(TXT,TXT_LINES);close();clear()
    # Hold the final session verification of an explicit export, then retire
    # the actual ordinary thread into Temporary before the response completes.
    begin(EN,MISSING);choose.set_input_files(file("source.txt",TXT));run();before=len(downloads);delay[0]=True;tap(download)
    p.wait_for_function("()=>document.querySelector('.text-docx-dialog [role=status]').textContent.includes('Rechecking')")
    until=monotonic()+8
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    close(lambda:p.evaluate("()=>switchThread('__temp__')"))
    try:held.pop().continue_()
    except Exception:pass
    p.wait_for_timeout(300);assert len(downloads)==before and p.evaluate("()=>!textDocxAllowed()")
    if w==390:
        # Actual distinct account replaces cookie during the source re-read
        # after the worker completes. No ready preview may be published.
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>textDocxAllowed()")
        clear();begin(EN,MISSING);choose.set_input_files(file("held.txt",TXT));before=len(downloads)
        p.evaluate("""()=>{const node=document.querySelector('.text-docx-dialog > section');
          const hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.wordRaceVisible=0;
          Object.defineProperty(node,'hidden',{configurable:true,get(){return hp.get.call(this)},set(v){if(v===false)wordRaceVisible++;return hp.set.call(this,v)}});
          const native=FileReader.prototype.readAsArrayBuffer;window.wordReadNative=native;let n=0;
          FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.txt'&&++n===2){window.heldTextRead={reader:this,file:f};return;}return native.call(this,f);}
        }""")
        tap(d.get_by_role("button",name="Create DOCX",exact=True));p.wait_for_function("()=>Boolean(window.heldTextRead)")
        expect(d.get_by_text("Verified literal-text DOCX",exact=True)).to_be_hidden();assert p.evaluate("()=>wordRaceVisible===0")
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other synthetic owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies());p.evaluate("()=>wordReadNative.call(heldTextRead.reader,heldTextRead.file)")
            expect(p.locator(".text-docx-dialog")).to_have_count(0,timeout=20000);assert p.evaluate("()=>wordRaceVisible===0") and len(downloads)==before
            p.wait_for_function("()=>textDocxWorkers.created===textDocxWorkers.terminated&&textDocxBlobs.size===0",timeout=10000)
        finally:
            p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=wordReadNative;delete window.wordReadNative;}")
            other.close()
    if w==1363:
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>textDocxAllowed()")
        clear();begin(EN,MISSING);choose.set_input_files(file("source.txt",TXT));run();before=len(downloads)
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other synthetic account","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies());tap(download)
            expect(p.locator(".text-docx-dialog")).to_have_count(0,timeout=20000);assert len(downloads)==before
        finally:other.close()
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>textDocxWorkers.created===textDocxWorkers.terminated&&textDocxBlobs.size===0")
    c.close();print(f"PASS {engine} {'ready' if ready else 'keyless'} {w}: actual literal DOCX/ZIP/python-docx paragraphs, EN/Tamil, original/draft, source and owner/scope denial, zero upload/provider/external.",flush=True)


def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        widths={int(x) for x in os.getenv("TEXT_DOCX_WIDTHS","1363,390,320").split(",")}
        for engine in os.getenv("TEXT_DOCX_ENGINE","chromium,webkit").split(","):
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
