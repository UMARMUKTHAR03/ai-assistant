"""Signed-in visual/navigation reference fixture. No real accounts, mic or network providers."""
import io, os, re
from pathlib import Path
from PIL import Image
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry

def exercise(p,w,h,touch):
    p.set_default_timeout(20000)
    p.wait_for_function("()=>window.account && !input.disabled && profile?.name")
    p.evaluate("window.prefsReady")
    out=Path(os.environ["OXYGEN_SHELL_REFERENCE_SHOTS"]) if os.getenv("OXYGEN_SHELL_REFERENCE_SHOTS") else None
    l=p.locator
    def nav():
        if touch and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
            l("#sidebar-toggle").click()
    def snap(label):
        if out:p.screenshot(path=str(out/f"{w}-{label}.png"),animations="disabled",caret="hide")
    nav(); l("#dot-mode-btn").click()
    for theme in ("black","light","dark","system"):
        p.evaluate("(value)=>savePreferences({theme:value})",theme)
        expect(l("html")).to_have_attribute("data-theme",theme)
        avatar=l("#profile-identity .cloud-avatar")
        expect(avatar).to_be_visible()
        expect(avatar.locator("use")).to_have_attribute("href","#icon-cloud")
        image=Image.open(io.BytesIO(avatar.screenshot(animations="disabled"))).convert("RGB")
        # Interior cheek/lower-body samples, clear of anti-aliased edges and eyes.
        swatches=[image.getpixel((int(image.width*x),int(image.height*y))) for x,y in
                  ((.25,.48),(.5,.64),(.65,.72),(.75,.51))]
        print(f"{w} {theme} avatar paint {swatches}",flush=True)
        if theme=="black":snap("tod-black")
        assert all(min(rgb)>=175 and max(rgb)-min(rgb)<=32 for rgb in swatches),(w,theme,swatches)
    p.evaluate("savePreferences({theme:'black'})")
    nav()
    opener=l(".sidebar-brand"); menu=l(".app-modes")
    opener.click();expect(menu).to_be_visible()
    rows=menu.get_by_role("button")
    assert rows.count()==2
    expect(opener).to_have_attribute("aria-expanded","true")
    expect(rows.first).to_have_attribute("aria-current","page")
    expect(rows.first.locator(".workspace-check")).to_be_visible()
    expect(rows.last.locator(".workspace-check")).to_be_hidden()
    # A visible DOM box can still be clipped by the rail. Hit-test the check
    # in the actual viewport; never accept a check hidden behind the chat.
    check=rows.first.locator(".workspace-check")
    assert check.evaluate("e=>{const r=e.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return e.contains(hit)}")
    snap("workspace-switcher")
    rows.last.focus();p.keyboard.press("Escape")
    expect(menu).to_be_hidden();expect(opener).to_be_focused()
    if touch:expect(l("body")).to_have_class(re.compile("mobile-sidebar-open"))
    opener.press("ArrowDown");expect(rows.first).to_be_focused()
    p.keyboard.press("End");expect(rows.last).to_be_focused()
    p.keyboard.press("Enter");expect(l("#coding-view")).to_be_visible()
    if touch:
        # On a narrow screen Coding owns the whole viewport; return using
        # its own native Back to chat, not an invisible desktop sidebar.
        back=l("#coding-view").get_by_role("button",name="Back to chat")
        expect(back).to_be_visible();back.click()
        nav();opener.click();expect(rows.first).to_have_attribute("aria-current","page")
        rows.first.click()
    else:
        opener.click()
        expect(rows.last).to_have_attribute("aria-current","page")
        expect(rows.last.locator(".workspace-check")).to_be_visible()
        expect(rows.first.locator(".workspace-check")).to_be_hidden()
        rows.first.click()
    expect(l("#coding-view")).to_be_hidden()
    expect(l("#message")).to_be_visible()
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(f"PASS {w}x{h}: neutral original avatar across four themes; two working switcher destinations, actual selection, drawer/Escape and keyboard focus",flush=True)

if __name__=="__main__":
    entry.exercise=exercise
    entry.run(((1363,936,False),(390,844,True),(320,568,True)))
