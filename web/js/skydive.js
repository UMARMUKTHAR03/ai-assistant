// Fixed public destinations require a bounded browser authorization and one dedicated tab. Other actions remain reviewed; model output is display-only.
(() => {
    const { VisualSource, icon } = window.oxygenVisual;
    const $ = (s) => document.querySelector(s);
    const node = prefNode;
    const button = (title, glyph, cb) => {
        const b = prefButton("", cb);
        b.title = title;
        b.setAttribute("aria-label", title);
        if (glyph.startsWith(":")) b.textContent = glyph.slice(1);
        else b.append(icon(glyph));
        return b;
    };
    const host = node("section");
    host.id = "skydive";
    host.setAttribute("aria-label", "Skydive");
    host.setAttribute("aria-describedby", "sky-scope");
    host.hidden = true;
    const header = node("header");
    const brand = node("strong");
    const brandText = node("span", "Skydive", "sky-brand-text");
    brand.append(icon("skydive"), brandText);
    const readyBadge = node("span", "Ready", "sky-ready");
    readyBadge.setAttribute("role", "status");
    readyBadge.title = "Screen, camera and microphone are off";
    // The compact mode reuses the *actual* form, microphone and review area
    // from the advanced surface. Never mount a second recording pipeline.
    host.tabIndex = -1;
    const quickTools = node("div", null, "sky-quick-tools");
    const quickSurface = node("div", null, "sky-quick-surface");
    const hideButton = button("Stop and hide composer", "close", hideComposer);
    // The launcher is the compact composer. Advanced source selection is a
    // separate, explicitly opened tool (attachment menu or settings), never
    // a second button on the composer.
    const prepareVoiceTab=prefButton("Prepare voice tab",event=>{
        if(!event.isTrusted||!browserArmed()||liveDedicatedTab(browserArm))return;
        const authorization=browserArm;authorization.initial=true;
        authorization.tab=reserveBrowserTab();authorization.initial=false;
        result.textContent=authorization.tab
            ?"Voice tab prepared. Return to ChatTPG and speak a fixed public-site command. Stop ends access."
            :"Your browser blocked the voice tab. Speak or type the command; a reviewed link will be available.";
        prepareVoiceTab.hidden=Boolean(authorization.tab);
        if(authorization.tab)prepareVoiceTab.remove();
    },"sky-arm");
    prepareVoiceTab.hidden=true;
    quickTools.append(prefButton("Allow browser actions",event=>{
        if(!event.isTrusted || host.hidden || source.mode || activeCall || pendingCallSetup || capture || recording || speechWork || document.hidden) return;
        if(browserArmed()){ result.textContent="Browser access is already enabled. Speak or type one fixed command, or Stop."; return; }
        // Temporary external-tab permission is separate from opening the built-in
        // TOD side pane. Keep grant, scope, cancellation and feedback inside Sky Dive.
        const scope = {...scopedAccount(), epoch:mediaEpoch, draft:field.value};
        reviewedCommand=scope;
        const current=()=>reviewedCommand===scope && sameScope(scope) && mediaEpoch===scope.epoch &&
            scope.draft===field.value && !host.hidden && !document.hidden && !activeCall && !source.mode;
        result.replaceChildren(node("p","Optional dedicated tab: open only YouTube, Google, Wikipedia or GitHub for 3 minutes or 5 commands. Other apps still require review. Stop ends access."));
        const enable=prefButton("Enable dedicated tab",e=>{
            if (!e.isTrusted || !current()) return;
            armBrowser(null,current);
        });
        result.append(enable,prefButton("Cancel",e=>{
            if (!e.isTrusted || !current()) return;
            reviewedCommand=null;result.textContent="Nothing opened.";field.focus();
        }));
        enable.focus();
    },"sky-arm"),hideButton);
    const minimize = button("Minimize Skydive", ":−", () => collapse(true));
    const stop = prefButton(
        "Stop",
        () => reset("Stopped. Screen, camera and microphone are off."),
        "sky-stop",
    );
    header.append(
        brand,
        readyBadge,
        button("Skydive settings", "gear", settings),
        stop,
        minimize,
        button("Close Skydive", "close", () => close(true)),
    );
    const body = node("div", null, "sky-body");
    body.id = "sky-body";
    minimize.setAttribute("aria-controls", body.id);
    const tabs = node("div", null, "sky-tabs");
    const ask = prefButton("Guide me", () => mode(false));
    const act = prefButton("ChatTPG actions", () => mode(true));
    tabs.append(ask, act);
    const choices = node("div", null, "sky-sources");
    let pendingPicker;
    function discardPicker() {
        if (!pendingPicker) return;
        pendingPicker.onchange = pendingPicker.oncancel = null;
        pendingPicker.remove(); pendingPicker = null;
    }
    function chooseFile() {
        discardPicker();
        const picker = pendingPicker = node("input");
        picker.type = "file"; picker.hidden = true;
        picker.accept = "image/png,image/jpeg,image/webp,video/mp4,video/webm,video/quicktime";
        picker.oncancel = discardPicker;
        picker.onchange = () => {
            if (pendingPicker !== picker || host.hidden || host.classList.contains("mini")) return;
            const file = picker.files[0];
            discardPicker();
            if (file) openMedia(file.type.startsWith("video/") ? "video" : "image", file);
        };
        choices.append(picker);
        picker.click();
    }
    const start = (title, glyph, cb) => {
        const item = prefButton(title, cb);
        item.prepend(icon(glyph));
        choices.append(item);
    };
    if (navigator.mediaDevices?.getDisplayMedia) start("Screen", "sidebar", () => openMedia("screen"));
    if (navigator.mediaDevices?.getUserMedia) start("Camera", "video", () => openMedia("camera"));
    start("Image or video", "plus", chooseFile);
    start("Windows companion", "sidebar", openDesktopCompanion);
    const sharedSpeech = prefButton("Shared speech — review draft", openSharedDraft);
    sharedSpeech.hidden = true;
    choices.append(sharedSpeech);
    const stage = node("div", null, "sky-stage");
    const canvasWrap = node("div", null, "sky-frame");
    const stageTools = node("div", null, "sky-media-controls");
    const again = prefButton("Back to live preview", preview);
    const freeze = prefButton("Select frame", () => {
        try { selectFrame(); }
        catch (error) { result.textContent = error.message; }
    });
    let zoom;
    const expand = prefButton("Enlarge", () => {
        const canvas = canvasWrap.querySelector("canvas");
        if (!canvas) return;
        zoom = prefDialog("Inspect frame");
        zoom.classList.add("sky-zoom");
        const picture = canvasWrap.cloneNode(true);
        picture.querySelector("canvas").getContext("2d").drawImage(canvas, 0, 0);
        const scroller = node("div", null, "sky-scroller");
        scroller.append(picture);
        const resize = prefButton("Actual size", () => {
            resize.textContent = scroller.classList.toggle("full") ? "Fit to window" : "Actual size";
        });
        zoom.append(resize, scroller);
    });
    stageTools.append(
        freeze,
        again,
        expand,
        prefButton("Clear picture", () => {
            mediaEpoch++;
            lastAction = null;
            cancel();
            source.stop();
            result.textContent = "Picture cleared. Nothing is shared.";
        }),
    );
    const sourceLabel = node("small");
    stage.append(sourceLabel, canvasWrap, stageTools);
    stage.hidden = true;
    const examples = node("div", null, "sky-examples");
    const result = node("div", null, "sky-result");
    result.setAttribute("role", "status");
    const prompt = node("form");
    const field = node("input");
    field.type = "text";
    field.autocomplete = "off";
    field.maxLength = 4000;
    field.setAttribute("aria-label", "Ask Skydive");
    const micButton = button("Speak to Skydive", "mic", voice);
    micButton.id = "sky-mic";
    micButton.setAttribute("aria-describedby", "sky-scope");
    const sendButton = button("Send to Skydive", ":↑", () => {});
    sendButton.type = "submit";
    prompt.append(field, micButton, sendButton);
    const foot = node("small");
    foot.id = "sky-scope";
    body.append(tabs, choices, stage, examples, result, prompt, foot);
    host.append(quickSurface, quickTools, header, body);
    document.body.append(host);

    let perform = false,
        active,
        recording,
        speechWork,
        marked,
        lastAction,
        reviewedCommand,
        selectedFrame,
        history = [],
        readout,
        returnFocus,
        escapeTime = 0, mediaEpoch = 0,
        lastTarget = null, browserArm = null, browserArmTimer = null, sharedSpeechConsent = null, personalSpeechConsent = null, submitGesture = null;
    const DIRECT_BROWSER_MS = 180_000, DIRECT_BROWSER_MAX = 5;
    const DIRECT_SITES = new Map([
        ["open youtube",["YouTube","https://www.youtube.com/"]],
        ["open google",["Google","https://www.google.com/"]],
        ["open wikipedia",["Wikipedia","https://www.wikipedia.org/"]],
        ["open github",["GitHub","https://github.com/"]],
    ]);
    const MANAGED_SITES = new Set(["https://www.google.com/","https://www.wikipedia.org/","https://github.com/"]);
    const sharedSpeechPath = "/api/shared-free-voice/";
    const sharedSpeechLanguages = new Set(["auto","ar","en","es","fr","hi","ja","ta","te","zh"]);
    const typedOnlyChat = () => ["deepseek","anthropic","groq","openai-typed","gemini-typed","openrouter-free-key","agentrouter"].includes(window.personalProvider?.provider);
    const personalSkySTT = () => {
        const stt = window.personalSpeech?.stt;
        return stt && typeof stt.revision === "string" && stt.revision && typeof stt.provider === "string" &&
            typeof stt.model === "string" ? stt : null;
    };
    const sharedSkyAvailable = () => Boolean(!personalSkySTT() && window.account && workspaceSessionContext &&
        micConfig?.sharedSpeechPilotConfigured && !window.personalProvider && !workspaceSessionBlocked);
    const scopedAccount = () => ({account:window.account, context:workspaceSessionContext});
    const sameScope = scope => scope && !workspaceSessionBlocked && window.account &&
        window.account === scope.account && workspaceSessionContext === scope.context &&
        window.account.sessionContext === scope.context && Boolean(scope.context);
    function liveDedicatedTab(arm) {
        try { return Boolean(arm?.tab && !arm.tab.closed); } catch { return false; }
    }
    const browserArmed = (initial = false) => Boolean(sameScope(browserArm) && browserArm.expires > performance.now() &&
        browserArm.remaining > 0 && (!document.hidden || initial && browserArm.initial) &&
        !host.hidden && !source.mode && !activeCall && !pendingCallSetup &&
        !assistantPaused && !capture && !window.sharedVoiceBusy?.());
    function rememberTarget(name) {
        lastTarget={...scopedAccount(),name,expires:performance.now()+DIRECT_BROWSER_MS};
    }
    function targetName() {
        return sameScope(lastTarget) && lastTarget.expires>performance.now() ? lastTarget.name : "";
    }
    window.addEventListener("skydive-document-stop",()=>{ lastTarget=null; });
    function disarmBrowser() {
        lastTarget=null;
        clearTimeout(browserArmTimer);
        browserArmTimer = null;
        const old = browserArm;
        browserArm = null;
        // Close only our unused blank preparation tab; never close an external page already opened for the user.
        if(old && !old.navigated && liveDedicatedTab(old)) { try { old.tab.close(); } catch {} }
        submitGesture = null;
        readyBadge.textContent = "Ready";
        host.removeAttribute("data-browser-armed");
        prepareVoiceTab.hidden=true;prepareVoiceTab.remove();
    }
    function reserveBrowserTab() {
        let tab;
        try {
            // This runs only in a trusted local approval click, before any await.
            // Sever the reverse opener before external navigation, and send no referrer.
            tab = window.open("about:blank", "_blank");
            if(!tab || tab.closed) return null;
            tab.opener = null;
            if(tab.opener !== null) throw Error();
            const doc = tab.document;
            const meta = doc.createElement("meta"); meta.name="referrer"; meta.content="no-referrer"; doc.head.append(meta);
            doc.title="Sky Dive · dedicated browser tab";
            doc.body.textContent="This is your dedicated Sky Dive browser tab. Return to ChatTPG to speak or type an approved public-site command. You can close this tab anytime.";
            return tab;
        } catch { try { tab?.close(); } catch {} return null; }
    }
    function armBrowser(command, current = () => true) {
        if(!current() || !sameScope(scopedAccount()) || document.hidden || host.hidden || source.mode || activeCall || pendingCallSetup || capture || recording || speechWork || assistantPaused) return;
        // The quick action confirms bounded scope without opening a blank tab.
        // A reviewed fixed command includes the same scope visibly and its
        // explicit click authorizes it without a gesture-consuming native prompt.
        if(!current() || !sameScope(scopedAccount())) return;
        disarmBrowser();
        const armed = browserArm = {...scopedAccount(),tab:null,expires:performance.now()+DIRECT_BROWSER_MS,remaining:DIRECT_BROWSER_MAX,initial:Boolean(command),navigated:false};
        prepareVoiceTab.hidden=Boolean(command);
        if(!command)quickTools.insertBefore(prepareVoiceTab,hideButton);
        host.dataset.browserArmed="true";
        browserArmTimer=setTimeout(()=>{
            if(browserArm!==armed)return;
            disarmBrowser();
            if(!host.hidden && !recording && !speechWork && !active)result.textContent="Browser access expired. Nothing else will open until you allow access again.";
        },DIRECT_BROWSER_MS);
        reviewedCommand=null;
        readyBadge.textContent="Browser armed";
        if(command){
            armed.tab=reserveBrowserTab();
            if(!armed.tab){disarmBrowser();reviewCommand(command,field.value,false,"Browser blocked the dedicated tab. Nothing opened. Use the reviewed new-tab link.");return;}
            const draft=field.value,epoch=mediaEpoch,controller=active=new AbortController();
            result.textContent="Checking your sign-in before opening the approved site…";
            void directBrowser(command,armed,controller,()=>active===controller && !controller.signal.aborted && field.value===draft && epoch===mediaEpoch,true).finally(()=>{armed.initial=false;if(active===controller)active=null;});
        }else result.textContent="Browser access enabled. Type a fixed command and Send to open the dedicated tab, or speak and use its reviewed link. Prepare a voice tab only if you want hands-free navigation. Stop ends access.";
    }
    const source = new VisualSource((reason) => {
        if (source.mode) {
            mode(false);
            preview();
        } else {
            cancel();
            stage.hidden = true;
            selectedFrame = null;
            sendButton.title = "Send to Skydive";
            sendButton.setAttribute("aria-label", sendButton.title);
            canvasWrap.replaceChildren();
            history = [];
            result.replaceChildren();
            if (reason === "ended") {
                mediaEpoch++;
                readyBadge.textContent = "Stopped";
                result.textContent = "Sharing ended. Screen, camera and microphone are off.";
            }
        }
        tabs.hidden = choices.hidden = !!source.mode;
        hints();
    });
    function clearMark() {
        marked?.classList.remove("sky-point");
        marked = null;
    }
    function cancel() {
        window.cancelSharedVoiceScope?.("sky");
        reviewedCommand = null;
        discardPicker();
        zoom?.close();
        zoom = null;
        active?.abort();
        readout?.abort();
        active = readout = speechWork = null;
        sendButton.removeAttribute("aria-busy");
        clearMark();
        const heldMic = Boolean(recording);
        if (recording) { clearTimeout(recording.holdTimer); releaseSkyMic(recording); recording.chunks = []; }
        recording = null;
        if (heldMic && !workspaceSessionBlocked) syncDictationUI();
        syncMicButton();
        sendButton.disabled = false;
    }
    function reset(status) {
        disarmBrowser();
        sharedSpeechConsent = personalSpeechConsent = null;
        // The visual follow-up history is transient to this task. Clear it
        // even when there is no active media source to deliver an end event.
        history = [];
        window.chatTPGDocumentCompanion?.stop();
        mediaEpoch++;
        cancel();
        source.stop();
        field.value = "";
        lastAction = null;
        result.textContent = status;
        readyBadge.textContent = status ? "Stopped" : "Ready";
    }
    function visibleFocusTarget(element) {
        return element instanceof HTMLElement && element.isConnected &&
            element !== document.body && !element.disabled && element.getClientRects().length &&
            getComputedStyle(element).visibility !== "hidden" && !element.closest("[inert]");
    }
    function fallbackFocus() {
        const phoneMore = $(".phone-tabs [aria-label='More']");
        return [phoneMore, $("#attach"), $("#sky-open"), $("#message")].find(visibleFocusTarget);
    }
    function close(restoreFocus = false) {
        const previous = returnFocus;
        returnFocus = null;
        reset("");
        host.hidden = true;
        delete $("#sky-open").dataset.composer;
        $("#sky-open").setAttribute("aria-expanded", "false");
        if (restoreFocus === true) {
            (visibleFocusTarget(previous) ? previous : fallbackFocus())?.focus({preventScroll:true});
        }
    }
    function clampMovedCard() {
        if (host.hidden || !host.style.left || !host.style.top) return;
        const rect = host.getBoundingClientRect();
        const left = Math.max(6, Math.min(innerWidth - rect.width - 6, rect.left));
        const top = Math.max(host.classList.contains("mini") ? quickTools.offsetHeight + 4 : 6, Math.min(innerHeight - rect.height - 6, rect.top));
        if (Math.abs(rect.left - left) > .5) host.style.left = left + "px";
        if (Math.abs(rect.top - top) > .5) host.style.top = top + "px";
    }
    function hideComposer() {
        if (host.hidden) return;
        close(true); // Stop media, permission requests, transcription, action review and native pairing.
        $("#sky-open").dataset.composer = "paused";
    }
    function collapse(mini, initial = false) {
        if (!mini && activeCall) {
            result.textContent = "Your call is active. You can type a draft here. End the call to use Sky Dive tools.";
            return;
        }
        const wasMini = host.classList.contains("mini");
        // Never transfer a live capture or outstanding review between surfaces.
        const hadPauseMessage = wasMini && result.textContent.startsWith("Paused.");
        if (mini || wasMini) {
            disarmBrowser();
            sharedSpeechConsent = personalSpeechConsent = null;
            mediaEpoch++;
            lastAction = null;
            cancel();
            source.stop();
        }
        host.classList.toggle("mini", mini);
        readyBadge.textContent = initial ? "Ready" : "Paused";
        if (mini) {
            quickSurface.append(prompt, result);
            if (initial) result.replaceChildren();
            else result.textContent = "Paused. Screen, camera and microphone are off.";
        } else {
            body.insertBefore(result, foot);
            body.insertBefore(prompt, foot);
            if (hadPauseMessage) result.textContent = "Paused. Screen, camera and microphone are off.";
        }
        hints();
        if (mini) host.focus({preventScroll:true});
        else field.focus({preventScroll:true});
        clampMovedCard();
    }
    function openComposer(tools) {
        if(window.sharedDemoAudioLocked?.()){showTurnStatus("Select your connected model for Sky Dive tools. Shared demo text does not use your key.",true);return;}
        if (window.sharedVoiceBusy?.()) { showTurnStatus("Close the reviewed voice turn first.", true); return; }
        // Local fixed browser actions do not depend on a chat provider. Visual and speech gates remain separate.
        if (workspaceSessionBlocked) return;
        if (tools && activeCall) {
            const message="Your call is active. End the call before opening Sky Dive visual tools.";
            if (host.hidden) showTurnStatus(message,true);
            else result.textContent=message;
            return;
        }
        const first = host.hidden;
        if (first) {
            const focused = document.activeElement;
            returnFocus = focused?.closest("#attachment-menu") ? $("#attach") :
                focused?.closest(".phone-more") ? $(".phone-tabs [aria-label='More']") :
                visibleFocusTarget(focused) ? focused : fallbackFocus();
        }
        closeMobileSidebar();
        closeSidebarPopovers();
        prefMenu.hidden = true;
        if (!first) {
            if (host.classList.contains("mini") === tools) collapse(!tools);
            else host.focus({preventScroll:true});
            return;
        }
        host.hidden = false;
        host.removeAttribute("style");
        $("#sky-open").dataset.composer = "open";
        $("#sky-open").setAttribute("aria-expanded", "true");
        mode(false);
        collapse(!tools, true);
    }
    function open() { openComposer(false); }
    function openTools() { openComposer(true); }
    function hints() {
        sharedSpeech.hidden = !window.sharedVoiceConfigured?.();
        const photo = Boolean(source.mode);
        const provider = window.personalProvider;
        examples.replaceChildren();
        const prompts = photo
            ? provider
                ? ["Explain this screen", "What should I click next?"]
                : ["Read this text", "Find Settings"]
            : perform
              ? ["Open YouTube", "Create Excel sheet", "Find BLUEBIRD"]
              : ["Find voice settings", "Show my tasks", "Where is memory?"];
        for (const label of prompts)
            examples.append(
                prefButton(label, () => {
                    field.value = label;
                    field.dispatchEvent(new Event("input"));
                    field.focus();
                }),
            );
        const compact = host.classList.contains("mini");
        field.setAttribute("aria-label", compact ? "Control computer" : "Ask Skydive");
        if (compact) field.setAttribute("aria-description", "Type a request and press Enter. Fixed public sites can open directly after enabling limited browser actions. Allow browser access once; Stop is always visible above this composer.");
        else field.removeAttribute("aria-description");
        field.placeholder = compact ? "Control computer" : photo
            ? "Ask about this frame"
            : perform
              ? "Type or speak a command"
              : "What would you like to find?";
        foot.textContent = photo
            ? "Select and review one frame. Send shares that frame with " +
              (provider ? "ChatTPG and " + provider.model : "ChatTPG for text recognition") +
              ". Other apps are guidance only. Avoid sensitive information."
            :  "Review actions before opening ChatTPG tools, supported public links or the optional Windows document companion, except fixed public destinations in explicitly armed browser mode. Other apps are guidance only. " +
              (perform ? "Tap Speak one action. A pause transcribes for review; nothing runs automatically unless direct browser actions are explicitly armed. " : "") +
              (matchMedia("(pointer:coarse)").matches ? "Tap Stop to stop." : "Choose Stop or press Esc twice to stop.");
        syncMicButton();
    }
    function syncMicButton() {
        const compact=host.classList.contains("mini");
        const state=recording ? (recording.held ? "held" : recording.ready ? "recording" : "permission") :
            speechWork ? "transcribing" : "idle";
        const label=state==="permission" ? "Cancel microphone permission" :
            state==="recording" ? "Stop recording and review" :
            state==="held" ? "Review recorded instruction" :
            state==="transcribing" ? "Cancel transcription" :
            compact ? "Speak one reviewed action" : perform && !source.mode ? "Speak one action" : "Speak to Skydive";
        host.dataset.micState=state;
        micButton.title=label;
        micButton.setAttribute("aria-label",label);
        micButton.setAttribute("aria-pressed",String(state==="recording"));
        micButton.replaceChildren(icon(state==="recording" ? "stop" : state==="held" ? "send" :
            state==="transcribing" ? "close" : "mic"));
    }
    function mode(value) {
        if (perform !== value) {
            disarmBrowser();
            sharedSpeechConsent = personalSpeechConsent = null;
        }
        if (perform !== value && (recording || speechWork || reviewedCommand || lastAction)) {
            cancel(); lastAction = null;
            result.textContent = "Mode changed. Recording or action canceled.";
        }
        perform = value;
        ask.setAttribute("aria-pressed", String(!perform));
        act.setAttribute("aria-pressed", String(perform));
        hints();
    }
    function setSendLabel(label) {
        sendButton.title = label;
        sendButton.setAttribute("aria-label", label);
    }
    function preview() {
        cancel();
        selectedFrame = null;
        stage.hidden = false;
        sourceLabel.textContent = source.description + " · local preview";
        canvasWrap.replaceChildren(source.image || source.video);
        expand.hidden = again.hidden = true;
        freeze.hidden = source.mode === "image";
        setSendLabel(source.mode === "image" ? "Send to Skydive" : "Review frame");
        result.replaceChildren();
    }
    function selectFrame() {
        if(!source.mode) throw new Error("Choose a picture or share a screen first.");
        cancel();
        selectedFrame = source.snapshot();
        if(source.mode === "video") source.video.pause();
        canvasWrap.replaceChildren(selectedFrame.canvas);
        freeze.hidden = true;
        expand.hidden = false;
        again.hidden = source.mode === "image";
        again.textContent = source.mode === "video" ? "Choose another moment" : "Back to live preview";
        const capturing = ["screen","camera","self"].includes(source.mode);
        sourceLabel.textContent = capturing
            ? "Selected frame · screen or camera still active; Stop ends sharing"
            : "Selected frame";
        setSendLabel(source.mode === "image" ? "Send to Skydive" : "Send selected frame");
        result.textContent = "Review this exact frame. Nothing is sent until you submit a question.";
        field.focus();
    }
    async function openMedia(kind, file) {
        if (typedOnlyChat()) {
            result.textContent = "Your selected chat provider supports typed text only. Visual uploads are unavailable; browser actions still work.";
            return;
        }
        disarmBrowser();
        sharedSpeechConsent = personalSpeechConsent = null;
        const epoch = ++mediaEpoch;
        lastAction = null;
        cancel();
        const opening = source.open(kind, file, { keepScreenFocus: kind === "screen" });
        result.textContent = kind === "screen" || kind === "camera"
            ? "Waiting for your browser’s sharing permission. Nothing is sent."
            : "Opening your local picture or video. Nothing is sent.";
        try {
            await opening;
            if (epoch !== mediaEpoch || host.hidden || host.classList.contains("mini")) return;
            if (source.mode) result.textContent = source.mode === "image"
                ? "Local preview only. Ask a question to send one frame."
                : "Local preview only. Select and review a frame before sending." ;
        } catch (e) {
            if (epoch === mediaEpoch && !host.hidden) result.textContent = e.message;
        }
    }
    function openDesktopCompanion(transferred = "") {
        // The companion is a different permission path. Never leave a
        // browser frame, recording or pending action running behind it.
        const draft = typeof transferred === "string" && transferred ? transferred : source.mode ? "" : field.value;
        reset("Screen, camera and microphone are off.");
        field.value = draft;
        window.chatTPGDocumentCompanion.open(typeof transferred === "string" ? transferred : "");
    }
    function settings() {
        const d = prefDialog("Skydive settings");
        const rules = node("textarea");
        rules.maxLength = 500;
        rules.rows = 3;
        rules.placeholder = "For example, give one short step at a time.";
        rules.value = window.prefs.skyRules;
        const clearTask = prefButton("Clear", () => {
            d.close();
            reset("Current Sky Dive task cleared. Screen, camera and microphone are off.");
            // Clearing from the settings dialog returns focus to a visible control.
            if (!host.hidden) field.focus({preventScroll:true});
        });
        clearTask.disabled = host.hidden;
        d.append(
            prefRow(
                "Keyboard shortcut",
                prefSelect("skyKey", [
                    ["Space", "Ctrl + Space"],
                    ["ShiftSpace", "Ctrl + Shift + Space"],
                    ["KeyJ", "Ctrl + Shift + J"],
                    ["off", "Off"],
                ]),
                "Works in this ChatTPG browser tab only. No microphone starts from this shortcut.",
            ),
            prefRow("Read answers aloud", prefSwitch("skySpeech")),
            prefRow("Visual guidance", prefButton("Open visual tools", () => {
                d.close();
                if (document.querySelector("#full-settings-view:not([hidden])")) closeSpaceView();
                openTools();
            }), "Opens a separate source-selection surface. No screen, camera or microphone starts."),
            prefRow("Voice settings", prefButton("Open", () => {
                d.close();
                close(false);
                showPreferences("voice");
            }), "Ends this Sky Dive session before opening speech language, microphone and voice settings."),
            prefRow("Model & API", prefButton("Open", () => {
                d.close();
                close(false);
                window.openProviderSettings();
            }), "Ends this session. Existing account provider rules determine available models; there is no separate Sky Dive model."),
            prefRow("Clear current task", clearTask, "Stops this session's capture and clears its draft, reviewed action and temporary frame context. Does not delete saved chats, files or account memory."),
            prefRow("Mouse speed", "Not available", "Sky Dive does not control the system pointer from the web. The optional Windows companion requires local approval."),
            prefRow("Type while working", "Review first", "Transcripts remain editable drafts. Automatic typing outside the reviewed actions is not supported."),
            prefButton("Windows document companion", () => {
                d.close();
                openDesktopCompanion();
            }),
            node("p", "Custom instructions for image questions"),
            rules,
            prefButton("Save", async () => {
                await savePreferences({ skyRules: rules.value });
                d.close();
            }),
        );
    }
    function speak(text) {
        if (!window.prefs.skySpeech || !text) return;
        readout = new AbortController();
        const signal = readout.signal;
        (async () => {
            for (const chunk of splitCallSentences(spokenText(text.slice(0, 900)))) {
                if (signal.aborted) break;
                await speakCallSentence(chunk, callVoice(chunk), signal, () => {});
            }
        })().catch(() => {
            if (!signal.aborted) result.append(node("small", " Voice playback unavailable."));
        });
    }
    function show(text) {
        result.textContent = text;
        speak(text);
    }
    const ACTION_PAUSE_FRAMES = Math.round(1.25 * MIC_SAMPLE_RATE);
    const ACTION_ONSET_FRAMES = Math.round(0.2 * MIC_SAMPLE_RATE);
    const SKY_MAX_FRAMES = 20 * MIC_SAMPLE_RATE;
    const SKY_COMPACT_LIMIT_MS = 20_000, SKY_HOLD_LIMIT_MS = 30_000;
    // Extra quiet-input evidence is for an explicit local diagnostic only.
    const LOCAL_DIAGNOSTIC_RMS = 0.003;
    const LOCAL_DIAGNOSTIC_FRAMES = Math.round(0.35 * MIC_SAMPLE_RATE);
    function openSharedDraft() {
        if (host.hidden || source.mode || activeCall || capture || window.sharedVoiceBusy?.()) return;
        cancel();
        lastAction = null;
        const before = field.value, epoch = mediaEpoch, mini = host.classList.contains("mini"), actionMode = perform;
        window.openSharedVoice?.({scope:"sky", seconds:20,
            current:() => !host.hidden && !source.mode && mediaEpoch === epoch &&
                field.value === before && perform === actionMode && host.classList.contains("mini") === mini,
            accept(text) {
                const next = [before.trimEnd(), text].filter(Boolean).join(" ");
                if (next.length > field.maxLength) { result.textContent = "Draft is too long; shorten the existing text and try again."; return; }
                field.value = next;
                result.textContent = "Transcript copied as an editable draft. Press Send to request action review; nothing ran automatically.";
                field.focus({preventScroll:true});
            }});
    }
    function voiceRetryFeedback(data) {
        const audio = data?.audio || {};
        if (data?.outcome === "no-signal") return "I couldn't hear that. Try again. No microphone signal reached ChatTPG. Check Settings > Voice > Microphone and your input volume.";
        if (data?.outcome === "no-speech") {
            if (Number.isFinite(audio.duration) && audio.duration < 1) return "I couldn't hear that. Try again. The recording was too brief to recognize confidently; speak one complete phrase before pausing.";
            if (Number.isFinite(audio.rms) && audio.rms < 0.008) return "I couldn't hear that. Try again. The input was weak; select your microphone in Settings > Voice and speak closer to it.";
            return "I couldn't hear that. Try again. Audio arrived, but speech was not recognized confidently. Speak clearly and select the correct speech language in Settings > Voice.";
        }
        return "I couldn't hear that. Try again. Check the microphone and speech language in Settings > Voice.";
    }
    function voiceInputFeedback(rms, noise, heardSpeech) {
        if (rms >= Math.max(0.008, noise * 3)) return "Input detected. Speak one action; pause to review.";
        return heardSpeech ? "Waiting for more input or a pause to review." : "Input quiet. Speak near the selected microphone.";
    }
    function voiceContextCurrent(session) {
        return !workspaceSessionBlocked && !document.hidden && !host.hidden &&
            !activeCall && host.classList.contains("mini") === session.compact && window.account === session.account &&
            session.ownerContext === workspaceSessionContext && session.ownerContext === window.account?.sessionContext &&
            session.owner === window.account?.storageKey &&
            session.providerRevision === (window.personalProvider?.revision || null) &&
            session.providerName === (window.personalProvider?.provider || null) &&
            session.sttRevision === (personalSkySTT()?.revision || null) &&
            perform === session.perform && source.mode === session.sourceMode &&
            (!session.oneAction || Boolean(window.account && session.ownerContext));
    }
    function releaseSkyMic(session) {
        clearTimeout(session.deadlineTimer);
        session.deadlineTimer = null;
        releaseMic(session);
    }
    function compactExpired(session) {
        return session.compact && performance.now() >= session.deadline;
    }
    function discardHeldRecording(session) {
        if (recording !== session || !session.held) return;
        cancel();
        result.textContent = "Recording discarded. Tap the mic to start again.";
    }
    function expireCompactRecording(session) {
        if (recording !== session || session.held || !session.compact) return;
        const remaining = session.deadline - performance.now();
        if (remaining > 0) {
            clearTimeout(session.deadlineTimer);
            session.deadlineTimer = setTimeout(() => expireCompactRecording(session),remaining);
            return;
        }
        // The consent-anchored wall deadline applies even if permission is
        // pending, the worklet stalls, or zero PCM frames are delivered.
        // Leave no review button for an unfinished setup or empty recording.
        if (voiceContextCurrent(session) && session.ready && session.frames && field.value === session.baseDraft) {
            holdCompactRecording(session);
        } else {
            cancel();
            result.textContent = "20-second limit reached. Mic off. No audio available for review.";
        }
    }
    function recordingCurrent(session) {
        if (recording !== session || session.held) return false;
        if (compactExpired(session)) {
            expireCompactRecording(session);
            return false;
        }
        return voiceContextCurrent(session);
    }
    async function verifyVoiceSession(session,controller,current) {
        if (!current()) return false;
        // Local single-user visual guidance has no account cookie. Compact
        // reviewed actions always require the signed-in session above.
        if (!session.account) return !session.ownerContext && !session.oneAction;
        if (!session.ownerContext) return false;
        try {
            // Check the actual cookie against the captured document context
            // after STT, not just the stale account object. The shared bounded
            // same-origin request helper sends no dictation/provider payload.
            const data = await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store",
                credentials:"same-origin",redirect:"error"},5000,controller.signal,"Sky Dive session could not be confirmed.");
            return data?.ok === true && current();
        } catch { return false; }
    }
    async function finishVoice(session, explicitStop = false) {
        if (recording !== session) return;
        if (session.held && performance.now() >= session.holdDeadline) {
            discardHeldRecording(session);
            return;
        }
        if (!session.held && compactExpired(session)) {
            expireCompactRecording(session);
            return;
        }
        recording = null;
        clearTimeout(session.holdTimer);
        releaseSkyMic(session);
        if (!workspaceSessionBlocked) syncDictationUI();
        syncMicButton();
        if (!voiceContextCurrent(session) || field.value !== session.baseDraft) {
            session.chunks = [];
            return;
        }
        // A second user gesture can request a local-only diagnostic for sustained
        // quiet input. It is not permission to propose or execute an action.
        const localDiagnostic = Boolean(explicitStop && session.ready && session.oneAction && !session.heardSpeech &&
            session.localSpeech && micConfig?.cloud === false &&
            session.quietEvidence >= LOCAL_DIAGNOSTIC_FRAMES);
        if (!session.frames || (session.oneAction && !session.heardSpeech && !localDiagnostic)) {
            session.chunks = [];
            result.textContent = session.ready ? "No sound captured. Try again. Check Settings > Voice > Microphone and your input volume." : "Microphone setup canceled.";
            return;
        }
        const controller = (active = speechWork = new AbortController());
        syncMicButton();
        result.textContent = localDiagnostic ? "Checking quiet input locally. No action will be proposed." : session.oneAction ? "Transcribing for review…" : "Transcribing…";
        const current = () => active === controller && speechWork === controller && !controller.signal.aborted &&
            voiceContextCurrent(session) && field.value === session.baseDraft;
        try {
            const data = session.personalSTT ? await transcribePersonalSky(session,controller.signal,current) :
                session.sharedSpeech && !localDiagnostic ? await transcribeSharedSky(session, controller.signal, current) :
                await transcribeRecording(session, controller.signal, {localDiagnostic});
            if (!current()) return;
            if (!await verifyVoiceSession(session,controller,current)) {
                if (current()) result.textContent = "Workspace session could not be confirmed. No transcript shown.";
                return;
            }
            if (!current()) return;
            const text = data.outcome && data.outcome !== "transcript" ? "" : data.text?.trim();
            if (!text) {
                result.textContent = voiceRetryFeedback(data);
                return;
            }
            const draft = [session.baseDraft.trimEnd(), text].filter(Boolean).join(" ");
            if (draft.length > field.maxLength) {
                result.textContent = "The words are too long for this question. Try a shorter recording.";
                return;
            }
            field.value = draft;
            // Only a fresh explicit one-action utterance can propose a fixed
            // command; in armed mode exact public destinations can navigate.
            // Never submit free-form model output or edited/stale drafts.
            const command = !localDiagnostic && session.oneAction && !session.baseDraft.trim() &&
                (fixedCommand(text) || contextualCommand(text) || documentCommand(text));
            if (command?.direct && session.navigationArm === browserArm && browserArmed() && liveDedicatedTab(browserArm)) {
                await directBrowser(command, session.navigationArm, controller, () =>
                    active === controller && speechWork === controller && !controller.signal.aborted &&
                    voiceContextCurrent(session) && field.value === draft);
            } else if(command?.info) result.textContent=command.info;
            else if (command) reviewCommand(command, text, true);
            else result.textContent = localDiagnostic ? "Local diagnostic draft only. Check the words and press send to request review." : "Check the words and press send.";
            field.focus({preventScroll:true});
        } catch (e) {
            if (current()) result.textContent = e?.status === 429 ?
                (session.personalSTT ? "Selected speech provider limit reached. No automatic retry or fallback." :
                    "Shared speech limit reached. Try later or choose your own compatible speech provider. No automatic retry.") :
                session.personalSTT ? "Selected speech provider unavailable. No automatic retry or fallback. Type an instruction instead." :
                session.sharedSpeech ? "Shared speech unavailable. No automatic retry or fallback. Type an instruction instead." :
                "Transcription did not complete. No transcript shown.";
        } finally {
            session.chunks = [];
            if (active === controller) active = null;
            if (speechWork === controller) speechWork = null;
            syncMicButton();
        }
    }
    function holdCompactRecording(session) {
        if (recording!==session || session.held) return;
        session.held=true;
        // The hard cap stops the real track. A capped compact recording is
        // retained briefly in RAM only; do not automatically transcribe it.
        releaseSkyMic(session);
        syncMicButton();
        result.textContent="20-second limit reached. Mic off. Tap Review; nothing sent.";
        session.holdDeadline = performance.now() + SKY_HOLD_LIMIT_MS;
        session.holdTimer=setTimeout(()=>discardHeldRecording(session),SKY_HOLD_LIMIT_MS);
    }
    function voiceSamples(session, samples) {
        if (!recordingCurrent(session) || !samples.length) return;
        const chunk = samples.subarray(0, SKY_MAX_FRAMES - session.frames);
        if (!chunk.length) return;
        session.chunks.push(chunk);
        session.frames += chunk.length;
        if (session.oneAction) {
            let energy = 0;
            for (const sample of chunk) energy += sample * sample;
            const rms = Math.sqrt(energy / chunk.length);
            // Continuous RMS evidence; no single peak, no change to action VAD.
            session.quietRun = rms >= LOCAL_DIAGNOSTIC_RMS ? (session.quietRun || 0) + chunk.length : 0;
            session.quietEvidence = Math.max(session.quietEvidence || 0, session.quietRun);
            if (session.ready && session.frames - (session.levelFeedbackFrames || 0) >= MIC_SAMPLE_RATE / 2) {
                session.levelFeedbackFrames = session.frames;
                result.textContent = session.compact ?
                    (rms >= Math.max(0.008,session.noise*3) ? (session.navigationArm ? "Mic on. Input detected. Pause or tap Stop." : "Mic on. Input detected. Tap Stop to review.") : "Mic on. Input quiet. Tap Stop when finished.") :
                    "Mic on. " + voiceInputFeedback(rms, session.noise, session.heardSpeech);
            }
            if (rms >= Math.max(0.008, session.noise * 3)) {
                session.voiced += chunk.length;
                session.lastVoice = session.frames;
                session.heardSpeech ||= session.voiced >= ACTION_ONSET_FRAMES;
            } else {
                session.voiced = Math.max(0, session.voiced - chunk.length / 2);
                session.noise += 0.02 * (rms - session.noise);
            }
            if ((!session.compact || session.navigationArm && browserArmed() && session.navigationArm === browserArm) && session.heardSpeech && session.frames - session.lastVoice >= ACTION_PAUSE_FRAMES) {
                void finishVoice(session);
                return;
            }
        }
        // Silence by itself never uploads in one-action mode, even at the
        // recording cap. A spoken turn is always bounded.
        if (session.frames >= SKY_MAX_FRAMES) {
            if (session.compact) holdCompactRecording(session);
            else void finishVoice(session);
        }
    }
    async function transcribePersonalSky(session, signal, current) {
        if (!current() || !sameScope(personalSpeechConsent) ||
            personalSpeechConsent.revision !== session.sttRevision ||
            personalSkySTT()?.revision !== session.sttRevision)
            throw new DOMException("Speech stopped.", "AbortError");
        const body = encodeWav(session);
        session.chunks = [];
        return boundedDictationRequest("/api/transcribe", {
            method:"POST",
            headers:{"Content-Type":"audio/wav","X-Speech-Language":session.language,
                ...(session.providerRevision ? {"X-Oxygen-Provider":session.providerRevision} : {}),
                "X-Oxygen-Audio-STT":session.sttRevision},
            body,
        }, 45000, signal, "Selected speech provider timed out.");
    }
    async function transcribeSharedSky(session, signal, current) {
        if (!current() || !sameScope(sharedSpeechConsent) || !sharedSkyAvailable())
            throw new DOMException("Speech stopped.", "AbortError");
        const rid = Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2,"0")).join("");
        const wav = encodeWav(session);
        session.chunks = [];
        try {
            const data = await boundedDictationRequest(sharedSpeechPath+"transcribe", {
                method:"POST", headers:{"Content-Type":"audio/wav","X-Shared-Voice-Request":rid,
                    "X-Shared-Voice-Consent":"1","X-Speech-Language":sharedSpeechLanguages.has(session.language)?session.language:"auto"},
                body:wav,
            }, 24000, signal, "Shared speech timed out.");
            if (!current() || !sameScope(sharedSpeechConsent) || !sharedSkyAvailable())
                throw new DOMException("Speech stopped.", "AbortError");
            if (!["transcript","no-speech","no-signal"].includes(data?.outcome) ||
                (data.outcome === "transcript" && (data.model !== "whisper-large-v3" ||
                typeof data.text !== "string" || !data.text.trim() || data.text.length > 2000 ||
                /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/.test(data.text) ||
                /[\uD800-\uDFFF]/u.test(data.text)))) throw new Error("Invalid shared transcript.");
            return data;
        } catch(error) {
            if (sameScope(session.scope) && !window.personalProvider)
                workspaceFetch(sharedSpeechPath+"cancel",{method:"POST",headers:{"X-Shared-Voice-Request":rid}}).catch(()=>{});
            throw error;
        }
    }
    async function voice(event) {
        if (recording) {
            if (!recording.ready && !recording.held) {
                cancel();
                result.textContent = "Microphone setup canceled.";
            } else await finishVoice(recording, true);
            return;
        }
        if (speechWork) {
            cancel();
            result.textContent = "Transcription canceled. Nothing was sent as an action.";
            return;
        }
        const compact = host.classList.contains("mini");
        const oneAction = (compact || perform) && !source.mode;
        if (workspaceSessionBlocked || document.hidden || host.hidden ||
            (oneAction && (!window.account || !workspaceSessionContext || window.account.sessionContext !== workspaceSessionContext))) {
            result.textContent = "Sign in and open Skydive to record an action.";
            return;
        }
        if(window.providerMutationBusy?.()){
            result.textContent="Wait for the model connection to finish changing.";return;
        }
        if(window.personalProvider?.provider==="agentrouter"){
            result.textContent="AgentRouter supports typed text only. Choose a voice-capable chat provider for spoken Sky Dive commands. Typed local browser actions are still available.";return;
        }
        const personalSTT = personalSkySTT();
        const sharedSpeech = sharedSkyAvailable() && oneAction;
        if (typedOnlyChat() && !personalSTT) {
            result.textContent = "Connect a compatible speech-to-text provider in Model & API to speak. You can type commands now.";
            return;
        }
        if (!event?.isTrusted || capture || activeCall || window.sharedVoiceBusy?.() ||
            (!micConfig?.ready && !sharedSpeech && !personalSTT) || !micSupported) {
            result.textContent = "Microphone unavailable or already in use. Type a question instead.";
            return;
        }
        if (personalSTT && (!sameScope(personalSpeechConsent) || personalSpeechConsent.revision !== personalSTT.revision)) {
            if (!window.confirm("Send Sky Dive voice recordings to your selected speech provider " + personalSTT.provider +
                " (" + personalSTT.model + ")? This uses your own API quota. Recordings are sent on Stop or a speaking pause in direct browser mode. No automatic fallback.")) return;
            personalSpeechConsent = {...scopedAccount(),revision:personalSTT.revision};
        }
        if (sharedSpeech && !sameScope(sharedSpeechConsent)) {
            if (!window.confirm("Use shared free Groq Whisper for Sky Dive speech in this session? One bounded recording is sent on Stop, or after a speaking pause in direct browser mode. Shared quotas apply; no paid fallback. You can Stop or close Sky Dive at any time.")) return;
            sharedSpeechConsent = scopedAccount();
        }
        if (!sharedSpeech && !personalSTT && !allowTranscription()) return;
        cancel(); lastAction = null;
        const session = (recording = {
            chunks: [], frames: 0, ready: false, voiced: 0, lastVoice: 0, heardSpeech: false, noise: 0.0025,
            compact, oneAction, perform, sourceMode: source.mode, account: window.account, baseDraft: field.value,
            ownerContext: workspaceSessionContext, owner: window.account?.storageKey,
            providerRevision: window.personalProvider?.revision || null, providerName: window.personalProvider?.provider || null,
            localSpeech: !sharedSpeech && !personalSTT && micConfig?.cloud === false, quietRun: 0, quietEvidence: 0,
            personalSTT:Boolean(personalSTT),sttRevision:personalSTT?.revision || null,
            sharedSpeech, scope:scopedAccount(), navigationArm:browserArmed()?browserArm:null,
            language: (window.prefs?.speechLanguage || "").split("-")[0],
            deadline: compact ? performance.now() + SKY_COMPACT_LIMIT_MS : null
        });
        if (compact) session.deadlineTimer = setTimeout(() => expireCompactRecording(session),SKY_COMPACT_LIMIT_MS);
        syncDictationUI();
        result.textContent = "Waiting for microphone access. Tap again to cancel.";
        syncMicButton();
        try {
            if (sharedSpeech) {
                const probe = active = new AbortController();
                try {
                    const status = await boundedDictationRequest(sharedSpeechPath+"status",{method:"POST"},
                        5000,probe.signal,"Shared speech eligibility could not be confirmed.");
                    if (!recordingCurrent(session) || probe.signal.aborted) return;
                    if (status?.available !== true || status.transcription !== true) {
                        cancel(); result.textContent = "Shared speech is unavailable for this sign-in. No audio sent."; return;
                    }
                } finally { if (active === probe) active = null; }
            }
            if (!recordingCurrent(session)) return;
            await openMicrophone(
                session,
                () => recordingCurrent(session),
                (samples) => voiceSamples(session, samples),
                () => {
                    if (recording === session && !session.held) {
                        cancel();
                        result.textContent = "Microphone stopped. Tap Speak to record again.";
                    }
                },
                {requireSelectedDevice: true},
            );
            if (recordingCurrent(session)) {
                session.ready = true;
                syncMicButton();
                result.textContent = compact && session.navigationArm ? "Mic on. Speak one instruction; a pause transcribes. Tap Stop when ready." :
                    compact ? "Mic on. Speak one instruction. Tap Stop to review." :
                    oneAction ? "Mic on. Speak one action; a pause transcribes for review. Tap again to stop." :
                    "Mic on. Tap again to transcribe.";
            }
        } catch (e) {
            if (recording === session && !session.held) {
                cancel();
                result.textContent = e.name === "NotAllowedError" ? "Allow microphone access to speak." :
                    sharedSpeech && (e.status === 403 || e.status === 404 || e.status === 503 || e.status === 429) ?
                        "Shared speech is unavailable or limited. No audio sent; type an instruction instead." :
                    ((e.name === "OverconstrainedError" || e.name === "NotFoundError") && window.prefs?.microphone ?
                        "Selected microphone unavailable. Choose it again in Settings > Voice > Microphone." :
                        "Microphone unavailable. Type a question or try again.");
            }
        }
    }
    // Commands come only from user text or reviewed dictation, never OCR or model output.
    const actions = [
        [
            /\b(dark|light|black)\s*(?:mode|theme)?\b/i,
            "Appearance → Theme",
            "#account-menu-trigger",
            (m) => savePreferences({ theme: m[1].toLowerCase(), foreground: "", background: "" }),
        ],
        [
            /\b(voice|speaker|microphone|audio)\b/i,
            "Settings → Voice",
            "#account-menu-trigger",
            () => showPreferences("voice"),
        ],
        [
            /\b(model|api|gemini|openai)\b/i,
            "Model & API",
            "#composer-model-pill",
            () => window.openProviderSettings(),
        ],
        [
            /\b(settings|preferences)\b/i,
            "Settings → General",
            "#account-menu-trigger",
            () => showPreferences("general"),
        ],
        [
            /\b(memory|memories)\b/i,
            "More → Memory notes",
            "#sidebar-more-btn",
            () => $("#more-memory-btn").click(),
        ],
        [
            /\b(tasks?|scheduled|reminders?)\b/i,
            "More → Reminders & Tasks",
            "#sidebar-more-btn",
            () => $("#more-tasks-btn").click(),
        ],
        [/\b(projects?)\b/i, "Projects", "#projects-toggle-btn", () => window.openProjects()],
        [/\b(plugins?|connectors?)\b/i, "Plugins", "#sidebar-plugins-btn", () => sidebarPluginsBtn.click()],
        [/\b(files?|library|space)\b/i, "Space", "#sidebar-space-btn", () => sidebarSpaceBtn.click()],
        [
            /\b(search|history|find chats)\b/i,
            "Search chats",
            "#sidebar-search-btn",
            () => window.searchChats(),
        ],
        [/\bnew chat\b/i, "New chat", "#new-chat-btn", () => newChatBtn.click()],
        [/\b(?:dot|dod|tod)\b/i, "TOD", "#dot-mode-btn", () => $("#dot-mode-btn").click()],
        [/\b(attach|upload)\b/i, "Add photos & files", "#attach-files", () => attachmentPicker.click()],
    ];
    // Fixed destinations only. A direct navigation needs separately armed
    // scope; otherwise the transcript is an editable reviewed draft.
    const tamilYouTube = new Set([
        "யூடியூப் திற", "யூடியூப் திறக்கவும்", "யூடியூபைத் திற", "யூட்யூப் திற",
        "யூடியூப் ஓபன் பண்ணு", "யூடியூப் ஓபன் பண்ணுங்க", "youtube திற"
    ]);
    const tamilSheet = new Set([
        "எக்செல் ஷீட் உருவாக்கு", "எக்செல் ஷீட் உருவாக்கவும்", "எக்செல் தாள் உருவாக்கு",
        "ஒரு எக்செல் ஷீட் உருவாக்கு", "excel sheet உருவாக்கு", "எக்செல் ஷீட் கிரியேட் பண்ணு"
    ]);
    function fixedCommand(question) {
        const exact = question.normalize("NFC").trim().toLowerCase().replace(/[.!?]$/u, "");
        const site = tamilYouTube.has(exact) || ["ஓபன் யூடியூப்","ஓபன் யூட்யூப்"].includes(exact) ?
            DIRECT_SITES.get("open youtube") : DIRECT_SITES.get(exact);
        if (site) return {title:"Open "+site[0]+" in your browser",url:site[1],target:site[0],direct:true};
        const search=/^search (youtube|google|wikipedia|github) for (.{1,160})$/iu.exec(question);
        if(search)return searchOn(DIRECT_SITES.get("open "+search[1].toLowerCase())[0],search[2]);
        if (/^(?:create (?:an? )?(?:excel sheet|spreadsheet|sheet)|open (?:the )?(?:spreadsheet|sheet) editor)[.!]?$/i.test(question) || tamilSheet.has(exact))
            return {title:"Open the ChatTPG spreadsheet editor (XLSX)", run:()=>window.openSkydiveSheetEditor()};
        return null;
    }
    // A remembered target is a short-lived *name*, never an authorization.
    // A query/insert is always shown for review, even during a fixed-site grant.
    function searchOn(target,query) {
        const sources={YouTube:["https://www.youtube.com/results","search_query"],Google:["https://www.google.com/search","q"],
            Wikipedia:["https://en.wikipedia.org/w/index.php","search"],GitHub:["https://github.com/search","q"]};
        if(!Object.hasOwn(sources,target))return {info:"Name the site to search first. No keywords were sent."};
        if(!query.trim() || [...query].length>160 || /[\p{C}]/u.test(query))
            return {info:"Use one short search phrase. Nothing was sent."};
        const [base,key]=sources[target],url=new URL(base);
        url.searchParams.set(key,query.trim());
        return {title:"Search "+target+" for "+JSON.stringify(query.trim()),url:url.href,target,query:query.trim()};
    }
    function contextualCommand(question) {
        const target=targetName();
        if(/[;\r\n]/u.test(question) || /\b(?:do not|don['’]t|never|and then|then open|then switch)\b/iu.test(question))return null;
        if(/^(?:switch to|focus|return to) (?:the |my |that )?(?:dedicated |sky dive |browser )?tab[.!]?$/iu.test(question) ||
            /^(?:switch tabs?|அந்த டேபுக்கு மாறு|அந்த டேபுக்கு போ)[.!]?$/iu.test(question)){
            const grant=browserArm;
            if(!target || !browserArmed() || !liveDedicatedTab(grant) || !grant.navigated)
                return {info:"No dedicated Sky Dive tab is available. Choose the tab yourself; personal tabs are not controlled."};
            return {title:"Focus your dedicated Sky Dive tab",run:()=>{
                if(!browserArmed()||browserArm!==grant||!liveDedicatedTab(grant))throw Error("The dedicated tab is no longer available.");
                grant.tab.focus();
            }, done:"Asked your browser to focus the dedicated Sky Dive tab. No other tab was selected."};
        }
        const tamilSearch=/^(?:அதுல|அதில்) (.+?) (?:தேடு|தேடுங்க|சர்ச் பண்ணு)[.!]?$/u.exec(question);
        if(tamilSearch)return searchOn(target,tamilSearch[1]);
        const query=/^search (?:there |in it |on it )?(?:for )?(.+?)$/iu.exec(question);
        if(query && (target || /^search (?:there|in it|on it|for) /iu.test(question)) &&
           !/^search (?:chats?|history|youtube for|google for|wikipedia for|github for)\b/iu.test(question)){
            return searchOn(target,query[1]);
        }
        const write=/^(?:write|type|insert) (?:in|into) (?:it|that document|notepad):? (.+)$/iu.exec(question) ||
            /^(?:write|type|insert) (.+?) (?:in|into) (?:it|that document|notepad)[.!]?$/iu.exec(question) ||
            /^(?:அதில்|அதுல) (.+?) (?:எழுது|எழுதுங்க)[.!]?$/u.exec(question);
        if(write){
            if(target!=="Notepad" && !/\bnotepad\b/iu.test(question))return {info:"Choose the document first. Nothing was written."};
            const draft="Type: "+write[1];
            if(!window.chatTPGDocumentCompanion.isDocumentRequest(draft))return {info:"Use one short line of document text. Nothing was written."};
            return documentCommand(draft);
        }
        return null;
    }
    function documentCommand(question) {
        const prefix = /^document: (.+)$/iu.exec(question);
        const draft = prefix ? prefix[1] : question;
        const direct = /^(?:click |type(?:[: ]|$)|insert(?:[: ]|$)|scroll |open notepad(?:[.!?]?$| and ))/iu.test(question);
        if (!(prefix || direct || !actions.some(([pattern]) => pattern.test(question))) ||
            !window.chatTPGDocumentCompanion.isDocumentRequest(draft)) return null;
        return {
            title: "Review Windows document request: " + draft,
            run: () => {
                openDesktopCompanion(draft);
                if(/^open notepad(?:[.!?]?$| and )/iu.test(draft))rememberTarget("Notepad");
            },
            done: "Request transferred as a draft. Pair, preview and request local review in the Windows companion."
        };
    }
    async function directBrowser(command, authorization, controller, current, initial = false) {
        if (!command.direct || authorization !== browserArm || !browserArmed(initial) || !liveDedicatedTab(authorization) || !current()) return;
        if (![...DIRECT_SITES.values()].some(site=>site[1]===command.url)) return;
        let data;
        try {
            data = await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store",
                credentials:"same-origin",redirect:"error"},5000,controller.signal,"Browser session could not be confirmed.");
        } catch { data = null; }
        if (!current() || authorization !== browserArm) return;
        if (!browserArmed(initial) || data?.ok !== true) {
            disarmBrowser();
            reviewCommand(command,field.value,false,"Browser access or sign-in could not be confirmed. Nothing opened.");return;
        }
        try {
            authorization.tab.location.replace(command.url);
            authorization.navigated=true;
            rememberTarget(command.target);
            authorization.remaining--;
        } catch {
            disarmBrowser();
            reviewCommand(command,field.value,false,"The dedicated tab is unavailable. Nothing opened by Sky Dive. Use the reviewed link.");return;
        }
        field.value="";
        reviewedCommand=null;
        result.textContent="Navigation requested in your dedicated tab: "+command.url+". Check that tab; site loading is not verified here. Return to ChatTPG for the next command or Stop. Your browser may require a new reviewed tab.";
        if(!authorization.remaining)disarmBrowser();
    }
    function reviewCommand(command,question,spoken = false,notice = "") {
        lastAction=null;
        const proposed=reviewedCommand={command,question,...scopedAccount(),draft:field.value};
        const current=()=>reviewedCommand===proposed && !workspaceSessionBlocked && window.account &&
            sameScope(proposed) && field.value===proposed.draft &&
            !document.hidden && !host.hidden && !activeCall && !source.mode;
        result.textContent=(notice?notice+" ":"")+"Review action: "+command.title+"."+(spoken?" Check the editable words before confirming.":"");
        if (command.url) {
            result.append(node("p",command.url));
            const open=node("a","Open in your browser (new tab)","sky-external-action");
            open.href=command.url;open.target="_blank";open.rel="noopener noreferrer";open.referrerPolicy="no-referrer";
            open.addEventListener("click",event=>{
                if(!current() || !event.isTrusted){event.preventDefault();return;}
                // Keep the actual href until the browser handles this user click.
                reviewedCommand=null;
                if(command.target)rememberTarget(command.target);
                setTimeout(()=>{
                    if(result.contains(open) && !reviewedCommand)result.textContent="You selected Open in your browser. ChatTPG does not control that tab.";
                },0);
            });
            result.append(open);
            // A grant for homepages does not cover search text. Require a fresh
            // click on the precise query and target; never open a personal tab.
            const approved=browserArm;
            if(command.query && command.target===targetName() && browserArmed() && liveDedicatedTab(approved)){
                result.append(prefButton("Search in dedicated tab",async e=>{
                    if(!e.isTrusted || !current() || browserArm!==approved || !browserArmed() || !liveDedicatedTab(approved) || command.target!==targetName())return;
                    // Session is rechecked immediately before this one navigation.
                    if(active || speechWork || recording)return;
                    const controller=active=new AbortController();
                    try{
                        const data=await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store",credentials:"same-origin",redirect:"error"},5000,controller.signal,"Session unavailable.");
                        if(!current() || controller.signal.aborted || browserArm!==approved || !browserArmed() || !liveDedicatedTab(approved))return;
                        if(data?.ok!==true)throw Error();
                        approved.tab.location.replace(command.url);
                        approved.remaining--;approved.navigated=true;rememberTarget(command.target);
                        reviewedCommand=null;field.value="";result.textContent="Search requested in your dedicated "+command.target+" tab. Check that tab for the results.";
                        if(!approved.remaining)disarmBrowser();
                    }catch{
                        if(current() && !controller.signal.aborted){
                            disarmBrowser();
                            reviewCommand(command,question,spoken,"Could not use the dedicated tab. No automatic retry.");
                        }
                    }finally{if(active===controller)active=null;}
                }));
            }
            if (command.direct) {
                result.append(node("p","Optional: enable only these fixed public sites (YouTube, Google, Wikipedia and GitHub) for 3 minutes or up to 5 commands in a dedicated tab. Stop revokes access; other apps require review."));
                result.append(prefButton("Enable direct browser actions",event=>{
                    if (!current() || !event.isTrusted) return;
                    armBrowser(command,current);
                }));
                if(MANAGED_SITES.has(command.url))result.append(prefButton("Open in TOD browser",event=>{
                    if(!current() || !event.isTrusted)return;
                    cancel();disarmBrowser();
                    void window.openSkydiveManagedBrowser?.(command.url);
                }));
            }
        } else {
            const apply=prefButton("Do it",event=>{
                if(!current() || !event.isTrusted)return;
                cancel();
                if (spoken) field.value="";
                try{
                    command.run();
                    if(!host.hidden)result.textContent=command.done || "Spreadsheet editor opened. Review the filename and data, then choose Create.";
                }catch(error){field.value=question;result.textContent=error.message;}
            });
            result.append(apply);
        }
        result.append(prefButton("Cancel action",()=>{
            if(!current())return;
            disarmBrowser();
            cancel();
            field.value=question;
            result.textContent="Action canceled. Nothing changed.";
            field.focus({preventScroll:true});
        }));
    }
    field.addEventListener("input",()=>{
        if (!reviewedCommand && !lastAction && !recording && !speechWork && !active) return;
        cancel(); lastAction = null;
        result.textContent="Draft changed. Recording or action canceled. Send it to review the new action.";
    });
    async function local(question, trusted = false) {
        const fixed=fixedCommand(question) || contextualCommand(question);
        if(fixed?.info){lastAction=null;show(fixed.info);return;}
        if (fixed?.direct && trusted && browserArmed()) {
            const authorization = browserArm, draft = field.value, epoch = mediaEpoch;
            if(!liveDedicatedTab(authorization)){
                authorization.initial=true;authorization.navigated=false;
                authorization.tab=reserveBrowserTab();
                if(!authorization.tab){
                    authorization.initial=false;disarmBrowser();
                    reviewCommand(fixed,question,false,"Browser blocked the dedicated tab. Nothing opened. Use the reviewed new-tab link.");return;
                }
                prepareVoiceTab.hidden=true;prepareVoiceTab.remove();
            }
            const controller = active = new AbortController();
            try{
                await directBrowser(fixed,authorization,controller,()=>active===controller &&
                    !controller.signal.aborted && field.value===draft && mediaEpoch===epoch,authorization.initial);
            }finally{authorization.initial=false;if(active===controller)active=null;}
            return;
        }
        if(fixed){reviewCommand(fixed,question);return;}
        // Do not convert a negative, quoted or multi-action instruction into a generic settings action.
        if (/^[\s'"“‘]|\b(?:do not|don['’]t|never|not to|without|instead of)\b|[;\r\n]/iu.test(question) || /^(?:open|search|launch|start)\b.*\b(?:and|then)\b/iu.test(question) && !documentCommand(question)) {
            lastAction=null;field.value=question;show("No action taken. Use one clear positive command.");return;
        }
        // Explicitly unsupported external/application requests must not fall
        // through to the older generic Chat search or Settings matches.
        if (/^(?:open|search) youtube\b/i.test(question) ||
            /^(?:open|launch|start) (?:microsoft )?excel\b/i.test(question)) {
            lastAction=null;
            field.value=question;
            show("Use Open YouTube, Search YouTube for a short query, or Create Excel sheet. Opening the native Excel application is not supported.");
            return;
        }
        const documentPrefix=/^document: (.+)$/iu.exec(question);
        const directDocument=/^(?:click |type(?:[: ]|$)|insert(?:[: ]|$)|scroll )/iu.test(question);
        const documentAction = documentCommand(question);
        if (documentAction) { reviewCommand(documentAction, question); return; }
        if(documentPrefix || directDocument){
                lastAction=null;field.value=question;
                show("Unsupported document request. Try Find BLUEBIRD, Click BLUEBIRD, Type: Hello, or Scroll down. No request sent.");
                return;
        }
        const match = actions.find(([pattern]) => pattern.test(question));
        if (match) { lastTarget=null; lastAction = [match, question.match(match[0])]; }
        else if (!/^(?:yes|go ahead|do (?:it|that)(?: for me)?)[.!]?$/i.test(question)) lastAction = null;
        if (!lastAction) {
            show(
                "I can open ChatTPG tools and change the theme. Choose Screen, Camera, or Image or video to ask about another app.",
            );
            return;
        }
        const [[, title, selector, run], args] = lastAction;
        const apply = async () => {
            const epoch = mediaEpoch;
            lastAction = null;
            cancel();
            try {
                await run(args);
                if (epoch !== mediaEpoch || host.hidden) return;
                show(title + " · Done");
                if (!document.querySelector("dialog[open]")) collapse(true);
            } catch (e) {
                if (epoch === mediaEpoch && !host.hidden)
                    result.textContent = e.message;
            }
        };
        // The action tab is a request to propose a ChatTPG action, not to
        // execute any matched string. Only a visible review button can run it.
        const proposed = lastAction, draft = field.value, owner = window.account;
        const target = $(selector);
        const rect = target?.getBoundingClientRect();
        if (rect?.width && rect.right > 0 && rect.left < innerWidth) {
            marked = target;
            marked.classList.add("sky-point");
        }
        show((perform ? "Review action: " : "Open ") + title + ".");
        const confirm = prefButton("Do it", event => {
            if (!event.isTrusted || lastAction !== proposed || !owner || owner !== window.account ||
                field.value !== draft || workspaceSessionBlocked || document.hidden || host.hidden || activeCall) return;
            confirm.disabled = decline.disabled = true;
            void apply();
        });
        const decline = prefButton("Cancel action", () => {
            if(lastAction !== proposed)return;
            lastAction = null;
            cancel();
            result.textContent = "Action canceled. Nothing changed.";
            field.focus();
        });
        result.append(confirm, decline);
    }
    async function visual(question) {
        if (typedOnlyChat()) {
            result.textContent = "Your selected chat provider does not support visual uploads. No frame sent.";
            return;
        }
        if (!selectedFrame) selectFrame(); // image chooser already showed this still image
        const { frame, canvas } = selectedFrame;
        canvasWrap.replaceChildren(canvas);
        result.textContent = "Reading the selected frame…";
        sendButton.disabled = true;
        sendButton.setAttribute("aria-busy", "true");
        const controller = (active = new AbortController());
        let data;
        try {
            data = await request("/api/skydive", {
                method: "POST",
                headers: { ...window.providerHeaders(), "Content-Type": "application/json" },
                body: JSON.stringify({ question, frame, history, instructions: window.prefs.skyRules }),
                signal: controller.signal,
            });
        } catch (error) {
            if (active === controller) throw error;
            return;
        }
        if (active !== controller) return;
        sendButton.disabled = false;
        sendButton.removeAttribute("aria-busy");
        history = [
            ...history,
            { role: "user", content: question },
            { role: "assistant", content: data.answer },
        ].slice(-4);
        show(data.answer);
        const markers = node("div", null, "sky-markers");
        markers.setAttribute("role", "group");
        markers.setAttribute("aria-label", "Frame markers");
        for (const [i, point] of data.points.entries()) {
            const pin = node("b", String(i + 1), "sky-pin");
            pin.title = point.label;
            if (point.y < 15) pin.classList.add("below");
            pin.style.left = point.x + "%";
            pin.style.top = point.y + "%";
            canvasWrap.append(pin);
            pin.setAttribute("aria-hidden", "true");
            const row = node("div", null, "sky-marker-row");
            const remove = prefButton("Remove", () => {
                const next = row.nextElementSibling || row.previousElementSibling;
                pin.remove();
                row.remove();
                if (!markers.childElementCount) markers.remove();
                (next?.querySelector("button") || field).focus();
            });
            remove.setAttribute("aria-label", "Remove marker " + (i + 1) + ": " + point.label);
            row.append(node("span", (i + 1) + " · " + point.label), remove);
            markers.append(row);
        }
        if (markers.childElementCount) result.append(markers);
    }
    // Programmatic submit/requestSubmit must not inherit authorization.
    const noteSubmitGesture = event => {
        if (event.isTrusted && !event.isComposing)
            submitGesture = {draft:field.value,at:performance.now()};
    };
    field.addEventListener("keydown",event=>{
        if (event.key==="Enter" && !event.repeat) noteSubmitGesture(event);
    });
    sendButton.addEventListener("click",noteSubmitGesture);
    prompt.onsubmit = async (event) => {
        event.preventDefault();
        const gesture=submitGesture;
        submitGesture=null;
        const trusted = event.isTrusted && gesture && gesture.draft===field.value &&
            performance.now()-gesture.at<1000;
        const question = field.value.trim();
        if (!question || host.hidden || workspaceSessionBlocked || document.hidden) return;
        if (activeCall) {
            result.textContent = "Draft kept. End the active call to review a Sky Dive action.";
            return;
        }
        const epoch = mediaEpoch;
        cancel();
        try {
            if (source.mode && source.mode !== "image" && !selectedFrame) {
                // The moving source may have changed since the user looked.
                // Freeze exactly what will be sent and require a second click.
                selectFrame();
                return;
            }
            if (!host.classList.contains("mini")) field.value = "";
            if (source.mode) await visual(question);
            else await local(question, trusted);
        } catch (e) {
            if (epoch !== mediaEpoch || host.hidden) return;
            if (e.name !== "AbortError") {
                result.textContent = e.message;
                if (!field.value) field.value = question;
            }
            sendButton.disabled = false;
            sendButton.removeAttribute("aria-busy");
        }
    };
    let drag;
    function startDrag(e) {
        if (e.target.closest("button,input,a") || e.button !== 0) return;
        const r = host.getBoundingClientRect();
        drag = [e.clientX - r.left, e.clientY - r.top];
        e.currentTarget.setPointerCapture(e.pointerId);
    }
    function moveDrag(e) {
        if (!drag) return;
        host.style.transform = "none";
        host.style.left =
            Math.max(6, Math.min(innerWidth - host.offsetWidth - 6, e.clientX - drag[0])) + "px";
        host.style.top =
            Math.max(host.classList.contains("mini") ? quickTools.offsetHeight + 4 : 6, Math.min(innerHeight - host.offsetHeight - 6, e.clientY - drag[1])) + "px";
    }
    for (const handle of [header, prompt]) {
        handle.onpointerdown = startDrag;
        handle.onpointermove = moveDrag;
        handle.onlostpointercapture = () => { drag = null; };
    }
    // The dragged compact card has explicit coordinates. Re-clamp when
    // it expands or grows with a preview/result, not just during dragging.
    new ResizeObserver(clampMovedCard).observe(host);
    window.addEventListener("resize", () => host.removeAttribute("style"));
    window.addEventListener(
        "keydown",
        (e) => {
            if (e.repeat || e.isComposing || $("dialog[open]")) return;
            if (
                e.ctrlKey &&
                !e.altKey && !e.metaKey &&
                ((window.prefs.skyKey === "Space" && e.code === "Space" && !e.shiftKey) ||
                    (window.prefs.skyKey === "ShiftSpace" && e.code === "Space" && e.shiftKey) ||
                    (window.prefs.skyKey === "KeyJ" && e.code === "KeyJ" && e.shiftKey))
            ) {
                e.preventDefault();
                if (host.hidden) open();
                else if (host.classList.contains("mini")) hideComposer();
                else collapse(true);
            }
            if (!host.hidden && e.key === "Escape") {
                const now = Date.now();
                if (now - escapeTime < 1000) {
                    reset("Stopped.");
                    escapeTime = 0;
                } else escapeTime = now;
            }
        },
        true,
    );
    window.addEventListener("threadchange", () => { if (!host.hidden || $("#sky-open").dataset.composer) close(); });
    window.addEventListener("pagehide", close);
    document.addEventListener("visibilitychange", () => {
        if(!document.hidden || host.hidden)return;
        // An explicitly approved dedicated tab may take foreground focus.
        // Never retain capture, speech work, review or native pairing in a hidden app.
        // An already approved initial fixed-site navigation can finish its short sign-in check.
        if(sameScope(browserArm) && browserArm.expires>performance.now() && (browserArm.initial || liveDedicatedTab(browserArm)) && !recording && !speechWork && !source.mode && (browserArm.initial || !active)) {
            sharedSpeechConsent=personalSpeechConsent=null;
            window.chatTPGDocumentCompanion?.stop();
            reviewedCommand=lastAction=null;
            if(!browserArm.initial)cancel();
            return;
        }
        reset("Paused. Screen, camera and microphone are off. If the browser switched tabs, reopen Sky Dive and choose this tab or a local image.");
    });
    function syncLauncherShortcut() {
        const key = {Space:"Control+Space", ShiftSpace:"Control+Shift+Space", KeyJ:"Control+Shift+J"}[window.prefs?.skyKey];
        const launcher = $("#sky-open");
        if (key) launcher.setAttribute("aria-keyshortcuts", key);
        else launcher.removeAttribute("aria-keyshortcuts");
    }
    window.addEventListener("prefchange", syncLauncherShortcut);
    syncLauncherShortcut();
    $("#sky-open").onclick = open;
    window.openSkydive = open;
    window.openSkydiveTools = openTools;
    window.closeSkydive = close;
    window.skydiveMicActive = () => Boolean(recording);
    window.syncSkySharedVoice = () => { sharedSpeech.hidden = !window.sharedVoiceConfigured?.(); };
    window.skydiveSettings = settings;
})();
