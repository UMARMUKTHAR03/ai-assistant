"""Actual ordinary-composer world clock with unavailable model, authenticated and local."""
import os,re,secrets
from datetime import datetime,timezone,timedelta
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from tests.browser_local_command_preflight import not_local, prepare_local
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet

class Adapter(MockAdapter):
    def __init__(self,ready):
        self.ready=ready
        self.calls=[]
    def status(self):
        return {"ready":self.ready,"message":"Synthetic model status for clock QA"}
    def reply(self,messages,**kw):
        self.calls.append(messages[-1]["content"])
        return super().reply(messages,**kw)

def exercise(browser,origin,width,height,touch,*,local=False,model_ready=False):
    ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,
                            service_workers="block",locale="en-US",reduced_motion="reduce")
    outside=[];post=[];clock_payloads=[];errors=[]
    def guard(route):
        r=route.request;u=r.url
        if not u.startswith(origin+"/"):
            outside.append("outside request");return route.abort()
        if r.method=="POST" and u.endswith("/api/current-clock"):
            data=r.post_data_json;clock_payloads.append(data)
            assert set(data)=={"message","generation","requestId","threadId"}
            assert "X-Oxygen-Provider".lower() not in r.headers
        elif r.method=="POST" and u.endswith("/api/chat"):
            post.append(r.post_data_json["message"])
            if not model_ready:return route.abort()
        elif r.method=="POST" and any(u.endswith(x) for x in ("/api/attachments","/api/tts","/api/transcribe","/api/provider")):
            post.append("unexpected remote/tool");return route.abort()
        route.continue_()
    ctx.route("**/*",guard)
    if not local:
        r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Clock QA","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
        assert r.status==200,r.text()
    page=ctx.new_page();page.on("pageerror",lambda error:errors.append(str(error)))
    page.goto(origin,wait_until="domcontentloaded")
    page.wait_for_function("()=>workspaceStatusResolved&&!input.disabled")
    assert page.evaluate("()=>chatReady") is model_ready
    assert page.evaluate("()=>!profile?.onlineResearch")
    field=page.locator("#message")
    send=page.get_by_role("button",name="Send message",exact=True)
    # Same closed registry supplies preflight and dispatch. Representative
    # unsupported language wrappers remain ordinary text, not invented tool calls.
    assert page.evaluate("()=>exactToolRegistry.map(t=>[t.id,t.endpoint])")==[["local.current_clock","/api/current-clock"],["local.exact_algebra","/api/math-solve"],["local.polynomial_derivative","/api/math-derivative"],["local.polynomial_integral","/api/math-integral"],["local.unit_conversion","/api/unit-convert"],["local.linear_system","/api/math-system"],["local.matrix_operations","/api/math-matrix"],["local.descriptive_statistics","/api/math-statistics"],["local.combinatorial_probability","/api/math-probability"]]
    for message in ('दुबई में अभी कितना समय है?', 'كم الساعة الآن في دبي؟', 'దుబాయ్\u200cలో ఇప్పుడు సమయం ఎంత?', 'Quelle heure est-il à Dubaï ?', '東京は今何時ですか？'):
        field.fill(message)
        assert page.evaluate("()=>selectExactTool(input.value)===undefined")
        if model_ready:expect(send).to_be_enabled()
        else:expect(send).to_be_disabled()
        assert send.get_attribute("aria-describedby") not in ("clock-recipient-description","math-recipient-description","derivative-recipient-description","integral-recipient-description")
    # Ordinary unrelated text remains gated if there is no usable model.
    field.fill("What is time?")
    if not model_ready:expect(send).to_be_disabled()
    else:
        expect(send).to_be_enabled();send.click()
        page.wait_for_function("()=>visibleMessages.some(m=>m.content==='Mock reply: What is time?')")
        page.evaluate("()=>switchThread('__draft__')")
        expect(field).to_be_enabled()
    def ask(message,expected,wrapped=False):
        if wrapped:prepare_local(page,field,send,message,"clock-recipient-description")
        else:field.fill(message);expect(send).to_be_enabled()
        expect(send).to_have_attribute("aria-describedby","clock-recipient-description")
        count=len(clock_payloads)
        (send.tap if touch else send.click)()
        page.wait_for_function("expected=>visibleMessages.some(m=>m.role==='assistant'&&m.content.includes(expected))",arg=expected)
        assert len(clock_payloads)==count+1,(clock_payloads,post,errors)
        assert clock_payloads[-1]["message"]==message
        return page.evaluate("()=>visibleMessages.at(-1)")
    first=ask("What's the time in Abu Dhabi now?","Abu Dhabi, UAE",wrapped=True)
    assert "UTC+04:00" in first["content"] and "no internet lookup" in first["content"]
    assert first["sources"][0]["title"]=="IANA time zone database 2026f"
    checked=datetime.fromisoformat(first["sources"][0]["retrieved"])
    assert abs((datetime.now(timezone.utc)-checked).total_seconds())<120
    actual=checked.astimezone(timezone(timedelta(hours=4))).strftime("%H:%M, %Y-%m-%d")
    assert actual in first["content"],(actual,first["content"])
    tid=page.evaluate("()=>activeThreadId");assert re.fullmatch("[0-9a-f-]{36}",tid)
    sources=page.get_by_role("button",name="View sources (1)",exact=True).last
    (sources.tap if touch else sources.click)()
    dialog=page.get_by_role("dialog",name="Sources for this answer")
    expect(dialog.get_by_role("link",name="IANA time zone database 2026f")).to_have_attribute("href","https://www.iana.org/time-zones/releases/2026f")
    assert dialog.evaluate("d=>d.scrollWidth<=d.clientWidth+2")
    dialog.get_by_role("button",name="Close").click()
    # Reopen saved thread, ensuring the reply retains the original checked time.
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("tid=>activeThreadId===tid&&visibleMessages.some(m=>m.role==='assistant'&&m.sources?.[0]?.publisher==='IANA')",arg=tid)
    assert page.evaluate("()=>visibleMessages.find(m=>m.role==='assistant').sources[0].retrieved")==first["sources"][0]["retrieved"]
    ta=ask("சென்னையில் இப்போ என்ன நேரம்?","சென்னை, இந்தியா",wrapped=True)
    assert "UTC+05:30" in ta["content"] and "சரிபார்த்த நேரம்" in ta["content"]
    pair=ask("Current time in Dubai and Chennai","Dubai, UAE")
    assert "Chennai, India" in pair["content"] and pair["content"].count("Checked")==1
    unclear=ask("What time is it in London?","Please specify")
    assert not unclear.get("sources")
    assert page.evaluate("()=>document.documentElement.scrollWidth<=innerWidth+2")
    # Actual Temporary route is allowed only for local calculation. Never
    # persist a thread or restore a saved reply while using it.
    page.evaluate("()=>switchThread('__temp__')")
    page.wait_for_function("()=>activeThreadId==='__temp__'&&!input.disabled")
    before=ctx.request.get(origin+"/api/conversations").json()["conversations"]
    temp=ask("Time in Kathmandu","Kathmandu, Nepal")
    assert "UTC+05:45" in temp["content"]
    assert ctx.request.get(origin+"/api/conversations").json()["conversations"]==before
    page.evaluate("tid=>switchThread(tid)",tid)
    page.wait_for_function("tid=>activeThreadId===tid&&visibleMessages.some(m=>m.content.includes('Abu Dhabi, UAE'))",arg=tid)
    assert not page.evaluate("()=>visibleMessages.some(m=>m.content.includes('Kathmandu, Nepal'))")
    assert page.evaluate("()=>!profile?.onlineResearch")
    assert not outside and not errors,(outside,errors)
    assert post==(["What is time?"] if model_ready else []),post
    assert len(clock_payloads)==5,clock_payloads
    print(f"PASS {width}x{height} {browser.browser_type.name} {'accountless' if local else 'signed-in'} model_ready={model_ready}: actual EN/Tamil/date zone, compare/review source/save-reopen, ambiguity, temporary privacy, research stays OFF, no provider fallback",flush=True)
    ctx.close()

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp)
        # Explicit test executable only in local harness; CI uses installed
        # matching Playwright browser versions.
        chromium=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
        webkit=pw.webkit.launch(executable_path=os.getenv("OXYGEN_TEST_WEBKIT"))
        try:
            for model_ready,local,rows in (
                (False,False,[(chromium,1363,936,False),(chromium,390,844,True),(chromium,320,568,True),(webkit,390,844,True),(webkit,320,568,True)]),
                (False,True,[(chromium,1363,936,False)]),
                (True,False,[(chromium,1363,936,False)]),
            ):
                adapter=Adapter(model_ready)
                server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=Chat(root/"local.sqlite3",adapter) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                if not local:
                    server.accounts=Accounts(root/("account-"+str(model_ready)),lambda p:Chat(p,adapter));server.local_personal_keys=False
                origin=f"http://127.0.0.1:{server.server_port}"
                Thread(target=server.serve_forever,daemon=True).start()
                try:
                    for engine,width,height,touch in rows:
                        exercise(engine,origin,width,height,touch,local=local,model_ready=model_ready)
                    assert adapter.calls==(["What is time?"] if model_ready else []),adapter.calls
                finally:server.shutdown();server.server_close()
        finally:chromium.close();webkit.close()
if __name__=="__main__":main()
