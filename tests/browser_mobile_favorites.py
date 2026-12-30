"""Retired bottom mobile tabs never reappear, even with legacy saved pins."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from tests.browser_workspace_entry import Quiet
from tests.sidebar_entry import sidebar, sidebar_action, sidebar_more, search_action
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in ((320,568),(390,844),(430,932)):
                creds={"name":"Favorites fixture","email":f"favorites-{w}@example.test","password":secrets.token_urlsafe(20)}
                def setup(register,who,legacy=False):
                    c=b.new_context(viewport={"width":w,"height":h},has_touch=True,is_mobile=True,locale="en-US",service_workers="block")
                    blocked=[]
                    def route(r):
                        if r.request.url.startswith(origin+"/"):return r.continue_()
                        blocked.append(r.request.url);return r.abort()
                    c.route("**/*",route)
                    if legacy:
                        c.add_init_script("localStorage.setItem("+repr("oxygen:tabs:"+who["email"])+", '[\"Projects\"]');")
                    path="/auth/register" if register else "/auth/login"
                    assert c.request.post(origin+path,headers={"Origin":origin},data=who).ok
                    p=c.new_page();p.set_default_timeout(12000);p.goto(origin)
                    p.wait_for_function("() => (window.account && window.prefsReady && !document.querySelector('#message').disabled)")
                    p.evaluate("window.prefsReady")
                    return c,p,blocked
                def no_tabs(p):
                    expect(p.locator(".phone-tabs,.phone-more,.phone-grid")).to_have_count(0)
                    expect(p.get_by_role("navigation",name="Main tabs")).to_have_count(0)
                    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                c,p,blocked=setup(True,creds,True);no_tabs(p)
                # Match the historical account-storage namespace exactly,
                # even when storageKey differs from the legacy email key.
                p.evaluate("""()=>localStorage.setItem('oxygen:tabs:'+(window.account.storageKey||window.account.email||'local'),JSON.stringify(['Projects','Images']))""")
                box=p.locator("#composer").bounding_box()
                assert box and box["x"]>=0 and box["x"]+box["width"]<=w+1 and box["y"]+box["height"]<=h+1,box
                assert c.request.post(origin+"/api/settings",headers={"Origin":origin},data={
                    "ui_prefs_patch":{"compactMobileTabs":True,"mobileTabs":["Projects","Images"]}}).ok
                p.reload(wait_until="domcontentloaded")
                p.wait_for_function("()=>window.account && !document.querySelector('#message').disabled")
                p.evaluate("window.prefsReady");no_tabs(p)
                # Preserve actual sidebar entry points, with no phantom tray.
                sidebar_action(p,"#dot-mode-btn");expect(p.locator("#dot-intro")).to_be_visible();no_tabs(p)
                sidebar_action(p,"#new-chat-btn");no_tabs(p)
                sidebar_action(p,"#sky-open");expect(p.locator("#skydive")).to_be_visible();no_tabs(p)
                p.locator("#skydive").get_by_role("button",name="Stop and hide composer").click()
                sidebar_more(p,"Images");expect(p.locator("#space-view")).to_be_visible()
                expect(p.locator("#space-view").get_by_label("Image source")).to_be_visible();no_tabs(p)
                c2,p2,blocked2=setup(False,creds);no_tabs(p2)
                sidebar_action(p2,"#sidebar-space-btn");expect(p2.locator("#space-view")).to_be_visible()
                c3,p3,blocked3=setup(True,{"name":"Other","email":f"other-favorites-{w}@example.test","password":secrets.token_urlsafe(20)})
                no_tabs(p3);sidebar(p3)
                p3.locator("#account-menu-trigger").click();p3.locator("#account-menu-panel").get_by_role("button",name="Settings",exact=True).click()
                expect(p3.get_by_role("switch",name="Compact mobile tabs")).to_have_count(0)
                response=c2.request.post(origin+"/api/settings",headers={"Origin":origin},data={"ui_prefs":'{"mobileTabs":["unsupported", "Images"]}'})
                assert response.status==400
                assert not(blocked+blocked2+blocked3)
                print(f"PASS {w}x{h}: legacy local pins and saved compact=true ignored; fresh/reopened/other owners, actual sidebar TOD/Space/Images/Sky Dive, no tray or preference",flush=True)
                for ctx in (c,c2,c3):ctx.close()
            b.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
