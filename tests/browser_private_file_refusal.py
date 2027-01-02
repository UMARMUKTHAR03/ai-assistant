"""Actual composer-only safety net; no file-byte read or ordinary transmission on holds."""
import os,secrets,json,hashlib
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_private_file_intent import HOLDS,ORDINARY

HINT="private-file-refusal-description"
STATUS="This local file action is not supported by the private tools. No file or chat sent; your draft and files are retained."
SELECTED=b"Column,Value\nx,1\n"
SUPPORTED={
 "table-recipient-description": (["a.csv"], ['Analyze this CSV','Analyze this table','Create a bar chart from this CSV','இந்த csv கோப்பை பகுப்பாய்வு செய்']),
 "compare-recipient-description": (["a.txt","b.md"], ['Compare these two files','Compare these two text files','Show changes between these two files','இந்த இரண்டு கோப்புகளை ஒப்பிடு']),
 "docx-recipient-description": (["a.docx"], ['Extract text from this Word document','Extract text from this DOCX file','Read this Word document on this device','இந்த Word கோப்பிலிருந்து உரையை எடு']),
 "pptx-recipient-description": (["a.pptx"], ['Extract text from this PowerPoint','Extract text from this PPTX file','Read this PowerPoint presentation on this device','இந்த PowerPoint கோப்பிலிருந்து உரையை எடு']),
 "pdf-recipient-description": (["a.pdf"], ['Extract text from this PDF','Extract text from the attached PDF document','Read this PDF on my device','இந்த pdf கோப்பிலிருந்து உரையை எடு','இந்த pdf கோப்பை இந்த சாதனத்தில் படி']),
 "image-recipient-description": (["a.png"], ['Crop this image to 1:1','Rotate this image 90 degrees clockwise','Flip this image vertically','Resize this image to 100x120','Convert this image to PNG','இந்த படத்தை 90 டிகிரி சுழற்று','இந்த படத்தை png ஆக மாற்று']),
 "image-pdf-recipient-description": (["a.png","b.jpg"], ['Convert these images to PDF','Create a PDF from these images','இந்த படங்களை ஒரே pdf ஆக மாற்று']),
 "csv-xlsx-recipient-description": (["a.csv"], ['Convert this CSV to XLSX','Convert this table to Excel','இந்த csv கோப்பை xlsx ஆக மாற்று']),
 "table-combine-recipient-description": (["a.csv","b.csv"], ['Combine these two CSV files','Merge these two tables','Append these two tables']),
 "text-docx-recipient-description": (["a.txt"], ['Convert this text file to DOCX','Convert this TXT to Word','இந்த txt கோப்பை docx ஆக மாற்று']),
 "outline-pptx-recipient-description": (["a.txt"], ['Convert this outline to PowerPoint','இந்த குறிப்புக் கோப்பை powerpoint ஆக மாற்று']),
 "document-search-recipient-description": (["a.txt"], ['Find "fee" in this document','இந்த ஆவணத்தில் "fee" என்பதைத் தேடு']),
 "line-chart-recipient-description": (["a.csv"], ['Create a line chart of "Value" by "Column" from this CSV']),
 "table-dedup-recipient-description": (["a.csv"], ['Remove duplicate rows from this CSV','இந்த csv கோப்பில் உள்ள ஒரே மாதிரியான வரிசைகளை நீக்கு']),
 "table-transform-recipient-description": (["a.csv"], ['Keep rows where "Column" equals "x" in this CSV','Keep rows where "Value" does not equal "2" in this CSV','Keep rows where "Column" is empty in this CSV','Keep rows where "Column" is nonempty in this CSV','Sort this CSV by "Column" ascending as text','Sort this CSV by "Value" descending as number','Keep columns "Value", "Column" in this CSV','Rename column "Column" to "Name" in this CSV','Add calculated column "Net" as "Value" plus "Value" in this CSV','Add calculated column "Net" as "Value" minus "Value" in this CSV']),
 "zip-recipient-description": (["a.txt","b.md"], ['Create a ZIP from these files','Create a ZIP archive from these files','Zip these files','இந்த கோப்புகளை ZIP ஆக மாற்று']),
}
# Explicitly novel unsupported requests that prior handlers decline. The
# remaining families have existing exact or refusal-only first handlers.
NOVEL=[
    ("Delete page 3 from this PDF","a.pdf"),
    ("Export this PDF as DOCX","a.pdf"),
    ("Insert a paragraph in this Word document","a.docx"),
    ("Compare these two PDFs","a.pdf"),
    ("Change the delimiter in this CSV to semicolon","a.csv"),
    ("Convert this local CSV to JSON","a.csv"),
    ("Join these two CSV files by ID","a.csv"),
    ("Create a pie chart from this TSV","a.tsv"),
    ("Delete the second slide from this PowerPoint","a.pptx"),
    ("Trim the first five seconds of this audio","a.wav"),
    ("Transcribe this MP3","a.mp3"),
    ("Read text from this image","a.png"),
    ("Encrypt these local files","a.txt"),
    ("இந்த PDF கோப்பில் முதல் பக்கத்தை நீக்கு","a.pdf"),
    ("இந்த Word கோப்பில் பத்தியை சேர்","a.docx"),
    ("What is this PDF about? Export this PDF as DOCX","a.pdf"),
    ("Delete page 3 from this PDF; then save it in Google Drive","a.pdf"),
    ("Delete page 3 from this PDF, then save it in Google Drive","a.pdf"),
    ("Delete page 3 from this PDF and then save it in Google Drive","a.pdf"),
    ("Delete page 3 from this PDF. Save it in Google Drive","a.pdf"),
    ("Delete page 3 from this PDF & save it in Google Drive","a.pdf"),
    ("Convert this attached DOCX to PDF, then save it in my Google Drive","a.docx"),
    ("Convert this local CSV to JSON, then show a guide in my website","a.csv"),
    ("Open a page on GitHub; export this PDF as DOCX","a.pdf"),
    ("Save a file in Google Drive, then delete page 3 from this PDF","a.pdf"),

    ('Replace "from GitHub" with "in the file" in this DOCX',"a.docx"),
]
def payload(name):
    ext=name.rsplit(".",1)[-1]
    mt={"png":"image/png","jpg":"image/jpeg","pdf":"application/pdf","wav":"audio/wav","mp3":"audio/mpeg"}.get(ext,"application/octet-stream")
    return {"name":name,"mimeType":mt,"buffer":SELECTED}
