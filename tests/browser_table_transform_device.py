"""Real normal-chat private table transforms; independent literal downloads and scope fences."""
import hashlib,json,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.table_device import TRANSFORM_URL
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_table_transform_device import HEADER,ROWS,encoded,verify,oracle,filt,missing,sort,columns,rename
from tests.test_table_calculated_device import verify as verify_calculated,oracle as calculated_oracle

# Larger than 10 rows to exercise both complete page maps.
GRID=ROWS+[["008","Alice","Sales","0.25","line\nsecond"],["009","Alice","Sales","0.25"," "],
           ["010","A, B","Support","1.00",'quoted "word"'],["011","\ue000","Sales","-0.01",""],
           ["012","😀","Sales","2","line\r\nsecond"],["013","e\u0301","sales","3",""],["014","é","Sales","3",""],
           ["015","தமிழ்","Support","9","NA"],["016","Alice","Sales","0.25",""]]
CSV=encoded(HEADER,GRID,bom=True);TSV=encoded(HEADER,GRID,"tsv",ending="\n",final=False)
DEVICE="Transform the local table on this device. No model or upload."
MISSING="Choose one local CSV or TSV. No model needed."
REFUSE="Use one exact supported table transformation. Nothing uploaded."
EN='Keep rows where "Department" equals "Sales" in this CSV'
TA='இந்த CSV கோப்பில் "Department" என்பது "Sales" க்கு சமமான வரிசைகளை மட்டும் வை'
MISSING_TA='இந்த TSV கோப்பில் "Email" காலியாக உள்ள வரிசைகளை மட்டும் வை'
NUM='Sort this CSV by "Amount" ascending as number'
TEXT_TA='இந்த TSV கோப்பை "Name" அடிப்படையில் உரையாக இறங்குவரிசையில் வரிசைப்படுத்து'
COLS='Keep columns "Department", "ID", "Name" in this CSV'
RENAME_TA='இந்த CSV கோப்பில் "Amount" நெடுவரிசையின் பெயரை "AED amount" என மாற்று'
def file(name,raw):return {"name":name,"mimeType":"text/tab-separated-values" if name.endswith(".tsv") else "text/csv","buffer":raw}

class TransformQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==TRANSFORM_URL:self.server.transform_http.append(int(code))
        return super().send_response(code,message)

def install_observer(page):
    page.add_init_script("""(()=>{
        const Real=window.Worker;window.transformWorkers={created:0,terminated:0};window.transformResult=null;
        window.Worker=class extends Real{
            constructor(...a){super(...a);this.transform=String(a[0]).includes('/transform-');if(this.transform){
                transformWorkers.created++;
                this.addEventListener('message',e=>{if(e.data?.ok===true){
                    transformResult=e.data.data;
                    if(window.transformTamperDropped){
                        window.transformTamperDropped=false;
                        const i=transformResult.droppedRows[0]-2;
                        transformResult.sourceRows[i][0]='999'; // controlled omitted-cell fixture
                    }
                    if(window.transformTamperDerived && transformResult.derivedColumn){
                        window.transformTamperDerived=false;
                        transformResult.derivedColumn.rightSourceColumn=999; // controlled provenance fixture
                    }
                }});
            }}
            terminate(){if(this.transform){this.transform=false;transformWorkers.terminated++;}return super.terminate();}
        };
        // Same-origin object URLs originate only from an explicit reviewed
        // download. Record actual bytes; no HTTP outside origin or raw file.
        const make=URL.createObjectURL,issued=new Map();
        URL.createObjectURL=function(blob){
            const url=Reflect.apply(make,this,arguments);
            if(blob instanceof Blob && transformResult && blob.size===transformResult.outputSize &&
               ['text/csv;charset=utf-8','text/tab-separated-values;charset=utf-8'].includes(blob.type)){
                const expected=transformResult.outputSha256;
                issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>
                    Array.from(new Uint8Array(h),x=>x.toString(16).padStart(2,'0')).join('')===expected).catch(()=>false));
            }
            return url;
        };
        window.transformVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;
            try{return await Promise.race([issued.get(url),new Promise(r=>{tm=setTimeout(()=>r(false),2000)})]);}
            finally{clearTimeout(tm);}
        };
    })()""")

