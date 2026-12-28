"""Real unified navigation/history wheel and touch-scroll regression, synthetic local data.
The primary New chat and TOD buttons must remain visible and hit-testable.
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from tests.browser_workspace_entry import Quiet
from tests.browser_assistant_controls import MEDIA
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs


def hit(control):
    return control.evaluate("""e=>{const r=e.getBoundingClientRect();
        return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))}""")


def scroll(page,ctx,control,touch):
    box=control.bounding_box()
    assert box and box["height"]>20,box
    x=box["x"]+box["width"]*.5
    if touch:
        # Real input events, not assignment to scrollTop; the browser itself
        # performs default touch scrolling in the lower workspace/history region.
        start=box["y"]+box["height"]-8
        distance=min(125,box["height"]-16)
        cdp=ctx.new_cdp_session(page)
        cdp.send("Input.dispatchTouchEvent",{"type":"touchStart","touchPoints":[{"x":x,"y":start}]})
        for i in range(1,11):
            cdp.send("Input.dispatchTouchEvent",{"type":"touchMove","touchPoints":[{"x":x,"y":start-distance*i/10}]})
            page.wait_for_timeout(20)
        cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
        cdp.detach()
    else:
        page.mouse.move(x,box["y"]+box["height"]*.5)
        page.mouse.wheel(0,420)


def exercise(page,ctx,w,h,touch):
    l=page.locator
    if touch:l("#sidebar-toggle").click()
    side=l("#sidebar");lower=l("#sidebar-lower-scroll");history=l("#thread-list");projects=l("#project-list")
    expect(history.locator(".thread-row")).to_have_count(32)
    expect(projects.locator(".project-row")).to_have_count(7)
    primary=[l("#new-chat-btn"),l("#dot-mode-btn")]
    secondary=[l("#sidebar-space-btn"),l("#sidebar-plugins-btn"),l("#sidebar-more-btn"),l(".projects-section"),l(".recents-section")]
    anchors=[l(".sidebar-top"),*primary,l(".sidebar-footer")]
    initial=[b.bounding_box() for b in anchors]
    secondary_initial=[b.bounding_box()["y"] for b in secondary]
    assert all(hit(b) for b in primary)
    assert hit(l("#account-menu-trigger"))
    area=lower.bounding_box();dot=primary[-1].bounding_box()
    assert .0<=area["y"]-(dot["y"]+dot["height"])<=3,(w,h,area,dot)
    assert area["height"]>=35 and area["y"]+area["height"]<=initial[-1]["y"]+1,(w,h,area,initial[-1])
    before=lower.evaluate("e=>({scroll:e.scrollTop,height:e.scrollHeight,view:e.clientHeight})")
    assert before["height"]>before["view"] and before["scroll"]==0,before
    assert all(x.evaluate("e=>e.scrollHeight<=e.clientHeight+1") for x in (history,projects))
    scroll(page,ctx,lower,touch)
    page.wait_for_function("()=>document.querySelector('#sidebar-lower-scroll').scrollTop>0")
    # Wait for the compositor's touch inertia to settle before comparing all
    # measured positions to the single scroll offset.
    page.wait_for_timeout(900 if touch else 200)
    actual=lower.evaluate("e=>e.scrollTop")
    assert side.evaluate("e=>e.scrollTop") == 0
    assert all(abs(b.bounding_box()["y"]-r["y"])<1 for b,r in zip(anchors,initial))
    assert all(hit(b) for b in primary) and hit(l("#account-menu-trigger"))
    assert all(abs(b.bounding_box()["y"]-y+actual)<=1 for b,y in zip(secondary,secondary_initial)),(w,h,actual)
    if folder:=os.getenv("OXYGEN_STICKY_SIDEBAR_SHOTS"):
        side.screenshot(path=str(Path(folder)/f"actual-scrolled-sidebar-{w}x{h}.png"),animations="disabled")
    # Genuine keyboard access to the lower region reaches both ends, while
    # leaving the always-visible controls and footer at their original bounds.
    lower.focus();page.keyboard.press("End")
    page.wait_for_function("()=>{let e=document.querySelector('#sidebar-lower-scroll');return e.scrollTop+e.clientHeight>=e.scrollHeight-2}")
    last=history.locator(".thread-row").last.locator(".thread-select").first
    assert hit(last),(w,h,last.bounding_box(),lower.bounding_box())
    assert all(hit(b) for b in primary) and hit(l("#account-menu-trigger"))
    page.keyboard.press("Home");page.wait_for_function("()=>document.querySelector('#sidebar-lower-scroll').scrollTop===0")
    assert hit(l("#sidebar-space-btn")),(w,h,lower.bounding_box(),l("#sidebar-space-btn").bounding_box())
    # The inner rows use normal keyboard tab/focus scrolling, even on a
    # short window; lower navigation never hides the primary controls.
    l("#sidebar-more-btn").focus();assert hit(l("#sidebar-more-btn"))
    l("#projects-toggle-btn").focus();assert hit(l("#projects-toggle-btn"))
    assert all(hit(b) for b in primary) and hit(l("#account-menu-trigger"))
    print(f"PASS {w}x{h}: real {'touch' if touch else 'wheel'} lower scroll {actual}px; New chat/TOD/footer anchored, all secondary rows share scroll, keyboard reaches both ends",flush=True)


def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()));server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,touch in ((1600,732,False),(1363,936,False),(390,844,True),(320,568,True),(1024,480,False),(1024,360,False)):
                ctx=browser.new_context(viewport={"width":w,"height":h},is_mobile=touch,has_touch=touch,
                    service_workers="block",reduced_motion="reduce")
                blocked=[];errors=[]
                def guard(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    blocked.append("non-fixture request");return r.abort()
                ctx.route("**/*",guard);ctx.add_init_script(MEDIA)
                def post(path,**data):
                    response=ctx.request.post(origin+path,headers={"Origin":origin},data=data)
                    assert response.ok,(path,response.status)
                post("/auth/register",name="Fixture",email=f"sticky-{w}-{h}@example.test",password=secrets.token_urlsafe(18))
                post("/api/settings",ui_prefs_patch={"theme":"black","compactMobileTabs":False})
                for i in range(7):post("/api/conversations",action="project-create",name=f"Synthetic project {i:02}")
                for i in range(32):post("/api/conversations",action="create",title=f"Synthetic thread {i:02}")
                page=ctx.new_page();page.set_default_timeout(10000);page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(origin,wait_until="domcontentloaded")
                page.wait_for_function("()=>window.account&&!document.querySelector('#message').disabled&&window.projectCatalog?.length===7&&window.prefs")
                page.evaluate("window.prefsReady")
                exercise(page,ctx,w,h,touch)
                assert not blocked and not errors,(blocked,errors)
                assert page.evaluate("fx.screenCalls===0&&fx.micStarts===0")
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()


if __name__=="__main__":run()
