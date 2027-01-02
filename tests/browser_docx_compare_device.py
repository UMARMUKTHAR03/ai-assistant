"""Actual private Word comparison, current owner scope and exact downloads."""
import base64
import hashlib
import json
import os
import re
import secrets
from contextlib import closing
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
from backend.docx_device import URL as WORD_URL
from backend.text_compare_device import URL as LCS_URL
from backend.files_gen import build_docx_from_text
from backend import storage
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_docx_compare_device import fixture,records,MIME
from tests.test_docx_device import fixture as word_fixture,variants

OLD=fixture();NEW=fixture(True,True);STYLED=fixture(False,True)
HIDDEN=dict(variants(word_fixture()))["hidden run"]
EN="Compare these two Word documents"
TA="இந்த இரண்டு Word கோப்புகளை ஒப்பிடு"
COUNTS={"equal":9,"removed":2,"added":2}

def file(name,raw):return {"name":name,"mimeType":MIME if name.endswith(".docx") else "text/plain","buffer":raw}

class RecordedQuiet(Quiet):
    def do_GET(self):
        if self.path in (WORD_URL,LCS_URL):self.server.asset_requests.append(self.path)
        return super().do_GET()


def assert_report(raw,left=OLD,right=NEW,ar=None,br=None,counts=COUNTS):
    r=json.loads(raw)
    assert r["format"]=="chattpg-docx-stored-comparison-v1",r
    ar=records() if ar is None else ar;br=records(True) if br is None else br
    for data,expected,side,key in ((left,ar,"oldRecord","original"),(right,br,"newRecord","revised")):
        m=r[key];assert m["size"]==len(data) and m["sha256"]==hashlib.sha256(data).hexdigest(),m
        assert [row["record"] for row in r["rows"] if row[side] is not None]==expected
        assert [row[side] for row in r["rows"] if row[side] is not None]==list(range(1,len(expected)+1))
        stream=('\n'.join(json.dumps(v,ensure_ascii=False,separators=(",",":")) for v in expected)+'\n').encode()
        assert m["recordCount"]==len(expected) and m["canonicalBytes"]==len(stream)
        assert m["canonicalSha256"]==hashlib.sha256(stream).hexdigest()
        assert m["paragraphs"]==7 and m["tables"]==1 and m["cells"]==2
    assert r["counts"]==counts and r["storedEqual"]==(ar==br) and r["sourceDigestMatch"]==(left==right)
    assert "visual layout" in r["scope"] and "\\u202eunsafe\\u00a0" in raw.decode("utf-8")
    return r


