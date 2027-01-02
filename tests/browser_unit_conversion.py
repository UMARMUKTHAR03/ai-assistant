"""Actual keyless, ordinary ready and retained shared-mode unit conversion."""
import hashlib,os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.test_sky_local_tool_preview import pending_task
from tests.test_unit_conversion import EN,TA,ANSWER

RECIPIENT="unit-recipient-description"
ORDINARY=("Convert 5 USD to AED","Convert 2 JPEG files to PNG","Convert 1 in this file to text",
          'Write a guide about "Convert 5 km to mi; Convert 1 kg to g"',
          "How do I convert 5 km to miles?","Explain conversion of units")
UNSUPPORTED=("Convert 1 oz to g","Convert 1 gal to L","Convert 1 ton to kg","Convert 1 kg to m",
             "Convert -0.000001 K to °C","Convert 1e3 m to km","Convert 5km to mi",
             "Convert 1 km to miles and send","Convert 1 km to miles\nOpen settings",
             "Convert 1 m² to cm²","Convert 1 kg to","Convert 1 kg to g "+"x"*181,
             "5 oz ஐ g ஆக மாற்று","Convert 1 km to km\u200b")
NEAR=("Convert km to mi","Convert from km to mi","Convert the attached measurements to kg",
      "Convert this file to kg","Convert the values in this file from kg to lb",
      "Convert 5 kg into lb","Convert 5 kg in lb","Convert 5 kg as lb","km ஐ mi ஆக மாற்று",
      "Write a report then Convert 5 km to mi","Open settings, then Convert 5 km to mi",
      "Open settings; Convert 5 km to mi","Open settings. Convert 5 km to mi",
      "Open settings & Convert 5 km to mi")
RAW=b"Synthetic attached data; not an authorized measurement source."
MIXED_CALCULUS=("Differentiate x^2 and then Convert 1 km to m","Integrate x and then Convert 1 km to m",
                "வகையிடு: x^2 and then Convert 1 km to m","தொகையிடு: x and then Convert 1 km to m")
MIXED_UNIT=("Convert 1 km to m and then Differentiate x^2","Convert 1 km to m and then Integrate x",
            "1 km ஐ m ஆக மாற்று; வகையிடு: x^2","1 km ஐ m ஆக மாற்று; தொகையிடு: x")
COMPOUND_NOTICE="Use one supported calculation at a time in an ordinary typed chat. Compound requests are not supported. Nothing uploaded or sent to a model; your draft is retained."

