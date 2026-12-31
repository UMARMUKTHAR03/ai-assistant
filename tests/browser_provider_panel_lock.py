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
from backend import deepseek_byok as bounds, personal_audio
from tests.test_deepseek_byok import stream
from tests.test_verified_typed_byok import gemini_text
import httpx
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
                    provider=d.get_by_label('Provider',exact=True);model=d.get_by_label('Choose model',exact=True)
                    models=lambda: d.locator("datalist option").evaluate_all("els=>els.map(e=>e.value)")
                    published={
                        'openai-typed':['gpt-6.3-astra','gpt-6.2-sol','gpt-6.1-terra','gpt-6-luna'],
                        'gemini-typed':['gemini-4-carbon','gemini-4-neon','gemini-helium','gemini-4-hydrogen','gemini-3.8-flash','gemini-3.6-flash','gemini-3.5-flash-lite','gemini-3.1-flash-lite'],
                        'anthropic':['claude-fable-5-2','claude-opus-5-6','claude-sonnet-5-6','claude-haiku-5-5'],
                        'groq':['openai/gpt-oss-120b','openai/gpt-oss-20b','qwen/qwen3.8-27b'],
                        'deepseek':['deepseek-flash','deepseek-v4-pro'],
                        'openrouter-free-key':['openrouter/free'],'agentrouter':[],
                    }
                    posts=[]
                    p.on('request',lambda r:posts.append(r.url) if r.method=='POST' and r.url.endswith(("/api/provider","/api/chat")) else None)
                    for name,ids in published.items():
                        provider.select_option(name)
                        assert set(ids)<=set(models()) and len(models())==len(set(models())),(width,name,models())
                        expect(model).to_have_value("")
                        expect(key).to_have_value("")
                        expect(d.locator("#provider-catalog-note")).to_contain_text(
                            "Leave model blank and Connect")
                        if name=="gemini-typed":
                            expect(d.locator('datalist option[value="gemini-4-neon"]')).to_have_attribute('label','gemini-4-neon · Paid tier only')
                            expect(d.locator('datalist option[value="gemini-3.5-flash-lite"]')).to_have_attribute('label','gemini-3.5-flash-lite · Free tier available')
                            model.fill("gemini-4-neon")
                            expect(d.locator("#provider-model-tier")).to_contain_text("Not available on the Gemini Free tier")
                    assert not posts
                    # Neutral keyboard outline remains visible in every theme.
                    for theme in ('light','dark','black'):
                        p.evaluate("(t)=>document.documentElement.dataset.theme=t",theme)
                        provider.focus();p.keyboard.press('Tab');expect(model).to_be_focused()
                        for field in (model,key):
                            expect(field).to_be_focused()
                            ring=field.evaluate("el=>{const s=getComputedStyle(el);return [s.outlineStyle,s.outlineWidth,s.outlineColor,s.color]}")
                            assert ring[:2]==["solid","2px"] and ring[2]==ring[3],(theme,ring)
                            if field==model:p.keyboard.press('Tab')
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
                            expect(d).to_contain_text("not available for chat with this key")
                            expect(key).to_have_value("")
                            expect(model).to_be_focused()
                            assert not p.evaluate("Boolean(window.personalProvider)")
                            assert d.locator("datalist option").evaluate_all("els=>els.map(e=>e.value)")==['deepseek-chat','deepseek-reasoner']
                        model.select_option('deepseek-chat')
                        with patch('backend.providers.discover',return_value=('deepseek-chat','deepseek-reasoner')):
                            d.get_by_role('button',name='Connect',exact=True).click()
                            expect(d.get_by_text("Connected",exact=True)).to_be_visible()
                            ready(p,"window.personalProvider?.unifiedSpeech && chatReady && !window.providerMutationBusy()")
                        expect(key).to_have_value("")
                        actual_models=p.evaluate("window.personalProvider.models")
                        assert actual_models==models()==['deepseek-chat','deepseek-reasoner']
                        expect(d.locator("#provider-catalog-note")).to_contain_text("Models listed for this connection")
                        d.get_by_role('button',name='Close',exact=True).click()
                        p.locator('#composer-model-pill').click()
                        menu=p.locator('#configured-model-menu')
                        expect(menu.locator('.model-choice-row')).to_have_count(len(actual_models))
                        assert menu.locator('.model-choice-row span').all_text_contents()==actual_models
                        menu.get_by_role('button',name='Change provider').click()
                        expect(model).to_have_value('deepseek-chat')
                        assert models()==actual_models
                        old=p.evaluate("window.personalProvider.revision")
                        model.select_option('deepseek-reasoner')
                        with patch('backend.providers.discover',side_effect=AssertionError("same key must not rediscover")) as lookup:
                            d.get_by_role('button',name='Connect',exact=True).click()
                            ready(p,"window.personalProvider?.model==='deepseek-reasoner' && !window.providerMutationBusy()")
                            lookup.assert_not_called()
                        assert p.evaluate("window.personalProvider.revision")!=old
                        with server.accounts.lock:
                            for name in list(server.accounts.buckets):
                                if name.startswith("provider:"):server.accounts.buckets.pop(name)
                        model.select_option("")  # refresh this saved credential, then select
                        with patch('backend.providers.discover',return_value=('new-model-id',)) as lookup:
                            d.get_by_role('button',name='Connect',exact=True).click()
                            expect(d.get_by_role("status")).to_contain_text("No generation was sent")
                            model.select_option("new-model-id")
                            d.get_by_role("button",name="Connect",exact=True).click()
                            ready(p,"window.personalProvider?.model==='new-model-id' && !window.providerMutationBusy()")
                            assert lookup.call_args.args[:2]==("deepseek","synthetic-second-key")
                        assert p.evaluate("!window.personalSpeech?.stt && !window.personalSpeech?.tts")
                        d.get_by_role('button',name='Disconnect',exact=True).click()
                        expect(d.get_by_text("Disconnected.",exact=True)).to_be_visible()
                        assert not p.evaluate("Boolean(window.personalProvider)")
                        # Free and paid-only Gemini entries use the exact same
                        # authenticated catalog in settings and the composer.
                        # No real key or upstream audio/text call.
                        with server.accounts.lock:
                            for name in list(server.accounts.buckets):
                                if name.startswith("provider:"):server.accounts.buckets.pop(name)
                        catalog=("gemini-3.5-flash-lite","gemini-4-neon","gemini-helium")
                        provider.select_option("gemini-typed");model.fill(catalog[0]);key.fill("synthetic-gemini-key")
                        with patch('backend.providers.discover',return_value=catalog),patch.object(personal_audio,"catalog",return_value=()):
                            d.get_by_role('button',name='Connect',exact=True).click()
                            ready(p,"window.personalProvider?.provider==='gemini-typed' && !window.providerMutationBusy()")
                        assert models()==list(catalog)
                        d.get_by_role('button',name='Close',exact=True).click()
                        p.locator('#composer-model-pill').click()
                        menu=p.locator('#configured-model-menu')
                        expect(menu.get_by_role('button',name='gemini-4-neon Paid tier only')).to_be_visible()
                        expect(menu.get_by_role('button',name='gemini-3.5-flash-lite Free tier available')).to_be_visible()
                        expect(menu.get_by_role('button',name='gemini-helium Free tier available')).to_be_visible()
                        with patch('backend.providers.discover',side_effect=AssertionError("No key rediscovery on model choice")):
                            menu.get_by_role('button',name='gemini-4-neon Paid tier only').click()
                            ready(p,"window.personalProvider?.model==='gemini-4-neon' && !window.providerMutationBusy()")
                        expect(p.locator('#composer-model-label')).to_have_text("gemini-4-neon")
                        calls=[]
                        def text_upstream(req):
                            calls.append(req.url.path)
                            assert req.headers["x-goog-api-key"]=="synthetic-gemini-key"
                            assert req.url.path in ("/v1beta/models/gemini-4-neon:streamGenerateContent","/v1beta/models/gemini-3.5-flash-lite:streamGenerateContent")
                            return stream(b"{}",429) if "gemini-4-neon" in req.url.path else stream(gemini_text("Fixture success","STOP"))
                        with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(text_upstream),follow_redirects=False,trust_env=False)):
                            p.locator('#message').fill("Hi");p.locator('#send').click()
                            expect(p.get_by_text("This model requires the paid tier, not the Free tier.",exact=False).first).to_be_visible(timeout=15000)
                            assert calls==["/v1beta/models/gemini-4-neon:streamGenerateContent"]
                            assert p.evaluate("window.personalProvider.model==='gemini-4-neon'")
                            p.locator('#composer-model-pill').click()
                            menu.get_by_role('button',name='gemini-3.5-flash-lite Free tier available').click()
                            ready(p,"window.personalProvider?.model==='gemini-3.5-flash-lite' && !window.providerMutationBusy()")
                            p.locator('#message').fill("Hello");p.locator('#send').click()
                            expect(p.get_by_text("Fixture success",exact=True)).to_be_visible(timeout=15000)
                        assert calls==["/v1beta/models/gemini-4-neon:streamGenerateContent","/v1beta/models/gemini-3.5-flash-lite:streamGenerateContent"]
                        # An AgentRouter discovery holds only a bounded server
                        # pending key. Switching provider, replacing key,
                        # closing dialog or expiry cannot activate it. Keep
                        # old connection and its revision until exact confirm.
                        old_revision=p.evaluate("window.personalProvider.revision")
                        def reset_rate():
                            with server.accounts.lock:
                                for name in list(server.accounts.buckets):
                                    if name.startswith("provider:"):server.accounts.buckets.pop(name)
                        def pending_records():
                            with server.accounts.providers.lock:
                                return [idx for idx in server.accounts.providers.entries if idx[1] is True]
                        p.locator('#composer-model-pill').click();menu.get_by_role('button',name='Change provider').click()
                        expect(key).to_be_visible()
                        provider.select_option("agentrouter")
                        expect(model.locator("option")).to_have_text(["Discover from AgentRouter"])
                        agent_calls=[]
                        def agent_upstream(req):
                            assert str(req.url)=="https://agentrouter.org/v1/models" and req.method=="GET"
                            assert req.headers["authorization"] in ("Bearer synthetic-agent-only-key","Bearer synthetic-agent-second-key")
                            agent_calls.append(req.headers["authorization"])
                            return stream(json.dumps({"object":"list","data":[{"object":"model","id":"chat-fixture-two"},{"object":"model","id":"chat-fixture-one"},{"object":"model","id":"auto"}]}).encode(),content_type="application/json")
                        def discover_agent(value):
                            reset_rate();key.fill(value)
                            with patch.object(bounds,"_client",side_effect=lambda:httpx.Client(transport=httpx.MockTransport(agent_upstream),follow_redirects=False,trust_env=False)):
                                d.get_by_role('button',name='Connect',exact=True).click()
                                expect(d.get_by_role("status")).to_contain_text("No generation was sent")
                            expect(model.locator("option:not(:disabled)")).to_have_text(["Choose a model","chat-fixture-one","chat-fixture-two"])
                            expect(model.locator('option[value="auto"]')).to_have_attribute("disabled","")
                            assert model.locator('option[value="auto"]').evaluate("e=>e.disabled===true")
                            expect(model).to_have_value("")
                            expect(key).to_have_value("")
                            assert p.evaluate("window.personalProvider.revision")==old_revision
                            assert not p.evaluate("window.sharedDemoSelected()")
                            assert len(pending_records())==1
                        discover_agent("synthetic-agent-only-key")
                        with p.expect_response(lambda r:r.url.endswith('/api/provider') and r.request.post_data_json.get('action')=='discard') as discarded:
                            provider.select_option("deepseek")
                        assert discarded.value.ok and not pending_records()
                        provider.select_option("agentrouter");expect(model.locator("option")).to_have_text(["Discover from AgentRouter"])
                        discover_agent("synthetic-agent-only-key")
                        with p.expect_response(lambda r:r.url.endswith('/api/provider') and r.request.post_data_json.get('action')=='discard') as discarded:
                            key.fill("synthetic-agent-second-key")
                        assert discarded.value.ok and not pending_records()
                        expect(model.locator("option")).to_have_text(["Discover from AgentRouter"])
                        discover_agent("synthetic-agent-second-key")
                        # Expiry fixture removes the exact pending entry using
                        # the normal store operation without waiting 5 min.
                        idx=pending_records()[0]
                        with server.accounts.providers.lock:server.accounts.providers._remove(idx)
                        model.select_option("chat-fixture-two")
                        with patch.object(bounds,"_client",side_effect=AssertionError("Expired Connect must not dispatch upstream")):
                            d.get_by_role('button',name='Connect',exact=True).click()
                            expect(d.get_by_role("status")).to_contain_text("expired or changed")
                        assert p.evaluate("window.personalProvider.revision")==old_revision
                        expect(model.locator("option")).to_have_text(["Discover from AgentRouter"])
                        discover_agent("synthetic-agent-second-key")
                        with p.expect_response(lambda r:r.url.endswith('/api/provider') and r.request.post_data_json.get('action')=='discard') as discarded:
                            d.get_by_role('button',name='Close',exact=True).click()
                        assert discarded.value.ok and not pending_records()
                        assert len(agent_calls)==4 and p.evaluate("window.personalProvider.revision")==old_revision
                    finally:
                        release.set()
                    assert not blocked and not errors,(blocked,errors)
                    ctx.close()
                    print(f"PASS {width}x{height}: one-click exact model, lock/cancel, verified mismatch recovery, same-key model switch without rediscovery, disconnect",flush=True)
        finally:
            browser.close();server.shutdown();server.server_close()

if __name__=="__main__":run()
