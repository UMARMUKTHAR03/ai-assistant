"""Actual signed-in private explicit-column line charts in Chromium and WebKit."""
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

from playwright.sync_api import sync_playwright, expect
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_table_line_device import CSV, TSV, EN, TA, verify_png_json
from backend.table_device import LINE_URL

DEVICE="Create ordered line chart on this device. No model or upload."
MISSING="Choose one local CSV or TSV. No model needed."
REFUSE="Use the exact two-column line-chart command and one supported local table. Nothing uploaded."

def file(name,raw):
    return {"name":name,"mimeType":"text/tab-separated-values" if name.endswith(".tsv") else "text/csv","buffer":raw}

def download_chart(page,modal,tap,source,numeric="Revenue",label="Month",format="csv"):
    outputs={}
    for ext in ("PNG","JSON"):
        with page.expect_download(timeout=20000) as event:tap(modal.get_by_role("button",name="Download "+ext,exact=True))
        dl=event.value;assert dl.suggested_filename=="line-chart."+ext.lower(),dl.suggested_filename
        outputs[ext]=Path(dl.path()).read_bytes()
        expect(modal.get_by_role("status")).to_contain_text("Original table and your chat draft are unchanged.")
    data=verify_png_json(outputs["PNG"],outputs["JSON"],source,numeric,label,format)
    assert hashlib.sha256(outputs["PNG"]).hexdigest() in modal.inner_text()
    assert hashlib.sha256(outputs["JSON"]).hexdigest() in modal.inner_text()
    return data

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
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic chart fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialogs.append(d.message),d.dismiss()));p.on("download",lambda d:downloads.append(d.suggested_filename))
    from tests.browser_document_search_device import install_observer
    install_observer(p)
    p.add_init_script(r"""(()=>{const Real=window.Worker;window.chartWorkers={created:0,terminated:0};window.chartBlobs=new Set();
        window.Worker=class extends Real{constructor(...a){super(...a);this.chart=String(a[0]).includes('/table-device/')&&String(a[0]).includes('/line-');if(this.chart)chartWorkers.created++;}terminate(){if(this.chart){this.chart=false;chartWorkers.terminated++;}return super.terminate();}};
        const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);
        URL.createObjectURL=v=>{const u=create(v);if(v instanceof Blob&&['image/png','application/json'].includes(v.type))chartBlobs.add(u);return u;};URL.revokeObjectURL=u=>{chartBlobs.delete(u);return revoke(u);};})();""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&lineChartAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Create line chart on device",exact=True);field=p.locator("#message");picker=p.locator("#attachments")
    send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#line-chart-recipient-description")
    choose=d.get_by_label("Choose local table",exact=True);status=d.get_by_role("status");create=d.get_by_role("button",name="Create chart",exact=True);verified=d.get_by_text("Verified ordered line chart",exact=True)
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".line-chart-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>chartWorkers.created===chartWorkers.terminated&&chartBlobs.size===0",timeout=10000)
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def begin(command,desc):
        field.fill(command);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","line-chart-recipient-description")
        tap(send);expect(d).to_be_visible();assert field.input_value()==command;fits()
    def ready_chart():
        expect(verified).to_be_visible(timeout=30000)
        expect(d.get_by_role("button",name="Download PNG",exact=True)).to_be_enabled();expect(d.get_by_role("button",name="Download JSON",exact=True)).to_be_enabled()
        assert d.locator("img").evaluate("i=>i.complete&&i.naturalWidth===1024&&i.naturalHeight===640")
        fits()
    def clear():p.evaluate("()=>clearAttachments()");field.fill("")
    def check_table(data):
        rows=d.locator("tbody tr");assert rows.count()==len(data["points"])
        q=lambda s:json.dumps(s,ensure_ascii=False)
        for i,v in enumerate(data["points"]):
            assert rows.nth(i).locator("td").all_text_contents()==[str(i+1),q(v["label"]),q(v["raw"]),v["value"]]
        assert d.locator("img").count()==1 and not dialogs
    def draft_hash(raw):
        actual=p.evaluate("""async()=>{if(selectedFiles.length!==1)return '';const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}""")
        assert actual==hashlib.sha256(raw).hexdigest()
    if w==390:field.fill(EN);expect(hint).to_have_text(MISSING)
    picker.set_input_files(file("source.csv",CSV));begin(" \n"+EN+" \n",DEVICE);ready_chart()
    data=download_chart(p,d,tap,CSV);check_table(data);draft_hash(CSV);close();clear()
    begin(TA,MISSING);choose.set_input_files(file("தமிழ்.tsv",TSV));tap(create);ready_chart();data=download_chart(p,d,tap,TSV,"வருவாய்","மாதம்","tsv");check_table(data);close();clear()
    # Case-sensitive column errors, invalid/missing data, repeated labels and
    # negative/constant plots are actual local interactions without fallback.
    begin(EN.replace('"Revenue"','"revenue"'),MISSING);choose.set_input_files(file("source.csv",CSV));tap(create);expect(status).to_contain_text("exact case-sensitive");expect(verified).to_be_hidden();close();clear()
    begin(EN,MISSING);choose.set_input_files(file("bad.csv",b"Month,Revenue\nA,1\nB,"));tap(create);expect(status).to_contain_text("Every selected numeric value");expect(verified).to_be_hidden()
    const=b"Month,Revenue\nB,-8.125\nA,-8.125\nB,-8.125";choose.set_input_files(file("valid.csv",const));tap(create);ready_chart();data=download_chart(p,d,tap,const);check_table(data);close();clear()
    # No false provider routing on clearly local malformed requests, nor
    # claiming general questions or the older bar/statistics request.
    for cmd in (EN+" and send it",EN.replace('"Month"','"Revenue"'),EN.replace('"Revenue" by','"Revenue"\nby'),
                EN.replace('of "Revenue"','of\n"Revenue"'),EN.replace("line chart","line\tchart"),EN.replace("from this","from\nthis"),
                TA.replace('கோப்பில் "','கோப்பில்\n"'),TA.replace("கோடு வரைபடமாக","கோடு\tவரைபடமாக"),
                EN+" மற்றும் அனுப்பு","Create a line chart of Revenue by Month from this CSV"):
        field.fill(cmd);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(d).to_have_count(0)
    # Missing-source explicit local bar requests are not supported by this
    # line chart route or any exact prior route. The shared private refusal
    # protects them without opening a chart, model review or attachment route.
    cmd="Create a bar chart from this CSV"
    before=p.evaluate("()=>[searchAllWorkers,searchFileReads]");prior_downloads=list(downloads)
    field.fill(cmd);expect(hint).to_be_hidden()
    expect(p.locator("#private-file-refusal-description")).to_have_text("This local file action is not supported. Nothing uploaded or sent to a model.")
    expect(send).to_have_attribute("aria-describedby","private-file-refusal-description");expect(send).to_be_enabled();tap(send)
    expect(p.locator("#turn-status")).to_have_text("This local file action is not supported by the private tools. No file or chat sent; your draft and files are retained.")
    assert field.input_value()==cmd and p.evaluate("()=>selectedFiles.length===0")
    assert p.evaluate("()=>[searchAllWorkers,searchFileReads]")==before
    expect(d).to_have_count(0);assert not p.locator("dialog[open]").count() and not sent and not outside and not errors and downloads==prior_downloads
    for cmd in ("How do I create a line chart in Python?","Explain this dataset",
                'Create a line chart of "GDP" by "Year" for India','Create a line chart of "Revenue" by "Month"'):
        field.fill(cmd);expect(hint).to_be_hidden()
        if not ready:expect(send).to_be_disabled()
        else:expect(send).to_be_enabled()
    clear()
    # Genuine selected CSV supplies the local context even if the explicit
    # line-chart imperative is missing the exact file phrase. A typo or
    # interior whitespace cannot send those raw bytes through a ready model.
    picker.set_input_files(file("source.csv",CSV))
    for cmd in ('Create a line chart of "Revenue" by "Month"','Create a line chart of\n"Revenue" by "Month"',EN.replace("of ","of\n",1)):
        field.fill(cmd);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(d).to_have_count(0);draft_hash(CSV)
    field.fill("Explain this dataset");expect(hint).to_be_hidden()
    if ready:expect(send).to_be_enabled()
    clear()
    # A reconstructed File is not a genuine locally selected source.
    p.evaluate("""()=>{selectedFiles=[new File(['Month,Revenue\\nA,1\\nB,2'],'saved.csv',{type:'text/csv'})];renderAttachments();syncSendButton();}""")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(d).to_have_count(0);clear()
    if w==1363:
        v=p.evaluate("""async url=>{const worker=new Worker(url);try{return await new Promise((resolve,reject)=>{const t=setTimeout(()=>reject(Error('timeout')),10000);worker.onmessage=e=>{clearTimeout(t);resolve(e.data)};worker.postMessage({id:1,action:'analyze',buffer:new ArrayBuffer(50)});});}finally{worker.terminate();}}""",LINE_URL)
        assert v["ok"] is False and "Unsupported" in v["message"]
        begin(EN,MISSING);choose.set_input_files(file("oversized.csv",b"x"*262145));expect(create).to_be_disabled();close();clear()
        picker.set_input_files([file("one.csv",CSV),file("two.csv",CSV)]);field.fill(EN)
        expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()
        picker.set_input_files(file("wrong.tsv",TSV));field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()
        if ready:
            picker.set_input_files([file("one.csv",CSV),file("two.tsv",TSV)]);field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(d).to_have_count(0);clear()

        begin(EN,MISSING);choose.set_input_files(file("source.csv",CSV));tap(create);ready_chart();before=len(downloads)
        p.evaluate("""()=>{window.nativeChartRead=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){return nativeChartRead.call(this,f.name==='source.csv'?new Blob([new Uint8Array(f.size)]):f);};}""")
        tap(d.get_by_role("button",name="Download PNG",exact=True));expect(status).to_contain_text("The selected table changed.");assert len(downloads)==before;expect(verified).to_be_hidden()
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=nativeChartRead;delete window.nativeChartRead;}")
        tap(create);ready_chart();verify=download_chart(p,d,tap,CSV);check_table(verify);close();clear()
    # Cancellation while a final export session confirmation is pending.
    begin(EN,MISSING);choose.set_input_files(file("source.csv",CSV));tap(create);ready_chart();before=len(downloads);delay[0]=True;tap(d.get_by_role("button",name="Download JSON",exact=True))
    until=monotonic()+8
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    close(lambda:p.evaluate("()=>switchThread('__temp__')"))
    try:held.pop().continue_()
    except Exception:pass
    assert len(downloads)==before and p.evaluate("()=>!lineChartAllowed()")
    if w==390:
        # Hold the second source read after PNG encoding/actual image decode;
        # replace the real signed-in cookie with a distinct synthetic owner.
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>lineChartAllowed()");clear()
        begin(EN,MISSING);choose.set_input_files(file("held.csv",CSV));before=len(downloads)
        p.evaluate("""()=>{const node=document.querySelector('.line-chart-dialog > section'),hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');
          window.chartRaceVisible=0;Object.defineProperty(node,'hidden',{get(){return hp.get.call(this)},set(v){if(v===false)chartRaceVisible++;return hp.set.call(this,v)}});
          const native=FileReader.prototype.readAsArrayBuffer;window.chartReadNative=native;let n=0;
          FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.csv'&&++n===2){window.heldChartRead={reader:this,file:f};return;}return native.call(this,f);}
        }""")
        tap(create);p.wait_for_function("()=>Boolean(window.heldChartRead)&&document.querySelector('.line-chart-dialog img').naturalWidth===1024")
        expect(verified).to_be_hidden();assert p.evaluate("()=>chartRaceVisible===0&&chartBlobs.size===1")
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other synthetic owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies());p.evaluate("()=>chartReadNative.call(heldChartRead.reader,heldChartRead.file)")
            expect(p.locator(".line-chart-dialog")).to_have_count(0,timeout=20000);assert p.evaluate("()=>chartRaceVisible===0") and len(downloads)==before
            p.wait_for_function("()=>chartWorkers.created===chartWorkers.terminated&&chartBlobs.size===0",timeout=10000)
        finally:
            p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=chartReadNative;delete window.chartReadNative;}");other.close()
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>chartWorkers.created===chartWorkers.terminated&&chartBlobs.size===0")
    c.close();print(f"PASS {engine} {'ready' if ready else 'keyless'} {w}: exact ordered PNG pixels/JSON/table, EN/Tamil, duplicate/negative/zero labels, refusal, original/draft and owner/scope denial, zero provider/upload/external.",flush=True)

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        widths={int(x) for x in os.getenv("LINE_CHART_WIDTHS","1363,390,320").split(",")}
        for engine in os.getenv("LINE_CHART_ENGINE","chromium,webkit").split(","):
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
