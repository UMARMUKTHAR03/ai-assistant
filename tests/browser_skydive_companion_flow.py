"""Actual signed-in Windows companion entrypoint, local QA origin, fake native port only.

No device capture, native process, extension installation, provider, or OS action.
"""
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import parse_qs,urlparse
from tempfile import TemporaryDirectory
from pathlib import Path
from secrets import token_urlsafe

from tests.browser_assistant_controls import reveal_sky_tools, open_sky_tools
from playwright.sync_api import expect,sync_playwright
from scripts.skydive_prepare_local_qa import prepare, LOCAL, QA_ID


PORT_FIXTURE=r"""
(() => {
    const f=window.companionFixture={posts:[],connections:[],disconnected:0};
    const runtime={connect(id,opts){
        f.connections.push([id,opts.name]);
        let onMessage,onDisconnect;
        const port={
            onMessage:{addListener(fn){onMessage=fn;}},
            onDisconnect:{addListener(fn){onDisconnect=fn;}},
            postMessage(m){f.posts.push(JSON.parse(JSON.stringify(m)));},
            disconnect(){f.disconnected++;onDisconnect?.();}
        };
        f.receive=m=>onMessage(m);
        f.disconnect=()=>onDisconnect?.();
        return port;
    }};
    if(!window.chrome)window.chrome={};
    Object.defineProperty(window.chrome,"runtime",{value:runtime,configurable:true});
})();
"""


