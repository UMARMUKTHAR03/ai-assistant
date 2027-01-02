"""Actual private DOCX main-body review, exports, authority and offline journeys."""
import base64
import hashlib
import json
import os
import re
import secrets
import time
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright,expect
from tests.browser_local_command_preflight import not_local, prepare_local, assert_reviewed_space_return
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.docx_device import URL
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_docx_device import fixture,variants,MIME,BLOCKS,COUNTS,TEXT,AFTER

COMMAND_EN="Extract text from this Word document"
COMMAND_TA="இந்த Word கோப்பிலிருந்து உரையை எடு"
RAW=fixture()
HIDDEN=dict(variants(RAW))["hidden run"]


class RecordedQuiet(Quiet):
    def do_GET(self):
        if self.path==URL:self.server.asset_requests.append(self.path)
        return super().do_GET()


def file(name="notes.docx",raw=RAW):return {"name":name,"mimeType":MIME,"buffer":raw}


def assert_report(raw,original=RAW,name="notes.docx"):
    r=json.loads(raw)
    assert r["format"]=="chattpg-docx-main-body-v1",r
    assert r["source"]=={"name":name,"size":len(original),"sha256":hashlib.sha256(original).hexdigest()},r["source"]
    assert r["counts"]==COUNTS and r["blocks"]==BLOCKS,r
    assert "Not visual layout" in r["scope"]
    assert "\\u202eunsafe" in raw.decode("utf-8")
    return r


