"""Reusable actual browser journey for one-key mic and speech configuration."""
from playwright.sync_api import expect
from tests.browser_assistant_controls import ready

def linked_picker(page,key):
    ready(page,"!window.personalProvider && window.account?.personalAudioBYOK && (document.querySelector('#message')?.disabled===false)")
    # Keep exercising the distinct legacy explicit manual voice route.
    page.evaluate("window.openProvider()")
    d=page.get_by_role("dialog",name="Model & API")
    expect(d.get_by_placeholder("Paste your API key")).to_be_visible()
    d.get_by_label("Provider",exact=True).select_option("gemini-typed")
    d.get_by_placeholder("Paste your API key").fill(key)
    d.get_by_role("checkbox").check()
    d.get_by_role("button",name="Get models",exact=True).click()
    expect(d.get_by_label("Google Gemini model",exact=True)).to_have_value("gemini-3.5-flash-lite")
    d.get_by_text("Connection options",exact=True).click()
    d.get_by_role("checkbox",name="Chat only",exact=False).check()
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
    chooser=d.get_by_label("Provider",exact=True)
    chooser.select_option("agentrouter")
    # No pre-key static model names, no previous provider's key, no
    # upstream access before a trusted, explicitly attested Connect.
    expect(keyfield).to_have_value("")
    expect(d).to_contain_text("only granted free credits")
    expect(d.get_by_role("checkbox")).to_have_count(0)
    model=d.get_by_label("Choose model",exact=True)
    expect(model.locator("option")).to_have_text(["Discover from AgentRouter"])
    keyfield.fill(key)
    action=d.get_by_role("button",name="Connect",exact=True)
    action.dispatch_event("click")
    assert not seen
    with page.expect_response(lambda r:r.url.endswith("/api/provider") and r.request.method=="POST" and r.request.post_data_json.get("action")=="discover") as discovered:
        action.click()
    assert discovered.value.ok
    expect(model.locator("option")).to_have_text(["Choose a model","claude-agentrouter-fixture"])
    expect(d.get_by_role("status")).to_contain_text("No generation was sent")
    expect(d.get_by_text("Not connected yet",exact=True)).to_be_visible()
    expect(model).to_have_value("")
    expect(d.get_by_label("API key",exact=True)).to_have_value("")
    assert not page.evaluate("window.personalProvider") and seen==[("GET","/v1/models")]
    assert key not in d.inner_html()
    # Select from actual catalog; never guess an arbitrary first model.
    model.select_option("claude-agentrouter-fixture")
    with page.expect_response(lambda r:r.url.endswith("/api/provider") and r.request.method=="POST" and r.request.post_data_json.get("action")=="connect") as saved:
        action.click()
    assert saved.value.ok
    expect(d.get_by_text("Connected",exact=True)).to_be_visible()
    d.get_by_role("button",name="Close",exact=True).click()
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
        expect(d).to_contain_text("Voice follows the selected provider and API key.")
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
    d.get_by_label("Provider",exact=True).select_option("gemini-typed")
    d.get_by_label("Choose model",exact=True).fill("gemini-3.5-flash-lite")
    d.get_by_placeholder("Paste your API key").fill(key)
    expect(d).to_contain_text("Compatible voice models are configured with this key")
    expect(d.get_by_role("checkbox")).to_have_count(0)
    expect(d.get_by_role("button",name="Get models",exact=True)).to_have_count(0)
    expect(d.locator("summary")).to_have_count(0)
    sent=[]
    def capture(req):
        if req.url.endswith("/api/provider/audio") and req.method=="POST":
            sent.append(("manual-audio",None))
        if req.url.endswith("/api/provider") and req.method=="POST":
            payload=req.post_data_json
            sent.append((payload.get("action"),payload.get("autoSpeech")))
    page.on("request",capture)
    assert not sent
    with page.expect_response(lambda r:r.url.endswith("/api/provider") and r.request.method=="POST" and r.request.post_data_json.get("action")=="connect",timeout=20000) as saved:
        d.get_by_role("button",name="Connect",exact=True).click()
    assert saved.value.ok
    expect(d.get_by_text("Connected",exact=True)).to_be_visible(timeout=20000)
    ready(page,"window.personalProvider?.unifiedSpeech && window.personalSpeech?.stt?.linked && window.personalSpeech?.tts?.linked")
    assert sent==[("discover",None),("connect",True)],sent
    assert page.evaluate("!capture && !activeCall && !pendingCallSetup")
    assert not page.evaluate("k=>[localStorage,sessionStorage].some(s=>JSON.stringify(s).includes(k))",key)
    expect(d.get_by_label("Provider",exact=True)).to_have_value("gemini-typed")
    expect(d.get_by_label("Choose model",exact=True)).to_have_value("gemini-3.5-flash-lite")
    expect(d.get_by_label("API key",exact=True)).to_have_value("")
    assert "••••••••" in d.get_by_label("API key",exact=True).get_attribute("placeholder")
    assert key not in d.inner_html()
    for width,height in [(320,568),(390,844),(1363,936)]:
        page.set_viewport_size({"width":width,"height":height})
        assert d.evaluate("el=>el.scrollWidth <= el.clientWidth + 1")
        expect(page.get_by_role("heading",name="Models & API",exact=True)).to_have_count(1)
        boxes=[d.get_by_label(label,exact=True).bounding_box() for label in ("Provider","Choose model","API key")]
        assert all(boxes) and boxes[0]["y"]<boxes[1]["y"]<boxes[2]["y"],boxes
        assert all(abs(box["width"]-boxes[0]["width"])<2 and abs(box["x"]-boxes[0]["x"])<2 for box in boxes),boxes
    expect(d.get_by_role("button",name="Save changes")).to_have_count(0)
    expect(d.get_by_text("More settings",exact=True)).to_have_count(0)
    d.get_by_role("button",name="Disconnect",exact=True).click()
    expect(d.get_by_text("Disconnected.",exact=True)).to_be_visible()
    d.get_by_role("button",name="Close",exact=True).click()
    ready(page,"!window.personalProvider && !window.personalSpeech?.stt && !window.personalSpeech?.tts")
    page.remove_listener("request",capture)
