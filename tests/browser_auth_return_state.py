"""Owned auth history: simulate provider navigation and Back without real identity."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from backend.guest_static import GuestStatic
from tests.browser_auth_reset import FILES,ORIGIN,ROOT
APP=ORIGIN+"/chattpg/";LOGIN=ORIGIN+"/auth/firebase/login";PROVIDER=ORIGIN+"/fixture-provider-return"
BRIDGE=r"""export function createOxygenFirebaseBridge(cfg){
 return {googleLogin:async()=>{throw Error("fixture popup")},signup:async()=>{},
 cancelVerification:async()=>{},hasGoogleRedirect:()=>sessionStorage.getItem("qa:pending")!==null,
 startGoogleRedirect:async()=>{window.launches++;sessionStorage.setItem("qa:pending","1");location.assign("/fixture-provider-return");return new Promise(()=>{});},
 finishGoogleRedirect:async()=>{await new Promise(resolve=>{window.resolveReturn=resolve});sessionStorage.removeItem("qa:pending");return "redirect_incomplete";}
 };
}"""
def run():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),ignore_default_args=["--disable-back-forward-cache"])
        for w,h,signup in [(1363,936,False),(390,844,True)]:
            c=b.new_context(viewport={"width":w,"height":h},has_touch=w<500,is_mobile=w<500,service_workers="block")
            errors=[];denied=[]
            def route(r):
                u=urlsplit(r.request.url)
                if u.netloc!="oxygen.example" or r.request.method!="GET":denied.append(u.path);return r.abort()
                if u.path.startswith("/chattpg/"):
                    key=u.path[len("/chattpg/"):] or "index.html"
                    if key in guest.assets:
                        mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body,headers={"referrer-policy":"no-referrer"})
                if u.path=="/fixture-provider-return":return r.fulfill(content_type="text/html",body="<h1>Local provider navigation fixture</h1>")
                if u.path=="/auth/firebase/config":
                    return r.fulfill(json={"enabled":True,"expectedOrigin":ORIGIN,"signupEnabled":True,"googleEnabled":True,"googleRedirectEnabled":True,"qrEnabled":True})
                if u.path in ("/auth/firebase/art/google-g.png","/auth/firebase/art/apple-black.png","/auth/firebase/art/apple-white.png"):
                    return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art"/u.path.rsplit("/",1)[-1],content_type="image/png")
                if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=BRIDGE)
                if u.path in FILES:
                    mime,data=FILES[u.path];return r.fulfill(content_type=mime,body=data)
                return r.abort()
            c.route("**/*",route);c.add_init_script("window.launches=0")
            p=c.new_page();p.set_default_timeout(18000);p.on("pageerror",lambda err:errors.append(str(err)))
            p.goto(APP)
            if signup and w <= 420:
                p.locator("#open-sidebar").click()
                trigger=p.locator("#mobile-home-signup")
            else:
                trigger=p.locator("#demo-account-actions a[href$='#signup']" if signup else "#demo-account-actions a:visible").first
            trigger.click();d=p.locator("#info.guest-auth-chooser")
            expect(d.locator("#guest-auth-email")).to_be_visible()
            def layout():
                return d.evaluate("""e=>{let r=e.getBoundingClientRect(),s=getComputedStyle(e);
                  return {w:r.width,h:r.height,x:r.x,y:r.y,radius:s.borderRadius,padding:s.padding,theme:document.documentElement.dataset.theme,
                    title:e.querySelector('#dialog-title').textContent,rows:Array.from(e.querySelectorAll('[data-auth-method]')).map(x=>x.dataset.authMethod)};
                }""")
            initial=layout();d.locator('a[data-auth-method="google"]').click()
            expect(p).to_have_url(PROVIDER);expect(p.get_by_role("heading",name="Local provider navigation fixture")).to_be_visible()
            p.go_back(wait_until="domcontentloaded");expect(p).to_have_url(LOGIN+("#signup" if signup else ""))
            # The tab marker is not authentication. While the simulated bridge
            # is unresolved, display no credential form or intermediate card.
            expect(p.locator("#status")).to_have_text("Checking sign-in…")
            # Keep the real status in the accessibility tree without painting
            # a progress badge. The visual loader carries no success claim.
            expect(p.locator("#status")).to_have_attribute("role","status")
            expect(p.locator("#status")).to_have_css("clip-path","inset(50%)")
            assert p.locator(".auth-column").evaluate("e=>getComputedStyle(e,'::after').animationName")=="chattpg-auth-wait"
            expect(p.locator("#auth-title")).to_be_hidden()
            expect(p.locator("#auth-form")).to_be_hidden()
            expect(p.locator(".auth-column")).to_have_css("box-shadow","none")
            expect(p.locator(".auth-column")).to_have_css("border-top-width","0px")
            expect(p.locator(".auth-brand")).to_contain_text("ChatTPG")
            expect(p).to_have_url(LOGIN+("#signup" if signup else ""))
            p.evaluate("window.resolveReturn()")
            expect(p).to_have_url(APP);expect(d).to_be_hidden()
            assert p.evaluate("window.launches")==0 # Back never launches provider again.
            expect(p.get_by_role("button",name="Continue with Google in a popup")).to_have_count(0)
            if signup and w<=420:p.locator("#open-sidebar").click()
            trigger.click();expect(d.locator("#guest-auth-email")).to_be_visible()
            assert layout()==initial,(layout(),initial)
            expect(d.locator("#guest-auth-email")).to_have_value("")
            expect(d.get_by_role("button",name="Back",exact=True)).to_have_count(0)
            for action in ["escape","close"]:
                if action=="escape":p.keyboard.press("Escape")
                else:d.locator(".dialog-close button").click()
                expect(d).to_be_hidden()
                # The new clean Back returns home; the user explicitly reopened
                # their original visible trigger (including the mobile drawer).
                # Closing the picker must restore focus to that exact trigger,
                # rather than the older auto-opened hidden drawer case.
                expect(trigger).to_be_focused()
                trigger.click();expect(d.locator("#guest-auth-email")).to_be_visible()
                assert layout()==initial,(action,layout(),initial)
            assert not errors and not denied,(errors,denied)
            c.close();print(f"PASS {w}x{h}: provider Back returns clean guest landing, explicit choice opens same {'signup' if signup else 'login'} picker, escape/X reopen same geometry",flush=True)
        b.close()

# Simulate the published native flow, not merely a bridge return string.
# No real accounts, credentials, provider networks, or session endpoints.
NATIVE_BRIDGE=r"""import {nativeFirebaseFlow} from '/auth/firebase/flow.mjs';
export function createOxygenFirebaseBridge(config){
 const mark=x=>{const k='qa:native-calls';const a=JSON.parse(sessionStorage.getItem(k)||'[]');a.push(x);sessionStorage.setItem(k,JSON.stringify(a));};
 const mode=()=>sessionStorage.getItem('qa:native-mode')||'cancel';
 const sdk={GoogleAuthProvider:class{setCustomParameters(){}},signInWithRedirect:async()=>{mark('redirect');location.assign('/fixture-provider-return');return new Promise(()=>{});},getRedirectResult:async()=>{mark('result');if(mode()==='network')throw Object.assign(Error('fixture'),{code:'auth/network-request-failed'});if(mode()==='quota')throw Object.assign(Error('fixture'),{code:'auth/too-many-requests'});return null;},signOut:async()=>{mark('signout')},signInWithPopup:async()=>{mark('popup');throw Object.assign(Error('fixture closed'),{code:'auth/popup-closed-by-user'})}};
 return nativeFirebaseFlow({...config,auth:{},sdk,location,request:async()=>{mark('server-exchange');throw Error('No actual session exchange permitted')},getRedirectAuth:config.googleRedirectEnabled?()=>({}):null,redirectProject:'fixture-only'});
}"""
def run_native_guards():
    guest=GuestStatic(ROOT/"public-preview-dist");guest.enable_signup()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"))
        for width,height in [(1363,936),(390,844)]:
            for mode in ("cancel","network","quota","popup-cancel"):
                ctx=b.new_context(viewport={"width":width,"height":height},is_mobile=width<500,has_touch=width<500,service_workers="block");denied=[];errors=[]
                def route(r):
                    u=urlsplit(r.request.url)
                    if u.netloc!="oxygen.example" or r.request.method!="GET":denied.append(u.path);return r.abort()
                    if u.path.startswith("/chattpg/"):
                        key=u.path[len("/chattpg/"):] or "index.html"
                        if key in guest.assets:
                            mime,body=guest.assets[key];return r.fulfill(content_type=mime,body=body)
                    if u.path=="/fixture-provider-return":return r.fulfill(content_type="text/html",body="<h1>Synthetic provider chooser</h1>")
                    if u.path=="/auth/firebase/config":return r.fulfill(json=dict(enabled=True,expectedOrigin=ORIGIN,signupEnabled=True,googleEnabled=True,googleRedirectEnabled=mode!="popup-cancel",qrEnabled=True))
                    if u.path=="/auth/firebase/bridge.mjs":return r.fulfill(content_type="text/javascript",body=NATIVE_BRIDGE)
                    if u.path in ("/auth/firebase/art/google-g.png","/auth/firebase/art/apple-black.png","/auth/firebase/art/apple-white.png"):
                        return r.fulfill(path=ROOT/"guest/unified-auth-ui/provider-art"/u.path.rsplit("/",1)[-1],content_type="image/png")
                    if u.path in FILES:
                        mime,body=FILES[u.path];return r.fulfill(content_type=mime,body=body)
                    return r.abort()
                ctx.route("**/*",route);page=ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)));page.goto(APP);page.evaluate("x=>sessionStorage.setItem('qa:native-mode',x)",mode)
                page.locator("#demo-account-actions a:visible").first.click();d=page.locator("#info.guest-auth-chooser");d.locator('a[data-auth-method="google"]').click()
                if mode=="popup-cancel":
                    expect(page).to_have_url(LOGIN);expect(page.locator("#google-login")).to_be_enabled();page.locator("#google-login").click()
                else:
                    expect(page).to_have_url(PROVIDER);page.go_back(wait_until="domcontentloaded")
                expect(page).to_have_url(APP)
                if mode in ("cancel","popup-cancel"):
                    expect(d).to_be_hidden();page.locator("#demo-account-actions a:visible").first.click();expect(d).to_be_visible();expect(d.locator('[role="status"]')).to_be_empty()
                else:
                    expect(d).to_be_visible();expect(d.locator('[role="status"]')).to_contain_text("Check your connection" if mode=="network" else "Too many sign-in attempts")
                expect(d.locator('a[data-auth-method="google"]')).to_have_text("Continue with Google")
                expect(d.locator("#guest-auth-email")).to_have_value("")
                assert page.evaluate("()=>JSON.parse(sessionStorage.getItem('qa:native-calls'))")==(["popup","signout"] if mode=="popup-cancel" else ["redirect","result","signout"])
                assert page.evaluate("()=>!sessionStorage.getItem('oxygen.google.redirect.v1.fixture-only')&&!sessionStorage.getItem('oxygen.auth.redirect-view.v1')&&!sessionStorage.getItem('oxygen.auth.return-picker.v1')")
                assert not denied and not errors,(denied,errors)
                ctx.close();print(f"PASS native Google {mode} {width}px: clean gate, no session exchange or automatic fallback",flush=True)
        b.close()

if __name__=="__main__":
    run();run_native_guards()
