"""Local synthetic web UI test; no real provider, Chromium navigation or uploads."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from tests.sidebar_entry import sidebar_action, search_action, sidebar_more
from tests.browser_assistant_controls import Quiet, MEDIA, ready
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs

FIXTURE = """
const original=request;
window.searchFixture={actions:[],state:{active:false,restricted:true,control:"dot"},defer:false,fail:false,empty:false,waits:[]};
request=async(path,opts)=>{
 if(path!=="/api/browser")return original(path,opts);
 const fx=window.searchFixture;
 if(!opts)return {...fx.state};
 const body=JSON.parse(opts.body);fx.actions.push(body);
 if(body.action==="search"){
   if(fx.httpQuota)return original(path,opts);
   if(fx.fail)throw Error("The configured search provider could not return valid results.");
   const value={...fx.state,search:{query:body.query,source:"Wikipedia article search (limited; not general web search)",results:fx.empty?[]:[
   {title:"<script>literal</script>",publisher:"Wikipedia (EN)",detail:"provider snippet",url:"https://docs.python.org/3/",browserAllowed:true},
   {title:"Outside",detail:"open externally",url:"https://other.example/",browserAllowed:false},
   {title:"Unsafe fixture",detail:"must not create a link",url:"https://0x7f.1/",browserAllowed:true},
   {title:"Credentials fixture",url:"https://user:private@other.example/",browserAllowed:true}]}};
   if(fx.defer)return new Promise(resolve=>{
     const pending={signal:opts.signal,finish:()=>resolve(value)};
     fx.waits.push(pending);fx.finish=pending.finish;
   });
   return value;
 }
 if(body.action==="navigate")fx.state={active:true,restricted:true,url:body.url,control:"dot",width:800,height:600};
 return {...fx.state};
};
"""

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in ((1363,936),(320,568)):
                touch=w<600
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
                outside=[]
                ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else outside.append(r.request.url) or r.abort())
                ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
                    "name":"Browser fixture","email":secrets.token_hex(6)+"@example.test","password":secrets.token_urlsafe(18)}).ok
                p=ctx.new_page();errors=[];p.on("pageerror",lambda e:errors.append(str(e)))
                p.goto(origin,wait_until="domcontentloaded");ready(p,"window.account&&!document.querySelector('#message').disabled")
                p.evaluate("() => {"+FIXTURE+"}")
                l=p.locator
                if touch:sidebar_action(p,"#dot-mode-btn")
                else:l("#dot-mode-btn").click()
                def openpane():
                    l("#assistant-menu summary").click();l("#assistant-computer").click()
                    expect(l("#browser-form")).to_be_visible()
                openpane()
                address=l("#browser-url");results=l("#browser-search-results")
                review=l("#browser-direct-link")
                # A named YouTube destination is not a generic search query.
                address.fill("YouTube");l("#browser-search-submit").click()
                expect(review).to_be_visible()
                expect(review).to_contain_text("cannot provide the interactive YouTube experience")
                yt=review.get_by_role("link",name="Open in your browser (new tab)")
                expect(yt).to_have_attribute("href","https://www.youtube.com/")
                assert p.evaluate("searchFixture.actions.length")==0 and not outside
                expect(review.get_by_role("button",name="Open in TOD browser")).to_have_count(0)
                address.fill("Search YouTube for Tamil + Python");address.press("Enter")
                expect(yt).to_have_attribute("href","https://www.youtube.com/results?search_query=Tamil+%2B+Python")
                review.get_by_role("button",name="Cancel",exact=True).click()
                expect(review).to_be_hidden()
                # An actually configured managed browser uses a specific reviewed route.
                address.fill("Open Google");address.press("Enter")
                expect(review.get_by_role("button",name="Open in TOD browser")).to_be_visible()
                assert p.evaluate("searchFixture.actions.length")==0
                review.get_by_role("button",name="Open in TOD browser").click()
                ready(p,"searchFixture.actions.some(x=>x.action==='navigate'&&x.url==='https://www.google.com/')")
                p.evaluate("searchFixture.actions=[]")
                address.fill("Oxygen keyword test");address.press("Enter")
                expect(results).to_be_visible()
                expect(results.locator("h3")).to_be_focused()
                expect(results).to_contain_text("<script>literal</script>")
                expect(results).to_contain_text("Wikipedia article search (limited; not general web search)")
                expect(results).to_contain_text("Wikipedia (EN)")
                expect(results.locator("script")).to_have_count(0)
                expect(results.get_by_role("button",name="Open in TOD browser")).to_have_count(1)
                expect(results).to_contain_text("Outside the managed browser")
                external=results.get_by_role("link",name="Open in your browser (new tab)")
                expect(external).to_have_count(2)
                unlisted=results.locator("article").filter(has_text="Outside").get_by_role("link")
                expect(unlisted).to_have_attribute("href","https://other.example/")
                expect(unlisted).to_have_attribute("target","_blank")
                expect(unlisted).to_have_attribute("rel","noopener noreferrer")
                expect(unlisted).to_have_attribute("referrerpolicy","no-referrer")
                assert not outside, "Result rendering must not open or fetch external destinations."
                # This is a user-initiated external new tab, not a request to
                # the managed browser. Intercept the destination; no real site
                # is loaded and no request leaves this test.
                visits=[]
                def external_fixture(route):
                    visits.append(route.request.headers)
                    route.fulfill(status=200,content_type="text/html",body="<title>External fixture</title><p>Opened externally</p>")
                ctx.route("https://other.example/",external_fixture)
                with p.expect_popup() as popup:
                    unlisted.click()
                tab=popup.value
                tab.wait_for_load_state()
                assert tab.url=="https://other.example/"
                assert tab.evaluate("window.opener === null")
                assert visits and not visits[0].get("referer"),visits
                assert p.evaluate("searchFixture.actions.length")==1
                tab.close()
                ctx.unroute("https://other.example/",external_fixture)
                assert not outside
                expect(l("#browser-control-bar")).to_be_hidden()
                assert p.evaluate("searchFixture.actions[0].action==='search'")
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                results.get_by_role("button",name="Open in TOD browser").click()
                expect(results).to_be_hidden()
                ready(p,"searchFixture.actions.some(x=>x.action==='navigate'&&x.url==='https://docs.python.org/3/')")
                address.fill("docs.python.org/3/tutorial/index.html")
                address.press("Enter")
                ready(p,"searchFixture.actions.filter(x=>x.action==='navigate').length===2")
                p.evaluate("searchFixture.empty=true")
                address.fill("empty query");l("#browser-search-submit").click()
                expect(results).to_contain_text("No displayable matches")
                results.get_by_role("button",name="Return to browser page").click()
                expect(results).to_be_hidden()
                expect(address).to_be_focused()
                p.evaluate("searchFixture.fail=true")
                address.fill("failed query");address.press("Enter")
                expect(l("#browser-status")).to_contain_text("could not return valid results")
                expect(results).to_be_hidden()
                p.evaluate("searchFixture.fail=false;searchFixture.empty=false")
                before=p.evaluate("searchFixture.actions.length")
                address.fill("x"*161);address.press("Enter")
                expect(l("#browser-status")).to_contain_text("1–160 characters")
                assert p.evaluate("searchFixture.actions.length")==before
                # Exercise the real workspace request() JSON error handling,
                # with a synthetic HTTP quota response and no remote request.
                def quota(route):
                    assert route.request.post_data_json=={"action":"search","query":"quota","manual":False}
                    route.fulfill(status=429,json={"error":"Shared free web search limit reached.","retryAfter":2})
                p.route(origin+"/api/browser",quota)
                p.evaluate("searchFixture.httpQuota=true")
                address.fill("quota");address.press("Enter")
                expect(l("#browser-status")).to_contain_text("Try searching again in about")
                expect(l("#browser-search-submit")).to_be_disabled()
                expect(l("#browser-form button[type=submit]:not(#browser-search-submit)")).to_be_enabled()
                expect(l("#browser-search-submit")).to_be_enabled(timeout=5000)
                p.unroute(origin+"/api/browser",quota)
                # Stop the local wait (not a promise to cancel provider work).
                # Deliberately ignore abort in this deferred provider fixture;
                # the client must still free its queue and fence the late reply.
                p.evaluate("searchFixture.httpQuota=false;searchFixture.defer=true")
                before=p.evaluate("searchFixture.actions.length")
                address.fill("stop slow fixture");address.press("Enter")
                ready(p,"searchFixture.waits.length===1")
                stop=l("#browser-stop-search")
                expect(stop).to_be_visible()
                expect(stop).to_be_enabled()
                if touch:
                    assert stop.bounding_box()["height"]>=44
                expect(l("#browser-search-submit")).to_be_disabled()
                stop.click()
                expect(l("#browser-status")).to_contain_text("The provider may already have received your query")
                expect(l("#browser-form")).to_have_attribute("aria-busy","false")
                assert p.evaluate("searchFixture.waits[0].signal instanceof AbortSignal && searchFixture.waits[0].signal.aborted")
                expect(address).to_be_focused()
                expect(stop).to_be_hidden()
                p.evaluate("searchFixture.defer=false")
                address.fill("fresh fixture");address.press("Enter")
                expect(results).to_contain_text("Search results for fresh fixture")
                assert p.evaluate("searchFixture.actions.length")==before+2
                p.evaluate("searchFixture.waits[0].finish()")
                p.wait_for_timeout(200)
                expect(results).to_contain_text("Search results for fresh fixture")
                assert "stop slow fixture" not in results.inner_text()
                p.evaluate("searchFixture.defer=true")
                before=p.evaluate("searchFixture.actions.length")
                address.fill("private late fixture")
                p.evaluate("""() => {const form=document.querySelector('#browser-form');
                    form.requestSubmit(); form.dispatchEvent(new Event('submit',{cancelable:true}));}""")
                ready(p,"searchFixture.waits.length===2")
                assert p.evaluate("searchFixture.actions.length")==before+1
                expect(l("#browser-form")).to_have_attribute("aria-busy","true")
                l("#browser-close").click();expect(l("#browser-pane")).to_be_hidden()
                assert address.input_value()==""
                assert p.evaluate("searchFixture.waits[1].signal.aborted")
                # Reopen and verify an unresolved old request does not block
                # a new search; resolve it only after the new result appears.
                p.evaluate("searchFixture.defer=false")
                openpane()
                expect(results).to_be_hidden()
                address.fill("after close fixture");address.press("Enter")
                expect(results).to_contain_text("Search results for after close fixture")
                p.evaluate("searchFixture.waits[1].finish()")
                p.wait_for_timeout(200)
                expect(results).to_contain_text("Search results for after close fixture")
                assert "private late fixture" not in results.inner_text()
                # The partial release still searches but never advertises
                # or starts an unverified managed browser.
                p.evaluate('searchFixture.state={active:false,restricted:true,control:"dot",managedAvailable:false}')
                expect(l("#browser-welcome")).to_contain_text("Search here to see results in this pane")
                go=l("#browser-form button[type=submit]:not(#browser-search-submit)")
                expect(go).to_be_enabled()
                expect(go).to_have_text("Review link")
                expect(l("#browser-search-submit")).to_be_enabled()
                before=p.evaluate("searchFixture.actions.length")
                direct=l("#browser-direct-link")
                # No HTTP/API request or external tab merely from typing or
                # submitting a URL. The explicitly reviewed anchor must be
                # the only way to open it.
                address.fill("https://example.com/");address.press("Enter")
                expect(direct).to_contain_text("does not fetch it, send it to a search provider, or verify the destination")
                direct_link=direct.get_by_role("link",name="Open in your browser (new tab)")
                expect(direct_link).to_have_attribute("href","https://example.com/")
                expect(direct_link).to_have_attribute("target","_blank")
                expect(direct_link).to_have_attribute("rel","noopener noreferrer")
                expect(direct_link).to_have_attribute("referrerpolicy","no-referrer")
                expect(direct_link).to_be_focused()
                assert p.evaluate("searchFixture.actions.length")==before
                assert not outside
                direct_visits=[]
                def direct_fixture(route):
                    direct_visits.append(route.request.headers)
                    route.fulfill(status=200,content_type="text/html",body="<title>Direct fixture</title><p>Explicit external link</p>")
                ctx.route("https://example.com/",direct_fixture)
                with p.expect_popup() as popup:
                    direct_link.click()
                tab=popup.value;tab.wait_for_load_state()
                assert tab.url=="https://example.com/" and tab.evaluate("window.opener === null")
                assert direct_visits and not direct_visits[0].get("referer"),direct_visits
                tab.close()
                ctx.unroute("https://example.com/",direct_fixture)
                assert p.evaluate("searchFixture.actions.length")==before
                address.fill("example.com:443/path")
                expect(direct).to_be_hidden()
                # Explicit Search is also not allowed to upload a typed URL
                # during the fallback.
                l("#browser-search-submit").click()
                expect(direct_link).to_have_attribute("href","https://example.com/path")
                for unsafe in ("http://example.com/","https://127.0.0.1/","https://0x7f.1/","https://[::1]/","[::1]","localhost","localhost:3000","//example.com/","https://user:private@example.com/","https://app.local/","https://example.com:444/","file:///etc/passwd","javascript:alert(1)"):
                    address.fill(unsafe);address.press("Enter")
                    expect(l("#browser-status")).to_contain_text("Enter a public HTTPS address")
                    expect(direct).to_be_hidden()
                    assert p.evaluate("searchFixture.actions.length")==before
                assert not outside
                assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
                address.fill("https://example.com/long?token=fixture-not-a-secret")
                go.click()
                expect(direct_link).to_have_attribute("href","https://example.com/long?token=fixture-not-a-secret")
                if touch:
                    assert direct_link.bounding_box()["height"]>=44
                l("#browser-close").click();expect(l("#browser-pane")).to_be_hidden()
                assert address.input_value()==""
                openpane()
                expect(direct).to_be_hidden()
                expect(direct_link).to_have_count(0)
                assert "fixture-not-a-secret" not in direct.inner_text()
                address.fill("example safe link");address.press("Enter")
                expect(results).to_contain_text("Opens in a separate tab")
                expect(results.get_by_role("button",name="Open in TOD browser")).to_have_count(0)
                expect(results.get_by_role("link",name="Open in your browser (new tab)")).to_have_count(2)
                assert p.evaluate("searchFixture.actions.length")==before+1
                assert not outside and not errors,(outside,errors)
                ctx.close()
                print(f"PASS {w}×{h}: keyword search, literal provider data, managed allowlist, explicit external new-tab isolation, URL navigation, empty/error, quota wait, focus, validation, duplicate submit, Stop/abort and late response isolation, explicit reviewed typed links, no external requests",flush=True)
            browser.close()
        finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
