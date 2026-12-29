"""Real signed-in UI -> real local OCR. Generated non-sensitive image; no device media or network providers."""
from functools import partial
from io import BytesIO
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect,sync_playwright

from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import reveal_sky_tools, open_sky_tools
from tests.browser_assistant_controls import Quiet, ready
from tests.test_screen_guide import fixture


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        srv.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        srv.local_personal_keys=False
        origin=f"http://127.0.0.1:{srv.server_port}"
        Thread(target=srv.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            ctx=b.new_context(viewport={"width":1300,"height":850},service_workers="block")
            unexpected=[];sent=[];errors=[]
            def guard(r):
                if r.request.url.startswith(origin+"/"): return r.continue_()
                unexpected.append(r.request.url);r.abort()
            ctx.route("**/*",guard)
            assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Local OCR","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(18)}).ok
            page=ctx.new_page()
            page.on("request",lambda r: sent.append(r.url) if r.url==origin+"/api/skydive" else None)
            page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(origin,wait_until="domcontentloaded")
            ready(page,"window.account && typeof window.openSkydive==='function' && !input.disabled")
            page.locator("#sky-open").click()
            sky=page.locator("#skydive")
            open_sky_tools(page)
            sky.get_by_role("button",name="Skydive settings").click()
            page.get_by_role("button",name="Windows document companion",exact=True).click()
            d=page.get_by_role("dialog",name="Windows document companion")
            d.get_by_role("button",name="Connect Windows companion").click()
            expect(d.get_by_role("status")).to_contain_text("Cannot reach companion from this browser or site.")
            expect(d.get_by_role("status")).to_contain_text("No desktop control is active.")
            expect(d.get_by_label("Type one request")).to_be_hidden()
            assert not sent
            d.get_by_role("button",name="Stop & disconnect").click()
            expect(d).to_have_count(0)
            with page.expect_file_chooser() as choice:
                sky.get_by_role("button",name="Image or video",exact=True).click()
            out=BytesIO();fixture().save(out,"PNG")
            choice.value.set_files({"name":"generated-label.png","mimeType":"image/png","buffer":out.getvalue()})
            expect(sky.get_by_alt_text("Selected screenshot")).to_be_visible()
            assert not sent
            sky.get_by_label("Ask Skydive").fill("Find Settings")
            sky.get_by_role("button",name="Send to Skydive").click()
            expect(sky.locator(".sky-result")).to_contain_text("I found “Settings”",timeout=30000)
            expect(sky.get_by_role("group",name="Frame markers")).to_be_visible()
            assert len(sent)==1 and not unexpected and not errors,(sent,unexpected,errors)
            print("PASS signed-in Sky Dive > generated frame > actual Tesseract found Settings > marker. One explicit local request; no outside traffic. Companion unavailable path and Stop passed.",flush=True)
            b.close()
        finally:
            srv.shutdown();srv.server_close()


if __name__=="__main__":run()
