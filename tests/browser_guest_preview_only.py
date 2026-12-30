"""Real unified HTTPS guest preview; no provider, microphone or file dispatch."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import json, os, sqlite3, ssl, subprocess, sys, time
from playwright.sync_api import expect, sync_playwright
from app import Chat
from backend.accounts import Accounts
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from tests.browser_workspace_boot_navigation import TLSFixtureServer, Quiet, ROOT
sys.path.insert(0,str(ROOT/"guest/public-text-backend"))
from guest_api import GuestAPI, ROUTES

def run():
    with TemporaryDirectory() as folder, sync_playwright() as pw:
        d=Path(folder)
        subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-keyout",str(d/"tls.key"),"-out",str(d/"tls.crt")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(d/"tls.crt",d/"tls.key")
        server=TLSFixtureServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())),tls)
        server.accounts=Accounts(d/"data",lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
        now=int(time.time());owner="a"*32;email="fixture@example.test";project="fixture-proj";uid="fixture-user"
        with sqlite3.connect(server.accounts.db) as db:
            db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?)",(owner,email,"Preview owner",b"",b"",now))
        claims={"aud":project,"iss":"https://securetoken.google.com/"+project,"sub":uid,"email":email,"email_verified":True,"firebase":{"sign_in_provider":"password"},"auth_time":now,"exp":now+300}
        exchange=NativeFirebaseExchange(db=server.accounts.db,project=project,verifier=lambda x:claims if x=="verified-fixture" else None,email=email,firebase_uid=uid,owner=owner)
        exchange.initialize(server.accounts.db);exchange.prelink()
        calls=[]
        def forbidden(*a,**k):calls.append("provider-or-quota");raise AssertionError("guest dispatch")
        class Provider:
            complete=forbidden
        api=GuestAPI(origin,provider=Provider(),mic=(9600,1920000,192000,forbidden),draft_enabled=True,files_enabled=True,workspace_dictation=True)
        for name in ("quota","mic_quota","draft_quota","files_quota","search_quota","images_quota"):getattr(api.state,name).charge=forbidden
        pages={"/auth/firebase/config":("application/json",json.dumps({"enabled":True,"expectedOrigin":origin}).encode()),"/auth/firebase/login":("text/html",b"<h1>Secure sign-in</h1>")}
        server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=exchange,origin=origin,guest_api=api,pages=pages)
        assert api.preview_only and not api.workspace_dictation
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in ((1363,936),(390,844)):
                ctx=browser.new_context(viewport={"width":w,"height":h},is_mobile=w<500,has_touch=w<500,ignore_https_errors=True,service_workers="block")
                requests=[];outside=[];errors=[];choosers=[]
                def route(r):
                    if not r.request.url.startswith(origin+"/"):outside.append(r.request.url);return r.abort()
                    if any(r.request.url==origin+p for p in ROUTES):requests.append(r.request.url)
                    return r.continue_()
                ctx.route("**/*",route)
                ctx.add_init_script("""window.guestCaptureAttempts=0;
                   if(navigator.mediaDevices)Object.defineProperty(navigator.mediaDevices,"getUserMedia",{configurable:true,value:()=>{window.guestCaptureAttempts++;throw Error("capture forbidden")}})""")
                page=ctx.new_page();page.set_default_timeout(25000);page.on("pageerror",lambda e:errors.append(str(e)));page.on("filechooser",lambda f:choosers.append(f))
                page.on("dialog",lambda dialog:dialog.accept())
                response=page.goto(origin);expect(page).to_have_url(origin+"/chattpg/")
                assert response.headers["permissions-policy"].startswith("microphone=()")
                page.wait_for_function("document.body.dataset.guestSigninRequired==='1' && typeof gatePreviewFeature==='function'")
                modal=page.locator("#info.guest-auth-chooser")
                def gate(click):
                    click()
                    expect(modal).to_be_visible()
                    expect(modal.locator("#dialog-description")).to_contain_text("Sign in to try the free demo")
                    expect(page).to_have_url(origin+"/chattpg/")
                    assert page.evaluate("window.guestCaptureAttempts") ==0 and not choosers and not requests
                    modal.get_by_role("button",name="Close dialog").click()
                    expect(modal).to_be_hidden()
                    # Native dialog.close() hides immediately; the close event
                    # retires the auth chooser and stored unsent draft on the
                    # next event task. Assert completed cleanup before opening
                    # another chooser; do not mistake hidden for cleaned up.
                    page.wait_for_function("()=>sessionStorage.getItem('chattpg.guest-draft.v1')===null && authChooserTrigger===null", timeout=5000)
                gate(lambda:page.locator("#dictate").click())
                gate(lambda:page.locator("#voice").click())
                ordered=[("#attach","Add photos"),("#tools-menu [data-dialog='files']","Add files"),
                         ("#tools-menu [data-dialog='create']","Create image"),("#search-mode","Web search"),
                         ("#tools-menu [data-dialog='research']","Deep research")]
                for selector,title in ordered:
                    page.locator("#more").click()
                    menu=page.locator("#tools-menu")
                    expect(menu.locator(".guest-tools-label,#guest-file-pick:visible,#public-data-use")).to_have_count(0)
                    visible=menu.locator("button:visible,a:visible")
                    expect(visible).to_have_count(5)
                    assert visible.evaluate_all("xs=>xs.map(x=>x.querySelector('span[data-oxygen-text]').textContent)")==[v[1] for v in ordered]
                    item=page.locator(selector)
                    expect(item).to_have_accessible_name(title)
                    expect(item).to_have_accessible_description("Sign in to use this tool")
                    expect(item).to_have_attribute("aria-haspopup","dialog")
                    gate(lambda:item.click())
                    expect(page.locator("#more")).to_be_focused()
                # Removing the duplicate menu link does not remove the user's
                # independent, accessible privacy and data-use information.
                privacy=page.locator(".footer a[data-panel='data-use']")
                expect(privacy).to_be_visible()
                privacy.click()
                expect(page.locator("#panel-title")).to_have_text("How ChatTPG uses guest data")
                assert not requests and not choosers
                page.goto(origin+"/chattpg/")
                draft="Unsent fixture draft, never upload"
                page.locator("#prompt").fill(draft)
                gate(lambda:page.locator("#send").click())
                expect(page.locator("#prompt")).to_have_value(draft)
                assert page.evaluate("sessionStorage.getItem('chattpg.guest-draft.v1')") is None
                # Forge direct guest requests: no body parse/transport/quota.
                for p in ROUTES:
                    denied=ctx.request.post(origin+p,headers={"Origin":origin,"Content-Type":"application/json"},data=b"malformed")
                    assert denied.status==403,p
                assert not calls
                # Legitimate native sign-in transition, with an unsent draft.
                page.locator("#send").click();expect(modal).to_be_visible()
                assert page.evaluate("JSON.parse(sessionStorage.getItem('chattpg.guest-draft.v1')).text")==draft
                auth=ctx.request.post(origin+"/auth/firebase/session",headers={"Origin":origin,"X-Oxygen-Auth":"1"},data={"idToken":"verified-fixture"})
                assert auth.ok,auth.text()
                page.goto(origin);expect(page).to_have_url(origin+"/")
                page.wait_for_function("window.account && chatReady")
                expect(page.locator("#message")).to_have_value(draft)
                assert page.evaluate("sessionStorage.getItem('chattpg.guest-draft.v1')") is None
                assert not calls and not choosers and not outside and not errors,(calls,choosers,outside,errors)
                # Direct old guest route stays blocked even with an auth cookie;
                # signed-in personal/shared routes are distinct.
                assert ctx.request.post(origin+"/v1/text",headers={"Origin":origin},data={}).status==403
                context=page.evaluate("workspaceSessionContext")
                assert (ctx.request.get(origin+"/api/session",headers={"X-Oxygen-Workspace-Context":context})).ok
                legacy=ctx.request.post(origin+"/api/transcribe",headers={"Origin":origin,"X-Oxygen-Workspace-Context":context,
                    "X-Workspace-Dictation":"groq-free-v1","Content-Type":"audio/wav"},data=b"not a recording")
                assert legacy.status==403 and not calls,legacy.text()
                ctx.close();print(f"PASS {w}x{h}: Send/mic/voice/files/search/tools sign-in, no guest provider or quota/capture/file chooser, native login + optional unsent draft restored",flush=True)
            browser.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
