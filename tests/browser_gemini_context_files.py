"""Browser, actual local auth/attachment endpoints, synthetic Gemini transport."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
import json
import os
import secrets
import httpx
from playwright.sync_api import sync_playwright,expect
from app import Chat,Handler,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend import deepseek_byok as bounds,gemini_context,providers
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import ready
from tests.test_deepseek_byok import stream
from tests.test_unified_provider_keys import discover,selection

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()))
        origin=f"http://127.0.0.1:{server.server_port}"
        server.accounts.origin=origin
        server.local_personal_keys=True;server.local_text_byok=True
        Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
        ctx=browser.new_context(service_workers="block",accept_downloads=True)
        outside=[];errors=[];seen=[]
        ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else outside.append(r.request.url) or r.abort())
        key="synthetic-context-browser-secret"
        def upstream(req):
            assert req.method=="POST" and req.url.path.endswith(":streamGenerateContent") and req.url.host=="generativelanguage.googleapis.com"
            assert req.headers["x-goog-api-key"]==key
            data=json.loads(req.content)
            assert set(data)=={"contents","generationConfig"}
            text=data["contents"][0]["parts"][0]["text"]
            seen.append(text)
            answer="## Browser fixture\n- Downloadable text" if "Create a PPTX" in text else "Synthetic document reply"
            event={"candidates":[{"content":{"role":"model","parts":[{"text":answer}]},"finishReason":"STOP"}]}
            return stream(("data: "+json.dumps(event)+"\n\n").encode(),content_type="text/event-stream")
        try:
            assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Local fixture","email":"first@example.org","password":secrets.token_urlsafe(16)}).ok
            page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
            # Seed an actual session-bound connected provider without exposing
            # the synthetic key to browser DOM. The picker has separate tests.
            token=next(c["value"] for c in ctx.cookies() if c["name"]=="bot_session")
            session=digest(token)
            import sqlite3
            with sqlite3.connect(server.accounts.db) as db: owner,=db.execute("SELECT id FROM accounts WHERE email='first@example.org'").fetchone()
            with patch.object(providers,"discover",return_value=("gemini-3.5-flash-lite",)):
                pending=server.accounts.providers.change(session,owner,discover("gemini-typed",key),local_text=True,current=lambda:True)["pending"]
            server.accounts.providers.change(session,owner,selection(pending),local_text=True,current=lambda:True)
            with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(upstream),trust_env=False,follow_redirects=False)):
                page.goto(origin);ready(page,"window.personalProvider?.provider==='gemini-typed' && (document.querySelector('#message')?.disabled===false)")
                # Use normal chat, not TOD. Starting on TOD deliberately
                # hides sharing control; new chat enters ordinary draft.
                if page.evaluate("activeThreadId")== "dot":
                    page.evaluate("document.querySelector('#new-chat-btn').click()")
                consent=page.locator(".gemini-context-consent input")
                expect(consent).to_be_hidden()
                expect(page.locator(".context-sharing-active")).to_be_hidden()
                def share():
                    page.locator("#attach").click()
                    page.locator("#more-composer-tools").click()
                    expect(consent).to_have_accessible_name("Share recent chat and selected file excerpts with Gemini")
                    consent.check()
                    page.locator("#message").click()
                    expect(page.locator(".context-sharing-active")).to_be_visible()
                assert not consent.is_checked()
                page.locator("#attachments").set_input_files({"name":"fixture.txt","mimeType":"text/plain","buffer":b"Browser file BLUEBIRD"})
                page.locator("#message").fill("Read document")
                page.locator("#send").click()
                expect(page.locator("#turn-status")).to_contain_text("only")
                assert seen==[]
                share()
                page.locator("#send").click()
                ready(page,"document.body.innerText.includes('Synthetic document reply') && !pendingTextTurns.size")
                # Draft promotion creates a new saved thread; sharing must
                # be explicitly re-enabled for that exact new thread.
                assert not consent.is_checked()
                assert page.evaluate("new URL(location.href).searchParams.get('thread')===activeThreadId")
                assert "Browser file BLUEBIRD" in seen[-1]
                share()
                page.locator("#message").fill("Create a PPTX about fixture")
                page.locator("#send").click()
                ready(page,"document.body.innerText.includes('document.pptx') && !pendingTextTurns.size")
                env=json.loads(seen[-1].removeprefix(gemini_context.HEADER))
                assert "Read document" in str(env["recentChat"])
                assert not env["selectedFileExcerpts"] and "BLUEBIRD" not in seen[-1]
                assert not outside and not errors,(outside,errors)
                assert len(seen)==2
                a_thread=page.evaluate("activeThreadId")
                # Opening a different thread must not silently share that
                # thread's contents even with the same key and account.
                page.locator("#new-chat-btn").click()
                ready(page,'activeThreadId==="__draft__"')
                expect(consent).not_to_be_checked()
                page.locator("#message").fill("Without context")
                page.locator("#send").click()
                ready(page,"!pendingTextTurns.size && document.body.innerText.includes('Without context')")
                assert seen[-1]=="Without context"
                b_thread=page.evaluate("activeThreadId")
                assert a_thread!=b_thread
                page.evaluate("id=>switchThread(id)",a_thread)
                ready(page,"activeThreadId==="+json.dumps(a_thread))
                expect(consent).not_to_be_checked()
                share()
                page.evaluate("id=>switchThread(id)",b_thread)
                ready(page,"activeThreadId==="+json.dumps(b_thread))
                expect(consent).not_to_be_checked()
                page.locator("#message").fill("Only latest in B")
                page.locator("#send").click()
                ready(page,"!pendingTextTurns.size && document.body.innerText.includes('Only latest in B')")
                assert seen[-1]=="Only latest in B"
                print("PASS local native browser consent visible, actual upload and same-chat context, real PPTX, draft promotion and existing A→B reset to current-only text; synthetic Gemini transport",flush=True)
        finally:
            ctx.close();browser.close();server.shutdown();server.server_close()

if __name__=="__main__":run()