def exercise(browser,origin,w,h,touch,local,engine):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];dialogs=[];requests=[];hold=[];delay=[None]
    def guard(route):
        u=route.request.url
        if route.request.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):return route.continue_()
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(u.endswith(x) for x in ("/api/chat","/api/attachments","/api/provider","/api/transcribe","/api/tts","/api/image","/api/current-clock","/api/math-solve")):
            sent.append(u);return route.abort()
        if route.request.method=="POST" and u.endswith("/api/workspace"):
            payload=route.request.post_data_json
            if payload.get("action")=="docx-device-source":
                assert set(payload)=={"action","id","source","name","includeBytes"},payload
                requests.append(payload)
                if delay[0]=="saved" and not payload["includeBytes"]:
                    delay[0]=None;hold.append(route);return
        if delay[0]=="session" and route.request.method=="GET" and u.endswith("/api/session"):
            delay[0]=None;hold.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    if not local:
        assert c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Word fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)}).ok
    p=c.new_page();p.on("pageerror",lambda error:errors.append(str(error)));p.on("dialog",lambda x:(dialogs.append(x.message),x.dismiss()))
    p.add_init_script("""(()=>{const Real=window.Worker;window.wordWorkers={created:0,terminated:0};window.Worker=class extends Real{constructor(...a){super(...a);this.word=String(a[0]).includes('/docx-device/');if(this.word)wordWorkers.created++;}terminate(){if(this.word){this.word=false;wordWorkers.terminated++;}return super.terminate();}};})();""")
    p.goto(origin,wait_until="domcontentloaded")
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&docxDeviceAllowed()")
    assert p.evaluate("()=>chatReady") is local
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Read Word on device",exact=True);field=p.locator("#message")
    send=p.get_by_role("button",name="Send message",exact=True)
    def api(action,**kw):
        r=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":action,**kw});assert r.ok,r.text();return r.json()
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".docx-device-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>wordWorkers.created===wordWorkers.terminated",timeout=10000)
    def open_tool():
        tap(p.get_by_role("button",name="Add files and more",exact=True));tap(p.locator("#docx-device-file-tool"));expect(d).to_be_visible();fits()
    def choose(name="notes.docx",raw=RAW):d.get_by_label("Choose DOCX",exact=True).set_input_files(file(name,raw))
    def run():
        started=time.monotonic()
        tap(d.get_by_role("button",name="Extract main-body text",exact=True))
        expect(d.get_by_text("Reviewed main-body text",exact=True)).to_be_visible(timeout=22000);fits()
        return time.monotonic()-started
    def download(ext,name="notes"):
        with p.expect_download(timeout=20000) as event:tap(d.get_by_role("button",name="Download "+ext.upper(),exact=True))
        dl=event.value;assert dl.suggested_filename==name+"-main-body."+ext,dl.suggested_filename
        return Path(dl.path()).read_bytes()
    def verify():
        review=d.get_by_label("Review extracted text",exact=True).input_value()
        assert TEXT in review and "[Row 1, column 1]\nA\nsecond" in review and "[Row 1, column 2]\n B " in review
        assert review.index(TEXT)<review.index("[Table 1")<review.index("<img src=x onerror=alert(1)>")
        assert "\\u202eunsafe" in review and not d.locator("img").count() and not dialogs
        assert_report(download("json"))
        assert download("txt").decode("utf-8")==review
        return review
    assert not p.evaluate("()=>docxDeviceIntent('Summarize my Word document')")
    assert not p.evaluate("()=>docxDeviceIntent('Extract text from this Word document\\nSend it')")
    assert p.evaluate(f"()=>docxDeviceIntent({json.dumps(COMMAND_TA)})")
    open_tool();choose();elapsed=run();review=verify();close()
    # Exact local automatic route before upload/provider even without a model.
    command=COMMAND_TA if w==390 else COMMAND_EN
    not_local(p,field,send,"\n"+command+"\n","docx-recipient-description")
    p.locator("#attachments").set_input_files(file())
    wrapped=prepare_local(p,field,send,command,"docx-recipient-description",overlong_refusal=True)
    assert "docx-recipient-description"==send.get_attribute("aria-describedby")
    tap(send);expect(d).to_be_visible();run()
    assert_report(download("json"))
    assert field.input_value()==wrapped and p.evaluate("()=>selectedFiles.length")==1
    close(lambda:tap(d.get_by_role("button",name="Add reviewed text and remove original attachment",exact=True)))
    value=field.input_value();assert value.startswith(wrapped) and TEXT in value and "[Table 1" in value
    assert p.evaluate("()=>selectedFiles.length")==0
    field.fill("Keep earlier draft  ");open_tool();choose();run()
    close(lambda:tap(d.get_by_role("button",name="Add reviewed text to chat draft",exact=True)))
    assert field.input_value().startswith("Keep earlier draft  \nChatTPG") and TEXT in field.input_value()
    field.fill("")
    # Unsupported Word contents produce no review or export.
    open_tool();choose(raw=HIDDEN);tap(d.get_by_role("button",name="Extract main-body text",exact=True))
    expect(d.get_by_role("status")).to_contain_text("Unsupported hidden",timeout=22000)
    expect(d.get_by_text("Reviewed main-body text",exact=True)).to_be_hidden()
    expect(d.get_by_role("button",name="Download TXT",exact=True)).to_be_disabled();close()
    if w==1363 and not local:
        # During explicit Add, a source picker changed while awaiting the
        # signed-in session must invalidate the older reviewed source.
        downloads=[];p.on("download",lambda dl:downloads.append(dl.suggested_filename))
        open_tool();choose();run();delay[0]="session"
        with p.expect_request(lambda req:req.method=="GET" and req.url.endswith("/api/session")):tap(d.get_by_role("button",name="Add reviewed text to chat draft",exact=True))
        assert len(hold)==1
        p.evaluate("""()=>{const input=document.querySelector('.docx-device-dialog input[type=file]');const t=new DataTransfer();t.items.add(new File(['replacement'],'changed.docx'));input.files=t.files;}""")
        hold.pop().continue_()
        expect(d.get_by_role("status")).to_contain_text("selected file or workspace changed",timeout=10000)
        assert field.input_value()=="" and not downloads;close()
    if not local:
        # Explicit owner-saved Word read; metadata checks before review and
        # every output. Actual saved original remains unchanged.
        fid=api("upload",name="notes.docx",data=base64.b64encode(RAW).decode())["id"]
        if w==390:field.fill(COMMAND_EN);assert p.evaluate("()=>selectedFiles.length===0")
        if not p.locator("#sidebar-space-btn").is_visible():tap(p.locator("#sidebar-toggle"))
        expect(p.locator("#sidebar-space-btn")).to_be_visible()
        tap(p.locator("#sidebar-space-btn"));expect(p.locator("#space-view")).to_be_visible()
        tap(p.locator("#space-view").get_by_role("button",name="All",exact=True))
        def saved_tool():
            tap(p.get_by_role("button",name="More options for notes.docx",exact=True))
            tap(p.get_by_role("dialog",name="notes.docx",exact=True).get_by_role("button",name="Read Word on device",exact=True))
            expect(d).to_be_visible();fits()
        saved_tool();run();verify()
        assert [r["includeBytes"] for r in requests[-4:]]==[True,False,False,False]
        assert all(r["id"]==fid and r["name"]=="notes.docx" for r in requests[-4:])
        if w==390:
            space_view_at_add=p.evaluate("()=>workspaceViewEpoch")
            close(lambda:tap(d.get_by_role("button",name="Add reviewed text to chat draft",exact=True)))
            assert_reviewed_space_return(p,field,send,COMMAND_EN,space_view_at_add)
            assert TEXT in field.input_value() and len(api("list")["files"])==1 and not sent
            field.fill("")
            p.evaluate("async()=>await window.openSpaceView('All')")
            saved_tool();run()
        if w==1363:
            downloads=[];p.on("download",lambda dl:downloads.append(dl.suggested_filename))
            delay[0]="saved"
            with p.expect_request(lambda req:req.method=="POST" and req.url.endswith("/api/workspace") and req.post_data_json.get("action")=="docx-device-source"):
                tap(d.get_by_role("button",name="Download JSON",exact=True))
            assert len(hold)==1
            api("rename",id=fid,source="generated",name="changed.docx")
            hold.pop().continue_()
            expect(d.get_by_role("status")).to_contain_text("unavailable",timeout=10000)
            assert not downloads;close()
            api("rename",id=fid,source="generated",name="notes.docx")
            saved_tool();run();api("delete",id=fid,source="generated")
            tap(d.get_by_role("button",name="Download TXT",exact=True))
            expect(d.get_by_role("status")).to_contain_text("File not found",timeout=10000)
            assert not downloads;close()
            assert len(api("list")["files"])==0
        else:
            close()
            assert len(api("list")["files"])==1
        tap(p.locator("#space-view").get_by_role("button",name="Back to chat",exact=True))
    open_tool();choose()
    close(lambda:p.evaluate("async()=>{document.querySelector('.docx-device-dialog .ws-primary').click();await switchThread('__temp__');}"))
    assert p.evaluate("()=>activeThreadId")== "__temp__" and not p.evaluate("()=>docxDeviceAllowed()")
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>wordWorkers.created===wordWorkers.terminated&&wordWorkers.created>0")
    print(f"PASS {engine} {w} {'local' if local else 'signed-in'}: exact EN/Tamil paragraphs/table, literal TXT+JSON, reviewed attachment/draft, private saved scope, refusal, zero upload/provider/external; first actual review {elapsed:.3f}s.",flush=True)
    c.close()


