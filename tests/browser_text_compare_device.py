"""Actual private text comparison, literal exports, pair authority, scope and offline."""
import base64
import hashlib
import json
import os
import re
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright,expect
from tests.browser_local_command_preflight import not_local, prepare_local
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.text_compare_device import URL
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter

OLD='one\r\nதமிழ்\r\n\r\nA \r\n<img src=x onerror=alert(1)>\r\n\u202eunsafe\u00a0\u2028literal\r\n'.encode('utf-8')
NEW='\ufeffone\nதமிழ்\n\nA\nextra\n<img src=x onerror=alert(1)>\n\u202eunsafe\u00a0\u2028literal'.encode('utf-8')
COMMAND_EN="Compare these two text files"
COMMAND_TA="இந்த இரண்டு கோப்புகளை ஒப்பிடு"

class RecordedQuiet(Quiet):
    def do_GET(self):
        if self.path==URL:self.server.asset_requests.append(self.path)
        return super().do_GET()

def file(name,raw):return {"name":name,"mimeType":"text/plain","buffer":raw}

def assert_report(raw,left=OLD,right=NEW,counts=None):
    r=json.loads(raw)
    assert r["format"]=="chattpg-text-comparison-v1"
    if counts is not None:assert r["counts"]==counts,r["counts"]
    for name,data,side in (("original",left,"oldLine"),("revised",right,"newLine")):
        m=r[name];assert m["size"]==len(data) and m["sha256"]==hashlib.sha256(data).hexdigest(),m
        s=data.decode("utf-8-sig").replace("\r\n","\n")
        lines=s.split("\n") if s else []
        if s.endswith("\n"):lines.pop()
        assert [row["text"] for row in r["rows"] if row[side] is not None]==lines
        assert [row[side] for row in r["rows"] if row[side] is not None]==list(range(1,len(lines)+1))
        assert m["lineCount"]==len(lines)
        assert m["bom"]==data.startswith(b'\xef\xbb\xbf') and m["finalNewline"]==data.endswith(b'\n')
    assert r["byteIdentical"]==(left==right)
    return r

