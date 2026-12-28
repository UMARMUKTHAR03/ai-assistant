"""Real signed-in local UI: character choices and single four-mode theme control."""
from pathlib import Path
import os
import json
from tests.browser_sidebar_navigation import sidebar_target
from playwright.sync_api import expect
from backend.assistant_state import AVATARS
from tests.test_avatar import sample_png
from tests import browser_workspace_entry as entry

OUT=Path(os.environ["OXYGEN_CHARACTER_SCREENSHOTS"]) if os.getenv("OXYGEN_CHARACTER_SCREENSHOTS") else None

def exercise(page,w,h,touch):
    page.set_default_timeout(60000)
    expect.set_options(timeout=60000)
    errors=[]
    page.on("pageerror",lambda exc:errors.append(str(exc)))
    page.wait_for_function("()=>window.account && !input.disabled && profile?.name",timeout=60000)
    l=page.locator
    def nav(selector):
        if touch:
            if not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):l("#sidebar-toggle").click()
        sidebar_target(page,selector).click()
    nav("#dot-mode-btn")
    page.wait_for_function("()=>activeThreadId==='dot' && !input.disabled")
    def character():
        if not l("#profile-tab-button-customize").is_visible():
            l("#profile-open").click()
        l("#profile-tab-button-customize").click()
        l("#profile-tab-customize").get_by_role("button",name="Character",exact=True).click()
        dlg=page.get_by_role("dialog",name="Character",exact=True)
        expect(dlg).to_be_visible()
        expect(dlg.get_by_role("heading",name="Character",exact=True)).to_be_visible()
        return dlg
    dlg=character()
    choices=dlg.locator("[data-avatar]:not([data-avatar=custom])")
    assert set(choices.evaluate_all("es=>es.map(e=>e.dataset.avatar)"))==AVATARS
    for opt in choices.all():
        expect(opt.locator(".avatar-choice-label")).to_have_text(opt.get_attribute("aria-label"))
        rect=opt.bounding_box()
        assert rect and rect["width"]>=44 and rect["height"]>=44,rect
    expect(dlg.get_by_role("group",name="Built-in characters")).to_be_visible()
    expect(dlg.get_by_role("group",name="Pixel characters")).to_be_visible()
    expect(dlg.get_by_role("group",name="Your image")).to_be_visible()
    expect(dlg.locator("#avatar-selected-label")).to_have_text("Cloud")
    assert dlg.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    if OUT:page.screenshot(path=str(OUT/f"{w}-character.png"))
    moon=dlg.get_by_role("button",name="Moon",exact=True)
    moon.click()
    expect(moon).to_have_attribute("aria-pressed","true")
    expect(dlg.locator("#avatar-selected-label")).to_have_text("Moon")
    expect(dlg.locator("#avatar-preview-icon")).to_have_attribute("href","#icon-moon")
    dlg.get_by_role("button",name="Save",exact=True).click()
    expect(dlg).to_be_hidden()
    page.wait_for_function("()=>profile.avatar==='moon'")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_function("()=>window.account && !input.disabled && profile?.avatar==='moon' && activeThreadId==='dot'",timeout=60000)
    dlg=character()
    expect(dlg.get_by_role("button",name="Moon",exact=True)).to_have_attribute("aria-pressed","true")
    expect(dlg.locator("#avatar-selected-label")).to_have_text("Moon")
    dlg.get_by_role("button",name="Star",exact=True).click()
    expect(dlg.locator("#avatar-selected-label")).to_have_text("Star")
    dlg.get_by_role("button",name="Cancel",exact=True).click()
    assert page.evaluate("profile.avatar")== "moon"
    dlg=character()
    # A user-provided image is a distinct choice, never a built-in or provider asset.
    dlg.locator("#avatar-file").set_input_files({"name":"fixture.png","mimeType":"image/png","buffer":sample_png()})
    expect(dlg.get_by_role("button",name="Uploaded photo",exact=True)).to_have_attribute("aria-pressed","true")
    expect(dlg.locator("#avatar-selected-label")).to_have_text("Uploaded photo")
    dlg.get_by_role("button",name="Cancel",exact=True).click()
    assert page.evaluate("profile.avatar")== "moon"
    # Enter settings through the actual workspace route, not arbitrary injected controls.
    nav("#account-settings")
    picker=l("#settings-category-picker")
    if picker.is_visible():picker.click()
    l('[data-settings-cat=appearance]').click()
    content=l("#full-settings-content")
    modes=content.get_by_role("group",name="Color mode",exact=True)
    expect(modes.get_by_role("button")).to_have_count(4)
    expect(content.locator("select[data-browser-theme]")).to_have_count(0)
    expect(content.get_by_role("combobox",name="High contrast mode")).to_be_visible()
    for mode,label in [("black","Pure black"),("system","System"),("dark","Dark"),("light","Light")]:
        choice=modes.get_by_role("button",name=label,exact=True)
        expect(choice).to_have_text(label)
        rect=choice.bounding_box()
        assert rect and rect["width"]>=44 and rect["height"]>=44,rect
        choice.focus()
        choice.press("Enter")
        page.wait_for_function("(mode)=>window.prefs.theme===mode && document.documentElement.dataset.theme===mode",arg=mode,timeout=60000)
        page.evaluate("async()=>{await prefQueue;}")
        expect(modes.locator("[aria-pressed=true]")).to_have_count(1)
        expect(choice).to_have_attribute("aria-pressed","true")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        assert content.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        if mode in ("black","system"):
            root_color="rgb(0, 0, 0)" if mode=="black" else "rgb(247, 248, 250)"
            chat_color="rgb(0, 0, 0)" if mode=="black" else "rgb(255, 255, 255)"
            assert page.evaluate("getComputedStyle(document.documentElement).backgroundColor")==root_color
            expect(l(".chat")).to_have_css("background-color",chat_color)
        if OUT and mode=="black":page.screenshot(path=str(OUT/f"{w}-theme-black.png"))
    # Copy only appearance keys and verify that pasted arbitrary settings
    # cannot change account data. Review is read-only; Apply is explicit.
    content.get_by_role("button",name="Copy",exact=True).click()
    dialog=page.get_by_role("dialog",name="Copy theme",exact=True)
    data=json.loads(dialog.get_by_role("textbox",name="Appearance preset").input_value())
    assert set(data)=={"version","theme","contrast","accent","background","foreground","typeface","motion","messageSize","codeSize"}
    page.evaluate("Object.defineProperty(navigator, 'clipboard', {configurable:true,value:{writeText:async value=>{window.fixtureCopiedPreset=value;}}})")
    dialog.get_by_role("button",name="Copy preset",exact=True).click()
    expect(dialog).to_contain_text("Copied.")
    assert json.loads(page.evaluate("window.fixtureCopiedPreset"))==data
    dialog.get_by_role("button",name="Close",exact=True).click()
    content.get_by_role("button",name="Import",exact=True).click()
    dialog=page.get_by_role("dialog",name="Import theme",exact=True)
    area=dialog.get_by_role("textbox",name="Appearance preset")
    apply=dialog.get_by_role("button",name="Apply reviewed theme",exact=True)
    review=dialog.get_by_role("button",name="Review preset",exact=True)
    before=page.evaluate("JSON.stringify(window.prefs)")
    area.fill(json.dumps({**data,"api_key":"synthetic-should-not-save"}));review.click()
    expect(apply).to_be_disabled();expect(dialog).to_contain_text("Invalid appearance preset")
    assert page.evaluate("JSON.stringify(window.prefs)")==before
    new={**data,"theme":"black","accent":"Green"}
    area.fill(json.dumps(new));review.click();expect(apply).to_be_enabled()
    assert page.evaluate("JSON.stringify(window.prefs)")==before
    area.fill(json.dumps({**new,"background":"url(https://example.test/)"}));review.click()
    expect(apply).to_be_disabled()
    area.fill(json.dumps(new));review.click()
    expect(apply).to_be_enabled()
    if OUT:page.screenshot(path=str(OUT/f"{w}-theme-reviewed-import.png"))
    # A dismissed review changes nothing.
    dialog.get_by_role("button",name="Close",exact=True).click()
    assert page.evaluate("JSON.stringify(window.prefs)")==before
    content.get_by_role("button",name="Import",exact=True).click()
    dialog=page.get_by_role("dialog",name="Import theme",exact=True)
    dialog.get_by_role("textbox",name="Appearance preset").fill(json.dumps(new))
    dialog.get_by_role("button",name="Review preset",exact=True).click()
    def reject(route):
        if route.request.method=="POST":
            return route.fulfill(status=400,content_type="application/json",body='{"error":"Synthetic rejection"}')
        return route.continue_()
    page.route("**/api/settings",reject)
    dialog.get_by_role("button",name="Apply reviewed theme",exact=True).click()
    expect(dialog).to_contain_text("Synthetic rejection")
    assert page.evaluate("JSON.stringify(window.prefs)")==before
    assert page.evaluate("document.documentElement.dataset.theme")=="light"
    page.unroute("**/api/settings",reject)
    dialog.get_by_role("button",name="Review preset",exact=True).click()
    dialog.get_by_role("button",name="Apply reviewed theme",exact=True).click()
    expect(dialog).to_have_count(0)
    expect(modes.get_by_role("button",name="Pure black")).to_have_attribute("aria-pressed","true")
    page.evaluate("async()=>{await prefQueue;}")
    assert page.evaluate("window.prefs.accent")=="Green"
    page.reload();page.wait_for_function("()=>window.account&&window.prefs?.accent==='Green'&&document.documentElement.dataset.theme==='black'")
    nav("#account-settings");picker=l("#settings-category-picker")
    if picker.is_visible() and picker.get_attribute("aria-expanded")!="true":picker.click()
    l('[data-settings-cat=appearance]').click()
    expect(content.get_by_role("group",name="Color mode").get_by_role("button",name="Pure black")).to_have_attribute("aria-pressed","true")
    expect(content.get_by_role("combobox",name="Accent")).to_have_value("Green")
    if OUT:page.screenshot(path=str(OUT/f"{w}-theme-imported-black.png"))
    # Simulate a previously persisted malformed visual value (the current
    # backend allows older arbitrary strings). The export must fail closed,
    # not expose a private-looking marker, URL, or parser input to copy.
    poison="https://example.test/private-synthetic-marker"
    page.evaluate("value=>prefPost('/api/settings',{ui_prefs_patch:{background:value}})",poison)
    page.reload();page.wait_for_function("value=>window.account&&window.prefs?.background===value",arg=poison)
    nav("#account-settings");picker=l("#settings-category-picker")
    if picker.is_visible() and picker.get_attribute("aria-expanded")!="true":picker.click()
    l('[data-settings-cat=appearance]').click()
    content.get_by_role("button",name="Copy",exact=True).click()
    dialog=page.get_by_role("dialog",name="Copy theme",exact=True)
    expect(dialog).to_contain_text("Could not copy this appearance preset")
    expect(dialog).not_to_contain_text("private-synthetic-marker")
    expect(dialog.locator("textarea")).to_have_count(0)
    expect(dialog.get_by_role("button",name="Copy preset",exact=True)).to_have_count(0)
    dialog.get_by_role("button",name="Close",exact=True).click()
    assert not errors,errors
    print(f"PASS {w}x{h}: all 24 bundled avatars, 7 restored options, save/reload/cancel/upload, four accessible theme choices and System light/Black",flush=True)

if __name__=="__main__":
    if OUT:OUT.mkdir(parents=True,exist_ok=True)
    entry.exercise=exercise
    entry.run(((1363,936,False),(390,844,True),(320,568,True)))
