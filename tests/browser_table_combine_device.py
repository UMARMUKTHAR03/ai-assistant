"""Real signed-in private CSV/TSV combination: no provider/bytes upload."""
import csv
import hashlib
import io
import os
import re
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter

EN="Combine these two CSV files"
TA="இந்த இரண்டு tsv கோப்புகளை இணை"
A='name,id\n"தமிழ், ""ஒன்று""",00012\nA,-1.5\nA,-1.5\n'.encode()
B='\ufeffname,id\r\n"multi\r\nline",""\r\n<img src=x onerror=alert(1)>,007\r\n'.encode()
T1='பெயர்\tஎண்\n"செல்\t1"\t001\n'.encode()
T2='பெயர்\tஎண்\r\nதமிழ்\t2\r\n'.encode()
DEVICE="On-device table combination. No model or upload."
MISSING="Choose two CSV or two TSV files. No model needed."
REFUSE="Choose two distinct same-format tables. Nothing uploaded."

def file(name,raw):return {"name":name,"mimeType":"text/tab-separated-values" if name.endswith(".tsv") else "text/csv","buffer":raw}

def rows(raw,ext):
    return list(csv.reader(io.StringIO(raw.decode("utf-8-sig"),newline=""),delimiter="," if ext=="csv" else "\t",strict=True))

