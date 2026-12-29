"""Provider settings mutual-exclusion/retired discovery, real local fixture only."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread,Event
from unittest.mock import patch
import json,os,secrets
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from tests.browser_workspace_entry import Quiet
from tests.browser_assistant_controls import ready

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()))
        server.local_personal_keys=True;server.local_text_byok=True
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
        try:
            for width,height in ((1363,936),(320,568)):
                with patch.dict(os.environ,{"OXYGEN_LOCAL_AUDIO_BYOK":"1"}):
                    ctx=browser.new_context(viewport={"width":width,"height":height},has_touch=width<600,is_mobile=width<600,service_workers="block")
                    blocked=[];errors=[]
                    ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else blocked.append(r.request.url) or r.abort())
                    assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Audit Fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)}).ok
                    p=ctx.new_page();p.on("pageerror",lambda exc:errors.append(str(exc)));p.goto(origin)
                    ready(p,"window.account?.localTextBYOK && !document.querySelector('#message').disabled")
                    p.evaluate("window.openProviderSettings()")
                    d=p.get_by_role('dialog',name='Model & API')
                    key=d.get_by_placeholder('Paste your API key')
                    expect(key).to_be_visible();expect(d).to_contain_text("API key, not your account password.")
                    d.get_by_text('More settings',exact=True).click()
                    d.get_by_text('More connection options',exact=True).click()
                    d.get_by_label('Provider',exact=True).select_option('deepseek');key.fill('synthetic-audit-only-key')
                    entered=Event();release=Event()
                    def discovery(*a,**kw):
                        entered.set()
                        if not release.wait(20):raise ValueError('fixture timeout')
                        return ('deepseek-chat',)
                    try:
                        with patch('backend.providers.discover',side_effect=discovery):
                            d.get_by_role('button',name='Get models').click()
                            expect(d.get_by_role('status')).to_contain_text('Getting your models')
                            assert entered.wait(5)
                            ctl=d.get_by_text('Extended OpenAI / Gemini tools',exact=True)
                            assert ctl.evaluate("el=>Boolean(el.closest('[inert]'))")
                            ctl.evaluate("el=>el.click()") # even explicit dispatch cannot overwrite this draft.
                            expect(d.get_by_label('Provider',exact=True)).to_have_value('deepseek')
                            assert d.locator('.api-fields').first.evaluate("e=>e.inert")
                            release.set()
                            expect(d.get_by_text('Models loaded',exact=True)).to_be_visible()
                            expect(d.get_by_label("Model ID",exact=True)).to_be_focused()
                            expect(d.get_by_role('button',name='Change provider: DeepSeek')).to_be_visible()
                            d.get_by_role("button",name="Back",exact=True).click()
                            expect(key).to_be_visible();expect(key).to_have_value("")
                            expect(d.get_by_label('Provider',exact=True)).to_have_value('deepseek')
                        # Retire the entire route while discovery is in flight.
                        entered.clear();release.clear();key.fill('synthetic-second-key')
                        with patch('backend.providers.discover',side_effect=discovery):
                            d.get_by_role('button',name='Get models').click();assert entered.wait(5)
                            p.locator('#full-settings-back').click()
                            expect(d).to_have_count(0)
                            release.set()
                            ready(p,"!window.providerMutationBusy()")
                            p.evaluate("window.openProviderSettings()")
                            expect(d.get_by_placeholder('Paste your API key')).to_be_visible()
                            expect(d.get_by_text('Models loaded',exact=True)).to_have_count(0)
                            assert not p.evaluate("Boolean(window.personalProvider)")
                        # Reverse direction: while a voice catalog is pending,
                        # the main form must retain its typed key and be inert.
                        key.fill('synthetic-unsent-chat-draft')
                        d.get_by_text("More settings",exact=True).click()
                        d.get_by_text("Advanced voice settings",exact=True).click()
                        voice=d.locator('details:has(> summary:text-is("Advanced voice settings"))')
                        voice_key=voice.get_by_placeholder("Paste your own restricted key")
                        expect(voice_key).to_be_visible();voice_key.fill("synthetic-audio-key")
                        voice.get_by_role("checkbox").check()
                        entered.clear();release.clear()
                        def audio_discover(*a,**kw):
                            entered.set()
                            if not release.wait(20):raise ValueError('fixture timeout')
                            return "application/json",json.dumps({"models":[{"name":"models/gemini-transcribe-1"}]}).encode()
                        with patch("backend.personal_audio._fetch",side_effect=audio_discover):
                            voice.get_by_role("button",name="Get models",exact=True).click()
                            assert entered.wait(5)
                            assert key.evaluate("el=>Boolean(el.closest('[inert]'))")
                            expect(key).to_have_value("synthetic-unsent-chat-draft")
                            d.locator('.api-fields').first.get_by_text("Get models",exact=True).evaluate("el=>el.click()")
                            expect(key).to_have_value("synthetic-unsent-chat-draft")
                            release.set()
                            expect(voice.get_by_label("Choose supported model")).to_have_value("gemini-transcribe-1")
                            expect(key).to_have_value("synthetic-unsent-chat-draft")
                            voice.get_by_role("button",name="Back",exact=True).click()
                        d.get_by_role("button",name="Close",exact=True).click()
                        expect(d).to_have_count(0)
                    finally:
                        release.set()
                    assert not blocked and not errors,(blocked,errors)
                    ctx.close()
                    print(f"PASS {width}x{height}: secondary and primary forms locked, synthetic chat and voice catalogs mutually locked, correct result, focus restored, cancel/discard, retired response ignored",flush=True)
        finally:
            browser.close();server.shutdown();server.server_close()

if __name__=="__main__":run()
