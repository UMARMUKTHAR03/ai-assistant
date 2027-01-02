"""Real complete grouped table reports through the ordinary composer."""
import hashlib,json,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.table_device import GROUP_URL
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_table_group_device import HEADER,ROWS,CSV,TSV,EN,TWO,TA,encoded,op,oracle,verify

DEVICE="Review the complete grouped table on this device. No model or upload."
MISSING="Choose one local CSV or TSV for a grouped report. No model needed."
REFUSE="Use one exact private group-summary command. Nothing uploaded."
def file(name,raw):
    return {"name":name,"mimeType":"text/tab-separated-values" if name.endswith(".tsv") else "text/csv","buffer":raw}
class GroupQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==GROUP_URL:self.server.group_http.append(int(code))
        return super().send_response(code,message)
def observe(page):
    page.add_init_script(r"""(()=>{
      const Real=window.Worker;window.groupWorkers={created:0,terminated:0};window.groupResult=null;
      window.Worker=class extends Real{
       constructor(...a){super(...a);this.group=String(a[0]).includes('/table-device/')&&String(a[0]).includes('/group-');
        if(this.group){groupWorkers.created++;this.addEventListener('message',e=>{if(e.data?.ok===true){
           const r=e.data.data,meta={...r};delete meta.output;groupResult={...JSON.parse(JSON.stringify(meta)),output:r.output.slice(0)};
           if(window.groupTamper==='source'){window.groupTamper=null;r.sourceRows[0][3]='different original note';}
           else if(window.groupTamper==='count'){window.groupTamper=null;r.groups[0].count+=1;}
           else if(window.groupTamper==='map'){window.groupTamper=null;r.groups[0].records[0]=999;}
           else if(window.groupTamper==='bytes'){window.groupTamper=null;new Uint8Array(r.output)[0]^=1;}
        }});}}
       terminate(){if(this.group){this.group=false;groupWorkers.terminated++;}return super.terminate();}
      };
      const make=URL.createObjectURL,revoke=URL.revokeObjectURL,issued=new Map();window.groupBlobs=new Set();
      URL.createObjectURL=function(blob){
       const url=Reflect.apply(make,this,arguments);
       if(blob instanceof Blob&&groupResult&&blob.size===groupResult.outputSize&&['text/csv;charset=utf-8','text/tab-separated-values;charset=utf-8'].includes(blob.type)){
         const sha=groupResult.outputSha256;groupBlobs.add(url);
         issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>Array.from(new Uint8Array(h),x=>x.toString(16).padStart(2,'0')).join('')===sha).catch(()=>false));}
       return url;
      };
      URL.revokeObjectURL=u=>{groupBlobs.delete(u);return revoke.call(URL,u);};
      window.groupVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;try{return await Promise.race([issued.get(url),new Promise(r=>tm=setTimeout(()=>r(false),2000))]);}finally{clearTimeout(tm);}};
    })()""")
def verify_review(page,modal,raw,fmt,operation,tap,download=True):
    expect(modal.get_by_text("Verified grouped table summary",exact=True)).to_be_visible(timeout=30000)
    observed=page.evaluate("()=>({data:{...groupResult,output:undefined},output:Array.from(new Uint8Array(groupResult.output))})")
    v=observed["data"];out=bytes(observed["output"]);groups=verify(raw,fmt,operation,v,out)
    header,rows,_,output_header,grid=oracle(raw,fmt,operation)
    assert v["source"]["sha256"] in modal.inner_text() and v["outputSha256"] in modal.inner_text()
    assert f"{len(groups)} complete groups" in modal.inner_text()
    tables=modal.locator(".table-dedup-scroll");assert tables.count()==2
    dest={n:i+2 for i,g in enumerate(groups) for n in g["records"]}
    source=[[str(i+2),str(dest[i+2]),*row] for i,row in enumerate(rows)]
    output=[[str(i+2),", ".join(map(str,g["records"])),*row] for i,(row,g) in enumerate(zip(grid,groups))]
    def paginate(table,label,expected):
        nxt=modal.get_by_role("button",name="Next 10 "+label,exact=True);prev=modal.get_by_role("button",name="Previous 10 "+label,exact=True)
        expect(prev).to_be_disabled();all_rows=[]
        while True:
            count=table.locator("tbody tr").count();assert count<=10
            for i in range(count):all_rows.append([json.loads(x) for x in table.locator("tbody tr").nth(i).locator("td").all_text_contents()])
            if nxt.is_disabled():break
            tap(nxt)
        assert all_rows==expected,(label,len(all_rows),len(expected))
        while prev.is_enabled():tap(prev)
    paginate(tables.nth(0),"source records",source);paginate(tables.nth(1),"output groups",output)
    assert not modal.locator("img,iframe,object,script").count()
    if download:
        with page.expect_download() as got:tap(modal.get_by_role("button",name="Download grouped summary",exact=True))
        d=got.value;assert d.suggested_filename==f"grouped-summary.{fmt}";b=d.path().read_bytes();assert b==out;verify(raw,fmt,operation,v,b)
    return v
