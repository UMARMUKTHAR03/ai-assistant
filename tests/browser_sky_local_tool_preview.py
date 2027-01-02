"""Actual signed-in typed Sky Dive read-only preview, no real provider or device."""
import os
import secrets
from contextlib import closing
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import expect,sync_playwright

from app import Chat,ThreadingHTTPServer
from backend import storage
from backend.accounts import Accounts,digest
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import MEDIA,ready,reveal_sky_tools,open_sky_tools
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet
from tests.sidebar_entry import sidebar_action
from tests.test_sky_local_tool_preview import pending_task

PATH="/api/local-tool-preview"
SCOPE_PATH="/api/local-tool-preview-scope"
VISUAL_QUESTION="What is the time in this screenshot?"
DRAFT="Keep my ordinary unsent draft exactly."


def register(ctx,origin):
    response=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
        "name":"Synthetic Sky preview owner","email":secrets.token_hex(8)+"@example.test",
        "password":secrets.token_urlsafe(20)})
    assert response.status==200,response.text()


def exercise(browser,server,origin,width,*,model_ready=False):
    touch=width<=390
    ctx=browser.new_context(viewport={"width":width,"height":844 if touch else 936},
        is_mobile=touch,has_touch=touch,service_workers="block",locale="en-US",reduced_motion="reduce")
    ctx.add_init_script(MEDIA)
    posts=[];outside=[];forbidden=[];errors=[];held=[];hold=[None];scope_checks=[];posted_chat=[]
    visual_requests=[];expected_frame=[None]
    def guard(route):
        r=route.request;url=r.url
        if not url.startswith(origin+"/"):outside.append("external");return route.abort()
        if r.method=="POST":
            if url.endswith(PATH):
                data=r.post_data_json
                posts.append(data)
                assert set(data)=={"message","threadId","generation"} and "x-oxygen-provider" not in r.headers
                assert "x-oxygen-workspace-context" in r.headers
                if hold[0]=="preview":
                    hold[0]=None;held.append((route,route.fetch()));return
            elif url.endswith(SCOPE_PATH):
                data=r.post_data_json;scope_checks.append(data)
                assert set(data)=={"threadId","generation"} and "x-oxygen-provider" not in r.headers
                assert "x-oxygen-workspace-context" in r.headers
                if hold[0]=="scope":
                    hold[0]=None;held.append((route,None));return
            elif url.endswith("/api/skydive"):
                # Explicit selected-frame visual question only, intercepted
                # here with a deterministic synthetic reply. No real model,
                # frame server or external provider receives the fixture.
                data=r.post_data_json;visual_requests.append(data)
                assert expected_frame[0] and data["question"]==VISUAL_QUESTION and data["frame"]==expected_frame[0]
                assert "x-oxygen-provider" not in r.headers
                return route.fulfill(json={"answer":"Synthetic visual clock: 08:00.","points":[]})
            elif url.endswith("/api/chat") and model_ready:
                data=r.post_data_json
                assert data["message"]=="Ordinary fixture question"
                posted_chat.append(data)
            else:
                forbidden.append(url.removeprefix(origin));return route.abort()
        return route.continue_()
    ctx.route("**/*",guard)
    prior={owner for owner,_ in server.accounts.workspaces_snapshot()}
    register(ctx,origin);p=ctx.new_page();p.on("pageerror",lambda error:errors.append(str(error)))
    p.goto(origin,wait_until="domcontentloaded")
    ready(p,"window.account && workspaceStatusResolved && !input.disabled")
    new=[(owner,w) for owner,w in server.accounts.workspaces_snapshot() if owner not in prior]
    assert len(new)==1;owner,workspace=new[0]
    tid=workspace.state.create_conversation("Synthetic ordinary General")["id"]
    other=workspace.state.create_conversation("Second ordinary General")["id"]
    dot_mode=workspace.state.create_conversation("Synthetic saved TOD",mode="dot")["id"]
    project=workspace.state.create_conversation("Synthetic project chat",space="Synthetic project")["id"]
    study=workspace.state.create_conversation("Synthetic Study")["id"];workspace.state.set_study(study,True)
    token=next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session")
    task=pending_task(workspace,owner,digest(token))
    p.goto(origin+"/?thread="+tid,wait_until="domcontentloaded")
    p.wait_for_function("id=>activeThreadId===id&&workspaceStatusResolved&&!input.disabled",arg=tid)
    assert p.evaluate("()=>chatReady") is model_ready
    p.evaluate("""()=>{window.prefs.skySpeech=true;fx.spoken=[];
        speakCallSentence=async(text,voice,signal,start)=>{fx.spoken.push(text);return '';};}""")
    ordinary=p.locator("#message");ordinary.fill(DRAFT)
    sky=p.locator("#skydive");result=sky.locator(".sky-result")
    def open_sky():
        sidebar_action(p,"#sky-open")
        expect(sky).to_be_visible();expect(sky).to_have_class("mini")
        return sky.get_by_role("textbox",name="Control computer",exact=True)
    def close_sky():
        reveal_sky_tools(sky)
        ctl=sky.get_by_role("button",name="Stop and hide composer",exact=True)
        (ctl.tap if touch else ctl.click)();expect(sky).to_be_hidden()
    def ask(field,text):
        field.fill(text);field.press("Enter")
    def wait_held():
        until=monotonic()+10
        while not held and monotonic()<until:p.wait_for_timeout(20)
        assert len(held)==1
    def release_held():
        route,response=held.pop()
        try:
            if response:route.fulfill(response=response)
            else:route.continue_()
        except Exception:pass
    def go(thread,waiting=False):
        p.evaluate("id=>switchThread(id)",thread)
        p.wait_for_function("id=>activeThreadId===id&&!workspaceThreadHistoryBlocked()",arg=thread)
        if waiting:p.wait_for_function("()=>delegatedTaskPending()")
    field=open_sky()
    saved_history=workspace.history(tid)
    for text,want in (("What time is it in Abu Dhabi?","UTC+04:00"),
                      ("சென்னையில் இப்போ என்ன நேரம்?","UTC+05:30"),
                      ("Current time in Dubai and Chennai","Chennai, India"),
                      ("Solve 2x+5=13","x = 4"),
                      ("தீர்க்கவும்: 3x+2=14","x = 4"),
                      ("Solve 1/2x=3","No answer was guessed")):
        before=len(posts);checks=len(scope_checks)
        ask(field,"  "+text+"  ")
        expect(result).to_contain_text(want)
        expect(result).to_contain_text("Read-only preview (not saved)")
        if "time" in text.lower() or "நேரம்" in text:expect(result).to_contain_text("IANA time zone database 2026f")
        expect(field).to_have_value("  "+text+"  ");expect(ordinary).to_have_value(DRAFT)
        assert len(posts)==before+1 and posts[-1]=={"message":text,"threadId":tid,"generation":0}
        assert len(scope_checks)==checks+1 and scope_checks[-1]=={"threadId":tid,"generation":0}
        assert workspace.history(tid)==saved_history
        assert p.evaluate("()=>!fx.spoken.length")
        assert not result.locator("a,button,img").count()
    # Programmatic form submission never inherits the user's earlier input.
    before=len(posts);field.fill("Solve 7x=21")
    p.evaluate("()=>document.querySelector('#skydive form').requestSubmit()")
    expect(result).to_contain_text("press Enter or Send yourself")
    assert len(posts)==before
    p.evaluate("()=>document.querySelector('#skydive form input').value='Solve 9x=27'")
    field.press("Enter");expect(result).to_contain_text("press Enter or Send yourself")
    assert len(posts)==before
    for command in ("Solve 7x=21 and open settings","What time is it in Dubai; open YouTube",
                    "தீர்க்கவும்: 3x+2=14 மற்றும் Open Youtube"):
        ask(field,command);expect(result).to_contain_text("Use one supported clock or algebra question at a time")
        expect(field).to_have_value(command);assert len(posts)==before
    assert not p.evaluate("()=>fx.spoken.length")
    # A real ordinary selected quote does not enter the no-source lane.
    p.evaluate("()=>replyToMessage('Keep the existing synthetic quote',true)")
    ask(field,"Solve 2x=8");expect(result).to_contain_text("Clear the source first")
    assert p.evaluate("()=>activeReplyQuote==='Keep the existing synthetic quote'") and len(posts)==before
    p.evaluate("()=>clearReplyQuote()")
    if model_ready:
        p.locator("#attachments").set_input_files({"name":"synthetic.txt","mimeType":"text/plain","buffer":b"fixture private source"})
        p.wait_for_function("()=>selectedFiles.length===1")
        ask(field,"Solve 2x=8");expect(result).to_contain_text("Clear the source first")
        assert p.evaluate("()=>selectedFiles[0].name==='synthetic.txt'") and len(posts)==before
        p.evaluate("()=>clearAttachments()")
    # Real visual-source permission pending and actual synthetic screen
    # source active: exact local math never uploads a frame or opens a grant.
    close_sky();open_sky_tools(p)
    full=sky.get_by_role("textbox",name="Ask Skydive",exact=True)
    screen=sky.get_by_role("button",name="Screen",exact=True)
    expect(screen).to_have_count(1)
    # A modern WebKit mobile run reached the native NotAllowedError before
    # the synthetic gate was released. The init-script chooser itself only
    # returns a held promise, never that error. Reinstall the precise
    # synthetic device boundary in this committed page world and prove its
    # identity BEFORE a genuine click. No real device permission fallback.
    assert p.evaluate("""()=>{
        const devices=navigator.mediaDevices;
        if(!devices||!window.fx||fx.screenCalls!==0||fx.grants.length!==0)return false;
        const chooser=opts=>{
            fx.screenCalls++;
            if(opts?.video!==true||opts.audio!==false)throw Error('unexpected synthetic screen options');
            fx.previewDisplayOptions={video:opts.video,audio:opts.audio};
            return new Promise(resolve=>fx.grants.push(()=>{
                const stream=new MediaStream(),track={stops:0,stop(){this.stops++;}};
                stream.getTracks=stream.getVideoTracks=()=>[track];
                fx.streams.push(track);fx.previewStream=stream;resolve(stream);
            }));
        };
        const denyMic=()=>{throw Error('real microphone access disallowed');};
        Object.defineProperty(devices,'getDisplayMedia',{configurable:true,value:chooser});
        Object.defineProperty(devices,'getUserMedia',{configurable:true,value:denyMic});
        // Bind the exact fixture instance for this document; if a browser
        // cannot establish this identity, fail before touching its chooser.
        Object.defineProperty(navigator,'mediaDevices',{configurable:true,value:devices});
        fx.previewDevices=devices;fx.previewChooser=chooser;fx.previewDenyMic=denyMic;
        const play=HTMLMediaElement.prototype.play;
        HTMLMediaElement.prototype.play=function(){
            if(fx.previewStream&&this.srcObject===fx.previewStream)return Promise.resolve();
            return play.call(this);
        };
        return navigator.mediaDevices===devices&&navigator.mediaDevices.getDisplayMedia===chooser&&
            navigator.mediaDevices.getUserMedia===denyMic;
    }"""), "Synthetic display/microphone boundary could not be installed"
    assert p.evaluate("""()=>navigator.mediaDevices===fx.previewDevices&&
        navigator.mediaDevices.getDisplayMedia===fx.previewChooser&&navigator.mediaDevices.getUserMedia===fx.previewDenyMic""")
    (screen.tap if touch else screen.click)()
    expect(result).to_contain_text("Waiting for your browser")
    assert p.evaluate("""()=>fx.screenCalls===1&&fx.grants.length===1&&fx.streams.length===0&&
        fx.previewDisplayOptions?.video===true&&fx.previewDisplayOptions.audio===false""")
    ask(full,"Solve 2x=8");expect(result).to_contain_text("Clear the source first");assert len(posts)==before
    p.evaluate("()=>fx.grants.shift()()")
    expect(sky.locator(".sky-stage")).to_be_visible()
    assert p.evaluate("()=>fx.grants.length===0&&fx.streams.length===1&&fx.streams[0].stops===0")
    ask(full,"Time in Dubai");expect(result).to_contain_text("Clear the source first")
    assert sky.locator(".sky-stage").is_visible() and len(posts)==before
    # Fixture-only pixel producer: the selected-frame review path uses an
    # actual tiny generated canvas, never physical screen pixels.
    p.evaluate("""()=>{fx.snapshot=oxygenVisual.VisualSource.prototype.snapshot;
        oxygenVisual.VisualSource.prototype.snapshot=function(){
            if(this.mode!=='screen')return fx.snapshot.call(this);
            const canvas=document.createElement('canvas');canvas.width=32;canvas.height=24;
            canvas.getContext('2d').fillRect(0,0,32,24);
            return {canvas,frame:canvas.toDataURL('image/jpeg',.82).split(',')[1]};
        };}""")
    sky.get_by_role("button",name="Select frame",exact=True).click()
    expect(sky.locator(".sky-frame canvas")).to_be_visible()
    expect(result).to_contain_text("Nothing is sent")
    ask(full,"Solve 2x=8");expect(result).to_contain_text("Clear the source first")
    expect(sky.locator(".sky-frame canvas")).to_be_visible();assert len(posts)==before
    for compound in ("Solve 2x+5=13, open settings","Solve 2x+5=13 & open settings",
                     "Solve 2x+5=13. Open settings","Open settings, solve 2x+5=13"):
        ask(full,compound);expect(result).to_contain_text("Use one supported clock or algebra question at a time")
        assert len(posts)==before and not visual_requests
        expect(sky.locator(".sky-frame canvas")).to_be_visible()
    expected_frame[0]=sky.locator(".sky-frame canvas").evaluate("canvas=>canvas.toDataURL('image/jpeg',.82).split(',')[1]")
    p.evaluate("()=>window.prefs.skySpeech=false") # Existing visual readout stays opt-in.
    ask(full,VISUAL_QUESTION)
    expect(result).to_contain_text("Synthetic visual clock: 08:00.")
    assert len(visual_requests)==1 and len(posts)==before
    p.evaluate("()=>window.prefs.skySpeech=true")
    sky.get_by_role("button",name="Clear picture",exact=True).click()
    expect(sky.locator(".sky-stage")).to_be_hidden()
    assert p.evaluate("()=>fx.screenCalls===1&&fx.grants.length===0&&fx.streams.length===1&&fx.streams[0].stops===1")
    p.evaluate("()=>oxygenVisual.VisualSource.prototype.snapshot=fx.snapshot")
    # Existing genuine user-visible native companion review is separate.
    companion=sky.get_by_role("button",name="Windows companion",exact=True)
    companion.click();expect(p.locator("dialog[open]")).to_be_visible()
    p.evaluate("()=>{document.querySelector('#skydive form input').value='Solve 2x=8';document.querySelector('#skydive form').requestSubmit()}")
    expect(result).to_contain_text("Clear the source first");assert len(posts)==before
    p.evaluate("()=>window.chatTPGDocumentCompanion.stop()")
    sky.get_by_role("button",name="Close Skydive",exact=True).click();expect(sky).to_be_hidden()
    # Actual stale account, ordinary draft and source-scope checks below.
    field=open_sky()
    # Synthetic pending call-setup marker, no actual microphone or player.
    p.evaluate("()=>pendingCallSetup={}")
    before=len(posts)
    try:
        ask(field,"Solve 2x=8");expect(result).to_contain_text("Clear the source first")
        assert len(posts)==before
    finally:p.evaluate("()=>pendingCallSetup=null")
    # Tampered same-origin response is not a tool result or permission.
    hold[0]="preview";ask(field,"Solve 19x=38");wait_held()
    route,response=held.pop()
    altered=response.json();altered["answer"]="UNTRUSTED RESULT";altered["capability"]="local.current_clock"
    route.fulfill(json=altered)
    expect(result).to_contain_text("preview unavailable or stopped");expect(result).not_to_contain_text("UNTRUSTED RESULT")
    if width==390:
        # Hold the real response through the bounded client deadline. No
        # hidden retry, late output or fallback after releasing it.
        before=len(posts);hold[0]="preview";start=monotonic();ask(field,"Solve 11x=22");wait_held()
        expect(result).to_contain_text("preview unavailable or stopped",timeout=12000)
        assert monotonic()-start>=7.5 and len(posts)==before+1
        release_held();expect(result).not_to_contain_text("x = 2")
    hold[0]="preview";ask(field,"Solve 11x=22");wait_held()
    field.fill("Different editable Sky draft");expect(result).to_contain_text("Draft changed")
    release_held();expect(field).to_have_value("Different editable Sky draft")
    expect(result).not_to_contain_text("x = 2");expect(ordinary).to_have_value(DRAFT)
    hold[0]="scope";ask(field,"Solve 11x=22");wait_held()
    # This is a genuine client-side draft change during a held final
    # verification; no accepted answer in the new ordinary-draft scope.
    ordinary.fill("New ordinary draft wins");expect(result).to_contain_text("preview stopped")
    release_held();expect(result).not_to_contain_text("x = 2");expect(ordinary).to_have_value("New ordinary draft wins")
    hold[0]="preview";ask(field,"Solve 11x=22");wait_held();close_sky()
    release_held();expect(sky).to_be_hidden()
    field=open_sky();expect(result).to_be_empty()
    hold[0]="preview";ask(field,"Solve 11x=22");wait_held();go(other)
    release_held();expect(sky).to_be_hidden();expect(ordinary).to_have_value("")
    # New route, Temporary, TOD, project, Study, pending task cannot obtain
    # a preview. Real current account task target is queued, not executed.
    for label,route in (("draft","__draft__"),("temporary","__temp__"),("TOD",dot_mode),
                        ("project",project),("Study",study),("pending",task["threadId"])):
        go(route,waiting=label=="pending")
        if label=="Study":
            assert p.evaluate("()=>routeConversationMeta?.studyMode===true")
            # Previously keyless Study hid the mode control and returned
            # undefined, despite authoritative saved metadata being true.
            if not model_ready:assert p.evaluate("()=>window.studyForThisTurn()===undefined")
        before=len(posts);field=open_sky();ask(field,"Solve 2x=8")
        expect(result).to_contain_text("Clear the source first");assert len(posts)==before,label
        close_sky()
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    go(tid);expect(ordinary).to_have_value("New ordinary draft wins")
    # A changed server generation and lock must deny the result even if a
    # stale page still carries the old route metadata. Keep the user's draft.
    field=open_sky();workspace.state.update_conversation_meta(tid,locked=True)
    ask(field,"Solve 2x=8");expect(result).to_contain_text("preview unavailable or stopped")
    expect(field).to_have_value("Solve 2x=8");workspace.state.update_conversation_meta(tid,locked=False)
    close_sky()
    assert not p.evaluate("()=>fx.spoken.length")
    assert workspace.history(tid)==saved_history
    # The initial calculation has really completed, but its final
    # non-computing scope request is held BEFORE reaching the server.
    # A same-owner lock or reboot during that gap previously rendered a
    # stale result despite the generic session boolean still being true.
    field=open_sky()
    for change in ("lock","reboot"):
        before=len(posts);checks=len(scope_checks);hold[0]="scope"
        ask(field,"Solve 23x=46");wait_held()
        assert len(posts)==before+1 and len(scope_checks)==checks+1
        if change=="lock":workspace.state.update_conversation_meta(tid,locked=True)
        else:workspace.state.change({"action":"reboot"})
        release_held();expect(result).to_contain_text("preview unavailable or stopped")
        expect(result).not_to_contain_text("x = 2");expect(field).to_have_value("Solve 23x=46")
        assert workspace.history(tid)==saved_history
        if change=="lock":workspace.state.update_conversation_meta(tid,locked=False)
    close_sky()
    # After real server reboot, reload to establish the new actual
    # generation before any further explicit user request.
    p.goto(origin+"/?thread="+tid,wait_until="domcontentloaded")
    p.wait_for_function("([id,generation])=>activeThreadId===id&&assistantGeneration===generation&&!workspaceThreadHistoryBlocked()",arg=[tid,workspace.state.generation])
    p.evaluate("""()=>{window.prefs.skySpeech=true;fx.spoken=[];
        speakCallSentence=async(text,voice,signal,start)=>{fx.spoken.push(text);return '';};}""")
    expect(ordinary).to_have_value("New ordinary draft wins")
    if model_ready:
        ordinary.fill("Ordinary fixture question");p.get_by_role("button",name="Send message",exact=True).click()
        p.wait_for_function("()=>visibleMessages.some(m=>m.content==='Mock reply: Ordinary fixture question')")
        assert len(posted_chat)==1
    else:assert not posted_chat
    # Valid old preview response withheld across actual cookie replacement;
    # the fresh /api/session check must prevent rendering under new identity.
    field=open_sky();hold[0]="preview";ask(field,"Solve 19x=38");wait_held()
    register(ctx,origin);release_held()
    p.wait_for_function("()=>workspaceSessionBlocked")
    expect(sky).to_be_hidden()
    assert not result.text_content().count("x = 2")
    assert len(visual_requests)==1
    assert not outside and not forbidden and not errors,(outside,forbidden,errors)
    ctx.close()
    print(f"PASS {browser.browser_type.name} {width} model_ready={model_ready}: exact EN/Tamil clock/algebra with actual final session+saved scope and no model/history/speech; genuine typed gesture only, compound/refusal, quote/files, visual pending/frame/native review, explicit selected visual question preserved, draft/deadline/Stop/thread/nonordinary modes/project/Study/pending/late same-owner lock and reboot/account replacement; ordinary legacy chat preserved, zero unexpected POST/external.",flush=True)


def main():
    with TemporaryDirectory() as folder,sync_playwright() as pw:
        engine=os.getenv("SKY_PREVIEW_ENGINE","chromium")
        args={"headless":True};exe=os.getenv("OXYGEN_TEST_"+engine.upper())
        if exe:args["executable_path"]=exe
        if engine=="chromium":args["args"]=["--disable-background-networking"]
        browser=getattr(pw,engine).launch(**args)
        try:
            for index,width in enumerate(map(int,os.getenv("SKY_PREVIEW_WIDTHS","1363,390").split(","))):
                for model_ready in ((False,True) if width==1363 and engine=="chromium" else (False,)):
                    root=Path(folder)/(str(index)+"-"+str(model_ready));root.mkdir()
                    adapter=Adapter(model_ready)
                    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    server.accounts=Accounts(root,lambda path:Chat(path,adapter));server.local_personal_keys=False
                    origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                    try:
                        exercise(browser,server,origin,width,model_ready=model_ready)
                        assert adapter.calls==(["Ordinary fixture question"] if model_ready else []),adapter.calls
                    finally:server.shutdown();server.server_close()
        finally:browser.close()


if __name__=="__main__":main()