def verify_review(page,modal,raw,fmt,op,tap,download=True):
    expect(modal.get_by_text("Verified table transformation",exact=True)).to_be_visible(timeout=30000)
    observed=page.evaluate("()=>({data:{...transformResult,output:undefined},output:Array.from(new Uint8Array(transformResult.output))})")
    v=observed["data"];out=bytes(observed["output"]);calculated=op["kind"]=="calculate"
    ri,ci=(verify_calculated if calculated else verify)(raw,fmt,op,v,out)
    header,rows,_,_,output_header,grid=(calculated_oracle if calculated else oracle)(raw,fmt,op)
    assert v["source"]["sha256"] in modal.inner_text() and v["outputSha256"] in modal.inner_text()
    tables=modal.locator(".table-dedup-scroll");assert tables.count()==5
    def cells(table,i):return [json.loads(x) for x in table.locator("tbody tr").nth(i).locator("td").all_text_contents()]
    dest={c:i for i,c in enumerate(ci)}
    expected_columns=[[str(i+1),h,str(dest[i]+1) if i in dest else "Omitted",output_header[dest[i]] if i in dest else ""] for i,h in enumerate(header)]
    if calculated:
        formula=json.dumps(op["left"],ensure_ascii=False)+(" plus " if op["operator"]=="add" else " minus ")+json.dumps(op["right"],ensure_ascii=False)
        expected_columns.append(["Calculated (new)",formula,str(len(output_header)),op["name"]])
        assert "No original column replaced." in modal.inner_text() and "One new calculated column" in modal.inner_text()
    assert [cells(tables.nth(0),i) for i in range(tables.nth(0).locator("tbody tr").count())]==expected_columns
    assert cells(tables.nth(1),0)==list(map(str,v["emptyBefore"]))
    assert cells(tables.nth(2),0)==list(map(str,v["emptyAfter"]))
    rowdest={r:i+2 for i,r in enumerate(ri)}
    source=[[str(i+2),"Keep → output record "+str(rowdest[i+2]) if i+2 in rowdest else "Omitted",*row] for i,row in enumerate(rows)]
    output=[[str(i+2),str(ri[i]),*row] for i,row in enumerate(grid)]
    def paginate(table,label,expected):
        nxt=modal.get_by_role("button",name="Next 10 "+label,exact=True);prev=modal.get_by_role("button",name="Previous 10 "+label,exact=True)
        expect(prev).to_be_disabled();all_rows=[]
        while True:
            count=table.locator("tbody tr").count();assert count<=10
            all_rows.extend(cells(table,i) for i in range(count))
            if nxt.is_disabled():break
            tap(nxt)
        assert all_rows==expected,(label,len(all_rows),len(expected))
        while prev.is_enabled():tap(prev)
    paginate(tables.nth(3),"source records",source);paginate(tables.nth(4),"output records",output)
    assert modal.locator("img,a,iframe,script").count()==0
    if download:
        with page.expect_download() as got:tap(modal.get_by_role("button",name="Download reviewed table",exact=True))
        d=got.value;assert d.suggested_filename==f"transformed-table.{fmt}",d.suggested_filename
        b=d.path().read_bytes();assert b==out;(verify_calculated if calculated else verify)(raw,fmt,op,v,b)
    return v