def exercise(browser,server,origin,w,ready):
    touch=w<=390;ctx=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];ordinary=[];allow=[False];held=[];delay=[False];assets=[];asset_start=len(server.group_http)
    def guard(route):
        req=route.request;u=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):
            try:valid=req.frame.evaluate("url=>window.groupVerifiedBlob?.(url)",u) is True
            except Exception:valid=False
            if valid:return route.continue_()
            outside.append("unverified local blob");return route.abort()
        if not u.startswith(origin+"/"):outside.append("outside");return route.abort()
        if req.method=="POST":
            if u.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and allow[0] and u.endswith("/api/attachments"):
                allow[0]=False;ordinary.append("ordinary attachment initiation");return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked before transmission."}))
            else:sent.append(u.removeprefix(origin));return route.abort()
        if req.method=="GET" and u.endswith(GROUP_URL):assets.append(u)
        if req.method=="GET" and u.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    ctx.route("**/*",guard);prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic group summary fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));observe(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&tableTransformAllowed()&&typeof tableGroupDraftRoute==='function'")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");picker=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#table-transform-recipient-description")
    modal=p.get_by_role("dialog",name="Summarize grouped table on device",exact=True);choose=modal.get_by_label("Choose local CSV or TSV",exact=True)
    status=modal.get_by_role("status");start=modal.get_by_role("button",name="Review group summary",exact=True);review=modal.get_by_text("Verified grouped table summary",exact=True)
    download=modal.get_by_role("button",name="Download grouped summary",exact=True,include_hidden=True)
    tap=lambda l:l.tap() if touch else l.click()
    def fits():assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    def close():
        tap(modal.get_by_role("button",name="Cancel",exact=True));expect(modal).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>groupWorkers.created===groupWorkers.terminated&&groupBlobs.size===0")
    def clear():p.evaluate("()=>clearAttachments()");field.fill("")
    def begin(q,src=None,fmt="csv"):
        if src is not None:picker.set_input_files(file("selected."+fmt,src))
        field.fill(q);expect(hint).to_have_text(DEVICE if src is not None else MISSING);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","table-transform-recipient-description")
        tap(send);expect(modal).to_be_visible();expect(field).to_have_value(q);fits()
    def original(raw):
        assert p.evaluate("async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('')")==hashlib.sha256(raw).hexdigest()
    if ready:p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
    begin(EN,CSV);verify_review(p,modal,CSV,"csv",op("Department"),tap);original(CSV);close();clear()
    if ready:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    begin(TA,None,"tsv");choose.set_input_files(file("தமிழ்.tsv",TSV));tap(start);verify_review(p,modal,TSV,"tsv",op("Department","Region"),tap);close();clear()
    begin(TWO,CSV);verify_review(p,modal,CSV,"csv",op("Department","Region"),tap);original(CSV);close();clear()
    header=encoded(HEADER,[])
    begin(EN,header);verify_review(p,modal,header,"csv",op("Department"),tap);original(header);close();clear()
    if w==390:
        for path in ("paste","drop"):
            p.evaluate("""([path,raw])=>{const dt=new DataTransfer();dt.items.add(new File([new Uint8Array(raw)],'source.csv',{type:'text/csv'}));const e=new Event(path,{bubbles:true,cancelable:true});Object.defineProperty(e,path==='drop'?'dataTransfer':'clipboardData',{value:dt});(path==='drop'?chatRootEl:input).dispatchEvent(e);}""",[path,list(CSV)])
            field.fill(EN);expect(hint).to_have_text(DEVICE);tap(send);expect(modal).to_be_visible();verify_review(p,modal,CSV,"csv",op("Department"),tap);original(CSV);close();clear()
    expected=6 if w==390 else 4
    assert len(downloads)==expected and assets and all(u==origin+GROUP_URL for u in assets)
    for q,raw in ((EN,encoded(HEADER,[["A","B","1",""],["C","D","oops",""]])),(EN,encoded(HEADER,[["A","B"," 2",""]])),
                  (EN,encoded(HEADER,[["A","B","1","=formula-like"]])),(EN,encoded(HEADER,[["A","B","999999999999.999999",""],["A","B","1",""]])),
                  (EN,b'h\n"unclosed'),('Group this CSV by "Missing" and summarize "Amount"',CSV)):
        begin(q);choose.set_input_files(file("bad.csv",raw));tap(start);expect(status).to_contain_text("No copy downloaded",timeout=30000)
        expect(review).to_be_hidden();expect(download).to_be_disabled();close();clear()
    picker.set_input_files(file("source.csv",CSV))
    p.evaluate("""()=>{window.groupReads=0;window.groupRestore=[];for(const [obj,keys] of [[FileReader.prototype,['readAsArrayBuffer','readAsText','readAsDataURL']],[Blob.prototype,['arrayBuffer','text','stream']]])for(const k of keys){const old=obj[k];if(typeof old!=='function')continue;groupRestore.push(()=>obj[k]=old);obj[k]=function(...args){if(this instanceof File||args[0] instanceof File)groupReads++;return old.apply(this,args);};}}""")
    count=p.evaluate("()=>groupWorkers.created")
    for q in ('Group this CSV by Department and summarize Amount','Group this CSV by "Department", "Department" and summarize "Amount"',
              'Group this CSV by "Amount" and summarize "Amount"','Group this CSV by "Department" and summarize "Amount", then create a chart',
              'Summarize this CSV by Department','Group this TSV by "Department" and summarize "Amount"'):
        field.fill(q);expect(hint).to_have_text(REFUSE);expect(send).to_be_enabled();tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);expect(field).to_have_value(q)
    assert p.evaluate("()=>groupReads")==0 and p.evaluate("()=>groupWorkers.created")==count and not sent
    p.evaluate("()=>groupRestore.forEach(f=>f())");original(CSV)
    for q in ("How do I group CSV rows?","Group my contacts by city","Analyze this table","Remove duplicate rows from this CSV"):
        field.fill(q);expect(hint).to_be_hidden()
    field.fill("What is in this CSV?");expect(hint).to_be_hidden()
    if ready:
        allow[0]=True;tap(send);expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked");p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert len(ordinary)==1 and not allow[0];original(CSV)
    else:expect(send).to_be_disabled()
    clear()
    p.evaluate("()=>{selectedFiles=[new File(['fixture'],'saved.csv')];renderAttachments();syncSendButton()}")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    for bad in (("source","complete original-value review changed"),("count","Invalid verified group summary"),("map","Invalid verified group summary"),("bytes","Invalid verified group summary")):
        begin(EN);choose.set_input_files(file("controlled.csv",CSV));p.evaluate("x=>window.groupTamper=x",bad[0]);tap(start);expect(status).to_contain_text(bad[1],timeout=30000);expect(review).to_be_hidden();close();clear()
    # Verified output stays local; a fresh same-length changed source denies explicit export.
    begin(EN);choose.set_input_files(file("changed.csv",CSV));tap(start);verify_review(p,modal,CSV,"csv",op("Department"),tap,False)
    p.evaluate("""()=>{window.groupNative=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){return groupNative.call(this,f.name==='changed.csv'?new Blob([new Uint8Array(f.size)]):f);}}""")
    tap(download);expect(status).to_contain_text("selected table or complete original-value review changed");expect(review).to_be_hidden();p.evaluate("()=>FileReader.prototype.readAsArrayBuffer=groupNative");close();clear()
    # Hold actual second source read, cancel, never display review on late completion.
    begin(EN);choose.set_input_files(file("held.csv",CSV))
    p.evaluate("""()=>{window.groupNative=FileReader.prototype.readAsArrayBuffer;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.csv'&&++n===2){window.groupHeld={reader:this,file:f};return;}return groupNative.call(this,f);};}""")
    tap(start);p.wait_for_function("()=>!!window.groupHeld");expect(review).to_be_hidden();close()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=groupNative;try{groupNative.call(groupHeld.reader,groupHeld.file)}catch{}delete window.groupHeld}");assert len(downloads)==expected;clear()
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
    assert p.evaluate("q=>routeDeviceTableGroup(q,[])",EN);expect(modal).to_have_count(0)
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableTransformAllowed()")
    token=next(x["value"] for x in ctx.cookies() if x["name"]=="bot_session");task=pending_task(workspace,owner,digest(token));p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    count=p.evaluate("()=>groupWorkers.created");p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0);assert p.evaluate("()=>groupWorkers.created")==count
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableTransformAllowed()");clear()
    # Late real session replacement must never reveal or export a stale review.
    begin(EN);choose.set_input_files(file("account.csv",CSV))
    p.evaluate("""()=>{const node=document.querySelector('.table-group-dialog > section'),hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');
       window.groupReveals=0;Object.defineProperty(node,'hidden',{get(){return hp.get.call(this)},set(v){if(v===false)groupReveals++;return hp.set.call(this,v)}});
       window.groupNative=FileReader.prototype.readAsArrayBuffer;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='account.csv'&&++n===2){window.groupHeld={reader:this,file:f};return;}return groupNative.call(this,f);};}""")
    tap(start);p.wait_for_function("()=>!!window.groupHeld");expect(review).to_be_hidden();delay[0]=True;p.evaluate("()=>groupNative.call(groupHeld.reader,groupHeld.file)")
    until=monotonic()+10
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    other=browser.new_context()
    try:
        r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
        ctx.add_cookies(other.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000);assert p.evaluate("()=>groupReveals===0")
    finally:other.close()
    p.wait_for_function("()=>groupWorkers.created===groupWorkers.terminated&&groupBlobs.size===0")
    assert len(downloads)==expected and workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    assert not outside and not sent and not errors and len(ordinary)==int(ready),(outside,sent,errors,ordinary)
    assert server.group_http[asset_start:] and all(code==200 for code in server.group_http[asset_start:])
    ctx.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: actual complete grouped table, EN/TA, one/two keys, all groups/{expected} real exact CSV/TSV copies, complete source links, review/session/Cancel/pending/ordinary gates, zero private upload/provider",flush=True)

