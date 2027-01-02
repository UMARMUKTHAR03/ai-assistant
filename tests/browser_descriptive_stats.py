"""Real ordinary-chat exact literal-list descriptive statistics, keyless/ready and scope."""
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
from tests.test_descriptive_stats import EN,TA,ANSWER,PREFIX

RECIPIENT="stats-recipient-description"
ORDINARY=("Calculate descriptive statistics for data using Python","How do I calculate descriptive statistics?","Calculate descriptive statistics for the dataset using R","Describe mean and median","Explain descriptive statistics")
RAW=b"Synthetic table,not a stats operand\nA,1\n"
BAD=tuple(PREFIX+x for x in ("[]","[x,2]","[1/0,2]","[1,2,3] and explain another problem","the attached data"))
def exercise(browser,server,origin,w,h,touch,local=False,ready=False):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",locale="en-US",reduced_motion="reduce")
    outside=[];unexpected=[];errors=[];calls=[];ordinary=[];hold=[False];held=[];allow_attach=[False];ordinary_attach=[]
    def guard(route):
        r=route.request;url=r.url
        if not url.startswith(origin+"/"):outside.append("external");return route.abort()
        if r.method=="POST":
            if url.endswith("/api/math-statistics"):
                body=r.post_data_json;assert set(body)=={"message","generation","requestId","threadId"} and "x-oxygen-provider" not in r.headers
                calls.append(body)
                if hold[0]:hold[0]=False;held.append(route);return
            elif url.endswith("/api/chat") and ready and r.post_data_json.get("message")==ORDINARY[-1]:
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
        r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic stats fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof localStatsIntent==='function'")
    assert p.evaluate("()=>chatReady") is ready
    if not local:[(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True);tap=lambda x:x.tap() if touch else x.click()
    assert p.evaluate("()=>exactToolRegistry.map(t=>[t.id,t.endpoint])")==[
        ["local.current_clock","/api/current-clock"],["local.exact_algebra","/api/math-solve"],
        ["local.polynomial_derivative","/api/math-derivative"],["local.polynomial_integral","/api/math-integral"],
        ["local.unit_conversion","/api/unit-convert"],["local.linear_system","/api/math-system"],["local.matrix_operations","/api/math-matrix"],["local.descriptive_statistics","/api/math-statistics"],["local.combinatorial_probability","/api/math-probability"]]
    for q in ORDINARY:
        field.fill(q);assert p.evaluate("()=>localStatsIntent(input.value)===false")
        expect(send).not_to_have_attribute("aria-describedby",RECIPIENT)
    if ready:
        field.fill(ORDINARY[-1]);expect(send).to_be_enabled();tap(send)
        p.wait_for_function("m=>!activeSendingTurn()&&visibleMessages.at(-1)?.content===m",arg="Mock reply: "+ORDINARY[-1])
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    else:expect(send).to_be_disabled()
    def ask(message,wanted,wrapped=False):
        raw="\n"+(" "*200)+message+(" "*200)+"\n" if wrapped else message
        field.fill(raw);expect(field).to_have_value(raw);expect(send).to_be_enabled()
        expect(send).to_have_attribute("aria-describedby",RECIPIENT);expect(send).to_have_accessible_description("Built-in exact descriptive statistics. No model or external Internet lookup.")
        before=len(calls);tap(send)
        p.wait_for_function("m=>!activeSendingTurn()&&visibleMessages.at(-1)?.role==='assistant'&&visibleMessages.at(-1).content.includes(m)",arg=wanted)
        assert len(calls)==before+1 and calls[-1]["message"]==message
        assert p.evaluate("()=>visibleMessages.at(-2).requestId")==calls[-1]["requestId"]
        out=p.evaluate("()=>visibleMessages.at(-1)");assert not out.get("sources");return out
    first=ask(EN,ANSWER,True);assert "Σx² − (Σx)²/n" in first["content"] and "Σ(x−μ)²/n = 19/16" in first["content"] and "Σ(x−μ)²/(n−1) = 19/12" in first["content"]
    tid=p.evaluate("()=>activeThreadId");assert re.fullmatch("[0-9a-f-]{36}",tid)
    p.reload(wait_until="domcontentloaded");p.wait_for_function("id=>activeThreadId===id&&visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('mean = (9)/4 = 9/4'))",arg=tid)
    assert p.evaluate("()=>visibleMessages.find(m=>m.role==='assistant').content")==first["content"]
    ask(TA,ANSWER,True)
    exact=ask(PREFIX+"[-.5,1/2]","`Σ(x−μ)²/n = 1/4`")
    assert "Population standard deviation:** `1/2`" in exact["content"] and "Sample standard deviation:** `√(1/2)`" in exact["content"] and "No mode" in exact["content"]
    ask(PREFIX+"[1,1,2,2,3]","`[1, 2]`, each occurs 2 times")
    ask(PREFIX+"[3]","Sample variance and sample standard deviation are undefined")
    ask(PREFIX+"[2,2,2]","Σ(x−μ)²/n = 0")
    for q in BAD:
        out=ask(q,"No answer was guessed");assert "Population variance" not in out["content"]
    if ready:
        p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
        assert p.evaluate("()=>sharedDemoSelected()")
        ask(PREFIX+"[1,2,3]","`Σ(x−μ)²/(n−1) = 1`")
        p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    for q in (PREFIX+"[1,\n2]",PREFIX+"["*181,PREFIX+"[1,\u200b2]"):
        before=len(calls);field.fill(q);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby",RECIPIENT)
        tap(send);expect(p.locator("#turn-status")).to_contain_text("Nothing uploaded or sent to a model");expect(field).to_have_value(q);assert len(calls)==before
    if not local:
        p.locator("#attachments").set_input_files({"name":"source.csv","mimeType":"text/csv","buffer":RAW})
        assert p.evaluate("()=>selectedFiles.length===1")
        for q in (EN,TA,*BAD[:3],"Calculate descriptive statistics for the attached data","Calculate descriptive statistics for this CSV","Calculate descriptive statistics for data from this file"):
            before=len(calls);field.fill(q);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby",RECIPIENT)
            tap(send);expect(p.locator("#turn-status")).to_contain_text("Nothing uploaded or sent to a model");expect(field).to_have_value(q);assert len(calls)==before and not unexpected
        assert p.evaluate("async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('')")==hashlib.sha256(RAW).hexdigest()
        if ready:
            field.fill("What is in this CSV?");expect(send).not_to_have_attribute("aria-describedby",RECIPIENT);allow_attach[0]=True;tap(send)
            expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment prevented");p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert len(ordinary_attach)==1
        p.evaluate("()=>clearAttachments()")
    field.fill("");assert p.evaluate("()=>document.documentElement.scrollWidth<=innerWidth+2")
    if w==390:
        hold[0]=True;field.fill(PREFIX+"[99,1,2]");tap(send);p.wait_for_function("()=>Boolean(activeSendingTurn())")
        for _ in range(200):
            if held:break
            p.wait_for_timeout(20)
        assert len(held)==1;tap(p.get_by_role("button",name="Stop",exact=True));p.wait_for_function("()=>!activeSendingTurn()")
        try:held.pop().abort()
        except Exception:pass
        p.reload(wait_until="domcontentloaded");p.wait_for_function("id=>activeThreadId===id&&!input.disabled",arg=tid)
        assert not p.evaluate("()=>visibleMessages.some(m=>m.content.includes('[99,1,2]'))")
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'&&!input.disabled")
    before=c.request.get(origin+"/api/conversations").json()["conversations"]
    ask(PREFIX+"[12,4]","`sum = 16`")
    assert c.request.get(origin+"/api/conversations").json()["conversations"]==before
    p.evaluate("id=>switchThread(id)",tid);p.wait_for_function("id=>activeThreadId===id&&visibleMessages.some(m=>m.content.includes('mean = (9)/4 = 9/4'))",arg=tid)
    assert not p.evaluate("()=>visibleMessages.some(m=>m.content.includes('[12,4]'))")
    if not local and w==390:
        token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session");task=pending_task(workspace,owner,digest(token));target=task["threadId"]
        p.evaluate("id=>switchThread(id)",target);p.wait_for_function("()=>delegatedTaskPending()");before=len(calls)
        p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN)
        expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");assert len(calls)==before
        p.evaluate("id=>switchThread(id)",tid);p.wait_for_function("id=>activeThreadId===id&&!input.disabled",arg=tid);ask(PREFIX+"[7,2,1]","`sum = 10`")
        assert workspace.delegated_tasks.status(target)["state"]=="queued"
        workspace.delegated_tasks.control("cancel",task["id"],0,lambda:True)
        p.evaluate("id=>switchThread(id)",target);p.wait_for_function("id=>activeThreadId===id&&!delegatedTaskPending()&&!input.disabled",arg=target)
        ask(EN,ANSWER);assert workspace.delegated_tasks.status(target)["state"]=="cancelled"
    assert not outside and not unexpected and not errors,(outside,unexpected,errors)
    assert ordinary==([ORDINARY[-1]] if ready else []) and len(ordinary_attach)==int(ready and not local),ordinary
    assert len(calls)==6+len(BAD)+1+int(ready)+(3 if w==390 and not local else int(w==390)),calls
    c.close();print(f"PASS {browser.browser_type.name} {w} {'accountless' if local else 'signed-in'} ready={ready}: literal rational list exact measures, both variances, modes and radical/undefined deviations, EN/TA, exact saved/Temp, ordinary/selected-file/Stop/pending/shared scope gates, no model/upload/external for statistics",flush=True)

