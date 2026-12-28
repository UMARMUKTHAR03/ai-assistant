"""First open and reload of idle TOD Black mode; no real audio/account/provider."""
from functools import partial
import os,secrets,uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from tests.browser_sidebar_navigation import sidebar_target
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_workspace_title_and_tod_history import HOLD

FRAMES = """
window.todFrames=[];
function observeTOD(){
  const chat=document.querySelector('.chat'), header=document.querySelector('.chat-header');
  if(chat&&header&&document.body&&!chat.hidden&&!document.body.classList.contains('chat-thread-mode')&&
     !document.body.classList.contains('call-active')&&document.documentElement.dataset.theme==='black') {
    const c=getComputedStyle(chat),h=getComputedStyle(header);
    if(window.todFrames.length<400)window.todFrames.push({canvas:c.backgroundColor,header:h.backgroundColor,image:h.backgroundImage});
  }
  requestAnimationFrame(observeTOD);
}
requestAnimationFrame(observeTOD);
"""

def run():
    expect.set_options(timeout=60000)
    output=os.getenv("OXYGEN_BLACK_TOD_SCREENSHOTS")
    if output:Path(output).mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in [(1363,936),(390,844),(320,568)]:
                touch=w<=672
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
                ctx.add_init_script(HOLD+FRAMES)
                external=[];errors=[]
                def guard(r):
                    if r.request.url.startswith(origin+"/"):return r.continue_()
                    external.append(r.request.url);return r.abort()
                ctx.route("**/*",guard)
                def post(path,**data):
                    r=ctx.request.post(origin+path,data=data,headers={"Origin":origin})
                    assert r.ok,r.text()
                    return r.json()
                post("/auth/register",name="Black TOD fixture",email=f"black-{w}@example.test",password=secrets.token_urlsafe(20))
                p=ctx.new_page();p.set_default_timeout(60000);p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin,wait_until="domcontentloaded")
                p.wait_for_function("()=>window.account && !input.disabled && activeThreadId==='__draft__'")
                l=p.locator
                def nav(selector):
                    if touch and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):l("#sidebar-toggle").click()
                    sidebar_target(p,selector).click()
                nav("#account-settings")
                if l("#settings-category-picker").is_visible():l("#settings-category-picker").click()
                l("[data-settings-cat=appearance]").click()
                l(".theme-samples [data-mode=black]").click()
                p.wait_for_function("()=>window.prefs.theme==='black' && document.documentElement.dataset.theme==='black'")
                p.evaluate("async()=>await prefQueue")
                # The backend permits a custom palette even with Black chosen.
                # Seed a visible tint; confirm it remains on ordinary workspace,
                # not the idle TOD area requested to be solid black.
                post("/api/settings",ui_prefs_patch={"theme":"black","background":"#163d79"})
                l("#full-settings-back").click()
                p.reload(wait_until="domcontentloaded")
                p.wait_for_function("()=>window.account && !input.disabled && activeThreadId==='__draft__'")
                expect(l("html")).to_have_attribute("data-theme","black")
                expect(l(".chat")).to_have_css("background-color","rgb(22, 61, 121)")
                def solid(name):
                    expect(l("#profile-identity")).to_be_visible()
                    expect(l(".chat")).to_have_css("background-color","rgb(0, 0, 0)")
                    expect(l(".chat-header")).to_have_css("background-color","rgb(0, 0, 0)")
                    expect(l(".chat-header")).to_have_css("background-image","none")
                    expect(l("#profile-identity [data-assistant-avatar]")).to_have_attribute("href","#icon-cloud")
                    p.wait_for_function("()=>window.todFrames.length>0")
                    frames=p.evaluate("window.todFrames")
                    assert all(f=={"canvas":"rgb(0, 0, 0)","header":"rgb(0, 0, 0)","image":"none"} for f in frames),frames
                    if output:p.screenshot(path=str(Path(output)/f"{w}-{name}.png"))
                # First-ever TOD navigation: no history, delayed response.
                p.evaluate("sessionStorage.setItem('hold-tod','1');window.todFrames=[]")
                nav("#dot-mode-btn")
                p.wait_for_function("()=>typeof window.releaseTodHistory==='function'")
                expect(l("#dot-history-message")).to_have_text("Loading conversation…")
                expect(l("#dot-intro")).to_be_hidden()
                solid("first-loading")
                p.evaluate("window.releaseTodHistory()")
                expect(l("#dot-intro")).to_be_visible()
                solid("first-empty")
                # Existing history and reload, including first animation frames
                # while the actual history response has not finished.
                post("/api/chat",threadId="dot",message="Existing idle fixture",requestId=str(uuid.uuid4()))
                p.evaluate("sessionStorage.setItem('hold-tod','1')")
                p.reload(wait_until="domcontentloaded")
                p.wait_for_function("()=>typeof window.releaseTodHistory==='function'")
                expect(l("#dot-intro")).to_be_hidden()
                solid("reload-loading")
                p.evaluate("window.releaseTodHistory()")
                expect(l("#messages")).to_contain_text("Existing idle fixture")
                expect(l("#dot-intro")).to_be_hidden()
                solid("reload-history")
                nav("#new-chat-btn")
                p.wait_for_function("()=>activeThreadId==='__draft__'")
                expect(l(".chat")).to_have_css("background-color","rgb(22, 61, 121)")
                # Every idle theme is solid (no welcome blue); System remains
                # light globally, Light white and Dark its existing neutral.
                for mode,expected in [("dark","rgb(20, 23, 28)"),("light","rgb(255, 255, 255)"),("system","rgb(255, 255, 255)")]:
                    nav("#account-settings")
                    if l("#settings-category-picker").is_visible():l("#settings-category-picker").click()
                    l("[data-settings-cat=appearance]").click()
                    l(f".theme-samples [data-mode={mode}]").click()
                    p.wait_for_function("(mode)=>window.prefs.theme===mode",arg=mode)
                    p.evaluate("async()=>await prefQueue")
                    l("#full-settings-back").click()
                    expect(l(".chat")).to_have_css("background-color",expected)
                    nav("#dot-mode-btn")
                    p.wait_for_function("()=>activeThreadId==='dot'")
                    expect(l(".chat-header")).to_have_css("background-color",expected)
                    expect(l(".chat-header")).to_have_css("background-image","none")
                    nav("#new-chat-btn")
                    p.wait_for_function("()=>activeThreadId==='__draft__'")
                assert not external and not errors,(external,errors)
                print(f"PASS {w}x{h}: first-open delayed/empty and reload history frames solid black, mascot retained, custom palette outside TOD retained, System/Light/Dark solid",flush=True)
                ctx.close()
            browser.close()
        finally:server.shutdown()

if __name__=="__main__":run()
