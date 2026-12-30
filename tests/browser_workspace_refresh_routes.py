"""Reload real durable pages and hold individual startup dependencies independently."""
import os
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import ssl
import subprocess
from urllib.parse import parse_qs,urlsplit
from playwright.sync_api import expect,sync_playwright
from app import Chat
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.guest_static import GuestStatic
from backend.unified_entry import UnifiedEntry
from tests.browser_workspace_boot_navigation import TLSFixtureServer,seed_session,Quiet

ROOT=Path(__file__).resolve().parents[1]
HOLD="""(() => {
 // This timing fixture belongs to the top-level workspace. The intentionally
 // opaque coding worker frame cannot access the workspace's sessionStorage.
 if (window.top!==window)return;
 // Block service-worker registration only in the top-level app. The
 // Playwright-wide blocking shim can itself throw in opaque coding frames
 // on Chromium; never weaken the iframe sandbox or filter pageerrors.
 window.fixtureWorkerAttempts=[];
 if ("serviceWorker" in navigator) {
   navigator.serviceWorker.register=(url)=>{
     window.fixtureWorkerAttempts.push(String(url));
     return Promise.reject(new Error("Fixture blocks service worker registration"));
   };
 }
 const original=window.fetch.bind(window), gate=sessionStorage.getItem('refresh-qa-gate');
 sessionStorage.removeItem('refresh-qa-gate');
 window.refreshReads=[];window.heldReads=[];
 window.fetch=(url,opts)=>{
   const path=new URL(url,location.href).pathname;
   const row={path,query:new URL(url,location.href).search,start:performance.now()};
   refreshReads.push(row);
   return original(url,opts).then(response=>{
     row.status=response.status;row.response=performance.now();
     if(path===gate&&!window.refreshReleased) return new Promise((resolve,reject)=>{
       heldReads.push(failed=>{row.end=performance.now();if(failed)reject(Error('fixture failed'));else resolve(response);});
     });
     row.end=performance.now();return response;
   });
 };
 window.releaseRefresh=(failed=false)=>{window.refreshReleased=true;heldReads.splice(0).forEach(x=>x(failed));};
})();"""
def run():
 with TemporaryDirectory() as tmp,sync_playwright() as pw:
    folder=Path(tmp)
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-keyout",str(folder/"tls.key"),"-out",str(folder/"tls.crt")],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(folder/"tls.crt",folder/"tls.key")
    server=TLSFixtureServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())),tls)
    server.accounts=Accounts(folder/"data",lambda path:Chat(path,MockAdapter()));origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
    server.local_personal_keys=False;server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=None,origin=origin)
    Thread(target=server.serve_forever,daemon=True).start()
    try:
      browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
      for w,h in ((1363,936),(390,844),(320,568)):
        ctx=browser.new_context(viewport={"width":w,"height":h},ignore_https_errors=True,is_mobile=w<672,has_touch=w<672,reduced_motion="reduce",service_workers="allow")
        denied=[];errors=[]
        ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else denied.append(r.request.url) or r.abort())
        ctx.add_init_script(HOLD)
        owner=f"{w:032x}";seed_session(server,ctx,origin,owner,f"Refresh{w}")
        chat=server.accounts.workspace(owner)
        cid=chat.state.create_conversation("Saved refresh fixture")["id"]
        chat.turn("Saved history marker",thread_id=cid);chat.turn("TOD history marker",thread_id="dot")
        page=ctx.new_page();page.set_default_timeout(15000);page.on("pageerror",lambda e:errors.append(str(e)))
        l=page.locator
        def go(query=""):
          page.goto(origin+"/"+query,wait_until="domcontentloaded")
          page.wait_for_function("() => chatReady")
        def gate(path):
          page.evaluate("(path)=>sessionStorage.setItem('refresh-qa-gate',path)",path)
          page.reload(wait_until="domcontentloaded")
          page.wait_for_function("() => heldReads.length>0")
        def reveal():
          if w<672 and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):l("#sidebar-toggle").click()
        def side(selector):
          reveal();l(selector).click()
        # Fresh account default. Navigate actual UI and reload correct full pages.
        go();side("#sidebar-plugins-btn")
        expect(l("#plugins-view")).to_be_visible()
        l("#plugins-view").get_by_role("tab",name="Skills",exact=True).click()
        assert parse_qs(urlsplit(page.url).query)=={"view":["plugins"],"section":["skills"]}
        gate("/api/status")
        expect(l("#plugins-view")).to_be_visible();expect(l(".chat")).to_be_hidden()
        expect(l('[data-plugin-tab="skills"]')).to_have_attribute("aria-selected","true")
        page.evaluate("releaseRefresh()");page.wait_for_function("() => chatReady")
        go();side("#sidebar-space-btn")
        l("#space-view").get_by_role("button",name="Images",exact=True).click()
        gate("/api/status")
        expect(l("#space-view")).to_be_visible();expect(l('[data-space-category="Images"]')).to_have_attribute("aria-pressed","true")
        expect(l("#workspace-route-message")).to_be_hidden()
        page.evaluate("releaseRefresh()");page.wait_for_function("() => chatReady")
        go();reveal();l("#account-menu-trigger").click();l("#account-menu-panel").get_by_role("button",name="Settings",exact=True).click()
        expect(l("#full-settings-view")).to_be_visible()
        # Select supported subcategory through its actual UI entry.
        page.evaluate("renderFullSettings('appearance')")
        gate("/api/status");expect(l("#full-settings-view")).to_be_visible()
        expect(l("#settings-page-heading")).to_have_text("Appearance")
        page.evaluate("releaseRefresh()");page.wait_for_function("() => chatReady")
        # Coding's launcher is in the action bank at some widths.
        go();page.evaluate("document.querySelector('#more-coding-btn').click()")
        gate("/api/status");expect(l("#coding-view")).to_be_visible()
        page.evaluate("releaseRefresh()");page.wait_for_function("() => chatReady")
        # The hosted AI coding recipient is explicitly unavailable, but the
        # isolated local JavaScript worker and editor must stay functional.
        view=l("#coding-view")
        expect(view.get_by_role("textbox",name="Coding task")).to_be_disabled()
        expect(view.get_by_role("button",name="Send coding task")).to_be_disabled()
        if w>=672:
          view.get_by_role("button",name="Workspace",exact=True).click()
          view.get_by_role("textbox",name="Code editor").fill("console.log('Fixture isolated worker');")
          page.once("dialog",lambda dialog:dialog.accept())
          view.get_by_role("button",name="Run",exact=True).click()
          expect(view.locator("article pre")).to_contain_text("Fixture isolated worker")
        print(f"PASS {w}x{h}: Plugins Skills, Space Images, Settings Appearance, Coding restore before held model status; hosted Ask blocked, editor retained",flush=True)
        for thread,marker in (("dot","TOD history marker"),(cid,"Saved history marker")):
          for held in ("/api/status","/api/settings","/api/conversations"):
            go("?thread="+thread);gate(held)
            expect(l("#conversation")).to_contain_text(marker)
            assert page.evaluate("refreshReads.some(r=>r.path==='/api/history' && r.end && heldReads.length>0)")
            # Captured request order (history response completes before the
            # simulated network dependency is released, not a wall-time claim).
            expect(l("#workspace-route-message")).to_be_hidden()
            if held in ("/api/status","/api/settings"):expect(l("#message")).to_be_disabled()
            if held=="/api/status":
              expect(l("#mic")).to_be_disabled()
              if thread=="dot":
                l("#call-open").click()
                expect(l("#turn-status")).to_contain_text("Wait for the current conversation and model connection")
                assert page.evaluate("!activeCall && !pendingCallSetup && !capture && !workspaceStatusResolved")
                assert not page.evaluate("refreshReads.some(r=>r.path.startsWith('/api/shared-free-voice/')||r.path.startsWith('/api/shared-tod-call/'))")
            page.evaluate("releaseRefresh()");page.wait_for_function("() => chatReady")
            page.wait_for_function("() => refreshReads.some(r=>r.path==='/api/conversations'&&r.end)")
            assert page.evaluate("refreshReads.filter(r=>r.path==='/api/settings').length")==1
            assert page.evaluate("refreshReads.filter(r=>r.path==='/api/conversations').length")==1
          print(f"PASS {w}x{h}: {('TOD' if thread=='dot' else 'saved chat')} history completes before each of 3 held dependencies, one settings/list read",flush=True)
        go("?thread="+cid);gate("/api/history")
        expect(l("#saved-history-status")).to_be_visible();expect(l("#empty")).to_be_hidden();expect(l("#message")).to_be_disabled()
        page.evaluate("releaseRefresh(true)")
        expect(l("#saved-history-status")).to_contain_text("Could not load")
        assert parse_qs(urlsplit(page.url).query)=={"thread":[cid]}
        l("#saved-history-status button").click();expect(l("#conversation")).to_contain_text("Saved history marker")
        go("?thread="+cid);gate("/api/conversations");page.evaluate("releaseRefresh(true)")
        expect(l("#conversation")).to_contain_text("Saved history marker");assert parse_qs(urlsplit(page.url).query)=={"thread":[cid]}
        # A separate owner's unknown link may be confirmed gone, never
        # rendered as that account's private data.
        seed_session(server,ctx,origin,f"{w+10000:032x}",f"Other{w}")
        go("?thread="+cid)
        expect(l("#conversation")).not_to_contain_text("Saved history marker")
        assert page.evaluate("activeThreadId")== "__draft__"
        assert page.evaluate("fixtureWorkerAttempts.includes('/sw.js')")
        assert page.evaluate("navigator.serviceWorker.getRegistrations().then(items=>items.length)")==0
        assert not ctx.service_workers,ctx.service_workers
        assert not errors and not denied,(errors,denied)
        print(f"PASS {w}x{h}: failed history retry retains link, failed Recents retains saved history, wrong-owner link rejected",flush=True)
        ctx.close()
      browser.close()
    finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