def unavailable(browser,origin,ready,mode):
    """Actual optional calculator script unavailable; only its explicit
    supported wrapper is refused, not unrelated ordinary file/chat routes."""
    c=browser.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,service_workers="block")
    outside=[];bad=[];ordinary=[];assets=[];responses=[];errors=[];allow=[False];expected=503 if mode=="503" else 200
    def guard(route):
        req=route.request;u=req.url
        if not u.startswith(origin+"/"):outside.append("outside");return route.abort()
        if u==origin+"/math-statistics.js":
            assets.append((req.method,req.resource_type,req.is_navigation_request(),expected))
            if mode=="503":return route.fulfill(status=503,body="Synthetic unavailable")
            return route.fulfill(status=200,content_type="text/javascript",body="window.localStatsIntent=7;window.localStatsBounded=()=>false;")
        if req.method=="POST":
            if u.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and allow[0] and u.endswith("/api/attachments"):
                allow[0]=False;ordinary.append("ordinary attachment initiation");return route.fulfill(status=403,content_type="application/json",body='{"error":"Synthetic ordinary attachment prevented before transmission."}')
            else:bad.append(u.removeprefix(origin));return route.abort()
        return route.continue_()
    c.route("**/*",guard)
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic unavailable stats fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    p.on("response",lambda resp:responses.append((resp.status,resp.request.resource_type)) if resp.url==origin+"/math-statistics.js" else None)
    p.add_init_script("""(()=>{
      window.statsReads=0;window.statsWorkers=0;const raw=Blob.prototype.arrayBuffer;window.actualStatsSource=async f=>Array.from(new Uint8Array(await raw.call(f)));
      for(const k of ['arrayBuffer','text','stream']){const old=Blob.prototype[k];if(old)Blob.prototype[k]=function(...a){if(this instanceof File)statsReads++;return old.apply(this,a);};}
      for(const k of ['readAsArrayBuffer','readAsDataURL','readAsText','readAsBinaryString']){const old=FileReader.prototype[k];if(old)FileReader.prototype[k]=function(...a){if(a[0] instanceof File)statsReads++;return old.apply(this,a);};}
      const Real=window.Worker;window.Worker=class extends Real{constructor(...args){super(...args);statsWorkers++;}};
    })()""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_load_state("load",timeout=10000)
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&statsDecision('Calculate descriptive statistics for [1,2,2,4]').unavailable")
    shape=p.evaluate("url=>Array.from(document.scripts).filter(s=>s.src===url).map(s=>({src:s.getAttribute('src'),defer:s.defer,async:s.async}))",origin+"/math-statistics.js")
    count=len(assets);allowed=(1,2) if browser.browser_type.name=="webkit" and mode=="503" else (1,)
    diagnostic={"shape":shape,"requests":assets,"responses":responses,"errors":errors}
    assert p.evaluate("()=>chatReady") is ready
    assert shape==[{"src":"/math-statistics.js","defer":True,"async":False}] and count in allowed and assets==[("GET","script",False,expected)]*count and responses==[(expected,"script")]*count,diagnostic
    field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True);picker=p.locator("#attachments")
    picker.set_input_files({"name":"a.csv","mimeType":"text/csv","buffer":RAW});field.fill("Analyze this CSV");expect(send).to_have_attribute("aria-describedby","table-recipient-description");send.tap()
    modal=p.get_by_role("dialog",name="Analyze table on device",exact=True);expect(modal).to_be_visible();modal.get_by_role("button",name="Cancel",exact=True).tap();expect(modal).to_have_count(0)
    for q in (EN,TA,PREFIX+"data from this file",PREFIX+"this CSV?",PREFIX+"the attached data"):
        field.fill(q);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby",RECIPIENT)
        expect(send).to_have_accessible_description("Descriptive statistics calculator unavailable. Reload before using it. Nothing uploaded.")
        send.tap();expect(p.locator("#turn-status")).to_contain_text("Descriptive statistics calculator unavailable. Reload")
        expect(field).to_have_value(q);assert p.evaluate("async()=>actualStatsSource(selectedFiles[0])")==list(RAW)
        assert p.evaluate("()=>[statsReads,statsWorkers]")==[0,0] and not bad and not outside
    field.fill("Calculate descriptive statistics for data using Python");expect(send).not_to_have_attribute("aria-describedby",RECIPIENT)
    field.fill("What is in this CSV?");expect(send).not_to_have_attribute("aria-describedby",RECIPIENT)
    if ready:
        allow[0]=True;send.tap();expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment prevented");p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert ordinary==["ordinary attachment initiation"] and not allow[0]
    else:expect(send).to_be_disabled()
    assert not outside and not bad and not errors and assets==[("GET","script",False,expected)]*count and responses==[(expected,"script")]*count,diagnostic
    c.close();print(f"PASS {browser.browser_type.name} ready={ready} unavailable stats {mode}: explicit local EN/TA reload refusal, selected source intact, no private bytes/worker/POST, earlier table and ordinary unchanged",flush=True)

def main():
    widths={int(x) for x in os.getenv("STATS_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("STATS_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for local,ready in [(False,False),(False,True)]+([(True,False)] if engine=="chromium" and 1363 in widths else []):
                    if ready and 390 not in widths:continue
                    adapter=Adapter(ready);root=Path(tmp)/f"{engine}-{local}-{ready}";root.mkdir()
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=Chat(root/"local.sqlite3",adapter) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    if not local:srv.accounts=Accounts(root/"accounts",lambda path:Chat(path,adapter));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w in ([1363] if local else [390] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,srv,origin,w,844 if w<=390 else 936,w<=390,local=local,ready=ready)
                        if not local and 390 in widths:
                            for mode in ("503","noncallable"):unavailable(browser,origin,ready,mode)
                        assert adapter.calls==([ORDINARY[-1]] if ready else []),adapter.calls
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()
if __name__=="__main__":main()
