"""Actual private normal-composer literal citations for TXT/MD/DOCX."""
import hashlib
import io
import os
import re
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from pypdf import PdfWriter
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.docx_device import SEARCH_URL
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_document_search_device import TXT,MD,EN,TA,QUERY,word_fixture,hidden_word,encrypted_word,verify_result

DEVICE="Find exact text on this device. No model or upload."
MISSING="Choose one local TXT, Markdown, DOCX or PDF. No model needed."
REFUSE="Use the exact quoted document-search command and one supported local file. Nothing uploaded."

def file(name,raw):
    mime={"txt":"text/plain","md":"text/markdown","docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document","pdf":"application/pdf"}.get(name.rsplit(".",1)[-1],"application/octet-stream")
    return {"name":name,"mimeType":mime,"buffer":raw}

def citation_address(l):
    if l["kind"]=="line":return f'Line {l["line"]}'
    if l["kind"]=="paragraph":return f'Stored Word block {l["block"]} · body paragraph {l["paragraph"]}'
    return f'Stored Word block {l["block"]} · table {l["table"]} · row {l["row"]} · column {l["column"]} · cell paragraph {l["cellParagraph"]}'

def verify_review(page,modal,raw,fmt,query,name):
    expect(modal.get_by_text("Verified literal search",exact=True)).to_be_visible(timeout=30000)
    # The browser worker produced this data; instrumentation records only our
    # synthetic result to independently check every actual citation and DOM.
    v=page.evaluate("()=>window.searchTestResult")
    verify_result(raw,fmt,query,v)
    expect(modal.get_by_text(re.compile(rf'^{v["total"]} exact literal matches across {v["corpus"]["records"]} verified '))).to_be_visible()
    digest=hashlib.sha256(raw).hexdigest();assert digest in modal.inner_text() and name in modal.inner_text()
    if not v["total"]:expect(modal.get_by_text("No literal match in the complete verified supported corpus. This is not a semantic answer.",exact=True)).to_be_visible()
    rows=modal.locator("article");assert rows.count()==len(v["hits"])
    for i,h in enumerate(v["hits"]):
        row=rows.nth(i)
        expect(row.locator("strong")).to_have_text(f"Match {i+1} · "+citation_address(h["location"]))
        expect(row.locator("small")).to_contain_text(digest)
        expect(row.locator("small")).to_contain_text(f'record {h["record"]} · offsets [{h["start"]}, {h["end"]})')
        expect(row.locator("mark")).to_have_text(query)
    assert modal.locator("img,a,iframe,script").count()==0
    assert modal.get_by_role("button",name=re.compile("Download|Add to chat")).count()==0
    return v

def install_observer(page):
    page.add_init_script(r"""(()=>{const Real=window.Worker;window.searchWorkers={created:0,terminated:0};window.searchTestResult=null;
        window.searchAllWorkers=0;window.searchFileReads=0;
        for(const k of ['arrayBuffer','text','stream']){const old=Blob.prototype[k];if(old)Blob.prototype[k]=function(...a){if(this instanceof File)searchFileReads++;return old.apply(this,a);};}
        for(const k of ['readAsArrayBuffer','readAsDataURL','readAsText','readAsBinaryString']){const old=FileReader.prototype[k];if(old)FileReader.prototype[k]=function(...a){if(a[0] instanceof File)searchFileReads++;return old.apply(this,a);};}
        window.Worker=class extends Real{constructor(...a){super(...a);searchAllWorkers++;this.search=String(a[0]).includes('/literal-search-');
            if(this.search){searchWorkers.created++;this.addEventListener('message',e=>{if(e.data?.ok===true)searchTestResult=e.data.data;});}}
            terminate(){if(this.search){this.search=false;searchWorkers.terminated++;}return super.terminate();}};})();""")

