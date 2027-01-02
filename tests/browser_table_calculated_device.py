"""Actual normal-chat exact calculated columns, separate reviewed copy."""
import hashlib,json,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

from playwright.sync_api import sync_playwright,expect

from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.table_device import CALCULATED_URL
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.browser_table_transform_device import install_observer,verify_review,file,DEVICE,MISSING,REFUSE
from tests.test_table_calculated_device import HEADER,ROWS,CSV,TSV,EN_ADD,EN_SUB,TA_ADD,TA_SUB,calculate,encoded

class CalculatedQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==CALCULATED_URL:self.server.calculated_http.append(int(code))
        return super().send_response(code,message)

def exercise(browser,server,origin,w,ready=False):
    touch=w<=390;ctx=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];assets=[];ordinary=[];held=[];delay=[False];blocked_ordinary=[];allowed_intercept=[False];asset_start=len(server.calculated_http)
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
            elif ready and u.endswith("/api/chat") and req.post_data_json.get("message")=="Ordinary fixture question":ordinary.append(req.post_data_json["message"])
            elif ready and allowed_intercept[0] and u.endswith("/api/attachments"):
                # Existing explicit ordinary attachment send: synthetic
                # request intercepted before file reaches even loopback.
                allowed_intercept[0]=False;blocked_ordinary.append("intercepted")
                return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked."}))
            else:sent.append(u.removeprefix(origin));return route.abort()
        if req.method=="GET" and "/table-device/" in u and "/transform-" in u:assets.append(u)
        if req.method=="GET" and u.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    ctx.route("**/*",guard)
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic calculated fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));install_observer(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&tableTransformAllowed()");assert p.evaluate("()=>chatReady") is ready
    tap=lambda l:l.tap() if touch else l.click()
    field=p.locator("#message");picker=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#table-transform-recipient-description")
    modal=p.get_by_role("dialog",name="Transform table on device",exact=True);choose=modal.get_by_label("Choose local CSV or TSV",exact=True)
    status=modal.get_by_role("status");review=modal.get_by_text("Verified table transformation",exact=True);start=modal.get_by_role("button",name="Review transformation",exact=True)
    def close(action=None):
        (action or (lambda:tap(modal.get_by_role("button",name="Cancel",exact=True))))()
        expect(modal).to_have_count(0,timeout=10000);p.wait_for_function("()=>transformWorkers.created===transformWorkers.terminated")
    def clear():p.evaluate("()=>clearAttachments()");field.fill("")
    def begin(command,raw=None,fmt="csv"):
        if raw is not None:picker.set_input_files(file("source."+fmt,raw))
        field.fill(command);expect(hint).to_have_text(DEVICE if raw is not None else MISSING);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","table-transform-recipient-description")
        tap(send);expect(modal).to_be_visible();assert field.input_value()==command
    def original(raw):
        sha=p.evaluate("""async()=>{const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}""")
        assert sha==hashlib.sha256(raw).hexdigest()
    # Actual all four language/operator wrappers, chosen local source and
    # missing-source picker. Real 12-row output and complete pagination.
    for command,fmt,raw,op,picked in (
        (EN_ADD,"csv",CSV,calculate("Total"),True),(EN_SUB,"csv",CSV,calculate("Net",operator="subtract"),False),
        (TA_ADD,"tsv",TSV,calculate("மொத்தம்"),False),(TA_SUB,"tsv",TSV,calculate("நிகர",operator="subtract"),True)):
        faux_shared=ready and command==EN_ADD
        if faux_shared:p.evaluate("()=>storeSharedMode({account:modeAccount(),revision:modeRevision()})")
        begin(command,raw if picked else None,fmt)
        if faux_shared:assert p.evaluate("()=>sharedDemoSelected()&&document.querySelector('#shared-recipient-description').hidden")
        if not picked:choose.set_input_files(file("தமிழ்."+fmt,raw));tap(start)
        v=verify_review(p,modal,raw,fmt,op,tap)
        assert v["derivedColumn"]["outputColumn"]==len(HEADER)+1 and v["rowMap"]==list(range(2,len(ROWS)+2))
        if picked:original(raw)
        assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
        assert field.input_value()==command;close();clear()
        if faux_shared:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    assert len(downloads)==4 and server.calculated_http[asset_start:] and all(code==200 for code in server.calculated_http[asset_start:]);assert all(url==origin+CALCULATED_URL for url in assets)
    # Header-only source still preserves original headers, and an exact
    # separately appended header without inventing any calculated rows.
    begin(EN_SUB);raw=encoded(HEADER,[]);choose.set_input_files(file("empty.csv",raw));tap(start)
    v=verify_review(p,modal,raw,"csv",calculate("Net",operator="subtract"),tap,False);assert not v["rowMap"];close();clear()
    # Strict original table, both numeric operands, collision and overflow.
    def values(a,b,note=""):return encoded(HEADER,[["001","தமிழ்",a,b,note]])
    for command,raw in [(EN_ADD,values("999999999999.999999","0.000001")),
                        (EN_SUB,values("-999999999999.999999","0.000001")),
                        (EN_ADD,values("","0")),(EN_ADD,values("1","001")),(EN_ADD,values("1","2","=danger")),
                        ('Add calculated column "Income" as "Income" plus "Expense" in this CSV',CSV),
                        ('Add calculated column "Total" as "income" plus "Expense" in this CSV',CSV)]:
        begin(command);choose.set_input_files(file("bad.csv",raw));tap(start);expect(status).to_contain_text("No copy downloaded");expect(review).to_be_hidden();close();clear()
    # Obvious unsupported/compound/overwrite/other syntax is refusal-only.
    picker.set_input_files(file("attached.csv",CSV))
    for command in ('Add calculated column "Net" as "Income" times "Expense" in this CSV',
                    'Add calculated column "Net" as "Income" plus 2 in this CSV',
                    'Add calculated column "Net" as "Income" plus "Expense" in the attached CSV',
                    'Add calculated column "Net" as "Income" plus "Expense" in this CSV then upload',
                    'Set existing column "Income" in this CSV','Add "Net" column to this CSV',
                    'Add calculated column "Net" as "Income" plus "Expense" in this XLSX',
                    'Add calculated column "Net" as "Income" plus "Expense" in this TSV',
                    'Append calculated column "Net" as "Income" minus "Expense" in this CSV',
                    'Add a calculated field "Net" in this CSV','Generate calculated column "Net" from this CSV',
                    'இந்த CSV கோப்பில் கணக்கிடப்பட்ட நெடுவரிசையை சேர்',
                    'Add a total column "Total" in this CSV','Calculate the sum of "A" and "B" in a new column in this CSV',
                    'Add a sum column in this CSV','Add a difference column in this CSV','Compute a total column in this CSV',
                    'இந்த CSV கோப்பில் "A" மற்றும் "B" கூட்டி "Total" என்ற நெடுவரிசையை சேர்',
                    'Add a total column in this CSV then add columns to the website table',
                    'இந்த CSV கோப்பில் "நிகர" என்ற புதிய நெடுவரிசையை "Income" பெருக்கல் "Expense" என கணக்கிட்டு சேர்'):
        field.fill(command);expect(hint).to_have_text(REFUSE);expect(send).to_be_enabled();tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);original(CSV);assert field.input_value()==command
    for q in ("How do I add a calculated column in CSV?","Add a column to my SQL database","Create a column in my website","Add a field to my form","Add a calculated field to my SQL database","Add a column to a PowerPoint slide","Add columns to the website table","Create a chart of total column from this CSV","Analyze this table","Remove duplicate rows from this CSV"):
        field.fill(q);expect(hint).to_be_hidden()
    if ready:
        for i,q in enumerate(("Add a column to my SQL database","Add a column to a PowerPoint slide","Add columns to the website table"),1):
            field.fill(q);expect(hint).to_be_hidden();expect(send).to_be_enabled();allowed_intercept[0]=True;tap(send)
            expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked");p.wait_for_function("()=>!readingFiles&&!input.readOnly")
            assert len(blocked_ordinary)==i and not allowed_intercept[0];original(CSV);assert field.input_value()==q
    clear()
    for command in ('Append calculated column "Net" as "Income" minus "Expense" in this CSV',
                    'Add a calculated field "Net" in this CSV',
                    'Add a total column "Total" in this CSV','Calculate the sum of "A" and "B" in a new column in this CSV'):
        field.fill(command);expect(hint).to_have_text(REFUSE);expect(send).to_be_enabled();tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);assert field.input_value()==command
    clear()
    # Cross-format selected file, fake File and mixed inputs fail closed.
    picker.set_input_files(file("unsupported.tsv",TSV));field.fill(EN_ADD);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    p.evaluate("""()=>{selectedFiles=[new File(['Income,Expense\\n1,2'],'saved.csv',{type:'text/csv'})];renderAttachments();syncSendButton()}""")
    field.fill(EN_ADD);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    assert p.evaluate("""cmd=>routeDeviceTableTransform(cmd,[new File(['Income,Expense\\n1,2'],'a.csv'),new File(['Income\\tExpense\\n1\\t2'],'b.tsv')])""",EN_ADD)
    expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);clear()
    # Deliberately tampered worker provenance must not become visible.
    p.evaluate("()=>window.transformTamperDerived=true");begin(EN_ADD);choose.set_input_files(file("tamper.csv",CSV));tap(start)
    expect(status).to_contain_text("Invalid verified transformation result");expect(review).to_be_hidden();close();clear()
    # Stop a held actual source re-read; late bytes cannot create a review.
    begin(EN_ADD);choose.set_input_files(file("stop.csv",CSV))
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.transformNative=native;let n=0;
      FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='stop.csv'&&++n===2){window.transformHeld={reader:this,file:f};return;}return native.call(this,f)}}""")
    tap(start);p.wait_for_function("()=>!!window.transformHeld");expect(review).to_be_hidden();close()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=transformNative;try{transformNative.call(transformHeld.reader,transformHeld.file)}catch{}delete window.transformHeld;delete window.transformNative}")
    assert field.input_value()==EN_ADD and len(downloads)==4;clear()
    # Prove no new route in Temporary.
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'&&!tableTransformAllowed()")
    before=p.evaluate("()=>transformWorkers.created")
    assert p.evaluate("cmd=>routeDeviceTableTransform(cmd,[])===true",EN_ADD);expect(modal).to_have_count(0);assert p.evaluate("()=>transformWorkers.created")==before
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableTransformAllowed()");clear()
    if ready:
        field.fill("Ordinary fixture question");expect(hint).to_be_hidden();tap(send)
        p.wait_for_function("()=>visibleMessages.some(m=>m.content==='Mock reply: Ordinary fixture question')");assert ordinary==["Ordinary fixture question"]
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>tableTransformAllowed()");clear()
        # Actual copy integrity recheck after review, before download.
        begin(EN_ADD);choose.set_input_files(file("copy.csv",CSV));tap(start);verify_review(p,modal,CSV,"csv",calculate("Total"),tap,False)
        p.evaluate("()=>{new Uint8Array(transformResult.output)[0]^=1}");tap(modal.get_by_role("button",name="Download reviewed table",exact=True))
        expect(status).to_contain_text("Generated copy integrity mismatch");expect(review).to_be_hidden();assert len(downloads)==4;close();clear()
        begin(EN_ADD);choose.set_input_files(file("export-race.csv",CSV));tap(start);verify_review(p,modal,CSV,"csv",calculate("Total"),tap,False)
        delay[0]=True;tap(modal.get_by_role("button",name="Download reviewed table",exact=True))
    else:
        # Same-origin account replacement after real calculation and complete
        # source re-read, before first visible private result.
        begin(EN_SUB);choose.set_input_files(file("held.csv",CSV))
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
        if not ready:assert p.evaluate("()=>transformRevealed===0")
    finally:other.close()
    p.wait_for_function("()=>transformWorkers.created===transformWorkers.terminated")
    assert not outside and not sent and not errors,(outside,sent,errors)
    assert len(downloads)==4 and len(blocked_ordinary)==(3 if ready else 0) and not allowed_intercept[0]
    assert server.calculated_http[asset_start:] and all(code==200 for code in server.calculated_http[asset_start:])
    ctx.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: four EN/TA plus/minus exact downloads, complete original and appended-value maps, header-only/overflow/missing/collision/formula/refusal, provenance/output tamper, Cancel/Temp/account gates, ordinary unchanged, no upload/provider/external",flush=True)

def main():
    widths={int(x) for x in os.getenv("CALCULATED_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("CALCULATED_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and (engine!="chromium" or 1363 not in widths):continue
                    adapter=Adapter(ready);root=Path(tmp)/(engine+("-ready" if ready else "-keyless"))
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(CalculatedQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False;server.calculated_http=[]
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        for w in ([1363] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,server,origin,w,ready)
                        assert adapter.calls==(["Ordinary fixture question"] if ready else [])
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
