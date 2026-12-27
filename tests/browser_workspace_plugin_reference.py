"""Exercise the real workspace catalog with synthetic local accounts; no off-origin requests."""
from pathlib import Path
import os
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry
from tests.test_plugin_logo_batch import registry

OUT = Path(os.environ["OXYGEN_TASK6_SCREENSHOTS"]) if os.getenv("OXYGEN_TASK6_SCREENSHOTS") else None
TRELLO = "plugin_asdk_app_6a20b18a639081918c1b438f8381b27e"
NOTION = "plugin_asdk_app_69c18c28f1188191bf5b8445c4ab0a2e"
ACTUAL = {
    "github": "/plugin-reference/assets/github-mark.svg",
    "google-drive": "/plugin-reference/assets/google-drive.png",
    "outlook": "/plugin-category/communication.png",
}

def journeys(p,width,height,touch):
    p.set_default_timeout(60000)
    expect.set_options(timeout=60000)
    p.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
    archive_requests=[]
    marks_requests=[]
    errors=[]
    def route_archive(route):
        archive_requests.append(route.request.url)
        if len(archive_requests)==1: route.abort()
        else: route.continue_()
    p.route("**/plugin-reference/catalog.js",route_archive)
    p.on("request",lambda req: marks_requests.append(req.url) if req.url.endswith("/plugin-reference/marks.js") else None)
    p.on("pageerror",lambda exc: errors.append(str(exc)))
    if touch and not p.locator('body').evaluate("e=>e.classList.contains('mobile-sidebar-open')"):
        p.locator('#sidebar-toggle').click()
    p.locator('#sidebar-plugins-btn').click()
    view=p.locator('#plugins-view')
    expect(view).to_be_visible()
    expect(p.locator("#sidebar-plugins-btn")).to_have_attribute("aria-current","page")
    expect(p.locator("#sidebar .sidebar-nav [aria-current=page]")).to_have_count(1)
    search=view.get_by_role('searchbox',name='Search plugins')
    filter_=view.get_by_label('Filter directory')
    archive=view.get_by_role("tab",name="Reference directory archive",exact=True)
    plugins=view.get_by_role("tab",name="Plugins",exact=True)
    expect(plugins).to_have_attribute("aria-selected","true")
    expect(archive).to_be_visible()
    expected={"google-drive","gmail","google-calendar","outlook","github","web_search","browser","slack","scheduler","voice_tts"}
    tools=view.locator(".directory-entry")
    expect(tools).to_have_count(10)
    assert set(tools.evaluate_all("(rows)=>rows.map(row=>row.dataset.pluginId)"))==expected
    expect(view.locator(".directory-reference-row")).to_have_count(0)
    expect(view.locator(".directory-record-count")).to_be_hidden()
    assert not archive_requests
    search.fill("Notion");expect(view).to_contain_text("No matching results.");expect(tools).to_have_count(0)
    search.fill("");expect(tools).to_have_count(10)
    assert view.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    assert view.locator(".space-toolbar").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    assert archive.bounding_box()["height"]>=(44 if touch else 32)
    for key,path in ACTUAL.items():
        img=view.locator(f'.directory-entry[data-plugin-id="{key}"] img')
        expect(img).to_have_attribute('src',path)
        expect(img).to_have_js_property('complete',True)
        assert img.evaluate('i=>i.naturalWidth>0')
    drive=view.locator('.directory-entry[data-plugin-id="google-drive"]')
    # Section arrows must be real navigational controls, not inert glyphs.
    popular=view.get_by_role("button",name="Connectors",exact=True)
    popular.click()
    expect(view.get_by_role("button",name="Back to all plugins")).to_be_focused()
    expect(drive).to_be_visible()
    expect(view.get_by_role("button",name="Workspace",exact=True)).to_have_count(0)
    expect(view.locator(".directory-reference-row")).to_have_count(0)
    search.fill("no match fixture")
    expect(view).to_contain_text("No matching results.")
    search.fill("")
    view.get_by_role("button",name="Back to all plugins").click()
    expect(popular).to_be_focused()
    expect(view.get_by_role("button",name="Workspace",exact=True)).to_be_visible()
    drive.click()
    dialog=p.locator('dialog[open]')
    expect(dialog).to_contain_text("Not connected. Service unavailable: hosted authorization for this service has not been configured.")
    expect(dialog).to_contain_text("Never paste provider tokens here.")
    expect(dialog.locator(".connector-detail-art img")).to_have_attribute("src",ACTUAL["google-drive"])
    expect(dialog.locator(".connector-detail-art img")).to_have_js_property("complete",True)
    expect(dialog.locator('input[type=password]')).to_have_count(0)
    dialog.get_by_role('button',name='Close',exact=True).click()
    if OUT: p.screenshot(path=str(OUT/f'{width}-curated.png'))
    # Only the explicit archive tab loads records. Fail once, then retry just
    # the failed catalog script (the verified-mark script already succeeded).
    archive.click()
    expect(archive).to_have_attribute("aria-selected","true")
    expect(view.get_by_role("button",name="Retry archive")).to_be_visible()
    expect(tools).to_have_count(0)
    expect(view.locator(".directory-reference-row")).to_have_count(0)
    assert len(archive_requests)==1 and len(marks_requests)==1
    view.get_by_role("button",name="Retry archive").click()
    reviewed=view.locator('.directory-reference-row')
    expect(reviewed).to_have_count(24)
    expect(view.locator(".directory-record-count")).to_have_text("6,900 recorded listings")
    expect(view.locator(":scope > .directory-disclaimer")).to_contain_text("Reference archive only")
    assert len(archive_requests)==2 and len(marks_requests)==1
    assert not errors,errors
    assert view.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    assert view.locator(".space-toolbar").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    expect(view.get_by_role("button",name="Next page")).to_be_enabled()
    for mark in registry():
        row=reviewed.filter(has=p.locator(f'.directory-art[data-reference-id="{mark["id"]}"]'))
        img=row.locator('img')
        expect(img).to_have_attribute('src','/plugin-reference/'+mark['path'][2:])
        expect(img).to_have_js_property('complete',True)
        assert img.evaluate('i=>i.naturalWidth>0')
        if mark.get('publisherSite'):
            expect(row.locator('a')).to_have_attribute('href',mark['publisherSite'])
        else:
            expect(row.locator('a')).to_have_count(0)
    for id,box,art in [
        ('plugin_asdk_app_6ab4ed5292d48191bc192893c8c83045',(50,50),(16,16)),
        ('Plugin_b823126599908191973c3f6b7592b1c5',(84,None),(76,22)),
    ]:
        mark=view.locator(f'.directory-art[data-reference-id="{id}"][data-mark=publisher]')
        b=mark.bounding_box(); a=mark.locator('img').bounding_box()
        assert round(b['width'])==box[0] and (box[1] is None or round(b['height'])==box[1])
        assert (round(a['width']),round(a['height']))==art
    framer=view.locator('.directory-art[data-reference-id="plugin_asdk_app_6ac3c5787b388191a9fad3e356d1bd3f"]')
    assert framer.evaluate('e=>getComputedStyle(e).backgroundColor')=='rgb(23, 23, 23)'
    if OUT:
        reviewed.first.scroll_into_view_if_needed()
        p.screenshot(path=str(OUT/f'{width}-reviewed.png'))
    expect(filter_).to_be_hidden()
    search=view.get_by_role("searchbox",name="Search reference listings")
    rows = view.locator('.directory-reference-row')
    expect(rows).to_have_count(24)
    expect(view.get_by_role('status')).to_contain_text('of 6900 recorded listings')
    first = rows.first.get_attribute('data-reference-id')
    view.get_by_role('button',name='Next page').click()
    expect(view.get_by_role('status')).to_contain_text('25–48 of 6900')
    assert rows.first.get_attribute('data-reference-id')!=first
    view.get_by_role('button',name='Previous page').click()
    assert rows.first.get_attribute('data-reference-id')==first
    search.fill('Notion')
    notion=rows.filter(has=p.locator(f'.directory-art[data-reference-id="{NOTION}"]'))
    expect(notion.locator('img')).to_have_attribute('src','/plugin-category/productivity.png')
    expect(notion.locator('img')).to_have_js_property('complete',True)
    assert notion.locator('img').evaluate('i=>i.naturalWidth===64')
    search.fill('Outlook Email')
    # Use a single exact locator: duplicate display names never choose one another's asset.
    outlook=view.locator('.directory-reference-row[data-reference-id="plugin_connector_1p_6bcb5879c73c819196abc70016166099"] img')
    expect(outlook).to_have_attribute('src','/plugin-category/communication.png')
    search.fill('Trello')
    trello=view.locator(f'.directory-reference-row[data-reference-id="{TRELLO}"]')
    expect(trello.locator('a')).to_have_attribute('href','https://trello.com/')
    expect(trello.locator('a')).to_have_attribute('rel','noopener noreferrer')
    expect(trello.locator('img')).to_have_js_property('complete',True)
    assert trello.locator('img').evaluate('i=>i.naturalWidth>0')
    for row in rows.all():
        if row.get_attribute('data-reference-id')!=TRELLO:
            assert row.locator('.directory-art[data-mark=publisher]').count()==0
    if OUT:p.screenshot(path=str(OUT/f'{width}-search.png'))
    trello.get_by_role('button',name='About reference plugin Trello').click()
    dlg=p.locator('dialog[open]')
    expect(dlg).to_contain_text('Service unavailable')
    expect(dlg).to_contain_text('No account can be connected here')
    expect(dlg.locator('input[type=password]')).to_have_count(0)
    expect(dlg.locator('a')).to_have_attribute('href','https://trello.com/')
    if OUT:p.screenshot(path=str(OUT/f'{width}-detail.png'))
    assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
    dlg.get_by_role('button',name='Close',exact=True).click()
    # Category selection in All applies to curated workspace cards as well as
    # recorded IDs. The fixture uses a known exact category, not display names.
    search.fill('')
    category=view.get_by_label('Directory category')
    category.select_option('productivity')
    expect(view.get_by_role('status')).to_contain_text('recorded listings')
    expect(view.locator('.directory-reference-row').first).to_be_visible()
    view.get_by_role('button',name='Back to workspace tools').click()
    expect(plugins).to_be_focused()
    expect(plugins).to_have_attribute('aria-selected','true')
    expect(tools).to_have_count(10)
    expect(view.locator('.directory-reference-row')).to_have_count(0)
    assert len(archive_requests)==2 and len(marks_requests)==1
    category.select_option('productivity')
    expect(view.locator('.directory-entry[data-plugin-id="google-drive"]')).to_be_visible()
    expect(view.locator('.directory-entry[data-plugin-id="github"]')).to_have_count(0)
    category.select_option('all')
    # Skills isn't a plugin directory; avoid irrelevant plugin disclosures and browse action.
    view.get_by_role("tab",name="Skills",exact=True).click()
    expect(view.locator(":scope > .directory-disclaimer")).to_be_hidden()
    expect(view.locator(".reference-catalog-entry")).to_be_hidden()
    view.get_by_role("tab",name="Plugins",exact=True).click()
    expect(view.locator(":scope > .directory-disclaimer")).to_be_visible()
    # Mock only the verified account capability flag and same-origin Drive
    # state endpoint. No OAuth start, third-party request, or credentials.
    p.evaluate("window.account.driveOAuth=true")
    session_context=p.evaluate('window.account.sessionContext')
    state={"connected":True,"failed":False,"disconnects":0}
    def drive_route(route):
        assert route.request.headers.get("x-oxygen-workspace-context")==session_context
        if route.request.url.endswith('/state'):
            if state["failed"]: return route.fulfill(status=503,json={"error":"fixture unavailable"})
            return route.fulfill(status=200,json={"connected":state["connected"],"maxBytes":1024*1024})
        assert route.request.url.endswith('/disconnect') and route.request.method=='POST'
        state["connected"]=False;state["disconnects"]+=1
        return route.fulfill(status=200,json={"disconnected":True})
    p.route('**/provider-auth/drive/state',drive_route)
    p.route('**/provider-auth/drive/disconnect',drive_route)
    if touch:
        back=p.locator('#plugins-view-back')
        bounds=back.bounding_box()
        assert bounds and bounds["width"]>=44 and bounds["height"]>=44,bounds
        assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
        back.click()
    if touch and not p.locator('body').evaluate("e=>e.classList.contains('mobile-sidebar-open')"):
        p.locator('#sidebar-toggle').click()
    p.locator('#sidebar-plugins-btn').click()
    expect(drive).to_contain_text('Connected for this login')
    filter_.select_option('connected');expect(drive).to_be_visible()
    assert view.locator('.directory-entry').count()==1
    drive.click();dlg=p.locator('dialog[open]')
    expect(dlg).to_contain_text('Current upload limit: 1 MiB per file.')
    expect(dlg.get_by_role('button',name='Choose a file')).to_be_enabled()
    expect(dlg.get_by_role('button',name='Connect with Google')).to_have_count(0)
    if OUT:p.screenshot(path=str(OUT/f'{width}-drive-connected.png'))
    dlg.get_by_role('button',name='Disconnect',exact=True).click()
    expect(dlg.get_by_role('button',name='Connect with Google')).to_be_enabled()
    assert state["disconnects"]==1
    dlg.get_by_role('button',name='Close',exact=True).click()
    expect(drive).to_have_count(0)
    filter_.select_option('all');expect(drive).to_contain_text('Connect with Google')
    state["failed"]=True;drive.click();dlg=p.locator('dialog[open]')
    expect(dlg).to_contain_text('Connection status could not be verified')
    expect(dlg.get_by_role('button',name='Connect with Google')).to_have_count(0)
    dlg.get_by_role('button',name='Close',exact=True).click()
    expect(drive).to_contain_text('Connection status unavailable')
    assert not errors,errors
    assert len(archive_requests)==2 and len(marks_requests)==1
    print(f'PASS {width}x{height}: exact 10 workspace tools and genuine statuses, isolated lazy 6900-record archive, safe retry, all 21 exact reviewed marks, search/paging/category, publisher detail, verified Drive status/filter/disconnect/fail-closed; no credentials or external calls',flush=True)

