"""Guest/auth actual Chromium density and visible placeholder contrast.

Run after building the unified guest assets. Same-origin synthetic fixtures
only; never use a provider account, real email, external call or live service.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from backend.guest_static import GuestStatic

ROOT=Path(__file__).resolve().parents[1]
UI=ROOT/"guest/unified-auth-ui"
ORIGIN="https://density.example"
BRIDGE="""export function createOxygenFirebaseBridge(){return {
 login:async()=>{throw Error('Not a real credential submission')},
 signup:async()=>{throw Error('Not a real credential submission')},
 resetPassword:async()=>{},googleLogin:async()=>{throw Error('No provider')},
 cancelVerification:async()=>{}};}"""

def inside(locator,width,height):
    box=locator.bounding_box()
    assert box and box["x"]>=-1 and box["y"]>=-1 and box["x"]+box["width"]<=width+1 and box["y"]+box["height"]<=height+1,box
    return box

def contrast(field):
    return field.evaluate(r"""e=>{
      const p=getComputedStyle(e,'::placeholder'),s=getComputedStyle(e);
      const channel=x=>{x/=255;return x<=.04045?x/12.92:((x+.055)/1.055)**2.4};
      const lum=c=>c.match(/\d+/g).slice(0,3).map(Number).reduce((a,x,i)=>a+channel(x)*[.2126,.7152,.0722][i],0);
      const a=lum(p.color),b=lum(s.backgroundColor);
      return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
    }""")

def run():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for w,h,theme in [(320,568,"black"),(320,568,"dark"),(320,568,"light"),(390,844,"dark"),(1280,850,"dark")]:
            short=w==320;denied=[];errors=[]
            context=browser.new_context(viewport={"width":w,"height":h},is_mobile=w<500,has_touch=w<500,service_workers="block",reduced_motion="reduce")
            context.add_init_script("localStorage.setItem('oxygen-preview-theme',"+json.dumps(theme)+")")
            assets={
                "/auth/firebase/login":(UI/"login.html","text/html"),
                "/auth/firebase/login.js":(UI/"login.mjs","text/javascript"),
                "/auth/firebase/flow.mjs":(UI/"native-firebase-flow.mjs","text/javascript"),
                "/auth/firebase/art/google-g.png":(UI/"provider-art/google-g.png","image/png"),
                "/auth/firebase/art/apple-black.png":(UI/"provider-art/apple-black.png","image/png"),
                "/auth/firebase/art/apple-white.png":(UI/"provider-art/apple-white.png","image/png"),
                "/login.css":(ROOT/"web/css/login.css","text/css"),
            }
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc!="density.example" or r.request.method!="GET":
                    denied.append((r.request.method,u.path));return r.abort()
                if u.path=="/auth/firebase/config":
                    return r.fulfill(json=dict(enabled=True,expectedOrigin=ORIGIN,googleEnabled=True,signupEnabled=True,qrEnabled=True))
                if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path.startswith("/chattpg/"):
                    key=u.path.removeprefix("/chattpg/") or "index.html"
                    if key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body)
                elif u.path in assets:
                    p,mime=assets[u.path];return r.fulfill(path=p,content_type=mime)
                return r.abort()
            context.route("**/*",route)
            page=context.new_page();page.set_default_timeout(20000);page.on("pageerror",lambda e:errors.append(str(e)))
            app=ORIGIN+"/chattpg/";login=ORIGIN+"/auth/firebase/login";page.goto(app)
            side=page.locator("#sidebar")
            page.locator("#rail-open" if w>1024 else "#open-sidebar").click()
            expect(side).to_be_visible()
            if short:
                assert inside(side.locator("#mobile-home-signup"),w,h)["height"]>=44
                assert inside(side.locator(".sidebar-account .pill").first,w,h)["height"]>=44
            page.locator("#close-sidebar").click()
            trigger=page.locator("#demo-account-actions a.primary:visible").first;trigger.click()
            d=page.locator("#info.guest-auth-chooser");email=d.locator("#guest-auth-email")
            expect(email).to_be_visible()
            assert contrast(email)>=4.5
            close=d.locator(".dialog-close button")
            assert inside(close,w,h)["height"]>=44
            if short:
                assert d.locator("#dialog-description").bounding_box()["y"]>=close.bounding_box()["y"]+close.bounding_box()["height"]
                assert d.evaluate("e=>e.scrollHeight-e.clientHeight")<=40
                assert inside(d.locator(".guest-email-continue"),w,h)["height"]>=44
            for node in d.locator("[data-auth-method]:not(form), .guest-email-continue").all():
                assert node.bounding_box()["height"]>=44
            for method in ("apple","phone"):
                expect(d.locator('[data-auth-method="'+method+'"]')).to_have_attribute("data-unavailable","true")
            d.locator(".guest-email-continue").click()
            expect(email).to_have_attribute("aria-invalid","true")
            expect(d.locator('[role="status"]')).to_contain_text("Enter a valid email address")
            if short:inside(d.locator('[role="status"]'),w,h)
            # Error can increase content height. Continue remains keyboard
            # reachable; the actual policies remain on the guest site.
            cta=d.locator(".guest-email-continue");cta.focus();inside(cta,w,h)
            page.keyboard.press("Escape");expect(trigger).to_be_focused()
            legal=page.locator(".footer .legal-links a").last;expect(legal).to_be_visible();legal.focus();inside(legal,w,h)
            # Real signup mode uses the same chooser and preserves Cancel,
            # the separate signup route and visible independent-service notice.
            if w<=420:
                page.locator("#open-sidebar").click()
                signup_trigger=page.locator("#mobile-home-signup")
            else:
                signup_trigger=page.locator("#demo-account-actions a[href$='#signup']")
            signup_trigger.click();expect(email).to_be_visible()
            expect(d.locator("#dialog-title")).to_have_text("Log in or sign up to ChatTPG")
            expect(d.locator("#dialog-description")).to_contain_text("ChatTPG is independent")
            if short:
                assert inside(d.locator(".guest-email-continue"),w,h)["height"]>=44
                assert d.evaluate("e=>e.scrollHeight-e.clientHeight")<=40
            page.keyboard.press("Escape")
            page.goto(login);f=page.locator("#auth-form");expect(f).to_be_visible()
            address=page.locator("#auth-email");assert contrast(address)>=4.5
            if short:
                assert inside(f.locator("button[type=submit]"),w,h)["height"]>=44
            else:
                assert page.locator("#google-login").bounding_box()["height"]>=52
            address.fill("density-fixture@example.test");f.locator("button[type=submit]").click()
            expect(page.locator("#auth-password")).to_be_focused()
            expect(page.locator("#auth-password-help")).to_contain_text("Do not enter a password from another service.")
            assert page.locator("#auth-password-toggle").bounding_box()["height"]>=44
            page.goto(app);page.goto(login+"#signup");expect(f).to_be_visible()
            if short:
                assert inside(f.locator("button[type=submit]"),w,h)["height"]>=44
            assert contrast(address)>=4.5
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not denied and not errors,(denied,errors)
            context.close();print(f"PASS {w}x{h} {theme}: first-screen auth/CTA, readable placeholder, provider truth, focus/scroll and validation",flush=True)
        browser.close()

if __name__=="__main__":
    run()
