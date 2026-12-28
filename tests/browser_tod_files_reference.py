"""Recent Files disclosure, actual stored previews, no default extra controls, stale session guard."""
from functools import partial
import os
from pathlib import Path
from secrets import token_hex, token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import MEDIA, Quiet, ready


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0), partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,theme in [(1600,840,"dark"),(390,844,"light"),(320,568,"dark")]:
                mobile=w<500
                ctx=browser.new_context(viewport={"width":w,"height":h},is_mobile=mobile,has_touch=mobile,service_workers="block",reduced_motion="reduce")
                external=[];errors=[]
                def route(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    external.append(r.request.url);r.abort()
                ctx.route("**/*",route);ctx.add_init_script(MEDIA)
                def post(path,data,headers=None):
                    r=ctx.request.post(origin+path,headers={"Origin":origin,**(headers or {})},data=data)
                    assert r.ok,(r.status,r.text())
                    return r
                post("/auth/register",{"name":"Files fixture","email":token_hex(8)+"@example.test","password":token_urlsafe(20)})
                p=ctx.new_page();p.set_default_timeout(20000);p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin,wait_until="domcontentloaded",timeout=30000)
                ready(p,"window.account && !input.disabled && profile?.name")
                p.evaluate("theme=>applyTheme(theme)",theme)
                if mobile:p.locator("#sidebar-toggle").tap()
                p.locator("#dot-mode-btn").click()
                ready(p,"activeThreadId==='dot' && !input.disabled")
                p.locator("#profile-open").click()
                tab=p.get_by_role("tab",name="Files",exact=True)
                tab.click()
                pane=p.locator("#profile-tab-files")
                heading=pane.get_by_role("button",name="Files",exact=True)
                expect(pane.get_by_text("No files yet",exact=True)).to_be_visible(timeout=15000)
                expect(pane.locator("input")).to_have_count(0)
                expect(pane.get_by_role("button",name="Upload")).to_have_count(0)
                expect(pane.get_by_role("button",name="Show more")).not_to_be_visible()
                heading.click()
                expect(heading).to_have_attribute("aria-expanded","false")
                expect(pane.locator("#profile-files-content")).to_be_hidden()
                heading.click()
                expect(heading).to_have_attribute("aria-expanded","true")
                for i in range(7):
                    post("/api/attachments",f"Actual fixture file {i}".encode(),
                         {"X-File-Name":f"Saved fixture {i}.txt","X-Chat-Upload":"1"})
                actual=ctx.request.get(origin+"/api/space/files").json()["files"]
                assert len(actual)==7
                tab.click()
                rows=pane.locator(".profile-file-row")
                expect(rows).to_have_count(5,timeout=15000)
                expect(rows.first).to_have_attribute("aria-label",actual[0]["name"])
                more=pane.get_by_role("button",name="Show more",exact=True)
                expect(more).to_be_visible()
                if not mobile:
                    box=heading.bounding_box()
                    assert abs(box["height"]-24)<1.5 and abs(box["width"]-302)<=8,box
                    for name,width in [("Activity",70.43),("Files",51.07),("Customize",88.88)]:
                        r=p.get_by_role("tab",name=name,exact=True).bounding_box()
                        assert abs(r["width"]-width)<=1 and abs(r["height"]-32)<=1,r
                proof=os.getenv("TOD_FILES_REFERENCE_PROOF")
                if proof:
                    path=Path(proof);path.mkdir(parents=True,exist_ok=True)
                    p.screenshot(path=str(path/f"{w}-{theme}-files.png"),animations="disabled")
                more.click()
                expect(rows).to_have_count(7)
                expect(more).not_to_be_visible()
                target=rows.nth(5)
                expect(target).to_be_focused()
                target.click()
                dialog=p.get_by_role("dialog",name=actual[5]["name"],exact=True)
                expect(dialog).to_be_visible()
                expect(dialog).to_contain_text("Actual fixture file",timeout=15000)
                dialog.get_by_role("button",name="Close",exact=True).click()
                # Simulate a delayed response across assistant deletion/reset,
                # prove neither old names nor late file rows are restored.
                p.evaluate("""async ()=>{
                    const original=request, old=await original('/api/space/files');
                    window.filesRace={};
                    request=(path,opts)=>path==='/api/space/files'&&!opts
                        ? new Promise(resolve=>filesRace.finish=()=>resolve(old)) : original(path,opts);
                }""")
                tab.click()
                p.wait_for_function("()=>typeof filesRace.finish==='function'")
                p.evaluate("clearProfileFilesCache()")
                p.evaluate("filesRace.finish()")
                expect(rows).to_have_count(0)
                expect(pane).not_to_contain_text("Saved fixture")
                assert not external and not errors,(external,errors)
                ctx.close()
                print(f"PASS {w}×{h}: compact Files disclosure, 7 real files/5 initial, Show more, real preview, stale response discarded, tab geometry",flush=True)
            browser.close()
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