def exercise(browser,server,origin,width,ready):
    touch=width<=390;ctx=browser.new_context(viewport={"width":width,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block")
    outside=[];unexpected=[];errors=[];ordinary=[];held=[];allow=[False];stop=[False];loads=[]
    def guard(route):
        req=route.request;url=req.url
        if not url.startswith(origin+"/"):outside.append("outside");return route.abort()
        if url==origin+"/private-file-intent.js":loads.append(req.method)
        if req.method=="POST":
            if url.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and url.endswith("/api/attachments") and allow[0]:
                allow[0]=False;ordinary.append("ordinary attachment initiation")
                return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary route blocked before transmission."}))
            elif ready and url.endswith("/api/chat") and stop[0]:
                stop[0]=False;held.append(route);return
            else:unexpected.append(url.removeprefix(origin));return route.abort()
        return route.continue_()
    ctx.route("**/*",guard)
    prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic refusal fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    p.add_init_script("""(()=>{
      window.refusalReads=0;window.refusalWorkers=0;
      const raw=Blob.prototype.arrayBuffer;
      window.refusalExactBytes=async f=>Array.from(new Uint8Array(await raw.call(f)));
      for(const k of ['arrayBuffer','text','stream']){const old=Blob.prototype[k];if(old)Blob.prototype[k]=function(...a){if(this instanceof File)refusalReads++;return old.apply(this,a);};}
      for(const k of ['readAsArrayBuffer','readAsDataURL','readAsText','readAsBinaryString']){const old=FileReader.prototype[k];if(old)FileReader.prototype[k]=function(...a){if(a[0] instanceof File)refusalReads++;return old.apply(this,a);};}
      const Real=window.Worker;window.Worker=class extends Real{constructor(...args){super(...args);refusalWorkers++;}};
    })()""")
    p.goto(origin,wait_until="domcontentloaded")
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof privateFileMustHold==='function'&&typeof routeDeviceZip==='function'")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    assert loads==["GET"],loads
    field=p.locator("#message");attach=p.locator("#attachments");hint=p.locator("#"+HINT);send=p.get_by_role("button",name="Send message",exact=True)
    tap=lambda l:l.tap() if touch else l.click()
    def clear():p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    def choose(names,prepare=None):
        clear()
        if prepare:field.fill(prepare)
        attach.set_input_files([payload(n) for n in names])
        assert p.evaluate("()=>selectedFiles.map(f=>f.name)")==names,(names,p.locator("#turn-status").inner_text())
    def keep(names,command,counts):
        assert field.input_value()==command
        assert p.evaluate("()=>selectedFiles.map(f=>f.name)")==names
        assert p.evaluate("()=>[refusalReads,refusalWorkers]")==counts
        assert p.evaluate("async()=>Promise.all(selectedFiles.map(refusalExactBytes))")==[list(SELECTED) for _ in names]
        assert not p.locator("dialog[open]").count() and not unexpected and not outside
    def hold(command,names):
        field.fill(command);expect(hint).to_be_visible();expect(send).to_have_attribute("aria-describedby",HINT);expect(send).to_be_enabled()
        counts=p.evaluate("()=>[refusalReads,refusalWorkers]");tap(send)
        expect(p.locator("#turn-status")).to_have_text(STATUS);keep(names,command,counts)
    # Full supported preflight sample across every existing private family,
    # old exact recipient must win over the new safety net.
    if ready:
        for recipient,(names,commands) in SUPPORTED.items():
            choose(names)
            for command in commands:
                field.fill(command);expect(hint).to_be_hidden()
                assert send.get_attribute("aria-describedby")==recipient,(command,send.get_attribute("aria-describedby"))
        for recipient,names,commands in (
            ("table-recipient-description",["a.xlsx"],["Analyze this Excel file","Create a bar chart from this Excel workbook","இந்த xlsx கோப்பை ஆய்வு செய்"]),
            ("compare-recipient-description",["first.docx","second.docx"],["Compare these two Word documents","Show changes between these two DOCX files","இந்த இரண்டு Word கோப்புகளை ஒப்பிடு"]),
            ("speech-file-recipient-description",["a.wav"],["Transcribe this WAV","Transcribe this audio file to text","இந்த wav கோப்பை உரையாக மாற்று"]),
        ):
            choose(names)
            for command in commands:
                field.fill(command);expect(hint).to_be_hidden()
                assert send.get_attribute("aria-describedby")==recipient,(command,send.get_attribute("aria-describedby"))
        clear()
    # Keyless and ready no-source (no file picker, no new permission).
    for command,_ in NOVEL:hold(command,[])
    # Keyless attach using existing exact supported selection, then change
    # draft to unsupported. Ready broader ordinary source selection untouched.
    if ready:
        for command,name in NOVEL:
            choose([name]);hold(command,[name])
        choose(["wrong.txt"]);hold("Delete page 3 from this PDF",["wrong.txt"])
    else:
        for command,name,prepare in (
            ("Change the delimiter in this CSV to semicolon","a.csv","Analyze this CSV"),
            ("Delete page 3 from this PDF","a.pdf","Extract text from this PDF"),
            ("Insert a paragraph in this Word document","a.docx","Extract text from this Word document"),
            ("Read text from this image","a.png","Rotate this image 90 degrees clockwise"),
            ("Delete the second slide from this PowerPoint","a.pptx","Extract text from this PowerPoint"),
            ("Delete page 3 from this PDF; then save it in Google Drive","a.pdf","Extract text from this PDF"),
            ("Delete page 3 from this PDF, then save it in Google Drive","a.pdf","Extract text from this PDF"),
            ("Delete page 3 from this PDF and then save it in Google Drive","a.pdf","Extract text from this PDF"),
            ("Delete page 3 from this PDF. Save it in Google Drive","a.pdf","Extract text from this PDF"),
            ("Delete page 3 from this PDF & save it in Google Drive","a.pdf","Extract text from this PDF"),
            ("Convert this attached DOCX to PDF, then save it in my Google Drive","a.docx","Extract text from this Word document"),
            ("Convert this local CSV to JSON, then show a guide in my website","a.csv","Analyze this CSV"),
        ):
            choose([name],prepare);hold(command,[name])
        choose(["a.csv"],"Analyze this CSV");hold("Delete page 3 from this PDF",["a.csv"])
    # Exact no-source old Analyze previously fell through. Mixed and overlong
    # local action now deliberately refuse, not disguised as exact execution.
    clear();hold("Analyze this CSV",[])
    choose(["a.csv"],"Analyze this CSV")
    hold("Analyze this CSV"+" x"*200,["a.csv"])
    clear()
    for q in ORDINARY:field.fill(q);expect(hint).to_be_hidden()
    if ready:
        for q in ("What is in this file?","Create a report about these ZIP files","Sort by date in my email","Add a column to a PowerPoint slide",'Find "convert this PDF to Word" online',"Convert this PDF from Google Drive","Export this PDF as DOCX, from Google Drive",'Explain "delete page 3 from this PDF; then save it in Google Drive"'):
            choose(["a.csv"]);field.fill(q);expect(hint).to_be_hidden();expect(send).to_be_enabled()
            before=p.evaluate("()=>[refusalReads,refusalWorkers]");allow[0]=True;tap(send)
            expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary route blocked")
            p.wait_for_function("()=>!readingFiles&&!input.readOnly")
            assert not allow[0];keep(["a.csv"],q,before)
        clear()
        # Existing shared provider disclosure remains ordinary; private
        # refusal takes precedence without opening consent or provider.
        p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
        field.fill("Ordinary synthetic question");expect(hint).to_be_hidden();expect(send).to_have_attribute("aria-describedby","shared-recipient-description")
        hold("Delete page 3 from this PDF",[])
        p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    clear()
    # An actual pending task and a programmatic stale submit cannot enter the
    # new refusal path (task lock wins and no bytes/POST).
    token=next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session")
    task=pending_task(workspace,owner,digest(token))
    p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    p.evaluate("""q=>{input.disabled=false;input.value=q;input.dispatchEvent(new Event('input',{bubbles:true}));
        form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}""","Delete page 3 from this PDF")
    expect(hint).to_be_hidden();expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task")
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    clear();hold("Delete page 3 from this PDF",[])
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
    field.fill("Delete page 3 from this PDF")
    if not ready:expect(send).to_be_disabled();expect(hint).to_be_hidden()
    p.evaluate("()=>form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))")
    expect(p.locator("#turn-status")).to_have_text(STATUS)
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    clear()
    if ready:
        field.fill("Synthetic held ordinary turn");stop[0]=True;tap(send)
        deadline=monotonic()+10
        while not held and monotonic()<deadline:p.wait_for_timeout(20)
        assert len(held)==1 and not stop[0]
        field.fill("Delete page 3 from this PDF");expect(hint).to_be_hidden()
        stopbtn=p.get_by_role("button",name="Stop",exact=True);expect(stopbtn).to_be_enabled();tap(stopbtn)
        held.pop().abort();expect(send).to_be_visible()
        expect(hint).to_be_visible()
        assert field.input_value()=="Delete page 3 from this PDF"
    assert not outside and not unexpected and not errors,(outside,unexpected,errors)
    assert p.evaluate("()=>[refusalReads,refusalWorkers]")==[0,0]
    assert len(ordinary)==(8 if ready else 0),ordinary
    ctx.close()
    print(f"PASS {browser.browser_type.name} {width} ready={ready}: private unsupported/missing/wrong pairs, exact previous recipients, EN/TA/mixed/quoted/ordinary controls, actual task/Temp/Stop, zero file reads/worker/unexpected POST",flush=True)

def failure_case(browser,origin,mode):
    """Actual failed same-origin script: no selected bytes may fall through."""
    ctx=browser.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,service_workers="block")
    outside=[];bad=[];ordinary=[];assets=[];errors=[];asset_requests=[];asset_responses=[]
    expected_status=503 if mode=="503" else 200
    def guard(route):
        req=route.request;u=req.url
        if not u.startswith(origin+"/"):outside.append("outside");return route.abort()
        if u==origin+"/private-file-intent.js":
            assets.append(mode)
            asset_requests.append({"method":req.method,"type":req.resource_type,
                                   "navigation":req.is_navigation_request(),"syntheticStatus":expected_status})
            if mode=="503":return route.fulfill(status=503,body="Synthetic unavailable")
            body={"noncallable":"window.privateFileMustHold=7;",
                  "throws":"window.privateFileMustHold=()=>{throw Error('Synthetic failed decision');};",
                  "nonboolean":"window.privateFileMustHold=()=>({kind:'invalid'});"}[mode]
            return route.fulfill(status=200,content_type="text/javascript",body=body)
        if req.method=="POST":
            if u.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif u.endswith("/api/chat") and req.post_data_json.get("message")=="Ordinary no-file fixture":
                ordinary.append("typed route");return route.fulfill(status=403,content_type="application/json",body='{"error":"Synthetic ordinary chat blocked"}')
            else:bad.append(u.removeprefix(origin));return route.abort()
        return route.continue_()
    ctx.route("**/*",guard)
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic failed-script fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    def observe_asset(resp):
        if resp.url==origin+"/private-file-intent.js":
            asset_responses.append({"status":resp.status,"type":resp.request.resource_type})
    p.on("response",observe_asset)
    p.add_init_script("""(()=>{
      window.reads=0;window.workers=0;
      const raw=Blob.prototype.arrayBuffer;
      window.actualSource=async f=>Array.from(new Uint8Array(await raw.call(f)));
      for(const k of ['arrayBuffer','text','stream']){const old=Blob.prototype[k];if(old)Blob.prototype[k]=function(...a){if(this instanceof File)reads++;return old.apply(this,a);};}
      for(const k of ['readAsArrayBuffer','readAsDataURL','readAsText','readAsBinaryString']){const old=FileReader.prototype[k];if(old)FileReader.prototype[k]=function(...a){if(a[0] instanceof File)reads++;return old.apply(this,a);};}
      const Real=window.Worker;window.Worker=class extends Real{constructor(...args){super(...args);workers++;}};
    })()""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_load_state("load",timeout=10000)
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&chatReady&&typeof routeDeviceTableAnalysis==='function'")
    # This adjacent static defer script has the same logical loading
    # contract as unit-conversion.js. Bound only the proven engine's 503
    # duplicate physical observation, never a second element/app retry.
    def script_shape():
        return p.evaluate("url=>Array.from(document.scripts).filter(s=>s.src===url).map(s=>({src:s.getAttribute('src'),defer:s.defer,async:s.async}))",origin+"/private-file-intent.js")
    shape=script_shape();count=len(assets)
    boot=p.evaluate("()=>({ready:chatReady,statusResolved:workspaceStatusResolved,classifierType:typeof window.privateFileMustHold})")
    allowed_counts=(1,2) if browser.browser_type.name=="webkit" and mode=="503" else (1,)
    diagnosis={"engine":browser.browser_type.name,"mode":mode,"boot":boot,"scriptElements":shape,
               "assetModes":assets,"assetRequests":asset_requests,"assetResponses":asset_responses,"pageErrorCount":len(errors)}
    assert boot["ready"] is True and boot["statusResolved"] is True,diagnosis
    assert shape==[{"src":"/private-file-intent.js","defer":True,"async":False}],diagnosis
    assert count in allowed_counts and assets==[mode]*count,diagnosis
    assert asset_requests==[{"method":"GET","type":"script","navigation":False,"syntheticStatus":expected_status}]*count,diagnosis
    assert asset_responses==[{"status":expected_status,"type":"script"}]*count,diagnosis
    assert boot["classifierType"]==("undefined" if mode=="503" else "number" if mode=="noncallable" else "function"),diagnosis
    field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#"+HINT)
    field.fill("Analyze this CSV");p.locator("#attachments").set_input_files(payload("a.csv"))
    # Earlier independently verified exact handlers retain precedence,
    # regardless of failure in this later safety net.
    expect(hint).to_be_hidden();expect(send).to_have_attribute("aria-describedby","table-recipient-description");send.tap()
    modal=p.get_by_role("dialog",name="Analyze table on device",exact=True)
    expect(modal).to_be_visible();modal.get_by_role("button",name="Cancel",exact=True).tap();expect(modal).to_have_count(0)
    for command in ("Delete page 3 from this PDF","What is in this file?"):
        field.fill(command);expect(hint).to_contain_text("File safety check unavailable. Reload")
        expect(send).to_have_attribute("aria-describedby",HINT);expect(send).to_be_enabled();send.tap()
        expect(p.locator("#turn-status")).to_have_text("File safety check unavailable. Reload before sending selected files. No file or chat sent; your draft and files are retained.")
        assert field.input_value()==command and p.evaluate("()=>selectedFiles.map(f=>f.name)")==["a.csv"]
        assert p.evaluate("async()=>actualSource(selectedFiles[0])")==list(SELECTED)
        assert p.evaluate("()=>[reads,workers]")==[0,0] and not bad and not outside
    p.evaluate("()=>clearAttachments()")
    field.fill("Ordinary no-file fixture");expect(hint).to_be_hidden();expect(send).to_be_enabled();send.tap()
    deadline=monotonic()+8
    while not ordinary and monotonic()<deadline:p.wait_for_timeout(20)
    assert ordinary==["typed route"] and not bad and not outside and not errors,(bad,outside,errors)
    assert script_shape()==shape and assets==[mode]*count,diagnosis
    assert asset_requests==[{"method":"GET","type":"script","navigation":False,"syntheticStatus":expected_status}]*count,diagnosis
    assert asset_responses==[{"status":expected_status,"type":"script"}]*count,diagnosis
    ctx.close();print(f"PASS {browser.browser_type.name} synthetic refusal module {mode}: exact local handler retained, selected ordinary and local intent fail closed, no-file chat unchanged, 0 byte reads/worker/attachment POST",flush=True)

def main():
    widths={int(x) for x in os.getenv("PRIVATE_REFUSAL_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("PRIVATE_REFUSAL_ENGINE","chromium,webkit").split(","):
            kwargs={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:kwargs["executable_path"]=custom
            if engine=="chromium":kwargs["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**kwargs)
            try:
                for ready in (False,True):
                    adapter=Adapter(ready);root=Path(tmp)/(engine+("-ready" if ready else "-keyless"))
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        for w in widths:
                            if not ready or w==390:exercise(browser,server,origin,w,ready)
                        if ready:
                            for mode in ("503","noncallable","throws","nonboolean"):failure_case(browser,origin,mode)
                        assert not adapter.calls,adapter.calls
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
