"""Signed-in icon rendering/semantic consistency, using only local synthetic accounts.
Does not claim pixel equality with an external brand/reference.
Run: OXYGEN_TEST_CHROMIUM=/path/to/chromium python -m tests.browser_signed_in_icon_consistency
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright
from tests.browser_workspace_entry import Quiet
from tests.browser_assistant_controls import MEDIA, ready
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs


def glyph(control, key, *, visible=True):
    """Validate a real nonempty rendered glyph, not just its symbol name."""
    icon = control.locator("svg.ui-icon").first
    expect(icon.locator("use").first).to_have_attribute("href", "#icon-" + key)
    if visible:
        expect(icon).to_be_visible()
        assert icon.evaluate("""el=>{const b=el.getBBox(),r=el.getBoundingClientRect();
            return b.width>0&&b.height>0&&r.width>0&&r.height>0}"""), key


def audit(page, stage):
    result = page.evaluate("""()=>{let rendered=0,missing=[];
      for(const svg of document.querySelectorAll("svg.ui-icon")){
        const r=svg.getBoundingClientRect(),s=getComputedStyle(svg);
        if(!r.width||!r.height||s.visibility!=="visible"||
           !svg.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})) continue;
        const bad=[...svg.querySelectorAll("use")].find(u=>{
          const href=u.getAttribute("href")||u.getAttribute("xlink:href");
          return !href?.startsWith("#")||!document.getElementById(href.slice(1));
        });
        const b=svg.getBBox();
        if(bad||!b.width||!b.height)
          missing.push({glyph:bad?.getAttribute("href")||svg.querySelector("use")?.getAttribute("href")||"inline",
                        label:svg.closest("button")?.getAttribute("aria-label")});
        rendered++;
      }return {rendered,missing}}""")
    # The empty Space and Plugins surfaces intentionally hide the sidebar
    # on a phone; their cards may contain text/images rather than SVG.
    assert not result["missing"], (stage, result)
    assert result["rendered"] > 0 or stage.endswith((" space"," plugins")), (stage,result)
    print(stage, result["rendered"], "visible SVGs", flush=True)


def exercise(page, width, height, touch, theme):
    l = page.locator
    page.set_default_timeout(8000)
    ready(page, "window.account && !document.querySelector('#message').disabled && window.prefs")
    page.evaluate("window.prefsReady")
    page.evaluate("(theme)=>savePreferences({theme,compactMobileTabs:true})", theme)
    expect(l("html")).to_have_attribute("data-theme", theme)
    folder = os.getenv("ICON_AUDIT_SNAPSHOTS")
    prefix = f"{width}x{height}-{theme}"
    def check(stage):
        audit(page, f"{prefix} {stage}")
        if folder:
            Path(folder).mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(Path(folder)/f"{prefix}-{stage}.png"), animations="disabled")

    def sidebar():
        if touch and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
            l("#sidebar-toggle").click()

    sidebar()
    for selector,key in (("#dot-mode-btn","sidebar-tod"),("#sidebar-space-btn","sidebar-space-stack"),
                         ("#sidebar-plugins-btn","sidebar-plugins-tiles"),("#sidebar-more-btn","sidebar-more-dots")):
        glyph(l(selector),key)
    check("sidebar")
    l("#sidebar-more-btn").click()
    expect(l("#sidebar-more-menu")).to_be_visible()
    check("sidebar-more")
    page.keyboard.press("Escape")
    l("#account-menu-trigger").click()
    expect(l("#account-menu-panel")).to_be_visible()
    check("account-menu")
    page.keyboard.press("Escape")
    l("#new-chat-btn").click()
    if touch:
        glyph(l(".phone-tod-tab"),"sidebar-tod")
        more=l(".phone-tabs").get_by_role("button",name="More",exact=True)
        glyph(more,"sidebar-more-dots");more.click()
        grid=l(".phone-grid")
        glyph(grid.get_by_role("button",name="Space",exact=True),"sidebar-space-stack")
        glyph(grid.get_by_role("button",name="Plugins",exact=True),"sidebar-plugins-tiles")
        check("mobile-more")
        l(".phone-more").get_by_role("button",name="Close More").click()

    plus=l("#attach"); plus.click()
    menu=l("#attachment-menu")
    glyph(menu.get_by_role("button",name="Add Space files",exact=False),"sidebar-space-stack")
    glyph(menu.get_by_role("button",name="Plugins and integrations",exact=False),"sidebar-plugins-tiles")
    glyph(l("#more-composer-tools"),"sidebar-more-dots")
    check("composer-tools")
    l("#more-composer-tools").click()
    expect(l("#secondary-composer-tools")).to_be_visible()
    check("secondary-tools");page.keyboard.press("Escape")
    expect(menu).to_be_hidden()

    # Inject catalog test data into the GET response path only. No provider
    # key, model switch, or inference is performed; subsequent chat remains MockAdapter.
    page.evaluate("""()=>{const real=request;request=async(path,opts)=>{
      const v=await real(path,opts);
      if(path==="/api/settings"&&(!opts?.method||opts.method==="GET")) return {...v,modelStatus:{...v.modelStatus,
        model:"fixture-local-a",provider:"ollama",reasoning:"fast",ready:true,
        installedOllamaModels:["fixture-local-a","fixture-local-b"]}};
      return v;};}""")
    pill=l("#composer-model-pill");pill.click()
    disclosure=l(".model-choice-disclosure")
    expect(disclosure).to_be_visible();glyph(disclosure,"chevron-right")
    expect(disclosure).to_have_attribute("aria-expanded","false")
    disclosure.click()
    expect(disclosure).to_have_attribute("aria-expanded","true")
    selected=l("#configured-model-options [aria-current=true]")
    glyph(selected,"check");expect(selected).to_have_text("fixture-local-a")
    expect(l("#configured-model-options").get_by_role("button",name="fixture-local-b")).to_be_visible()
    check("model-selection")
    disclosure.click();expect(selected).to_be_hidden()
    page.keyboard.press("Escape");expect(l("#configured-model-menu")).to_be_hidden()
    expect(pill).to_be_focused()

    # Open/close the empty Sky Dive composer only. No voice or task review.
    page.evaluate("window.openSkydive()")
    sky=l("#skydive")
    expect(sky).to_be_visible()
    field=sky.get_by_role("textbox",name="Control computer",exact=True)
    if touch:field.tap()
    else:sky.locator("form").hover()
    check("sky-dive")
    hide=sky.get_by_role("button",name="Stop and hide composer")
    expect(hide).to_be_visible()
    hide.click();expect(sky).to_be_hidden()

    l("#message").fill("Icon fixture only")
    l("#send").click()
    expect(page.get_by_text("Mock reply: Icon fixture only",exact=True)).to_be_visible()
    response=l(".message-actions").filter(has=l(".response-more-trigger[aria-label='More response actions']")).last
    more_actions=response.get_by_role("button",name="More response actions",exact=True)
    more_actions.click()
    glyph(response.get_by_role("button",name="Save reply to Space",exact=True),"sidebar-space-stack")
    check("chat-response-actions")
    page.keyboard.press("Escape")

    sidebar();l("#dot-mode-btn").click()
    expect(l("#dot-intro")).to_be_visible();check("tod")
    l("#assistant-menu summary").click();check("tod-more");page.keyboard.press("Escape")
    l("#profile-open").click()
    for tab in ("Activity","Files","Customize"):
        page.get_by_role("tab",name=tab,exact=True).click()
        if tab=="Customize":
            page.get_by_role("button",name="Show 5 more",exact=True).click()
            glyph(page.get_by_role("button",name="Browse Plugins",exact=False),"sidebar-plugins-tiles")
        check("summary-"+tab.lower())
    if touch:l("#mobile-profile").get_by_role("button",name="Close",exact=True).click()
    else:l(".profile-tools").get_by_role("button",name="Close summary").click()
    sidebar();l("#sidebar-space-btn").click()
    expect(l("#space-view")).to_be_visible();check("space")
    l("#space-view").get_by_role("button",name="Back to chat",exact=True).click()
    sidebar();l("#sidebar-plugins-btn").click()
    expect(l("#plugins-view")).to_be_visible();check("plugins")

    page.evaluate("showPreferences('plugins')")
    settings=l("#full-settings-view")
    expect(settings).to_be_visible()
    picker=l("#settings-category-picker")
    if picker.is_visible() and picker.get_attribute("aria-expanded")!="true":picker.click()
    glyph(settings.locator('[data-settings-cat="plugins"]'),"sidebar-plugins-tiles")
    check("settings")
    l("#full-settings-back").click()
    # Existing Work toolbar uses the canonical directory glyph, even when its
    # workspace is inactive. Different Files/Projects glyphs intentionally stay distinct.
    glyph(l(".work-bar").get_by_role("button",name="Plugins",include_hidden=True),"sidebar-plugins-tiles",visible=False)
    for legacy,canonical in (("plugins","sidebar-plugins-tiles"),("dod-launcher","sidebar-tod"),
                             ("more","sidebar-more-dots")):
        expect(l("#icon-"+legacy+" use")).to_have_attribute("href","#icon-"+canonical)
    assert page.evaluate("fx.screenCalls===0 && fx.micStarts===0")


def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height,touch,theme in ((1363,936,False,"light"),(1600,900,False,"black"),(390,844,True,"light"),(320,568,True,"black")):
                ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,
                      reduced_motion="reduce",locale="en-US",service_workers="block",color_scheme="dark")
                blocked=[];errors=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    blocked.append("outside test origin");return route.abort()
                ctx.route("**/*",guard);ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture",
                   "email":f"icon-fixture-{width}@example.test","password":secrets.token_urlsafe(18)}).ok
                page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(origin,wait_until="domcontentloaded")
                exercise(page,width,height,touch,theme)
                assert not blocked and not errors,(blocked,errors)
                print(f"PASS {width}x{height} {theme}: icon consistency and rendered SVG audit; no real mic/provider or external network",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()


if __name__=="__main__":run()
