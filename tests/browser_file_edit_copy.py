"""Real local workspace edit-copy journeys, synthetic Office content only."""
import io, os, secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright, expect
from docx import Document
from openpyxl import load_workbook
from app import Chat, Handler, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.test_file_edit_copy import fixture
from tests.browser_workspace_entry import Quiet


def exercise(browser, origin, width, height, touch, local=False):
    c=browser.new_context(viewport={"width":width,"height":height},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];post=[];errors=[]
    def guard(route):
        u=route.request.url
        if not u.startswith(origin+"/"):
            outside.append(u);return route.abort()
        if route.request.method=="POST" and ("/api/chat" in u or "/api/transcribe" in u or "/api/tts" in u):
            post.append(u);return route.abort()
        return route.continue_()
    c.route("**/*",guard)
    if not local:
        r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={
            "name":"Edit fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
        assert r.status==200,r.text()
    page=c.new_page()
    page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(origin,wait_until="domcontentloaded")
    page.wait_for_function("() => workspaceStatusResolved && !input.disabled && fileEditCopyAllowed()")
    tap=(lambda loc:loc.tap()) if touch else (lambda loc:loc.click())
    def files():
        r=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":"list"})
        assert r.status==200,r.text()
        return r.json()["files"]
    def fits(dialog):
        assert dialog.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&r.width<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),dialog.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth})")
    def choose():
        tap(page.get_by_role("button",name="Add files and more",exact=True))
        tap(page.locator("#menu-edit-file"))
        dialog=page.get_by_role("dialog",name="Edit a file",exact=True)
        expect(dialog).to_be_visible();fits(dialog)
        return dialog
    # Cancelling chooser has no persistent upload or provider request.
    chooser=choose()
    chooser.get_by_role("button",name="Cancel",exact=True).click()
    assert files()==[]
    # Use the real thread router while the chooser holds a selected file.
    # Crossing into Temporary chat must retire the old persistent uploader
    # before it can send a request.
    chooser=choose()
    chooser.get_by_label("File to edit").set_input_files({"name":"not-uploaded.txt","mimeType":"text/plain","buffer":b"Fixture"})
    page.evaluate("async()=>await switchThread('__temp__')")
    expect(chooser).to_have_count(0)
    page.wait_for_function("() => activeThreadId==='__temp__'")
    assert files()==[]
    page.evaluate("async()=>await switchThread('__draft__')")
    page.wait_for_function("() => activeThreadId==='__draft__'&&!input.disabled")
    chooser=choose()
    raw=fixture("docx")
    chooser.get_by_label("File to edit").set_input_files({"name":"agenda.docx","mimeType":"application/vnd.openxmlformats-officedocument.wordprocessingml.document","buffer":raw})
    tap(chooser.get_by_role("button",name="Upload to Space and edit"))
    dialog=page.get_by_role("dialog",name="Edit copy — agenda.docx")
    expect(dialog).to_be_visible();fits(dialog)
    request=dialog.get_by_role("textbox",name="Edit request")
    save=dialog.get_by_role("button",name="Save edited copy")
    expect(save).to_be_disabled()
    request.fill("Rewrite everything in this document")
    tap(dialog.get_by_role("button",name="Review change"))
    expect(dialog.get_by_role("status")).to_contain_text("General rewrites are not performed")
    expect(save).to_be_disabled()
    request.fill('Replace "Original wording" with "Updated & தமிழ்"')
    tap(dialog.get_by_role("button",name="Review change"))
    expect(dialog.get_by_role("status")).to_contain_text("No edited file has been saved")
    expect(dialog.locator("pre").last).to_have_text("Updated & தமிழ்")
    expect(save).to_be_enabled()
    assert len(files())==1
    request.fill('Replace "Original wording" with "Unreviewed"')
    expect(save).to_be_disabled()
    request.fill('Replace "Original wording" with "Updated & தமிழ்"')
    tap(dialog.get_by_role("button",name="Review change"));expect(save).to_be_enabled()
    tap(save)
    link=dialog.get_by_role("link",name="Download agenda (edited copy).docx")
    expect(link).to_be_visible();fits(dialog)
    with page.expect_download() as download:
        tap(link)
    value=download.value
    assert value.suggested_filename=="agenda (edited copy).docx"
    revised=Document(io.BytesIO(Path(value.path()).read_bytes()))
    assert revised.paragraphs[0].runs[1].text=="Updated & தமிழ்" and revised.paragraphs[0].runs[1].bold
    listing=files();assert len(listing)==2
    original=next(x for x in listing if x["name"]=="agenda.docx")
    assert c.request.get(origin+original["url"]).body()==raw
    dialog.get_by_role("button",name="Done").click()

    # Retire an already reviewed copy upon switching into Temporary chat.
    # The explicitly uploaded original remains in Space, but the stale
    # approval cannot persist a changed version in the new context.
    chooser=choose()
    chooser.get_by_label("File to edit").set_input_files({"name":"stale.txt","mimeType":"text/plain","buffer":b"Old text"})
    tap(chooser.get_by_role("button",name="Upload to Space and edit"))
    stale=page.get_by_role("dialog",name="Edit copy — stale.txt")
    stale.get_by_role("textbox",name="Edit request").fill('Replace "Old text" with "New text"')
    tap(stale.get_by_role("button",name="Review change"))
    expect(stale.get_by_role("button",name="Save edited copy")).to_be_enabled()
    page.evaluate("async()=>await switchThread('__temp__')")
    expect(stale).to_have_count(0)
    assert len(files())==3 and not any(f["name"]=="stale (edited copy).txt" for f in files())
    stale_original=next(f for f in files() if f["name"]=="stale.txt")
    deletion=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={"action":"delete","source":"generated","id":stale_original["id"]})
    assert deletion.status==200,deletion.text()
    page.evaluate("async()=>await switchThread('__draft__')")
    page.wait_for_function("() => activeThreadId==='__draft__'&&!input.disabled")

    # Edit a separate existing spreadsheet from Space. Actual table value and
    # formula preserved, and explicit review never submits a model request.
    raw2=fixture("xlsx")
    import base64
    r=c.request.post(origin+"/api/workspace",headers={"Origin":origin},data={
        "action":"upload","name":"budget.xlsx","data":base64.b64encode(raw2).decode()})
    assert r.status==200,r.text()
    if touch:tap(page.locator("#sidebar-toggle"))
    tap(page.locator("#sidebar-space-btn"))
    expect(page.locator("#space-view")).to_be_visible()
    tap(page.locator("#space-view").get_by_role("button",name="All",exact=True))
    opener=page.get_by_role("button",name="More options for budget.xlsx",exact=True)
    expect(opener).to_be_visible(timeout=20000);tap(opener)
    menu=page.get_by_role("dialog",name="budget.xlsx",exact=True)
    tap(menu.get_by_role("button",name="Edit copy",exact=True))
    dialog=page.get_by_role("dialog",name="Edit copy — budget.xlsx")
    expect(dialog).to_be_visible();fits(dialog)
    dialog.get_by_role("combobox",name="Edit input type").select_option("fields")
    dialog.get_by_role("textbox",name="Find exact text or value").fill("125")
    dialog.get_by_role("textbox",name="Replacement").fill("130")
    dialog.get_by_role("textbox",name="Sheet and cell").fill("Budget!B1")
    tap(dialog.get_by_role("button",name="Review change"))
    expect(dialog.get_by_role("status")).to_contain_text("No edited file has been saved")
    expect(dialog.locator("pre").last).to_have_text("130")
    tap(dialog.get_by_role("button",name="Save edited copy"))
    link=dialog.get_by_role("link",name="Download budget (edited copy).xlsx")
    expect(link).to_be_visible()
    with page.expect_download() as dl:tap(link)
    w=load_workbook(io.BytesIO(Path(dl.value.path()).read_bytes()))
    assert w["Budget"]["B1"].value==130 and w["Other"]["B1"].value==125 and w["Budget"]["B2"].value=="=SUM(B1,10)"
    listing=files();assert len(listing)==4
    assert c.request.get(origin+next(x for x in listing if x["name"]=="budget.xlsx")["url"]).body()==raw2
    assert not outside and not post and not errors,(outside,post,errors)
    print(f"PASS {width}x{height} {'accountless local' if local else 'signed-in'}: composer upload/request/review/invalidation/actual DOCX download, Space spreadsheet explicit fields/edit/download, immutable originals, stale Temporary-chat transitions retired, no provider or external calls, no horizontal overflow",flush=True)
    c.close()


def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp)
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
        for local in (False,True):
            srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=Chat(root/"local.sqlite3",MockAdapter()) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            if not local:srv.accounts=Accounts(root/"accounts",lambda p:Chat(p,MockAdapter()));srv.local_personal_keys=False
            origin=f"http://127.0.0.1:{srv.server_port}"
            Thread(target=srv.serve_forever,daemon=True).start()
            try:
                for width,height,touch in ([(1363,936,False),(390,844,True)] if not local else [(1363,936,False)]):
                    exercise(browser,origin,width,height,touch,local)
            finally:srv.shutdown();srv.server_close()
        browser.close()
if __name__=="__main__":main()
