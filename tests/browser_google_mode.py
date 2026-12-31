"""Google mode must reflect the reviewed SDK capability, never a guest URL or account hint."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from tests.browser_auth_reset import FILES, ORIGIN
def run():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"))
        for same_tab in (False,True):
            ctx=browser.new_context(service_workers="block")
            calls=[]
            def route(req):
                u=urlsplit(req.request.url)
                if req.request.method!="GET" or u.netloc!="oxygen.example": return req.abort()
                if u.path=="/auth/firebase/bridge.mjs":
                    stub="export function createOxygenFirebaseBridge(){return {googleLogin:async()=>{window.modeLog.push('popup');sessionStorage.setItem('qa:mode-log',JSON.stringify([...JSON.parse(sessionStorage.getItem('qa:mode-log')||'[]'),'popup']));throw Error('fixture');},"+("hasGoogleRedirect:()=>false,startGoogleRedirect:async()=>{window.modeLog.push('same-tab');sessionStorage.setItem('qa:mode-log',JSON.stringify([...JSON.parse(sessionStorage.getItem('qa:mode-log')||'[]'),'same-tab']));throw Error('fixture');}," if same_tab else "")+"cancelVerification:async()=>{}}}"
                    return req.fulfill(content_type="text/javascript",body=stub)
                if u.path in FILES:
                    mime,data=FILES[u.path];return req.fulfill(content_type=mime,body=data)
                return req.abort()
            ctx.route("**/*",route)
            page=ctx.new_page();page.add_init_script("window.modeLog=[]")
            page.goto(ORIGIN+"/auth/firebase/login")
            google=page.locator("#google-login")
            expect(google).to_have_attribute("aria-description","Google opens in this tab." if same_tab else "Google opens in a separate window.")
            assert page.evaluate("modeLog")==[]
            route_mode="same-tab" if same_tab else "popup"
            for attempt in (1,2):
                google.click()
                expect(page.locator("#auth-email")).to_be_visible()
                expect(page.locator("#status")).to_contain_text("Google sign-in was not completed")
                expect(google).to_have_text("Continue with Google")
                expect(google).to_have_attribute("aria-description","Google opens in this tab." if same_tab else "Google opens in a separate window.")
                expect(google).to_be_enabled()
                assert page.evaluate("()=>JSON.parse(sessionStorage.getItem('qa:mode-log'))")==[route_mode]*attempt
                assert page.evaluate("modeLog")==[] # no automatic retry on normal gate return
            ctx.close()
            print("PASS reviewed same-tab and retry" if same_tab else "PASS popup-only default",flush=True)
        browser.close()
if __name__=="__main__":run()
