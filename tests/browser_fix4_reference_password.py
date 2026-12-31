"""Fix4 precise visual/interaction acceptance; offline intercepted assets only."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright
from tests.browser_auth_reset import FILES, ORIGIN

LOGIN=ORIGIN+"/auth/firebase/login"
BRIDGE="""export function createOxygenFirebaseBridge(){return {
  login:async()=>{window.unexpected++;throw Error("fixture");},
  signup:async()=>{window.unexpected++;throw Error("fixture");},
  resetPassword:async()=>{window.unexpected++;throw Error("fixture");},
  cancelVerification:async()=>{}
};}"""

def run():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"))
        for width,height in ((320,568),(390,844),(1363,936)):
            for theme in ("light","dark"):
                context=browser.new_context(viewport={"width":width,"height":height},
                    color_scheme=theme,service_workers="block",has_touch=width<500,is_mobile=width<500)
                denied=[]
                def route(r):
                    u=urlsplit(r.request.url)
                    if r.request.method!="GET" or u.netloc!=urlsplit(ORIGIN).netloc:
                        denied.append((r.request.method,u.netloc));return r.abort()
                    if u.path=="/auth/firebase/bridge.mjs":
                        return r.fulfill(content_type="text/javascript",body=BRIDGE)
                    if u.path in FILES:
                        mime,body=FILES[u.path];return r.fulfill(content_type=mime,body=body)
                    if u.path.startswith("/auth/firebase/art/"):
                        art=Path(__file__).resolve().parents[1]/"guest/unified-auth-ui/provider-art"/u.path.rsplit("/",1)[-1]
                        if art.name in ("apple-black.png","apple-white.png","google-g.png"):
                            return r.fulfill(path=art,content_type="image/png")
                    return r.abort()
                context.route("**/*",route)
                context.add_init_script("window.unexpected=0; localStorage.setItem('oxygen-preview-theme',"+repr(theme)+")")
                page=context.new_page();page.set_default_timeout(18000)
                page.goto(LOGIN+"#signup",wait_until="domcontentloaded")
                email=page.get_by_label("Email address",exact=True);password=page.get_by_label("ChatTPG password",exact=True)
                expect(email).to_be_visible(timeout=15000)
                expect(password).to_be_hidden()
                email.fill("synthetic@example.test")
                page.get_by_role("button",name="Continue with email",exact=True).click()
                expect(page.get_by_role("heading",name="Create a password",exact=True)).to_be_visible()
                expect(email).not_to_be_editable();expect(password).to_be_focused()
                expect(page.locator("#auth-project")).to_contain_text("ChatTPG is independent, not an OpenAI service.")
                for selector in ("#create-account","#return-login","#reset-password",".auth-email-provider-note"):
                    expect(page.locator(selector)).to_be_hidden()
                expect(page.locator("input[autocomplete=one-time-code]:visible")).to_have_count(0)
                expect(page.get_by_role("button",name="Use an email code (existing accounts)",exact=True)).to_have_count(0)
                expect(page.locator(".auth-code-divider")).to_have_count(0)
                submit=page.locator("#auth-form button[type=submit]")
                for control in (email,password,submit):
                    expect(control).to_have_css("border-radius","999px")
                    bounds=control.bounding_box();assert bounds["height"]>=44
                    assert bounds["x"]>=0 and bounds["x"]+bounds["width"]<=width
                label=page.locator('label[for=auth-password]')
                focus_label=label.bounding_box()["y"]
                page.locator(".auth-brand a").focus()
                expect(password).not_to_be_focused()
                assert label.bounding_box()["y"]>focus_label+10
                password.focus();expect(password).to_have_css("outline-style","none")
                expect(password).to_have_css("border-top-width","1px")
                expect(password).to_have_css("border-top-color","rgb(32, 32, 32)" if theme=="light" else "rgb(245, 245, 245)")
                password.fill("fixture-pass")
                page.locator(".auth-brand a").focus()
                assert abs(label.bounding_box()["y"]-focus_label)<=2
                page.get_by_role("button",name="Edit email").click()
                expect(email).to_be_editable();expect(email).to_be_focused()
                expect(password).to_have_value("");expect(password).to_be_visible()
                email.fill("changed@example.test")
                page.get_by_role("button",name="Done editing email").click()
                expect(email).not_to_be_editable();expect(password).to_be_focused()
                assert email.input_value()=="changed@example.test"
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                assert page.evaluate("window.unexpected")==0 and not denied
                if width>=500:
                    page.mouse.move(1,1)
                    initial=submit.evaluate("e=>getComputedStyle(e).backgroundColor")
                    submit.hover()
                    assert submit.evaluate("e=>e.matches(':hover')")
                    assert submit.evaluate("e=>getComputedStyle(e).backgroundColor")!=initial
                    page.mouse.move(1,1)
                output=os.environ.get("FIX4_VISUAL_PATH")
                if output:
                    page.screenshot(path=str(Path(output)/f"fix4-create-password-{width}-{theme}.png"),full_page=True)
                context.close()
                print(f"PASS password UI {width}x{height} {theme}: rounded fields, Edit in place, floating labels, no network auth",flush=True)
        browser.close()


if __name__=="__main__":run()
