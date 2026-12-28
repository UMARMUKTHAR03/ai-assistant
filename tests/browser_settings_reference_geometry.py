"""Observed workspace Settings geometry without account or provider mutations."""
import os
from pathlib import Path
from tests.browser_sidebar_navigation import sidebar_target
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(page, width, height, touch):
    page.set_default_timeout(15000)
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    page.evaluate("window.prefsReady")
    before = page.evaluate("JSON.stringify(window.prefs)")
    out=Path(os.environ["CHATTPG_GRANULAR_SETTINGS_EVIDENCE"]) if os.getenv("CHATTPG_GRANULAR_SETTINGS_EVIDENCE") else None
    if out:out.mkdir(parents=True,exist_ok=True)
    if touch and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
        page.locator("#sidebar-toggle").click()
    sidebar_target(page,"#account-settings").click()
    content = page.locator("#full-settings-content")
    picker = page.locator("#settings-category-picker")
    expect(content.get_by_role("heading", name="General", exact=True)).to_be_visible()

    def category(cat, label):
        if picker.is_visible() and picker.get_attribute("aria-expanded") != "true":
            picker.click()
        row = page.locator(f'[data-settings-cat="{cat}"]')
        expect(row).to_be_visible()
        if touch:
            assert row.bounding_box()["height"] >= 44
        row.click()
        expect(content.get_by_role("heading", name=label, exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert content.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        return row

    def capture(name):
        if out: page.screenshot(path=str(out/f"{width}-{name}.png"),animations="disabled",caret="hide")
    def details(label,notice):
        btn=content.get_by_role("button",name=label,exact=True)
        btn.click()
        dlg=page.get_by_role("dialog",name=label,exact=True)
        expect(dlg).to_contain_text(notice)
        expect(dlg.locator("input,textarea,form")).to_have_count(0)
        dlg.get_by_role("button",name="Close",exact=True).click()
        expect(dlg).to_have_count(0)
    expect(content.get_by_role("switch",name="Automatic Higher Intelligence")).to_be_visible()
    details("Persistent mode","Ordinary saved chats")
    capture("general")
    account = category("account", "Account")
    if not touch:
        def metrics(locator):
            return locator.evaluate("""e=>{const r=e.getBoundingClientRect(),c=getComputedStyle(e);
              return {x:r.x,y:r.y,w:r.width,h:r.height,font:c.fontSize,line:c.lineHeight,weight:c.fontWeight}}""")
        row = metrics(account)
        heading = metrics(content.get_by_role("heading",name="Account",exact=True))
        print("SETTINGS GEOMETRY", row, heading, flush=True)
        for actual, expected in ((row["x"],6),(row["w"],238),(row["h"],35),
                                 (heading["x"],423),(heading["y"],20),
                                 (heading["w"],768),(heading["h"],28.8)):
            assert abs(actual-expected)<=1, (row,heading,actual,expected)
        assert (row["font"],row["line"],row["weight"]) == ("14px","20px","400")
        assert (heading["font"],heading["line"],heading["weight"]) == ("24px","28.8px","400")
    category("appearance", "Appearance")
    expect(content).to_contain_text("Pure black")
    expect(content.get_by_role("group",name="Color mode")).to_be_visible()
    expect(content.get_by_role("button",name="Import",exact=True)).to_be_visible()
    expect(content.get_by_role("button",name="Copy",exact=True)).to_be_visible()
    capture("appearance")
    category("notifications","Notifications")
    for label in ("Coding","TOD","Group chats","Health","Library","Marketing","Personalized tips","Projects","Responses","Tasks","Usage"):
        expect(content.get_by_role("button",name=label,exact=True)).to_be_visible()
    details("Health","No separate health notification")
    capture("notifications")
    category("voice", "Voice")
    expect(content.get_by_role("switch",name="Enable Dictation")).to_be_visible()
    expect(content.get_by_role("switch",name="Always show live transcription")).to_be_visible()
    details("Dictate in ChatTPG shortcut","System-wide native dictation shortcuts")
    expect(content.get_by_role("button",name="Recent recordings")).to_be_visible()
    details("Voice dictionary","not supported")
    expect(content.get_by_role("button",name="Read Aloud Model")).to_be_visible()
    capture("voice")
    category("personalization","Personalization")
    expect(content.get_by_role("switch",name="Reference saved memories")).to_be_visible()
    capture("personalization")
    category("privacy","Data controls")
    for label,notice in [("Shared links","private links"),("Improve model for everyone","no model-training opt-in"),("Include audio recordings","no audio-training consent"),("Location","never requests location"),("Reset Work","No general Work reset"),("App access to contact information","No connected address book"),("Archive all chats","Bulk archive is not available"),("Delete all chats","Bulk chat deletion is not available"),("Cookie preferences","does not provide a separate"),("GPC","does not change browser privacy signals"),("Marketing privacy","No separate marketing")]:
        details(label,notice)
    expect(content.get_by_role("button",name="Export conversations")).to_be_visible()
    content.get_by_role("button",name="Archived chats",exact=True).click()
    expect(content.get_by_role("heading",name="Archived chats",exact=True)).to_be_visible()
    expect(content).to_contain_text("No archived chats.")
    category("privacy","Data controls");capture("data-controls")
    category("trusted","Trusted contact");expect(content).to_contain_text("no contact details are collected here")
    expect(content.locator("input")).to_have_count(0)
    capture("trusted-contact")
    category("help", "Help")
    # Preserve capability honesty and search as the scrollable rail changes.
    search = page.get_by_role("searchbox",name="Search settings")
    search.fill("parental controls")
    expect(page.locator('[data-settings-cat="parental"]')).to_be_visible()
    search.press("Enter")
    expect(content.get_by_role("heading",name="Parental controls",exact=True)).to_be_visible()
    expect(content).to_contain_text("Unavailable")
    expect(content.locator("input")).to_have_count(0)
    search.fill("nothing matches fixture xyz")
    expect(page.get_by_text("No matching settings.")).to_be_visible()
    search.press("Escape")
    expect(search).to_have_value("")
    page.locator("#full-settings-back").click()
    expect(page.locator("#full-settings-view")).to_be_hidden()
    assert page.evaluate("JSON.stringify(window.prefs)") == before
    print(f"PASS {width}x{height}: settings geometry, navigation, touch targets, no preference mutation",flush=True)


if __name__ == "__main__":
    entry.exercise = exercise
    entry.run(((1363,936,False),(390,844,True),(320,568,True)))
