"""Signed-in production entrypoint: transient status ownership and truthful plugin loading."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import Quiet, MEDIA, ready

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for width,height in [(1363,936),(390,844),(320,568)]:
                mobile=width<=672
                ctx=browser.new_context(viewport=dict(width=width,height=height),is_mobile=mobile,has_touch=mobile,service_workers="block")
                external=[];errors=[]
                def route(r):
                    if not r.request.url.startswith(origin+"/"):
                        external.append(r.request.url);return r.abort()
                    return r.continue_()
                ctx.route("**/*",route);ctx.add_init_script(MEDIA)
                result=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Status fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(17)})
                assert result.ok
                p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin,wait_until="domcontentloaded")
                p.set_default_timeout(60000)
                try:
                    p.wait_for_function("()=>window.account && !input.disabled && micConfig?.ready && profile?.name",timeout=60000)
                except Exception as exc:
                    raise AssertionError(f"Signed-in boot did not finish; page errors={errors}") from exc
                l=p.locator;act=(lambda el:el.tap()) if mobile else (lambda el:el.click())
                def nav(selector):
                    if mobile:act(l("#sidebar-toggle"))
                    act(l(selector))
                expect(l("#new-chat-btn")).to_have_attribute("aria-current","page")
                nav("#dot-mode-btn");ready(p,"activeThreadId==='dot' && !input.disabled")
                expect(l("#dot-mode-btn")).to_have_attribute("aria-current","page")
                expect(l("#sidebar .sidebar-nav [aria-current=page]")).to_have_count(1)
                p.evaluate("""()=>{
                    const original=request;
                    request=async(path,opts)=>{
                        if(path==='/api/mic' && fx.deferMic){fx.deferMic=false;return new Promise(resolve=>fx.finishMic=resolve);}
                        if(path==='/api/settings?scope=plugins' && fx.deferSettings){fx.deferSettings=false;return new Promise((resolve,reject)=>{fx.settingsResolve=resolve;fx.settingsReject=reject;});}
                        return original(path,opts);
                    }
                    micConfig=null;fx.deferMic=true;
                }""")
                act(l("#call-open"));ready(p,"typeof fx.finishMic==='function'")
                expect(l("#turn-status")).to_have_text("Checking microphone…")
                act(l("#call-open"))
                expect(l("#turn-status")).to_be_empty()
                p.evaluate("fx.finishMic({ready:true,test:true,message:'Synthetic mic'})")
                ready(p,"micConfig?.ready");assert p.evaluate("activeCall===null")
                p.evaluate("micConfig=null;fx.deferMic=true;delete fx.finishMic;fx.deferSettings=true")
                act(l("#call-open"));ready(p,"typeof fx.finishMic==='function'")
                nav("#sidebar-plugins-btn");expect(l("#plugins-view")).to_be_visible()
                expect(l("#plugins-directory-grid")).to_contain_text("Checking workspace tools")
                expect(l("#sidebar-plugins-btn")).to_have_attribute("aria-current","page")
                expect(l("#sidebar .sidebar-nav [aria-current=page]")).to_have_count(1)
                ready(p,"pendingCallSetup===null && typeof fx.settingsReject==='function'")
                p.evaluate("fx.settingsReject(Error('Synthetic outage'))")
                expect(l("#plugins-directory-grid")).to_contain_text("Could not check workspace tools.")
                act(l("#plugins-directory-grid").get_by_role("button",name="Retry",exact=True))
                expect(l("#plugins-directory-grid")).not_to_contain_text("Could not check workspace tools.")
                ready(p,"pluginCatalogState==='ready'")
                expect(l("#turn-status")).to_be_empty()
                if mobile:act(l("#plugins-view-back"))
                else:nav("#dot-mode-btn")
                expect(l("#turn-status")).to_be_empty()
                expect(l("#dot-mode-btn")).to_have_attribute("aria-current","page")
                expect(l("#sidebar .sidebar-nav [aria-current=page]")).to_have_count(1)
                p.evaluate("fx.finishMic({ready:true,test:true,message:'Synthetic mic'})")
                ready(p,"micConfig?.ready");assert p.evaluate("activeCall===null")
                assert not errors,errors
                # All outside requests, including provider and publisher calls, are blocked.
                print(f"PASS {width}x{height} status lifecycle; external requests blocked={len(external)}",flush=True)
                ctx.close()
            browser.close()
        finally:server.shutdown()
if __name__=="__main__":run()
