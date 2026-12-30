"""Common initial chooser, distinct intent, deferred recovery and own-site policies."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES, ORIGIN, ROOT

APP = ORIGIN + "/chattpg/"
LOGIN = ORIGIN + "/auth/firebase/login"
BRIDGE = """export function createOxygenFirebaseBridge(config) {
  return {
    login: async () => { throw Error("fixture login not called"); },
    ...(config.signupEnabled === true ? {signup: async () => { throw Error("fixture signup not called"); }} : {}),
    resetPassword: async () => { throw Error("automatic reset must not run"); },
    cancelVerification: async () => {}
  };
}"""


def run():
    guest = GuestStatic(ROOT / "public-preview-dist")
    guest.enable_signup()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width, height in ((1440, 900), (390, 844), (320, 568)):
            touch = width < 500
            ctx = browser.new_context(
                viewport={"width": width, "height": height},
                is_mobile=touch,
                has_touch=touch,
                service_workers="block",
            )
            denied = []
            posts = []
            errors = []

            def route(r):
                u = urlsplit(r.request.url)
                if u.netloc != "oxygen.example":
                    denied.append(u.netloc + u.path)
                    return r.abort()
                if r.request.method != "GET":
                    posts.append(u.path)
                    return r.abort()
                if u.path.startswith("/chattpg/"):
                    key = u.path[len("/chattpg/"):] or "index.html"
                    if key in guest.assets:
                        mime, data = guest.assets[key]
                        return r.fulfill(content_type=mime, body=data, headers={"referrer-policy": "no-referrer"})
                if u.path == "/auth/firebase/config":
                    return r.fulfill(json={
                        "enabled": True,
                        "expectedOrigin": ORIGIN,
                        "signupEnabled": True,
                        "googleEnabled": True,
                        "qrEnabled": True,
                    })
                if u.path.startswith("/auth/firebase/art/"):
                    art_file = (ROOT / "guest/unified-auth-ui/provider-art" / u.path.removeprefix("/auth/firebase/art/")).resolve()
                    if art_file.is_relative_to((ROOT / "guest/unified-auth-ui/provider-art").resolve()) and art_file.is_file():
                        return r.fulfill(path=str(art_file), content_type="image/png")
                if u.path == "/auth/firebase/bridge.mjs":
                    return r.fulfill(content_type="text/javascript", body=BRIDGE)
                if u.path in FILES:
                    mime, data = FILES[u.path]
                    return r.fulfill(content_type=mime, body=data)
                denied.append(u.path)
                return r.abort()

            ctx.route("**/*", route)
            page = ctx.new_page()
            page.set_default_timeout(18000)
            page.on("pageerror", lambda err: errors.append(str(err)))
            page.goto(APP)
            login_btn = page.locator("#demo-account-actions a[href='/auth/firebase/login']")
            dialog = page.locator("#info.guest-auth-chooser")

            signup_btn = page.locator("#mobile-home-signup" if width <= 420 else "#demo-account-actions a[href$='#signup']")

            def open_signup():
                if width <= 420 and not signup_btn.is_visible():
                    page.locator("#open-sidebar").click()
                signup_btn.click()

            def initial(signup):
                expect(dialog).to_be_visible()
                expect(dialog.locator("#guest-auth-email")).to_be_visible()
                expect(dialog.locator("#dialog-title")).to_have_text("Log in or sign up to ChatTPG")
                expect(dialog.locator("#dialog-description")).to_have_text("ChatTPG is independent, not an OpenAI service.")
                expect(dialog.locator("#guest-auth-email")).to_have_value("")
                expect(dialog.locator(".guest-email-continue")).to_have_text("Continue")
                expect(dialog.locator(".guest-email-divider")).to_have_text("OR")
                expect(dialog.locator("#auth-modal-footer,#auth-modal-links,.auth-method-back")).to_have_count(0)
                expect(dialog.locator("[role=status]")).to_be_empty()
                assert dialog.locator('[data-auth-method]').evaluate_all("es=>es.map(e=>e.dataset.authMethod)")==["google","apple","phone","qr","email"]
                expect(dialog.locator('a[data-auth-method="google"]')).to_have_attribute("href","/auth/firebase/login"+("#signup" if signup else ""))
                expect(page).to_have_title("Create your ChatTPG account" if signup else "Log in to ChatTPG")
                return dialog.evaluate("""e=>({heading:e.querySelector('#dialog-title').textContent,
                  description:e.querySelector('#dialog-description').textContent,
                  methods:Array.from(e.querySelectorAll('[data-auth-method]:not(form)')).map(x=>x.textContent),
                  controls:Array.from(e.querySelectorAll('button')).map(x=>x.textContent)})""")

            # 1) Native Escape/X restore focus without redundant in-modal Back.
            for action in ("escape", "close"):
                login_btn.click();initial(False)
                dialog.locator("#guest-auth-email").fill("synthetic@example.test")
                if action == "escape": page.keyboard.press("Escape")
                else: dialog.locator(".dialog-close button").click()
                expect(dialog).to_be_hidden()
                expect(login_btn).to_be_focused()
                expect(page.locator("#guest-auth-email")).to_have_value("")

            # 2) Policy links remain on the actual site after native dismissal.
            for label, panel_key, expected_title in (
                ("Terms", "terms", "ChatTPG demo terms · ChatTPG"),
                ("Privacy", "privacy", "Guest privacy · ChatTPG"),
                ("Data use", "data-use", "How ChatTPG uses guest data · ChatTPG"),
            ):
                page.goto(APP)
                login_btn.click();initial(False)
                page.keyboard.press("Escape")
                expect(dialog).to_be_hidden()
                link=page.locator(f".footer .legal-links a[href='#?panel={panel_key}']")
                expect(link).to_be_visible()
                link.click()
                expect(page).to_have_url(APP + f"#?panel={panel_key}")
                page.wait_for_timeout(120)
                expect(page.locator("#panel-title")).to_be_focused()
                expect(page).to_have_title(expected_title)
                assert page.evaluate("() => document.activeElement?.id") == "panel-title", (width, label)

            # 3) Both real home launchers give the same first chooser while
            # preserving their explicit native login/signup route and intent.
            for start_url in (APP, APP + "#home"):
                page.goto(start_url)
                login_btn.click(); baseline=initial(False)
                dialog.locator("#guest-auth-email").fill("synthetic@example.test")
                page.keyboard.press("Escape");expect(login_btn).to_be_focused()
                open_signup();assert initial(True)==baseline
                expect(page).to_have_url(start_url)
                dialog.locator("#guest-auth-email").fill("synthetic@example.test")
                dialog.locator(".guest-email-continue").click()
                expect(page).to_have_url(LOGIN+"#signup")
                expect(page.locator("#auth-email")).to_have_value("synthetic@example.test")
                expect(page.locator("#auth-password")).to_be_focused()
                expect(page.locator("#return-login")).to_be_visible()
                expect(page.locator("#signup-notice")).to_be_visible()
                expect(page.locator(".auth-footer")).to_be_visible()
                assert page.evaluate("() => sessionStorage.getItem('oxygen.auth.email-handoff.v1')") is None
                assert not posts

            # 4) Direct and handed-off login keep recovery/account options
            # available at the meaningful next stage; never send reset mail
            # just by entering an address or opening the account chooser.
            page.goto(LOGIN)
            expect(page.locator("#auth-email")).to_be_visible()
            expect(page.locator("#reset-password")).to_be_hidden()
            expect(page.locator(".auth-footer")).to_be_hidden()
            expect(page.locator(".auth-links")).to_be_hidden()
            page.locator("#auth-email").fill("synthetic@example.test")
            page.locator("#auth-form button[type=submit]").click()
            expect(page.locator("#auth-password")).to_be_focused()
            expect(page.locator("#reset-password")).to_be_visible()
            expect(page.locator("#create-account")).to_be_visible()
            expect(page.locator(".auth-footer")).to_be_visible()
            for key in ("terms","privacy","data-use"):
                expect(page.locator(f".auth-footer a[href='/chattpg/#?panel={key}']")).to_be_visible()
            page.locator("#create-account").click()
            expect(page).to_have_url(LOGIN+"#signup")
            expect(page.locator("#auth-email")).to_have_value("")
            expect(page.locator("#return-login")).to_be_hidden()
            expect(page.locator("#signup-notice")).to_be_hidden()
            # 5) Signup-disabled config retains native sign-in and recovery,
            # not an artificial account-with-email-only route.
            signup_cfg = {"enabled": True, "expectedOrigin": ORIGIN, "signupEnabled": False, "googleEnabled": True, "qrEnabled": True}
            page.route(ORIGIN + "/auth/firebase/config", lambda r: r.fulfill(json=signup_cfg))
            page.goto(APP)
            login_btn.click();initial(False)
            dialog.locator("#guest-auth-email").fill("synthetic@example.test")
            dialog.locator(".guest-email-continue").click()
            expect(page).to_have_url(LOGIN)
            expect(page.locator("#auth-email")).to_have_value("synthetic@example.test")
            expect(page.locator("#auth-password")).to_be_focused()
            expect(page.locator("#reset-password")).to_be_visible()
            expect(page.locator("#create-account")).to_be_hidden()
            assert not posts and not denied and not errors, (posts, denied, errors)
            ctx.close()
            print(f"PASS {width}x{height}: Escape/X focus, identical chooser with preserved intent, legal-link focus/title, deferred recovery/account options; no POST/external requests", flush=True)
        browser.close()


if __name__ == "__main__":
    run()