def warm_offline(browser,origin,srv):
    c=browser.new_context(viewport={"width":390,"height":844},accept_downloads=True)
    p=c.new_page();p.goto(origin);p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&docxDeviceAllowed()")
    def read():
        p.get_by_role("button",name="Add files and more",exact=True).click();p.locator("#docx-device-file-tool").click()
        d=p.get_by_role("dialog",name="Read Word on device",exact=True);d.get_by_label("Choose DOCX",exact=True).set_input_files(file())
        d.get_by_role("button",name="Extract main-body text",exact=True).click()
        expect(d.get_by_text("Reviewed main-body text",exact=True)).to_be_visible(timeout=22000)
        return d
    d=read();d.get_by_role("button",name="Cancel",exact=True).click();expect(p.locator(".docx-device-dialog")).to_have_count(0)
    n=srv.asset_requests.count(URL);assert n>0;c.set_offline(True);d=read()
    with p.expect_download() as event:d.get_by_role("button",name="Download JSON",exact=True).click()
    assert_report(Path(event.value.path()).read_bytes());assert srv.asset_requests.count(URL)==n
    c.close();print("PASS Chromium warm-cache local DOCX review offline; exact JSON, no new asset request.",flush=True)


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
    p.locator("#attachments").set_input_files({"name":"notes.txt","mimeType":"text/plain","buffer":b"ordinary notes"})
    p.locator("#message").fill(COMMAND_EN)
    p.get_by_role("button",name="Send message",exact=True).click()
    assert not writes and not p.locator(".docx-device-dialog").count()
    assert p.evaluate("()=>selectedFiles.length")==1 and p.locator("#message").input_value()==COMMAND_EN
    p.evaluate("()=>clearAttachments()")
    p.locator("#attachments").set_input_files(file())
    p.locator("#message").fill("Summarize this Word document in one short paragraph.")
    p.get_by_role("button",name="Send message",exact=True).click()
    p.wait_for_function("()=>visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('Mock reply'))")
    assert writes==["/api/attachments","/api/chat"] and not outside,writes
    assert not p.locator(".docx-device-dialog").count()
    c.close();print("PASS Chromium deliberate ordinary Word attachment Q&A unchanged; exact local command not over-broad.",flush=True)


