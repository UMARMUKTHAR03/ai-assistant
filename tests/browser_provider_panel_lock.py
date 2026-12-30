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
                    key=d.get_by_label("API key",exact=True)
                    expect(key).to_be_visible();expect(d).to_contain_text("API key, not your account password.")
                    expect(d.locator("summary")).to_have_count(0)
                    expect(d.get_by_role("checkbox")).to_have_count(0)
                    expect(d.get_by_role("button",name="Get models",exact=True)).to_have_count(0)
                    provider=d.get_by_label('Provider',exact=True);model=d.get_by_label('Model ID',exact=True)
                    provider.select_option('deepseek');model.fill('deepseek-chat');key.fill('synthetic-audit-only-key')
                    # A script-driven click does not attest to key or microphone sharing.
                    d.get_by_role('button',name='Connect',exact=True).evaluate("el=>el.click()")
                    assert not p.evaluate("window.providerMutationBusy()")
                    expect(key).to_have_value("synthetic-audit-only-key")
                    entered=Event();release=Event()
                    def discovery(*a,**kw):
                        entered.set()
                        if not release.wait(20):raise ValueError('fixture timeout')
                        return ('deepseek-chat','deepseek-reasoner')
                    try:
                        # Retire the route while authentic catalog validation
                        # is still pending. No Connect request can follow.
                        with patch('backend.providers.discover',side_effect=discovery):
                            d.get_by_role('button',name='Connect',exact=True).click()
                            assert entered.wait(5)
                            assert provider.evaluate("el=>Boolean(el.closest('[inert]'))")
                            assert model.evaluate("el=>Boolean(el.closest('[inert]'))")
                            assert key.evaluate("el=>Boolean(el.closest('[inert]'))")
                            p.locator('#full-settings-back').click();expect(d).to_have_count(0)
                            release.set()
                            ready(p,"!window.providerMutationBusy() && chatReady && workspaceStatusResolved")
                            assert not p.evaluate("Boolean(window.personalProvider)")
                            p.evaluate("window.openProviderSettings()")
                            expect(key).to_be_visible()
                            expect(key).to_have_value("")
                        # Exact model mismatch fails closed, exposes only
                        # authenticated candidate IDs, drops the pending key.
                        provider.select_option('deepseek');model.fill('not-in-catalog');key.fill('synthetic-second-key')
                        with patch('backend.providers.discover',return_value=('deepseek-chat','deepseek-reasoner')):
                            d.get_by_role('button',name='Connect',exact=True).click()
                            expect(d).to_contain_text("not available in this key’s supported catalog")
                            expect(key).to_have_value("")
                            expect(key).to_be_focused()
                            assert not p.evaluate("Boolean(window.personalProvider)")
                            assert d.locator("datalist option").evaluate_all("els=>els.map(e=>e.value)")==['deepseek-chat','deepseek-reasoner']
                        model.fill('deepseek-chat');key.fill('synthetic-third-key')
                        with patch('backend.providers.discover',return_value=('deepseek-chat','deepseek-reasoner')):
                            d.get_by_role('button',name='Connect',exact=True).click()
                            expect(d.get_by_text("Connected",exact=True)).to_be_visible()
                            ready(p,"window.personalProvider?.unifiedSpeech && chatReady && !window.providerMutationBusy()")
                        expect(key).to_have_value("")
                        old=p.evaluate("window.personalProvider.revision")
                        model.fill('deepseek-reasoner')
                        with patch('backend.providers.discover',side_effect=AssertionError("same key must not rediscover")) as lookup:
                            d.get_by_role('button',name='Connect',exact=True).click()
                            ready(p,"window.personalProvider?.model==='deepseek-reasoner' && !window.providerMutationBusy()")
                            lookup.assert_not_called()
                        assert p.evaluate("window.personalProvider.revision")!=old
                        with server.accounts.lock:
                            for name in list(server.accounts.buckets):
                                if name.startswith("provider:"):server.accounts.buckets.pop(name)
                        model.fill("new-model-id")
                        with patch('backend.providers.discover',return_value=('new-model-id',)) as lookup:
                            d.get_by_role('button',name='Connect',exact=True).click()
                            ready(p,"window.personalProvider?.model==='new-model-id' && !window.providerMutationBusy()")
                            assert lookup.call_args.args[:2]==("deepseek","synthetic-third-key")
                        assert p.evaluate("!window.personalSpeech?.stt && !window.personalSpeech?.tts")
                        d.get_by_role('button',name='Disconnect',exact=True).click()
                        expect(d.get_by_text("Disconnected.",exact=True)).to_be_visible()
                        assert not p.evaluate("Boolean(window.personalProvider)")
                    finally:
                        release.set()
                    assert not blocked and not errors,(blocked,errors)
                    ctx.close()
                    print(f"PASS {width}x{height}: one-click exact model, lock/cancel, verified mismatch recovery, same-key model switch without rediscovery, disconnect",flush=True)
        finally:
            browser.close();server.shutdown();server.server_close()

if __name__=="__main__":run()