def exercise(browser,origin,w,h,touch,engine,ready):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];alerts=[];downloads=[];held=[];delay=[False]
    def guard(route):
        req=route.request;u=req.url
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if req.method=="POST" and not (u.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}):
            sent.append(u);return route.abort()
        if req.method=="GET" and u.endswith("/api/session") and delay[0]:
            delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic literal search fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(alerts.append(d.message),d.dismiss()));p.on("download",lambda d:downloads.append(d.suggested_filename))
    install_observer(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&documentSearchAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Find exact text on device",exact=True);field=p.locator("#message");picker=p.locator("#attachments")
    send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#document-search-recipient-description")
    choose=d.get_by_label("Choose local document",exact=True);status=d.get_by_role("status");start=d.get_by_role("button",name="Search document",exact=True)
    verified=d.get_by_text("Verified literal search",exact=True)
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".document-search-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>searchWorkers.created===searchWorkers.terminated",timeout=10000)
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def begin(command,desc):
        field.fill(command);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","document-search-recipient-description")
        tap(send);expect(d).to_be_visible();assert field.input_value()==command;fits()
    def check(raw,fmt,query,name):
        v=verify_review(p,d,raw,fmt,query,name);fits();return v
    def clear():p.evaluate("()=>clearAttachments()");field.fill("")
    def draft_hash(raw):
        actual=p.evaluate("""async()=>{if(selectedFiles.length!==1)return '';const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}""")
        assert actual==hashlib.sha256(raw).hexdigest()
    if w==390:field.fill(EN);expect(hint).to_have_text(MISSING)
    picker.set_input_files(file("source.txt",TXT));begin(" \n"+EN+" \n",DEVICE)
    assert check(TXT,"txt",QUERY,"source.txt")["total"]==3;draft_hash(TXT);close();clear()
    begin(TA,MISSING);choose.set_input_files(file("தமிழ்.md",MD));tap(start);assert check(MD,"md","தமிழ்","தமிழ்.md")["total"]==3;close();clear()
    word=word_fixture()
    picker.set_input_files(file("contract.docx",word));begin(EN,DEVICE);v=check(word,"docx",QUERY,"contract.docx")
    assert v["total"]==5 and v["hits"][0]["start"]==3 and v["hits"][3]["location"]["cellParagraph"]==2
    draft_hash(word);close();clear()
    zero='Find "CANCELLATION FEE" in this document'
    begin(zero,MISSING);choose.set_input_files(file("contract.docx",word));tap(start);assert check(word,"docx","CANCELLATION FEE","contract.docx")["total"]==0;close();clear()
    # Unsupported inputs, even a late hidden Word block after early matches,
    # do not display partial citations or a fake zero result.
    begin(EN,MISSING)
    for name,bad in (("bad.txt",b"cancellation fee\n\x00bad"),("bad.md",b"cancellation fee\r\nnext\nwrong"),("hidden.docx",hidden_word(word)),("encrypted.docx",encrypted_word(word)),("broken.docx",b"not a zip")):
        choose.set_input_files(file(name,bad));tap(start);expect(status).to_contain_text("No search result shown");expect(verified).to_be_hidden();expect(d.locator("article")).to_have_count(0)
    choose.set_input_files(file("valid.txt",TXT));tap(start);check(TXT,"txt",QUERY,"valid.txt");close();clear()
    for command in (EN+" and send",EN.replace("in this","in\nthis"),EN.replace("Find ","Find\t"),'Find "" in this document','Find cancellation fee in this document',TA.replace("ஆவணத்தில் ","ஆவணத்தில்\n")):
        field.fill(command);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(d).to_have_count(0)
    for command in ("What is the cancellation fee in this document?","Summarize this document","Find restaurants nearby",'Find "news" on the web','Find "foo"'):
        field.fill(command);expect(hint).to_be_hidden()
        if not ready:expect(send).to_be_disabled()
        else:expect(send).to_be_enabled()
    clear()
    near_matches=('Find "cancellation fee" in the attached document','Find "cancellation fee" in this attached document','Find "cancellation fee" in attached document','Find "cancellation fee" in the document')
    # The shared refusal-only safety net now recognizes an explicit
    # attached/local source request even when no file was chosen. It never
    # executes a search or asks for upload. The generic "the document" form
    # still keeps the prior no-source provider/disabled route.
    shared_hint=p.locator("#private-file-refusal-description")
    for command in near_matches[:3]:
        before=p.evaluate("()=>[searchAllWorkers,searchFileReads]")
        field.fill(command);expect(hint).to_be_hidden()
        expect(shared_hint).to_have_text("This local file action is not supported. Nothing uploaded or sent to a model.")
        expect(send).to_have_attribute("aria-describedby","private-file-refusal-description")
        expect(send).to_be_enabled();tap(send)
        expect(p.locator("#turn-status")).to_have_text("This local file action is not supported by the private tools. No file or chat sent; your draft and files are retained.")
        assert field.input_value()==command and p.evaluate("()=>selectedFiles.length===0")
        assert p.evaluate("()=>[searchAllWorkers,searchFileReads]")==before
        assert not p.locator("dialog[open]").count() and not sent and not outside
    field.fill(near_matches[3]);expect(hint).to_be_hidden();expect(shared_hint).to_be_hidden()
    if ready:expect(send).to_be_enabled()
    else:expect(send).to_be_disabled()
    # All original selected-source gates below remain unchanged.
    picker.set_input_files(file("source.txt",TXT))
    for command in ('Find "cancellation fee"',*near_matches):
        field.fill(command);expect(hint).to_have_text(REFUSE);expect(send).to_be_enabled();tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(d).to_have_count(0);assert field.input_value()==command;draft_hash(TXT)
        assert not sent and not outside
    for command in ("What is the cancellation fee?","What is the cancellation fee in the attached document?","Summarize this attached document",'Find "news" on the web',"Find restaurants nearby"):
        field.fill(command);expect(hint).to_be_hidden()
        if ready:expect(send).to_be_enabled()
    clear()
    # Reconstructed File object without genuine chooser/paste/drop provenance.
    p.evaluate("""()=>{selectedFiles=[new File(['cancellation fee'],'saved.txt',{type:'text/plain'})];renderAttachments();syncSendButton();}""")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()
    if w==1363:
        pdfbuf=io.BytesIO();writer=PdfWriter();writer.add_blank_page(width=100,height=100);writer.write(pdfbuf);pdf=pdfbuf.getvalue()
        begin('Find "a" in this document',MISSING);many=b"a"*85;choose.set_input_files(file("many.txt",many));tap(start);v=check(many,"txt","a","many.txt");assert v["total"]==85 and len(v["hits"])==50;close();clear()
        begin(EN,MISSING);choose.set_input_files(file("unsupported.doc",pdf));expect(start).to_be_disabled();close();clear()
        begin(EN,MISSING);choose.set_input_files(file("oversize.pdf",b"a"*(5*1024*1024+1)));expect(start).to_be_disabled();close();clear()
        begin(EN,MISSING);choose.set_input_files(file("oversize.txt",b"a"*262145));expect(start).to_be_disabled();close();clear()
        if ready:
            picker.set_input_files([file("one.txt",TXT),file("two.docx",word)]);field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()
            picker.set_input_files(file("blank.pdf",pdf));begin(EN,DEVICE);expect(status).to_contain_text("No selectable text found in the PDF",timeout=30000);expect(verified).to_be_hidden();close();clear()
        # Actual closed worker refuses reader action.
        v=p.evaluate("""async url=>{const w=new Worker(url);try{return await new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('timeout')),10000);w.onmessage=e=>{clearTimeout(t);resolve(e.data)};w.postMessage({id:1,action:'extract',buffer:new ArrayBuffer(50)});});}finally{w.terminate();}}""",SEARCH_URL)
        assert v["ok"] is False and "Unsupported" in v["message"]
        # Same-size original digest mutation after verified worker search.
        begin(EN,MISSING);choose.set_input_files(file("mutate.txt",TXT))
        p.evaluate("""()=>{window.nativeSearchRead=FileReader.prototype.readAsArrayBuffer;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){return nativeSearchRead.call(this,f.name==='mutate.txt'&&++n===2?new Blob([new Uint8Array(f.size)]):f);};}""")
        tap(start);expect(status).to_contain_text("The selected document changed.");expect(verified).to_be_hidden();expect(d.locator("article")).to_have_count(0)
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=nativeSearchRead;delete window.nativeSearchRead;}")
        tap(start);check(TXT,"txt",QUERY,"mutate.txt");close();clear()
    # Hold the second original read, then hold the final session check and
    # retire into Temporary, ensuring no stale reveal or result.
    begin(EN,MISSING);choose.set_input_files(file("held.txt",TXT))
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.searchReadNative=native;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.txt'&&++n===2){window.heldSearchRead={reader:this,file:f};return;}return native.call(this,f)}}""")
    tap(start);p.wait_for_function("()=>Boolean(window.heldSearchRead)");expect(verified).to_be_hidden();delay[0]=True;p.evaluate("()=>searchReadNative.call(heldSearchRead.reader,heldSearchRead.file)")
    until=monotonic()+8
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    close(lambda:p.evaluate("()=>switchThread('__temp__')"))
    try:held.pop().continue_()
    except Exception:pass
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=searchReadNative;delete window.heldSearchRead;delete window.searchReadNative;}")
    assert p.evaluate("()=>!documentSearchAllowed()")
    if w in (390,1363):
        # Both a nonempty result and a verified zero result still need final
        # owner/cookie validation. No old-source snippet or zero banner shown.
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>documentSearchAllowed()");clear()
        command=zero if w==390 else EN;begin(command,MISSING);choose.set_input_files(file("held.txt",TXT))
        p.evaluate("""()=>{const node=document.querySelector('.document-search-dialog > section'),hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');
          window.searchRaceVisible=0;Object.defineProperty(node,'hidden',{get(){return hp.get.call(this)},set(v){if(v===false)searchRaceVisible++;return hp.set.call(this,v)}});
          const native=FileReader.prototype.readAsArrayBuffer;window.searchReadNative=native;let n=0;
          FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.txt'&&++n===2){window.heldSearchRead={reader:this,file:f};return;}return native.call(this,f);}
        }""")
        tap(start);p.wait_for_function("()=>Boolean(window.heldSearchRead)")
        expect(verified).to_be_hidden();assert p.evaluate("()=>searchRaceVisible===0&&searchWorkers.created===searchWorkers.terminated")
        assert p.evaluate("()=>searchTestResult.total")== (0 if w==390 else 3)
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other synthetic owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies());p.evaluate("()=>searchReadNative.call(heldSearchRead.reader,heldSearchRead.file)")
            expect(p.locator(".document-search-dialog")).to_have_count(0,timeout=20000);assert p.evaluate("()=>searchRaceVisible===0")
        finally:
            p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=searchReadNative;delete window.searchReadNative;}");other.close()
    assert not outside and not sent and not errors and not alerts and not downloads,(outside,sent,errors,alerts,downloads)
    assert p.evaluate("()=>searchWorkers.created===searchWorkers.terminated")
    c.close();print(f"PASS {engine} {'ready' if ready else 'keyless'} {w}: complete literal TXT/MD/DOCX counts and exact UTF16 citations, Tamil/emoji/split runs/table addresses, malformed/zero/refusal, owner/session/draft, zero provider/upload/external/download.",flush=True)

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        widths={int(x) for x in os.getenv("DOCUMENT_SEARCH_WIDTHS","1363,390,320").split(",")}
        for engine in os.getenv("DOCUMENT_SEARCH_ENGINE","chromium,webkit").split(","):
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
