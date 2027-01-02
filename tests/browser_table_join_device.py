"""Actual private local unique-key joins: synthetic accounts and files only."""
import hashlib,json,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.table_device import JOIN_URL
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_sky_local_tool_preview import pending_task
from tests.test_table_join_device import A,B,T1,T2,EN,INNER,TA,TA_LEFT,op,oracle,verify,encoded,AH,BH
from tests.browser_table_combine_device import file
DEVICE="On-device unique-key table join. No model or upload."
MISSING="Choose two local CSV or two TSV files for a unique-key join. No model needed."
REFUSE="Use one exact left or inner join with a quoted key and two same-format tables. Nothing uploaded."
class JoinQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==JOIN_URL:self.server.join_http.append(int(code))
        return super().send_response(code,message)
def observe(p):
    p.add_init_script(r"""(()=>{
      const Real=window.Worker;window.joinWorkers={created:0,terminated:0};window.joinResult=null;
      window.Worker=class extends Real{constructor(...a){super(...a);this.join=String(a[0]).includes('/join-');
        if(this.join){joinWorkers.created++;this.addEventListener('message',e=>{
          if(e.data?.ok===true&&e.data.action==='join'){
            joinResult=e.data.data;
            if(window.joinTamper==='unused-label'){window.joinTamper=null;joinResult.sources[1].rows[3][2]='wrong unused row label';}
            else if(window.joinTamper==='pair'){window.joinTamper=null;joinResult.pairs[0].leftRecord=99;}
            else if(window.joinTamper==='bytes'){window.joinTamper=null;new Uint8Array(joinResult.output)[0]^=1;}
          }
        });}}
        terminate(){if(this.join){this.join=false;joinWorkers.terminated++;}return super.terminate();}};
      const make=URL.createObjectURL,revoke=URL.revokeObjectURL,issued=new Map();window.joinBlobs=new Set();
      URL.createObjectURL=function(blob){
        const url=Reflect.apply(make,this,arguments);
        if(blob instanceof Blob&&/^text\/(?:csv|tab-separated-values)/.test(blob.type)&&joinResult&&blob.size===joinResult.outputSize){
          joinBlobs.add(url);const sha=joinResult.outputSha256;
          issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>Array.from(new Uint8Array(h),x=>x.toString(16).padStart(2,'0')).join('')===sha).catch(()=>false));
        }return url;
      };
      URL.revokeObjectURL=u=>{joinBlobs.delete(u);return revoke.call(URL,u);};
      window.joinVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;try{return await Promise.race([issued.get(url),new Promise(r=>tm=setTimeout(()=>r(false),2000))]);}finally{clearTimeout(tm);}};
    })()""")
