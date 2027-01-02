"""Real keyless algebra workflow: model unavailable, saved, temporary, EN/Tamil."""
import os,re,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from tests.browser_local_command_preflight import not_local, prepare_local
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import HybridRouterAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter

ORDINARY_CASES=(("Explain algebra","Mock reply: Explain algebra"),("Solve 3 x 4 =","12"),("x=3+4","Mock reply: x=3+4"),
                ("Solve 3+4=","7"),("Solve 3×4=","12"),("Solve 5-2=?","3"),("Solve (2+3)*4 =","20"),
                ("Solve 3+4=.","7"),("Solve 3+4==","7"),("Solve 2 x 3 x 4 + 1 =","25"),("Solve (2)x(4)=","8"))

class FixtureRouter(HybridRouterAdapter):
    """Actual original arithmetic fast path; only ordinary model inference mocked."""
    def __init__(self,ready):
        super().__init__("fixture-model",lambda:{},auto_local_model=False)
        self.upstream=Adapter(ready);self.calls=[]
    def status(self):
        return self.upstream.status()
    def _active(self):
        return self.upstream,{}
    def reply(self,messages,**options):
        self.calls.append(messages[-1]["content"])
        return super().reply(messages,**options)

def exercise(browser,origin,width,height,touch,*,local=False,model_ready=False):
    ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,
                            service_workers="block",locale="en-US",reduced_motion="reduce")
    outside=[];ordinary=[];math=[];other=[];errors=[]
    def guard(route):
        request=route.request;url=request.url
        if not url.startswith(origin+"/"):
            outside.append("outside request");return route.abort()
        if request.method=="POST":
            if url.endswith("/api/math-solve"):
                data=request.post_data_json;math.append(data)
                assert set(data)=={"message","generation","requestId","threadId"}
                assert "x-oxygen-provider" not in request.headers
            elif url.endswith("/api/chat"):
                ordinary.append(request.post_data_json["message"])
                if not model_ready:return route.abort()
            elif any(url.endswith(x) for x in ("/api/attachments","/api/tts","/api/transcribe","/api/provider","/api/current-clock")):
                other.append(url.rsplit("/",1)[-1]);return route.abort()
        route.continue_()
    ctx.route("**/*",guard)
    if not local:
        response=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
          data={"name":"Algebra QA","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
        assert response.status==200,response.text()
    page=ctx.new_page();page.on("pageerror",lambda error:errors.append(str(error)))
    page.goto(origin,wait_until="domcontentloaded")
    page.wait_for_function("()=>workspaceStatusResolved&&!input.disabled")
    assert page.evaluate("()=>chatReady") is model_ready
    assert page.evaluate("()=>!profile?.onlineResearch")
    field=page.locator("#message");send=page.get_by_role("button",name="Send message",exact=True)
    # Same closed registry supplies preflight and dispatch. Representative
    # unsupported language wrappers remain ordinary text, not invented tool calls.
    assert page.evaluate("()=>exactToolRegistry.map(t=>[t.id,t.endpoint])")==[["local.current_clock","/api/current-clock"],["local.exact_algebra","/api/math-solve"],["local.polynomial_derivative","/api/math-derivative"],["local.polynomial_integral","/api/math-integral"],["local.unit_conversion","/api/unit-convert"],["local.linear_system","/api/math-system"],["local.matrix_operations","/api/math-matrix"],["local.descriptive_statistics","/api/math-statistics"],["local.combinatorial_probability","/api/math-probability"]]
    for message in ('हल करें: 2x+4=12', 'حل المعادلة 2x+4=12', 'Résoudre 2x+4=12', '方程式を解く 2x+4=12'):
        field.fill(message)
        assert page.evaluate("()=>selectExactTool(input.value)===undefined")
        if model_ready:expect(send).to_be_enabled()
        else:expect(send).to_be_disabled()
        assert send.get_attribute("aria-describedby") not in ("clock-recipient-description","math-recipient-description","derivative-recipient-description","integral-recipient-description")
    for unrelated,expected in ORDINARY_CASES:
        field.fill(unrelated)
        if not model_ready:expect(send).to_be_disabled()
        else:
            expect(send).to_be_enabled()
            (send.tap if touch else send.click)()
            page.wait_for_function("m=>!activeSendingTurn()&&visibleMessages.at(-1)?.role==='assistant'&&visibleMessages.at(-1).content===m",arg=expected)
            page.evaluate("()=>switchThread('__draft__')")
            page.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    def ask(message,wanted,wrapped=False):
        if wrapped:prepare_local(page,field,send,message,"math-recipient-description")
        else:field.fill(message);expect(send).to_be_enabled()
        expect(send).to_have_attribute("aria-describedby","math-recipient-description")
        before=len(math);(send.tap if touch else send.click)()
        page.wait_for_function("w=>!activeSendingTurn()&&visibleMessages.at(-1)?.role==='assistant'&&visibleMessages.at(-1).content.includes(w)",arg=wanted)
        assert len(math)==before+1,(math,ordinary,errors)
        assert math[-1]["message"]==message
        return page.evaluate("()=>visibleMessages.at(-1)")
    first=ask("Solve 2x+5=13","**Answer:** `x = 4`",wrapped=True)
    assert "LHS = 13, RHS = 13" in first["content"] and "No model or external internet lookup" in first["content"]
    assert not first.get("sources")
    # Verify actual rendered visible result as well as structured state.
    expect(page.get_by_text("Built-in algebra calculator (real-number solutions).",exact=True).last).to_be_visible()
    tid=page.evaluate("()=>activeThreadId");assert re.fullmatch("[0-9a-f-]{36}",tid)
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("tid=>activeThreadId===tid&&visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('LHS = 13'))",arg=tid)
    assert page.evaluate("()=>visibleMessages.find(m=>m.role==='assistant').content")==first["content"]
    ta=ask("தீர்க்கவும்: x/2+1/3=5/6","**விடை:** `x = 1`",wrapped=True)
    assert "மூலச் சமன்பாட்டில் சரிபார்ப்பு" in ta["content"] and "LHS = 5/6" in ta["content"]
    two=ask("x²−5x+6=0","**Answer:** `x = 2`, `x = 3`")
    assert "D = (-5)² − 4×1×(6) = 1" in two["content"]
    radical=ask("x²−2=0","**Exact answer:** `x = (0 ± √8)/2`")
    assert "1.41421356237" in radical["content"]
    failure=ask("Solve 1/2x=3","No answer was guessed")
    assert "**Answer:**" not in failure["content"]
    ask("x²+1=0","no real solution")
    ask("Solve x-x=0","every real x is a solution")
    ask("Solve 2=2","every real x is a solution")
    assert page.evaluate("()=>document.documentElement.scrollWidth<=innerWidth+2")
    page.evaluate("()=>switchThread('__temp__')")
    page.wait_for_function("()=>activeThreadId==='__temp__'&&!input.disabled")
    before=ctx.request.get(origin+"/api/conversations").json()["conversations"]
    ask("Solve 2x=44","**Answer:** `x = 22`")
    assert ctx.request.get(origin+"/api/conversations").json()["conversations"]==before
    page.evaluate("tid=>switchThread(tid)",tid)
    page.wait_for_function("tid=>activeThreadId===tid&&visibleMessages.some(m=>m.content.includes('LHS = 13'))",arg=tid)
    assert not page.evaluate("()=>visibleMessages.some(m=>m.content.includes('x = 22'))")
    assert page.evaluate("()=>!profile?.onlineResearch")
    assert not outside and not other and not errors,(outside,other,errors)
    assert ordinary==([q for q,_ in ORDINARY_CASES] if model_ready else []),ordinary
    assert len(math)==9,math
    print(f"PASS {width}x{height} {browser.browser_type.name} {'accountless' if local else 'signed-in'} model_ready={model_ready}: actual EN/Tamil worked linear/quadratic/radical/unsupported/no/all solution, saved reload and Temporary privacy; no model/source/attachment requests",flush=True)
    ctx.close()

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp)
        chromium=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
        webkit=pw.webkit.launch(executable_path=os.getenv("OXYGEN_TEST_WEBKIT"))
        try:
            for model_ready,local,rows in (
              (False,False,[(chromium,1363,936,False),(chromium,390,844,True),(chromium,320,568,True),(webkit,390,844,True),(webkit,320,568,True)]),
              (False,True,[(chromium,1363,936,False)]),(True,False,[(chromium,1363,936,False)])):
                model=FixtureRouter(model_ready)
                server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=Chat(root/"accountless.sqlite3",model) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                if not local:
                    server.accounts=Accounts(root/("account-"+str(model_ready)),lambda p:Chat(p,model));server.local_personal_keys=False
                origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                try:
                    for engine,width,height,touch in rows:exercise(engine,origin,width,height,touch,local=local,model_ready=model_ready)
                    assert model.calls==([q for q,_ in ORDINARY_CASES] if model_ready else []),model.calls
                    assert model.upstream.calls==(["Explain algebra","x=3+4"] if model_ready else []),model.upstream.calls
                finally:server.shutdown();server.server_close()
        finally:chromium.close();webkit.close()
if __name__=="__main__":main()
