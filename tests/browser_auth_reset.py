"""Reset button on the actual hosted login form, with local-only, simulated Firebase; no email delivery."""
import json, os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
UI=ROOT/"guest/unified-auth-ui"
ORIGIN="https://oxygen.example"
BRIDGE="""import {nativeFirebaseFlow} from '/auth/firebase/flow.mjs';
  export function createOxygenFirebaseBridge(config) {
    return nativeFirebaseFlow({...config,auth:{},sdk:{
      sendPasswordResetEmail:async()=>{window.providerCalls=(window.providerCalls??0)+1;}
    },location:window.location,request:()=>{throw Error('No backend call expected');}});
  }"""
FILES={
  "/auth/firebase/login":("text/html",(UI/"login.html").read_bytes()),
  "/auth/firebase/login.js":("text/javascript",(UI/"login.mjs").read_bytes()),
  "/auth/firebase/flow.mjs":("text/javascript",(UI/"native-firebase-flow.mjs").read_bytes()),
  "/auth/firebase/bridge.mjs":("text/javascript",BRIDGE),
  "/auth/firebase/config":("application/json",json.dumps({"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True})),
  "/login.css":("text/css",(ROOT/"web/css/login.css").read_bytes())
}

def run():
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),args=["--no-sandbox"])
        for width in (390,1280):
            context=browser.new_context(viewport={"width":width,"height":850},service_workers="block")
            def route(r):
                u=urlsplit(r.request.url)
                if u.scheme=="https" and u.netloc=="oxygen.example" and u.path in FILES:
                    mime,data=FILES[u.path]
                    return r.fulfill(content_type=mime,body=data)
                return r.abort()
            context.route("**/*",route)
            page=context.new_page()
            page.clock.install()
            page.goto(ORIGIN+"/auth/firebase/login")
            btn=page.locator("#reset-password")
            expect(page.locator("#auth-email")).to_be_visible()
            expect(btn).to_be_hidden()
            # All three entries use the same real email control. Focus must be
            # visible in both palettes without drawing a detached second ring.
            for theme in ("light","dark"):
                page.evaluate("(t)=>localStorage.setItem('oxygen-preview-theme',t)",theme)
                for mode in ("login","signup","reset"):
                    if mode=="reset":
                        page.evaluate("""()=>sessionStorage.setItem('oxygen.auth.method.v1',JSON.stringify({
                          method:'reset',signup:false,expiresAt:Date.now()+60000}))""")
                    target=ORIGIN+"/auth/firebase/login"+("#signup" if mode=="signup" else "#reset" if mode=="reset" else "")
                    # Enter from a fresh document, not a same-page hash switch.
                    # Hash switches deliberately clear stale sign-in markers.
                    page.goto("about:blank");page.goto(target)
                    expect(page.locator("#auth-form")).to_be_visible()
                    if mode=="reset":
                        expect(page.locator("#status")).to_contain_text("request a reset link")
                        expect(btn).to_be_visible()
                    else:
                        expect(btn).to_be_hidden()
                    if mode=="signup":
                        expect(page.locator("#auth-title")).to_have_text("Log in or sign up to ChatTPG")
                    expect(page.locator("html")).to_have_attribute("data-auth-theme",theme)
                    email=page.locator("#auth-email")
                    page.locator(".auth-brand a").focus();email.hover()
                    expect(email).to_have_css("outline-style","none")
                    email.focus();expect(email).to_be_focused()
                    expect(email).to_have_css("border-top-width","1px")
                    expect(email).to_have_css("outline-style","none")
                    expect(email).to_have_css("border-top-color","rgb(32, 32, 32)" if theme=="light" else "rgb(245, 245, 245)")
                    expect(email).to_have_css("box-shadow","none")
                    page.emulate_media(forced_colors="active");expect(email).to_have_css("outline-style","solid");expect(email).to_have_css("outline-width","2px")
                    page.emulate_media(forced_colors="none");expect(email).to_have_css("outline-style","none")
                    expect(page.locator("#auth-project")).to_contain_text("ChatTPG is independent")
                    if os.getenv("CHATTPG_FOCUS_EVIDENCE") and mode=="login":
                        page.screenshot(path=str(Path(os.environ["CHATTPG_FOCUS_EVIDENCE"])/f"email-focus-{width}-{theme}.png"))
                    assert page.evaluate("window.providerCalls??0")==0
            page.get_by_label("Email address").fill("synthetic@example.test")
            btn.click()
            expect(btn).to_be_visible()
            expect(btn).to_be_disabled()
            expect(btn).to_contain_text("Request again in")
            expect(page.locator("#status")).to_have_text("If an account matches, check your inbox for a reset link.")
            page.clock.fast_forward(61_000)
            expect(btn).to_be_enabled()
            expect(btn).to_have_text("Send reset link")
            assert page.evaluate("window.providerCalls")==1
            context.close()
        browser.close()

if __name__=="__main__":
    run()
    print("PASS: reset stays visible with cooldown and re-enables at 390px and 1280px; synthetic provider.")
