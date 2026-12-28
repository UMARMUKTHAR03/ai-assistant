"""Owner-only model picker and typed preview, synthetic routes, no real providers."""
from functools import partial
import os,secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import Quiet,ready

TEXT="/api/shared-free-text"
MODEL="qwen/qwen3.8-27b"
LABEL="Qwen · Shared"

def exercise(browser,server,origin,width,height):
    ctx=browser.new_context(viewport={"width":width,"height":height},service_workers="block")
    seen=[];errors=[];blocked=[];native_dialogs=[];eligible=[False];limit=[False];reply_model=[MODEL]
    initial_cookie=[None];replacing=[False];stale_status=[];bad_json=[False]
    def route(r):
        req=r.request;url=req.url
        if not url.startswith(origin+"/"):
            blocked.append(url);return r.abort()
        path=url.removeprefix(origin)
        if path in (TEXT,TEXT+"/status",TEXT+"/cancel"):
            seen.append((path,req.post_data_json if req.post_data_buffer else None))
            assert req.method=="POST" and req.headers.get("x-oxygen-workspace-context") and "x-oxygen-provider" not in req.headers
            if path==TEXT+"/status":
                assert not req.post_data_buffer
                # The replacement-cookie case goes through actual account
                # authorization, rather than a permissive synthetic status.
                if replacing[0]:
                    cookie=req.all_headers().get("cookie","")
                    assert initial_cookie[0] not in cookie,cookie
                    stale_status.append(True)
                    return r.continue_()
                return r.fulfill(status=200 if eligible[0] else 403,
                    json={"available":True,"model":MODEL,"maxChars":500,"currentMessageOnly":True})
            d=req.post_data_json
            if path==TEXT+"/cancel":
                assert set(d)=={"requestId"} and len(d["requestId"])==32
                return r.fulfill(json={"stopped":True})
            assert set(d)=={"requestId","message","consent"} and d["consent"] is True and len(d["message"])<=500 and len(d["requestId"])==32
            if limit[0]:return r.fulfill(status=429,json={"error":"capacity"})
            if bad_json[0]:return r.fulfill(content_type="application/json",body="RAW_PRIVATE_MALFORMED_FIXTURE")
            return r.fulfill(json={"reply":"Fixture reply to "+d["message"],"model":reply_model[0]})
        # An unrelated periodic session check must not be the reason this
        # regression passes. The final owner status itself must deny.
        if replacing[0] and path=="/api/session" and req.method=="GET":return r.fulfill(json={"ok":True})
        if req.method=="POST" and path in ("/api/chat","/api/transcribe","/api/transcribe/preview","/api/tts"):
            blocked.append(path);return r.abort()
        if path.startswith("/api/general-free-text/") or path.startswith("/api/shared-free-voice/"):
            blocked.append(path);return r.abort()
        return r.continue_()
    ctx.route("**/*",route)
    server.shared_free_text=None
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
        "name":"Owner typed fixture","email":secrets.token_hex(7)+"@example.org","password":secrets.token_urlsafe(18)}).ok
    initial_cookie[0]=next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session")
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    def native_dialog(d):
        native_dialogs.append(d.type);d.dismiss()
    p.on("dialog",native_dialog)
    p.goto(origin,wait_until="domcontentloaded");ready(p,"window.account && workspaceSessionContext && !input.disabled && window.openOwnerSharedText")
    # Test direct typing on a device with no microphone support.
    p.evaluate("()=>{window.fxMic=0;openMicrophone=async()=>{window.fxMic++;throw Error('unexpected microphone')};}")
    model=p.locator("#composer-model-pill");menu=p.locator("#configured-model-menu")
    if not model.is_visible():p.locator("#message").click()
    model.click();expect(menu.get_by_text("Model & API settings")).to_be_visible()
    expect(menu.get_by_text(LABEL,exact=True)).to_have_count(0);assert not seen;model.click()
    server.shared_free_text=SimpleNamespace()
    model.click();expect(menu.get_by_text("Model & API settings")).to_be_visible()
    # Wait for the actual fixture status response (not a fixed sleep).
    ready(p,"performance.getEntriesByName(location.origin+'/api/shared-free-text/status').length>0")
    expect(menu.get_by_text(LABEL,exact=True)).to_have_count(0);model.click()
    assert seen==[(TEXT+"/status",None)]
    eligible[0]=True
    def open_panel():
        model.click();menu.get_by_text(LABEL,exact=True).click()
        dlg=p.get_by_role("dialog",name=LABEL,exact=True);expect(dlg).to_be_visible();return dlg
    dlg=open_panel()
    box=dlg.get_by_role("textbox",name="Shared text message")
    send=dlg.get_by_role("button",name="Send",exact=True)
    stop=dlg.get_by_role("button",name="Stop",exact=True)
    review=dlg.locator('[aria-label="Review message"]')
    approve=review.get_by_role("button",name="Send to Groq",exact=True)
    cancel=review.get_by_role("button",name="Cancel",exact=True)
    expect(send).to_be_disabled();box.fill("x"*500)
    expect(box).to_have_value("x"*500);expect(send).to_be_enabled()
    expect(review).to_be_hidden();n=len(seen)
    send.click();expect(review).to_be_visible();expect(cancel).to_be_focused()
    expect(review).to_contain_text("Send only this message to Groq?")
    expect(review).to_contain_text("No chat history or files")
    assert len(seen)==n
    # Default keyboard activation cancels, not sends. Draft stays intact.
    p.keyboard.press("Enter");expect(review).to_be_hidden();expect(box).to_be_focused()
    assert len(seen)==n;expect(box).to_have_value("x"*500)
    # Explicit Cancel and edits invalidate the single-use review. An old
    # hidden confirm element must not be able to dispatch a request.
    send.click();cancel.click();expect(review).to_be_hidden();assert len(seen)==n
    review.locator('button').last.evaluate("el=>el.click()");assert len(seen)==n
    send.click();box.fill("Edited after review");expect(review).to_be_hidden()
    review.locator('button').last.evaluate("el=>el.click()");assert len(seen)==n
    # Even a programmatic edit without an input event must invalidate consent.
    send.click();box.evaluate("el=>el.value='Unreviewed edit'");approve.click()
    expect(review).to_be_hidden();assert len(seen)==n;expect(box).to_have_value("Unreviewed edit")
    # Programmatically oversized input still cannot dispatch.
    box.evaluate("(el)=>{el.value='x'.repeat(501);el.dispatchEvent(new Event('input'))}")
    expect(send).to_be_disabled();assert len(seen)==n
    def submit(double=False):
        before=len(seen);send.click();expect(review).to_be_visible()
        assert len(seen)==before
        if double: approve.evaluate("el=>{el.click();el.click()}")
        else: approve.click()
    box.fill("Hello typed");submit(double=True)
    expect(dlg.get_by_role("log")).to_contain_text("Fixture reply to Hello typed")
    assert [x for x in seen if x[0]==TEXT][-1][1]["message"]=="Hello typed"
    box.fill("Follow up");submit();expect(dlg.get_by_role("log")).to_contain_text("Fixture reply to Follow up")
    assert [x for x in seen if x[0]==TEXT][-1][1]["message"]=="Follow up" and len([x for x in seen if x[0]==TEXT])==2
    limit[0]=True;box.fill("Keep my draft");submit()
    expect(dlg.get_by_role("status")).to_contain_text("No automatic retry or paid fallback")
    expect(box).to_have_value("Keep my draft");limit[0]=False
    reply_model[0]="unexpected";submit();expect(dlg.get_by_role("status")).to_contain_text("Incomplete shared reply")
    expect(dlg.get_by_role("log")).not_to_contain_text("Keep my draft");reply_model[0]=MODEL
    bad_json[0]=True;submit();expect(dlg.get_by_role("status")).to_contain_text("Shared text did not complete")
    expect(dlg).not_to_contain_text("RAW_PRIVATE_MALFORMED_FIXTURE");bad_json[0]=False
    p.evaluate("""()=>{const original=workspaceFetch;window.fxLate=false;workspaceFetch=(path,opts={})=>{
        if(path==='/api/shared-free-text'&&window.fxLate){window.fxLate=false;window.fxSignal=opts.signal;
        return new Promise(resolve=>{window.fxFinish=()=>resolve(new Response(JSON.stringify({reply:'stale forbidden reply',model:'qwen/qwen3.8-27b'}),{headers:{'Content-Type':'application/json'}}));});}
        return original(path,opts);};}""")
    p.evaluate("window.fxLate=true");submit();ready(p,"window.fxFinish");stop.click();ready(p,"window.fxSignal.aborted")
    p.evaluate("window.fxFinish()");expect(dlg.get_by_role("log")).not_to_contain_text("stale forbidden reply")
    expect(dlg.get_by_role("status")).to_contain_text("Draft kept");expect(box).to_have_value("Keep my draft")
    # A stale workspace change must close and clear local data without sending a
    # cancellation against a newer account context.
    p.evaluate("window.fxLate=true");submit();ready(p,"window.fxLate===false")
    p.evaluate("window.dispatchEvent(new StorageEvent('storage',{key:'chattpg-workspace-changed',newValue:'fixture change'}))")
    expect(dlg).to_have_count(0);p.evaluate("window.fxFinish()")
    # Hold a completed fixture response, then use the actual HTTP account
    # service to replace the HttpOnly cookie without a storage event. The
    # response must never append even briefly; the final owner status must
    # reach the genuine current-context gate and lock the stale workspace.
    dlg=open_panel();box=dlg.get_by_role("textbox",name="Shared text message")
    send=dlg.get_by_role("button",name="Send",exact=True)
    review=dlg.locator('[aria-label="Review message"]')
    approve=review.get_by_role("button",name="Send to Groq",exact=True)
    box.fill("Do not publish after cookie replacement")
    p.evaluate("""()=>{window.fxLate=true;window.fxPublished=false;
        window.fxObserver=new MutationObserver(records=>{for(const record of records)
        for(const node of record.addedNodes)if(node.textContent?.includes('stale forbidden reply'))window.fxPublished=true;});
        window.fxObserver.observe(document.body,{childList:true,subtree:true});}""")
    submit();ready(p,"window.fxLate===false")
    replacing[0]=True
    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
        "name":"Replacement disposable fixture","email":secrets.token_hex(7)+"@example.org","password":secrets.token_urlsafe(18)}).ok
    assert next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session")!=initial_cookie[0]
    p.evaluate("window.fxFinish()")
    expect(dlg).to_have_count(0);expect(p.locator("#workspace-session-recovery")).to_be_visible()
    assert stale_status and p.evaluate("!fxPublished"),(stale_status,p.evaluate("fxPublished"))
    assert p.evaluate("fxMic")==0 and not errors and not blocked and not native_dialogs,(errors,blocked,native_dialogs)
    # Exact fixture-only route, no normal composer or voice/provider fallback.
    assert all(path in (TEXT,TEXT+"/status",TEXT+"/cancel") for path,_ in seen)
    ctx.close();print(f"PASS {width}x{height}: configured/owner-only eligibility, in-app explicit review/Cancel/edit invalidation/no native dialog/no duplicate send, 500 chars, current-only, 429/wrong model, Stop, stale teardown, actual replacement-cookie denial and sanitized malformed response; no real mic/provider/fallback.",flush=True)

if __name__=="__main__":
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start();origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in ((1363,936),(390,844),(320,568)):exercise(browser,server,origin,w,h)
            browser.close()
        finally:server.shutdown();server.server_close()