def exercise(browser,origin,w,h,touch,local,srv,engine):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];dialogs=[];requests=[];hold=[];delay=[False]
    def guard(route):
        u=route.request.url
        if route.request.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):return route.continue_()
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(u.endswith(x) for x in ("/api/chat","/api/attachments","/api/provider","/api/transcribe","/api/tts","/api/image","/api/current-clock","/api/math-solve")):
            sent.append(u);return route.abort()
        if route.request.method=="POST" and u.endswith("/api/workspace"):
            payload=route.request.post_data_json
            if payload.get("action")=="text-compare-sources":
                assert set(payload)=={"action","sources","includeBytes"}
                assert all(set(s)=={"id","source","name"} for s in payload["sources"])
                requests.append(payload)
                if delay[0] and not payload["includeBytes"]:
                    delay[0]=False;hold.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    if not local:
        assert c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Compare fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)}).ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialogs.append(d.message),d.dismiss()))
    p.add_init_script("""(()=>{const Real=window.Worker;window.compareWorkers={created:0,terminated:0};window.Worker=class extends Real{constructor(...a){super(...a);this.compare=String(a[0]).includes('/text-compare-device/');if(this.compare)compareWorkers.created++;}terminate(){if(this.compare){this.compare=false;compareWorkers.terminated++;}return super.terminate();}};})();""")
    p.goto(origin,wait_until="domcontentloaded")
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&textCompareAllowed()")
    assert p.evaluate("()=>chatReady") is local
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Compare files on device",exact=True);field=p.locator("#message")
    send=p.get_by_role("button",name="Send message",exact=True)
    def api(action,**kw):
        r=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":action,**kw});assert r.ok,r.text();return r.json()
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".text-compare-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>compareWorkers.created===compareWorkers.terminated",timeout=10000)
    def open_tool():
        tap(p.get_by_role("button",name="Add files and more",exact=True));tap(p.locator("#text-compare-file-tool"));expect(d).to_be_visible();fits()
    def choose_pair(left=OLD,right=NEW):
        d.get_by_label("Choose Original file",exact=True).set_input_files(file("draft.txt",left))
        d.get_by_label("Choose Revised file",exact=True).set_input_files(file("draft.md",right))
    def run():
        tap(d.get_by_role("button",name="Compare",exact=True));expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_visible(timeout=20000);fits()
    def download(ext):
        with p.expect_download(timeout=20000) as event:tap(d.get_by_role("button",name="Download comparison "+ext.upper(),exact=True))
        dl=event.value;assert dl.suggested_filename=="text-comparison."+ext,dl.suggested_filename
        return Path(dl.path()).read_bytes()
    def verify(left=OLD,right=NEW,counts=None):
        raw=download("json");r=assert_report(raw,left,right,counts)
        txt=download("txt").decode("utf-8")
        assert "not an executable patch" in txt and "Original:" in txt and "Revised:" in txt
        assert all(hashlib.sha256(v).hexdigest() in txt for v in (left,right))
        if b"unsafe" in left:assert "\\u202eunsafe\\u00a0\\u2028literal" in raw.decode("utf-8") and "\\u202eunsafe\\u00a0\\u2028literal" in txt
        return r
    counts={"equal":5,"removed":1,"added":2}
    assert not p.evaluate("()=>textCompareIntent('Compare these files and summarize their meaning')")
    assert not p.evaluate("()=>textCompareIntent('Compare these two files\\nSend them')")
    assert p.evaluate(f"()=>textCompareIntent({json.dumps(COMMAND_TA)})")
    open_tool();choose_pair();run()
    assert d.get_by_text("5 unchanged · 1 removed · 2 added. File bytes differ.",exact=True).count()==1
    assert d.locator(".text-compare-rows img").count()==0 and not dialogs
    assert d.locator(".text-compare-rows pre").filter(has_text="\\u202eunsafe\\u00a0\\u2028literal").count()==2
    r=verify(counts=counts);assert r["original"]["lineEnding"]=="CRLF" and r["revised"]["lineEnding"]=="LF"
    assert not r["original"]["bom"] and r["revised"]["bom"] and r["original"]["finalNewline"] and not r["revised"]["finalNewline"]
    tap(d.get_by_role("button",name="Swap Original and Revised"));expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_hidden()
    run();verify(NEW,OLD,{"equal":5,"removed":2,"added":1});close()
    assert not requests
    # Exactly selected local pair triggers reviewed dialog before any model/upload
    # even on keyless signed-in account; downloads leave composer untouched.
    not_local(p,field,send,"\n"+COMMAND_EN+"\n","compare-recipient-description")
    p.locator("#attachments").set_input_files([file("first.txt",OLD),file("second.md",NEW)])
    wrapped=prepare_local(p,field,send,COMMAND_TA if touch else COMMAND_EN,"compare-recipient-description",overlong_refusal=True);tap(send);expect(d).to_be_visible()
    run();verify(counts=counts);close()
    assert field.input_value()==wrapped
    assert p.evaluate("()=>selectedFiles.map(f=>f.name)")==["first.txt","second.md"]
    p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    open_tool();choose_pair(b'',b'\n');run();assert_report(download("json"),b'',b'\n',{"equal":0,"removed":0,"added":1});close()
    open_tool();choose_pair(b'x\r\ny\nz',b'x');tap(d.get_by_role("button",name="Compare",exact=True))
    expect(d.get_by_role("status")).to_have_text("Bare CR or mixed line endings are unsupported. No file sent.")
    assert d.get_by_role("button",name="Download comparison JSON").is_hidden();close()
    if w==1363:
        # All 3000 operation rows exported, only maximum 100 review rows mounted.
        a='\n'.join("old"+str(i) for i in range(1500)).encode();b='\n'.join("new"+str(i) for i in range(1500)).encode()
        open_tool();choose_pair(a,b);run()
        expect(d.get_by_text("Page 1 of 30 · 3000 rows",exact=True)).to_be_visible()
        assert d.locator(".text-compare-row").count()==100
        tap(d.get_by_role("button",name="Next page"));expect(d.get_by_text("Page 2 of 30 · 3000 rows",exact=True)).to_be_visible()
        assert_report(download("json"),a,b,{"equal":0,"removed":1500,"added":1500});close()
    # Saved sources in real Space UI; two distinct same-name references or
    # one local+saved, metadata-only revalidation before every output.
    a=api("upload",name="original.txt",data=base64.b64encode(OLD).decode())["id"]
    b=api("create",name="revised.md",text=NEW.decode())["id"]
    if not p.locator("#sidebar-space-btn").is_visible():tap(p.locator("#sidebar-toggle"))
    expect(p.locator("#sidebar-space-btn")).to_be_visible()
    tap(p.locator("#sidebar-space-btn"));expect(p.locator("#space-view")).to_be_visible()
    tap(p.locator("#space-view").get_by_role("button",name="All",exact=True))
    def saved_tool():
        tap(p.get_by_role("button",name="More options for original.txt",exact=True))
        tap(p.get_by_role("dialog",name="original.txt",exact=True).get_by_role("button",name="Compare files on device",exact=True));expect(d).to_be_visible()
    saved_tool();tap(d.get_by_role("button",name="Choose a saved Space file",exact=True))
    choice=d.get_by_label("Choose saved Revised file",exact=True)
    expect(choice).to_be_visible()
    index=next(i for i,v in enumerate(choice.locator("option").all_text_contents()) if "revised.md" in v)
    choice.select_option(index=index);run();verify(counts=counts)
    assert [v["includeBytes"] for v in requests[-4:]]==[True,False,False,False]
    assert all([s["id"] for s in v["sources"]]==[a,b] for v in requests[-4:]);close()
    saved_tool();d.get_by_label("Choose Revised file",exact=True).set_input_files(file("local.md",NEW));run();verify(counts=counts)
    assert all([s["id"] for s in v["sources"]]==[a] for v in requests[-4:])
    if w==1363:
        # Hold exact saved-source digest check, then replace the local picker
        # while its UI is disabled. The completed old response cannot export.
        downloads=[];p.on("download",lambda dl:downloads.append(dl.suggested_filename));delay[0]=True
        with p.expect_request(lambda req:req.method=="POST" and req.url.endswith("/api/workspace") and req.post_data_json.get("action")=="text-compare-sources"):
            tap(d.get_by_role("button",name="Download comparison JSON",exact=True))
        assert len(hold)==1
        p.evaluate("""()=>{const input=document.querySelector('.text-compare-dialog input[type=file]');const t=new DataTransfer();t.items.add(new File(['replacement'],'changed.md'));input.files=t.files;}""")
        hold.pop().continue_()
        expect(d.get_by_role("status")).to_have_text("The source selection or workspace changed. Compare again. No report downloaded.")
        assert not downloads and d.get_by_role("button",name="Download comparison JSON").is_hidden()
        close()
        saved_tool();tap(d.get_by_role("button",name="Choose a saved Space file",exact=True))
        choice=d.get_by_label("Choose saved Revised file",exact=True);expect(choice).to_be_visible()
        index=next(i for i,v in enumerate(choice.locator("option").all_text_contents()) if "revised.md" in v)
        choice.select_option(index=index);run()
        token=api("draft-open",id=b,source="generated")["token"]
        changed=NEW.decode().replace("one","two",1)
        assert len(changed.encode())==len(NEW) and changed.encode()!=NEW
        api("draft-save",id=b,source="generated",expectedToken=token,text=changed)
        tap(d.get_by_role("button",name="Download comparison JSON",exact=True))
        expect(d.get_by_role("status")).to_have_text("A saved original changed. Compare again. No report downloaded.")
        assert not downloads;close()
        saved_tool();d.get_by_label("Choose Revised file",exact=True).set_input_files(file("local.md",NEW));run()
        assert api("rename",id=a,source="generated",name="changed-original.txt")=={}
        tap(d.get_by_role("button",name="Download comparison JSON",exact=True))
        expect(d.get_by_role("status")).to_have_text("One selected saved text file is unavailable or its original chat is locked. No report downloaded.")
        assert not downloads;close()
    else:close()
    assert len(api("list")["files"])==2
    tap(p.locator("#space-view").get_by_role("button",name="Back to chat",exact=True))
    # A pending local comparison cannot follow the user into Temporary chat.
    open_tool();choose_pair()
    close(lambda:p.evaluate("async()=>{document.querySelector('.text-compare-dialog .ws-primary').click();await switchThread('__temp__');}"))
    assert p.evaluate("()=>activeThreadId")== "__temp__"
    assert not p.evaluate("()=>textCompareAllowed()")
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>compareWorkers.created===compareWorkers.terminated&&compareWorkers.created>0")
    print(f"PASS {engine} {w} {'local' if local else 'signed-in'}: exact EN/Tamil text comparison, full literal TXT/JSON, ordered sources, saved pair/digest and scope, zero upload/provider/external.",flush=True)
    c.close()

