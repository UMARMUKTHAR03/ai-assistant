"""Observed workspace Settings geometry without account or provider mutations."""
from tests.browser_sidebar_navigation import sidebar_target
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(page, width, height, touch):
    page.set_default_timeout(15000)
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    page.evaluate("window.prefsReady")
    before = page.evaluate("JSON.stringify(window.prefs)")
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
    category("voice", "Voice")
    expect(content).to_contain_text("Live transcription")
    category("help", "Help")
    # Preserve capability honesty and search as the scrollable rail changes.
    search = page.get_by_role("searchbox",name="Search settings")
    search.fill("parental controls")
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