def exercise(browser,server,origin,w,h,touch,*,local=False,ready=False):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",locale="en-US",reduced_motion="reduce")
    outside=[];unexpected=[];errors=[];calls=[];ordinary=[];hold=[False];held=[];allow_attach=[False];ordinary_attach=[]
    def guard(route):
        r=route.request;url=r.url
        if not url.startswith(origin+"/"):outside.append("external");return route.abort()
        if r.method=="POST":
            if url.endswith("/api/unit-convert"):
                body=r.post_data_json;assert set(body)=={"message","generation","requestId","threadId"} and "x-oxygen-provider" not in r.headers
                calls.append(body)
                if hold[0]:hold[0]=False;held.append(route);return
            elif url.endswith("/api/chat") and ready:
                ordinary.append(r.post_data_json["message"])
            elif url.endswith("/api/attachments") and ready and allow_attach[0]:
                allow_attach[0]=False;ordinary_attach.append("ordinary attachment initiation")
                return route.fulfill(status=403,content_type="application/json",body='{"error":"Synthetic ordinary attachment prevented before transmission."}')
            elif url.endswith("/api/workspace") and r.post_data_json.get("action") in {"list","favorite-state"}:pass
            else:unexpected.append(url.removeprefix(origin));return route.abort()
        return route.continue_()
    c.route("**/*",guard)
    if not local:
        prior={o for o,_ in server.accounts.workspaces_snapshot()}
        r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic unit fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof localUnitIntent==='function'")
    assert p.evaluate("()=>chatReady") is ready
    if not local:[(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True);tap=lambda x:x.tap() if touch else x.click()
    assert p.evaluate("()=>exactToolRegistry.map(t=>[t.id,t.endpoint])")==[
        ["local.current_clock","/api/current-clock"],["local.exact_algebra","/api/math-solve"],
        ["local.polynomial_derivative","/api/math-derivative"],["local.polynomial_integral","/api/math-integral"],
        ["local.unit_conversion","/api/unit-convert"],["local.linear_system","/api/math-system"],["local.matrix_operations","/api/math-matrix"],["local.descriptive_statistics","/api/math-statistics"],["local.combinatorial_probability","/api/math-probability"]]
    for message in ORDINARY:
        field.fill(message);assert p.evaluate("()=>localUnitIntent(input.value)===false")
        expect(send).not_to_have_attribute("aria-describedby",RECIPIENT)
    if ready:
        field.fill(ORDINARY[-1]);expect(send).to_be_enabled();tap(send)
        p.wait_for_function("m=>!activeSendingTurn()&&visibleMessages.at(-1)?.content===m",arg="Mock reply: "+ORDINARY[-1])
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    else:expect(send).to_be_disabled()
    def ask(message,wanted,wrapped=False):
        raw="\n"+(" "*200)+message+(" "*200)+"\n" if wrapped else message
        field.fill(raw);assert field.input_value()==raw;expect(send).to_be_enabled()
        expect(send).to_have_attribute("aria-describedby",RECIPIENT);expect(send).to_have_accessible_description("Built-in exact unit converter. No model or external Internet lookup.")
        before=len(calls);tap(send)
        p.wait_for_function("m=>!activeSendingTurn()&&visibleMessages.at(-1)?.role==='assistant'&&visibleMessages.at(-1).content.includes(m)",arg=wanted)
        assert len(calls)==before+1 and calls[-1]["message"]==message
        assert p.evaluate("()=>visibleMessages.at(-2).requestId")==calls[-1]["requestId"]
        result=p.evaluate("()=>visibleMessages.at(-1)");assert not result.get("sources")
        return result
    first=ask(EN,ANSWER,True);assert "3.10685596 mi" in first["content"]
    tid=p.evaluate("()=>activeThreadId");assert re.fullmatch("[0-9a-f-]{36}",tid)
    p.reload(wait_until="domcontentloaded");p.wait_for_function("id=>activeThreadId===id&&visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('78125/25146 mi'))",arg=tid)
    assert p.evaluate("()=>visibleMessages.find(m=>m.role==='assistant').content")==first["content"]
    ask(TA,"98.6 °F = 37 °C",True)
    ask("Convert 1 US liquid gal to mL","3785.411784 mL")
    ask("Convert 16 avoirdupois oz to lb","16 avoirdupois oz = 1 lb")
    ask("Convert 0 K to °F","-459.67 °F")
    if ready:
        p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
        assert p.evaluate("()=>sharedDemoSelected()")
        ask("5 கிலோமீட்டர் ஐ மீட்டர் ஆக மாற்று","5 km = 5000 m")
        p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    for message in (*UNSUPPORTED,*NEAR):
        before=len(calls);field.fill(message);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby",RECIPIENT)
        tap(send);expect(p.locator("#turn-status")).to_contain_text("Nothing uploaded or sent to a model")
        assert field.input_value()==message and len(calls)==before and not unexpected and not outside
    for message in MIXED_CALCULUS:
        before=len(calls);field.fill(message);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby",RECIPIENT)
        expect(send).to_have_accessible_description(COMPOUND_NOTICE)
        assert p.evaluate("()=>derivativeRecipientDesc.hidden&&integralRecipientDesc.hidden")
        tap(send);expect(p.locator("#turn-status")).to_have_text(COMPOUND_NOTICE)
        assert field.input_value()==message and len(calls)==before and not unexpected and not outside
    for message in MIXED_UNIT:
        before=len(calls);field.fill(message);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby",RECIPIENT)
        tap(send);expect(p.locator("#turn-status")).to_contain_text("Nothing uploaded or sent to a model")
        assert field.input_value()==message and len(calls)==before and not unexpected
    if not local:
        p.locator("#attachments").set_input_files({"name":"local.txt","mimeType":"text/plain","buffer":RAW})
        assert p.evaluate("()=>selectedFiles.length===1")
        for message in (EN,TA,*UNSUPPORTED[:4],*NEAR):
            before=len(calls);field.fill(message);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby",RECIPIENT)
            tap(send);expect(p.locator("#turn-status")).to_contain_text("Nothing uploaded or sent to a model")
            assert field.input_value()==message and len(calls)==before and not unexpected
        for message,recipient in zip(MIXED_CALCULUS,("derivative-recipient-description","integral-recipient-description","derivative-recipient-description","integral-recipient-description")):
            before=len(calls);field.fill(message);expect(send).to_have_attribute("aria-describedby",recipient)
            tap(send);expect(p.locator("#turn-status")).to_contain_text("Use one bounded typed polynomial")
            assert field.input_value()==message and len(calls)==before and not unexpected
        sha=p.evaluate("async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('')")
        assert sha==hashlib.sha256(RAW).hexdigest()
        if ready:
            field.fill("Summarize the attached document");expect(send).not_to_have_attribute("aria-describedby",RECIPIENT)
            allow_attach[0]=True;tap(send)
            expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment prevented")
            p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert len(ordinary_attach)==1
        p.evaluate("()=>clearAttachments()")
    field.fill("")
    assert p.evaluate("()=>document.documentElement.scrollWidth<=innerWidth+2")
    if w==390:
        hold[0]=True;field.fill("Convert 999 km to m");tap(send);p.wait_for_function("()=>Boolean(activeSendingTurn())")
        for _ in range(200):
            if held:break
            p.wait_for_timeout(20)
        assert len(held)==1;tap(p.get_by_role("button",name="Stop",exact=True));p.wait_for_function("()=>!activeSendingTurn()")
        try:held.pop().abort()
        except Exception:pass
        p.reload(wait_until="domcontentloaded");p.wait_for_function("id=>activeThreadId===id&&!input.disabled",arg=tid)
        assert not p.evaluate("()=>visibleMessages.some(m=>m.content.includes('999 km to m'))")
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'&&!input.disabled")
    before=c.request.get(origin+"/api/conversations").json()["conversations"]
    ask("Convert 1 day to min","1 day = 1440 min")
    assert c.request.get(origin+"/api/conversations").json()["conversations"]==before
    p.evaluate("id=>switchThread(id)",tid);p.wait_for_function("id=>activeThreadId===id&&visibleMessages.some(m=>m.content.includes('78125/25146 mi'))",arg=tid)
    assert not p.evaluate("()=>visibleMessages.some(m=>m.content.includes('Convert 1 day to min'))")
    if not local and w==390:
        token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session")
        task=pending_task(workspace,owner,digest(token));target=task["threadId"]
        p.evaluate("id=>switchThread(id)",target);p.wait_for_function("()=>delegatedTaskPending()");before=len(calls)
        p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN)
        expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");assert len(calls)==before
        p.evaluate("id=>switchThread(id)",tid);p.wait_for_function("id=>activeThreadId===id&&!input.disabled",arg=tid);ask("Convert 3 m to cm","3 m = 300 cm")
        assert workspace.delegated_tasks.status(target)["state"]=="queued"
        workspace.delegated_tasks.control("cancel",task["id"],0,lambda:True)
        p.evaluate("id=>switchThread(id)",target);p.wait_for_function("id=>activeThreadId===id&&!delegatedTaskPending()&&!input.disabled",arg=target)
        ask("Convert 1 km to m","1 km = 1000 m");assert workspace.delegated_tasks.status(target)["state"]=="cancelled"
    assert not outside and not unexpected and not errors,(outside,unexpected,errors)
    assert ordinary==([ORDINARY[-1]] if ready else []),ordinary
    assert len(calls)==6+int(ready)+(3 if w==390 and not local else int(w==390)),calls
    print(f"PASS {browser.browser_type.name} {w} {'accountless' if local else 'signed-in'} ready={ready}: exact unit EN/Tamil, shared private ready, saved/Temp, malformed/ambiguous/selected file refusals, prior ordinary route, Stop and task fences where tested; no provider/upload/external.",flush=True);c.close()

