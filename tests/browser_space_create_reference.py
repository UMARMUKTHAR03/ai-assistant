"""Signed-in Space picker with disposable documents and no external requests."""
import os
from pathlib import Path
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry

def exercise(page,width,height,touch):
    page.set_default_timeout(15000)
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    page.evaluate("window.prefsReady")
    if touch: page.locator("#sidebar-toggle").click()
    more=page.locator("#sidebar-more-btn")
    more.click()
    menu=page.locator("#sidebar-more-menu")
    expect(menu.locator("button:visible")).to_have_text(["Images","Sites","Scheduled","Maps","Deep research","Customize sidebar"])
    expect(menu).not_to_contain_text("Unavailable")
    menu.get_by_role("button",name="Maps",exact=True).click()
    notice=page.get_by_role("dialog",name="Maps unavailable",exact=True)
    expect(notice).to_contain_text("Your location has not been requested")
    notice.get_by_role("button",name="Close",exact=True).click()
    expect(more).to_be_focused()
    page.locator("#sidebar-space-btn").click()
    space=page.locator("#space-view")
    create=space.locator("header").get_by_role("button",name="Create",exact=True)
    title=space.get_by_role("heading",name="Space",exact=True)
    def dims(l):
        return l.evaluate("""e=>{const r=e.getBoundingClientRect(),c=getComputedStyle(e);return [r.x,r.y,r.width,r.height,c.fontSize,c.fontWeight]}""")
    if width==1600:
        heading,trigger=dims(title),dims(create)
        print('Space title/Create:',heading,trigger,flush=True)
        for actual,reference in ((heading,[360.49,60,771.77,36,'24px','500']),
                                 (trigger,[1400.95,60,94.56,36,'14px','500'])):
            assert all(abs(a-b)<=2 for a,b in zip(actual[:4],reference[:4])) and actual[4:]==reference[4:],actual
        assert title.evaluate("e=>getComputedStyle(e).lineHeight")=="28.8px"
        assert title.evaluate("e=>getComputedStyle(e).fontFamily")==(
            '-apple-system-body, ui-sans-serif, -apple-system, system-ui, "Segoe UI", Helvetica, '
            '"Apple Color Emoji", Arial, sans-serif, "Segoe UI Emoji", "Segoe UI Symbol"')
        search=space.get_by_role("searchbox")
        search_box=dims(search)
        assert all(abs(a-b)<=2 for a,b in zip(search_box[:4],[1189.1,68,187.1,20])) and search_box[4:]==['14px','400'],search_box
        assert search.evaluate("e=>getComputedStyle(e).lineHeight")=="20px"
        measured_tabs=[('Suggested',360.5,100.6),('All',465.1,50.4),('Spaces',519.5,76.9),
                       ('Pages',617.4,70.7),('Slides',692,70.5),('Sheets',766.5,75.4),
                       ('Images',845.9,79.3),('Sites',929.3,63.4),('Meetings',996.6,92.8)]
        for name,x,w in measured_tabs:
            b=space.get_by_role("button",name=name,exact=True)
            actual=dims(b)
            print(name,actual,flush=True)
            assert all(abs(a-b)<=2 for a,b in zip(actual[:4],[x,112,w,36])) and actual[4:]==['14px','500'],actual
            assert b.evaluate("e=>getComputedStyle(e).lineHeight")=="20px"
        for name,x in (('Grid view',1465.5),('List view',1503.5)):
            b=space.get_by_role("button",name=name,exact=True)
            actual=dims(b)
            print(name,actual,flush=True)
            assert all(abs(a-b)<=2 for a,b in zip(actual[:4],[x,112,36,36])) and actual[4:]==['14px','500'],actual
            assert b.evaluate("e=>getComputedStyle(e).lineHeight")=="14px"
    if touch:
        for name in ("Suggested","All","Spaces","Meetings","Grid view","List view","Sort"):
            assert space.get_by_role("button",name=name,exact=True).bounding_box()['height']>=44
    def snap(name):
        folder=os.getenv("CHATTPG_SPACE_QA_SCREENSHOTS")
        if folder:
            target=Path(folder)
            target.mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(target/f"{width}-{name}.png"),animations="disabled",caret="hide")
    expect(space).to_contain_text("No recently opened files yet")
    snap("space")
    # Unsupported meetings is never a fake data view or background access.
    calls=[]
    def observed(request):
        calls.append(request.url)
    page.on("request",observed)
    meeting=space.get_by_role("button",name="Meetings",exact=True)
    expect(meeting).not_to_contain_text("Unavailable")
    meeting.click()
    notice=page.get_by_role("dialog",name="Meetings unavailable",exact=True)
    expect(notice).to_contain_text("No microphone or calendar access is requested")
    snap("meetings-notice")
    notice.get_by_role("button",name="Close",exact=True).click()
    expect(meeting).to_be_focused()
    expect(space.get_by_role("button",name="Suggested",exact=True)).to_have_attribute("aria-pressed","true")
    expect(space).to_contain_text("No recently opened files yet")
    assert not calls,calls
    page.remove_listener("request",observed)
    # Return the scrollable primary tab ribbon to its starting position.
    space.get_by_role("button",name="Suggested",exact=True).click()
    def picker():
        create.click()
        d=page.get_by_role("dialog",name="Create",exact=True)
        expect(d).to_be_visible()
        expect(create).to_have_attribute("aria-expanded","true")
        expect(d.locator(":scope > button")).to_have_text(["Page","Slides","Sheet","Site","Folder","Upload files"])
        return d
    d=picker()
    assert all(row.bounding_box()['height'] >= (44 if touch else 36) for row in d.locator(':scope > button').all())
    t,r=dims(create),dims(d)
    print(f'{width}x{height}: anchor/menu:',t[:4],r[:4],flush=True)
    assert r[0]>=0 and r[0]+r[2]<=width+1 and r[1]>=0 and r[1]+r[3]<=height+1
    assert abs(t[1]+t[3]+5-r[1])<=1
    expect(d.get_by_role("button",name="Page",exact=True)).to_be_focused()
    snap("create")
    d.locator("summary").click()
    if touch:
        assert all(node.bounding_box()["height"]>=44 for node in d.locator("button:visible,summary").all())
    expect(d.get_by_role("button",name="Markdown",exact=True)).to_be_visible()
    page.keyboard.press("Escape")
    expect(d).to_have_count(0)
    expect(create).to_be_focused()
    d=picker();d.get_by_role("button",name="Site",exact=True).click()
    site=page.get_by_role("dialog",name="Create HTML")
    expect(site).to_contain_text("not published")
    site.get_by_role("button",name="Close").click()
    d=picker();d.get_by_role("button",name="Sheet",exact=True).click()
    sheet=page.get_by_role("dialog",name="Create XLSX")
    sheet.get_by_placeholder("File name").fill("Local Space fixture")
    sheet.locator("textarea").fill("Title,Value\nExample,3")
    sheet.get_by_role("button",name="Save document",exact=True).click()
    expect(space.get_by_role("button",name="Local Space fixture.xlsx",exact=True)).to_be_visible()
    search=space.get_by_role("searchbox")
    search.fill("No matching fixture")
    expect(space).to_contain_text("No results")
    search.fill("")
    for mode in ("Grid view","List view"):
        b=space.get_by_role("button",name=mode,exact=True)
        b.click();expect(b).to_have_attribute("aria-pressed","true")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    print(f'PASS {width}: Space picker, keyboard dismissal/focus restoration, private Site editor, real Sheet creation, search, grid/list.',flush=True)

if __name__=="__main__":
    entry.exercise=exercise
    entry.run(((1600,732,False),(390,844,True)))
