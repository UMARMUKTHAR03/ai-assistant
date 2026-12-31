"""Built guest address-only entry and exact own-route one-time handoff."""
from pathlib import Path
from urllib.parse import urlsplit
import os
from playwright.sync_api import sync_playwright,expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES,ORIGIN,ROOT
APP=ORIGIN+"/chattpg/";LOGIN=ORIGIN+"/auth/firebase/login"
ADDRESS="local-fixture@example.test"
BRIDGE="""export function createOxygenFirebaseBridge(){return {login:async()=>{throw Error('fixture credentials not submitted')},signup:async()=>{throw Error('fixture credentials not submitted')},resetPassword:async()=>{},cancelVerification:async()=>{}}}"""
def run():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height,signup in [(1363,936,False),(500,850,True),(390,844,False),(320,568,True)]:
            c=b.new_context(viewport={"width":width,"height":height},is_mobile=width<500,has_touch=width<500,service_workers="block")
            unexpected=[];posts=[];errors=[]
            def route(r):
                u=urlsplit(r.request.url)
                assert ADDRESS not in r.request.url and ADDRESS not in (r.request.post_data or "")
                if r.request.method!="GET":posts.append(u.path);return r.abort()
                if u.netloc!="oxygen.example":unexpected.append(u.netloc);return r.abort()
                if u.path.startswith("/chattpg/"):
                    key=u.path[len("/chattpg/"):] or "index.html"
                    if key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body,headers={"referrer-policy":"no-referrer"})
                if u.path=="/auth/firebase/config":
                    return r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True,"googleEnabled":True,"qrEnabled":True})
                if u.path in ("/auth/firebase/art/google-g.png","/auth/firebase/art/apple-black.png","/auth/firebase/art/apple-white.png"):
                    return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art"/u.path.rsplit("/",1)[-1],content_type="image/png")
                if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path in FILES:
                    mime,data=FILES[u.path];return r.fulfill(content_type=mime,body=data)
                return r.abort()
            c.route("**/*",route);p=c.new_page();p.set_default_timeout(18000);p.on("pageerror",lambda err:errors.append(str(err)))
            p.goto(APP)
            if signup and width <= 420:
                p.locator("#open-sidebar").click()
                trigger=p.locator("#mobile-home-signup")
            else:
                trigger=p.locator("#demo-account-actions a[href$='#signup']" if signup else "#demo-account-actions a:visible").first
            trigger.click();d=p.locator("#info.guest-auth-chooser");field=d.locator("#guest-auth-email");send=d.get_by_role("button",name="Continue with email")
            expect(field).to_be_visible();expect(send).to_be_visible()
            label=d.locator('label[for="guest-auth-email"]')
            expect(field).to_have_accessible_name("Email address");expect(label).to_have_text("Email address")
            expect(label).to_be_visible();expect(label).to_have_css("pointer-events","none")
            assert field.evaluate("e=>e.matches(':placeholder-shown')")
            field.click();expect(field).to_be_focused()
            expect(label).to_have_css("top","0px")
            field.press("Tab");expect(send).to_be_focused()
            assert label.evaluate("e=>parseFloat(getComputedStyle(e).top)>0")
            send.press("Shift+Tab");expect(field).to_be_focused()
            field.fill("floated@example.test");field.press("Tab")
            expect(label).to_be_visible();expect(label).to_have_css("top","0px")
            # Populated but blurred state is the same CSS selector used for
            # autofill. Actual credential-manager behavior is not simulated.
            expect(send).to_be_focused();send.press("Shift+Tab")
            field.fill("");expect(field).to_be_focused()
            expect(field).to_have_css("outline-style","none")
            expect(field).to_have_css("border-top-width","1px")
            expect(field).to_have_css("border-top-color",send.evaluate("e=>getComputedStyle(e).backgroundColor"))
            p.emulate_media(forced_colors="active");expect(field).to_have_css("outline-style","solid");expect(field).to_have_css("outline-width","2px")
            p.emulate_media(forced_colors="none");expect(field).to_have_css("outline-style","none")
            assert d.locator("input").count()==1 and d.locator("input[type=password],input[name],textarea").count()==0
            for invalid in ("","bad","a@b"):
                field.fill(invalid);send.click()
                expect(field).to_have_attribute("aria-invalid","true")
                expect(d.locator("[role=status]")).to_have_text("Enter a valid email address")
                expect(p).to_have_url(APP)
                assert not posts
            expect(d.get_by_role("button",name="Back",exact=True)).to_have_count(0)
            for close_action in ("escape","x"):
                field.fill(ADDRESS);expect(field).not_to_have_attribute("aria-invalid","true")
                if close_action=="escape":p.keyboard.press("Escape")
                else:d.locator(".dialog-close button").click()
                expect(d).to_be_hidden()
                # The existing hidden DOM must already be blank BEFORE reopening.
                expect(p.locator("#guest-auth-email")).to_have_value("")
                trigger.click();expect(field).to_have_value("")
            field.fill(ADDRESS);send.click()
            expect(p).to_have_url(LOGIN+("#signup" if signup else ""))
            email=p.locator("#auth-email");pwd=p.get_by_label("ChatTPG password",exact=True)
            expect(email).to_have_value(ADDRESS);expect(email).not_to_be_editable();expect(pwd).to_be_focused()
            expect(p.locator("#auth-password-help")).to_be_hidden();assert p.evaluate("document.referrer")==ORIGIN+"/"
            expect(p.locator("#auth-form")).to_have_attribute("data-owned-password","")
            expect(p.locator(".auth-field:has(#auth-email) .auth-edit-address")).to_be_visible()
            expect(p.locator("#status")).to_have_text("")
            assert p.evaluate("sessionStorage.getItem('oxygen.auth.email-handoff.v1')") is None and not posts
            p.get_by_role("button",name="Edit email").click()
            expect(email).to_be_editable();expect(pwd).to_be_visible();expect(email).to_be_focused()
            expect(p.locator("#auth-form")).to_have_attribute("data-owned-password","")
            expect(p.locator(".auth-edit-address")).to_be_visible()
            email.fill("changed@example.test");p.get_by_role("button",name="Done editing email").click();expect(pwd).to_be_focused()
            assert not posts
            p.reload();expect(email).to_be_visible();expect(email).to_have_value("");expect(pwd).to_be_hidden()
            expect(p.locator("#google-login")).to_be_hidden()
            expect(p.get_by_role("link",name="Back to sign-in options")).to_be_visible()
            expect(p.get_by_role("button",name="Other sign-in methods")).to_have_count(0)
            email.fill(ADDRESS);email.press("Enter");expect(pwd).to_be_focused()
            p.get_by_role("link",name="Back to sign-in options").click()
            expect(p).to_have_url(APP)
            expect(p.locator("#info.guest-auth-chooser")).to_be_visible()
            expect(p.locator("#dialog-title")).to_have_text("Log in or sign up to ChatTPG")
            expect(p.locator("#guest-auth-email")).to_have_value("")
            p.keyboard.press("Escape")
            assert not posts
            # Stale/future/wrong intent/wrong origin invalidates the address rather than silently prefilling.
            if width==390:
                for offset,flag,ref,address in [(-31000,False,ORIGIN+"/",ADDRESS),(10000,False,ORIGIN+"/",ADDRESS),(0,True,ORIGIN+"/",ADDRESS),(0,False,"https://unrelated.test/",ADDRESS),(0,False,ORIGIN+"/","bad address")]:
                    p.goto(APP)
                    p.evaluate("""([offset,flag,address])=>{
                      sessionStorage.setItem('oxygen.auth.method.v1',JSON.stringify({method:'email',signup:false,expiresAt:Date.now()+60000}));
                      sessionStorage.setItem('oxygen.auth.email-handoff.v1',JSON.stringify({address,signup:flag,issuedAt:Date.now()+offset}));
                    }""",[offset,flag,address])
                    p.goto(LOGIN,referer=ref);expect(email).to_have_value("");expect(pwd).to_be_hidden()
                    assert p.evaluate("sessionStorage.getItem('oxygen.auth.email-handoff.v1')") is None
            assert not posts and not unexpected and not errors,(posts,unexpected,errors)
            c.close();print(f"PASS inline guest address {width}x{height} {'signup' if signup else 'login'} validation, cancel, handoff, edit, reload and no address network transfer",flush=True)
        b.close()

