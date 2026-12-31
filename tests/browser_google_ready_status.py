"""Guest-to-dedicated Google UI handoff: no duplicated idle status/provider launch."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from tests.browser_auth_reset import FILES, ORIGIN, ROOT
from backend.guest_static import GuestStatic

BRIDGE = """export function createOxygenFirebaseBridge(){
return {login:async()=>{throw Error('No actual login requested')},signup:async()=>{},googleLogin:async()=>{sessionStorage.setItem("qa:popup-count",String(Number(sessionStorage.getItem("qa:popup-count")||0)+1));throw Error('fixture popup failure')},
cancelVerification:async()=>{},resetPassword:async()=>{}};
}"""

def run():
    expect.set_options(timeout=20000)
    guest=GuestStatic(ROOT/"public-preview-dist"); guest.enable_signup()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height in ((1363,936),(390,844),(320,568)):
            ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=width<500,is_mobile=width<500,service_workers="block")
            denied=[];errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc!="oxygen.example" or r.request.method!="GET":
                    denied.append(u.path);return r.abort()
                if u.path.startswith("/chattpg/"):
                    name=u.path[len("/chattpg/"):] or "index.html"
                    if name in guest.assets:
                        mime,data=guest.assets[name];return r.fulfill(content_type=mime,body=data)
                if u.path=="/auth/firebase/config":
                    return r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True,"googleEnabled":True,"qrEnabled":False})
                if u.path=="/auth/firebase/bridge.mjs":
                    return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path in ("/auth/firebase/art/google-g.png","/auth/firebase/art/apple-black.png","/auth/firebase/art/apple-white.png"):
                    return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art"/u.path.rsplit("/",1)[-1],content_type="image/png")
                if u.path in FILES:
                    mime,data=FILES[u.path];return r.fulfill(content_type=mime,body=data)
                return r.abort()
            ctx.route("**/*",route)
            ctx.add_init_script("window.mockGoogleCalls=0")
            page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(ORIGIN+"/chattpg/")
            page.locator("#demo-account-actions a:visible").first.click()
            modal=page.locator("#info.guest-auth-chooser")
            google=modal.locator('a[data-auth-method="google"]')
            expect(google).to_be_visible()
            google.click()
            expect(page).to_have_url(ORIGIN+"/auth/firebase/login")
            button=page.locator("#google-login")
            expect(button).to_be_focused()
            expect(page.locator("#auth-project")).to_contain_text("not an OpenAI service")
            expect(page.locator("#auth-email")).to_be_hidden()
            assert page.evaluate("window.mockGoogleCalls")==0
            print(width,"idle status:",page.locator("#status").inner_text(),flush=True)
            expect(page.locator("#status")).to_be_empty()
            button.click()
            expect(page).to_have_url(ORIGIN+"/chattpg/")
            expect(modal.locator("#guest-auth-email")).to_be_visible()
            expect(modal.locator("[role=status]")).to_contain_text("Google sign-in was not completed")
            assert page.evaluate("sessionStorage.getItem('qa:popup-count')")=="1"
            expect(modal.locator('a[data-auth-method="google"]')).to_have_text("Continue with Google")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not denied and not errors,(denied,errors)
            ctx.close();print(f"PASS {width}x{height}: guest Google ready state quiet, actual fixture error announced, return to picker",flush=True)
        browser.close()

if __name__=="__main__":run()