def warm_offline(browser,origin,srv):
    c=browser.new_context(viewport={"width":390,"height":844},accept_downloads=True);p=c.new_page();p.goto(origin)
    p.wait_for_function("()=>workspaceStatusResolved&&chatReady&&textCompareAllowed()")
    def review():
        p.get_by_role("button",name="Add files and more",exact=True).click();p.locator("#text-compare-file-tool").click()
        d=p.get_by_role("dialog",name="Compare files on device",exact=True)
        d.get_by_label("Choose Original file",exact=True).set_input_files(file("offline.txt",OLD))
        d.get_by_label("Choose Revised file",exact=True).set_input_files(file("offline.md",NEW))
        d.get_by_role("button",name="Compare",exact=True).click();expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_visible(timeout=20000)
        return d
    d=review();d.get_by_role("button",name="Cancel",exact=True).click();expect(p.locator(".text-compare-dialog")).to_have_count(0,timeout=10000)
    n=srv.asset_requests.count(URL);assert n>0;c.set_offline(True);d=review()
    with p.expect_download() as event:d.get_by_role("button",name="Download comparison JSON",exact=True).click()
    assert_report(Path(event.value.path()).read_bytes(),counts={"equal":5,"removed":1,"added":2})
    assert srv.asset_requests.count(URL)==n
    c.close();print("PASS Chromium warm-cache private local comparison offline; exact export and no new worker request.",flush=True)