def exercise(browser,server,origin,w,ready):
    touch=w<=390
    c=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];ordinary=[];allow=[False];held=[];delay=[False];asset_start=len(server.join_http);assets=[]
    def guard(route):
        req=route.request;url=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",url):
            try:valid=not req.is_navigation_request() and req.frame.evaluate("url=>window.joinVerifiedBlob?.(url)",url) is True
            except Exception:valid=False
            if valid:return route.continue_()
            outside.append("unverified local blob");return route.abort()
        if not url.startswith(origin+"/"):outside.append("outside");return route.abort()
        if req.method=="POST":
            if url.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and allow[0] and url.endswith("/api/attachments"):
                allow[0]=False;ordinary.append("ordinary attachment initiation");return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked before transmission."}))
            else:sent.append(url.removeprefix(origin));return route.abort()
        if req.method=="GET" and url.endswith(JOIN_URL):assets.append(url)
        if req.method=="GET" and url.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic join fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));observe(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&tableCombineAllowed()&&typeof tableJoinDraftRoute==='function'")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");attach=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True)
    hint=p.locator("#table-combine-recipient-description");fallback=p.locator("#private-file-refusal-description")
    modal=p.get_by_role("dialog",name="Join tables on device",exact=True)
    start=modal.get_by_role("button",name="Join",exact=True);verified=modal.get_by_text("Verified joined copy",exact=True)
    download=modal.get_by_role("button",name="Download joined table",exact=True,include_hidden=True);status=modal.get_by_role("status")
    tap=lambda loc:loc.tap() if touch else loc.click()
    def fits():
        assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    def clear():p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    def close(action=None):
        (action or (lambda:tap(modal.get_by_role("button",name="Cancel",exact=True))))()
        expect(modal).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>joinWorkers.created===joinWorkers.terminated&&joinBlobs.size===0",timeout=10000)
    def begin(q,desc=MISSING):
        field.fill(q);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","table-combine-recipient-description")
        expect(fallback).to_be_hidden();tap(send);expect(modal).to_be_visible();expect(field).to_have_value(q);fits()
    def choose(i,raw,fmt="csv",name=None):
        modal.get_by_label(f"Choose Source {i} file",exact=True).set_input_files(file(name or f"source-{i}.{fmt}",raw))
    def run():
        tap(start);expect(verified).to_be_visible(timeout=25000);expect(download).to_be_enabled();fits()
    def actual(raws,fmt,operation):
        h,rows,pairs,miss,unused,matched=oracle(raws,fmt,operation)
        v=p.evaluate("()=>({...joinResult,output:undefined})")
        assert all(hashlib.sha256(raw).hexdigest() in modal.inner_text() for raw in raws)
        expect(modal.get_by_text(re.compile(f"{matched} exact matches · {len(miss)} unmatched first-file rows · {len(unused)} unused second-file rows"))).to_be_visible()
        expect(modal.get_by_text("Complete joined output",exact=True)).to_be_visible()
        assert v["pairs"]==pairs and v["unmatchedLeft"]==miss and v["unusedRight"]==unused
        assert not modal.locator("img,iframe,script,object,embed").count()
        with p.expect_download(timeout=25000) as got:tap(download)
        d=got.value;assert d.suggested_filename=="joined-tables."+fmt
        verify(raws,fmt,operation,v,d.path().read_bytes())
        expect(status).to_contain_text("Both originals and your chat draft are unchanged.")
    def originals(raws):
        hashes=p.evaluate("""async()=>Promise.all(selectedFiles.map(async f=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await f.arrayBuffer())),v=>v.toString(16).padStart(2,'0')).join('')))""")
        assert hashes==[hashlib.sha256(x).hexdigest() for x in raws]
    if ready:p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
    attach.set_input_files([file("first.csv",A),file("second.csv",B)])
    q=TA_LEFT if touch else EN;begin(q,DEVICE);run();actual([A,B],"csv",op());originals([A,B]);expect(field).to_have_value(q)
    tap(modal.get_by_role("button",name="Swap source order",exact=True));expect(verified).to_be_hidden()
    run();actual([B,A],"csv",op());originals([A,B]);close();clear()
    if ready:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    begin(TA);choose(1,T1,"tsv");choose(2,T2,"tsv");run();actual([T1,T2],"tsv",op("inner"));close();assert p.evaluate("()=>selectedFiles.length")==0;clear()
    attach.set_input_files(file("empty.csv",encoded(AH,[])));begin(INNER);choose(2,B);run();actual([encoded(AH,[]),B],"csv",op("inner"));close();clear()
    if w==390:
        # Actual composer acquisition handlers, not direct assignment of
        # selectedFiles or calling marker functions. Browser DataTransfer
        # carries the same benign synthetic original bytes for both paths.
        for path in ("drop","paste"):
            p.evaluate("""([path,raws])=>{const transfer=new DataTransfer();for(let i=0;i<2;i++)transfer.items.add(new File([new Uint8Array(raws[i])],i?'second.csv':'first.csv',{type:'text/csv'}));
              const e=new Event(path,{bubbles:true,cancelable:true});Object.defineProperty(e,path==='drop'?'dataTransfer':'clipboardData',{value:transfer});
              (path==='drop'?chatRootEl:input).dispatchEvent(e);
            }""",[path,[list(A),list(B)]])
            originals([A,B]);begin(EN,DEVICE);run();actual([A,B],"csv",op());originals([A,B]);close();clear()
    expected_downloads=6 if w==390 else 4
    assert len(downloads)==expected_downloads and all(code==200 for code in server.join_http[asset_start:]) and assets
    for a,b,needle in ((encoded(AH,[["1","A","1"],["1","B","2"]]),B,"nonblank, unique"),(A,encoded(["Name","ID"],[["x","1"]]),"Joined headings must be unique"),(A,encoded(BH,[["=formula","unused",""]]),"Formula-like text")):
        begin(EN);choose(1,a);choose(2,b);tap(start);expect(status).to_contain_text(needle,timeout=20000);expect(verified).to_be_hidden();expect(download).to_be_disabled();close();clear()
    # Exact local clarification must not read any selected bytes or use the
    # ordinary attachment path. Genuine ordinary guidance remains ordinary.
    attach.set_input_files([file("first.csv",A),file("second.csv",B)])
    p.evaluate("""()=>{window.joinReads=0;window.joinRestore=[];for(const [obj,keys] of [[FileReader.prototype,['readAsArrayBuffer','readAsText','readAsDataURL']],[Blob.prototype,['arrayBuffer','text','stream']]])for(const k of keys){const old=obj[k];if(typeof old!=='function')continue;joinRestore.push(()=>obj[k]=old);obj[k]=function(...args){if(this instanceof File||args[0] instanceof File)joinReads++;return old.apply(this,args);};}}""")
    created=p.evaluate("()=>joinWorkers.created")
    for q in ('Left join these two CSV files on ID','Right join these two CSV files on "ID"','Left join these two CSV files on ""','Left join these two tables'):
        field.fill(q);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
        expect(field).to_have_value(q);expect(modal).to_have_count(0);assert p.evaluate("()=>joinWorkers.created")==created and p.evaluate("()=>joinReads")==0 and not sent
    for q in ("Join these two CSV files by ID","Join these two CSV files on ID","Join these two tables"):
        field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_visible();expect(send).to_have_attribute("aria-describedby","private-file-refusal-description");tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent")
        expect(field).to_have_value(q);expect(modal).to_have_count(0)
        assert p.evaluate("()=>joinWorkers.created")==created and p.evaluate("()=>joinReads")==0 and not sent
    p.evaluate("()=>joinRestore.forEach(fn=>fn())");originals([A,B])
    q="How do I join two CSV files?";field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_hidden()
    if ready:
        allow[0]=True;tap(send);expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked");p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert len(ordinary)==1 and not allow[0];originals([A,B])
    else:expect(send).to_be_disabled()
    clear()
    p.evaluate("()=>{selectedFiles=[new File(['ID\\n1'],'saved.csv'),new File(['ID\\n2'],'saved2.csv')];renderAttachments();syncSendButton()}")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    # The genuine selected source pair remains authoritative independently
    # of any worker label or source-row matching metadata.
    if ready:
        for tamper,needle in (("unused-label","Original table grid"),("pair","Invalid joined copy result"),("bytes","Invalid joined copy result")):
            p.evaluate("x=>window.joinTamper=x",tamper);begin(EN);choose(1,A);choose(2,B);tap(start);expect(status).to_contain_text(needle,timeout=25000)
            expect(verified).to_be_hidden();expect(download).to_be_disabled();close();clear()
        begin(EN);choose(1,A,name="changed.csv");choose(2,B);run()
        p.evaluate("""()=>{window.joinNative=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){return joinNative.call(this,f.name==='changed.csv'?new Blob([new Uint8Array(f.size)]):f);}}""")
        tap(download);expect(status).to_contain_text("selected source changed");expect(verified).to_be_hidden();p.evaluate("()=>FileReader.prototype.readAsArrayBuffer=joinNative");close();clear()
    assert len(downloads)==expected_downloads
    # Cancel an actual final source read, and ensure late data cannot reveal.
    begin(EN);choose(1,A,name="held.csv");choose(2,B)
    p.evaluate("""()=>{window.joinNative=FileReader.prototype.readAsArrayBuffer;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.csv'&&++n===2){window.joinHeld={reader:this,file:f};return;}return joinNative.call(this,f);};}""")
    tap(start);p.wait_for_function("()=>!!window.joinHeld");expect(verified).to_be_hidden();close()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=joinNative;try{joinNative.call(joinHeld.reader,joinHeld.file)}catch{}delete window.joinHeld}")
    assert len(downloads)==expected_downloads;clear()
    # Pending task and Temporary scope cannot enter the review.
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
    p.evaluate("q=>{input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))}",EN);expect(modal).to_have_count(0)
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");clear()
    token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session");task=pending_task(workspace,owner,digest(token))
    p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    created=p.evaluate("()=>joinWorkers.created")
    p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0);assert p.evaluate("()=>joinWorkers.created")==created
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableCombineAllowed()");clear()
    # Final authenticated check after both actual original rereads.
    begin(EN);choose(1,A,name="account.csv");choose(2,B)
    p.evaluate("""()=>{const row=document.querySelector('.table-combine-dialog > section'),hidden=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.joinReveals=0;
      Object.defineProperty(row,'hidden',{get(){return hidden.get.call(this)},set(v){if(v===false)joinReveals++;return hidden.set.call(this,v)}});
      const read=FileReader.prototype.readAsArrayBuffer;window.joinNative=read;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='account.csv'&&++n===2){window.joinHeld={reader:this,file:f};return;}return read.call(this,f);};}""")
    tap(start);p.wait_for_function("()=>!!window.joinHeld");expect(verified).to_be_hidden();delay[0]=True;p.evaluate("()=>joinNative.call(joinHeld.reader,joinHeld.file)")
    until=monotonic()+10
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    other=browser.new_context()
    try:
        r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
        c.add_cookies(other.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000);assert p.evaluate("()=>joinReveals===0")
    finally:other.close()
    p.wait_for_function("()=>joinWorkers.created===joinWorkers.terminated&&joinBlobs.size===0",timeout=10000)
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    assert not outside and not sent and not errors and len(downloads)==expected_downloads and len(ordinary)==int(ready),(outside,sent,errors,downloads,ordinary)
    assert all(code==200 for code in server.join_http[asset_start:])
    c.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: exact two-source CSV/TSV left/inner join, swap and complete reviewed bytes, no upload/provider, account/source/pending/Cancel/refusal fences",flush=True)
