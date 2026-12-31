"""Actual built guest chooser, no external service/credentials."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect
from backend.guest_static import GuestStatic
ROOT=Path(__file__).resolve().parents[1]
HOST="https://oxygen.test"
APP=HOST+"/chattpg/"
def run():
    guest=GuestStatic(ROOT/"public-preview-dist")
    guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height,theme in [(w,h,t) for w,h in [(1363,936),(500,850),(390,844),(320,568)] for t in ("light","dark")]:
            ctx=b.new_context(viewport={"width":width,"height":height},is_mobile=width<500,has_touch=width<500,color_scheme=theme,service_workers="block")
            ctx.add_init_script("try{localStorage.setItem('oxygen-preview-theme',"+repr(theme)+")}catch(e){}")
            nav=[]; errors=[]; unexpected=[]
            cfg={"enabled":True,"expectedOrigin":HOST,"signupEnabled":True,"googleEnabled":True,"qrEnabled":True}
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc=="oxygen.test" and r.request.method=="GET":
                    if u.path=="/auth/firebase/config": return r.fulfill(json=cfg)
                    if u.path in ("/auth/firebase/art/google-g.png","/auth/firebase/art/apple-black.png","/auth/firebase/art/apple-white.png"):
                        return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art"/u.path.rsplit("/",1)[-1],content_type="image/png")
                    if u.path=="/auth/firebase/login" and r.request.is_navigation_request():
                        nav.append(u.path);return r.fulfill(content_type="text/html",body="<h1>Secure route fixture</h1>")
                    key=u.path.removeprefix("/chattpg/") or "index.html"
                    if u.path.startswith("/chattpg/") and key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body)
                unexpected.append(r.request.url);r.abort()
            ctx.route("**/*",route)
            p=ctx.new_page();p.set_default_timeout(30000);p.set_default_navigation_timeout(60000)
            p.on("pageerror",lambda e: errors.append(str(e)))
            p.goto(APP,wait_until="domcontentloaded")
            def no_personalization():
                visible=p.locator("body").inner_text().lower()
                assert "response style" not in visible and "tailored to you" not in visible
            no_personalization()
            opener=p.locator("#rail-open" if width>1024 else "#open-sidebar")
            if opener.is_visible() and not p.locator("#close-sidebar").is_visible():
                opener.click();expect(p.locator("#sidebar .brand")).to_be_visible()
                no_personalization()
                p.locator("#close-sidebar").click()
            trigger=p.locator("#demo-account-actions a:visible").first
            expect(p).to_have_title("ChatTPG · Guest chat")
            trigger.click();expect(p).to_have_title("Log in to ChatTPG");d=p.locator("#info.guest-auth-chooser");expect(d).to_be_visible()
            no_personalization()
            expect(d.locator("#dialog-description")).to_have_count(1)
            expect(d.locator("#dialog-description")).to_have_css("border-radius","0px")
            expect(d.locator('[data-auth-method="google"]')).to_have_css("border-radius","999px")
            expect(d.locator('form[data-auth-method="email"] button')).to_have_css("border-radius","999px")
            expect(d).to_contain_text("ChatTPG is independent")
            expect(d.locator('a[data-auth-method="google"]')).to_be_visible()
            expect(d.locator('button[data-auth-method="qr"]')).to_be_enabled()
            expect(d.locator('form[data-auth-method="email"]')).to_be_visible()
            assert d.locator("[data-auth-method]").evaluate_all("xs=>xs.map(x=>x.dataset.authMethod)")==["google","apple","phone","qr","email"]
            assert not nav and p.url==APP and d.locator("input[type=email]").count()==1 and d.locator("input:not([type=email]),textarea").count()==0
            assert d.bounding_box()["width"]<=width and d.bounding_box()["height"]<=height
            expect(d.locator('a[data-auth-method="google"] img')).to_have_attribute("src","/auth/firebase/art/google-g.png")
            expect(d.locator('a[data-auth-method="google"]')).to_have_accessible_name("Continue with Google")
            expect(d.locator('form[data-auth-method="email"] input[type=email]')).to_have_accessible_name("Email address")
            expect(d.locator('label[for="guest-auth-email"]')).to_have_text("Email address")
            expect(d.locator('button[data-auth-method="qr"] svg')).to_be_visible()
            expect(d.locator('[role="status"]')).to_be_empty()
            expect(d.locator(".dialog-close button")).to_be_focused()
            if os.getenv("OXYGEN_VISUAL_CAPTURE"):
                p.screenshot(path=str(Path(os.environ["OXYGEN_VISUAL_CAPTURE"])/f"account-modal-{width}-{theme}.png"))
            p.keyboard.press("Tab")
            expect(d.locator('a[data-auth-method="google"]')).to_be_focused()
            p.keyboard.press("Shift+Tab")
            expect(d.locator(".dialog-close button")).to_be_focused()

            for row in d.locator('[data-auth-method]').all():
                box=row.bounding_box()
                assert box["height"]>=44 and box["x"]>=0 and box["x"]+box["width"]<=width,box
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth")
            for method in ("apple","phone"):
                item=d.locator('button[data-auth-method="'+method+'"]')
                expect(item).to_be_enabled()
                label="Continue with Apple" if method=="apple" else "Continue with phone"
                expect(item).to_have_text(label)
                expect(item).to_have_accessible_name(label+": currently unavailable")
                expect(item.locator(".auth-method-unavailable")).to_have_count(0)
                expect(item).to_have_attribute("title",label+": currently unavailable")
                expect(item.locator("img")).to_have_count(0)
                expect(item).to_have_css("border-top-style","solid")
                expect(item).to_have_css("border-radius","999px")
                expect(item).to_have_css("box-shadow","none")
                if method=="apple":
                    emblem=item.locator(".auth-method-label").bounding_box();row=item.bounding_box()
                    assert abs((emblem["x"]+emblem["width"]/2)-(row["x"]+row["width"]/2))<=3
                    expect(item).to_have_css("background-color",d.locator('button[data-auth-method="phone"]').evaluate("e=>getComputedStyle(e).backgroundColor"))
                else:
                    icon=item.locator(".auth-method-icon svg");expect(icon).to_be_visible()
                    emblem=icon.bounding_box();row=item.bounding_box();name=item.locator(".auth-method-label").bounding_box()
                    assert emblem["width"]>=20 and emblem["height"]>=20 and 0<=name["x"]-(emblem["x"]+emblem["width"])<=12
                    assert abs((emblem["x"]+name["x"]+name["width"])/2-(row["x"]+row["width"]/2))<=3
                item.click()
                expect(d.locator('[role="status"]')).to_contain_text("Service unavailable")
                if method=="apple" and os.getenv("OXYGEN_VISUAL_CAPTURE"):
                    p.screenshot(path=str(Path(os.environ["OXYGEN_VISUAL_CAPTURE"])/f"apple-toast-{width}-{theme}.png"))
                assert not nav
                item.focus();item.press("Enter")
                expect(d.locator('[role="status"]')).to_contain_text("Apple sign-in" if method=="apple" else "Phone verification code sign-in")
                notice=d.locator('[role="status"]')
                expect(notice).to_contain_text("Service unavailable")
                expect(notice).to_have_attribute("data-unavailable-toast","")
                box=notice.bounding_box();assert 0<=box["y"]<=20 and box["x"]>=0 and box["x"]+box["width"]<=width,(width,box)
                expect(item).to_be_focused()
                expect(item).to_have_css("outline-style","solid")
                expect(item).to_have_css("outline-offset","-2px")
                assert not nav
            expect(d.locator('[role="status"]')).to_be_empty(timeout=7000)
            expect(d.get_by_role("button",name="Back",exact=True)).to_have_count(0)
            d.locator(".dialog-close button").click()
            expect(d).to_be_hidden();expect(p).to_have_title("ChatTPG · Guest chat")
            if width<=420:
                p.locator("#open-sidebar").click()
                expect(p.locator("#mobile-home-signup")).to_be_visible()
                p.locator("#mobile-home-signup").click()
            else:
                p.locator("#demo-account-actions a[href$='#signup']").click()
            expect(p).to_have_title("Create your ChatTPG account")
            expect(d.locator('form[data-auth-method="email"] input')).to_be_visible()
            cta=d.locator(".guest-email-continue")
            # At narrow widths the signup trigger can leave the pointer over
            # the newly displayed Continue control. Check the exact real hover
            # color independently; then check the original resting-state color.
            if cta.evaluate("e=>e.matches(':hover')"):
                expect(cta).to_have_css("background-color","rgb(67, 67, 67)" if theme=="light" else "rgb(214, 214, 214)")
                print(f"VERIFIED neutral hovered chooser CTA {width}x{height}",flush=True)
            p.mouse.move(1,1)
            assert not cta.evaluate("e=>e.matches(':hover')"), "Resting-color check must not be hovered"
            expect(cta).to_have_css("background-color","rgb(32, 32, 32)" if theme=="light" else "rgb(245, 245, 245)")
            expect(cta).to_have_css("color","rgb(255, 255, 255)" if theme=="light" else "rgb(32, 32, 32)")
            expect(d.locator("#dialog-description")).to_have_css("box-shadow","none")
            p.keyboard.press("Escape")
            expect(d).to_be_hidden()
            expect(p.locator("#mobile-home-signup" if width<=420 else "#demo-account-actions a[href$='#signup']")).to_be_focused()
            if width<=420:
                p.locator("#close-sidebar").click()
            trigger.click()
            method=d.locator('form[data-auth-method="email"]');expect(method).to_be_visible()
            method.locator("input").fill("test@example.test");method.get_by_role("button",name="Continue with email").click();expect(p.get_by_role("heading",name="Secure route fixture")).to_be_visible()
            assert len(nav)==1
            marker=p.evaluate("JSON.parse(sessionStorage.getItem('oxygen.auth.method.v1'))")
            assert marker["method"]=="email" and not marker["signup"]
            assert "test@example.test" not in p.url
            if width==390:
                # Config is not an authority for a different host. Fail closed
                # before navigation and never show an active provider logo.
                cfg["expectedOrigin"]="https://incorrect.invalid"
                p.goto(APP);trigger.click()
                expect(d.locator('[role="status"]')).to_have_text("Sign-in is currently unavailable.")
                expect(d.locator('a[data-auth-method]')).to_have_count(0)
                expect(d.locator('[data-auth-method="google"] img')).to_have_count(0)
                expect(d.locator('[data-auth-method="email"]')).to_have_attribute("aria-disabled","true")
                assert len(nav)==1
                # Optional providers only become real-route choices when the
                # real server configuration advertises them.
                cfg.update(expectedOrigin=HOST,appleEnabled=True,phoneEnabled=True)
                p.goto(APP);trigger.click()
                expect(d.locator('a[data-auth-method="apple"]')).to_have_attribute("href","/auth/firebase/login")
                expect(d.locator('a[data-auth-method="phone"]')).to_have_attribute("href","/auth/firebase/login")
                expect(d.locator('a[data-auth-method="apple"]')).to_have_accessible_name("Continue with Apple")
                mark=d.locator('a[data-auth-method="apple"] img:visible')
                expect(mark).to_have_count(1)
                assert mark.evaluate("img=>img.complete&&img.naturalWidth>0")
                expect(d.locator('a[data-auth-method="phone"]')).to_have_accessible_name("Continue with phone")
                assert len(nav)==1
            assert not errors,errors
            assert not unexpected,unexpected
            ctx.close()
            print(f"PASS compact method chooser {width}x{height}",flush=True)
        b.close()
if __name__=="__main__":run()
