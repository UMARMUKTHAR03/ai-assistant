"""Reusable actual browser journey for one-key mic and speech configuration."""
from playwright.sync_api import expect
from tests.browser_assistant_controls import ready

def linked_picker(page,key):
    ready(page,"!window.personalProvider && window.account?.personalAudioBYOK && (document.querySelector('#message')?.disabled===false)")
    # Enter by the same composer model selector the user opens.
    page.locator("#composer-model-pill").click()
    page.get_by_role("button",name="Model & API settings",exact=True).click()
    d=page.get_by_role("dialog",name="Model & API")
    expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
    d.get_by_role("combobox").select_option("gemini-typed")
    d.get_by_placeholder("Paste your API key").fill(key)
    expect(d).to_contain_text("Get models sends this key to Google Gemini")
    expect(d.get_by_role("checkbox")).to_have_count(0)
    assert d.evaluate("el=>getComputedStyle(el).borderTopWidth==='0px'")
    d.get_by_role("button",name="Get models",exact=True).click()
    expect(d.get_by_label("Model ID",exact=True)).to_have_value("gemini-3.5-flash-lite")
    # Chat-only is the default. A separate explicit opt-in is needed for voice.
    expect(d.get_by_role("checkbox",name="Also use this key",exact=False)).not_to_be_checked()
    d.get_by_role("checkbox").first.check()
    with page.expect_response(lambda r:r.url.endswith("/api/provider") and r.request.method=="POST",timeout=15000) as saved, page.expect_response(lambda r:r.url.endswith("/api/mic") and r.request.method=="GET",timeout=15000) as mic_refresh:
        d.get_by_role("button",name="Connect",exact=True).click()
    assert saved.value.ok and mic_refresh.value.ok
    expect(d).to_have_count(0)
    page.evaluate("window.openProviderSettings({section:'voice'})")
    expect(d.get_by_role("button",name="Use connected key",exact=True)).to_be_visible(timeout=15000)
    expect(d.get_by_label("Voice feature")).to_have_value("stt")
    assert d.locator('details:has(> summary:text-is("Advanced voice settings"))').evaluate("el=>el.open")
    assert d.get_by_placeholder("Paste your own restricted key").is_hidden()
    voice=d.locator('details:has(> summary:text-is("Advanced voice settings"))')
    calls=[]
    def capture(req):
        if req.url.endswith("/api/provider/audio") and req.method=="POST":
            data=req.post_data_json
            calls.append((data.get("action"),data.get("slot"),sorted(data)))
    page.on("request",capture)
    # No speech provider request until the user grants explicit consent.
    d.get_by_role("button",name="Use connected key",exact=True).click()
    assert not calls
    voice.get_by_role("checkbox",name="Check my connected",exact=False).check()
    d.get_by_role("button",name="Use connected key",exact=True).click()
    expect(d.get_by_label("Choose supported model")).to_have_value("gemini-transcribe-1")
    voice.get_by_role("checkbox").check();voice.get_by_role("button",name="Connect",exact=True).click()
    # The requested mic + call workflow advances to spoken replies without
    # closing the picker or asking for the same credential again.
    expect(d.get_by_label("Voice feature")).to_have_value("tts")
    assert d.get_by_placeholder("Paste your own restricted key").is_hidden()
    voice.get_by_role("checkbox",name="Check my connected",exact=False).check();voice.get_by_role("button",name="Use connected key",exact=True).click()
    expect(d.get_by_label("Choose supported model")).to_have_value("gemini-3.8-flash-tts")
    d.get_by_label("Voice",exact=True).select_option("Charon")
    voice.get_by_role("checkbox").check();voice.get_by_role("button",name="Connect",exact=True).click()
    ready(page,"window.personalSpeech?.stt?.linked && window.personalSpeech?.tts?.linked")
    expect(d.get_by_text("Connected",exact=True)).to_have_count(2)
    assert calls and [(action,slot) for action,slot,_ in calls]==[("discover-linked","stt"),("connect","stt"),("discover-linked","tts"),("connect","tts")],calls
    assert all("key" not in shape for _,_,shape in calls)
    page.remove_listener("request",capture)
    assert not page.evaluate("k => [localStorage,sessionStorage].some(s=>JSON.stringify(s).includes(k))",key)
    assert key not in d.inner_text()
    d.locator("summary").filter(has_text="Advanced voice settings").click()
    expect(d.get_by_role("button",name="Disconnect",exact=True)).to_be_visible()
    d.get_by_role("button",name="Disconnect",exact=True).click()
    expect(d).to_have_count(0)
    ready(page,"!window.personalProvider && !window.personalSpeech?.stt && !window.personalSpeech?.tts")