# The invalid field keeps its own distinct single-edge keyboard focus in both
# palettes. The provider is never entered and invalid data never leaves the page.
def run_invalid_focus():
    import re
    def rgb(value):
        numbers=re.findall(r"\d+",value)
        assert value.startswith("rgb") and len(numbers)>=3,value
        return tuple(int(x) for x in numbers[:3])
    def luminance(value):
        c=rgb(value)
        return sum((v/255/12.92 if v/255<=.04045 else ((v/255+.055)/1.055)**2.4)*k for v,k in zip(c,(.2126,.7152,.0722)))
    def contrast(a,b):
        x,y=sorted((luminance(a),luminance(b)));return (y+.05)/(x+.05)
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    measure=r"""e=>{const s=getComputedStyle(e),r=e.getBoundingClientRect();
      const bg=n=>{for(;n;n=n.parentElement){const c=getComputedStyle(n).backgroundColor;if(c!=='transparent'&&c!=='rgba(0, 0, 0, 0)')return c;}return 'rgb(255, 255, 255)';};
      return {border:s.borderTopColor,outer:bg(e.parentElement),inner:bg(e),width:r.width,height:r.height};}"""
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height in ((1363,936),(390,844)):
            for theme in ("light","dark"):
                c=b.new_context(viewport={"width":width,"height":height},is_mobile=width<500,has_touch=width<500,color_scheme=theme,service_workers="block");denied=[];errors=[]
                c.add_init_script("localStorage.setItem('oxygen-preview-theme',"+repr(theme)+")")
                def route(r):
                    u=urlsplit(r.request.url)
                    if u.netloc!="oxygen.example" or r.request.method!="GET":denied.append((r.request.method,u.path));return r.abort()
                    if u.path.startswith("/chattpg/"):
                        key=u.path[len("/chattpg/"):] or "index.html"
                        if key in guest.assets:
                            mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body)
                    if u.path=="/auth/firebase/config":return r.fulfill(json=dict(enabled=True,expectedOrigin=ORIGIN,signupEnabled=True,googleEnabled=True,qrEnabled=True))
                    if u.path.startswith("/auth/firebase/art/") and u.path.rsplit("/",1)[-1] in ("google-g.png","apple-black.png","apple-white.png"):
                        return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art"/u.path.rsplit("/",1)[-1],content_type="image/png")
                    if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=BRIDGE)
                    if u.path in FILES:
                        mime,body=FILES[u.path];return r.fulfill(content_type=mime,body=body)
                    return r.abort()
                c.route("**/*",route);p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
                for surface in ("guest","protected"):
                    if surface=="guest":
                        p.goto(APP);p.locator("#demo-account-actions a:visible").first.click();d=p.locator("#info.guest-auth-chooser");field=d.locator("#guest-auth-email");send=d.get_by_role("button",name="Continue with email");status=d.locator('[role="status"]')
                    else:
                        p.goto(LOGIN);field=p.locator("#auth-email");send=p.get_by_role("button",name="Continue with email");status=p.locator("#status")
                    expect(field).to_be_visible();field.fill("bad");send.click();expect(field).to_be_focused();expect(field).to_have_attribute("aria-invalid","true");expect(status).to_contain_text("Enter a valid email address")
                    expect(field).to_have_css("outline-style","none");expect(field).to_have_css("border-top-width","1px")
                    focused=field.evaluate(measure)
                    field.press("Tab");expect(send).to_be_focused();expect(field).to_have_attribute("aria-invalid","true");rest=field.evaluate(measure)
                    expect(field).to_have_css("border-top-width","1px");expect(field).to_have_css("outline-style","none")
                    send.press("Shift+Tab");expect(field).to_be_focused();expect(field).to_have_css("border-top-color",focused["border"])
                    assert contrast(focused["border"],rest["border"])>=3.0,(surface,theme,focused,rest)
                    for edge in (focused,rest):
                        assert contrast(edge["border"],edge["inner"])>=3.0 and contrast(edge["border"],edge["outer"])>=3.0,(surface,theme,edge)
                    assert (focused["width"],focused["height"])==(rest["width"],rest["height"]),(surface,focused,rest)
                    p.emulate_media(forced_colors="active");expect(field).to_have_css("outline-width","2px");expect(field).to_have_css("outline-style","solid")
                    p.emulate_media(forced_colors="none");expect(field).to_have_css("outline-style","none")
                    if os.getenv("FOCUS_EVIDENCE"):p.screenshot(path=str(Path(os.environ["FOCUS_EVIDENCE"])/f"invalid-email-{surface}-{width}-{theme}.png"))
                    print(f"PASS invalid {surface} {width} {theme}: focus/rest {contrast(focused['border'],rest['border']):.2f}:1, visible edge, stable geometry, forced colors",flush=True)
                assert not denied and not errors,(denied,errors);c.close()
        b.close()

if __name__=="__main__":
    run();run_invalid_focus()
