"""Actual workspace, local and owner HTTPS conversion with disposable synthetic accounts."""
from functools import partial
from io import BytesIO
import os
from pathlib import Path
import secrets
import sqlite3
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts, digest
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.providers import HostedPersonalAPI
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from tests.browser_workspace_boot_navigation import TLSFixtureServer, Quiet, ROOT


def exercise(page, origin, eligible):
    page.set_default_timeout(20000)
    page.wait_for_function("()=>window.account && !document.querySelector('#message').disabled")
    page.evaluate("window.prefsReady")
    sent=[]
    page.on("request",lambda req:sent.append(req) if req.url==origin+"/api/image/convert" else None)
    page.locator("#attach").click()
    choice=page.locator("#attachment-menu").get_by_role("button",name="Convert image",exact=False)
    if not eligible:
        expect(choice).to_have_count(0)
        page.evaluate("window.openImageConverter()")
        expect(page.get_by_role("dialog",name="Convert image")).to_have_count(0)
        assert not sent
        return
    choice.click()
    dlg=page.get_by_role("dialog",name="Convert image",exact=True)
    expect(dlg).to_be_visible()
    box=dlg.bounding_box();view=page.viewport_size
    assert box["x"]>=-1 and box["x"]+box["width"]<=view["width"]+1,box
    expect(dlg.get_by_role("button",name="Convert",exact=True)).to_be_disabled()
    img=BytesIO();Image.new("RGB",(120,60),"red").save(img,"PNG")
    dlg.get_by_label("Choose image").set_input_files({"name":"private-fixture.png","mimeType":"image/png","buffer":img.getvalue()})
    dlg.get_by_label("Output format").select_option("webp")
    width=dlg.get_by_label("Maximum width (px)")
    width.fill("0");expect(dlg.get_by_role("button",name="Convert",exact=True)).to_be_disabled()
    width.fill("60");expect(dlg.get_by_role("button",name="Convert",exact=True)).to_be_enabled()
    assert not sent
    with page.expect_response(lambda r:r.url==origin+"/api/image/convert") as result:
        dlg.get_by_role("button",name="Convert",exact=True).click()
    assert result.value.status==200,result.value.text() if not result.value.ok else ""
    expect(dlg.get_by_role("status")).to_contain_text("Converted successfully",timeout=20000)
    assert len(sent)==1 and sent[0].headers["x-oxygen-image-consent"]=="1"
    assert sent[0].headers["x-oxygen-image-target"]=="webp" and sent[0].headers["x-oxygen-image-width"]=="60"
    with page.expect_download() as download:
        dlg.get_by_role("button",name="Download image").click()
    assert download.value.suggested_filename=="converted-image.webp"
    with Image.open(download.value.path()) as decoded:
        assert decoded.format=="WEBP" and decoded.size==(60,30)
    dlg.get_by_role("button",name="Close",exact=True).click()
    expect(dlg).to_have_count(0)
    page.locator("#attach").click();choice.click()
    expect(dlg.get_by_label("Choose image")).to_have_value("")
    dlg.get_by_label("Choose image").set_input_files({"name":"invalid.png","mimeType":"image/png","buffer":b"not a PNG"})
    dlg.get_by_role("button",name="Convert",exact=True).click()
    expect(dlg.get_by_role("status")).to_contain_text("Could not convert this image")
    expect(dlg.get_by_role("button",name="Download image")).to_be_hidden()
    assert len(sent)==2
    dlg.get_by_role("button",name="Close",exact=True).click()
    # Actual Images entry as well as composer; no transfer on open/close.
    if page.viewport_size["width"]<600 and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
        page.locator("#sidebar-toggle").click()
    page.locator("#sidebar-more-btn").click()
    page.locator("#sidebar-more-menu").get_by_role("button",name="Images",exact=True).click()
    page.locator("#space-view header").get_by_role("button",name="Create",exact=True).click()
    page.get_by_role("dialog",name="Create",exact=True).get_by_role("button",name="Convert image",exact=True).click()
    expect(dlg).to_be_visible()
    dlg.get_by_role("button",name="Close",exact=True).click()
    assert len(sent)==2


def run_case(browser,hosted):
    with TemporaryDirectory() as tmp:
        path=Path(tmp); handler=partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter()))
        if hosted:
            subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-keyout",str(path/"tls.key"),"-out",str(path/"tls.crt")],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
            tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.load_cert_chain(path/"tls.crt",path/"tls.key")
            server=TLSFixtureServer(("127.0.0.1",0),handler,tls)
        else:server=ThreadingHTTPServer(("127.0.0.1",0),handler)
        server.accounts=Accounts(path/"data",lambda p:Chat(p,MockAdapter()))
        origin=server.accounts.origin=f"{'https' if hosted else 'http'}://127.0.0.1:{server.server_port}"
        server.local_personal_keys=server.local_text_byok=not hosted
        if hosted:
            server.hosted_verified_text_api=None
            server.hosted_personal_api=HostedPersonalAPI(origin,"first@example.org")
            server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=None,origin=origin)
            server.oxygen_unified.signup_exchange=SimpleNamespace(project="fixture-project",extended_sessions=True,verify_workspace_session=lambda *_:None)
            NativeFirebaseExchange.initialize(server.accounts.db)
            with sqlite3.connect(server.accounts.db) as db:
                db.execute("CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)")
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            for idx,allowed in enumerate((True,False)):
                if not hosted:server.local_text_byok=allowed
                token="v2."+secrets.token_hex(32); session=digest(token); now=int(time.time())
                owner="0"*31+str(idx+1);email=("first@example.org" if allowed else "other@example.org");uid="fixture-"+str(idx)
                with sqlite3.connect(server.accounts.db) as db:
                    db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",(owner,email,"Fixture",b"",b"",now))
                    db.execute("INSERT INTO sessions VALUES(?,?,?)",(session,owner,now+3600))
                    if hosted:
                        db.execute("INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)",("fixture-project",uid,owner))
                        db.execute("INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)",(session,"fixture-project",uid,now-1,0))
                ctx=browser.new_context(ignore_https_errors=True,service_workers="block",viewport={"width":390 if hosted else 1363,"height":844 if hosted else 936},has_touch=hosted,is_mobile=hosted)
                ctx.route("**/*",lambda req:req.continue_() if req.request.url.startswith(origin+"/") else req.abort())
                if hosted:
                    ctx.add_cookies([{"name":"bot_session","value":token,"url":origin,"secure":True,"httpOnly":True}])
                else:
                    registration=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Fixture","email":f"image-{idx}@example.test","password":secrets.token_urlsafe(20)})
                    assert registration.status==200
                page=ctx.new_page();page.goto(origin)
                exercise(page,origin,allowed);ctx.close()
            print("PASS", "hosted owner HTTPS/mobile" if hosted else "local desktop", "explicit conversion and actual download; denied account no menu; no transfer on file selection/open/close",flush=True)
        finally:server.shutdown();server.server_close()


if __name__=="__main__":
    with sync_playwright() as pw,patch("backend.storage.production_ready",return_value=True):
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
        try:
            run_case(browser,False);run_case(browser,True)
        finally:browser.close()