def expected(left,right,ext):
    a,b=rows(left,ext),rows(right,ext)
    assert a[0]==b[0]
    out=io.StringIO(newline="")
    writer=csv.writer(out,delimiter="," if ext=="csv" else "\t",quoting=csv.QUOTE_ALL,lineterminator="\r\n")
    writer.writerows(a+b[1:])
    return b'\xef\xbb\xbf'+out.getvalue().encode()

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
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic combine fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialogs.append(d.message),d.dismiss()));p.on("download",lambda d:downloads.append(d.suggested_filename))
    p.add_init_script(r"""(()=>{const Real=window.Worker;window.combineWorkers={created:0,terminated:0};
       window.Worker=class extends Real{constructor(...a){super(...a);this.combine=String(a[0]).includes('/combine-');if(this.combine)combineWorkers.created++;}terminate(){if(this.combine){this.combine=false;combineWorkers.terminated++;}return super.terminate();}};
       const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);window.combineBlobs=new Set();
       URL.createObjectURL=v=>{const u=create(v);if(v instanceof Blob&&/^text\/(?:csv|tab-separated-values)/.test(v.type))combineBlobs.add(u);return u;};
       URL.revokeObjectURL=u=>{combineBlobs.delete(u);return revoke(u);};})();""")
    p.goto(origin,wait_until="domcontentloaded")
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&tableCombineAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Combine tables on device",exact=True);field=p.locator("#message");picker=p.locator("#attachments")
    send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#table-combine-recipient-description")
    download_button=d.get_by_role("button",name="Download combined table",exact=True)
    status=d.get_by_role("status")
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".table-combine-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>combineWorkers.created===combineWorkers.terminated&&combineBlobs.size===0",timeout=10000)
    def begin(message,desc):
        field.fill(message);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","table-combine-recipient-description");tap(send)
        expect(d).to_be_visible();assert field.input_value()==message;fits()
    def run():
        tap(d.get_by_role("button",name="Combine",exact=True));expect(d.get_by_text("Verified combined copy",exact=True)).to_be_visible(timeout=20000);expect(download_button).to_be_enabled();fits()
    def verify(left,right,ext="csv"):
        raw=expected(left,right,ext)
        assert hashlib.sha256(left).hexdigest() in d.inner_text()
        assert hashlib.sha256(right).hexdigest() in d.inner_text()
        assert hashlib.sha256(raw).hexdigest() in d.inner_text()
        with p.expect_download(timeout=20000) as event:tap(download_button)
        dl=event.value;assert dl.suggested_filename=="combined-tables."+ext,dl.suggested_filename
        actual=Path(dl.path()).read_bytes();assert actual==raw,(actual,raw)
        assert rows(actual,ext)==rows(left,ext)+rows(right,ext)[1:]
        expect(status).to_contain_text("Both originals and your chat draft are unchanged.")
        assert d.locator("img").count()==0
    def exact_draft(left,right):
        hashes=p.evaluate("""async()=>Promise.all(selectedFiles.map(async f=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await f.arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('')))""")
        assert hashes==[hashlib.sha256(left).hexdigest(),hashlib.sha256(right).hexdigest()]
    def clear():
        p.evaluate("()=>clearAttachments()");field.fill("")
    # Attach both together using the actual local composer chooser. The draft
    # is retained byte-for-byte throughout preview, swap and actual export.
    picker.set_input_files([file("first.csv",A),file("second.csv",B)])
    exact_draft(A,B);begin(" \n"+EN+" \n",DEVICE);run();verify(A,B);exact_draft(A,B)
    tap(d.get_by_role("button",name="Swap source order",exact=True))
    expect(d.get_by_text("Verified combined copy",exact=True)).to_be_hidden()
    run();verify(B,A);exact_draft(A,B);close();clear()
    # Exact no-source intent opens selection, rather than sending to provider.
    begin(TA,MISSING)
    d.get_by_label("Choose Source 1 file",exact=True).set_input_files(file("one.tsv",T1))
    d.get_by_label("Choose Source 2 file",exact=True).set_input_files(file("two.tsv",T2))
    run();verify(T1,T2,"tsv");close()
    assert p.evaluate("()=>selectedFiles.length")==0;clear()
    # Single attached source + second explicit local picker; header-only supported.
    picker.set_input_files(file("empty.csv",b"h\n"));begin(EN,MISSING)
    d.get_by_label("Choose Source 2 file",exact=True).set_input_files(file("values.csv",b"h\n123"))
    run();verify(b"h\n",b"h\n123");close();clear()
    begin(EN,MISSING)
    d.get_by_label("Choose Source 1 file",exact=True).set_input_files(file("bad.csv",b"h\n=1+1"))
    d.get_by_label("Choose Source 2 file",exact=True).set_input_files(file("good.csv",b"h\n1"))
    tap(d.get_by_role("button",name="Combine",exact=True));expect(status).to_contain_text("Formula-like text is not supported")
    expect(d.get_by_text("Verified combined copy",exact=True)).to_be_hidden();expect(download_button).to_be_hidden();close();clear()
    # A File synthesized from Space is not a recognized local composer source,
    # even with the same name/type and explicit combine intent.
    p.evaluate("""()=>{selectedFiles=[new File(['h\\n1'],'saved.csv',{type:'text/csv'}),new File(['h\\n2'],'saved2.csv',{type:'text/csv'})];renderAttachments();syncSendButton();}""")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send)
    expect(p.locator("#turn-status")).to_contain_text("No file sent");expect(d).to_have_count(0);clear()
    field.fill("What does combining two CSV files mean?");expect(hint).to_be_hidden()
    if not ready:expect(send).to_be_disabled()
    if w==1363:
        # A same-length source mutation during re-read must not publish an
        # already-reviewed copy. No altered bytes are sent over HTTP.
        clear();begin(EN,MISSING)
        d.get_by_label("Choose Source 1 file",exact=True).set_input_files(file("first.csv",A))
        d.get_by_label("Choose Source 2 file",exact=True).set_input_files(file("second.csv",B))
        run();before=len(downloads)
        p.evaluate("""()=>{window.realCombineRead=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='first.csv')return realCombineRead.call(this,new Blob([new Uint8Array(f.size)]));return realCombineRead.call(this,f);};}""")
        tap(download_button);expect(status).to_contain_text("A selected source changed.")
        expect(d.get_by_text("Verified combined copy",exact=True)).to_be_hidden();assert len(downloads)==before
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=realCombineRead;delete window.realCombineRead;}")
        run();verify(A,B);close();clear()
    # Actual session request held on final export; scope retirement closes the
    # dialog, and a late response is never turned into a download.
    clear();begin(EN,MISSING)
    d.get_by_label("Choose Source 1 file",exact=True).set_input_files(file("first.csv",A))
    d.get_by_label("Choose Source 2 file",exact=True).set_input_files(file("second.csv",B))
    run();before=len(downloads);delay[0]=True;tap(download_button)
    p.wait_for_function("()=>document.querySelector('.table-combine-dialog [role=status]').textContent.includes('Rechecking')")
    # Pump the actual route callback, bounded by the tool's source deadline.
    from time import monotonic
    until=monotonic()+8
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    close(lambda:p.evaluate("()=>switchThread('__temp__')"))
    try:held.pop().continue_()
    except Exception:pass
    p.wait_for_timeout(300);assert len(downloads)==before
    assert p.evaluate("()=>!tableCombineAllowed()")
    if w==1363:
        # A different genuine synthetic signed-in account replaces cookies,
        # while the existing dialog still holds the former account snapshot.
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableCombineAllowed()")
        clear();begin(EN,MISSING)
        d.get_by_label("Choose Source 1 file",exact=True).set_input_files(file("first.csv",A))
        d.get_by_label("Choose Source 2 file",exact=True).set_input_files(file("second.csv",B))
        run();before=len(downloads)
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Unrelated synthetic account","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies())
            tap(download_button)
            expect(p.locator(".table-combine-dialog")).to_have_count(0,timeout=20000)
            assert len(downloads)==before
        finally:other.close()
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>combineWorkers.created===combineWorkers.terminated&&combineBlobs.size===0")
    c.close();print(f"PASS {engine} {'model-ready' if ready else 'keyless'} {w}: exact CSV/TSV bytes, recipient, swap, original draft, header-only, formula/Space denial, delayed session retirement; zero upload/provider/external.",flush=True)

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        widths={int(x) for x in os.getenv("COMBINE_TEST_WIDTHS","1363,390,320").split(",")}
        for engine in os.getenv("COMBINE_TEST_ENGINE","chromium,webkit").split(","):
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
