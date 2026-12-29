"""Real signed-in local workspace UI; no production accounts or providers."""
from functools import partial
import os, secrets, uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from tests.browser_sidebar_navigation import sidebar_target
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet

HOLD = """
const fetchOriginal=window.fetch.bind(window);
window.fetch=(url,opts)=>{
  const response=fetchOriginal(url,opts);
  const parsed=new URL(url,location.href);
  if(parsed.pathname==='/api/status' && sessionStorage.getItem('hold-route')==='1') {
    sessionStorage.removeItem('hold-route');
    return response.then(value=>new Promise(resolve=>{window.releaseRoute=()=>resolve(value);}));
  }
  if(parsed.pathname==='/api/history' && parsed.searchParams.get('thread')==='dot' && sessionStorage.getItem('hold-tod')==='1') {
    sessionStorage.removeItem('hold-tod');
    return response.then(value=>new Promise((resolve,reject)=>{window.releaseTodHistory=()=>resolve(value);window.failTodHistory=()=>reject(new Error('fixture failure'));}));
  }
  return response;
};
"""


def run():
    expect.set_options(timeout=15000)
    proof=os.getenv('OXYGEN_WORKSPACE_TITLE_PROOF')
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f'http://127.0.0.1:{server.server_port}'
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking','--no-sandbox'])
            for w,h in [(1363,936),(390,844),(320,568)]:
                if os.getenv('OXYGEN_WORKSPACE_TITLE_VIEWPORT') not in (None,str(w)):continue
                mobile=w<=672
                ctx=browser.new_context(viewport={'width':w,'height':h},is_mobile=mobile,has_touch=mobile,reduced_motion='reduce',service_workers='block')
                ctx.add_init_script(HOLD)
                blocked=[]
                errors=[]
                def route(r):
                    if r.request.url.startswith(origin+'/'):return r.continue_()
                    blocked.append(r.request.url);return r.abort()
                ctx.route('**/*',route)
                def post(path,**values):
                    r=ctx.request.post(origin+path,data=values,headers={'Origin':origin});assert r.ok,r.text();return r.json()
                post('/auth/register',name='Title fixture',email=f'title{w}@example.test',password=secrets.token_urlsafe(20))
                data=post('/api/conversations',action='create',title='Selected chat fixture')
                conv=next(item for item in data['conversations'] if item['title']=='Selected chat fixture')
                p=ctx.new_page();p.set_default_navigation_timeout(90000);p.on('pageerror',lambda e:errors.append(str(e)))
                p.goto(origin,wait_until='domcontentloaded')
                p.wait_for_function('() => window.account && chatReady && activeThreadId==="__draft__"')
                l=p.locator
                def shot(name):
                    if proof:
                        Path(proof).mkdir(parents=True,exist_ok=True)
                        p.screenshot(path=str(Path(proof)/f'{w}-{name}.png'))
                def drawer():
                    if mobile and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
                        l('#sidebar-toggle').tap()
                def title(text):expect(p).to_have_title(text)
                title('ChatTPG')
                expect(l('.chat')).to_have_attribute('aria-label','ChatTPG chat')
                p.evaluate('async()=>await refreshProfile()')
                expect(l('.chat')).to_have_attribute('aria-label','ChatTPG chat')
                # Existing TOD data: use the real local chat endpoint, not a private file or account.
                post('/api/chat',threadId='dot',message='Existing TOD history fixture',requestId=str(uuid.uuid4()))
                drawer();p.evaluate("window.releaseTodHistory=window.failTodHistory=null;sessionStorage.setItem('hold-tod','1')")
                # Simulate a previous project draft/work bar before pressing TOD.
                p.evaluate("window.draftProject='Previous project';window.syncShell()")
                l('#dot-mode-btn').click()
                p.wait_for_function("() => typeof window.releaseTodHistory==='function'")
                title('ChatTPG · TOD')
                expect(l('.chat')).to_have_attribute('aria-label','TOD chat')
                expect(l('#attach')).to_have_accessible_name('Attachment options')
                p.evaluate('async()=>await refreshProfile()')
                expect(l('.chat')).to_have_attribute('aria-label','TOD chat')
                expect(l('#dot-intro')).to_be_hidden()
                expect(l('#dot-history-message')).to_have_text('Loading conversation…')
                expect(l('#dot-history-message')).to_be_visible()
                expect(l('.work-bar')).to_be_hidden()
                expect(l('#home-suggestions')).to_be_hidden()
                expect(l('#home-hero')).to_be_hidden()
                shot('tod-loading')
                p.evaluate('window.releaseTodHistory()')
                expect(l('#messages')).to_contain_text('Existing TOD history fixture')
                expect(l('#dot-intro')).to_be_hidden()
                expect(l('#dot-history-message')).to_be_hidden()
                # The same guard applies to reloading a private TOD link.
                p.evaluate("window.releaseTodHistory=window.failTodHistory=null;sessionStorage.setItem('hold-tod','1');sessionStorage.setItem('hold-route','1')")
                p.reload(wait_until='domcontentloaded')
                p.wait_for_function("() => typeof window.releaseRoute==='function'")
                # A known TOD route renders immediately, even while model
                # status is held. Only inference waits for readiness.
                expect(l('#workspace-route-message')).to_be_hidden()
                expect(l('#dot-history-message')).to_be_visible()
                expect(l('.work-bar')).to_be_hidden()
                expect(l('#home-suggestions')).to_be_hidden()
                expect(l('#dot-intro')).to_be_hidden()
                expect(l('#message')).to_be_disabled()
                if mobile:
                    expect(l('#sidebar-toggle')).to_be_visible()
                    expect(l('#sidebar-toggle')).to_have_attribute('aria-expanded','false')
                    l('#sidebar-toggle').click()
                    expect(l('#sidebar-toggle')).to_have_attribute('aria-expanded','true')
                    expect(l('#sidebar')).to_be_visible()
                    l('#sidebar-close-btn').click()
                    expect(l('#sidebar-toggle')).to_have_attribute('aria-expanded','false')
                else:
                    expect(l('#sidebar-toggle')).to_be_hidden()
                    expect(l('#sidebar-close-btn')).to_be_visible()
                expect(l('#thread-header-title')).to_be_hidden()
                expect(l('#profile-identity')).to_be_visible()
                expect(l('#assistant-menu')).to_be_visible()
                p.evaluate('window.releaseRoute()')
                p.wait_for_function("() => typeof window.releaseTodHistory==='function'")
                expect(l('#dot-intro')).to_be_hidden();expect(l('#dot-history-message')).to_be_visible()
                p.evaluate('window.releaseTodHistory()')
                expect(l('#messages')).to_contain_text('Existing TOD history fixture')
                # Title follows pages and their existing Back-to-chat actions.
                title('ChatTPG · TOD')
                for opener,destination,closer,expected in [('#sidebar-space-btn','#space-view','#space-view button[aria-label="Back to chat"]','Space'),('#sidebar-plugins-btn','#plugins-view',None,'Plugins'),('#account-settings','#full-settings-view','#full-settings-back','Settings')]:
                    drawer();sidebar_target(p,opener).click();expect(l(destination)).to_be_visible();title('ChatTPG · '+expected)
                    if closer: l(closer).click()
                    elif mobile: l('#plugins-view-back').click()
                    else:
                        # Plugin directory has sidebar navigation, not a visible Back button.
                        drawer();l('#dot-mode-btn').click()
                    title('ChatTPG · TOD')
                drawer();l('#sidebar-more-btn').click();expect(l('#sidebar-more-menu')).to_be_visible();title('ChatTPG · More')
                p.keyboard.press('Escape');expect(l('#sidebar-more-menu')).to_be_hidden();title('ChatTPG · TOD')
                drawer();l('.thread-row').filter(has_text='Selected chat fixture').locator('.thread-select').click()
                title('ChatTPG · Selected chat fixture');expect(l('#dot-intro')).to_be_hidden()
                expect(l('.chat')).to_have_attribute('aria-label','ChatTPG chat')
                p.reload(wait_until='domcontentloaded');title('ChatTPG · Selected chat fixture')
                drawer();l('#new-chat-btn').click();title('ChatTPG')
                # A collapsed desktop has exactly one visible sidebar control.
                if not mobile:
                    l('#sidebar-close-btn').click();expect(l('#sidebar-toggle')).to_be_hidden()
                    expect(l('#sidebar-close-btn')).to_have_attribute('aria-label','Expand sidebar')
                    expect(l('#sidebar-close-btn')).to_be_visible();assert l('#sidebar').bounding_box()['width']<=55
                    expect(l('#sidebar-backdrop')).to_be_hidden();shot('collapsed-rail')
                    l('#sidebar-close-btn').click()
                else:
                    drawer();l('#sidebar-close-btn').click();expect(l('#sidebar-backdrop')).to_be_hidden()
                    expect(l('#sidebar')).to_have_css('visibility','hidden')
                    assert l('#sidebar').bounding_box()['x']+l('#sidebar').bounding_box()['width']<=1
                    expect(l('#sidebar-toggle')).to_be_visible();shot('drawer-closed')
                    # The mobile More page is separate from the desktop hover menu.
                    if l('.phone-tabs').is_visible():
                        l('.phone-tabs button[aria-label="More"]').tap();title('ChatTPG · More')
                        l('.phone-more button[aria-label="Close More"]').tap();title('ChatTPG')
                # A rejected history request does not falsely assert an empty TOD.
                drawer();p.evaluate("window.releaseTodHistory=window.failTodHistory=null;sessionStorage.setItem('hold-tod','1')")
                l('#dot-mode-btn').click();p.wait_for_function("() => typeof window.failTodHistory==='function'")
                p.evaluate('window.failTodHistory()')
                expect(l('#dot-history-message')).to_contain_text('Could not load');expect(l('#dot-intro')).to_be_hidden()
                # Confirmed-empty separate account: no blue blend in Black theme.
                ctx.clear_cookies();post('/auth/register',name='Empty fixture',email=f'empty{w}@example.test',password=secrets.token_urlsafe(20))
                p.goto(origin+'/?thread=dot',wait_until='domcontentloaded')
                expect(l('#dot-intro')).to_be_visible();p.wait_for_function('() => chatReady')
                p.evaluate("applyTheme('black')")
                expect(l('.chat-header')).to_have_css('background-image','none')
                expect(l('.chat-header')).to_have_css('background-color','rgb(0, 0, 0)')
                expect(l('.chat')).to_have_css('background-color','rgb(0, 0, 0)')
                shot('black-empty-tod')
                assert not errors,errors
                assert not blocked,blocked
                ctx.close();print(f'PASS {w}x{h}: title navigation + reload, confirmed empty & loading/error guards, black theme, single sidebar',flush=True)
            browser.close()
        finally:server.shutdown()

if __name__=='__main__':run()