def agentrouter_picker(page,key,seen,accounts):
    """Actual composer picker and manual one-shot text with synthetic gateway."""
    # This is an independent provider journey after the preceding test's six
    # allowed mutations. Reset just its elapsed-equivalent rate bucket, never
    # bypass the actual limiter or account/session/owner checks.
    with accounts.lock:
        provider_buckets=[name for name in accounts.buckets if name.startswith("provider:")]
        assert len(provider_buckets)==1,provider_buckets
        accounts.buckets.pop(provider_buckets[0])
    ready(page,"!window.personalProvider && (document.querySelector('#message')?.disabled===false)")
    page.locator("#composer-model-pill").click()
    page.get_by_role("button",name="Model & API settings",exact=True).click()
    d=page.get_by_role("dialog",name="Model & API")
    expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
    keyfield=d.get_by_placeholder("Paste your API key")
    keyfield.fill("synthetic-unrelated-provider-key")
    chooser=d.get_by_role("combobox")
    chooser.select_option("agentrouter")
    # The previous provider's key cannot be accidentally forwarded.
    expect(keyfield).to_have_value("")
    expect(d).to_contain_text("cannot independently verify the balance or daily allowance")
    expect(d.get_by_role("checkbox")).to_have_count(2)
    keyfield.fill(key);d.get_by_role("checkbox").first.check()
    d.get_by_role("button",name="Get models",exact=True).click()
    expect(keyfield).to_have_value(key);assert not seen
    d.get_by_role("checkbox").last.check()
    d.get_by_role("button",name="Get models",exact=True).click()
    expect(d.get_by_label("Model ID",exact=True)).to_have_value("claude-agentrouter-fixture")
    assert seen==[("GET","/v1/models")],seen
    expect(d.get_by_label("Web search")).to_have_count(0)
    expect(d.get_by_role("button",name="Connect & set up voice")).to_have_count(0)
    expect(d).to_contain_text("Free credits are account-attested")
    d.get_by_role("checkbox").first.check()
    d.get_by_role("button",name="Connect",exact=True).click()
    expect(d).to_be_visible()
    assert not page.evaluate("Boolean(window.personalProvider)")
    d.get_by_role("checkbox").last.check()
    with page.expect_response(lambda r:r.url.endswith("/api/provider") and r.request.method=="POST") as saved, page.expect_response(lambda r:r.url.endswith("/api/mic") and r.request.method=="GET") as mic_refresh:
        d.get_by_role("button",name="Connect",exact=True).click()
    assert saved.value.ok and mic_refresh.value.ok
    expect(d).to_have_count(0)
    ready(page,"window.personalProvider?.provider==='agentrouter' && window.personalProvider.generationAvailable && (document.querySelector('#message')?.disabled===false)")
    assert seen==[("GET","/v1/models")],seen
    page.locator("#message").fill("One manually authorized AgentRouter message")
    page.locator("#send").click()
    ready(page,"document.body.innerText.includes('AgentRouter fixture reply') && !pendingTextTurns.size")
    assert seen==[("GET","/v1/models"),("POST","/v1/chat/completions")],seen
    assert not page.evaluate("k => [localStorage,sessionStorage].some(s=>JSON.stringify(s).includes(k))",key)
    # Existing active selection requires new explicit attestation for changes.
    page.evaluate("window.openProvider()")
    expect(d.get_by_role("button",name="Save changes",exact=True)).to_be_visible()
    assert d.get_by_role("checkbox").count()==2
    d.get_by_role("checkbox").first.check()
    d.get_by_role("button",name="Save changes",exact=True).click()
    expect(d).to_be_visible()
    assert key not in d.inner_text()
    d.get_by_role("checkbox").last.check()
    with page.expect_response(lambda r:r.url.endswith("/api/provider") and r.request.method=="POST") as saved, page.expect_response(lambda r:r.url.endswith("/api/mic") and r.request.method=="GET") as mic_refresh:
        d.get_by_role("button",name="Save changes",exact=True).click()
    assert saved.value.ok and mic_refresh.value.ok
    expect(d).to_have_count(0)
    assert seen==[("GET","/v1/models"),("POST","/v1/chat/completions")],seen
    page.evaluate("window.openProvider()")
    if page.evaluate("Boolean(window.account?.personalAudioBYOK)"):
        with page.expect_response(lambda r:r.url.endswith("/api/mic") and r.request.method=="GET") as voice_status:
            d.locator("summary").filter(has_text="Advanced voice settings").click()
        assert voice_status.value.ok
        expect(d).to_contain_text("No speech request can use AgentRouter")
        expect(d.get_by_placeholder("Paste your own restricted key")).to_have_count(0)
        d.locator("summary").filter(has_text="Advanced voice settings").click()
    with page.expect_response(lambda r:r.url.endswith("/api/provider") and r.request.method=="POST") as saved, page.expect_response(lambda r:r.url.endswith("/api/mic") and r.request.method=="GET") as mic_refresh:
        d.get_by_role("button",name="Disconnect",exact=True).click()
    assert saved.value.ok and mic_refresh.value.ok
    expect(d).to_have_count(0)
    ready(page,"!window.personalProvider && (document.querySelector('#message')?.disabled===false)")
    assert seen==[("GET","/v1/models"),("POST","/v1/chat/completions")],seen