def ordinary_model(browser,origin):
    c=browser.new_context(viewport={"width":1363,"height":936},accept_downloads=True)
    outside=[];writes=[]
    def guard(route):
        u=route.request.url
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(u.endswith(x) for x in ("/api/chat","/api/attachments")):writes.append(u.removeprefix(origin))
        return route.continue_()
    c.route("**/*",guard)
    p=c.new_page();p.goto(origin);p.wait_for_function("()=>workspaceStatusResolved&&chatReady&&!input.disabled")
    p.evaluate("async()=>await switchThread('__draft__')")
    p.locator("#attachments").set_input_files([file("ordinary.txt",b"old"),file("ordinary.md",b"new")])
    p.locator("#message").fill("Explain what changed in meaning between these files.")
    p.get_by_role("button",name="Send message",exact=True).click()
    p.wait_for_function("()=>visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('Mock reply'))")
    assert writes==["/api/attachments","/api/attachments","/api/chat"] and not outside,writes
    assert not p.locator(".text-compare-dialog").count()
    thread=p.evaluate("()=>activeThreadId")
    if not p.locator("#sidebar-space-btn").is_visible():p.locator("#sidebar-toggle").click()
    expect(p.locator("#sidebar-space-btn")).to_be_visible()
    p.locator("#sidebar-space-btn").click();expect(p.locator("#space-view")).to_be_visible()
    p.locator("#space-view").get_by_role("button",name="All",exact=True).click()
    p.get_by_role("button",name="More options for ordinary.txt",exact=True).click()
    p.get_by_role("dialog",name="ordinary.txt",exact=True).get_by_role("button",name="Compare files on device",exact=True).click()
    d=p.get_by_role("dialog",name="Compare files on device",exact=True)
    d.get_by_role("button",name="Choose a saved Space file",exact=True).click()
    choice=d.get_by_label("Choose saved Revised file",exact=True);expect(choice).to_be_visible()
    ix=next(i for i,v in enumerate(choice.locator("option").all_text_contents()) if "ordinary.md" in v)
    choice.select_option(index=ix)
    d.get_by_role("button",name="Compare",exact=True).click();expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_visible()
    assert c.request.post(origin+"/api/conversations",headers={"Origin":origin},data={"action":"lock","id":thread,"locked":True}).ok
    downloads=[];p.on("download",lambda d:downloads.append(d.suggested_filename))
    d.get_by_role("button",name="Download comparison JSON",exact=True).click()
    expect(d.get_by_role("status")).to_have_text("One selected saved text file is unavailable or its original chat is locked. No report downloaded.")
    assert not downloads
    d.get_by_role("button",name="Cancel",exact=True).click();expect(p.locator(".text-compare-dialog")).to_have_count(0)
    p.locator("#space-view").get_by_role("button",name="Back to chat",exact=True).click()
    p.evaluate("async()=>await switchThread('__draft__')")
    p.locator("#attachments").set_input_files([file("one.txt",b"only one")])
    p.locator("#message").fill(COMMAND_EN)
    p.get_by_role("button",name="Send message",exact=True).click()
    expect(p.get_by_text("Choose exactly two UTF-8 TXT or MD files up to 512 KiB each in an ordinary General chat, then compare on device. No file sent; your draft is retained.",exact=True)).to_be_visible()
    assert writes==["/api/attachments","/api/attachments","/api/chat"] and p.evaluate("()=>selectedFiles.length")==1
    for files in ([file("a.txt",b"a"),file("b.csv",b"x,y")],[file("a.txt",b"a"),file("b.md",b"b"),file("c.txt",b"c")]):
        p.evaluate("()=>clearAttachments()")
        p.locator("#attachments").set_input_files(files);p.locator("#message").fill(COMMAND_EN)
        p.get_by_role("button",name="Send message",exact=True).click()
        assert p.evaluate("()=>selectedFiles.length")==len(files) and not p.locator(".text-compare-dialog").count()
        assert writes==["/api/attachments","/api/attachments","/api/chat"]
    c.close();print("PASS Chromium model-ready ordinary semantic Q&A unchanged; actual locked saved pair denies export; exact unsupported count refuses before upload.",flush=True)