def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=prepare(Path(__file__).resolve().parents[1],Path(tmp)/"qa")
        env={k:v for k,v in os.environ.items() if k in ("HOME","PATH","LANG","SystemRoot","SYSTEMROOT","TEMP","TMP")}
        env["PYTHONPATH"]=os.pathsep.join(str(Path(p).resolve()) for p in os.getenv("PYTHONPATH","").split(os.pathsep) if p)
        env["PYTHONDONTWRITEBYTECODE"]="1"
        process=subprocess.Popen([sys.executable,"app.py","--accounts","--host","127.0.0.1","--port","38391",
            "--data-dir",str(Path(tmp)/"qa-data")],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(100):
                assert process.poll() is None,"local QA app startup failed"
                try:
                    with urllib.request.urlopen(LOCAL+"/api/health",timeout=1) as r:
                        if r.status==200:break
                except (OSError,urllib.error.URLError):time.sleep(.25)
            else:raise AssertionError("local QA app did not start")
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            ctx=b.new_context(viewport={"width":1300,"height":850},service_workers="block",reduced_motion="reduce")
            blocked=[];errors=[];external=[];transcriptions=[];creates=[]
            speech={"outcome":"transcript","text":"Open YouTube."}
            def route(r):
                if r.request.url==LOCAL+"/api/transcribe":
                    transcriptions.append(r.request.headers)
                    return r.fulfill(json=speech)
                if r.request.url==LOCAL+"/api/workspace" and r.request.method=="POST" and r.request.post_data_json.get("action")=="create":
                    creates.append(r.request.post_data_json)
                if r.request.url.startswith(LOCAL+"/"):return r.continue_()
                if r.request.url.startswith("https://www.youtube.com/"):
                    external.append((r.request.url,r.request.headers.get("referer")))
                    return r.fulfill(content_type="text/html",body="<title>Intercepted fixture destination</title>")
                blocked.append(r.request.url);r.abort()
            ctx.route("**/*",route)
            ctx.add_init_script(PORT_FIXTURE)
            assert ctx.request.post(LOCAL+"/auth/register",headers={"Origin":LOCAL},data={
                "name":"Companion fixture","email":token_urlsafe(8)+"@example.test","password":token_urlsafe(20)}).ok
            page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(LOCAL,wait_until="domcontentloaded")
            try:
                page.wait_for_function("()=>window.account && typeof window.openSkydive==='function' && !!document.querySelector('#sky-open')",timeout=30000)
            except Exception:
                print("QA boot failed",page.url,page.evaluate("()=>({account:!!window.account,sky:typeof window.openSkydive,input:typeof input})"),errors,blocked,flush=True)
                raise
            sky=page.locator("#skydive")
            assert page.evaluate("companionFixture.connections.length")==0
            page.locator("#sky-open").click()
            open_sky_tools(page)
            assert page.evaluate("companionFixture.connections.length")==0
            def enter(product):
                sky.get_by_role("button",name="Windows companion",exact=True).click()
                d=page.get_by_role("dialog",name="Windows document companion")
                typed=d.get_by_label("Type one request",exact=True)
                expect(typed).to_be_hidden()
                d.get_by_role("button",name="Connect Windows companion").click()
                expect(d.get_by_role("status").first).to_contain_text("Waiting for local permission")
                assert page.evaluate("companionFixture.connections.at(-1)") == [QA_ID,"skydive-v1"]
                expect(typed).to_be_hidden()
                page.evaluate("p=>companionFixture.receive({paired:'a'.repeat(43),product:p})",product)
                expect(typed).to_be_focused()
                return d,typed
            # A failed native-host pairing never sends a document action.
            sky.get_by_role("button",name="Windows companion",exact=True).click()
            retry_dialog=page.get_by_role("dialog",name="Windows document companion")
            retry_dialog.get_by_role("button",name="Connect Windows companion").click()
            expect(retry_dialog.get_by_role("status").first).to_contain_text("Waiting for local permission")
            page.evaluate("companionFixture.disconnect()")
            expect(retry_dialog.get_by_role("status").first).to_contain_text("Disconnected before pairing")
            expect(retry_dialog.get_by_role("button",name="Connect Windows companion")).to_be_enabled()
            expect(retry_dialog.get_by_label("Type one request")).to_be_hidden()
            assert page.evaluate("companionFixture.posts.length")==0
            retry_dialog.get_by_role("button",name="Stop & disconnect").click()
            d,typed=enter("Notepad")
            send=d.get_by_role("button",name="Request local review")
            preview=d.get_by_role("button",name="Preview typed request")
            status=d.get_by_role("status").first
            draft=d.get_by_role("status",name="Request preview")
            expect(send).to_be_disabled()
            assert page.evaluate("companionFixture.posts.length")==0
            typed.fill("Find BLUEBIRD");typed.press("Enter")
            expect(draft).to_contain_text('Find visible label "BLUEBIRD"')
            expect(send).to_be_focused()
            assert page.evaluate("companionFixture.posts.length")==0
            typed.fill("Run PowerShell");preview.click()
            expect(draft).to_contain_text("Unsupported request")
            expect(send).to_be_disabled()
            assert page.evaluate("companionFixture.posts.length")==0
            for seq,command,kind,value in (
                (1,"Where is BLUEBIRD?","find","BLUEBIRD"),
                (2,"Click BLUEBIRD","click","BLUEBIRD"),
                (3,"Type: Hello world","insert","Hello world"),
                (4,"Scroll down","scroll","down"),
            ):
                typed.fill(command);preview.click()
                expect(send).to_be_enabled()
                assert page.evaluate("companionFixture.posts.length")==seq-1
                if seq==1:
                    d.get_by_role("form",name="Review document request").evaluate("form=>form.requestSubmit()")
                    page.wait_for_timeout(100)
                    assert page.evaluate("companionFixture.posts.length")==0
                    send.press("Enter")
                else:send.click()
                expect(d.get_by_role("status").first).to_contain_text("Awaiting your local review")
                packet=page.evaluate("companionFixture.posts.at(-1)")
                assert packet=={"key":"a"*43,"seq":seq,"kind":kind,"value":value},packet
                expect(typed).to_be_disabled()
                expect(status).to_contain_text("Awaiting your local review")
                # Host completion is synthetic and cannot be forged by a web proposal.
                page.evaluate("seq=>companionFixture.receive({seq:seq+10,ok:true,status:'stale'})",seq)
                expect(typed).to_be_disabled()
                page.evaluate("seq=>companionFixture.receive({seq,ok:seq!==2,status:seq===2?'Declined. Nothing executed.':'Fixture completed.'})",seq)
                expect(status).to_contain_text("Not completed:" if seq==2 else "Completed:")
                expect(typed).to_be_enabled()
                expect(typed).to_be_focused()
            d.get_by_role("button",name="Stop & disconnect").click();expect(d).to_have_count(0)
            assert page.evaluate("companionFixture.posts.at(-1)") == {"stop":True}
            d,typed=enter("WordPad (read only)")
            send=d.get_by_role("button",name="Request local review")
            typed.fill("Click BLUEBIRD");d.get_by_role("button",name="Preview typed request").click()
            expect(d.get_by_role("status",name="Request preview")).to_contain_text("Unsupported")
            expect(send).to_be_disabled()
            typed.fill("Type: no change");d.get_by_role("button",name="Preview typed request").click()
            expect(send).to_be_disabled()
            assert page.evaluate("companionFixture.posts.length")==5
            typed.fill("Scroll up");d.get_by_role("button",name="Preview typed request").click();send.click()
            expect(d.get_by_role("status").first).to_contain_text("Awaiting your local review")
            assert page.evaluate("companionFixture.posts.at(-1)")["kind"]=="scroll"
            page.evaluate("companionFixture.disconnect()")
            expect(typed).to_be_hidden()
            expect(d.get_by_role("status")).to_contain_text("Disconnected")
            d.get_by_role("button",name="Stop & disconnect").click()
            # Voice-first user entry: actual recording lifecycle and consent
            # path; synthetic PCM and intercepted STT (no physical mic/network).
            page.evaluate("""()=>{
                micConfig={...micConfig,ready:true,cloud:false};
                openMicrophone=async(session,current,samples)=>{
                    window.voiceFixture={samples,stops:0};
                    session.stream={getTracks:()=>[{stop:()=>voiceFixture.stops++}]};
                };
            }""")
            field=sky.get_by_role("textbox",name="Ask Skydive")
            sendSky=sky.get_by_role("button",name="Send to Skydive")
            mic=sky.locator("#sky-mic")
            result=sky.locator(".sky-result")
            def speak_fixture(text,outcome="transcript"):
                speech.update(text=text,outcome=outcome)
                field.fill("")
                mic.click();expect(result).to_contain_text("Mic on.")
                page.evaluate("voiceFixture.samples(new Float32Array(16000).fill(.12))")
                mic.click()
                if outcome=="transcript":
                    expect(field).to_have_value(text)
                    expect(result).to_contain_text("Check the words")
                else:
                    expect(result).to_contain_text("couldn't hear")
                    expect(field).to_have_value("")
                assert page.evaluate("voiceFixture.stops")==1
            def submit(text):
                field.fill(text);sendSky.click()
            speak_fixture("Open YouTube.")
            assert len(external)==0 and not creates
            sendSky.click()
            link=result.get_by_role("link",name="Open in your browser (new tab)")
            expect(link).to_have_attribute("href","https://www.youtube.com/")
            expect(link).to_have_attribute("rel","noopener noreferrer")
            expect(link).to_have_attribute("referrerpolicy","no-referrer")
            assert len(external)==0
            result.get_by_role("button",name="Cancel action").click()
            expect(field).to_have_value("Open YouTube.")
            expect(link).to_have_count(0);assert not external
            query="Search YouTube for தமிழில் & next#topic"
            submit(query)
            url=link.get_attribute("href")
            assert urlparse(url).netloc=="www.youtube.com" and urlparse(url).path=="/results"
            assert parse_qs(urlparse(url).query)=={"search_query":["தமிழில் & next#topic"]}
            # Editing an unconfirmed draft invalidates the previously reviewed link.
            field.fill("changed")
            expect(link).to_have_count(0);assert not external
            submit("Search YouTube for")
            expect(result).to_contain_text("Use Open YouTube")
            expect(link).to_have_count(0)
            submit("Open Excel")
            expect(result).to_contain_text("native Excel application is not supported")
            assert not creates
            speak_fixture("Open YouTube.","no_speech")
            assert not external
            assert transcriptions and all("x-workspace-dictation" not in h for h in transcriptions)
            submit("Open YouTube")
            with ctx.expect_page() as popup:
                link.click()
            opened=popup.value;opened.wait_for_url("https://www.youtube.com/")
            assert opened.url=="https://www.youtube.com/" and opened.evaluate("window.opener===null")
            assert external==[("https://www.youtube.com/",None)],external
            opened.close()
            # A real external browser tab can hide/stop the original panel.
            if not sky.is_visible():page.locator("#sky-open").click()
            if sky.locator(".sky-body").is_hidden():open_sky_tools(page)
            speak_fixture("Find BLUEBIRD")
            before=page.evaluate("companionFixture.posts.length")
            prior_connections=page.evaluate("companionFixture.connections.length")
            sendSky.click()
            expect(result).to_contain_text("Review Windows document request: Find BLUEBIRD")
            assert page.evaluate("companionFixture.connections.length")==prior_connections
            result.get_by_role("button",name="Do it").click()
            d=page.get_by_role("dialog",name="Windows document companion")
            typed=d.get_by_label("Type one request",exact=True)
            expect(typed).to_be_hidden()
            assert page.evaluate("companionFixture.connections.length")==prior_connections
            d.get_by_role("button",name="Connect Windows companion").click()
            expect(d.get_by_role("status").first).to_contain_text("Waiting for local permission")
            page.evaluate("companionFixture.receive({paired:'a'.repeat(43),product:'Notepad'})")
            expect(typed).to_have_value("Find BLUEBIRD")
            expect(d.get_by_role("button",name="Request local review")).to_be_disabled()
            assert page.evaluate("companionFixture.posts.length")==before
            typed.fill("Click BLUEBIRD")
            d.get_by_role("button",name="Preview typed request").click()
            expect(d.get_by_role("status",name="Request preview")).to_contain_text('Click the visible document label "BLUEBIRD"')
            assert page.evaluate("companionFixture.posts.length")==before
            d.get_by_role("button",name="Request local review").click()
            expect(d.get_by_role("status").first).to_contain_text("Awaiting your local review")
            assert page.evaluate("companionFixture.posts.at(-1)")=={"key":"a"*43,"seq":1,"kind":"click","value":"BLUEBIRD"}
            expect(d.get_by_role("status").first).to_contain_text("Awaiting your local review")
            d.get_by_role("button",name="Stop & disconnect").click()
            expect(d).to_have_count(0)
            # Compound spoken Notepad request becomes only a reviewed native
            # launch instruction + literal insert draft; the web cannot launch.
            speak_fixture("Open Notepad and type Hello world")
            before=page.evaluate("companionFixture.posts.length")
            sendSky.click()
            expect(result).to_contain_text("Review Windows document request: Open Notepad and type Hello world")
            result.get_by_role("button",name="Do it").click()
            d=page.get_by_role("dialog",name="Windows document companion")
            expect(d).to_contain_text("Open installed Notepad to approve the actual launch")
            typed=d.get_by_label("Type one request",exact=True)
            expect(typed).to_be_hidden()
            assert page.evaluate("companionFixture.posts.length")==before
            d.get_by_role("button",name="Connect Windows companion").click()
            expect(d.get_by_role("status").first).to_contain_text("Waiting for local permission")
            page.evaluate("companionFixture.receive({paired:'a'.repeat(43),product:'Notepad'})")
            expect(typed).to_have_value("Type: Hello world")
            expect(d.get_by_role("button",name="Request local review")).to_be_disabled()
            d.get_by_role("button",name="Preview typed request").click()
            assert page.evaluate("companionFixture.posts.length")==before
            d.get_by_role("button",name="Request local review").click()
            expect(d.get_by_role("status").first).to_contain_text("Awaiting your local review")
            assert page.evaluate("companionFixture.posts.at(-1)")=={"key":"a"*43,"seq":1,"kind":"insert","value":"Hello world"}
            expect(d.get_by_role("status").first).to_contain_text("Awaiting your local review")
            d.get_by_role("button",name="Stop & disconnect").click()
            expect(d).to_have_count(0)
            # Real existing XLSX creation, only after separate editor Create.
            submit("Create Excel sheet")
            expect(result).to_contain_text("ChatTPG spreadsheet editor")
            assert not creates
            result.get_by_role("button",name="Do it").click()
            editor=page.locator("dialog[open]").filter(has_text="Create XLSX")
            expect(editor).to_be_visible()
            assert not creates
            editor.get_by_placeholder("File name").fill("voice-fixture")
            editor.locator("textarea").fill("Item,Quantity\nBluebird,2")
            editor.get_by_role("button",name="Save document").click()
            expect(editor).to_have_count(0)
            assert len(creates)==1 and creates[0]["name"]=="voice-fixture.xlsx"
            files=ctx.request.post(LOCAL+"/api/workspace",headers={"Origin":LOCAL},data={"action":"list"}).json()["files"]
            file=next(f for f in files if f["name"]=="voice-fixture.xlsx")
            workbook=ctx.request.get(LOCAL+"/api/files/"+file["id"]).body()
            from io import BytesIO
            from zipfile import ZipFile
            with ZipFile(BytesIO(workbook)) as archive:
                assert "xl/worksheets/sheet1.xml" in archive.namelist()
                values=archive.read("xl/worksheets/sheet1.xml")
                assert b"Bluebird" in values or b"Bluebird" in archive.read("xl/sharedStrings.xml")
            print("PASS reviewed STT/typed → public HTTPS link, native draft transfer with physical review still required, actual XLSX editor → explicitly saved workbook",flush=True)
            # Stale workspace cookies cannot authorize a native review or a new connection.
            if sky.locator(".sky-body").is_hidden():open_sky_tools(page)
            d,typed=enter("Notepad")
            old_context=page.evaluate("window.account.sessionContext")
            typed.fill("Type: stale fixture");d.get_by_role("button",name="Preview typed request").click()
            commands=page.evaluate("companionFixture.posts.filter(x=>x.kind).length")
            assert ctx.request.post(LOCAL+"/auth/register",headers={"Origin":LOCAL},data={
                "name":"Replacement fixture","email":token_urlsafe(8)+"@example.test","password":token_urlsafe(20)}).ok
            assert page.evaluate("window.account.sessionContext")==old_context
            d.get_by_role("button",name="Request local review").click()
            expect(d).to_have_count(0)
            assert page.evaluate("companionFixture.posts.filter(x=>x.kind).length")==commands
            assert page.evaluate("companionFixture.posts.at(-1)")=={"stop":True}
            print("PASS programmatic native submission denied; trusted keyboard review succeeds; stale actual account cookie revokes paired port before proposal",flush=True)
            # The narrow mobile surface exposes the honest availability path,
            # not a phone-native Windows control. No extension mock in this context.
            ctx.close()
            # A programmatic Connect never pairs, and a real click from a
            # silently replaced workspace must fail before opening a port.
            stale=b.new_context(viewport={"width":1300,"height":850},service_workers="block")
            stale.route("**/*",route);stale.add_init_script(PORT_FIXTURE)
            def stale_register():
                assert stale.request.post(LOCAL+"/auth/register",headers={"Origin":LOCAL},data={
                    "name":"Connect scope fixture","email":token_urlsafe(8)+"@example.test","password":token_urlsafe(20)}).ok
            stale_register()
            old_page=stale.new_page();old_page.goto(LOCAL,wait_until="domcontentloaded")
            old_page.wait_for_function("()=>window.account && typeof window.openSkydive==='function'")
            old_page.locator("#sky-open").click();open_sky_tools(old_page)
            old_page.locator("#skydive").get_by_role("button",name="Windows companion",exact=True).click()
            sd=old_page.get_by_role("dialog",name="Windows document companion")
            connect=sd.get_by_role("button",name="Connect Windows companion")
            connect.evaluate("button=>button.click()")
            assert old_page.evaluate("companionFixture.connections.length")==0
            old_context=old_page.evaluate("window.account.sessionContext")
            stale_register();assert old_page.evaluate("window.account.sessionContext")==old_context
            connect.click();expect(sd).to_have_count(0)
            assert old_page.evaluate("companionFixture.connections.length")==0
            stale.close()
            print("PASS programmatic Connect denied; stale actual account cookie blocks new native pairing",flush=True)
            mobile=b.new_context(viewport={"width":320,"height":568},is_mobile=True,has_touch=True,
                                 service_workers="block",reduced_motion="reduce")
            mobile.route("**/*",route)
            assert mobile.request.post(LOCAL+"/auth/register",headers={"Origin":LOCAL},data={
                "name":"Mobile fixture","email":token_urlsafe(8)+"@example.test","password":token_urlsafe(20)}).ok
            mp=mobile.new_page();mp.on("pageerror",lambda e:errors.append(str(e)))
            mp.goto(LOCAL,wait_until="domcontentloaded")
            mp.wait_for_function("()=>window.account && typeof window.openSkydive==='function'",timeout=30000)
            mp.locator(".phone-tabs").get_by_role("button",name="More",exact=True).tap()
            mp.locator(".phone-grid").get_by_role("button",name="Skydive",exact=True).tap()
            ms=mp.locator("#skydive")
            open_sky_tools(mp)
            ms.get_by_role("button",name="Windows companion",exact=True).tap()
            md=mp.get_by_role("dialog",name="Windows document companion")
            md.get_by_role("button",name="Connect Windows companion").tap()
            expect(md.get_by_role("status")).to_contain_text("Cannot reach companion from this browser or site.")
            expect(md.get_by_role("status")).to_contain_text("No desktop control is active.")
            expect(md.get_by_label("Type one request")).to_be_hidden()
            assert mp.evaluate("document.documentElement.scrollWidth<=innerWidth")
            md.get_by_role("button",name="Stop & disconnect").tap()
            expect(md).to_have_count(0)
            assert len(blocked)==0 and not errors,(blocked,errors)
            mobile.close()
            b.close()
            print("PASS signed-in QA entry → explicit Connect → typed preview → validated proposal → fake local review/result/stop; no real native or outside access",flush=True)
        finally:
            process.terminate()
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:process.kill();process.wait()


if __name__=="__main__":run()
