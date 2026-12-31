"""Explicit guest Google selection, fixed first-party hop, reviewed SDK mode.
No actual provider sign-in, accounts or credentials are used.
"""
import os,time
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES,ORIGIN,ROOT
APP=ORIGIN+"/chattpg/"
LOGIN=ORIGIN+"/auth/firebase/login"
BRIDGE=r"""export function createOxygenFirebaseBridge(cfg){
 return {googleLogin:async()=>{window.modeLog.push("popup");sessionStorage.setItem("qa:provider-mode","popup");throw Error("fixture popup")},
  ...(cfg.googleRedirectEnabled?{hasGoogleRedirect:()=>false,startGoogleRedirect:async()=>{window.modeLog.push("same-tab");sessionStorage.setItem("qa:provider-mode","same-tab");await new Promise(resolve=>window.releaseGoogle=resolve);throw Error("fixture reviewed redirect")}}:{}),
  signup:async()=>{throw Error("no credentials in handoff fixture")},cancelVerification:async()=>{}};
}"""
def run():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for reviewed,signup in [(True,False),(True,True),(False,False)]:
            ctx=browser.new_context(service_workers="block");errors=[];off=[]
            cfg=dict(enabled=True,expectedOrigin=ORIGIN,signupEnabled=True,googleEnabled=True,
                googleRedirectEnabled=reviewed,qrEnabled=True)
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc!="oxygen.example" or r.request.method!="GET":
                    off.append(u.netloc);return r.abort()
                if u.path.startswith("/chattpg/"):
                    leaf=u.path[len("/chattpg/"):] or "index.html"
                    if leaf in guest.assets:
                        mime,payload=guest.assets[leaf]
                        return r.fulfill(content_type=mime,body=payload,headers={"referrer-policy":"no-referrer"})
                if u.path=="/auth/firebase/config":return r.fulfill(json=cfg)
                if u.path=="/auth/firebase/remember-google.mjs":
                    return r.fulfill(path=ROOT/"guest/unified-auth-ui/remember-google.mjs",content_type="text/javascript")
                if u.path=="/auth/firebase/bridge.mjs":
                    return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path in ("/auth/firebase/art/google-g.png","/auth/firebase/art/apple-black.png","/auth/firebase/art/apple-white.png"):
                    return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art"/u.path.rsplit("/",1)[-1],content_type="image/png")
                if u.path in FILES:
                    mime,data=FILES[u.path];return r.fulfill(content_type=mime,body=data)
                return r.abort()
            ctx.route("**/*",route);ctx.add_init_script("window.modeLog=[]")
            p=ctx.new_page();p.on("pageerror",lambda err:errors.append(str(err)))
            p.goto(APP);p.locator("#demo-account-actions a[href$='#signup']" if signup else "#demo-account-actions a:visible").first.click()
            expect(p.locator("#info.guest-auth-chooser")).to_be_visible()
            p.locator("#guest-auth-email").fill("unsent@example.test")
            p.locator('#info a[data-auth-method="google"]').click()
            expect(p).to_have_url(LOGIN+("#signup" if signup else ""))
            assert p.evaluate("sessionStorage.getItem('oxygen.auth.email-handoff.v1')") is None
            assert "unsent@example.test" not in p.url
            if reviewed:
                p.wait_for_function("window.modeLog.join(',')==='same-tab'")
                assert p.evaluate("document.referrer")==ORIGIN+"/"
                assert p.evaluate("sessionStorage.getItem('oxygen.auth.google-handoff.v1')") is None
                expect(p.locator("#auth-form")).to_be_hidden()
                expect(p.locator("#status")).to_contain_text("Opening Google in this tab")
                p.evaluate("window.releaseGoogle()")
            else:
                expect(p.locator("#google-login")).to_be_visible()
                assert p.evaluate("modeLog")==[]
                expect(p.get_by_label("ChatTPG password",exact=True)).to_be_hidden()
                expect(p.locator("#auth-email")).to_be_hidden()
                expect(p.locator("#qr-login")).to_be_hidden()
                expect(p.get_by_role("link",name="Back to sign-in options")).to_be_visible()
                p.locator("#google-login").click()
            expect(p).to_have_url(APP);modal=p.locator("#info.guest-auth-chooser");expect(modal).to_be_visible()
            expect(modal.locator('[role="status"]')).to_contain_text("Google sign-in was not completed")
            expect(modal.locator('a[data-auth-method="google"]')).to_have_text("Continue with Google")
            assert p.evaluate("sessionStorage.getItem('qa:provider-mode')")==("same-tab" if reviewed else "popup")
            assert p.evaluate("modeLog")==[]
            expect(p.locator("#dialog-title")).to_have_text("Log in or sign up to ChatTPG")
            expect(p.locator("#guest-auth-email")).to_have_value("")
            p.keyboard.press("Escape")
            # A direct URL/reload cannot replay the earlier provider choice.
            p.goto(LOGIN+("#signup" if signup else ""));expect(p.locator("#google-login")).to_be_visible()
            expect(p.locator("#auth-email")).to_be_visible();expect(p.locator("#auth-password")).to_be_hidden()
            assert p.evaluate("modeLog")==[]
            p.reload();expect(p.locator("#auth-email")).to_be_visible();assert p.evaluate("modeLog")==[]
            # Even a fresh UI hint without a distinct handoff may never auto-start.
            p.goto(APP)
            p.evaluate("""sessionStorage.setItem('oxygen.auth.method.v1',JSON.stringify({method:'google',signup:false,expiresAt:Date.now()+60000}))""")
            p.goto(LOGIN,referer=ORIGIN+"/")
            expect(p.locator("#google-login")).to_be_visible()
            assert p.evaluate("modeLog")==[]
            if reviewed and not signup:
                for issued,flag,ref,query in [
                    (-16000,False,ORIGIN+"/",""),(10000,False,ORIGIN+"/",""),
                    (0,True,ORIGIN+"/",""),(0,False,"https://unrelated.test/",""),
                    (0,False,ORIGIN+"/","?unexpected=1")]:
                    p.goto(APP)
                    p.evaluate("""([offset,flag])=>{
                      sessionStorage.setItem('oxygen.auth.method.v1',JSON.stringify({method:'google',signup:false,expiresAt:Date.now()+60000}));
                      sessionStorage.setItem('oxygen.auth.google-handoff.v1',JSON.stringify({issuedAt:Date.now()+offset,signup:flag}));
                    }""",[issued,flag])
                    p.goto(LOGIN+query,referer=ref)
                    expect(p.locator("#google-login")).to_be_visible()
                    assert p.evaluate("modeLog")==[],(issued,flag,ref,query)
                    assert p.evaluate("sessionStorage.getItem('oxygen.auth.google-handoff.v1')") is None
                print("PASS stale/future, mismatched intent, wrong referrer and query cannot launch",flush=True)
                # Explicit Settings opt-in then a synthetic verified callback
                # (Node guard independently tests that real server success is required).
                p.goto(APP+"#?panel=settings")
                toggle=p.locator("#guest-remember-google")
                expect(toggle).to_have_attribute("aria-pressed","false")
                toggle.click();expect(toggle).to_have_attribute("aria-pressed","true")
                assert p.evaluate("""async()=>{const m=await import('/auth/firebase/remember-google.mjs');return m.rememberVerifiedGoogle(sessionStorage,'remembered@example.test');}""")
                assert not p.evaluate("JSON.stringify(Object.values(sessionStorage)).includes('remembered@example.test')")
                p.goto(APP);p.locator("#demo-account-actions a:visible").first.click()
                modal=p.locator("#info.guest-auth-chooser");field=modal.get_by_label("Email address")
                field.fill("unknown@gmail.com")
                expect(modal.get_by_role("button",name="Continue with email",exact=True)).to_be_enabled()
                assert p.evaluate("modeLog")==[]
                field.fill("remembered@example.test")
                action=modal.get_by_role("button",name="Continue with Google for this email",exact=True)
                expect(action).to_be_visible();expect(action).to_be_enabled()
                assert p.evaluate("modeLog")==[]
                action.click()
                expect(p).to_have_url(LOGIN)
                p.wait_for_function("window.modeLog.join(',')==='same-tab'")
                assert not p.evaluate("JSON.stringify(Object.values(sessionStorage)).includes('remembered@example.test')")
                assert p.evaluate("sessionStorage.getItem('oxygen.auth.email-handoff.v1')") is None
                p.evaluate("window.releaseGoogle()");expect(p).to_have_url(APP);expect(modal).to_be_visible()
                expect(modal.locator('a[data-auth-method="google"]')).to_have_text("Continue with Google")
                expect(modal.locator('[role="status"]')).to_contain_text("Google sign-in was not completed")
                p.keyboard.press("Escape")
                p.goto(APP+"#?panel=settings");expect(toggle).to_have_attribute("aria-pressed","true")
                toggle.click();expect(toggle).to_have_attribute("aria-pressed","false")
                p.goto(APP);p.locator("#demo-account-actions a:visible").first.click();field.fill("remembered@example.test")
                expect(modal.get_by_role("button",name="Continue with email",exact=True)).to_be_enabled()
                expect(modal.get_by_role("button",name="Continue with Google for this email",exact=True)).to_have_count(0)
                assert p.evaluate("modeLog")==[]
                print("PASS opted-in verified same-tab Google hint, explicit provider action, no raw address, forget and unknown Gmail fallback",flush=True)
            assert not errors and not off,(errors,off)
            ctx.close();print("PASS explicit Google handoff" if reviewed else "PASS no automatic popup without reviewed same-tab mode", "signup" if signup else "login",flush=True)
        browser.close()
if __name__=="__main__":run()
