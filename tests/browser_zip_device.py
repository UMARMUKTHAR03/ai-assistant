"""Actual private generated ZIP downloads with exact independent member bytes."""
import hashlib,json,os,re,secrets,struct,zlib
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

from playwright.sync_api import sync_playwright,expect

from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from backend.zip_device import URL as ZIP_URL
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_zip_device import EN,TA,SOURCES,verify_zip

ATTACHED=SOURCES[:2]
MANY=SOURCES+[("README.txt",b"literal"),("data-5.pdf",b"%PDF opaque fixture"),("test.docx",b"PK opaque fixture"),("a-b_7.txt",b"last")]
DEVICE="Create a verified ZIP on this device. No model or upload."
MISSING="Choose 2–8 local files. No model needed."
REFUSE="Use one supported private ZIP request and safe local files. Nothing uploaded."

def file(name,raw):return {"name":name,"mimeType":"application/octet-stream","buffer":raw}

class ZipQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==ZIP_URL:self.server.zip_http.append(int(code))
        return super().send_response(code,message)

def install_zip_observer(page):
    page.add_init_script("""(()=>{
        const Real=window.Worker;window.zipWorkers={created:0,terminated:0};window.zipResult=null;
        window.Worker=class extends Real {
            constructor(...a){super(...a);this.zip=String(a[0]).includes('/zip-device/');if(this.zip){
                zipWorkers.created++;
                this.addEventListener('message',e=>{if(e.data?.ok===true&&e.data.action==='pack'){
                    zipResult=e.data.data;
                    if(window.zipTamperOffset){window.zipTamperOffset=false;zipResult.members[0].localOffset=99;}
                    if(window.zipTamperBytes){
                        const t=window.zipTamperBytes;window.zipTamperBytes=null;
                        new Uint8Array(zipResult.output).set(t.bytes);
                        zipResult.members[0].crc32=t.crc;zipResult.outputSha256=t.sha;
                    }
                }});
            }}
            terminate(){if(this.zip){this.zip=false;zipWorkers.terminated++;}return super.terminate();}
        };
        const make=URL.createObjectURL,issued=new Map();
        URL.createObjectURL=function(blob){
            const url=Reflect.apply(make,this,arguments);
            if(blob instanceof Blob&&blob.type==='application/zip'&&zipResult&&blob.size===zipResult.outputSize){
                const sha=zipResult.outputSha256;
                issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>
                    Array.from(new Uint8Array(h),v=>v.toString(16).padStart(2,'0')).join('')===sha).catch(()=>false));
            }
            return url;
        };
        window.zipVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;
            try{return await Promise.race([issued.get(url),new Promise(r=>{tm=setTimeout(()=>r(false),2000)})]);}
            finally{clearTimeout(tm);}
        };
    })()""")

def verify_review(page,modal,items,tap,download=True):
    expect(modal.get_by_text("Verified private ZIP",exact=True)).to_be_visible(timeout=30000)
    observed=page.evaluate("()=>({data:{...zipResult,output:undefined},output:Array.from(new Uint8Array(zipResult.output))})")
    v=observed["data"];out=bytes(observed["output"]);members=verify_zip(items,v,out)
    assert v["outputSha256"] in modal.inner_text() and "Contents were not opened or scanned." in modal.inner_text()
    table=modal.get_by_role("table");assert table.count()==1
    assert table.locator("tbody tr").count()==len(items)
    values=[r.locator("td").all_text_contents() for r in table.locator("tbody tr").all()]
    assert values==[[str(i+1),m["name"],str(m["size"]),m["crc32"],m["sha256"]] for i,m in enumerate(members)]
    assert modal.locator("img,iframe,object,embed,script").count()==0
    if download:
        with page.expect_download() as got:tap(modal.get_by_role("button",name="Download ZIP",exact=True))
        d=got.value;assert d.suggested_filename=="local-files.zip",d.suggested_filename
        actual=d.path().read_bytes();assert actual==out;verify_zip(items,v,actual)
    return v,out

