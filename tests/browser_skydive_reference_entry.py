"""Visible footer and Sky Dive reference state; mock account only, no real devices."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import MEDIA, Quiet, ready, reveal_sky_tools, open_sky_tools


def run():
    proof = os.environ.get("OXYGEN_SKYDIVE_REFERENCE_PROOF")
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.environ.get("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h in ((1363,936),(390,844),(320,568),(667,375)):
                phone=w<=672
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=phone,is_mobile=phone,
                                        service_workers="block",reduced_motion="reduce")
                errors=[];external=[]
                def route(r):
                    if r.request.url.startswith(origin+'/'):return r.continue_()
                    external.append(r.request.url);return r.abort()
                ctx.route('**/*',route);ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+'/auth/register',headers={'Origin':origin},data={
                    'name':'Workspace QA','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(18)}).ok
                p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(origin,wait_until='domcontentloaded')
                ready(p,"window.account && !input.disabled && typeof window.openSkydive==='function'")
                def shot(label,element=None):
                    if proof:
                        path=Path(proof);path.mkdir(parents=True,exist_ok=True)
                        (element or p).screenshot(path=path/f"{w}-{label}.png",animations='disabled',caret='hide')
                if phone:p.locator('#sidebar-toggle').click()
                footer=p.locator('.sidebar-account-row')
                expect(footer.locator(':scope > button')).to_have_count(2)
                expect(footer.get_by_role('button',name='Account menu')).to_be_visible()
                launch=footer.get_by_role('button',name='Open Sky Dive')
                expect(launch).to_be_visible();expect(launch).to_have_attribute('title','Open Sky Dive')
                assert launch.locator('use').get_attribute('href')=='#icon-skydive'
                assert p.locator('#icon-skydive>path[fill-rule=evenodd]').count()==1
                assert p.locator('#icon-skydive rect').count()==0
                shot('launcher-footer',footer)
                launch.click();sky=p.locator('#skydive');field=sky.get_by_placeholder('Control computer',exact=True)
                expect(field).to_be_visible();expect(sky.locator('.sky-body')).to_be_hidden()
                expect(sky.locator('form button[type=submit]')).to_be_hidden()
                geometry=sky.locator('form').bounding_box()
                assert 47<=geometry['height']<=54 and geometry['width']<=359
                assert abs(geometry['x']+geometry['width']/2-w/2)<2
                def clear_of_navigation(el):
                    return el.evaluate("""el=>{
                        const a=el.getBoundingClientRect();
                        return [...document.querySelectorAll('#sidebar-toggle,#temp-chat-btn')].every(b=>{
                            const r=b.getBoundingClientRect();
                            return !r.width || !r.height || r.right<=a.left || a.right<=r.left ||
                                   r.bottom<=a.top || a.bottom<=r.top;
                        });
                    }""")
                if phone:assert clear_of_navigation(sky.locator('form')), "Pill overlaps navigation"
                shot('idle-composer')
                reveal_sky_tools(sky);x=sky.get_by_role('button',name='Stop and hide composer')
                expect(x).to_be_visible()
                if phone:assert clear_of_navigation(sky.locator(".sky-quick-tools")), "Hover tools obscure navigation"
                assert x.evaluate("el=>{const r=el.getBoundingClientRect();return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));}")
                x.click()
                expect(sky).to_be_hidden();expect(p.locator("#sky-open")).to_have_attribute("data-composer","paused")
                if phone:p.locator('#sidebar-toggle').click()
                launch.click();expect(field).to_have_value('')
                open_sky_tools(p)
                sky.get_by_role('button',name='Close Skydive').click()
                expect(sky).to_be_hidden()
                assert p.locator('#sky-open').get_attribute('data-composer') is None and p.evaluate('fx.micStarts===0 && fx.screenCalls===0')
                if phone:p.locator('#sidebar-toggle').click()
                account=p.locator('#account-menu-trigger');account.focus();p.keyboard.press('Enter')
                settings=p.locator('#account-menu-panel').get_by_role('button',name='Settings',exact=True)
                expect(settings).to_be_visible();settings.focus();p.keyboard.press('Enter')
                view=p.locator('#full-settings-view');expect(view).to_be_visible()
                picker=p.locator('#settings-category-picker')
                if picker.is_visible():picker.click()
                view.locator('[data-settings-cat=storage]').click()
                expect(view.locator('#full-settings-content')).to_contain_text('Usage')
                if picker.is_visible():picker.click()
                view.locator('[data-settings-cat=general]').click()
                view.locator(".settings-row").filter(has_text="Skydive").get_by_role("button",name="Skydive",exact=True).click()
                settings=p.get_by_role("dialog",name="Skydive settings")
                expect(settings).to_be_visible()
                settings.get_by_role("button",name="Visual guidance",exact=True).click()
                expect(settings).to_be_hidden()
                expect(sky.locator(".sky-body")).to_be_visible()
                assert p.evaluate("fx.micStarts===0 && fx.screenCalls===0")
                sky.get_by_role("button",name="Close Skydive").click()
                expect(sky).to_be_hidden()
                assert not errors and not external,(errors,external)
                print(f"PASS {w}x{h}: two footer buttons, neutral negative-space launcher, slim composer, hover/touch stop, restore, full close, account-keyboard Settings and Usage; no capture/network beyond loopback",flush=True)
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":run()
