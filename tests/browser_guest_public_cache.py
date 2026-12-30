"""Public static caching with a real loopback HTTPS origin and zero provider traffic."""
from functools import partial
import os
from pathlib import Path
import ssl
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from collections import Counter

from playwright.sync_api import expect, sync_playwright
from app import Chat, Handler
from backend.accounts import Accounts
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from tests.browser_workspace_boot_navigation import TLSFixtureServer

ROOT = Path(__file__).resolve().parents[1]

def run():
    with TemporaryDirectory() as directory, sync_playwright() as pw:
        temp = Path(directory)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1",
                        "-subj","/CN=localhost","-keyout",str(temp/"tls.key"),"-out",str(temp/"tls.crt")],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(temp/"tls.crt",temp/"tls.key")
        counts=Counter()
        class Probe(Handler):
            def do_GET(self):
                counts[self.path]+=1
                return super().do_GET()
        server=TLSFixtureServer(("127.0.0.1",0),partial(Probe,chat=None,
            transcriber=TranscriptionJobs(TestTranscriptionAdapter())),tls)
        server.accounts=Accounts(temp/"data",lambda p:Chat(p,MockAdapter()))
        origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
        server.local_personal_keys=False
        guest=GuestStatic(ROOT/"public-preview-dist")
        server.oxygen_unified=UnifiedEntry(guest=guest,exchange=None,origin=origin)
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),
                args=["--disable-background-networking","--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1"])
            for size in [(1366,900),(390,844)]:
                ctx=browser.new_context(viewport={"width":size[0],"height":size[1]},ignore_https_errors=True,
                    is_mobile=size[0]<600,has_touch=size[0]<600,service_workers="block")
                page=ctx.new_page();page.set_default_timeout(10000)
                errors=[];outside=[]
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.on("request",lambda r:outside.append(r.url) if not r.url.startswith(origin+"/") else None)
                before=counts.copy()
                page.goto(origin+"/chattpg/",wait_until="load")
                expect(page.locator('head link[rel="canonical"]')).to_have_attribute("href",origin+"/chattpg/")
                expect(page.locator("#prompt")).to_be_visible()
                expect(page.locator("#landing-disclosure")).to_contain_text("Independent, not an OpenAI service.")
                first=counts-before
                versioned={k:v for k,v in first.items() if "?v=" in k}
                assert len(versioned)>=20 and all(v==1 for v in versioned.values()),versioned
                assert any("plugin-catalog.js?v=" in k for k in versioned),versioned
                # Ordinary return navigation (not hard reload) reuses exact cached static bytes.
                page.goto("about:blank")
                before=counts.copy()
                page.goto(origin+"/chattpg/#?panel=plugins&category=all",wait_until="load")
                search=page.locator("#guest-plugin-search")
                expect(search).to_be_visible()
                search.fill("Drive")
                expect(page.locator("#guest-plugin-results")).to_contain_text("Google Drive")
                repeat=counts-before
                hits=sum(repeat.get(k,0) for k in versioned)
                assert hits==0,(size,hits,repeat)
                # Actual browser restores the existing bookmarked panel fragment
                # through the fixed same-origin legacy document redirect.
                page.goto("about:blank")
                page.goto(origin+"/oxygen-app/#?panel=plugins&category=all",wait_until="load")
                assert page.url==origin+"/chattpg/#?panel=plugins&category=all",page.url
                expect(search).to_be_visible()
                search.fill("Drive")
                expect(page.locator("#guest-plugin-results")).to_contain_text("Google Drive")
                assert not outside and not errors,(outside,errors)
                print(f"PASS {size}: {len(versioned)} initial versioned static requests; repeat {hits} network re-fetches; genuine guest catalog search and canonical",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":
    run()