def retry_failed_marks(p,width,height,touch):
    # Inverse partial-load failure: default marks fail, then the archive
    # obtains catalog successfully while marks fail again. Retry must reuse
    # the catalog lexical global, and load only the missing marks.
    p.set_default_timeout(30000)
    expect.set_options(timeout=30000)
    p.wait_for_function("() => (window.account && !document.querySelector('#message').disabled)")
    marks=[]
    catalogs=[]
    errors=[]
    def marks_route(route):
        marks.append(route.request.url)
        if len(marks)<=2: route.abort()
        else: route.continue_()
    p.route("**/plugin-reference/marks.js",marks_route)
    p.on("request",lambda req: catalogs.append(req.url) if req.url.endswith("/plugin-reference/catalog.js") else None)
    p.on("pageerror",lambda exc: errors.append(str(exc)))
    p.locator("#sidebar-plugins-btn").click()
    view=p.locator("#plugins-view")
    expect(view.get_by_role("button",name="Retry marks")).to_be_visible()
    expect(view.locator(".directory-entry")).to_have_count(10)
    assert len(marks)==1 and not catalogs
    view.get_by_role("tab",name="Reference directory archive",exact=True).click()
    expect(view.get_by_role("button",name="Retry archive")).to_be_visible()
    assert len(marks)==2 and len(catalogs)==1
    view.get_by_role("button",name="Retry archive").click()
    expect(view.locator(".directory-reference-row")).to_have_count(24)
    expect(view.locator(".directory-record-count")).to_have_text("6,900 recorded listings")
    assert len(marks)==3 and len(catalogs)==1
    expect(view.locator(f'.directory-art[data-reference-id="{TRELLO}"] img')).to_have_js_property("complete",True)
    assert not errors,errors
    print("PASS inverse partial-load failure: failed marks retried, catalog requested once; no duplicate lexical declaration",flush=True)

if __name__=='__main__':
    if OUT:OUT.mkdir(parents=True,exist_ok=True)
    entry.exercise=journeys
    entry.run(((1363,936,False),(500,744,True),(390,844,True),(320,568,True)))
    entry.exercise=retry_failed_marks
    entry.run(((1363,936,False),))