def degraded(browser,server,origin,ready):
    # One intended script element, unavailable optional controller. The
    # independently loaded refusal fallback must retain selected bytes/draft.
    c=browser.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,service_workers="block")
    outside=[];sent=[];asset=[];responses=[];errors=[]
    def guard(route):
        req=route.request
        if not req.url.startswith(origin+"/"):outside.append("outside");return route.abort()
        if req.url==origin+"/table-join-tools.js":
            asset.append((req.method,req.resource_type,req.is_navigation_request()))
            return route.fulfill(status=503,content_type="text/javascript",body="/* synthetic unavailable */")
        if req.method=="POST" and not (req.url.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}):
            sent.append(req.url.removeprefix(origin));return route.abort()
        return route.continue_()
    c.route("**/*",guard)
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic unavailable join fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("response",lambda r:responses.append((r.status,r.request.method,r.request.resource_type)) if r.url==origin+"/table-join-tools.js" else None);observe(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof privateFileMustHold==='function'&&tableCombineAllowed()")
    until=monotonic()+5
    while not responses and monotonic()<until:p.wait_for_timeout(20)
    assert p.evaluate("()=>({ready:chatReady,script:Array.from(document.scripts).filter(x=>x.getAttribute('src')==='/table-join-tools.js').length,draft:typeof tableJoinDraftRoute,route:typeof routeDeviceTableJoin})")==dict(ready=ready,script=1,draft="undefined",route="undefined")
    # A prior exact WebKit503 fixture observed two physical GET/503 pairs
    # for one logical script. Only these identical nonnavigation events are
    # allowed; Chromium remains exactly one, no app reload or new requests.
    assert 1<=len(asset)<=(2 if browser.browser_type.name=="webkit" else 1) and all(x==("GET","script",False) for x in asset) and responses==[(503,"GET","script")]*len(asset),(asset,responses)
    field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True);attach=p.locator("#attachments")
    for q,fmt,raws in ((EN,"csv",[A,B]),(TA,"tsv",[T1,T2])):
        p.evaluate("()=>clearAttachments()");attach.set_input_files([file("first."+fmt,raws[0]),file("second."+fmt,raws[1])]);field.fill(q)
        p.evaluate("""()=>{window.joinReads=0;window.joinRestore=[];for(const [obj,keys] of [[FileReader.prototype,['readAsArrayBuffer','readAsText','readAsDataURL']],[Blob.prototype,['arrayBuffer','text','stream']]])for(const k of keys){const old=obj[k];if(typeof old!=='function')continue;joinRestore.push(()=>obj[k]=old);obj[k]=function(...args){if(this instanceof File||args[0] instanceof File)joinReads++;return old.apply(this,args);};}}""")
        expect(p.locator("#private-file-refusal-description")).to_be_visible();expect(send).to_be_enabled();send.tap()
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(field).to_have_value(q)
        assert p.evaluate("()=>joinReads===0&&joinWorkers.created===0&&selectedFiles.length===2") and not sent
        p.evaluate("()=>joinRestore.forEach(fn=>fn())")
        hashes=p.evaluate("""async()=>Promise.all(selectedFiles.map(async f=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await f.arrayBuffer())),v=>v.toString(16).padStart(2,'0')).join('')))""")
        assert hashes==[hashlib.sha256(x).hexdigest() for x in raws]
    assert not outside and not sent and not errors
    c.close();print(f"PASS {browser.browser_type.name} 390 ready={ready} unavailable join controller: actual fallback held EN/TA drafts and exact original bytes, no read/POST/worker",flush=True)
def main():
    widths={int(x) for x in os.getenv("JOIN_TEST_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("JOIN_TEST_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and 390 not in widths:continue
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(JoinQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.accounts=Accounts(Path(tmp)/(engine+("-ready" if ready else "-keyless")),lambda path:Chat(path,Adapter(ready)));srv.local_personal_keys=False;srv.join_http=[]
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w in ([390] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,srv,origin,w,ready)
                        if 390 in widths:degraded(browser,srv,origin,ready)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()
if __name__=="__main__":main()
