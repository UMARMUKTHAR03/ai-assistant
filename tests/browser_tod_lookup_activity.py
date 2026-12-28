"""An actual (fixture-only) TOD /api/chat lookup, then its own inspector row and answer."""
from functools import partial
import os
from pathlib import Path
from secrets import token_hex, token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import MEDIA, Quiet, ready
from tests.test_tod_lookup_activity import Adapter, ARTICLE, QUERY


class LookupFixture(Adapter, MockAdapter):
    """Known answer and local readiness, without a provider client."""


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server = ThreadingHTTPServer(("127.0.0.1",0), partial(Quiet, chat=None, transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts = Accounts(Path(tmp), lambda path: Chat(path, LookupFixture()))
        server.local_personal_keys = False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in [(1363,936),(390,844)]:
                ctx=browser.new_context(viewport={"width":w,"height":h}, is_mobile=w<500, has_touch=w<500,service_workers="block")
                external=[]; errors=[]
                def route(r):
                    if r.request.url.startswith(origin+"/"): return r.continue_()
                    external.append(r.request.url); r.abort()
                ctx.route("**/*",route); ctx.add_init_script(MEDIA)
                def post(path,data):
                    resp=ctx.request.post(origin+path,headers={"Origin":origin},data=data)
                    assert resp.ok, (path,resp.status)
                    return resp
                post("/auth/register",{"name":"TOD lookup QA","email":token_hex(8)+"@example.test","password":token_urlsafe(20)})
                post("/api/profile",{"action":"online-research","enabled":True})
                with patch("app.find_sources", return_value=[ARTICLE]) as mock:
                    response=post("/api/chat",{"message":QUERY,"voice":{"session":str(uuid4()),"turn":str(uuid4())},"threadId":"dot"})
                    assert '"searchActivity": "lookup"' in response.text(),response.text()
                    assert mock.call_count==1
                p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin,wait_until="domcontentloaded")
                ready(p,"window.account && !input.disabled && profile?.name")
                if w<500:p.locator("#sidebar-toggle").tap()
                p.locator("#dot-mode-btn").click()
                ready(p,"activeThreadId==='dot' && !input.disabled")
                p.locator("#profile-open").click()
                region=p.get_by_role("region",name="Task activity").get_by_role("region",name="Completed")
                expect(region.get_by_role("button")).to_have_count(1)
                expect(region).to_contain_text("Sources found")
                region.get_by_role("button").click()
                detail=p.get_by_role("dialog",name="Public source lookup #1")
                expect(detail).to_contain_text("Answer about "+QUERY)
                expect(detail.get_by_role("link",name=ARTICLE["title"])).to_have_attribute("href",ARTICLE["url"])
                expect(detail).to_contain_text("did not create a file")
                assert not external and not errors, (external,errors)
                print(f"PASS {w}x{h}: exact committed turn/source, no fabricated file or external request",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__": run()