def replacement_owner(browser,origin):
    c=browser.new_context(viewport={"width":390,"height":844},accept_downloads=True)
    assert c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Original comparison owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)}).ok
    p=c.new_page();downloads=[];p.on("download",lambda d:downloads.append(d.suggested_filename))
    p.goto(origin);p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&textCompareAllowed()")
    key=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":"upload","name":"private.txt","data":base64.b64encode(OLD).decode()})
    assert key.ok,key.text()
    if not p.locator("#sidebar-space-btn").is_visible():p.locator("#sidebar-toggle").click()
    expect(p.locator("#sidebar-space-btn")).to_be_visible()
    p.locator("#sidebar-space-btn").click();expect(p.locator("#space-view")).to_be_visible()
    p.locator("#space-view").get_by_role("button",name="All",exact=True).click()
    p.get_by_role("button",name="More options for private.txt",exact=True).click()
    p.get_by_role("dialog",name="private.txt",exact=True).get_by_role("button",name="Compare files on device",exact=True).click()
    d=p.get_by_role("dialog",name="Compare files on device",exact=True)
    d.get_by_label("Choose Revised file",exact=True).set_input_files(file("local.md",NEW))
    d.get_by_role("button",name="Compare",exact=True).click();expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_visible()
    # Real replacement cookie in this same browser context; stale document
    # must not return an old reviewed report from a new owner's session.
    replaced=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert replaced.ok,replaced.text()
    d.get_by_role("button",name="Download comparison JSON",exact=True).click()
    expect(p.locator("#workspace-session-recovery")).to_be_visible(timeout=10000)
    expect(p.locator(".text-compare-dialog")).to_have_count(0,timeout=10000)
    assert not downloads
    c.close();print("PASS Chromium real replacement-cookie retires reviewed saved comparison; old owner's report not exported.",flush=True)

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp);engines=os.getenv("COMPARE_TEST_ENGINE","chromium,webkit").split(",")
        widths={int(x) for x in os.getenv("COMPARE_TEST_WIDTHS","1363,390,320").split(",")}
        for engine in engines:
            kwargs={"headless":True}
            if engine=="chromium" and os.getenv("OXYGEN_TEST_CHROMIUM"):kwargs["executable_path"]=os.environ["OXYGEN_TEST_CHROMIUM"]
            browser=getattr(pw,engine).launch(**kwargs)
            try:
                for local in (False,True) if engine=="chromium" else (False,):
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(RecordedQuiet,chat=Chat(root/"local.sqlite3",MockAdapter()) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.asset_requests=[]
                    if not local:srv.accounts=Accounts(root/(engine+"-accounts"),lambda path:Chat(path,Adapter(False)));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(1363,936,False),(390,844,True),(320,640,True)] if not local else [(1363,936,False)]):
                            if w in widths:exercise(browser,origin,w,h,touch,local,srv,engine)
                        if local and 1363 in widths:warm_offline(browser,origin,srv);ordinary_model(browser,origin)
                        if not local and engine=="chromium" and 1363 in widths:replacement_owner(browser,origin)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()

if __name__=="__main__":main()
