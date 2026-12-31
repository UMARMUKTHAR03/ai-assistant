"""Email-only auth gate must not imply non-working alternative sign-in."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from tests.browser_auth_reset import FILES, ORIGIN, ROOT
from backend.guest_static import GuestStatic

BRIDGE = """export function createOxygenFirebaseBridge(){
return {login:async()=>{throw Error('No actual login requested')},signup:async()=>{},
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
                    return r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True,"googleEnabled":False,"qrEnabled":False})
                if u.path=="/auth/firebase/bridge.mjs":
                    return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path in ("/auth/firebase/art/google-g.png","/auth/firebase/art/apple-black.png","/auth/firebase/art/apple-white.png"):
                    return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art"/u.path.rsplit("/",1)[-1],content_type="image/png")
                if u.path in FILES:
                    mime,data=FILES[u.path];return r.fulfill(content_type=mime,body=data)
                return r.abort()
            ctx.route("**/*",route)
            page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
            page.goto(ORIGIN+"/auth/firebase/login")
            expect(page.locator("#auth-form")).to_be_visible()
            expect(page.locator("#auth-email")).to_be_visible()
            print(width, page.locator(".auth-divider").is_visible(), page.locator("#auth-provider-availability").is_visible(),flush=True)
            assert not page.locator(".auth-divider").is_visible(), "OR separates unavailable information from sole sign-in action"
            expect(page.locator("#auth-email-mode")).to_be_hidden()
            for provider in ("apple","phone"):
                expect(page.locator("#"+provider+"-unavailable")).to_be_visible()
            expect(page.locator("#google-login")).to_be_hidden()
            expect(page.locator("#qr-login")).to_be_hidden()
            page.locator("#auth-email").fill("fixture@example.test")
            page.get_by_role("button",name="Continue with email",exact=True).click()
            expect(page.locator("#auth-password")).to_be_focused()
            expect(page.locator("#auth-password-help")).to_be_visible()
            expect(page.locator("#status")).to_be_empty()
            page.get_by_role("button",name="Edit email").click()
            expect(page.locator("#auth-email")).to_be_focused()
            expect(page.locator(".auth-divider")).to_be_hidden()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not denied and not errors,(denied,errors)
            ctx.close();print(f"PASS {width}x{height}: sole supported email path, informational unavailable rows, password warning and editing",flush=True)
        browser.close()

if __name__=="__main__":run()