def exercise(browser,server,origin,w,ready=False):
    touch=w<=390;ctx=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];assets=[];ordinary=[];held=[];delay=[False];blocked_ordinary=[];allow_intercept=[False];asset_start=len(server.zip_http)
    def guard(route):
        req=route.request;u=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):
            try:valid=req.frame.evaluate("url=>window.zipVerifiedBlob?.(url)",u) is True
            except Exception:valid=False
            if valid:return route.continue_()
            outside.append("unverified local blob");return route.abort()
        if not u.startswith(origin+"/"):outside.append("outside");return route.abort()
        if req.method=="POST":
            if u.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and u.endswith("/api/chat") and req.post_data_json.get("message")=="Ordinary fixture question":ordinary.append(req.post_data_json["message"])
            elif ready and allow_intercept[0] and u.endswith("/api/attachments"):
                allow_intercept[0]=False;blocked_ordinary.append("intercepted")
                return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked."}))
            else:sent.append(u.removeprefix(origin));return route.abort()
        if req.method=="GET" and "/zip-device/" in u:assets.append(u)
        if req.method=="GET" and u.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    ctx.route("**/*",guard)
    prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic ZIP fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));install_zip_observer(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&zipDeviceAllowed()");assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    tap=lambda l:l.tap() if touch else l.click()
    field=p.locator("#message");attachment=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#zip-recipient-description")
    modal=p.get_by_role("dialog",name="Create ZIP on device",exact=True);chooser=modal.get_by_label("Choose 2–8 local files",exact=True)
    status=modal.get_by_role("status");create=modal.get_by_role("button",name="Create ZIP",exact=True);verified=modal.get_by_text("Verified private ZIP",exact=True)
    def close(action=None):
        (action or (lambda:tap(modal.get_by_role("button",name="Cancel",exact=True))))()
        expect(modal).to_have_count(0,timeout=10000);p.wait_for_function("()=>zipWorkers.created===zipWorkers.terminated")
    def clear():p.evaluate("()=>clearAttachments()");field.fill("")
    def begin(command,items=None):
        field.fill(command)
        if items is not None:attachment.set_input_files([file(n,b) for n,b in items])
        expect(hint).to_have_text(DEVICE if items is not None else MISSING);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","zip-recipient-description")
        tap(send);expect(modal).to_be_visible();assert field.input_value()==command
    def original(items):
        hashes=p.evaluate("""async()=>Promise.all(selectedFiles.map(async f=>[f.name,Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await f.arrayBuffer())),v=>v.toString(16).padStart(2,'0')).join('')]))""")
        assert hashes==[[name,hashlib.sha256(raw).hexdigest()] for name,raw in items]
    # Real ordinary selected files, keyless exact command before picker,
    # existing 5-file global composer limit never changed.
    if ready:p.evaluate("()=>storeSharedMode({account:modeAccount(),revision:modeRevision()})")
    begin(EN,ATTACHED)
    if ready:assert p.evaluate("()=>sharedDemoSelected()&&document.querySelector('#shared-recipient-description').hidden")
    base,out=verify_review(p,modal,ATTACHED,tap);original(ATTACHED)
    assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    assert p.evaluate("()=>ATTACHMENT_LIMIT") ==5 and field.input_value()==EN;close();clear()
    if ready:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    # Explicit missing-source flow accepts up to eight opaque files, including
    # zero-length and unrecognized extension, only in the private picker.
    begin(TA);chooser.set_input_files([file(n,b) for n,b in MANY]);expect(create).to_be_enabled();tap(create)
    v,_=verify_review(p,modal,MANY,tap);assert len(v["members"])==8 and v["members"][3]["size"]==0
    assert field.input_value()==TA and p.evaluate("()=>selectedFiles.length") ==0;close();clear()
    assert len(downloads)==2 and server.zip_http[asset_start:] and all(x==200 for x in server.zip_http[asset_start:]);assert all(url==origin+ZIP_URL for url in assets)
    expected_downloads=2
    if w==390 and not ready:
        # Actual mobile-size boundary, not only a pure worker test. Avoid
        # expanding an 8 MiB ArrayBuffer into a huge JSON number array:
        # independently verify the real downloaded archive and metadata.
        large=[("large-a.png",b"\x01"*(4*1048576)),("large-b.pdf",b"\xfe"*(4*1048576))]
        begin(EN);chooser.set_input_files([file(n,b) for n,b in large]);tap(create);expect(verified).to_be_visible(timeout=45000)
        meta=p.evaluate("()=>({...zipResult,output:undefined})")
        with p.expect_download(timeout=30000) as got:tap(modal.get_by_role("button",name="Download ZIP",exact=True))
        actual=got.value;assert actual.suggested_filename=="local-files.zip";verify_zip(large,meta,actual.path().read_bytes())
        assert meta["inputBytes"]==8*1048576 and len(downloads)==3;expected_downloads=3;close();clear()
        for items in ([("oversized.png",b"x"*(4*1048576+1)),("small.txt",b"")], [*large,("extra.txt",b"x")]):
            begin(EN);before=p.evaluate("()=>zipWorkers.created");chooser.set_input_files([file(n,b) for n,b in items])
            expect(status).to_contain_text("Choose 2–8 distinct");expect(create).to_be_disabled();expect(verified).to_be_hidden()
            assert p.evaluate("()=>zipWorkers.created")==before;close();clear()
    # Wrong count, reserved/duplicate/Tamil names: no copy, worker or POST.
    for items in ([ATTACHED[0]],[("CON.txt",b"a"),("b.txt",b"b")],[("a.txt",b"a"),("A.TXT",b"b")],
                  [("தமிழ்.txt",b"a"),("b.txt",b"b")],[("nested.zip",b"PK"),("b.txt",b"b")],[("bad..txt",b"a"),("b.txt",b"b")],
                  [("program.exe",b"a"),("b.txt",b"b")],[("README",b"a"),("b.txt",b"b")],[(f"n{i}.txt",b"x") for i in range(9)]):
        begin(EN);worker_count=p.evaluate("()=>zipWorkers.created");chooser.set_input_files([file(n,b) for n,b in items])
        expect(status).to_contain_text("Choose 2–8 distinct");expect(create).to_be_disabled();expect(verified).to_be_hidden();assert p.evaluate("()=>zipWorkers.created")==worker_count
        close();clear()
    field.fill(EN);attachment.set_input_files(file(*ATTACHED[0]));expect(hint).to_have_text(REFUSE);tap(send)
    expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);original([ATTACHED[0]]);clear()
    # Fake source objects and explicit unsupported requests fail closed.
    p.evaluate("""()=>{selectedFiles=[new File(['a'],'x.txt'),new File(['b'],'y.txt')];renderAttachments();syncSendButton()}""")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    field.fill(EN);attachment.set_input_files([file(n,b) for n,b in ATTACHED])
    for command in ("Create a ZIP from these files then upload","Create a password-protected ZIP from these files","Create ZIP from the attached files",
                    "Extract this ZIP","Unzip this ZIP","Compress these files","இந்த கோப்புகளை zip ஆக திற",
                    "Create an archive from these files","Create a TAR archive from these files","Extract this archive","Create a ZIP from this directory",
                    "இந்த கோப்புகளை காப்பகமாக உருவாக்கு","Create a TAR from these files","Create a 7z from these files","Create a RAR from these files",
                    "Create a tar.gz from these files","Extract files from this TAR","Extract this 7z","Open this RAR",'Create a "TAR" from these files',"இந்த கோப்புகளை TAR ஆக மாற்று","இந்த RAR கோப்பிலிருந்து பிரித்தெடு",
                    "Tar these files","RAR these files","Gzip these files","Untar this file","Unpack this TAR","Decompress this RAR"):
        field.fill(command);expect(hint).to_have_text(REFUSE);expect(send).to_be_enabled();tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);original(ATTACHED);assert field.input_value()==command
    for q in ("What is ZIP?","How do I create a ZIP?","ZIP code for Abu Dhabi","Zip my jacket","Create a ZIP from my GitHub repository","Create a report about ZIP files","Create a guide about these ZIP files","Create a ZIP archive in Python","Create a TAR archive in Python","Create a report about these TAR files","Create a TAR archive from my GitHub repository","Create a tar road from these images","Tar this road","Unpack this argument","Decompress this image","Compress this image",
              "Analyze this table","Add calculated column \"Net\" as \"Income\" minus \"Expense\" in this CSV"):
        field.fill(q);expect(hint).to_be_hidden()
    if ready:
        for i,q in enumerate(("Create a ZIP from my GitHub repository","Create a report about ZIP files","Create a guide about these ZIP files","Create a ZIP archive in Python","Create a TAR archive in Python","Create a report about these TAR files"),1):
            field.fill(q);expect(hint).to_be_hidden();expect(send).to_be_enabled();allow_intercept[0]=True;tap(send)
            expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked");p.wait_for_function("()=>!readingFiles&&!input.readOnly")
            assert len(blocked_ordinary)==i and not allow_intercept[0];original(ATTACHED);assert field.input_value()==q
    clear()
    for command in ("Create an archive from these files","Create a TAR archive from these files","Extract this archive","Create a ZIP from this directory","இந்த கோப்புகளை காப்பகமாக உருவாக்கு",
                    "Create a TAR from these files","Create a 7z from these files","Create a RAR from these files","Create a tar.gz from these files","Extract files from this TAR","Extract this 7z","Open this RAR",'Create a "TAR" from these files',
                    "இந்த கோப்புகளை TAR ஆக மாற்று","இந்த RAR கோப்பிலிருந்து பிரித்தெடு",
                    "Tar these files","RAR these files","Gzip these files","Untar this file","Unpack this TAR","Decompress this RAR"):
        field.fill(command);expect(hint).to_have_text(REFUSE);expect(send).to_be_enabled();tap(send)
        expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);assert field.input_value()==command
    clear()
    # Deliberate worker metadata tamper, rejected before showing review.
    p.evaluate("()=>window.zipTamperOffset=true");begin(EN);chooser.set_input_files([file(n,b) for n,b in ATTACHED]);tap(create)
    expect(status).to_contain_text("Invalid ZIP layout or original member metadata");expect(verified).to_be_hidden();close();clear()
    # A better-than-CRC controlled tamper: alter a member, update its two ZIP
    # CRC fields, metadata and output SHA. Independent actual member SHA must
    # still match the genuine source, so no output is revealed.
    tampered=bytearray(out);m=base["members"][0];tampered[m["dataOffset"]]^=1
    crc=zlib.crc32(tampered[m["dataOffset"]:m["dataOffset"]+m["size"]])&0xffffffff
    struct.pack_into("<I",tampered,m["localOffset"]+14,crc);struct.pack_into("<I",tampered,base["centralOffset"]+16,crc)
    p.evaluate("t=>window.zipTamperBytes=t",{"bytes":list(tampered),"crc":f"{crc:08x}","sha":hashlib.sha256(tampered).hexdigest()})
    begin(EN);chooser.set_input_files([file(n,b) for n,b in ATTACHED]);tap(create)
    expect(status).to_contain_text("A generated member no longer matches its exact source");expect(verified).to_be_hidden();close();clear()
    # Same-sized changed source after verified worker output: no stale reveal.
    begin(EN);chooser.set_input_files([file("mutate.txt",ATTACHED[0][1]),file(*ATTACHED[1])])
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.zipNative=native;let n=0;
        FileReader.prototype.readAsArrayBuffer=function(f){return native.call(this,f.name==='mutate.txt'&&++n===2?new Blob([new Uint8Array(f.size)]):f)}}""")
    tap(create);expect(status).to_contain_text("A selected source file changed");expect(verified).to_be_hidden()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=zipNative;delete window.zipNative}");close();clear()
    # Cancel during held real second read, then release late callback.
    begin(EN);chooser.set_input_files([file("held.txt",ATTACHED[0][1]),file(*ATTACHED[1])])
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.zipNative=native;let n=0;
        FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.txt'&&++n===2){window.zipHeld={reader:this,file:f};return;}return native.call(this,f)}}""")
    tap(create);p.wait_for_function("()=>!!window.zipHeld");expect(verified).to_be_hidden();close()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=zipNative;try{zipNative.call(zipHeld.reader,zipHeld.file)}catch{}delete window.zipHeld;delete window.zipNative}")
    assert field.input_value()==EN and len(downloads)==expected_downloads;clear()
    # Stale picker/draft scope and Temporary cannot produce archive.
    begin(EN);chooser.set_input_files([file("draft.txt",ATTACHED[0][1]),file(*ATTACHED[1])])
    p.evaluate("""()=>{const native=FileReader.prototype.readAsArrayBuffer;window.zipNative=native;let n=0;
      FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='draft.txt'&&++n===2){window.zipHeld={reader:this,file:f};return;}return native.call(this,f)}}""")
    tap(create);p.wait_for_function("()=>!!window.zipHeld");expect(verified).to_be_hidden()
    close(lambda:p.evaluate("()=>{input.value='Changed draft';input.dispatchEvent(new Event('input',{bubbles:true}))}"))
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=zipNative;try{zipNative.call(zipHeld.reader,zipHeld.file)}catch{}delete window.zipHeld;delete window.zipNative}")
    assert field.input_value()=="Changed draft";clear()
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'&&!zipDeviceAllowed()")
    before=p.evaluate("()=>zipWorkers.created");assert p.evaluate("cmd=>routeDeviceZip(cmd,[])===true",EN);expect(modal).to_have_count(0);assert p.evaluate("()=>zipWorkers.created")==before
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>zipDeviceAllowed()");clear()
    # Actual queued task scope prohibits stale direct route and form submit.
    token=next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session")
    task=pending_task(workspace,owner,digest(token));p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    before=p.evaluate("()=>zipWorkers.created")
    assert p.evaluate("""cmd=>{input.disabled=false;input.value=cmd;const denied=!zipDeviceAllowed()&&routeDeviceZip(cmd,[])===true;
        form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState();return denied;}""",EN)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0);assert p.evaluate("()=>zipWorkers.created")==before
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>zipDeviceAllowed()");clear()
    if ready:
        field.fill("Ordinary fixture question");expect(hint).to_be_hidden();tap(send)
        p.wait_for_function("()=>visibleMessages.some(m=>m.content==='Mock reply: Ordinary fixture question')");assert ordinary==["Ordinary fixture question"]
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>zipDeviceAllowed()");clear()
        # Reviewed bytes mutation is rejected before explicit download.
        begin(EN);chooser.set_input_files([file(n,b) for n,b in ATTACHED]);tap(create);verify_review(p,modal,ATTACHED,tap,False)
        p.evaluate("()=>{new Uint8Array(zipResult.output)[0]^=1}");tap(modal.get_by_role("button",name="Download ZIP",exact=True))
        expect(status).to_contain_text("Invalid ZIP layout");expect(verified).to_be_hidden();assert len(downloads)==expected_downloads;close();clear()
        begin(EN);chooser.set_input_files([file(n,b) for n,b in ATTACHED]);tap(create);verify_review(p,modal,ATTACHED,tap,False)
        delay[0]=True;tap(modal.get_by_role("button",name="Download ZIP",exact=True))
    else:
        # Final actual authenticated session is held after generated bytes
        # and reread. Account replacement must never reveal old output.
        begin(EN);chooser.set_input_files([file("held.txt",ATTACHED[0][1]),file(*ATTACHED[1])])
        p.evaluate("""()=>{const node=document.querySelector('.zip-pack-dialog > section'),hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');
            window.zipRevealed=0;Object.defineProperty(node,'hidden',{get(){return hp.get.call(this)},set(v){if(v===false)zipRevealed++;return hp.set.call(this,v)}});
            const native=FileReader.prototype.readAsArrayBuffer;window.zipNative=native;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.txt'&&++n===2){window.zipHeld={reader:this,file:f};return;}return native.call(this,f)}}""")
        tap(create);p.wait_for_function("()=>!!window.zipHeld");expect(verified).to_be_hidden();delay[0]=True
        p.evaluate("()=>zipNative.call(zipHeld.reader,zipHeld.file)")
    deadline=monotonic()+8
    while not held and monotonic()<deadline:p.wait_for_timeout(20)
    assert len(held)==1
    other=browser.new_context()
    try:
        r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
        ctx.add_cookies(other.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000)
        if not ready:assert p.evaluate("()=>zipRevealed===0")
    finally:other.close()
    p.wait_for_function("()=>zipWorkers.created===zipWorkers.terminated")
    assert not outside and not sent and not errors,(outside,sent,errors)
    assert len(downloads)==expected_downloads and len(blocked_ordinary)==(6 if ready else 0) and not allow_intercept[0]
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    assert all(code==200 for code in server.zip_http[asset_start:]);ctx.close()
    print(f"PASS {browser.browser_type.name} {w} ready={ready}: 2 and 8-member actual ZIP downloads"+(", actual 8 MiB boundary/oversize refusal" if expected_downloads==3 else "")+", EN/TA, exact original bytes/CRC/SHA/order and empty opaque files, count/name and private refusal, forged CRC+SHA/member tamper, source/cancel/draft/Temp/pending/account gates, no upload/provider/external",flush=True)

def main():
    widths={int(x) for x in os.getenv("ZIP_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("ZIP_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and (engine!="chromium" or 1363 not in widths):continue
                    adapter=Adapter(ready);root=Path(tmp)/(engine+("-ready" if ready else "-keyless"))
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(ZipQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False;server.zip_http=[]
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        for w in ([1363] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,server,origin,w,ready)
                        assert adapter.calls==(["Ordinary fixture question"] if ready else [])
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