def degraded(browser,origin,mode,ready):
    """Actual failed unit asset: earlier exact private route retained, later
    ordinary selected-file path denied without a read or upload."""
    c=browser.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,service_workers="block")
    outside=[];bad=[];ordinary=[];assets=[];errors=[];asset_requests=[];asset_responses=[]
    expected_status=503 if mode=="503" else 200
    def guard(route):
        req=route.request;url=req.url
        if not url.startswith(origin+"/"):outside.append("outside");return route.abort()
        if url==origin+"/unit-conversion.js":
            assets.append(mode)
            asset_requests.append({"method":req.method,"type":req.resource_type,
                                   "navigation":req.is_navigation_request(),"syntheticStatus":expected_status})
            if mode=="503":return route.fulfill(status=503,body="Synthetic unavailable")
            body={"noncallable":"window.localUnitIntent=7;window.localUnitBounded=()=>false;",
                  "throws":"window.localUnitIntent=()=>false;window.localUnitBounded=()=>{throw Error('Synthetic failed decision');};",
                  "nonboolean":"window.localUnitIntent=()=>true;window.localUnitBounded=()=>({kind:'invalid'});"}[mode]
            return route.fulfill(status=200,content_type="text/javascript",body=body)
        if req.method=="POST":
            if url.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and url.endswith("/api/chat") and req.post_data_json.get("message")=="Ordinary no-file fixture":
                ordinary.append("typed route");return route.fulfill(status=403,content_type="application/json",body='{"error":"Synthetic ordinary chat blocked"}')
            else:bad.append(url.removeprefix(origin));return route.abort()
        return route.continue_()
    c.route("**/*",guard)
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic unavailable unit fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    def observe_asset(resp):
        if resp.url==origin+"/unit-conversion.js":
            asset_responses.append({"status":resp.status,"type":resp.request.resource_type})
    p.on("response",observe_asset)
    p.add_init_script("""(()=>{
      window.unitFileReads=0;window.unitWorkers=0;
      const raw=Blob.prototype.arrayBuffer;
      window.actualUnitSource=async f=>Array.from(new Uint8Array(await raw.call(f)));
      for(const k of ['arrayBuffer','text','stream']){const old=Blob.prototype[k];if(old)Blob.prototype[k]=function(...a){if(this instanceof File)unitFileReads++;return old.apply(this,a);};}
      for(const k of ['readAsArrayBuffer','readAsDataURL','readAsText','readAsBinaryString']){const old=FileReader.prototype[k];if(old)FileReader.prototype[k]=function(...a){if(a[0] instanceof File)unitFileReads++;return old.apply(this,a);};}
      const Real=window.Worker;window.Worker=class extends Real{constructor(...args){super(...args);unitWorkers++;}};
    })()""")
    # Both the deferred application boot and the real document load must have
    # settled; do not relax the exact one fixed-asset interception invariant.
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_load_state("load",timeout=10000)
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof routeDeviceTableAnalysis==='function'")
    boot=p.evaluate("q=>({ready:chatReady,statusResolved:workspaceStatusResolved,intentType:typeof window.localUnitIntent,boundedType:typeof window.localUnitBounded,decisionNull:unitDecision(q)===null})",EN)
    # Modern WebKit27.2 actually observed two identical 503 script GETs
    # for this single static deferred element. Do not confuse that bounded
    # physical observation with a second logical script or app retry.
    def script_shape():
        return p.evaluate("url=>Array.from(document.scripts).filter(s=>s.src===url).map(s=>({src:s.getAttribute('src'),defer:s.defer,async:s.async}))",origin+"/unit-conversion.js")
    shape=script_shape();count=len(assets)
    allowed_counts=(1,2) if browser.browser_type.name=="webkit" and mode=="503" else (1,)
    diagnosis={"engine":browser.browser_type.name,"mode":mode,"expectedReady":ready,
               "boot":boot,"scriptElements":shape,"assetModes":assets,"assetRequests":asset_requests,
               "assetResponses":asset_responses,"pageErrorCount":len(errors)}
    assert boot["ready"] is ready and boot["statusResolved"] is True,diagnosis
    assert shape==[{"src":"/unit-conversion.js","defer":True,"async":False}],diagnosis
    assert count in allowed_counts and assets==[mode]*count,diagnosis
    assert asset_requests==[{"method":"GET","type":"script","navigation":False,"syntheticStatus":expected_status}]*count,diagnosis
    assert asset_responses==[{"status":expected_status,"type":"script"}]*count,diagnosis
    assert boot["decisionNull"] is True,diagnosis
    if mode=="503":
        assert boot["intentType"]==boot["boundedType"]=="undefined",diagnosis
    elif mode=="noncallable":
        assert boot["intentType"]=="number" and boot["boundedType"]=="function",diagnosis
    else:
        assert boot["intentType"]==boot["boundedType"]=="function",diagnosis
    field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#private-file-refusal-description")
    # Independently supported, earlier source-specific local route works
    # even when the later unit classifier is intentionally unavailable.
    source=b"Name,Value\nA,1\n";field.fill("Analyze this CSV")
    p.locator("#attachments").set_input_files({"name":"a.csv","mimeType":"text/csv","buffer":source})
    expect(hint).to_be_hidden();expect(send).to_have_attribute("aria-describedby","table-recipient-description");send.tap()
    dialog=p.get_by_role("dialog",name="Analyze table on device",exact=True)
    expect(dialog).to_be_visible();dialog.get_by_role("button",name="Cancel",exact=True).tap();expect(dialog).to_have_count(0)
    for command in (EN,TA,"Convert the attached measurements to kg","What is in this file?"):
        field.fill(command);expect(hint).to_contain_text("File safety check unavailable. Reload")
        expect(send).to_have_attribute("aria-describedby","private-file-refusal-description");expect(send).to_be_enabled();send.tap()
        expect(p.locator("#turn-status")).to_have_text("File safety check unavailable. Reload before sending selected files. No file or chat sent; your draft and files are retained.")
        assert field.input_value()==command and p.evaluate("()=>selectedFiles.map(f=>f.name)")==["a.csv"]
        assert p.evaluate("async()=>actualUnitSource(selectedFiles[0])")==list(source)
        assert p.evaluate("()=>[unitFileReads,unitWorkers]")==[0,0] and not bad and not outside
    p.evaluate("()=>clearAttachments()");field.fill("Ordinary no-file fixture");expect(hint).to_be_hidden()
    if ready:
        expect(send).to_be_enabled();send.tap()
        # Ordinary model failures belong to the pending conversation turn;
        # the composer status remains empty. No synthetic model request is sent.
        expect(p.get_by_role("log",name="Conversation").get_by_text("Synthetic ordinary chat blocked",exact=True)).to_be_visible()
        assert ordinary==["typed route"]
    else:expect(send).to_be_disabled();assert not ordinary
    assert not bad and not outside and not errors,(bad,outside,errors)
    assert script_shape()==shape and assets==[mode]*count,diagnosis
    assert asset_requests==[{"method":"GET","type":"script","navigation":False,"syntheticStatus":expected_status}]*count,diagnosis
    assert asset_responses==[{"status":expected_status,"type":"script"}]*count,diagnosis
    print(f"PASS {browser.browser_type.name} unit 390 ready={ready} degraded {mode}: earlier exact private source picker, selected unit/ordinary fail closed zero file read/worker/POST, ordinary no-source unchanged.",flush=True);c.close()

def main():
    widths={int(x) for x in os.getenv("UNIT_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("UNIT_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready,local in [(False,False),(True,False)]+([(False,True)] if engine=="chromium" and 1363 in widths else []):
                    if ready and 390 not in widths:continue
                    adapter=Adapter(ready);root=Path(tmp)/f"{engine}-{ready}-{local}";root.mkdir()
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=Chat(root/"local.sqlite3",adapter) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    if not local:server.accounts=Accounts(root,lambda path:Chat(path,adapter));server.local_personal_keys=False
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        rows=[(390,844,True)] if ready else [(1363,936,False)] if local else [(1363,936,False),(390,844,True),(320,640,True)]
                        for w,h,touch in rows:
                            if w in widths:exercise(browser,server,origin,w,h,touch,local=local,ready=ready)
                        if not local and 390 in widths:
                            for mode in ("503","noncallable","throws","nonboolean"):degraded(browser,origin,mode,ready)
                        assert adapter.calls==([ORDINARY[-1]] if ready else []),adapter.calls
                    finally:server.shutdown();server.server_close()
            finally:browser.close()
if __name__=="__main__":main()