def unavailable_case(browser,origin,ready,mode):
    """Genuine regular composer with the optional controller unavailable."""
    ctx=browser.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,service_workers="block")
    outside=[];sent=[];ordinary=[];assets=[];responses=[];errors=[];intercept=[False]
    expected=503 if mode=="503" else 200
    def guard(route):
        req=route.request;u=req.url
        if not u.startswith(origin+"/"):outside.append("outside");return route.abort()
        if u==origin+"/table-group-tools.js":
            assets.append((req.method,req.resource_type,req.is_navigation_request(),expected))
            if mode=="503":return route.fulfill(status=503,body="Synthetic unavailable")
            return route.fulfill(status=200,content_type="text/javascript",body="window.tableGroupDraftRoute=7;")
        if req.method=="POST":
            if u.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and intercept[0] and u.endswith("/api/attachments"):
                intercept[0]=False;ordinary.append("ordinary attachment initiation");return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked before transmission."}))
            else:sent.append(u.removeprefix(origin));return route.abort()
        return route.continue_()
    ctx.route("**/*",guard)
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic unavailable group fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    p.on("response",lambda resp:responses.append((resp.status,resp.request.resource_type)) if resp.url==origin+"/table-group-tools.js" else None)
    p.add_init_script("""(()=>{
      window.groupUnavailableReads=0;window.groupUnavailableWorkers=0;
      const raw=Blob.prototype.arrayBuffer;window.actualGroupSource=async f=>Array.from(new Uint8Array(await raw.call(f)));
      for(const k of ['arrayBuffer','text','stream']){const old=Blob.prototype[k];if(old)Blob.prototype[k]=function(...a){if(this instanceof File)groupUnavailableReads++;return old.apply(this,a);};}
      for(const k of ['readAsArrayBuffer','readAsDataURL','readAsText','readAsBinaryString']){const old=FileReader.prototype[k];if(old)FileReader.prototype[k]=function(...a){if(a[0] instanceof File)groupUnavailableReads++;return old.apply(this,a);};}
      const Real=window.Worker;window.Worker=class extends Real{constructor(...args){super(...args);groupUnavailableWorkers++;}};
    })()""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_load_state("load",timeout=10000)
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof routeDeviceTableAnalysis==='function'&&!groupControllerAvailable()")
    shape=p.evaluate("url=>Array.from(document.scripts).filter(s=>s.src===url).map(s=>({src:s.getAttribute('src'),defer:s.defer,async:s.async}))",origin+"/table-group-tools.js")
    count=len(assets);allowed_counts=(1,2) if browser.browser_type.name=="webkit" and mode=="503" else (1,)
    boot=p.evaluate("()=>({ready:chatReady,statusResolved:workspaceStatusResolved,draft:typeof window.tableGroupDraftRoute,route:typeof window.routeDeviceTableGroup})")
    diagnostic={"boot":boot,"shape":shape,"requests":assets,"responses":responses,"errors":errors}
    assert boot=={"ready":ready,"statusResolved":True,"draft":"undefined" if mode=="503" else "number","route":"undefined"},diagnostic
    assert shape==[{"src":"/table-group-tools.js","defer":True,"async":False}] and count in allowed_counts,diagnostic
    assert assets==[("GET","script",False,expected)]*count and responses==[(expected,"script")]*count,diagnostic
    field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#private-file-refusal-description");picker=p.locator("#attachments")
    # Earlier ordinary table analysis remains available with selected source.
    picker.set_input_files(file("source.csv",CSV));field.fill("Analyze this CSV")
    expect(hint).to_be_hidden();expect(send).to_have_attribute("aria-describedby","table-recipient-description");send.tap()
    modal=p.get_by_role("dialog",name="Analyze table on device",exact=True);expect(modal).to_be_visible();modal.get_by_role("button",name="Cancel",exact=True).tap();expect(modal).to_have_count(0);p.evaluate("()=>clearAttachments()")
    for q,name,raw in ((EN,"source.csv",CSV),(TWO,"source.csv",CSV),(TA,"source.tsv",TSV)):
        picker.set_input_files(file(name,raw));field.fill(q)
        expect(hint).to_have_text("Group summary unavailable. Reload before preparing this local table. Nothing uploaded or sent to a model.")
        expect(send).to_have_attribute("aria-describedby","private-file-refusal-description");expect(send).to_be_enabled();send.tap()
        expect(p.locator("#turn-status")).to_have_text("Group summary unavailable. Reload before preparing this local table. No file or chat sent; your draft and files are retained.")
        expect(field).to_have_value(q);assert p.evaluate("()=>selectedFiles.map(f=>f.name)")==[name]
        assert p.evaluate("async()=>actualGroupSource(selectedFiles[0])")==list(raw)
        assert p.evaluate("()=>[groupUnavailableReads,groupUnavailableWorkers]")==[0,0] and not sent and not outside
        p.evaluate("()=>clearAttachments()")
    picker.set_input_files(file("source.csv",CSV))
    for q in ("How do I group CSV rows?","Summarize this CSV","Group my contacts by city","What is in this CSV?"):
        field.fill(q);expect(hint).to_be_hidden()
    if ready:
        intercept[0]=True;send.tap();expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked");p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert ordinary==["ordinary attachment initiation"] and not intercept[0]
    else:expect(send).to_be_disabled()
    assert p.evaluate("async()=>actualGroupSource(selectedFiles[0])")==list(CSV)
    assert not errors and not sent and not outside and assets==[("GET","script",False,expected)]*count and responses==[(expected,"script")]*count,diagnostic
    ctx.close();print(f"PASS {browser.browser_type.name} ready={ready} group controller {mode}: actual exact EN/TA local refusal, zero selected reads/worker/POST, previous table and ordinary routes intact",flush=True)

def main():
    widths={int(x) for x in os.getenv("GROUP_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("GROUP_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and 390 not in widths:continue
                    adapter=Adapter(ready);root=Path(tmp)/(engine+("-ready" if ready else "-keyless"))
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(GroupQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False;server.group_http=[]
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        for w in ([390] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,server,origin,w,ready)
                        if 390 in widths:
                            for mode in ("503","noncallable"):unavailable_case(browser,origin,ready,mode)
                        assert not adapter.calls,adapter.calls
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
