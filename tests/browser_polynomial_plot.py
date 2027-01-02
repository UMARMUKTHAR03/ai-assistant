"""Actual ordinary typed polynomial plot, reviewed PNG and exact JSON downloads."""
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
from functools import partial
from threading import Thread
from time import monotonic
import hashlib,os,re,secrets
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_polynomial_plot import EN,TA,BAD,ORDINARY,check_outputs
from backend.plot_device import CORE_URL,WORKER_URL

RECIPIENT="polynomial-plot-recipient-description"
VALID="Review a sampled polynomial plot with exact points on this device. No model or upload."
REFUSAL="Use one bounded literal polynomial and explicit interval in ordinary typed chat without files or quotes. Nothing uploaded."
RAW=b"Month,Revenue\nA,1\n"

def exercise(browser,srv,origin,w,h,touch,ready,guest=False,degraded=False):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];held=[];hold=[False];local=[];ordinary=[]
    def guard(route):
        req=route.request;u=req.url
        # Only generated, page-owned, exact same-origin object URLs are
        # non-network reads for the native PNG preview/download. The data
        # is additionally checked as actual PNG/JSON by Python below.
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):
            try:
                proof=req.frame.evaluate("u=>window.plotBlobProof?.(u)",u)
                if not req.is_navigation_request() and req.frame==p.main_frame and proof and proof["valid"] and req.resource_type in {"image","other","xhr"}:
                    local.append((proof["type"],proof["size"],req.resource_type));return route.continue_()
            except Exception:pass
            outside.append("unverified local object");return route.abort()
        if not u.startswith(origin+"/"):outside.append("external");return route.abort()
        if degraded and u==origin+CORE_URL:return route.fulfill(status=503,body="Synthetic unavailable plot core")
        if req.method=="POST":
            if u.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and u.endswith("/api/chat") and req.post_data_json.get("message")=="Explain how to plot functions":ordinary.append("explicit ordinary mock")
            else:sent.append(u.removeprefix(origin));return route.abort()
        if hold[0] and req.method=="GET" and u.endswith("/api/session"):
            hold[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    if not guest:
        prior={o for o,_ in srv.accounts.workspaces_snapshot()}
        r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic plot fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
        assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename))
    p.add_init_script(r"""(()=>{
      window.plotWorkers={created:0,terminated:0};window.plotReads=0;window.plotVisible=0;
      const Real=window.Worker,raw=Blob.prototype.arrayBuffer;
      window.actualPlotSource=async f=>Array.from(new Uint8Array(await raw.call(f)));
      for(const key of ["arrayBuffer","text","stream"]){const original=Blob.prototype[key];if(original)Blob.prototype[key]=function(...args){if(this instanceof File)plotReads++;return original.apply(this,args);};}
      for(const key of ["readAsArrayBuffer","readAsDataURL","readAsText","readAsBinaryString"]){const original=FileReader.prototype[key];if(original)FileReader.prototype[key]=function(...args){if(args[0] instanceof File)plotReads++;return original.apply(this,args);};}
      window.Worker=class extends Real{constructor(...args){super(...args);this.plot=String(args[0]).includes('/plot-device/worker-');if(this.plot){plotWorkers.created++;this.addEventListener('message',e=>{
       if(window.plotAlter&&e.data?.ok===true){window.plotAlter=false;e.data.data.points[50].y='99';}
      });}}terminate(){if(this.plot){this.plot=false;plotWorkers.terminated++;}return super.terminate();}};
      const create=URL.createObjectURL,revoke=URL.revokeObjectURL,issued=new Map();window.plotBlobs=new Set();
      URL.createObjectURL=function(blob){const url=Reflect.apply(create,this,arguments);
        if(document.querySelector('.polynomial-plot-dialog[open]')&&blob instanceof Blob){
          issued.set(url,{blob,type:blob.type,size:blob.size});plotBlobs.add(url);}
        return url;};
      URL.revokeObjectURL=function(url){issued.delete(url);plotBlobs.delete(url);return Reflect.apply(revoke,this,arguments);};
      window.plotBlobProof=async url=>{
        const v=issued.get(url);if(!v)return null;const a=new Uint8Array(await raw.call(v.blob));let valid=false;
        if(v.type==='image/png'&&a.length>=33&&a.length<=2097152){const d=new DataView(a.buffer);valid=d.getUint32(0)===0x89504e47&&d.getUint32(4)===0x0d0a1a0a&&d.getUint32(16)===1024&&d.getUint32(20)===640;}
        if(v.type==='application/json'&&a.length<=131072){try{const j=JSON.parse(new TextDecoder().decode(a));valid=j.sampled===true&&j.exact?.points?.length===101;}catch{}}
        return {valid,type:v.type,size:v.size};};
      const attr=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');
      Object.defineProperty(HTMLElement.prototype,'hidden',{...attr,set(v){if(this.matches?.('.polynomial-plot-dialog > section')&&v===false)plotVisible++;return attr.set.call(this,v);}});
    })()""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof polynomialPlotDraftRoute==='function'")
    if degraded:assert p.evaluate("()=>typeof PlotMath==='undefined'")
    else:assert p.evaluate("()=>typeof PlotMath.compute==='function'")
    assert p.evaluate("()=>chatReady") is ready
    if not guest:[(owner,workspace)]=[(o,x) for o,x in srv.accounts.workspaces_snapshot() if o not in prior]
    tap=lambda l:l.tap() if touch else l.click()
    field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#"+RECIPIENT)
    d=p.get_by_role("dialog",name="Review polynomial plot on device",exact=True)
    verified=d.get_by_text("Verified 101 exact plot points",exact=True);status=d.get_by_role("status")
    def clean():
        expect(d).to_have_count(0,timeout=15000)
        p.wait_for_function("()=>plotWorkers.created===plotWorkers.terminated&&plotBlobs.size===0",timeout=15000)
    def close():tap(d.get_by_role("button",name="Cancel",exact=True));clean()
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def begin(q):
        field.fill(q);expect(hint).to_have_text(VALID);expect(send).to_have_attribute("aria-describedby",RECIPIENT);expect(send).to_be_enabled()
        tap(send);expect(d).to_be_visible();expect(field).to_have_value(q);fits()
    def review():
        expect(verified).to_be_visible(timeout=30000)
        assert d.locator("img").evaluate("i=>i.complete&&i.naturalWidth===1024&&i.naturalHeight===640")
        expect(d.locator("tbody tr")).to_have_count(101);fits()
    def output(q,expr,lo,hi,tamil=False):
        begin(q);review();out={}
        for ext in ("PNG","JSON"):
            with p.expect_download(timeout=20000) as event:tap(d.get_by_role("button",name="Download "+ext,exact=True))
            dl=event.value;assert dl.suggested_filename=="polynomial-plot."+ext.lower(),dl.suggested_filename
            out[ext]=Path(dl.path()).read_bytes();expect(status).to_contain_text("Original chat draft unchanged")
        report=check_outputs(q,expr,lo,hi,tamil,out["PNG"],out["JSON"])
        assert report["png"]["sha256"] in d.inner_text()
        assert d.locator("tbody tr").all_text_contents()==["".join(map(str,(a["index"],a["x"],a["y"]))) for a in report["exact"]["points"]]
        expect(field).to_have_value(q);close()
    def refuse(q,notice=REFUSAL):
        field.fill(q);expect(hint).to_have_text(notice);expect(send).to_have_attribute("aria-describedby",RECIPIENT);expect(send).to_be_enabled()
        before=p.evaluate("()=>[plotReads,plotWorkers.created]");tap(send)
        expect(p.locator("#turn-status")).to_contain_text("draft is retained");expect(field).to_have_value(q);expect(d).to_have_count(0)
        assert p.evaluate("()=>[plotReads,plotWorkers.created]")==before and not sent
    if guest or degraded:
        notice="Private polynomial plot unavailable. Reload before using it. Nothing uploaded." if degraded else REFUSAL
        for q in (EN,TA):refuse(q,notice)
        if degraded:
            p.locator("#attachments").set_input_files({"name":"test.csv","mimeType":"text/csv","buffer":RAW})
            refuse(EN,notice);assert p.evaluate("async()=>actualPlotSource(selectedFiles[0])")==list(RAW)
            p.evaluate("()=>clearAttachments()")
        field.fill(ORDINARY[1]);expect(hint).to_be_hidden();expect(send).to_be_disabled()
        assert not downloads and not sent and not outside and not errors
        c.close();print(f"PASS {browser.browser_type.name} {w} {'unavailable core' if degraded else 'accountless'}: explicit local refusal and ordinary route preserved, zero output/file read/provider",flush=True);return
    initial=p.evaluate("()=>[activeThreadId,visibleMessages.length]")
    output(" \n"+EN+" \n","2x^2 - 3x + 1",F(-5),F(5))
    output(TA,"x^2",F(-2),F(2),True)
    if w==1363 or ready:
        output("Plot y = (1/2)x - 1/3 from x = -1/2 to 1/2","(1/2)x - 1/3",F(-1,2),F(1,2))
        output("Plot y = 0 from x = 0 to 2","0",F(0),F(2))
    if ready:
        p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
        assert p.evaluate("()=>sharedDemoSelected()")
        output("Plot y = -2 from x = -2 to 2","-2",F(-2),F(2))
        p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    for q in BAD:refuse(q)
    p.locator("#attachments").set_input_files({"name":"test.csv","mimeType":"text/csv","buffer":RAW})
    refuse(EN);assert p.evaluate("async()=>actualPlotSource(selectedFiles[0])")==list(RAW)
    field.fill("Create a line chart of \"Revenue\" by \"Month\" from this CSV");expect(send).to_have_attribute("aria-describedby","line-chart-recipient-description")
    p.evaluate("()=>clearAttachments()")
    for q in ORDINARY:
        field.fill(q);expect(hint).to_be_hidden();expect(send).not_to_have_attribute("aria-describedby",RECIPIENT)
    assert p.evaluate("()=>[activeThreadId,visibleMessages.length]")==initial
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'&&!input.disabled")
    refuse(EN)
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    if ready:
        field.fill(ORDINARY[1]);tap(send);p.wait_for_function("()=>!activeSendingTurn()&&visibleMessages.at(-1)?.content==='Mock reply: Explain how to plot functions'")
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
        assert ordinary==["explicit ordinary mock"]
    # Controlled worker result mismatch must not receive a verified review.
    p.evaluate("()=>window.plotAlter=true");begin(EN);expect(status).to_contain_text("verification mismatch",timeout=20000);expect(verified).to_be_hidden();close()
    # Real final export confirmation pending: cancel and no download.
    begin(EN);review();before=len(downloads);hold[0]=True;tap(d.get_by_role("button",name="Download JSON",exact=True))
    until=monotonic()+8
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1;close()
    try:held.pop().continue_()
    except Exception:pass
    assert len(downloads)==before
    if w==390:
        token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session")
        task=pending_task(workspace,owner,digest(token));target=task["threadId"]
        p.evaluate("id=>switchThread(id)",target);p.wait_for_function("()=>delegatedTaskPending()")
        p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN)
        expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(d).to_have_count(0)
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
        output(EN,"2x^2 - 3x + 1",F(-5),F(5))
        assert workspace.delegated_tasks.status(target)["state"]=="queued"
        workspace.delegated_tasks.control("cancel",task["id"],0,lambda:True)
        p.evaluate("id=>switchThread(id)",target);p.wait_for_function("id=>activeThreadId===id&&!delegatedTaskPending()&&!input.disabled",arg=target)
        output(TA,"x^2",F(-2),F(2),True)
        # New synthetic owner replaces real cookie while final session
        # confirmation is held, after actual native PNG decoding hidden.
        hold[0]=True;prior_visible=p.evaluate("()=>plotVisible");begin(EN)
        until=monotonic()+10
        while not held and monotonic()<until:p.wait_for_timeout(20)
        assert len(held)==1;expect(verified).to_be_hidden();assert d.locator("img").evaluate("i=>i.naturalWidth===1024")
        before=len(downloads);other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other synthetic owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok;c.add_cookies(other.cookies());held.pop().continue_();clean()
            assert p.evaluate("()=>plotVisible")==prior_visible and len(downloads)==before
        finally:other.close()
    assert not outside and not sent and not errors,(outside,sent,errors,local)
    assert p.evaluate("()=>plotWorkers.created===plotWorkers.terminated&&plotBlobs.size===0")
    c.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: exact 101 point table/JSON and real sampled PNG pixels, Tamil/EN/rational, draft/no history, scope/cancel, zero provider/upload/external.",flush=True)

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        widths={int(x) for x in os.getenv("PLOT_WIDTHS","1363,390,320").split(",")}
        for engine in os.getenv("PLOT_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    adapter=Adapter(ready);srv.accounts=Accounts(Path(tmp)/(engine+("-ready" if ready else "-keyless")),lambda path:Chat(path,adapter));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(390,844,True)] if ready else [(1363,936,False),(390,844,True),(320,640,True)]):
                            if w in widths:exercise(browser,srv,origin,w,h,touch,ready)
                        if not ready and 390 in widths:exercise(browser,srv,origin,390,844,True,False,degraded=True)
                        assert len(adapter.calls)==int(ready and 390 in widths),(adapter.calls,ready)
                    finally:srv.shutdown();srv.server_close()
                if engine=="chromium" and 1363 in widths:
                    adapter=Adapter(False)
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=Chat(Path(tmp)/"accountless.sqlite3",adapter),transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:exercise(browser,srv,origin,1363,936,False,False,guest=True);assert not adapter.calls
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()
if __name__=="__main__":main()
