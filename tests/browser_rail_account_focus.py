"""Measured desktop collapsed navigation and responsive nested-menu focus.
Disposable local accounts, no real provider or outside traffic.
"""
from functools import partial
from pathlib import Path
import secrets, os
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet


def run():
    with TemporaryDirectory() as t,sync_playwright() as pw:
        srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        srv.accounts=Accounts(Path(t),lambda p:Chat(p,MockAdapter()))
        srv.local_personal_keys=False
        origin=f"http://127.0.0.1:{srv.server_port}"
        Thread(target=srv.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,touch in [(1363,936,False),(390,844,True),(320,568,True)]:
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,
                                        service_workers="block",reduced_motion="reduce")
                blocked=[];errors=[]
                def guard(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    blocked.append(r.request.url);r.abort()
                ctx.route("**/*",guard)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
                    data={"name":"Fixture","email":f"rail{w}@example.test","password":secrets.token_urlsafe(20)}).ok
                p=ctx.new_page();p.set_default_timeout(15000)
                p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin,wait_until="domcontentloaded")
                p.wait_for_function("()=>window.account && !input.disabled")
                side=p.locator("#sidebar");opener=p.locator("#sidebar-close-btn")
                if not touch:
                    expect(opener.locator(".rail-brand-mark")).to_be_hidden()
                    opener.focus();opener.press("Enter")
                    expect(opener).to_have_attribute("aria-expanded","false")
                    mark=opener.locator(".rail-brand-mark")
                    expect(mark).to_be_visible(); expect(opener.locator(".ui-icon")).to_be_hidden()
                    assert mark.locator("use").evaluate("el=>el.getAttribute('href')==='#icon-rail-brand' && el.getBBox().width>0")
                    assert mark.bounding_box()["width"]==24
                    expect(opener).to_have_accessible_name("Expand sidebar")
                    assert abs(side.bounding_box()["width"]-52)<.5,side.bounding_box()
                    r=opener.bounding_box()
                    assert all(abs(r[k]-v)<.5 for k,v in zip(("x","y","width","height"),(8,8,36,36))),r
                    expect(p.locator("#sidebar-toggle")).to_be_hidden()
                    expect(opener).to_be_focused()
                    for sel in ("#new-chat-btn","#dot-mode-btn","#sidebar-space-btn","#sidebar-plugins-btn","#sidebar-more-btn","#account-menu-trigger"):
                        a=p.locator(sel);expect(a).to_be_visible()
                        b=a.bounding_box();assert b["x"]>=0 and b["x"]+b["width"]<=52.5 and b["height"]>=32,(sel,b)
                    # Distinct collapsed navigation remains real, including the account menu.
                    p.locator("#account-menu-trigger").click()
                    expect(p.locator("#account-menu-panel")).to_be_visible()
                    p.keyboard.press("Escape");expect(p.locator("#account-menu-trigger")).to_be_focused()
                    opener.focus();opener.press("Enter")
                    expect(opener).to_have_attribute("aria-expanded","true")
                    assert abs(side.bounding_box()["width"]-260)<.5,side.bounding_box()
                else:
                    p.locator("#sidebar-toggle").click()
                expect(opener.locator(".rail-brand-mark")).to_be_hidden()
                account=p.locator("#account-menu-trigger");account.click()
                menu=p.locator("#account-menu-panel");sub=p.locator("#account-submenu-panel")
                help=menu.get_by_role("button",name="Help",exact=True)
                help.focus();help.press("ArrowRight")
                first=sub.get_by_role("button",name="Help center",exact=True)
                expect(first).to_be_focused();expect(first).to_be_in_viewport()
                p.keyboard.press("End")
                last=sub.get_by_role("button",name="Report a bug",exact=True)
                expect(last).to_be_focused();expect(last).to_be_in_viewport()
                if touch: assert last.bounding_box()["height"]>=44
                p.keyboard.press("Escape");expect(sub).to_be_hidden();expect(help).to_be_focused()
                help.press("ArrowRight");expect(first).to_be_focused()
                p.keyboard.press("End");expect(last).to_be_focused()
                # Rotation/resize closes the submenu and returns actual focus to Help.
                p.set_viewport_size({"width":w,"height":h-10})
                expect(sub).to_be_hidden();expect(help).to_be_focused();expect(help).to_be_in_viewport()
                p.keyboard.press("Escape");expect(menu).to_be_hidden();expect(account).to_be_focused()
                if touch:p.locator("#sidebar-close-btn").click()
                p.locator("#message").fill("Synthetic message actions fixture")
                p.get_by_role("button",name="Send message",exact=True).click()
                expect(p.locator("#messages li.assistant .message-body")).to_contain_text("Synthetic message actions fixture")
                more=p.get_by_role("button",name="More response actions",exact=True).last
                more.focus();more.press("Enter")
                panel=p.locator(".response-more-group.is-open .response-more-panel")
                expect(panel).to_be_visible()
                # Existing disclosure uses Tab (not an ARIA menu). No new key semantics.
                p.keyboard.press("Tab")
                expect(panel.locator("button:visible").first).to_be_focused()
                p.keyboard.press("Escape")
                expect(panel).to_be_hidden();expect(more).to_be_focused()
                assert not blocked and not errors,(blocked,errors)
                print(f"PASS {w}x{h}: single rail/reopen, nested Help End/resize focus, message disclosure Tab/Escape",flush=True)
                ctx.close()
            browser.close()
        finally:srv.shutdown();srv.server_close()


if __name__=="__main__":run()