def replacement_owner(browser,origin):
    c=browser.new_context(viewport={"width":390,"height":844},accept_downloads=True)
    def signup():return c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Word user","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert signup().ok
    p=c.new_page();downloads=[];p.on("download",lambda dl:downloads.append(dl.suggested_filename));p.goto(origin)
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&docxDeviceAllowed()")
    key=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":"upload","name":"notes.docx","data":base64.b64encode(RAW).decode()});assert key.ok,key.text()
    if not p.locator("#sidebar-space-btn").is_visible():p.locator("#sidebar-toggle").click()
    p.locator("#sidebar-space-btn").click();expect(p.locator("#space-view")).to_be_visible()
    p.locator("#space-view").get_by_role("button",name="All",exact=True).click()
    p.get_by_role("button",name="More options for notes.docx",exact=True).click()
    p.get_by_role("dialog",name="notes.docx",exact=True).get_by_role("button",name="Read Word on device",exact=True).click()
    d=p.get_by_role("dialog",name="Read Word on device",exact=True)
    d.get_by_role("button",name="Extract main-body text",exact=True).click();expect(d.get_by_text("Reviewed main-body text",exact=True)).to_be_visible(timeout=22000)
    assert signup().ok
    d.get_by_role("button",name="Download JSON",exact=True).click()
    expect(p.locator("#workspace-session-recovery")).to_be_visible(timeout=10000)
    expect(p.locator(".docx-device-dialog")).to_have_count(0,timeout=10000)
    assert not downloads
    c.close();print("PASS Chromium real replacement cookie retires reviewed owner DOCX without export.",flush=True)


def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp);engines=os.getenv("DOCX_TEST_ENGINE","chromium,webkit").split(",")
        widths={int(x) for x in os.getenv("DOCX_TEST_WIDTHS","1363,390,320").split(",")}
        for engine in engines:
            kwargs={"headless":True}
            if engine=="chromium" and os.getenv("OXYGEN_TEST_CHROMIUM"):kwargs["executable_path"]=os.environ["OXYGEN_TEST_CHROMIUM"]
            browser=getattr(pw,engine).launch(**kwargs)
            try:
                for local in (False,True):
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(RecordedQuiet,chat=Chat(root/"local.sqlite3",MockAdapter()) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.asset_requests=[]
                    if not local:srv.accounts=Accounts(root/(engine+"-accounts"),lambda path:Chat(path,Adapter(False)));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(1363,936,False),(390,844,True),(320,640,True)] if not local else [(1363,936,False)]):
                            if w in widths:exercise(browser,origin,w,h,touch,local,engine)
                        if local and engine=="chromium" and 1363 in widths:warm_offline(browser,origin,srv);ordinary_model(browser,origin)
                        if not local and engine=="chromium" and 1363 in widths:replacement_owner(browser,origin)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()


if __name__=="__main__":main()