def exercise(browser,origin,w,h,touch,local,engine,srv):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];dialogs=[];requests=[];hold=[];delay=[False]
    def guard(route):
        u=route.request.url
        if route.request.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):return route.continue_()
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(u.endswith(x) for x in ("/api/chat","/api/attachments","/api/provider","/api/transcribe","/api/tts","/api/image","/api/current-clock","/api/math-solve")):
            sent.append(u);return route.abort()
        if route.request.method=="POST" and u.endswith("/api/workspace"):
            v=route.request.post_data_json
            if v.get("action") in {"upload","create","edit-copy-save","draft-save","delete","project-file-upload"}:
                sent.append(v["action"]);return route.abort()
            if v.get("action")=="docx-compare-sources":
                assert set(v)=={"action","sources","includeBytes"} and all(set(s)=={"id","name","source"} for s in v["sources"])
                requests.append(v)
                if delay[0] and not v["includeBytes"]:delay[0]=False;hold.append(route);return
            if v.get("action") in {"docx-device-source","text-compare-sources"}:
                sent.append(v["action"]);return route.abort()
        return route.continue_()
    c.route("**/*",guard)
    if not local:
        assert c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Word compare fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)}).ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialogs.append(d.message),d.dismiss()))
    p.add_init_script("""(()=>{const Real=window.Worker;window.wordCompareWorkers={created:0,terminated:0,peak:0};const m=wordCompareWorkers;window.Worker=class extends Real{constructor(...a){super(...a);this.compare=/\\/(?:docx-device|text-compare-device)\\//.test(String(a[0]));if(this.compare){m.created++;m.peak=Math.max(m.peak,m.created-m.terminated);}}terminate(){if(this.compare){this.compare=false;m.terminated++;}return super.terminate();}};})();""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&textCompareAllowed()")
    assert p.evaluate("()=>chatReady") is local
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Compare files on device",exact=True);field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True)
    def api(action,**kw):
        r=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":action,**kw});assert r.ok,r.text();return r.json()
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".text-compare-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>wordCompareWorkers.created===wordCompareWorkers.terminated",timeout=10000)
    def open_tool():
        tap(p.get_by_role("button",name="Add files and more",exact=True));tap(p.locator("#text-compare-file-tool"));expect(d).to_be_visible();fits()
    def choose(left=OLD,right=NEW,ln="first.docx",rn="second.docx"):
        d.get_by_label("Choose Original file",exact=True).set_input_files(file(ln,left))
        d.get_by_label("Choose Revised file",exact=True).set_input_files(file(rn,right))
    def run():
        tap(d.get_by_role("button",name="Compare",exact=True));expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_visible(timeout=45000);fits()
    def download(ext):
        with p.expect_download(timeout=20000) as event:tap(d.get_by_role("button",name="Download comparison "+ext.upper(),exact=True))
        dl=event.value;assert dl.suggested_filename=="word-comparison."+ext,dl.suggested_filename
        return Path(dl.path()).read_bytes()
    def verify(left=OLD,right=NEW,ar=None,br=None,counts=COUNTS):
        r=assert_report(download("json"),left,right,ar,br,counts)
        txt=download("txt").decode("utf-8")
        assert "not a visual redline" in txt and "Body paragraph:" in txt and "Cell start: row 1, column 2" in txt
        assert all(hashlib.sha256(x).hexdigest() in txt for x in (left,right))
        assert "\\u202eunsafe\\u00a0" in txt
        return r
    assert p.evaluate(f"()=>textCompareIntent({json.dumps(TA)})")
    assert not p.evaluate("()=>textCompareIntent('Summarize and compare the meaning of the Word documents')")
    open_tool();choose();run();verify()
    expect(d.get_by_text("9 unchanged records · 2 removed · 2 added. Source digests differ.",exact=True)).to_be_visible()
    assert not d.locator(".text-compare-rows img").count() and not dialogs
    expect(d.locator(".text-compare-rows pre").filter(has_text="\\u202eunsafe\\u00a0").first).to_be_visible()
    tap(d.get_by_role("button",name="Swap Original and Revised"));expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_hidden()
    run();verify(NEW,OLD,records(True),records());close()
    # Exact automatically routed selected pair in ordinary chat, no raw send.
    not_local(p,field,send,"\n"+EN+"\n","compare-recipient-description")
    p.locator("#attachments").set_input_files([file("a.docx",OLD),file("b.docx",NEW)])
    command=TA if w==390 else "Compare these two files" if w==320 else EN
    wrapped=prepare_local(p,field,send,command,"compare-recipient-description",overlong_refusal=True);assert send.get_attribute("aria-describedby")=="compare-recipient-description"
    tap(send);expect(d).to_be_visible();run();verify();close()
    assert field.input_value()==wrapped and p.evaluate("()=>selectedFiles.map(f=>f.name)")==["a.docx","b.docx"]
    p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    # A refused revision must return no partial successful original report.
    open_tool();choose(right=HIDDEN);tap(d.get_by_role("button",name="Compare",exact=True))
    expect(d.get_by_role("status")).to_contain_text("No file sent.",timeout=45000)
    expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_hidden();close()
    open_tool();choose(right=b"plain",rn="mixed.txt");tap(d.get_by_role("button",name="Compare",exact=True))
    expect(d.get_by_role("status")).to_contain_text("Mixed types are unsupported")
    expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_hidden();close()
    if w==1363:
        open_tool();choose(right=STYLED);run();verify(OLD,STYLED,records(),records(),{"equal":11,"removed":0,"added":0})
        expect(d.get_by_text("11 unchanged records · 0 removed · 0 added. No stored-record changes; source digests differ. Formatting and other metadata were not compared.",exact=True)).to_be_visible();close()
        assert not requests
    # Independent engine fixtures must not inherit previously saved sources.
    # Local review/download must not have created any workspace files.
    if local:assert api("list")["files"]==[], "Local comparison fixture is not empty before explicit uploads"
    a=api("upload",name="original.docx",data=base64.b64encode(OLD).decode())["id"]
    b=api("upload",name="revised.docx",data=base64.b64encode(NEW).decode())["id"]
    if not p.locator("#sidebar-space-btn").is_visible():tap(p.locator("#sidebar-toggle"))
    tap(p.locator("#sidebar-space-btn"));expect(p.locator("#space-view")).to_be_visible()
    tap(p.locator("#space-view").get_by_role("button",name="All",exact=True))
    def saved_tool():
        tap(p.get_by_role("button",name="More options for original.docx",exact=True))
        tap(p.get_by_role("dialog",name="original.docx",exact=True).get_by_role("button",name="Compare files on device",exact=True));expect(d).to_be_visible()
    def pair_saved():
        saved_tool();tap(d.get_by_role("button",name="Choose a saved Space file",exact=True));choice=d.get_by_label("Choose saved Revised file",exact=True)
        expect(choice).to_be_visible();ix=next(i for i,v in enumerate(choice.locator("option").all_text_contents()) if "revised.docx" in v);choice.select_option(index=ix)
    pair_saved();run();verify()
    assert [r["includeBytes"] for r in requests[-4:]]==[True,False,False,False]
    assert all([x["id"] for x in r["sources"]]==[a,b] for r in requests[-4:]);close()
    saved_tool();d.get_by_label("Choose Revised file",exact=True).set_input_files(file("local.docx",NEW));run();verify()
    assert all([x["id"] for x in r["sources"]]==[a] for r in requests[-4:])
    if w==1363:
        downloads=[];p.on("download",lambda dl:downloads.append(dl.suggested_filename));delay[0]=True
        with p.expect_request(lambda req:req.method=="POST" and req.url.endswith("/api/workspace") and req.post_data_json.get("action")=="docx-compare-sources"):
            tap(d.get_by_role("button",name="Download comparison JSON",exact=True))
        assert len(hold)==1
        p.evaluate("""()=>{const picker=document.querySelector('.text-compare-dialog input[type=file]');const dt=new DataTransfer();dt.items.add(new File(['replacement'],'changed.docx'));picker.files=dt.files;}""")
        hold.pop().continue_();expect(d.get_by_role("status")).to_have_text("The source selection or workspace changed. Compare again. No report downloaded.")
        assert not downloads;close()
        if not local:
            # Same-name/size/package digest change in only the second saved
            # source, under isolated synthetic fixture DB, cannot export.
            pair_saved();run()
            assert len(srv.accounts.workspaces)==1
            workspace=next(iter(srv.accounts.workspaces.values()))
            changed=bytearray(NEW);changed[10]^=1;changed=bytes(changed)
            assert len(changed)==len(NEW) and changed!=NEW
            with workspace.state.lock,closing(storage.connect(workspace.database)) as db,db:
                assert db.execute("SELECT data FROM generated_files WHERE id=?",(b,)).fetchone()[0]==NEW
                db.execute("UPDATE generated_files SET data=? WHERE id=?",(changed,b))
            meta=api("docx-compare-sources",sources=[{"id":b,"source":"generated","name":"revised.docx"}],includeBytes=False)["sources"][0]
            assert meta["size"]==len(NEW) and meta["sha256"]==hashlib.sha256(changed).hexdigest()
            tap(d.get_by_role("button",name="Download comparison JSON",exact=True))
            expect(d.get_by_role("status")).to_have_text("A saved original changed. Compare again. No report downloaded.");assert not downloads;close()
            with workspace.state.lock,closing(storage.connect(workspace.database)) as db,db:db.execute("UPDATE generated_files SET data=? WHERE id=?",(NEW,b))
        pair_saved();run();api("rename",id=b,source="generated",name="renamed.docx")
        tap(d.get_by_role("button",name="Download comparison JSON",exact=True))
        expect(d.get_by_role("status")).to_have_text("One selected saved DOCX is unavailable or its original chat is locked. No report downloaded.");assert not downloads;close()
        assert len(api("list")["files"])==2
    else:close()
    tap(p.locator("#space-view").get_by_role("button",name="Back to chat",exact=True))
    open_tool();choose()
    close(lambda:p.evaluate("async()=>{document.querySelector('.text-compare-dialog .ws-primary').click();await switchThread('__temp__');}"))
    assert p.evaluate("()=>activeThreadId")== "__temp__" and not p.evaluate("()=>textCompareAllowed()")
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>wordCompareWorkers.created===wordCompareWorkers.terminated&&wordCompareWorkers.created>0&&wordCompareWorkers.peak===1")
    c.close();print(f"PASS {engine} {w} {'local' if local else 'signed-in'}: actual EN/Tamil Word paragraphs+tables comparison, typed TXT/JSON, ordered sources/digest/scope, one worker, zero upload/provider/external.",flush=True)


def warm_offline(browser,origin,srv):
    c=browser.new_context(viewport={"width":390,"height":844},accept_downloads=True);p=c.new_page();p.goto(origin)
    p.wait_for_function("()=>workspaceStatusResolved&&chatReady&&textCompareAllowed()")
    def review():
        p.get_by_role("button",name="Add files and more",exact=True).click();p.locator("#text-compare-file-tool").click()
        d=p.get_by_role("dialog",name="Compare files on device",exact=True)
        d.get_by_label("Choose Original file",exact=True).set_input_files(file("offline-a.docx",OLD))
        d.get_by_label("Choose Revised file",exact=True).set_input_files(file("offline-b.docx",NEW))
        d.get_by_role("button",name="Compare",exact=True).click();expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_visible(timeout=45000)
        return d
    d=review();d.get_by_role("button",name="Cancel",exact=True).click();expect(p.locator(".text-compare-dialog")).to_have_count(0,timeout=10000)
    before=list(srv.asset_requests);assert WORD_URL in before and LCS_URL in before
    c.set_offline(True);d=review()
    with p.expect_download() as event:d.get_by_role("button",name="Download comparison JSON",exact=True).click()
    assert_report(Path(event.value.path()).read_bytes());assert srv.asset_requests==before
    c.close();print("PASS Chromium warm-cache private Word comparison offline, exact real download, zero new worker requests.",flush=True)


def ordinary_model(browser,origin):
    c=browser.new_context(viewport={"width":1363,"height":936},accept_downloads=True)
    outside=[];writes=[]
    def guard(route):
        u=route.request.url
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(u.endswith(x) for x in ("/api/chat","/api/attachments")):writes.append(u.removeprefix(origin))
        return route.continue_()
    c.route("**/*",guard);p=c.new_page();p.goto(origin);p.wait_for_function("()=>workspaceStatusResolved&&chatReady&&!input.disabled")
    p.evaluate("async()=>await switchThread('__draft__')")
    _,_,a=build_docx_from_text("Draft","Original English\n\nதமிழ்")
    _,_,b=build_docx_from_text("Draft","Revised English\n\nதமிழ்")
    p.locator("#attachments").set_input_files([file("ordinary-a.docx",a),file("ordinary-b.docx",b)])
    p.locator("#message").fill("Explain what changed in meaning between these Word documents.")
    p.get_by_role("button",name="Send message",exact=True).click()
    p.wait_for_function("()=>visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('Mock reply'))")
    assert writes==["/api/attachments","/api/attachments","/api/chat"] and not outside,writes
    assert not p.locator(".text-compare-dialog").count()
    thread=p.evaluate("()=>activeThreadId")
    if not p.locator("#sidebar-space-btn").is_visible():p.locator("#sidebar-toggle").click()
    p.locator("#sidebar-space-btn").click();expect(p.locator("#space-view")).to_be_visible()
    p.locator("#space-view").get_by_role("button",name="All",exact=True).click()
    p.get_by_role("button",name="More options for ordinary-a.docx",exact=True).click()
    p.get_by_role("dialog",name="ordinary-a.docx",exact=True).get_by_role("button",name="Compare files on device",exact=True).click()
    d=p.get_by_role("dialog",name="Compare files on device",exact=True)
    d.get_by_role("button",name="Choose a saved Space file",exact=True).click()
    choice=d.get_by_label("Choose saved Revised file",exact=True);expect(choice).to_be_visible()
    ix=next(i for i,v in enumerate(choice.locator("option").all_text_contents()) if "ordinary-b.docx" in v);choice.select_option(index=ix)
    d.get_by_role("button",name="Compare",exact=True).click();expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_visible(timeout=45000)
    assert c.request.post(origin+"/api/conversations",headers={"Origin":origin},data={"action":"lock","id":thread,"locked":True}).ok
    downloads=[];p.on("download",lambda dl:downloads.append(dl.suggested_filename))
    d.get_by_role("button",name="Download comparison JSON",exact=True).click()
    expect(d.get_by_role("status")).to_have_text("One selected saved DOCX is unavailable or its original chat is locked. No report downloaded.")
    assert not downloads
    d.get_by_role("button",name="Cancel",exact=True).click();expect(p.locator(".text-compare-dialog")).to_have_count(0)
    p.locator("#space-view").get_by_role("button",name="Back to chat",exact=True).click();p.evaluate("async()=>await switchThread('__draft__')")
    for files,command in (([file("left.docx",a),file("right.txt",b"literal")],EN),([file("one.docx",a)],EN),([file("left.txt",b"a"),file("right.txt",b"b")],EN),([file("left.docx",a),file("right.docx",b)],"Compare these two text files")):
        p.evaluate("()=>clearAttachments()");p.locator("#attachments").set_input_files(files);p.locator("#message").fill(command)
        p.get_by_role("button",name="Send message",exact=True).click()
        expect(p.get_by_text(re.compile("This text-file command requires TXT/MD" if command=="Compare these two text files" else "Choose exactly two supported DOCX"))).to_be_visible()
        assert p.evaluate("()=>selectedFiles.length")==len(files) and not p.locator(".text-compare-dialog").count()
        assert writes==["/api/attachments","/api/attachments","/api/chat"]
    c.close();print("PASS Chromium ordinary model-ready Word Q&A unchanged; two bound locked saved documents and unsupported exact intent refuse without upload.",flush=True)


def replacement_owner(browser,origin):
    c=browser.new_context(viewport={"width":390,"height":844},accept_downloads=True)
    def signup():return c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Word comparison owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert signup().ok
    p=c.new_page();downloads=[];p.on("download",lambda dl:downloads.append(dl.suggested_filename));p.goto(origin)
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&textCompareAllowed()")
    key=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":"upload","name":"private.docx","data":base64.b64encode(OLD).decode()});assert key.ok,key.text()
    if not p.locator("#sidebar-space-btn").is_visible():p.locator("#sidebar-toggle").click()
    p.locator("#sidebar-space-btn").click();expect(p.locator("#space-view")).to_be_visible()
    p.locator("#space-view").get_by_role("button",name="All",exact=True).click()
    p.get_by_role("button",name="More options for private.docx",exact=True).click()
    p.get_by_role("dialog",name="private.docx",exact=True).get_by_role("button",name="Compare files on device",exact=True).click()
    d=p.get_by_role("dialog",name="Compare files on device",exact=True)
    d.get_by_label("Choose Revised file",exact=True).set_input_files(file("local.docx",NEW))
    d.get_by_role("button",name="Compare",exact=True).click();expect(d.get_by_text("Reviewed comparison",exact=True)).to_be_visible(timeout=45000)
    assert signup().ok;d.get_by_role("button",name="Download comparison JSON",exact=True).click()
    expect(p.locator("#workspace-session-recovery")).to_be_visible(timeout=10000)
    expect(p.locator(".text-compare-dialog")).to_have_count(0,timeout=10000);assert not downloads
    c.close();print("PASS Chromium actual replacement cookie retires old owner Word comparison without export.",flush=True)


def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp);engines=os.getenv("WORD_COMPARE_TEST_ENGINE","chromium,webkit").split(",")
        widths={int(x) for x in os.getenv("WORD_COMPARE_TEST_WIDTHS","1363,390,320").split(",")}
        for engine in engines:
            kwargs={"headless":True}
            if engine=="chromium" and os.getenv("OXYGEN_TEST_CHROMIUM"):kwargs["executable_path"]=os.environ["OXYGEN_TEST_CHROMIUM"]
            browser=getattr(pw,engine).launch(**kwargs)
            try:
                for local in (False,True):
                    # Each browser engine has its own local workspace, just
                    # as the signed-in account store below is engine-scoped.
                    # Keep all same-session saved-source checks within that DB.
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(RecordedQuiet,chat=Chat(root/(engine+"-local.sqlite3"),MockAdapter()) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.asset_requests=[]
                    if not local:srv.accounts=Accounts(root/(engine+"-accounts"),lambda path:Chat(path,Adapter(False)));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(1363,936,False),(390,844,True),(320,640,True)] if not local else [(1363,936,False)]):
                            if w in widths:exercise(browser,origin,w,h,touch,local,engine,srv)
                        if local and engine=="chromium" and 1363 in widths:warm_offline(browser,origin,srv);ordinary_model(browser,origin)
                        if not local and engine=="chromium" and 1363 in widths:replacement_owner(browser,origin)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()

if __name__=="__main__":main()
