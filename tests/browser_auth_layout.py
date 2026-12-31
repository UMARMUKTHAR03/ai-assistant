"""Intermediate Oxygen auth UI: hermetic local fixture, no real accounts/providers."""
import base64
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import cv2
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
UI = ROOT / "guest/unified-auth-ui"
ORIGIN = "https://oxygen.example"
BRIDGE = """export function createOxygenFirebaseBridge(config) {
    return {
        login:async()=> "onboarding_required",
        signup:async()=> "verification_pending",
        ...(config.googleEnabled? {googleLogin:async()=> {throw Object.assign(Error("fixture-only"),{code:"auth/popup-closed-by-user"});}}:{}),
        resetPassword:async()=> {},
        checkVerification:async()=> "verification_pending",
        cancelVerification:async()=> {},
        cancelOnboarding:()=> {},
        finishOnboarding:async()=> "sign_in_again",
        ...(config.appleEnabled? {appleLogin:async()=> "sign_in_again"}:{}),
        ...(config.phoneEnabled? {requestPhoneCode:async()=> "phone_invalid"}:{})
    };
}"""
SIZES = ((320, 640), (390, 844), (500, 744), (1363, 936))


def run():
    static = {
        "/auth/firebase/login": ("text/html", (UI / "login.html").read_bytes()),
        "/auth/firebase/login.js": ("text/javascript", (UI / "login.mjs").read_bytes()),
        "/auth/firebase/flow.mjs": ("text/javascript", (UI / "native-firebase-flow.mjs").read_bytes()),
        "/auth/firebase/bridge.mjs": ("text/javascript", BRIDGE),
        "/auth/qr/approve": ("text/html", (UI / "qr-approve.html").read_bytes()),
        "/auth/qr/approve.js": ("text/javascript", (UI / "qr-approve.mjs").read_bytes()),
        "/login.css": ("text/css", (ROOT / "web/css/login.css").read_bytes()),
    }
    for path in (UI / "provider-art").glob("*.png"):
        static["/auth/firebase/art/" + path.name] = ("image/png", path.read_bytes())
    # This is deliberately not an approval URL or transferable authentication code.
    matrix = cv2.QRCodeEncoder_create().encode("Oxygen visual fixture only; no real sign-in")
    matrix = cv2.copyMakeBorder(matrix, 4, 4, 4, 4, cv2.BORDER_CONSTANT, value=255)
    matrix = cv2.resize(matrix, None, fx=6, fy=6, interpolation=cv2.INTER_NEAREST)
    ok, image = cv2.imencode(".png", matrix)
    assert ok
    qr_image = "data:image/png;base64," + base64.b64encode(image).decode()
    output = os.environ.get("OXYGEN_TASK3_SCREENSHOTS")

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"), args=["--no-sandbox"])
        for width, height in SIZES:
            for theme in ("light", "dark"):
                ctx = browser.new_context(viewport={"width": width, "height": height},
                                          color_scheme=theme, service_workers="block")
                cfg = {"enabled": True, "qrEnabled": True, "googleEnabled": True}
                calls = []
                off_origin = []
                def route(r):
                    url = urlsplit(r.request.url)
                    path = url.path
                    if url.netloc != "oxygen.example":
                        off_origin.append(url.netloc)
                        return r.abort()
                    if path == "/auth/firebase/config":
                        return r.fulfill(json=cfg)
                    if path == "/auth/qr/create":
                        calls.append(path)
                        return r.fulfill(json={"ticket": "synthetic-fixture-only", "secret": "no-real-secret",
                                               "expiresIn": 120, "image": qr_image, "code": "12345678"})
                    if path == "/auth/qr/redeem":
                        return r.fulfill(json={"state": "pending"})
                    if path == "/auth/qr/cancel":
                        calls.append(path)
                        return r.fulfill(json={"ok": True})
                    if path == "/auth/qr/status":
                        return r.fulfill(json={"approval": "fixture-only", "expiresIn": 120,
                                               "name": "Synthetic Oxygen Account", "accountHint": "s…@example.test"})
                    if path == "/chattpg/":
                        return r.fulfill(content_type="text/html",body="<h1>Guest return fixture</h1>")
                    if path in static:
                        mime, data = static[path]
                        return r.fulfill(content_type=mime, body=data)
                    return r.abort()
                ctx.route("**/*", route)
                page = ctx.new_page()
                page.clock.install()
                page.goto(ORIGIN + "/auth/firebase/login")
                def neutral_auth():
                    painted=page.locator("html").get_attribute("data-auth-theme")
                    dark=painted in ("dark","black")
                    action="rgb(245, 245, 245)" if dark else "rgb(32, 32, 32)"
                    ink="rgb(32, 32, 32)" if dark else "rgb(255, 255, 255)"
                    card=page.locator(".auth-column")
                    assert "inset" not in card.evaluate("e=>getComputedStyle(e).boxShadow")
                    expect(page.locator("#auth-project")).to_have_css("box-shadow","none")
                    expect(page.locator("#auth-project")).to_have_css("border-left-color","rgba(0, 0, 0, 0)")
                    ctas=page.locator('button[type=submit]:visible,#check-verification:visible,#qr-approve:visible').all()
                    hover_action="rgb(214, 214, 214)" if dark else "rgb(67, 67, 67)"
                    # A form transition can replace a clicked action with the
                    # next step's CTA at the same pointer position. Verify
                    # that real hover state separately, then move off the
                    # button and retain the exact resting-color assertions.
                    for cta in ctas:
                        if cta.is_enabled() and cta.evaluate("e=>e.matches(':hover')"):
                            expect(cta).to_have_css("background-color",hover_action)
                            print(f"VERIFIED neutral hovered CTA: {cta.inner_text()}",flush=True)
                    page.mouse.move(1,1)
                    for cta in ctas:
                        assert not cta.evaluate("e=>e.matches(':hover')"), "Resting-color check must not be hovered"
                        expect(cta).to_have_css("background-color",action)
                        expect(cta).to_have_css("color",ink)
                    for notice in page.locator("#auth-password-help:visible").all():
                        expect(notice).to_have_css("box-shadow","none")
                        expect(notice).to_have_css("border-left-color","rgba(0, 0, 0, 0)")
                    for field in page.locator("#auth-email:visible,#auth-password:visible,#first-profile input[name=name]:visible,#first-profile input[name=birthday]:visible").all():
                        credential_focus=field.evaluate("e=>e.matches('#auth-email:focus-visible,#auth-password:focus-visible')")
                        expect(field).to_have_css("border-top-color",action if credential_focus else "rgb(130, 130, 139)" if dark else "rgb(117, 117, 125)")
                        if credential_focus:
                            expect(field).to_have_css("border-top-width","1px")
                            expect(field).to_have_css("outline-style","none")
                def compact():
                    expect(page.locator("#auth-project")).to_be_visible()
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                    neutral_auth()
                def capture(name):
                    if output and theme == "light":
                        page.screenshot(path=str(Path(output) / f"Oxygen-task3-{name}-{width}.png"), full_page=True)
                compact()
                assert page.locator("html").evaluate("e=>getComputedStyle(e).colorScheme")=="light"
                expect(page.locator(".auth-footer")).to_contain_text("Sign-in provided by Firebase.")
                expect(page.locator("#auth-form")).to_be_visible()
                expect(page.locator("#auth-form")).to_have_attribute("data-protected-choices","")
                expect(page.locator("#auth-project")).to_have_css("border-radius","0px")
                expect(page.locator("#google-login")).to_have_css("border-radius","18px")
                box=page.locator("#auth-form").bounding_box();assert 0<box["width"]<=416
                assert abs(box["x"]+box["width"]/2-width/2)<=1
                if width>=500:assert box["width"]==416
                expect(page.locator(".auth-brand a")).to_have_accessible_name("Back to ChatTPG")
                expect(page.locator("#auth-title")).to_have_text("Log in or sign up to ChatTPG")
                expect(page.locator("#auth-email")).to_have_css("border-radius","18px")
                if width>=500 and height>=621:
                    expect(page.locator("#auth-title")).to_have_css("font-size","30px")
                order=page.locator(".provider-list > button:visible").evaluate_all("es=>es.map(e=>e.id)")
                assert order==["google-login","apple-unavailable","phone-unavailable","qr-login"],order
                for selector,min_height in (("#google-login",52),("#apple-unavailable",52),("#phone-unavailable",52),("#qr-login",52),("#auth-email",56),('#auth-form button[type="submit"]',52)):
                    row=page.locator(selector).bounding_box()
                    assert row["height"]>=min_height and abs(row["width"]-box["width"])<1,(selector,row,box)
                expect(page.locator("#auth-email-mode")).to_be_hidden()
                expect(page.locator("#auth-provider-availability")).to_be_hidden()
                expect(page.locator('label[for="auth-email"]')).to_be_visible()
                email_field=page.locator("#auth-email")
                email_label=page.locator('label[for="auth-email"]')
                expect(email_field).to_have_accessible_name("Email address");expect(email_label).to_have_text("Email address")
                expect(email_label).to_have_css("pointer-events","none")
                assert email_field.evaluate("e=>e.matches(':placeholder-shown')")
                email_field.click();expect(email_field).to_be_focused()
                expect(email_label).to_have_css("top","0px")
                email_field.press("Shift+Tab");expect(email_field).not_to_be_focused()
                assert email_label.evaluate("e=>parseFloat(getComputedStyle(e).top)>0")
                page.keyboard.press("Tab");expect(email_field).to_be_focused()
                email_field.fill("floated@example.test");email_field.press("Tab")
                expect(email_field).not_to_be_focused()
                expect(email_label).to_be_visible();expect(email_label).to_have_css("top","0px")
                page.keyboard.press("Shift+Tab");expect(email_field).to_be_focused()
                email_field.fill("");email_field.press("Shift+Tab")
                assert email_label.evaluate("e=>parseFloat(getComputedStyle(e).top)>0")
                print(f"MEASURED protected {width}x{height} {theme}: form {box['width']}px, provider/Continue 52px minimum, address 56px minimum",flush=True)
                expect(page.locator("#apple-login")).to_be_hidden()
                expect(page.locator("#phone-login")).to_be_hidden()
                expect(page.locator("#auth-provider-availability")).to_have_text("Apple and Phone sign-in unavailable.")
                expect(page.locator("#auth-provider-availability").locator("button,input,a")).to_have_count(0)
                for name,label in (("apple","Apple sign-in"),("phone","Phone verification code sign-in")):
                    detail=page.locator("#"+name+"-unavailable")
                    expect(detail).to_be_visible();expect(detail).to_be_enabled()
                    visible_label="Continue with Apple" if name=="apple" else "Continue with phone"
                    expect(detail).to_have_text(visible_label)
                    expect(detail).to_have_accessible_name(visible_label+": currently unavailable")
                    expect(detail.locator(".unavailable-note")).to_have_count(0)
                    expect(detail).to_have_attribute("title",visible_label+": currently unavailable")
                    expect(detail.locator("img")).to_have_count(0)
                    expect(detail).to_have_css("border-top-style","solid")
                    expect(detail).to_have_css("border-radius","999px")
                    expect(detail).to_have_css("box-shadow","none")
                    expect(page.locator("#auth-provider-availability")).to_be_hidden()
                    if name=="apple":
                        emblem=detail.locator("span").bounding_box();row=detail.bounding_box()
                        assert abs((emblem["x"]+emblem["width"]/2)-(row["x"]+row["width"]/2))<=4
                        expect(detail).to_have_css("background-color",page.locator("#phone-unavailable").evaluate("e=>getComputedStyle(e).backgroundColor"))
                    else:
                        icon=detail.locator("svg.unavailable-mark");expect(icon).to_be_visible()
                        emblem=icon.bounding_box();row=detail.bounding_box();name_box=detail.locator("span").bounding_box()
                        assert emblem["width"]>=20 and emblem["height"]>=20 and 0<=name_box["x"]-(emblem["x"]+emblem["width"])<=12
                    detail.click()
                    expect(page.locator("#status")).to_contain_text("currently unavailable")
                    assert not calls and not off_origin
                    detail.focus();detail.press("Enter")
                    notice=page.locator("#status")
                    expect(notice).to_have_text(label+" is currently unavailable. Choose another sign-in method.")
                    expect(notice).to_have_attribute("data-unavailable-toast","")
                    toast=notice.bounding_box();assert 0<=toast["y"]<=20 and toast["x"]>=0 and toast["x"]+toast["width"]<=width,(width,toast)
                    expect(detail).to_be_focused()
                    expect(detail).to_have_css("outline-style","solid")
                    expect(detail).to_have_css("outline-offset","-2px")
                    expect(page.locator("#phone-panel")).to_be_hidden()
                    assert not calls and not off_origin
                # No inline badge or persistent status remains after the
                # transient notice. The same keyboard action remains usable.
                page.clock.fast_forward(5001)
                expect(page.locator("#status")).to_be_empty()
                expect(page.locator("#auth-provider-availability")).to_be_hidden()

                expect(page.locator("#auth-password")).to_be_hidden()
                expect(page.locator("#auth-form .auth-links")).to_be_hidden()
                expect(page.locator(".auth-footer")).to_be_hidden()
                expect(page.locator("#auth-password-help")).to_contain_text("Do not enter a password from another service.")
                capture("login")
                if width==390 and theme=="light":
                    key="oxygen:connector-intent:v1"
                    def set_intent(provider="gmail",ms=600000,extra=False):
                        page.evaluate("""([k,p,ms,extra])=>sessionStorage.setItem(k,JSON.stringify({
                          provider:p,expiresAt:Date.now()+ms,...(extra?{returnURL:"https://evil.invalid"}:{})}))""",[key,provider,ms,extra])
                    def intent_is(provider=None):
                        value=page.evaluate("(k)=>JSON.parse(sessionStorage.getItem(k))",key)
                        if provider:assert value and value["provider"]==provider and set(value)=={"provider","expiresAt"}
                        else:assert value is None
                    for provider,ms,extra in (("gmail",-1,False),("evil",600000,False),("gmail",600000,True),("gmail",1900000,False)):
                        set_intent(provider,ms,extra);page.reload();expect(page.locator("#auth-form")).to_be_visible();intent_is()
                    set_intent();page.reload();expect(page.locator("#auth-form")).to_be_visible();intent_is("gmail")
                    page.get_by_role("link",name="Back to ChatTPG").click()
                    expect(page.get_by_role("heading",name="Guest return fixture")).to_be_visible();intent_is()
                    page.goto(ORIGIN+"/auth/firebase/login");expect(page.locator("#auth-form")).to_be_visible()
                    set_intent("gmail")
                    # A user-closed popup is cancellation, not an auth
                    # error. Return to the ordinary protected gate without
                    # a provider-only retry or clearing its valid intent.
                    with page.expect_navigation(wait_until="domcontentloaded"):
                        page.locator("#google-login").click()
                    expect(page).to_have_url(ORIGIN+"/auth/firebase/login")
                    expect(page.locator("#auth-form")).to_have_attribute("data-protected-choices", "")
                    expect(page.locator("#google-login")).to_have_text("Continue with Google")
                    expect(page.get_by_role("button",name="Continue with Google in a popup")).to_have_count(0)
                    expect(page.locator("#auth-email")).to_be_visible()
                    expect(page.locator("#auth-email")).to_have_value("")
                    expect(page.locator("#auth-password")).to_be_hidden()
                    expect(page.locator("#auth-password")).to_have_value("")
                    expect(page.locator("#status")).to_be_empty()
                    intent_is("gmail")
                    assert not calls and not off_origin
                    set_intent("google-drive")
                page.locator("#auth-email").fill("fixture@example.test")
                page.get_by_role("button",name="Continue with email",exact=True).click()
                expect(page.locator("#auth-password")).to_be_visible()
                expect(page.locator("#auth-form")).not_to_have_attribute("data-protected-choices","")
                expect(page.locator("#auth-email-mode")).to_be_hidden()
                expect(page.locator("#auth-form")).to_have_attribute("data-owned-password","")
                expect(page.locator("#auth-email")).not_to_be_editable()
                expect(page.locator(".auth-field:has(#auth-email) .auth-edit-address")).to_be_visible()
                expect(page.locator("#auth-form .auth-links")).to_be_hidden()
                expect(page.locator(".auth-footer")).to_be_visible()
                expect(page.locator("#status")).to_have_text("")
                capture("password")
                second=page.locator("#auth-form").bounding_box()
                assert abs(second["x"]+second["width"]/2-width/2)<=1 and second["width"]<=416
                for selector,height_min in (("#auth-email",56),("#auth-password",56),("#auth-form button[type=submit]",52)):
                    actual=page.locator(selector).bounding_box()
                    assert actual["height"]>=height_min and abs(actual["width"]-second["width"])<1,(selector,actual,second)
                assert page.locator(".auth-edit-address").bounding_box()["height"]>=44
                expect(page.locator("#auth-password-help")).to_be_hidden()
                expect(page.locator("label[for=auth-password]")).to_have_text("ChatTPG password")
                expect(page.locator("#auth-password")).to_have_css("border-radius","999px")
                expect(page.locator("#auth-form button[type=submit]")).to_have_css("border-radius","999px")
                neutral_auth()
                expect(page.locator("#auth-password")).to_have_css("border-top-color","rgb(32, 32, 32)")
                expect(page.locator("#auth-password")).to_have_css("border-top-width","1px")
                expect(page.locator("#auth-password")).to_have_css("outline-style","none")
                page.locator("#auth-password").fill("fixture-only-password")
                page.locator("#auth-password-toggle").click()
                expect(page.locator("#auth-password")).to_have_attribute("type", "text")
                page.get_by_role("link",name="Back to sign-in options").click()
                expect(page.locator("#auth-password")).to_be_hidden();expect(page.locator("#auth-password")).to_have_value("")
                expect(page.locator("#auth-form")).not_to_have_attribute("data-owned-password","")
                expect(page.locator(".auth-edit-address")).to_be_hidden()
                page.locator("#qr-login").click()
                expect(page.locator("#qr-panel")).to_be_visible()
                expect(page.locator("#auth-form")).to_be_hidden()
                expect(page.locator("#auth-password")).to_have_value("")
                expect(page.locator("#auth-password")).to_have_attribute("type", "password")
                expect(page.locator("#qr-picture")).to_have_attribute("src", qr_image)
                compact()
                expect(page.locator("#qr-code")).to_have_text("12345678")
                capture("qr")
                # Cancel is intentionally blocked during a redeem request;
                # a slow fixture can reach that state after the layout checks.
                # Follow the actual retry instruction, without changing the
                # app guard or allowing a duplicate cancel request.
                for attempt in range(8):
                    page.locator("#qr-cancel").click()
                    if not page.locator("#qr-panel").is_visible():break
                    expect(page.locator("#status")).to_have_text("Checking approval. Try cancel again in a moment.")
                    page.wait_for_timeout(250)
                expect(page.locator("#auth-form")).to_be_visible()
                expect(page.locator("#qr-panel")).to_be_hidden()
                expect(page.locator("#qr-code")).to_have_text("")
                expect(page.locator("#status")).to_contain_text("QR sign-in cancelled")
                if width==390 and theme=="light":intent_is()
                expect(page.get_by_role("button", name="Continue with QR code")).to_be_focused()
                assert calls == ["/auth/qr/create", "/auth/qr/cancel"], calls
                page.locator("#qr-login").click()
                expect(page.locator("#qr-panel")).to_be_visible()
                page.clock.fast_forward(121000) # deliberately exceed the synthetic challenge lifetime
                expect(page.locator("#status")).to_contain_text("expired")
                expect(page.get_by_role("button", name="Get a new QR code")).to_be_visible()
                expect(page.locator("#qr-panel")).to_be_hidden()
                expect(page.get_by_role("button", name="Get a new QR code")).to_have_count(1)
                page.locator("#auth-email").fill("fixture@example.test")
                page.get_by_role("button",name="Continue with email",exact=True).click()
                expect(page.locator("#create-account")).to_be_hidden()
                page.goto(ORIGIN+"/chattpg/")
                page.goto(ORIGIN+"/auth/firebase/login#signup")
                expect(page.get_by_role("heading", name="Log in or sign up to ChatTPG")).to_be_visible()
                expect(page.locator("#auth-password")).to_have_attribute("autocomplete", "new-password")
                compact()
                capture("signup")
                page.get_by_label("Email address").fill("fixture@example.test")
                page.get_by_role("button",name="Continue with email",exact=True).click()
                page.get_by_label("ChatTPG password", exact=True).fill("fixture-only-password")
                page.locator("#auth-form button[type=submit]").click()
                expect(page.locator("#verification-return")).to_be_visible()
                compact()
                capture("verification")
                page.locator("#cancel-verification").click()
                expect(page.locator("#auth-form")).to_be_visible()
                expect(page.locator("#return-login")).to_be_hidden()
                page.goto(ORIGIN+"/chattpg/")
                page.goto(ORIGIN+"/auth/firebase/login")
                expect(page.get_by_role("heading", name="Log in or sign up to ChatTPG")).to_be_visible()
                page.get_by_label("Email address").fill("fixture@example.test")
                page.get_by_role("button",name="Continue with email",exact=True).click()
                expect(page.locator("#reset-password")).to_be_hidden()
                page.goto(ORIGIN+"/chattpg/")
                page.goto(ORIGIN+"/auth/firebase/login#reset")
                page.get_by_label("Email address").fill("fixture@example.test")
                page.locator("#reset-password").click()
                expect(page.locator("#status")).to_have_text("If an account matches, check your inbox for a reset link.")
                expect(page.locator("#auth-password")).to_have_value("")
                compact()
                capture("reset")
                page.goto(ORIGIN+"/chattpg/")
                page.goto(ORIGIN+"/auth/firebase/login")
                page.get_by_label("Email address").fill("fixture@example.test")
                page.get_by_role("button",name="Continue with email",exact=True).click()
                page.get_by_label("ChatTPG password", exact=True).fill("fixture-only-password")
                page.get_by_role("button", name="Continue", exact=True).click()
                expect(page.locator("#first-profile")).to_be_visible()
                purpose=page.locator("#profile-field-purpose")
                expect(purpose).to_be_visible()
                expect(purpose).to_have_text("Your name appears in your workspace profile. Your birthday is used to check age eligibility.")
                expect(page.locator("#profile-form")).to_have_attribute("aria-describedby","profile-field-purpose")
                compact()
                capture("profile")
                page.locator("#cancel-profile").click()
                expect(page.locator("#auth-form")).to_be_visible()
                page.evaluate("localStorage.setItem('oxygen-preview-theme','system')")
                page.reload()
                expect(page.locator("html")).to_have_attribute("data-auth-theme","system")
                assert page.locator("html").evaluate("e=>getComputedStyle(e).colorScheme")=="light"
                expect(page.locator("#auth-form")).to_be_visible()
                neutral_auth()
                # Unconfigured methods remain completely hidden; no misleading QR button.
                cfg["qrEnabled"] = False
                cfg["googleEnabled"] = False
                page.evaluate("localStorage.setItem('oxygen-preview-theme','dark')")
                page.reload()
                expect(page.locator("html")).to_have_attribute("data-auth-theme","dark")
                assert page.locator("html").evaluate("e=>getComputedStyle(e).colorScheme")=="dark"
                expect(page.locator("#auth-form")).to_be_visible()
                expect(page.locator("#qr-login")).to_be_hidden()
                expect(page.locator(".provider-list")).to_be_hidden()
                expect(page.locator(".auth-divider")).to_be_hidden()
                expect(page.locator("#apple-unavailable")).to_be_visible()
                expect(page.locator("#phone-unavailable")).to_be_visible()
                expect(page.locator("#auth-provider-availability")).to_be_hidden()
                expect(page.locator("#apple-login")).to_be_hidden()
                expect(page.locator("#phone-login")).to_be_hidden()
                neutral_auth()
                # Explicit Black and Light, in addition to System under both OS
                # schemes and Dark; use actual persisted browser appearance.
                if theme=="dark":
                    for selected in ("black","light"):
                        page.evaluate("(t)=>localStorage.setItem('oxygen-preview-theme',t)",selected)
                        page.reload()
                        expect(page.locator("html")).to_have_attribute("data-auth-theme",selected)
                        expect(page.locator("#auth-form")).to_be_visible()
                        neutral_auth()
                    page.evaluate("localStorage.setItem('oxygen-preview-theme','dark')")
                    page.reload()
                    expect(page.locator("#auth-form")).to_be_visible()
                if width==390 and theme=="dark":
                    # Only a synthetic flag: the optional approved black Apple
                    # mark must remain on its required contrasting white tile.
                    cfg["appleEnabled"]=True;page.reload()
                    apple=page.locator("#apple-login");expect(apple).to_be_visible()
                    expect(apple).to_have_css("background-color","rgb(255, 255, 255)")
                    apple.hover();expect(apple).to_have_css("background-color","rgb(255, 255, 255)")
                    cfg["appleEnabled"]=False
                page.goto(ORIGIN + "/auth/qr/approve#" + "a"*32)
                expect(page.locator("#qr-grant-panel")).to_be_visible()
                expect(page.locator("#qr-account")).to_have_text("Synthetic Oxygen Account")
                expect(page.locator("#qr-approve")).to_be_disabled()
                compact()
                capture("qr-approval")
                assert not off_origin, off_origin
                ctx.close()
                print(f"PASS {width}x{height} {theme}: compact login/signup, QR cancel/expiry, verification/profile and gates", flush=True)
        browser.close()


if __name__ == "__main__":
    run()