def exercise(browser,server,origin,w,ready=False):
    touch=w<=390;ctx=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];held=[];delay=[False];ordinary=[];assets=[];asset_start=len(server.transform_http)
    blocked_ordinary_attachment=[];allow_ordinary_intercept=[False]
    def guard(route):
        req=route.request;u=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):
            try:valid=req.frame.evaluate("url=>window.transformVerifiedBlob?.(url)",u) is True
            except Exception:valid=False
            if valid:return route.continue_()
            outside.append("unverified local blob");return route.abort()
        if not u.startswith(origin+"/"):outside.append("outside");return route.abort()
        if req.method=="POST":
            if u.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and u.endswith("/api/chat") and req.post_data_json.get("message")=="Ordinary fixture question":
                ordinary.append(req.post_data_json["message"])
            elif ready and allow_ordinary_intercept[0] and u.endswith("/api/attachments"):
                # Prove only the pre-existing explicit ordinary attachment
                # send path receives unrelated object requests. Intercept the
                # synthetic request BEFORE any bytes reach the server.
                allow_ordinary_intercept[0]=False;blocked_ordinary_attachment.append("intercepted")
                return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked."}))
            else:sent.append(u.removeprefix(origin));return route.abort()
        if req.method=="GET" and "/table-device/" in u and "/transform-" in u:assets.append(u)
        if req.method=="GET" and u.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    ctx.route("**/*",guard);prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic transform fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));install_observer(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&tableTransformAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    tap=lambda l:l.tap() if touch else l.click()
    field=p.locator("#message");picker=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#table-transform-recipient-description")
    modal=p.get_by_role("dialog",name="Transform table on device",exact=True);choose=modal.get_by_label("Choose local CSV or TSV",exact=True)
    status=modal.get_by_role("status");start=modal.get_by_role("button",name="Review transformation",exact=True);review=modal.get_by_text("Verified table transformation",exact=True)
    def close(action=None):
        (action or (lambda:tap(modal.get_by_role("button",name="Cancel",exact=True))))()
        expect(modal).to_have_count(0,timeout=10000);p.wait_for_function("()=>transformWorkers.created===transformWorkers.terminated")
    def clear():p.evaluate("()=>clearAttachments()");field.fill("")
    def begin(command,desc=DEVICE,raw=None,fmt="csv"):
        if raw:picker.set_input_files(file("selected."+fmt,raw))
        field.fill(command);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","table-transform-recipient-description")
        tap(send);expect(modal).to_be_visible();assert field.input_value()==command
    def original(raw):
        sha=p.evaluate("""async()=>{const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}""")
        assert sha==hashlib.sha256(raw).hexdigest()
    # Every operation and both explicit sort modes tested on each viewport.
    for command,fmt,raw,op,picked in [
        (" \n"+(TA if touch else EN)+" \n","csv",CSV,filt("Department","Sales"),True),
        (MISSING_TA,"tsv",TSV,missing("Email"),False),
        (NUM,"csv",CSV,sort("Amount","number"),True),
        (TEXT_TA,"tsv",TSV,sort("Name","text","desc"),True),
        (COLS,"csv",CSV,columns("Department","ID","Name"),True),
        (RENAME_TA,"csv",CSV,rename("Amount","AED amount"),True)]:
        # Synthetic selected shared-provider latch (not a shared conversation
        # or real provider/quota). Exact local recipient stays authoritative.
        faux_shared=ready and command==NUM
        if faux_shared:p.evaluate("()=>storeSharedMode({account:modeAccount(),revision:modeRevision()})")
        begin(command,DEVICE if picked else MISSING,raw if picked else None,fmt)
        if faux_shared:assert p.evaluate("()=>sharedDemoSelected()&&document.querySelector('#shared-recipient-description').hidden")
        if not picked:choose.set_input_files(file("தமிழ்.tsv",raw));tap(start)
        verify_review(p,modal,raw,fmt,op,tap)
        if picked:original(raw)
        assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
        assert field.input_value()==command
        close();clear()
        if faux_shared:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    assert len(downloads)==6 and server.transform_http[asset_start:] and all(code==200 for code in server.transform_http[asset_start:]);assert all(url==origin+TRANSFORM_URL for url in assets)
    # Zero-row exact filter returns verified header-only, not empty guess.
    begin('Keep rows where "Name" equals "not found" in this CSV',MISSING)
    choose.set_input_files(file("zero.csv",CSV));tap(start);v=verify_review(p,modal,CSV,"csv",filt("Name","not found"),tap,False);assert not v["rowMap"];close();clear()
    # Whole-source data rejection, including data deliberately dropped.
    for command,raw in [(EN,encoded(HEADER,[["001","A","Sales","1",""],["002","B","Other","2","=danger"]])),
                        (COLS,encoded(HEADER,[["001","A","Sales","1","=danger"]])),
                        (NUM,encoded(HEADER,[["001","A","Sales","001",""]])),
                        (EN,b"h\n\"unclosed"),
                        ('Rename column "Amount" to "Name" in this CSV',CSV)]:
        begin(command,MISSING);choose.set_input_files(file("bad.csv",raw));tap(start)
        expect(status).to_contain_text("No copy downloaded");expect(review).to_be_hidden();close();clear()
    picker.set_input_files(file("input.csv",CSV))
    for command in ('Keep rows where "Department" equals "Sales" in the attached CSV',
                    'Filter rows by Department','Sort by "Name"','Sort this CSV by "Amount" ascending as number, then upload',
                    'Sort this CSV\nby "Name" ascending as text','Keep columns "ID", "ID" in this CSV',
                    'Remove empty rows from this CSV','Keep rows where "Name" equals "PDF"','Filter this spreadsheet by Department',
                    'Keep only rows where Department equals Sales','Filter out rows where Name=A','Rename the column "Old" to "New"',
                    'இந்த CSV கோப்பில் வரிசைகளை மட்டும் வை',
                    'Delete the column "Name" from this CSV','Rename header "Name" to "Full Name" in this CSV',
                    'Drop column "Name" from this CSV','Keep column "Name" in this CSV','Remove "Name" column from this CSV',
                    'Keep all rows where Department equals Sales in this CSV','இந்த CSV கோப்பில் "Name" நெடுவரிசையை நீக்கு',
                    'இந்த CSV கோப்பில் "Name" என்ற நெடுவரிசையை மட்டும் வை',
                    'Keep rows where "Name" equals "A" in this TSV'):
        field.fill(command);expect(hint).to_have_text(REFUSE);expect(send).to_be_enabled();tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);original(CSV);assert field.input_value()==command
    for q in ("How do I filter CSV rows?","இந்த CSV கோப்பில் எத்தனை வரிசைகள் உள்ளன?","இந்த CSV கோப்பை எப்படி வரிசைப்படுத்து?","Sort my contacts","Sort by date in my email","Sort by date from my calendar","Sort by date from my contacts","Rename column in my SQL database","Sort this image","Analyze this table","Remove duplicate rows from this CSV"):
        field.fill(q);expect(hint).to_be_hidden()
    if ready:
        for i,q in enumerate(("Sort by date in my email","Sort by date from my calendar","Sort by date from my contacts"),1):
            field.fill(q);expect(hint).to_be_hidden();expect(send).to_be_enabled();allow_ordinary_intercept[0]=True
            tap(send);expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked")
            p.wait_for_function("()=>!readingFiles&&!input.readOnly")
            assert len(blocked_ordinary_attachment)==i and not allow_ordinary_intercept[0]
            assert field.input_value()==q;original(CSV);expect(modal).to_have_count(0)
    clear()
    # Fake non-genuine file and mixed inputs never dispatch a worker.
    p.evaluate("""()=>{selectedFiles=[new File(['h\\na'],'saved.csv',{type:'text/csv'})];renderAttachments();syncSendButton()}""")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    picker.set_input_files([file("a.csv",CSV),file("b.tsv",TSV)]);field.fill(EN)
    if ready:
        assert p.evaluate("()=>selectedFiles.length===2")
        expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0)
    else:
        # Existing keyless composer deliberately refuses mixed selection
        # before adding files. Preserve that boundary and exercise the
        # direct stale mixed-source route without enabling the composer.
        assert p.evaluate("()=>selectedFiles.length===0")
        expect(hint).to_have_text(MISSING)
        assert p.evaluate("""cmd=>routeDeviceTableTransform(cmd,[new File(['h\\na'],'a.csv'),new File(['h\\nb'],'b.tsv')])""",EN)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0)
    clear()
    # Controlled changed omitted value in the real returned worker record
    # must fail the independent actual-source grid verification, despite
    # an unchanged output/hash/mapping.
    p.evaluate("()=>window.transformTamperDropped=true")
    begin(EN,MISSING);choose.set_input_files(file("tamper.csv",CSV));tap(start)
    expect(status).to_contain_text("complete original-value review changed");expect(review).to_be_hidden();close();clear()
    # Re-read same-sized changed bytes after worker computation.
    begin(EN,MISSING);choose.set_input_files(file("mutate.csv",CSV))
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.transformNative=native;let n=0;
        FileReader.prototype.readAsArrayBuffer=function(f){return native.call(this,f.name==='mutate.csv'&&++n===2?new Blob([new Uint8Array(f.size)]):f)}}""")
    tap(start);expect(status).to_contain_text("selected table or complete original-value review changed");expect(review).to_be_hidden()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=transformNative;delete window.transformNative}");close();clear()
    # Actual Cancel while the second source read is pending; a late local
    # completion cannot display a review or download. Retain original draft.
    begin(EN,MISSING);choose.set_input_files(file("cancel.csv",CSV))
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.transformNative=native;let n=0;
      FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='cancel.csv'&&++n===2){window.transformHeld={reader:this,file:f};return;}return native.call(this,f)}}""")
    tap(start);p.wait_for_function("()=>!!window.transformHeld");expect(review).to_be_hidden();close()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=transformNative;try{transformNative.call(transformHeld.reader,transformHeld.file)}catch{}delete window.transformHeld;delete window.transformNative}")
    assert field.input_value()==EN and len(downloads)==6;clear()
    # Draft/scope retirement during actual re-read.
    begin(EN,MISSING);choose.set_input_files(file("held.csv",CSV))
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.transformNative=native;let n=0;
      FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.csv'&&++n===2){window.transformHeld={reader:this,file:f};return;}return native.call(this,f)}}""")
    tap(start);p.wait_for_function("()=>!!window.transformHeld");expect(review).to_be_hidden()
    close(lambda:p.evaluate("()=>{input.value='Changed draft';input.dispatchEvent(new Event('input',{bubbles:true}));}"))
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=transformNative;try{transformNative.call(transformHeld.reader,transformHeld.file)}catch{}delete window.transformHeld;delete window.transformNative}")
    assert field.input_value()=="Changed draft";clear()
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'&&!tableTransformAllowed()")
    before=p.evaluate("()=>transformWorkers.created")
    assert p.evaluate("cmd=>routeDeviceTableTransform(cmd,[])===true",EN);expect(modal).to_have_count(0)
    assert p.evaluate("()=>transformWorkers.created")==before
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableTransformAllowed()");clear()
    # Real pending target denies direct and stale-programmatic send; no task model.
    token=next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session")
    task=pending_task(workspace,owner,digest(token));p.evaluate("id=>switchThread(id)",task["threadId"])
    p.wait_for_function("()=>delegatedTaskPending()");before=p.evaluate("()=>transformWorkers.created")
    assert p.evaluate("""cmd=>{input.disabled=false;input.value=cmd;
        const denied=routeDeviceTableTransform(cmd,[])===true;
        form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;}""",EN)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0)
    assert p.evaluate("()=>transformWorkers.created")==before
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableTransformAllowed()");clear()
    if ready:
        field.fill("Ordinary fixture question");expect(hint).to_be_hidden();tap(send)
        p.wait_for_function("()=>visibleMessages.some(m=>m.content==='Mock reply: Ordinary fixture question')")
        assert ordinary==["Ordinary fixture question"]
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableTransformAllowed()");clear()

    if ready:
        # Actual verified output must be rehashed before download.
        begin(EN,MISSING);choose.set_input_files(file("out.csv",CSV));tap(start)
        verify_review(p,modal,CSV,"csv",filt("Department","Sales"),tap,False)
        p.evaluate("()=>{new Uint8Array(transformResult.output)[0]^=1}")
        tap(modal.get_by_role("button",name="Download reviewed table",exact=True))
        expect(status).to_contain_text("Generated copy integrity mismatch");expect(review).to_be_hidden();assert len(downloads)==6;close();clear()
        # Existing reviewed result remains local during a held final
        # authenticated download check; old account cannot export.
        begin(EN,MISSING);choose.set_input_files(file("export-race.csv",CSV));tap(start)
        verify_review(p,modal,CSV,"csv",filt("Department","Sales"),tap,False)
        delay[0]=True;tap(modal.get_by_role("button",name="Download reviewed table",exact=True))
        deadline=monotonic()+8
        while not held and monotonic()<deadline:p.wait_for_timeout(20)
        assert len(held)==1
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
            ctx.add_cookies(other.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000);assert len(downloads)==6
        finally:other.close()
    else:
        # Final source/session check must keep review hidden across actual cookie
        # replacement, even when the worker and full original verification ran.
        begin(EN,MISSING);choose.set_input_files(file("held.csv",CSV))
        p.evaluate("""()=>{const node=document.querySelector('.table-transform-dialog > section'),hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');
            window.transformRevealed=0;Object.defineProperty(node,'hidden',{get(){return hp.get.call(this)},set(v){if(v===false)transformRevealed++;return hp.set.call(this,v)}});
            const native=FileReader.prototype.readAsArrayBuffer;window.transformNative=native;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.csv'&&++n===2){window.transformHeld={reader:this,file:f};return;}return native.call(this,f)}}""")
        tap(start);p.wait_for_function("()=>!!window.transformHeld");expect(review).to_be_hidden();delay[0]=True
        p.evaluate("()=>transformNative.call(transformHeld.reader,transformHeld.file)")
        deadline=monotonic()+8
        while not held and monotonic()<deadline:p.wait_for_timeout(20)
        assert len(held)==1
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
            ctx.add_cookies(other.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000)
            assert p.evaluate("()=>transformRevealed===0")
        finally:other.close()
    p.wait_for_function("()=>transformWorkers.created===transformWorkers.terminated")
    assert not outside and not sent and not errors,(outside,sent,errors)
    assert len(blocked_ordinary_attachment)==(3 if ready else 0) and not allow_ordinary_intercept[0]
    assert len(downloads)==6 and workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    ctx.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: all five literal transformations and two sort modes, EN/TA, exact full source/output maps + 6 canonical downloads, source/drop tamper/draft/task/owner/worker gates, ordinary unchanged, no external/upload",flush=True)

def main():
    widths={int(x) for x in os.getenv("TRANSFORM_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("TRANSFORM_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and (engine!="chromium" or 1363 not in widths):continue
                    adapter=Adapter(ready);root=Path(tmp)/(engine+("-ready" if ready else "-keyless"))
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(TransformQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False;server.transform_http=[]
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        for w in ([1363] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,server,origin,w,ready)
                        assert adapter.calls==(["Ordinary fixture question"] if ready else [])
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
