"""Dot profile hierarchy on real local app, synthetic accounts only; no provider calls."""
from pathlib import Path
import os
from tests.sidebar_entry import sidebar_action, search_action, sidebar_more
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry

OUTPUT = Path(os.getenv("OXYGEN_DOT_PROFILE_SCREENSHOTS", "/tmp/oxygen-task7-screenshots"))
OUTPUT.mkdir(parents=True,exist_ok=True)

def exercise(page,w,h,touch):
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled && typeof profile==='object' && profile?.name")
    errors=[]
    page.on("pageerror",lambda exc: errors.append(str(exc)))
    loc=page.locator
    snap=lambda name: page.screenshot(path=OUTPUT/f"{w}-{name}.png")
    if touch:sidebar_action(page,"#dot-mode-btn")
    else:loc("#dot-mode-btn").click()
    expect(loc("#dot-intro")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    snap("dot")
    menu=loc("#assistant-menu")
    summary=menu.locator("summary")
    if not touch and w==1363:
        box=loc("#dot-mode-btn").bounding_box();glyph=loc("#dot-mode-btn .sidebar-dot-icon").bounding_box()
        assert abs(box["width"]-238)<=1 and abs(box["height"]-35)<=1,box
        assert abs(glyph["width"]-20)<=1 and abs(glyph["height"]-20)<=1,glyph
        assert abs(glyph["x"]-box["x"]-10)<=1 and abs(glyph["y"]-box["y"]-8)<=1
        header=[item.bounding_box() for item in [summary,loc("#call-open"),loc("#profile-open")]]
        for r in header:assert abs(r["width"]-36)<=1 and abs(r["height"]-36)<=1,r
        for a,b in zip(header,header[1:]):assert abs(b["x"]-a["x"]-a["width"]-8)<=1,(a,b)
    summary.click()
    expect(menu.locator("#assistant-computer")).to_be_visible()
    expect(menu.locator("#pause-action")).to_be_visible()
    advanced=menu.get_by_role("button",name="Advanced",exact=True)
    expect(menu.get_by_role("button",name="Customize",exact=True)).to_have_count(0)
    expect(menu.locator(".theme-options > button:visible")).to_have_count(3)
    menu_box=menu.locator(".theme-options").bounding_box()
    assert menu_box and 220<=menu_box["width"]<=242,menu_box
    if not touch and w==1363:
        assert abs(menu_box["width"]-240)<=1 and abs(menu_box["height"]-128)<=1,menu_box
        for r in menu.locator(".theme-options > button:visible").all():
            box=r.bounding_box();assert abs(box["width"]-220)<=1 and abs(box["height"]-36)<=1,box
    expect(advanced).to_have_attribute("aria-expanded","false")
    expect(menu.get_by_role("button",name="Delete assistant data")).not_to_be_visible()
    snap("menu")
    if touch:
        advanced.tap()
    else:
        # No click required on fine-pointer desktop; moving into the
        # separate side panel must keep its actions available.
        advanced.hover()
        expect(advanced).to_have_attribute("aria-expanded","true")
        menu.get_by_role("button",name="Reboot assistant").hover()
        expect(advanced).to_have_attribute("aria-expanded","true")
    sub=menu.locator("#assistant-menu-advanced").bounding_box()
    assert sub and sub["x"]>=0 and sub["x"]+sub["width"]<=w+.5,sub
    if touch: assert sub["y"]>menu_box["y"]
    else: assert sub["x"]+sub["width"]<=menu_box["x"]+.5 or sub["x"]>=menu_box["x"]+menu_box["width"]-.5,(sub,menu_box)
    expect(menu.get_by_role("button",name="Reboot assistant")).to_be_visible()
    expect(menu.get_by_role("button",name="Delete assistant data")).to_be_visible()
    snap("advanced")
    page.keyboard.press("Escape")
    expect(advanced).to_be_focused()
    expect(menu.get_by_role("button",name="Delete assistant data")).not_to_be_visible()
    page.keyboard.press("Escape")
    expect(summary).to_be_focused()
    expect(menu.locator(".theme-options")).not_to_be_visible()
    summary.click()
    advanced.click()
    menu.get_by_role("button",name="Delete assistant data").click()
    dlg=page.get_by_role("dialog",name="Delete saved assistant data")
    expect(dlg).to_be_visible()
    expect(dlg.locator("#assistant-edit")).to_be_focused()
    expect(dlg.locator("#assistant-edit")).to_have_value("")
    snap("delete-confirm")
    dlg.locator("#assistant-dialog-close").click()
    expect(dlg).not_to_be_visible()
    summary.click();advanced.click();menu.get_by_role("button",name="Reboot assistant").click()
    dlg=page.get_by_role("dialog",name="Reboot assistant session")
    expect(dlg).to_be_visible()
    expect(dlg).to_contain_text("Saved chat, your typed draft, and preferences stay.")
    dlg.locator("#assistant-dialog-close").click()
    expect(dlg).not_to_be_visible()
    loc("#profile-identity").click()
    tabs=loc(".profile-tabs")
    expect(tabs).to_be_visible()
    activity=tabs.get_by_role("tab",name="Activity")
    files=tabs.get_by_role("tab",name="Files")
    custom=tabs.get_by_role("tab",name="Customize")
    expect(loc("#profile-tab-activity")).to_be_visible()
    snap("activity")
    activity.focus();page.keyboard.press("ArrowRight")
    expect(files).to_be_focused()
    expect(loc("#profile-tab-files")).to_be_visible()
    expect(loc("#profile-files-empty")).to_have_text("No files yet")
    snap("files")
    page.keyboard.press("End")
    expect(custom).to_be_focused()
    expect(custom).to_have_attribute("aria-selected","true")
    # Connections are a truthful read-only overview, not a second
    # provider sign-in. Real connector setup remains in the Plugins directory.
    options=loc("#profile-tab-customize .profile-option-group")
    expect(options).to_have_count(3)
    connections,identity,contact=options.first,options.nth(1),options.last
    expect(connections.locator("h3")).to_have_text("Connections")
    expect(connections.locator(".profile-option-row:visible .profile-option-label")).to_have_text(["Email","Calendar","Wallet","Passwords"])
    expect(connections.locator(".profile-option-row:visible .profile-option-value.sr-only")).to_have_text(["Unavailable"]*4)
    expect(connections.locator(".profile-option-row:visible .profile-option-value:not(.sr-only)")).to_have_count(0)
    def hidden_unavailable(row):
        hint=row.locator(".profile-option-value")
        expect(row).to_have_accessible_description("Unavailable")
        expect(hint).to_have_class("profile-option-value sr-only")
        expect(hint).to_have_css("clip-path","inset(50%)")
        assert row.evaluate("el=>getComputedStyle(el,'::after').gridColumnStart")=="4"
    requests=[]
    def watch_request(req):
        if req.method in ("POST","PUT","PATCH","DELETE") or "/provider-auth/" in req.url:
            requests.append((req.method,req.url))
    page.on("request",watch_request)
    for label,notice in [("Email","no authorized hosted connector"),("Calendar","no authorized hosted connector"),
                         ("Wallet","does not collect card numbers"),("Passwords","shared password vault is unavailable")]:
        row=connections.get_by_role("button",name=label,exact=True)
        hidden_unavailable(row)
        row.click()
        detail=page.get_by_role("dialog",name=label,exact=True)
        expect(detail).to_be_visible()
        expect(detail).to_contain_text(notice)
        expect(detail.locator("input,textarea,form")).to_have_count(0)
        expect(detail.get_by_role("button",name="Connect",exact=False)).to_have_count(0)
        if label=="Email":
            expect(detail).to_contain_text("Gmail")
            expect(detail).to_contain_text("Outlook Email")
        if label=="Calendar":
            expect(detail).to_contain_text("Google Calendar")
        if label=="Passwords":
            expect(detail.get_by_role("button",name="Open sign-in settings")).to_be_visible()
        page.keyboard.press("Escape")
        expect(detail).not_to_be_visible()
        expect(row).to_be_focused()
    more=connections.get_by_role("button",name="Show 5 more",exact=True)
    expect(more).to_have_attribute("aria-expanded","false")
    assert more.evaluate("el=>new DOMMatrix(getComputedStyle(el,'::after').transform).a")<0
    extra=connections.locator("#profile-connection-extras")
    expect(extra).not_to_be_visible()
    more.click()
    expect(more).to_have_count(0)
    less=connections.get_by_role("button",name="Show less",exact=True)
    expect(less).to_have_attribute("aria-expanded","true")
    assert less.evaluate("el=>new DOMMatrix(getComputedStyle(el,'::after').transform).a")>0
    expect(extra.locator(".profile-option-label")).to_have_text(["Contacts","Location","Health","Finance","Browse Plugins"])
    for label,key in {"Contacts":"profile-contacts","Location":"sidebar-map","Health":"profile-health","Finance":"profile-finance","Browse Plugins":"sidebar-plugins-tiles"}.items():
        expect(extra.get_by_role("button",name=label,exact=True).locator("svg use")).to_have_attribute("href","#icon-"+key)
    for label in ("Contacts","Location","Health","Finance"):
        row=extra.get_by_role("button",name=label,exact=True)
        hidden_unavailable(row)
        row.click()
        detail=page.get_by_role("dialog",name=label,exact=True)
        expect(detail).to_be_visible()
        expect(detail.locator("input,textarea,form")).to_have_count(0)
        detail.get_by_role("button",name="Close",exact=True).click()
        expect(detail).not_to_be_visible()
        expect(row).to_be_focused()
    expect(extra.get_by_role("button",name="Browse Plugins",exact=True)).to_have_accessible_description("View directory")
    connections.scroll_into_view_if_needed()
    snap("customize-expanded")
    less.click()
    expect(extra).not_to_be_visible()
    expect(more).to_have_attribute("aria-expanded","false")
    expect(contact.locator("h3")).to_have_text("TOD contact info")
    for label in ("Text messaging","Email"):
        row=contact.get_by_role("button",name=label,exact=True)
        hidden_unavailable(row)
        row.click()
        detail=page.get_by_role("dialog",name=label,exact=True)
        expect(detail).to_be_visible()
        expect(detail).to_contain_text("does not have a registered")
        expect(detail.locator("input,textarea,form")).to_have_count(0)
        detail.get_by_role("button",name="Close",exact=True).click()
        expect(detail).not_to_be_visible()
        expect(row).to_be_focused()
    page.remove_listener("request",watch_request)
    assert not requests,requests
    expect(identity.locator("h3")).to_have_text("Personalize")
    expect(identity.get_by_role("button",name="Character",exact=True)).to_be_visible()
    expect(identity.get_by_role("button",name="Instructions",exact=True)).to_be_visible()
    expect(identity.get_by_role("button",name="Voice",exact=True)).to_have_count(0)
    expect(identity.get_by_role("button",name="Appearance",exact=True)).to_have_count(0)
    expect(options.get_by_role("button",name="Plugins",exact=True)).to_have_count(0)
    expect(loc("#sidebar-plugins-btn")).to_have_attribute("aria-label","Plugins")
    for label,key in {"Character":"sidebar-tod","Instructions":"profile-instructions","Devices":"profile-device","Personal info":"settings-person"}.items():
        glyph=identity.get_by_role("button",name=label,exact=True).locator("svg use")
        expect(glyph).to_have_attribute("href","#icon-"+key)
        assert glyph.evaluate("e=>{let b=e.getBBox();return b.width>0&&b.height>0}")
    expect(identity.locator("button.profile-option-row svg")).to_have_count(4)
    expect(identity.locator("button.profile-option-row small")).to_have_count(4)
    if not touch and w==1363:
        # The new fixed 340px inspector replaces the older percentage width.
        assert abs(loc("#call-panel").bounding_box()["width"]-340)<=1.5
        assert options.locator("button.profile-option-row").first.bounding_box()["width"]<=340
        for row in options.locator("button.profile-option-row:visible").all():
            glyph=row.locator(".ui-icon");box=row.bounding_box();g=glyph.bounding_box()
            assert abs(box["height"]-35)<=1 and abs(g["width"]-20)<=.5 and abs(g["height"]-20)<=.5,(box,g)
            assert abs(g["x"]-box["x"]-10)<=.5,(box,g)
            expect(row).to_have_css("padding","6px 10px")
            expect(row.locator(".profile-option-label")).to_have_css("font-size","14px")
        for tab,width in [(activity,70.43),(files,51.07),(custom,88.88)]:
            b=tab.bounding_box();assert abs(b["width"]-width)<=1 and abs(b["height"]-32)<=1,b
    else:
        assert min(b.bounding_box()["height"] for b in options.locator("button.profile-option-row:visible").all())>=44
    identity.get_by_role("button",name="Devices",exact=True).click()
    devices=page.get_by_role("dialog",name="Devices",exact=True)
    expect(devices).to_be_visible()
    expect(devices).to_contain_text("This web browser")
    expect(devices).to_contain_text("No linked native device is registered")
    expect(devices).to_contain_text("Microphone")
    expect(devices).to_contain_text("Voice and microphone settings")
    devices.get_by_role("button",name="Close",exact=True).click()
    expect(devices).not_to_be_visible()
    if touch and not loc("#mobile-profile").is_visible():
        loc("#profile-identity").click()
        custom.click()
    connections.scroll_into_view_if_needed()
    snap("customize")
    identity.scroll_into_view_if_needed()
    snap("customize-tools")
    contact.scroll_into_view_if_needed()
    snap("customize-contact")
    if touch:
        toolbar=loc("#mobile-profile .mobile-profile-toolbar").bounding_box()
        panel=loc("#mobile-profile").bounding_box()
        assert toolbar and panel and toolbar["y"]>=panel["y"] and toolbar["y"]+toolbar["height"]<=panel["y"]+panel["height"]
    # Summary no longer repeats the header More menu, call, browser or
    # destructive buttons. Its character and instruction editors still work.
    expect(loc("#mobile-profile-actions")).to_have_count(0)
    expect(loc(".profile-tools").get_by_role("button",name="Assistant actions")).to_have_count(0)
    expect(loc("#profile-tab-customize").get_by_role("button",name="Character")).to_be_visible()
    identity.get_by_role("button",name="Character",exact=True).click()
    dlg=loc("#assistant-dialog")
    expect(dlg).to_be_visible()
    expect(dlg.locator("#avatar-name-input")).to_have_value("TOD")
    dlg.locator("#assistant-dialog-close").click()
    expect(dlg).not_to_be_visible()
    # The genuine browsing/profile destinations are the existing workspace
    # surfaces, not simulated connections or identity forms.
    if touch and not loc("#mobile-profile").is_visible():
        loc("#profile-identity").click();custom.click()
    expect(more).to_be_visible()
    more.click()
    extra.get_by_role("button",name="Browse Plugins",exact=True).click()
    expect(loc("#plugins-view")).to_be_visible()
    if touch:loc("#plugins-view-back").click()
    else:loc("#dot-mode-btn").click()
    expect(loc("#plugins-view")).not_to_be_visible()
    if not loc("#profile-tab-customize").is_visible():
        loc("#profile-identity").click();custom.click()
    identity.get_by_role("button",name="Personal info",exact=True).click()
    expect(loc("#full-settings-view")).to_be_visible()
    expect(loc("#full-settings-content h2")).to_have_text("Profile")
    loc("#full-settings-back").click()
    expect(loc("#full-settings-view")).not_to_be_visible()
    assert page.evaluate("!assistantPaused && profile.name && !document.querySelector('#assistant-dialog').open")
    assert not errors,errors
    print(f"PASS {w}x{h}: compact Dot actions, protected advanced confirmation cancellation, accessible tabs and truthful Customize overview; no credential fields or mutation/provider requests",flush=True)

if __name__=="__main__":
    entry.exercise=exercise
    entry.run(((1363,936,False),(500,744,True),(390,844,True),(320,568,True)))
