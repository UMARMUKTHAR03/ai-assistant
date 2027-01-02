"""Actual private XLSX sheet/analysis/export, strict CSP, scoped source and cancellation."""
import base64
import csv
import io
import hashlib
import json
import os
import re
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from PIL import Image
from playwright.sync_api import sync_playwright,expect
from tests.browser_local_command_preflight import not_local, prepare_local
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_table_device import RecordedQuiet
from tests.browser_current_clock import Adapter
from tests.test_xlsx_device import workbook,shared_cached,hostile_cases
from backend.table_device import XLSX_URL

MIME="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
RAW=workbook()
SHARED=shared_cached()

def exercise(browser,origin,w,h,touch,local,engine,srv):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];dialogs=[]
    def guard(route):
        u=route.request.url
        if route.request.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):return route.continue_()
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(x in u for x in ("/api/chat","/api/attachments","/api/provider","/api/transcribe","/api/tts","/api/image","/api/current-clock","/api/math-solve")):
            sent.append(u);return route.abort()
        return route.continue_()
    c.route("**/*",guard)
    if not local:
        assert c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Workbook fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)}).ok
    p=c.new_page()
    p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialogs.append(d.message),d.dismiss()))
    p.add_init_script("""(()=>{const Real=window.Worker;window.xlsxWorkers={created:0,terminated:0};window.Worker=class extends Real{constructor(...a){super(...a);this.xlsx=String(a[0]).includes('/table-device/')&&String(a[0]).includes('workbook-');if(this.xlsx)xlsxWorkers.created++;}terminate(){if(this.xlsx){this.xlsx=false;xlsxWorkers.terminated++;}return super.terminate();}};})();""")
    p.add_init_script("""(()=>{const original=CanvasRenderingContext2D.prototype.fillText;window.xlsxCanvasText=[];CanvasRenderingContext2D.prototype.fillText=function(text,...args){if(this.canvas.closest('.table-device-dialog'))xlsxCanvasText.push(String(text));return original.call(this,text,...args);};})();""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&tableDeviceAllowed()")
    assert p.evaluate("()=>chatReady") is local
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Analyze table on device",exact=True);field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True)
    def api(action,**kw):
        r=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":action,**kw});assert r.ok,r.text();return r.json()
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".table-device-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>xlsxWorkers.created===xlsxWorkers.terminated",timeout=10000)
    def open_tool(raw=RAW,name="sales.xlsx"):
        tap(p.get_by_role("button",name="Add files and more",exact=True));tap(p.locator("#table-device-file-tool"));expect(d).to_be_visible()
        d.get_by_label("Choose CSV, TSV or XLSX").set_input_files({"name":name,"mimeType":MIME,"buffer":raw});fits()
    def open_book(hidden=1):
        tap(d.get_by_role("button",name="Open table",exact=True));expect(d.get_by_label("Visible worksheet (required)")).to_be_visible(timeout=20000);fits()
        s=d.get_by_label("Visible worksheet (required)")
        assert s.locator("option").all_text_contents()==["Select worksheet","Sales","Other"]
        assert s.input_value()=="" and d.get_by_role("button",name="Open selected worksheet").is_disabled()
        expect(d.get_by_text(f"2 visible worksheet(s) · {hidden} hidden worksheet(s) not offered. Choose one explicit sheet.",exact=True)).to_be_visible()
        assert not d.get_by_label("Use saved formula values").is_checked()
        assert not d.get_by_text("HIDDEN ONLY").count()
    def choose_sheet(index="0",cached=False):
        d.get_by_label("Visible worksheet (required)").select_option(index)
        if cached:d.get_by_label("Use saved formula values").check()
        tap(d.get_by_role("button",name="Open selected worksheet",exact=True));expect(d.get_by_label("Numeric column (required)")).to_be_visible(timeout=20000);fits()
    def analyze():
        p.evaluate("()=>{xlsxCanvasText=[]}")
        d.get_by_label("Numeric column (required)").select_option("1");d.get_by_label("Group by (optional)").select_option("0")
        tap(d.get_by_role("button",name="Analyze selected columns",exact=True));expect(d.get_by_text("Reviewed analysis",exact=True)).to_be_visible(timeout=20000);fits()
    def download(button,extension):
        with p.expect_download(timeout=15000) as event:tap(d.get_by_role("button",name=button,exact=True))
        dl=event.value;assert dl.suggested_filename.endswith("."+extension),dl.suggested_filename
        return Path(dl.path()).read_bytes(),dl.suggested_filename
    def verify(cached=0):
        data,name=download("Download JSON report","json");r=json.loads(data)
        assert r["worksheet"]=={"index":0,"label":"Sales","range":"A1:B5","cached":cached},r
        assert [r[k] for k in ("sum","min","max","mean","median","valid","missing")]==["3.5","-0.25","2.5","1.166667","1.25",3,1],r
        assert r["numericColumn"]=={"index":2,"label":"தொகை"}
        assert r["groups"]==[{"label":"தமிழ், A","kind":"category","sum":"1","count":2},{"label":"B","kind":"category","sum":"2.5","count":1}]
        assert "OTHER ONLY" not in data.decode() and "HIDDEN ONLY" not in data.decode()
        png,_=download("Download PNG chart","png")
        with Image.open(io.BytesIO(png)) as im:
            assert im.format=="PNG" and im.size==(1024,336)
            rgb=im.convert("RGB")
            assert rgb.getpixel((350,153))==(35,101,168) and rgb.getpixel((600,153))==(255,255,255)
            for y1,y2 in ((66,87),(87,108)):
                assert sum(rgb.getpixel((x,y))!=(255,255,255) for x in range(24,1000) for y in range(y1,y2))>100
        drawn=p.evaluate("()=>xlsxCanvasText")
        assert "XLSX worksheet: Sales | Range: A1:B5" in drawn,drawn
        assert ("Saved formula values: "+str(cached)+(" — may be stale; not recalculated." if cached else " — no formulas calculated.")) in drawn,drawn
        actual=p.evaluate("""async()=>{const canvas=document.querySelector('.table-device-dialog canvas');const blob=await new Promise(r=>canvas.toBlob(r,'image/png'));return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await blob.arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('')}""")
        assert hashlib.sha256(png).hexdigest()==actual
        csv_data,name=download("Download selected-sheet CSV copy","csv")
        assert "Sales" in name and list(csv.reader(io.StringIO(csv_data.decode())))==[["பிரிவு","தொகை"],["தமிழ், A","1.25"],["தமிழ், A","-0.25"],["B","2.5"],["B",""]]
    # The actual no-model composer supports only exact worksheet intent; no raw
    # attachments/provider send, no ordinary question falsely routed.
    if local:
        for ext in ("xls","xlsm"):
            # The standard picker already rejects these unsupported extensions.
            p.locator("#attachments").set_input_files({"name":"legacy."+ext,"mimeType":"application/octet-stream","buffer":b"synthetic"})
            assert p.evaluate("()=>selectedFiles.length") == 0
            # Defensive route test: simulate a stale unsupported selection to
            # ensure explicit Excel intent still cannot reach provider/upload.
            p.evaluate("""ext=>{selectedFiles=[new File(['synthetic'],'legacy.'+ext)];renderAttachments();syncSendButton();}""",ext)
            field.fill("Analyze this Excel file");expect(send).to_be_enabled();tap(send)
            expect(p.get_by_text("Private Excel analysis supports .xlsx only, not .xls or .xlsm. Save a simple .xlsx values copy. No file sent.",exact=True)).to_be_visible()
            assert not sent and p.evaluate("()=>selectedFiles.length") == 1
            p.evaluate("()=>{clearAttachments();syncSendButton();}");field.fill("")
    not_local(p,field,send,"\nAnalyze this Excel file\n","table-recipient-description",private_hold=True)
    p.locator("#attachments").set_input_files({"name":"selected.xlsx","mimeType":MIME,"buffer":RAW})
    assert p.evaluate("()=>selectedFiles.length===1")
    field.fill("What is in this file?")
    if not local:expect(send).to_be_disabled()
    assert p.evaluate("()=>routeDeviceTableAnalysis('What is in this file?',selectedFiles)===false")
    assert p.evaluate("()=>routeDeviceTableAnalysis('Analyze this CSV',selectedFiles)===false")
    command="Create a bar chart from this table" if local else "Analyze this table" if w==320 else "இந்த Excel கோப்பை ஆய்வு செய்" if touch else "Analyze this Excel file"
    wrapped=prepare_local(p,field,send,command,"table-recipient-description",overlong_refusal=True);tap(send);expect(d).to_be_visible()
    open_book();choose_sheet();analyze();verify()
    close(lambda:tap(d.get_by_role("button",name="Add summary and remove original attachment",exact=True)))
    assert field.input_value().startswith(wrapped) and "XLSX sheet: Sales (A1:B5)" in field.input_value() and "Sum: 3.5" in field.input_value()
    assert p.evaluate("()=>selectedFiles.length") == 0 and not api("list")["files"]
    field.fill("")
    # Explicit sheet selection, then worksheet change invalidates old result.
    open_tool();open_book();choose_sheet("1");analyze()
    r=json.loads(download("Download JSON report","json")[0]);assert r["sum"]=="777" and r["worksheet"]["label"]=="Other"
    d.get_by_label("Visible worksheet (required)").select_option("0")
    assert d.get_by_role("button",name="Download JSON report").is_disabled()
    close()
    # Source scope retirement while a local sheet is being processed.
    open_tool();open_book();d.get_by_label("Visible worksheet (required)").select_option("0")
    close(lambda:p.evaluate("async()=>{[...document.querySelectorAll('.table-device-dialog button')].find(b=>b.textContent==='Open selected worksheet').click();await switchThread('__temp__');}"))
    tap(p.get_by_role("button",name="Add files and more",exact=True));assert not p.locator("#table-device-file-tool").is_visible();p.evaluate("()=>setAttachmentMenu(false)")
    p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    if w==1363:
        # Actual shared strings plus explicit stale cache selection, value is
        # intentionally stale relative to formula =1+1. No recalculation.
        open_tool(SHARED,"cached.xlsx");open_book(hidden=0)
        d.get_by_label("Visible worksheet (required)").select_option("0");tap(d.get_by_role("button",name="Open selected worksheet",exact=True))
        expect(d.get_by_role("status")).to_contain_text("Opt in",timeout=20000)
        assert not d.get_by_label("Numeric column (required)").is_visible() and not d.get_by_label("Use saved formula values").is_checked()
        choose_sheet(cached=True);analyze();verify(1)
        expect(d.get_by_text(re.compile("1 saved formula value\\(s\\) may be stale; not recalculated"))).to_be_visible()
        close()
        # Literal dangerous formula-like string must not become a spreadsheet
        # command through copy export; JSON and actual statistics still work.
        open_tool(workbook(danger=True),"inert.xlsx");open_book();choose_sheet();analyze()
        expect(d.get_by_role("status")).to_contain_text("CSV copy refused")
        assert d.get_by_role("button",name="Download selected-sheet CSV copy").is_disabled()
        assert json.loads(download("Download JSON report","json")[0])["groups"][0]["label"]=="\u200b=1+1"
        close()
        for key in ("doctype","actual_expansion","external","expanded_attribute","hidden_row","merged","date_type","uncached","row_date","col_percent","col_dual_style","protected"):
            open_tool(hostile_cases()[key],key+".xlsx")
            tap(d.get_by_role("button",name="Open table",exact=True))
            if key in ("hidden_row","merged","date_type","uncached","row_date","col_percent","col_dual_style"):
                expect(d.get_by_label("Visible worksheet (required)")).to_be_visible(timeout=20000)
                d.get_by_label("Visible worksheet (required)").select_option("0");d.get_by_label("Use saved formula values").check()
                tap(d.get_by_role("button",name="Open selected worksheet",exact=True))
            expect(d.get_by_role("status")).to_contain_text(re.compile("unsupported|malformed|invalid|exceeds|hidden|duplicate|formula|no usable|protected",re.I),timeout=20000)
            assert not d.get_by_label("Numeric column (required)").is_visible() and d.get_by_role("button",name="Download JSON report").is_disabled()
            close()
        # Explicit saved file source, owner-scoped and immutable, with real
        # async source revalidation/changed selected sheet and delete race.
        fid=api("upload",name="saved.xlsx",data=base64.b64encode(RAW).decode())["id"]
        tap(p.locator("#sidebar-space-btn"));expect(p.locator("#space-view")).to_be_visible()
        tap(p.locator("#space-view").get_by_role("button",name="All",exact=True))
        def saved():
            tap(p.get_by_role("button",name="More options for saved.xlsx",exact=True));tap(p.get_by_role("dialog",name="saved.xlsx",exact=True).get_by_role("button",name="Analyze table on device",exact=True));expect(d).to_be_visible()
        saved();open_book();choose_sheet();analyze();verify()
        assert base64.b64decode(api("download",source="generated",id=fid)["data"])==RAW and len(api("list")["files"])==1
        if not local:
            other=browser.new_context();assert other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)}).ok
            assert other.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":"table-device-source","id":fid,"source":"generated","includeBytes":True}).status==400;other.close()
        events=[];p.on("download",lambda dl:events.append(dl.suggested_filename))
        p.evaluate("""()=>{const real=window.fetch;window.xlsxGate={armed:true};window.fetch=async(url,opts)=>{let yes=false;try{const b=JSON.parse(opts?.body||'{}');yes=b.action==='table-device-source'&&b.includeBytes===false}catch{};const gate=window.xlsxGate;if(!yes||!gate.armed)return real(url,opts);gate.armed=false;const response=await real(url,opts),read=response.json.bind(response);response.json=async()=>{const value=await read();await new Promise(r=>gate.release=r);return value;};return response;};}""")
        tap(d.get_by_role("button",name="Download JSON report",exact=True));p.wait_for_function("()=>typeof xlsxGate.release==='function'")
        d.get_by_label("Visible worksheet (required)").evaluate("el=>{el.value='1';el.dispatchEvent(new Event('change',{bubbles:true}))}")
        p.evaluate("()=>xlsxGate.release()");expect(d.get_by_role("status")).to_contain_text("Selected columns changed")
        assert not events and d.get_by_role("button",name="Download JSON report").is_disabled()
        choose_sheet();analyze();api("delete",source="generated",id=fid)
        tap(d.get_by_role("button",name="Download JSON report",exact=True));expect(d.get_by_role("status")).to_have_text("File not found. Unlock the original chat.")
        assert not events and d.get_by_role("button",name="Download JSON report").is_disabled()
        close()
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>xlsxWorkers.created===xlsxWorkers.terminated&&xlsxWorkers.created>0")
    print(f"PASS {engine} {w} {'local' if local else 'signed-in'}: XLSX sheet choice, exact math and actual JSON/PNG/CSV, scope and zero upload/provider/external.",flush=True)
    c.close()

def ordinary_and_locked_origin(browser,origin):
    c=browser.new_context(viewport={"width":1363,"height":936},accept_downloads=True)
    outside=[];writes=[]
    def guard(route):
        u=route.request.url
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(x in u for x in ("/api/chat","/api/attachments")):writes.append(u.removeprefix(origin))
        return route.continue_()
    c.route("**/*",guard)
    p=c.new_page();p.goto(origin);p.wait_for_function("()=>workspaceStatusResolved&&chatReady&&!input.disabled")
    p.evaluate("async()=>await switchThread('__draft__')")
    p.locator("#attachments").set_input_files({"name":"ordinary.xlsx","mimeType":MIME,"buffer":RAW})
    p.locator("#message").fill("What is in this file?")
    p.get_by_role("button",name="Send message",exact=True).click()
    p.wait_for_function("()=>visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('Mock reply'))")
    thread=p.evaluate("()=>activeThreadId")
    assert re.fullmatch(r"[0-9a-f-]{36}",thread) and writes==["/api/attachments","/api/chat"],writes
    assert not p.get_by_role("dialog",name="Analyze table on device",exact=True).count()
    p.locator("#sidebar-space-btn").click();expect(p.locator("#space-view")).to_be_visible();p.locator("#space-view").get_by_role("button",name="All",exact=True).click()
    p.get_by_role("button",name="More options for ordinary.xlsx",exact=True).click()
    p.get_by_role("dialog",name="ordinary.xlsx",exact=True).get_by_role("button",name="Analyze table on device",exact=True).click()
    d=p.get_by_role("dialog",name="Analyze table on device",exact=True)
    d.get_by_role("button",name="Open table",exact=True).click();expect(d.get_by_label("Visible worksheet (required)")).to_be_visible(timeout=20000)
    d.get_by_label("Visible worksheet (required)").select_option("0");d.get_by_role("button",name="Open selected worksheet").click();expect(d.get_by_label("Numeric column (required)")).to_be_visible(timeout=20000)
    d.get_by_label("Numeric column (required)").select_option("1");d.get_by_role("button",name="Analyze selected columns").click();expect(d.get_by_text("Reviewed analysis",exact=True)).to_be_visible(timeout=20000)
    assert c.request.post(origin+"/api/conversations",headers={"Origin":origin},data={"action":"lock","id":thread,"locked":True}).ok
    downloads=[];p.on("download",lambda dl:downloads.append(dl.suggested_filename))
    d.get_by_role("button",name="Download selected-sheet CSV copy",exact=True).click()
    expect(d.get_by_role("status")).to_have_text("File not found. Unlock the original chat.")
    assert d.get_by_role("button",name="Download JSON report").is_disabled() and not downloads
    d.get_by_role("button",name="Cancel",exact=True).click();expect(p.locator(".table-device-dialog")).to_have_count(0,timeout=5000)
    assert not outside and writes==["/api/attachments","/api/chat"],(outside,writes)
    c.close();print("PASS Chromium local ordinary model-backed XLSX question unchanged; actual persisted chat lock prevents reviewed sheet export.",flush=True)

def warm_offline(browser,origin,srv):
    c=browser.new_context(viewport={"width":390,"height":844},accept_downloads=True)
    p=c.new_page();p.goto(origin);p.wait_for_function("()=>workspaceStatusResolved&&chatReady&&!input.disabled")
    def run():
        p.get_by_role("button",name="Add files and more",exact=True).click();p.locator("#table-device-file-tool").click()
        d=p.get_by_role("dialog",name="Analyze table on device",exact=True)
        d.get_by_label("Choose CSV, TSV or XLSX").set_input_files({"name":"offline.xlsx","mimeType":MIME,"buffer":RAW})
        d.get_by_role("button",name="Open table",exact=True).click();expect(d.get_by_label("Visible worksheet (required)")).to_be_visible(timeout=20000)
        d.get_by_label("Visible worksheet (required)").select_option("0");d.get_by_role("button",name="Open selected worksheet").click();expect(d.get_by_label("Numeric column (required)")).to_be_visible(timeout=20000)
        d.get_by_label("Numeric column (required)").select_option("1");d.get_by_role("button",name="Analyze selected columns").click();expect(d.get_by_text("Reviewed analysis",exact=True)).to_be_visible(timeout=20000)
        return d
    d=run();d.get_by_role("button",name="Cancel",exact=True).click();expect(p.locator(".table-device-dialog")).to_have_count(0,timeout=5000)
    count=srv.asset_requests.count(XLSX_URL);assert count>0;c.set_offline(True);d=run()
    with p.expect_download() as event:d.get_by_role("button",name="Download JSON report",exact=True).click()
    assert json.loads(Path(event.value.path()).read_bytes())["sum"]=="3.5"
    with p.expect_download() as event:d.get_by_role("button",name="Download selected-sheet CSV copy",exact=True).click()
    assert "தமிழ்".encode() in Path(event.value.path()).read_bytes()
    assert srv.asset_requests.count(XLSX_URL)==count
    c.close();print("PASS Chromium locally opened warm-cache XLSX fully offline JSON and CSV; no new worker request.",flush=True)

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp)
        engines=os.getenv("XLSX_TEST_ENGINE","chromium,webkit").split(",")
        widths={int(x) for x in os.getenv("XLSX_TEST_WIDTHS","1363,390,320").split(",")}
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
                            if w in widths:exercise(browser,origin,w,h,touch,local,engine,srv)
                        if local and 1363 in widths:warm_offline(browser,origin,srv);ordinary_and_locked_origin(browser,origin)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()

if __name__=="__main__":main()

