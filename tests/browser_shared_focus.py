"""Verify shared focus, single editor boundary, and visible keyboard navigation.
Uses the actual guest build and disposable local accounts with no provider calls.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
from tests import browser_workspace_entry as entry
from tests.browser_auth_reset import ROOT, ORIGIN
from backend.guest_static import GuestStatic

AUDIT = os.getenv("FOCUS_BASELINE") == "1"
OUT = os.getenv("OXYGEN_VISUAL_CAPTURE")
APP = ORIGIN + "/chattpg/"

def style(target):
    return target.evaluate("""e=>{const c=getComputedStyle(e);return {
        outline:c.outlineStyle,ow:c.outlineWidth,off:c.outlineOffset,
        color:c.outlineColor,border:c.borderTopWidth,bcolor:c.borderTopColor,
        shadow:c.boxShadow,fg:c.color,bg:c.backgroundColor,
        focus:e.matches(':focus-visible'),active:e===document.activeElement}}""")

def capture(surface, theme, width, page, target):
    if OUT:
        box=target.bounding_box()
        canvas=page.viewport_size
        left=max(0,box["x"]-6);top=max(0,box["y"]-6)
        right=min(canvas["width"],box["x"]+box["width"]+6)
        bottom=min(canvas["height"],box["y"]+box["height"]+6)
        if right>left and bottom>top:
            page.screenshot(path=str(Path(OUT)/f"{surface}-{theme}-{width}.png"),clip={"x":left,"y":top,"width":right-left,"height":bottom-top},caret="hide")

def test_editor(page, theme, width, name, target, wrapper=None, check=True):
    expect(target).to_be_visible()
    target.click()
    expect(target).to_be_focused()
    capture(name,theme,width,page,wrapper or target)
    result={"field":style(target)}
    if wrapper:
        result["wrapper"]=style(wrapper)
    print(name,theme,width,json.dumps(result),flush=True)
    if AUDIT or not check:
        return
    focused=result["wrapper"] if wrapper else result["field"]
    assert focused["outline"]=="solid" and focused["ow"]=="2px" and focused["off"]=="-2px",result
    if wrapper:
        assert result["field"]["outline"]=="none",result

def exercise_workspace(page,width,height,touch):
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    page.evaluate("window.prefsReady")
    def rail():
        if touch and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
            page.locator("#sidebar-toggle").click()
    # Real two themes, not an injected CSS overlay; set normal theme through UI.
    for theme in ("light","dark"):
        page.evaluate("""t=>{document.querySelector('[data-theme-choice="'+t+'"]').click()}""",theme)
        expect(page.locator("html")).to_have_attribute("data-theme",theme)
        rail();page.locator("#new-chat-btn").click()
        box=page.locator(".composer-stack");editor=page.locator("#message")
        test_editor(page,theme,width,"workspace-composer",editor,box)
        # Keyboard-only focus on an actual ordinary icon.
        ctl=page.locator("#attach");ctl.click();page.keyboard.press("Escape")
        expect(ctl).to_be_focused()
        ctl_style=style(ctl)
        print("workspace keyboard attachment",theme,width,json.dumps(ctl_style),flush=True)
        if not AUDIT:
            assert ctl_style["outline"]=="solid" and ctl_style["ow"]=="2px" and ctl_style["off"]=="-2px",ctl_style
        rail();page.locator("#dot-mode-btn").click();expect(editor).to_be_visible()
        test_editor(page,theme,width,"tod-composer",editor,box)
        rail();page.locator("#sidebar-space-btn").click()
        field=page.locator("#space-view .ws-search-field input")
        test_editor(page,theme,width,"space-search",field,page.locator("#space-view .ws-search-field"))
        page.get_by_role("button",name="Back to chat").click()
        rail();page.locator("#sidebar-plugins-btn").click()
        test_editor(page,theme,width,"workspace-plugins",page.locator("#plugins-search"))
        # Settings retains its own application-specific styles; record only.
        if touch:page.locator("#plugins-view-back").click()
        rail();page.locator("#account-menu-trigger").click()
        page.locator("#account-settings").click()
        expect(page.locator("#full-settings-view")).to_be_visible()
        search=page.locator("#settings-search")
        test_editor(page,theme,width,"workspace-settings",search,check=False)
        page.locator("#full-settings-back").click()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

def exercise_sky(page,width,height,touch):
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled && typeof window.openSkydive==='function'")
    from tests.sidebar_entry import sidebar_action
    for theme in ("light","dark"):
        page.evaluate("""t=>document.querySelector('[data-theme-choice="'+t+'"]').click()""",theme)
        expect(page.locator("html")).to_have_attribute("data-theme",theme)
        sidebar_action(page,"#sky-open")
        sky=page.locator("#skydive")
        expect(sky).to_have_class("mini")
        field=sky.get_by_role("textbox",name="Control computer",exact=True)
        frame=sky.locator("form")
        test_editor(page,theme,width,"sky-dive-field",field,frame)
        page.keyboard.press("Tab")
        mic=sky.locator("#sky-mic")
        expect(mic).to_be_focused()
        actual={"field":style(mic),"wrapper":style(frame)}
        print("sky-dive-keyboard-action",theme,width,json.dumps(actual),flush=True)
        capture("sky-dive-keyboard-action",theme,width,page,frame)
        if not AUDIT:
            assert actual["field"]["outline"]=="solid" and actual["field"]["ow"]=="2px" and actual["field"]["off"]=="-2px",actual
            assert actual["wrapper"]["outline"]=="none",actual
        sky.get_by_role("button",name="Stop and hide composer",exact=True).click()
        expect(sky).to_be_hidden()

def run_guest():
    guest=GuestStatic(ROOT/"public-preview-dist")
    guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height in [(1363,936),(390,844)]:
            for theme in ("light","dark"):
                c=b.new_context(viewport={"width":width,"height":height},has_touch=width<600,is_mobile=width<600,
                   color_scheme=theme,service_workers="block",reduced_motion="reduce")
                # This is the existing app preference used by normal theme controls.
                c.add_init_script(f"localStorage.setItem('oxygen-preview-theme','{theme}')")
                denied=[]
                def route(r):
                    u=urlsplit(r.request.url)
                    if u.netloc=="oxygen.example" and u.path.startswith("/chattpg/") and r.request.method=="GET":
                        key=u.path[len("/chattpg/"):] or "index.html"
                        if key in guest.assets:
                            mime,body=guest.assets[key]
                            return r.fulfill(content_type=mime,body=body)
                    if u.netloc=="oxygen.example" and u.path=="/auth/firebase/config" and r.request.method=="GET":
                        return r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True})
                    denied.append(u.path);r.abort()
                c.route("**/*",route);p=c.new_page();p.set_default_timeout(12000)
                p.goto(APP+"#?panel=settings")
                p.locator("#guest-theme").select_option(theme);expect(p.locator("html")).to_have_attribute("data-theme",theme)
                mode=p.locator("#guest-theme");mode.focus();p.keyboard.press("Shift+Tab");p.keyboard.press("Tab")
                expect(mode).to_be_focused()
                print("guest-settings",theme,width,json.dumps(style(mode)),flush=True)
                if not AUDIT:
                    cs=style(mode)
                    assert cs["outline"]=="solid" and cs["ow"]=="2px" and cs["off"]=="-2px",cs
                p.goto(APP)
                test_editor(p,theme,width,"guest-composer",p.locator("#prompt"),p.locator("#composer"))
                trigger=p.locator("#demo-account-actions a:visible").first
                trigger.click()
                field=p.locator("#guest-auth-email")
                test_editor(p,theme,width,"guest-address",field)
                p.keyboard.press("Escape")
                p.goto(APP+"#?panel=plugins&category=all")
                input=p.locator("#guest-plugin-search")
                test_editor(p,theme,width,"guest-plugins",input,input.locator(".."))
                assert not denied,denied
                c.close()
        b.close()

if __name__=="__main__":
    mode=os.getenv("FOCUS_SURFACE","all")
    if mode in ("all","guest"):run_guest()
    if mode in ("all","workspace"):
        entry.exercise=exercise_workspace
        entry.run(((1363,936,False),(390,844,True)))
    if mode=="sky":
        entry.exercise=exercise_sky
        entry.run(((1363,936,False),(390,844,True)))
