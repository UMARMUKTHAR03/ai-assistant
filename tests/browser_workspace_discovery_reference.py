"""Signed-in discoverability and Settings routes, synthetic accounts/loopback only."""
import os
from pathlib import Path
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry
from tests.browser_sidebar_navigation import sidebar_target

OUT=Path(os.environ["CHATTPG_DISCOVERY_EVIDENCE"]) if os.getenv("CHATTPG_DISCOVERY_EVIDENCE") else None

def exercise(page,width,height,touch):
    page.set_default_timeout(20000)
    expect.set_options(timeout=20000)
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    events=[]
    page.on("request",lambda req:events.append((req.method,req.url)))
    errors=[]
    page.on("pageerror",lambda exc:errors.append(str(exc)))
    def rail():
        if touch and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
            page.locator("#sidebar-toggle").click()
    def snapshot(name):
        if OUT: page.screenshot(path=str(OUT/f"{width}-{name}.png"),animations="disabled",caret="hide")
    def bounds(selector):
        assert page.locator(selector).evaluate("e=>e.scrollWidth <= e.clientWidth+1")
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    rail();page.locator("#sidebar-plugins-btn").click()
    view=page.locator("#plugins-view")
    tools=view.locator(".directory-entry")
    expect(tools).to_have_count(10)
    expect(view.locator(".directory-reference-row")).to_have_count(0)
    discover=view.locator(".directory-discovery-section")
    expect(discover).to_be_visible()
    expect(discover.locator(".directory-discovery-group")).to_have_count(21)
    expect(discover.locator(".directory-discovery-entry")).to_have_count(126)
    assert not any(url.endswith("/plugin-reference/catalog.js") for _,url in events)
    expect(discover).to_contain_text("6,900 informational listings")
    snapshot("workspace-tools")
    popular=discover.locator('[data-discovery-category=featured]')
    expect(popular.locator(".directory-discovery-entry")).to_have_count(6)
    expect(discover.locator('[data-discovery-category=small-business]')).to_be_visible()
    discover.get_by_role("heading",name="Discover recorded plugins").scroll_into_view_if_needed()
    snapshot("discover")
    bounds("#plugins-view")
    # Real reviewed identity by ID; no action/link labelled Connect for an unsupported listing.
    health=popular.get_by_role("button",name="About recorded plugin Health",exact=True)
    health.click()
    dlg=page.get_by_role("dialog",name="Health",exact=True)
    expect(dlg).to_contain_text("Service unavailable")
    expect(dlg).to_contain_text("not a ChatTPG integration")
    expect(dlg.get_by_role("button",name="Connect",exact=True)).to_have_count(0)
    expect(dlg.locator('input[type=password]')).to_have_count(0)
    dlg.get_by_role("button",name="Close",exact=True).click()
    assert not any(url.endswith("/plugin-reference/catalog.js") for _,url in events)
    # A typed query remains local until the user chooses the recorded archive.
    view.get_by_role("searchbox",name="Search plugins").fill("Notion")
    expect(tools).to_have_count(0)
    expect(discover.get_by_role("button",name="About recorded plugin Notion").first).to_be_visible()
    discover.get_by_role("button",name="Search all recorded listings").click()
    expect(view.get_by_role("tab",name="Reference directory archive")).to_have_attribute("aria-selected","true")
    expect(view.get_by_role("searchbox",name="Search reference listings")).to_have_value("Notion")
    expect(view.locator(".directory-record-count")).to_have_text("6,900 recorded listings")
    expect(view.locator(".directory-reference-row").first).to_contain_text("Notion")
    view.get_by_role("button",name="Back to workspace tools").click()
    expect(tools).to_have_count(10)
    expect(view.get_by_role("searchbox",name="Search plugins")).to_have_value("")
    discover.get_by_role("button",name="Browse recorded category Small Business").click()
    expect(view.get_by_label("Directory category")).to_have_value("small-business")
    expect(view.get_by_role("status")).to_contain_text("of 17 recorded listings")
    expect(view.locator(".directory-reference-row")).to_have_count(17)
    expect(tools).to_have_count(0)
    assert len([url for _,url in events if url.endswith("/plugin-reference/catalog.js")])==1
    snapshot("archive-small-business")
    bounds("#plugins-view")
    # Use existing Account menu and check all observed Settings groups without
    # storing preferences, entering credentials, or pretending unavailable apps.
    if touch: page.locator("#plugins-view-back").click()
    else: page.locator("#new-chat-btn").click()
    rail();sidebar_target(page,"#account-settings").click()
    nav=page.locator("#full-settings-view .settings-nav")
    content=page.locator("#full-settings-content")
    picker=page.locator("#settings-category-picker")
    expect(content.get_by_role("heading",name="General",exact=True)).to_be_visible()
    expected_groups={
      "Account":["Security and login","Account","Parental controls","Safety & wellbeing","Trusted contact","Usage","Billing"],
      "App":["General","Model & API","Appearance","Notifications","Voice","Personalization","Pets","Keyboard"],
      "Data & Privacy":["Archived chats","File storage","Data controls"],
      "Integrations":["Plugins","Passwords","Browser","Cloud computer"],
      "Coding":["Connections","Cloud coding","Code Review","Environments"],
    }
    for group,labels in expected_groups.items():
        rows=nav.locator("[data-settings-group="+repr(group)+"]")
        assert rows.evaluate_all("rows=>rows.map(r=>r.dataset.settingsLabel)")==labels
    def show_category(id_,heading):
        if picker.is_visible() and picker.get_attribute("aria-expanded")!="true":picker.click()
        b=nav.locator(f'[data-settings-cat="{id_}"]')
        expect(b).to_be_visible()
        b.click()
        expect(content.get_by_role("heading",name=heading,exact=True)).to_be_visible()
        assert content.locator('input[type=password]').count()==0
        bounds("#full-settings-content")
    if picker.is_visible():picker.click()
    snapshot("settings-navigation")
    sample=nav.locator('[data-settings-cat="parental"]')
    if not touch:
        data=sample.evaluate("""e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e); return {x:r.x,w:r.width,h:r.height,font:s.fontSize,weight:s.fontWeight}}""")
        print("SETTINGS NEW CATEGORY GEOMETRY",data,flush=True)
        assert abs(data["h"]-35)<=1 and data["font"]=="14px" and data["weight"]=="400"
    else:
        assert sample.bounding_box()["height"]>=44
    nav.locator('[data-settings-cat="codereview"]').scroll_into_view_if_needed()
    snapshot("settings-navigation-bottom")
    for cat,title,description in [
        ("parental","Parental controls","No family account access"),
        ("wellbeing","Safety & wellbeing","monitoring or wellbeing service"),
        ("trusted","Trusted contact","no contact details are collected"),
        ("billing","Billing","No paid upgrade"),
        ("pets","Pets","separate pet service"),
        ("passwords","Passwords","does not collect or fill passwords"),
        ("cloudcomputer","Cloud computer","does not provision or connect a remote desktop"),
        ("cloudcoding","Cloud coding","external cloud coding workbench"),
        ("codereview","Code Review","no hosted repository code-review service"),
    ]:
        show_category(cat,title)
        expect(content).to_contain_text("Unavailable")
        expect(content).to_contain_text(description)
        expect(content.locator('input')).to_have_count(0)
        if cat in ("parental","cloudcomputer","passwords"):snapshot("settings-"+cat)
    show_category("connections","Connections")
    expect(content).to_contain_text("does not connect a repository")
    # prefRow gives the actual control its row's accessible name.
    content.get_by_role("button",name="Repository connectors",exact=True).click()
    expect(view).to_be_visible()
    expect(tools).to_have_count(10)
    assert not [url for method,url in events if "/provider-auth/" in url and method!="GET"]
    assert not errors,errors
    print(f"PASS {width}x{height}: 10 implemented paths, 21 informational categories/126 previews, one explicit lazy archive request, query and category handoff, truthful detail, Settings observed navigation + read-only unsupported statuses, existing routes, no provider mutation",flush=True)

if __name__=="__main__":
    if OUT:OUT.mkdir(parents=True,exist_ok=True)
    entry.exercise=exercise
    entry.run(((1600,900,False),(390,844,True)))