def auto_voice_picker(page,key,accounts):
    # This is a separate connection scenario following the existing manual
    # linked voice test. Expire only its test fixture's provider bucket.
    with accounts.lock:
        for name in list(accounts.buckets):
            if name.startswith("provider:") or name.startswith("audio-provider:"):
                accounts.buckets.pop(name)
    ready(page,"!window.personalProvider && window.account?.personalAudioBYOK && (document.querySelector('#message')?.disabled===false)")
    page.locator("#composer-model-pill").click()
    page.get_by_role("button",name="Model & API settings",exact=True).click()
    d=page.get_by_role("dialog",name="Model & API")
    expect(page.locator("#full-settings-view")).to_be_visible()
    assert d.evaluate("el=>el.closest('#full-settings-view')!==null")
    expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
    d.get_by_role("combobox").select_option("gemini-typed")
    d.get_by_placeholder("Paste your API key").fill(key)
    expect(d).to_contain_text("Get models sends this key to Google Gemini")
    expect(d.get_by_role("checkbox")).to_have_count(0)
    assert d.evaluate("el=>getComputedStyle(el).borderTopWidth==='0px'")
    d.get_by_role("button",name="Get models",exact=True).click()
    expect(d.get_by_label("Model ID",exact=True)).to_have_value("gemini-3.5-flash-lite")
    # Single explicit authorization, with compatible voice setup included.
    # Refusal must not submit anything; auto-setup does not start capture.
    voice_option=d.get_by_role("checkbox",name="Also use this key",exact=False)
    expect(voice_option).not_to_be_checked()
    d.get_by_role("checkbox",name="Authorize this model",exact=False).check()
    voice_option.check()
    consent=d.get_by_role("checkbox",name="Authorize chat and configure",exact=False)
    expect(consent).not_to_be_checked()
    expect(d.get_by_role("button",name="Connect & set up voice")).to_have_count(0)
    expect(d.get_by_role("button",name="Voice settings",exact=True)).to_have_count(0)
    d.get_by_role("button",name="Connect",exact=True).click()
    assert not page.evaluate("window.personalProvider")
    consent.check()
    sent=[]
    def capture(req):
        if req.url.endswith("/api/provider/audio") and req.method=="POST":
            sent.append(("manual-audio",None))
        if req.url.endswith("/api/provider") and req.method=="POST":
            payload=req.post_data_json
            sent.append((payload.get("action"),payload.get("autoSpeech")))
    page.on("request",capture)
    with page.expect_response(lambda r:r.url.endswith("/api/provider") and r.request.method=="POST",timeout=20000) as saved, page.expect_response(lambda r:r.url.endswith("/api/mic") and r.request.method=="GET",timeout=20000) as mic_refresh:
        d.get_by_role("button",name="Connect",exact=True).click()
    assert saved.value.ok and mic_refresh.value.ok
    expect(d).to_have_count(0,timeout=15000)
    ready(page,"window.personalSpeech?.stt?.linked && window.personalSpeech?.tts?.linked")
    assert sent==[("connect",True)],sent
    assert page.evaluate("!capture && !activeCall && !pendingCallSetup")
    assert not page.evaluate("k=>[localStorage,sessionStorage].some(s=>JSON.stringify(s).includes(k))",key)
    page.evaluate("window.openProviderSettings()")
    expect(d.get_by_text("Connected",exact=True)).to_be_visible()
    expect(d.get_by_role("button",name="Change provider: Google Gemini")).to_be_visible()
    expect(d.get_by_label("Model ID",exact=True)).to_have_value("gemini-3.5-flash-lite")
    expect(d.locator(".api-key-mask")).to_have_text("••••••••")
    assert key not in d.inner_html()
    for width,height in [(320,568),(390,844),(1363,936)]:
        page.set_viewport_size({"width":width,"height":height})
        assert d.evaluate("el=>el.scrollWidth <= el.clientWidth + 1")
        expect(page.get_by_role("heading",name="Models & API",exact=True)).to_have_count(1)
        title=page.locator("#settings-page-heading").bounding_box()
        model=d.get_by_label("Model ID",exact=True).bounding_box()
        provider=d.get_by_role("button",name="Change provider: Google Gemini").bounding_box()
        keyfield=d.locator(".api-key-mask").bounding_box()
        assert model and title and provider and keyfield and model["x"]>=0 and model["x"]+model["width"]<=width+1
        for field in (provider,model):
            assert abs(field["width"]-keyfield["width"])<2 and abs(field["x"]-keyfield["x"])<2,(width,field,keyfield)
        assert keyfield["width"]>width*.55 if width<600 else keyfield["width"]>550
    before=list(sent)
    d.get_by_role("button",name="Check status",exact=True).click()
    expect(d.get_by_role("status")).to_contain_text("No chat or provider request was sent.")
    assert before==sent

    expect(d.get_by_role("button",name="Save changes")).to_have_count(0)
    d.get_by_text("More settings",exact=True).click()
    expect(d.get_by_role("heading",name="Manage connection",exact=True)).to_be_visible()
    d.get_by_role("button",name="Disconnect",exact=True).click()
    expect(d).to_have_count(0)
    ready(page,"!window.personalProvider && !window.personalSpeech?.stt && !window.personalSpeech?.tts")
    page.remove_listener("request",capture)
