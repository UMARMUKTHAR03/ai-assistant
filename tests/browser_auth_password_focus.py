"""Actual auth controls: keyboard activation never moves focus into a password.
All routes and credentials are fixture-only. No provider session or submission.
"""
import os
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES, ORIGIN, ROOT

APP = ORIGIN + "/chattpg/"
LOGIN = ORIGIN + "/auth/firebase/login"
ADDRESS = "keyboard-fixture@example.test"
PASSWORD = "fixture-only-password"
BRIDGE = """export function createOxygenFirebaseBridge(){
const unexpected=async()=>{window.providerCalls++;throw Error('Unexpected provider action in keyboard fixture')};
return {login:unexpected,signup:unexpected,resetPassword:unexpected,
  googleLogin:unexpected,cancelVerification:unexpected};
}"""
SIZES = ((320, 568), (390, 844), (667, 375), (1363, 936))


def run(sizes=SIZES, themes=("light", "dark"), both_modes=True, modal=True):
    guest = GuestStatic(ROOT / "public-preview-dist")
    guest.enable_signup()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width, height in sizes:
            for theme in themes:
                mobile = width < 500 or height < 500
                ctx = browser.new_context(viewport={"width": width, "height": height},
                                          is_mobile=mobile, has_touch=mobile,
                                          color_scheme=theme, service_workers="block")
                unexpected = []
                errors = []
                def route(r):
                    u = urlsplit(r.request.url)
                    if (u.scheme, u.netloc) != ("https", "oxygen.example") or r.request.method != "GET":
                        unexpected.append((r.request.method, u.path)); return r.abort()
                    assert ADDRESS not in r.request.url and PASSWORD not in r.request.url
                    if u.path.startswith("/chattpg/"):
                        key = u.path[len("/chattpg/"):] or "index.html"
                        if key in guest.assets:
                            mime, data = guest.assets[key]
                            return r.fulfill(content_type=mime, body=data,
                                             headers={"referrer-policy": "no-referrer"})
                    if u.path == "/auth/firebase/config":
                        return r.fulfill(json={"enabled": True, "expectedOrigin": ORIGIN,
                                               "signupEnabled": True, "googleEnabled": True})
                    if u.path == "/auth/firebase/bridge.mjs":
                        return r.fulfill(content_type="text/javascript", body=BRIDGE)
                    if u.path.startswith("/auth/firebase/art/"):
                        art = ROOT / "guest/unified-auth-ui/provider-art"
                        file = (art / u.path.removeprefix("/auth/firebase/art/")).resolve()
                        if file.is_relative_to(art.resolve()) and file.is_file():
                            return r.fulfill(path=file, content_type="image/png")
                    if u.path in FILES:
                        mime, data = FILES[u.path]
                        return r.fulfill(content_type=mime, body=data)
                    return r.abort()
                ctx.route("**/*", route)
                ctx.add_init_script(f"localStorage.setItem('oxygen-preview-theme',{theme!r});window.providerCalls=0")
                p = ctx.new_page()
                p.set_default_timeout(16000)
                p.on("pageerror", lambda err: errors.append(str(err)))
                for signup in ((False, True) if both_modes else (False,)):
                    for entry in (("standalone", "guest modal") if modal else ("standalone",)):
                        url = LOGIN + ("#signup" if signup else "")
                        if entry == "standalone":
                            p.goto(url)
                            email = p.locator("#auth-email")
                            expect(email).to_be_visible()
                            email.fill(ADDRESS)
                            p.get_by_role("button", name="Continue with email", exact=True).click()
                        else:
                            p.goto(APP)
                            if signup and width <= 420:
                                p.locator("#open-sidebar").click()
                                trigger = p.locator("#mobile-home-signup")
                            else:
                                trigger = p.locator("#demo-account-actions a[href$='#signup']" if signup else "#demo-account-actions a:visible").first
                            trigger.click()
                            dlg = p.locator("#info.guest-auth-chooser")
                            expect(dlg).to_be_visible()
                            # The guest modal is deliberately address-only.
                            assert dlg.locator("input[type=password]").count() == 0
                            dlg.locator("#guest-auth-email").fill(ADDRESS)
                            dlg.get_by_role("button", name="Continue with email").click()
                        expect(p).to_have_url(url)
                        expect(p.locator("html")).to_have_attribute("data-auth-theme", theme)
                        pwd = p.locator("#auth-password")
                        toggle = p.locator("#auth-password-toggle")
                        submit = p.locator("#auth-form button[type=submit]")
                        expect(pwd).to_be_focused()
                        expect(pwd).to_have_css("outline-style","none")
                        expect(pwd).to_have_css("border-top-width","1px")
                        expect(pwd).to_have_css("border-top-color","rgb(32, 32, 32)" if theme=="light" else "rgb(245, 245, 245)")
                        expect(p.locator("#auth-project")).to_have_text("ChatTPG is independent, not an OpenAI service.")
                        expect(p.locator("#auth-project a")).to_have_accessible_name("About ChatTPG (opens in a new tab)")
                        expect(p.locator("#auth-password-help")).to_contain_text("Do not enter a password from another service.")
                        expect(p.locator("#auth-password-help")).to_be_hidden()
                        toggle.hover()
                        expect(toggle).to_have_css("background-color","rgba(0, 0, 0, 0)")
                        expect(toggle).to_have_accessible_name("Show password")
                        expect(toggle).to_have_attribute("aria-controls", "auth-password")
                        assert toggle.bounding_box()["width"] >= 44 and toggle.bounding_box()["height"] >= 44
                        pwd.fill(PASSWORD)
                        p.keyboard.press("Tab")
                        expect(toggle).to_be_focused()
                        for key, revealed in (("Enter", True), ("Space", False), ("Space", True), ("Enter", False)):
                            # Use keyboard on the current focus, not locator.press
                            # (which would auto-refocus the toggle and mask the regression).
                            p.keyboard.press(key)
                            expect(toggle).to_be_focused(timeout=2000)
                            expect(pwd).to_have_attribute("type", "text" if revealed else "password")
                            expect(toggle).to_have_attribute("aria-pressed", "true" if revealed else "false")
                            expect(toggle).to_have_accessible_name("Hide password" if revealed else "Show password")
                            expect(pwd).to_have_value(PASSWORD)
                        p.keyboard.press("Shift+Tab")
                        expect(pwd).to_be_focused()
                        p.keyboard.press("Tab")
                        expect(toggle).to_be_focused()
                        p.keyboard.press("Tab")
                        expect(submit).to_be_focused()
                        toggle.click()
                        expect(pwd).to_have_attribute("type", "text")
                        toggle.click()
                        expect(pwd).to_have_attribute("type", "password")
                        expect(pwd).to_have_value(PASSWORD)
                        assert p.evaluate("window.providerCalls") == 0
                        assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
                        assert not unexpected and not errors, (unexpected, errors)
                        print(f"PASS {width}x{height} {theme} {'signup' if signup else 'login'} {entry}: keyboard focus, value, reveal/hide, no provider call", flush=True)
                ctx.close()
        browser.close()


if __name__ == "__main__":
    run()
