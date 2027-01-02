"use strict";

const callOpen = document.querySelector("#call-open");
const callPanel = document.querySelector("#call-panel");
const dockedProfile = document.createElement("aside");
dockedProfile.id = "call-docked-profile";
dockedProfile.className = "side-pane";
dockedProfile.hidden = true;
dockedProfile.setAttribute("aria-label", "Assistant summary");
dockedProfile.innerHTML = '<div class="call-docked-profile-body"></div>';
callPanel.after(dockedProfile);

const callBar = document.querySelector("#call-bar");
const callRestore = document.querySelector("#call-restore");
const chatSurface = document.querySelector(".chat");
const mobileCall = matchMedia("(max-width: 42rem)");
const callTimers = document.querySelectorAll("#call-timer, #bar-timer");
const callStatus = document.querySelector("#call-status");
const callDetail = document.querySelector("#call-detail");
const callMute = document.querySelector("#call-mute");
const barMute = document.querySelector("#bar-mute");
const callMuteLabel = document.querySelector("#call-mute-label");
const callMuteIcon = document.querySelector("#call-mute-icon");
const callManual = document.querySelector("#call-manual");
const callRetry = document.querySelector("#call-retry");
const callTiming = document.querySelector("#call-timing");
const pauseFrames = () => Math.round(MIC_SAMPLE_RATE *
    ({Short:0.55, Long:1.6}[window.prefs?.turnPause] || 0.9));
const caption = document.createElement("p");
caption.id = "call-caption";
callDetail.after(caption);
// Each hosted call starts in its owning foreground view with provider consent.
const SHARED_TOD="/api/shared-tod-call/";
const LOCAL_TOD="/api/local-tod-tool/";
const privateCalculatorEligible=(tinyASR,tinyAuto,tinyLang,tinyRemember,selection)=>Boolean(
    micConfig?.privateCalculatorCall && location.hostname==="127.0.0.1" && activeThreadId==="dot" &&
    window.account && workspaceSessionContext && tinyASR && !tinyAuto && ["en","ta"].includes(tinyLang) &&
    tinyRemember && window.publisherVoice?.enabled && !selection.name && !selection.stt && !selection.tts &&
    !window.sharedDemoSelected?.() && !sharedTODAvailable() && !assistantPaused && !input.readOnly &&
    !capture && !activeSendingTurn() && !pendingTextTurns.size && !selectedFiles.length && !readingFiles &&
    !activeReplyQuote && !input.value && !document.hidden && !chatSurface.hidden);
function privateCalculatorRequest(op,data,signal){
    return boundedDictationRequest(LOCAL_TOD+op,{method:"POST",cache:"no-store",keepalive:op==="end",
        headers:{"Content-Type":"application/json"},body:JSON.stringify(data)},10000,signal,"Private calculator call could not be confirmed. No automatic retry.");
}
function endPrivateCalculator(session,generation){
    const ctrl=new AbortController();
    void privateCalculatorRequest("end",{session,generation},ctrl.signal).catch(()=>{});
}
function privateCalculatorChoice(attempt){
    return new Promise(resolve=>{
        const dialog=attempt.dialog=prefDialog("Private local calculator call");
        let done=false;
        const finish=value=>{if(done)return;done=true;resolve(value);if(dialog.open)dialog.close();};
        dialog.addEventListener("close",()=>finish(null),{once:true});
        dialog.append(prefNode("p","Calculator-only pilot: use your already installed TinyASR language pack for a foreground TOD call. Microphone audio stays in this browser; only final recognized text goes to this local computer to answer an exact supported clock or algebra question. Completed pairs are saved in private call history; no model, web search, automatic tasks, recap, audio reply or provider fallback. Up to 5 minutes / 20 completed questions. Ordinary voice calls remain separate."),
            prefButton("Start private calculator call",event=>{if(event.isTrusted)finish("local");}),
            prefButton("Ordinary call",event=>{if(event.isTrusted)finish("ordinary");}),
            prefButton("Cancel",()=>finish(null)));
    });
}
function privateCalculatorText(){showTurnStatus("End the private calculator call before sending typed chat. Your draft is unchanged.",true);return false;}
function privateCalculatorResult(data,common,message,final=false){
    const keys=["answer","capability","generation","message","session","sources","turn",...(final?["ok"]:[])].sort().join(",");
    return Boolean(data&&typeof data==="object"&&Object.keys(data).sort().join(",")===keys&&
        (!final||data.ok===true)&&data.session===common.session&&data.generation===common.generation&&data.turn===common.turn&&data.message===message&&
        ["local.current_clock","local.exact_algebra"].includes(data.capability)&&typeof data.answer==="string"&&
        data.answer.length>0&&data.answer.length<=12000&&Array.isArray(data.sources)&&
        data.sources.length<=(data.capability==="local.current_clock"?1:0)&&data.sources.every(row=>
            row&&Object.keys(row).sort().join(",")==="dateType,publisher,retrieved,title,url"&&
            row.publisher==="IANA"&&row.title==="IANA time zone database 2026f"&&row.url==="https://www.iana.org/time-zones/releases/2026f"&&
            typeof row.retrieved==="string"&&row.retrieved.length<=64&&row.dateType==="retrieved"));
}
function samePrivateCalculatorResult(first,final){
    return first.capability===final.capability&&first.answer===final.answer&&first.message===final.message&&
        first.sources.length===final.sources.length&&first.sources.every((row,i)=>
            ["dateType","publisher","retrieved","title","url"].every(key=>row[key]===final.sources[i][key]));
}
async function privateCalculatorTurn(call,work,transcript,current){
    const turn=crypto.randomUUID(), common={session:call.id,generation:call.generation,nonce:call.localToolPilot.nonce,turn};
    showCall(call,"Thinking");
    const result=await privateCalculatorRequest("turn",{...common,message:transcript},work.abort.signal);
    if(!current())return;
    if(!privateCalculatorResult(result,common,transcript))throw Error("Invalid calculator result.");
    const final=await privateCalculatorRequest("scope",common,work.abort.signal);
    if(!current())return;
    if(!privateCalculatorResult(final,common,transcript,true)||!samePrivateCalculatorResult(result,final))throw Error("Calculator result changed.");
    // The final scope response is followed immediately by the synchronous
    // owner/work fence above and display; never a second calculation.
    call.tinyInterim="";call.preview="";
    recordSpeech(call,"user",transcript);
    recordSpeech(call,"assistant",final.answer,final.sources);
    call.completedVoiceTurns.push(turn);
    call.notice="Private calculator answer. Text only; open Transcript for the complete result.";
    if(call.completedVoiceTurns.length>=20){endCall(false);showTurnStatus("Private calculator call completed its 20-question limit.");}
}
const sharedTODAvailable=(thread=activeThreadId)=>Boolean((thread==="dot" || window.sharedDemoSelected?.() && personalVoiceThreadAllowed(thread,true)) && window.account && workspaceSessionContext &&
    micConfig?.sharedTODCallConfigured && !window.personalProvider && !window.personalSpeech?.stt && !window.personalSpeech?.tts && !workspaceSessionBlocked);
const tinyCallSelection=()=>Boolean(window.tinyAsrSelected?.()||window.tinyAsrAutoSelected?.());
const tinyCallSettingsMatch=call=>Boolean(call.tinyASR)===tinyCallSelection() &&
    Boolean(call.tinyAuto)===(window.tinyAsrAutoSelected?.()===true) &&
    (!call.tinyASR || ((call.tinyAuto||call.tinyLang===window.tinyAsrLanguage?.()) && call.tinyRemember===(window.prefs?.tinyAsrRememberModel===true)));
const tinyLoadNotice="Microphone paused. Unmute to load the language model for another turn.";
const tinyFailureText="On-device transcription stopped. No microphone audio was uploaded. Check Voice settings or choose your configured speech engine.";
const sharedTODId=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
const typedCallProviders=new Set(["deepseek","anthropic","groq","openai-typed","gemini-typed","openrouter-free-key"]);
const selectedCallProvider=()=>({
    name:window.personalProvider?.provider||null,
    chat:window.personalProvider?.revision||null,
    stt:window.personalSpeech?.stt?.revision||null,
    tts:window.personalSpeech?.tts?.revision||null,
});
const sameCallProvider=(a,b)=>a.name===b.name&&a.chat===b.chat&&a.stt===b.stt&&a.tts===b.tts;
// A compact Models & API connection authorizes only its own key. The
// backend publishes only matching linked slots; also reject stale client
// metadata for a separate or different provider before capture/playback.
function unifiedSpeechSlotMatches(slot){
    const provider=window.personalProvider?.provider;
    const expected=({"gemini-typed":"gemini",gemini:"gemini","openai-typed":"openai",openai:"openai",groq:"groq"})[provider];
    const speech=window.personalSpeech?.[slot];
    return Boolean(expected&&speech?.provider===expected&&speech.linked===true&&typeof speech.revision==="string"&&speech.revision);
}
const eligiblePersonalVoice=selection=>typedCallProviders.has(selection.name) &&
    [selection.chat,selection.stt,selection.tts].every(id=>typeof id==="string"&&Boolean(id)) &&
    (window.personalProvider?.unifiedSpeech!==true||(unifiedSpeechSlotMatches("stt")&&unifiedSpeechSlotMatches("tts"))) &&
    Boolean(window.account && workspaceSessionContext && !workspaceSessionBlocked);
const personalVoiceThreadAllowed=(thread,allowDraft=false)=>{
    if(thread==="dot")return true;
    if(thread==="__draft__")return allowDraft && !window.draftProjectId &&
        (!window.draftProject || window.draftProject==="General");
    const meta=threadListData.find(item=>item.id===thread);
    return Boolean(meta && meta.mode==="chat" && meta.space==="General" &&
        !meta.locked && !meta.archived && !meta.studyMode);
};
// Recognize an explicit, complete spoken instruction, never an assistant
// reply, quoted phrase, negation, or phrase embedded in another request.
function spokenEndCallCommand(text) {
    if(typeof text!=="string")return false;
    const command=text.normalize("NFKC").toLocaleLowerCase("en-US").trim()
        .replace(/[.!。！？।]+$/u,"").trim().replace(/\s+/gu," ");
    return /^(?:(?:hey )?(?:tod|dot|chattpg)[, ]+)?(?:please )?(?:end (?:the |this |my )?call|hang up(?: the call)?|cut (?:the |this |my )?call|disconnect (?:the |this )?call)(?: please)?$/u.test(command) ||
        /^(?:(?:டாட்|டாட் டி|டாட் டி ஓ டி)[, ]+)?(?:கால்|காலை|கால்ல|இந்த கால்|இந்த காலை) (?:கட் (?:பண்ணு(?:ங்க|ங்கள்)?|பண்ணிடு(?:ங்க|ங்கள்)?|செய்யு(?:ங்க|ங்கள்)?)|எண்ட் (?:பண்ணு(?:ங்க|ங்கள்)?|பண்ணிடு(?:ங்க|ங்கள்)?)|முடி(?:ங்க|ங்கள்)?|முடித்திடு(?:ங்க|ங்கள்)?|முடிச்சிடு(?:ங்க|ங்கள்)?|முடிக்கவும்)$/u.test(command) ||
        /^(?:(?:tod|dot)[, ]+)?call (?:cut|end) pann(?:u|unga|idu|idunga)$/u.test(command);
}
const OWN_TTS_LIMIT_NOTICE="Selected API voice usage limit reached (provider or workspace rate limit). Check your provider usage dashboard. No automatic retry or fallback.";
const OWN_TTS_CONNECTION_NOTICE="Selected API voice connection changed or is unavailable. Reconnect before calling.";
let personalVoiceConsent=null;
const personalVoiceConsentCurrent=selection=>personalVoiceConsent?.account===window.account &&
    personalVoiceConsent?.context===workspaceSessionContext && sameCallProvider(personalVoiceConsent.selection,selection);

// Consent is scoped to this tab's exact signed-in account/context. It is
// never inferred from a quota notice or retained across account replacement.
let sharedTODConsent=null;
const shareConsentCurrent=()=>sharedTODConsent?.account===window.account &&
    sharedTODConsent?.context===workspaceSessionContext &&
    window.account?.sessionContext===workspaceSessionContext;
function sharedTODControl(op,id,rid="") {
    if(!id || workspaceSessionBlocked || window.personalProvider)return;
    workspaceFetch(SHARED_TOD+op,{method:"POST",headers:{"X-Shared-Call-Session":id,
        ...(rid?{"X-Shared-Call-Request":rid}:{})}}).catch(()=>{});
}
function sharedTODSessionCurrent(call) {
    return call?.context===workspaceSessionContext && call.context===window.account?.sessionContext &&
        call.owner===window.account?.storageKey && !workspaceSessionBlocked;
}
function sharedTODError(status) {
    return status===429?"Shared call limit reached. No automatic retry.":status===403||status===404?
        "Shared call is unavailable for this sign-in.":"Shared call ended or did not complete. No automatic fallback.";
}
const VOICE_ONSET = 0.2 * MIC_SAMPLE_RATE;
const MANUAL_FALLBACK = 8 * MIC_SAMPLE_RATE;
const newCallRecording = () => ({
    chunks: [], frames: 0, voiced: 0, heardSpeech: false, lastVoice: 0, noise: 0.0025,
    // Keep the actual selection for this captured audio, including Auto.
    language: (window.prefs?.speechLanguage || "").split("-")[0],
});
function trimSilentCallPreroll(recording, keepFrames) {
    const drop = Math.max(0, recording.frames - keepFrames);
    let remaining = drop;
    while (remaining > 0 && recording.chunks.length) {
        const first = recording.chunks[0];
        if (first.length <= remaining) {
            remaining -= first.length;
            recording.chunks.shift();
        } else {
            recording.chunks[0] = first.subarray(remaining);
            remaining = 0;
        }
    }
    recording.frames -= drop;
    recording.lastVoice = Math.max(0, recording.lastVoice - drop);
    recording.voiced = Math.min(recording.voiced, recording.frames);
}
let activeCall = null;
let profileOpen = false;
let browserOpen = false;
let transcriptOpen = false;
const transcriptPane = document.querySelector("#transcript-pane");
const transcriptMessagesEl = document.querySelector("#transcript-messages");
const transcriptClose = document.querySelector("#transcript-close");
const transcriptExpand = document.querySelector("#transcript-expand");
let transcriptSession = null;
let transcriptRevision = 0;
let transcriptHandoffCheck = null;
let taskHandoffReview = null;
let taskHandoffTransfer = null;
const liveTranscriptButton = document.createElement("button");
liveTranscriptButton.type = "button";
liveTranscriptButton.id = "live-transcript";
liveTranscriptButton.title = "Call transcript";
liveTranscriptButton.setAttribute("aria-label", "Call transcript");
liveTranscriptButton.setAttribute("aria-controls", "transcript-pane");
liveTranscriptButton.innerHTML = '<svg viewBox="0 0 24 24" class="ui-icon" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="4"/><path d="M7 9h10M7 14h6"/></svg>';
const defaultCallCaptions = call => call.mode !== "dot" && window.prefs.liveTranscript !== false;
const captionToggle = document.createElement("button");
captionToggle.type = "button";
captionToggle.id = "call-cc";
captionToggle.textContent = "CC";
captionToggle.title = "Live captions";
captionToggle.setAttribute("aria-label", "Live captions");
captionToggle.setAttribute("aria-controls", "call-caption");
captionToggle.onclick = () => {
    if (!activeCall || activeCall.localToolPilot) return;
    activeCall.captions = !(activeCall.captions ?? defaultCallCaptions(activeCall));
    renderLiveTranscript(activeCall);
};
const callOptions=document.createElement("div");callOptions.className="call-options";
const callOptionsToggle=document.createElement("button");callOptionsToggle.id="call-options-toggle";callOptionsToggle.type="button";callOptionsToggle.textContent="Call options";callOptionsToggle.setAttribute("aria-label","Call options");
callOptionsToggle.setAttribute("aria-expanded","false");
callOptionsToggle.onclick = () => {
    const open = callOptionsToggle.getAttribute("aria-expanded") !== "true";
    if (open) {
        // Explicit call controls take precedence over any hover disclosure
        // in the same More panel. Both subgroups cannot be open together.
        stopAssistantHoverClose();
        resetAssistantDisclosures(callActionsMenu);
    }
    setCallOptionsExpanded(open);
};
callOptions.append(callOptionsToggle,captionToggle);
const callIdentity = callPanel.querySelector(".call-identity");
const callContent = callPanel.querySelector(".call-panel-content");
const callControls = callPanel.querySelector(".call-controls");
const centerIdentity = document.querySelector("#profile-identity");
const centerIdentityWrap = centerIdentity.closest(".center-identity-wrap");
const desktopDock = matchMedia("(min-width:42.01rem) and (min-height:32.01rem)");
const centerCallDock = document.createElement("div");
centerCallDock.id = "tod-center-call-dock";
centerCallDock.setAttribute("role", "group");
centerCallDock.setAttribute("aria-label", "Call controls");
const joinedName = document.createElement("span");
joinedName.className = "joined-call-name";
joinedName.setAttribute("data-assistant-name", "");
joinedName.textContent = centerIdentity.querySelector("[data-assistant-name]").textContent;
joinedName.tabIndex = 0;
joinedName.setAttribute("role", "button");
joinedName.setAttribute("aria-label", "Float the joined call card");
joinedName.title = "Drag to move the call, or press Enter to float it.";
joinedName.addEventListener("click", () => {
    if (activeCall?.docked && callViewVisible(activeCall)) undockCall(activeCall, true);
});
joinedName.addEventListener("keydown", event => {
    if (!["Enter", " "].includes(event.key) || !activeCall?.docked || !callViewVisible(activeCall)) return;
    event.preventDefault();
    undockCall(activeCall, true);
});
let joinedDrag = null;
centerCallDock.append(joinedName);
centerCallDock.hidden = true;
centerIdentityWrap.after(centerCallDock);
const callDockToggle = document.createElement("button");
callDockToggle.id = "call-dock-toggle";
callDockToggle.type = "button";
callDockToggle.innerHTML = '<svg class="ui-icon" aria-hidden="true"><use href="#icon-phone"/></svg>';
callDockToggle.addEventListener("click", () => {
    if (activeCall?.docked) undockCall(activeCall, true);
    else dockCall(activeCall, floatingPlacement());
});
const callActions = callPanel.querySelector(".call-actions");
const callBackground = document.createElement("button");
callBackground.id = "call-background";
callBackground.type = "button";
callBackground.setAttribute("aria-label", "Allow background audio for this call");
callBackground.setAttribute("aria-pressed", "false");
callBackground.setAttribute("aria-describedby", "call-background-detail");
callBackground.innerHTML = '<span class="call-background-title">Allow background audio <span id="call-background-state">Off</span></span><span id="call-background-detail" class="call-background-detail">Listen and reply outside TOD when you switch chats or tabs, for this call only.</span>';
const awayControls=document.createElement("div");
awayControls.id="tod-away-controls";
awayControls.setAttribute("role","group");
awayControls.setAttribute("aria-label","Ongoing TOD call");
awayControls.hidden=true;
const awayStatus=document.createElement("span"), awayMute=document.createElement("button"), awayEnd=document.createElement("button");
const awayReturn=document.createElement("button"), awayDismiss=document.createElement("button");
let endedAwayNotice=null;
awayDismiss.type="button";awayDismiss.textContent="Dismiss";awayDismiss.hidden=true;
awayDismiss.setAttribute("aria-label","Dismiss TOD call notice");
awayDismiss.onclick=()=>{endedAwayNotice=null;syncCallBadge();};
awayStatus.setAttribute("role","status");
awayReturn.type="button";awayReturn.textContent="Open TOD";awayReturn.hidden=true;
awayReturn.setAttribute("aria-label","Open TOD to retry microphone");
awayReturn.onclick=()=>{if(!awayControls.hidden && !awayReturn.hidden)document.querySelector("#dot-mode-btn").click();};
awayMute.type=awayEnd.type="button";
awayMute.textContent="Mute";awayEnd.textContent="End";
awayMute.setAttribute("aria-label","Mute TOD call");awayEnd.setAttribute("aria-label","End TOD call");
awayMute.onclick=()=>{if(!awayControls.hidden && activeCall && !activeCall.muted && !activeCall.suspended)toggleCallMute();};
awayEnd.onclick=()=>{if(!awayControls.hidden && activeCall?.mode==="dot")endCall(false);};
awayControls.append(awayStatus,awayReturn,awayMute,awayEnd,awayDismiss);document.body.append(awayControls);
const callBackgroundState = callBackground.querySelector("#call-background-state");
function syncBackgroundControl(call) {
    const enabled = Boolean(backgroundTOD(call));
    callBackground.setAttribute("aria-pressed", String(enabled));
    callBackgroundState.textContent = enabled ? "On" : "Off";
    callBackground.disabled = !(call?.mode === "dot" && !call.tinyAuto && !call.localToolPilot && call.connected && callMediaAllowed(call));
}
callBackground.addEventListener("click", event => {
    // Background capture permission requires a genuine user gesture.
    // Script-generated click events must neither grant nor revoke it.
    if (!event.isTrusted) return;
    const call = activeCall;
    // Foreground-only permission change, scoped to this connected call.
    // Never infer consent from navigation, a preference, or a stale control.
    if (call?.mode !== "dot" || call.tinyAuto || call.localToolPilot || !call.connected || !callMediaAllowed(call) ||
        !callViewVisible(call) || document.hidden) return;
    call.background = !call.background;
    syncBackgroundControl(call);
    syncCallBadge();
});
const callMinimize = document.querySelector("#call-minimize");
const callAudio = callControls.querySelector("[data-audio]");
callAudio.setAttribute("aria-label", "Audio output");
const secondaryMenu = document.createElement("div");
secondaryMenu.id = "dot-call-secondary-menu";
secondaryMenu.className = "dot-call-secondary-menu";
secondaryMenu.setAttribute("role", "group");
secondaryMenu.setAttribute("aria-labelledby",callOptionsToggle.id);
secondaryMenu.hidden = true;
const secondary = document.createElement("div");
secondary.className = "dot-call-secondary";
secondary.hidden = true;
const callActionsMenu = document.querySelector("#assistant-menu");
callActionsMenu.querySelector(".theme-options").prepend(secondary);
function setCallOptionsExpanded(expanded) {
    // Keep DOM visibility and the button's accessibility state in lockstep.
    // Outside the owning TOD view the controls are not available.
    const open = Boolean(expanded && callActionsMenu.open && !secondary.hidden &&
        secondaryMenu.isConnected && activeCall?.mode === "dot" && callViewVisible(activeCall));
    callOptionsToggle.setAttribute("aria-expanded",String(open));
    secondaryMenu.hidden = !open;
}
callActionsMenu.addEventListener("toggle", () => {
    if (!callActionsMenu.open) setCallOptionsExpanded(false);
});
secondaryMenu.addEventListener("click", event => {
    const button = event.target.closest("button");
    // The floating surface is needed for consent previews, captions and
    // speaker guidance. Reuse the existing call; never start another one.
    if (activeCall?.docked && button && !button.disabled &&
        [document.querySelector("#call-video"),captionToggle,callAudio].includes(button))
        undockCall(activeCall, false);
}, true);
secondaryMenu.addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button || button.disabled || button === callBackground) return;
    // Close the contextual menu after activation. The actual controls and
    // consent dialogs retain their original event handlers and ownership.
    const focusWasInMenu = secondary.contains(document.activeElement);
    callActionsMenu.open = false;
    setCallOptionsExpanded(false);
    // A menu action opening a dialog/card may already move focus. If it
    // did not, return keyboard users to the persistent More control.
    if (focusWasInMenu && (secondary.contains(document.activeElement) || document.activeElement === document.body)) {
        callActionsMenu.querySelector("summary").focus({preventScroll:true});
    }
});

const normalVoiceToolbar=document.createElement("div");
normalVoiceToolbar.id="normal-voice-toolbar";
normalVoiceToolbar.setAttribute("role","group");
normalVoiceToolbar.setAttribute("aria-label","Voice call controls");
normalVoiceToolbar.hidden=true;
callContent.prepend(normalVoiceToolbar);
function syncCallControls(dotMode) {
    secondary.hidden = !dotMode;
    normalVoiceToolbar.hidden=dotMode || activeCall?.mode!=="voice";
    if (dotMode) {
        if (callOptions.parentElement !== secondary) secondary.append(callOptions);
        if (secondaryMenu.parentElement !== callOptions) callOptions.append(secondaryMenu);
        const video = document.querySelector("#call-video");
        if (liveTranscriptButton.parentElement !== secondaryMenu) {
            secondaryMenu.append(...[video,captionToggle,liveTranscriptButton,callMinimize,callAudio,callBackground,callManual,callDockToggle].filter(Boolean));
        }
        callManual.textContent = "Transcribe current recording";
        callManual.setAttribute("aria-label", "Transcribe current recording");
        callOptionsToggle.setAttribute("aria-controls",secondaryMenu.id);
    } else {
        setCallOptionsExpanded(false);
        if (callOptions.parentElement !== normalVoiceToolbar) normalVoiceToolbar.append(callMinimize,callOptions,liveTranscriptButton);
        if (secondaryMenu.parentElement === callOptions) {
            const video = document.querySelector("#call-video");
            callOptions.append(...[video,captionToggle].filter(Boolean));
            secondaryMenu.remove();
        }
        callOptionsToggle.removeAttribute("aria-controls");
        if (callMinimize.parentElement !== normalVoiceToolbar) normalVoiceToolbar.prepend(callMinimize);
        if (callAudio.parentElement !== callControls) callControls.prepend(callAudio);
        if (callManual.parentElement !== callActions) callActions.prepend(callManual);
        callManual.textContent = "Send recording";
        callManual.removeAttribute("aria-label");
    }
}
secondary.addEventListener("keydown", e => {
    if (e.key === "Escape" && callOptionsToggle.getAttribute("aria-expanded")==="true") {
        e.preventDefault();e.stopPropagation();
        setCallOptionsExpanded(false);
        callOptionsToggle.focus();
    }
});

const interruptButton = document.createElement("button");
interruptButton.type = "button";
interruptButton.id = "call-interrupt";
interruptButton.textContent = "Interrupt";
interruptButton.setAttribute("aria-label", "Interrupt voice response");
interruptButton.hidden = true;
callManual.after(interruptButton);
interruptButton.addEventListener("click", () => {
    const call = activeCall;
    if (!call?.work?.abort) return;
    interruptVoice(call);
    nextCallStep(call);
});

liveTranscriptButton.addEventListener("click", () => {
    if (!activeCall) return;
    if (transcriptOpen && transcriptSession === activeCall.id) {
        transcriptClose.click();
    } else {
        if (mobileCall.matches) minimizeCall();
        void openCallTranscript(activeCall.id);
    }
});

// The handoff copies only an explicitly reviewed saved user utterance into
// the existing ordinary task draft. It grants no voice/task execution right.
const taskHandoffOwner=()=>window.account?.storageKey||window.account?.email||"";
function transcriptScope(session) {
    return {session,revision:transcriptRevision,account:window.account,owner:taskHandoffOwner(),
        context:workspaceSessionContext,generation:assistantGeneration,thread:activeThreadId,
        epoch:threadEpoch,view:workspaceViewEpoch};
}
function sameHandoffOwner(s) {
    return Boolean(s.account&&s.owner&&s.context&&s.account===window.account&&s.owner===taskHandoffOwner()&&
        s.context===workspaceSessionContext&&s.context===window.account?.sessionContext&&
        s.generation===assistantGeneration&&!workspaceSessionBlocked&&!document.hidden);
}
function transcriptScopeCurrent(s) {
    return s.revision===transcriptRevision&&s.account===window.account&&s.owner===taskHandoffOwner()&&
        s.context===workspaceSessionContext&&s.generation===assistantGeneration&&s.thread===activeThreadId&&
        s.epoch===threadEpoch&&s.view===workspaceViewEpoch&&!chatSurface.hidden&&!workspaceSessionBlocked&&
        transcriptOpen&&transcriptSession===s.session;
}
function handoffIdle() {
    return workspaceStatusResolved&&workspaceModelPendingEpoch===null&&!workspaceThreadHistoryBlocked()&&
        !assistantPaused&&!activeCall&&!pendingCallSetup&&!capture&&!handleCallText&&!pendingReply&&
        !activeSendingTurn()&&!pendingTextTurns.size&&!readingFiles&&!composing&&!input.disabled&&!input.readOnly&&
        !window.providerMutationBusy?.()&&!window.delegatedTaskPending?.();
}
function handoffSourceCurrent(s) {
    return s.thread==="dot"&&sameHandoffOwner(s)&&transcriptScopeCurrent(s)&&handoffIdle();
}
function handoffDraftSafe() {
    return !selectedFiles.length&&!activeReplyQuote&&window.activeDraftStored?.()===true&&
        window.generalTaskDraftEmpty?.()===true;
}
function handoffTurn(turn) {
    return turn?.role==="user"&&turn.taskHandoff===true&&!turn.interrupted&&
        Number.isSafeInteger(turn.id)&&turn.id>0&&typeof turn.content==="string"&&
        [...turn.content].length<=180&&Boolean(turn.content.trim())&&!/\p{C}/u.test(turn.content);
}
function handoffTranscriptMatches(data,s) {
    return data?.session===s.session&&data.ended===true&&data.threadId==="dot"&&
        data.generation===s.generation&&Array.isArray(data.messages);
}
function exactHandoffUtterance(data,s,exact) {
    const fresh=handoffTranscriptMatches(data,s)?data.messages.filter(m=>m.id===exact.id):[];
    return fresh.length===1&&handoffTurn(fresh[0])&&fresh[0].content===exact.content;
}
function retireTranscriptHandoffCheck() {
    if(transcriptHandoffCheck){transcriptHandoffCheck.abort();transcriptHandoffCheck=null;}
}
async function handoffGet(path,signal) {
    const controller=new AbortController(),stop=()=>controller.abort();
    signal.addEventListener("abort",stop,{once:true});if(signal.aborted)stop();
    const timer=setTimeout(stop,8000);
    try{
        const response=await workspaceFetch(path,{method:"GET",cache:"no-store",mode:"same-origin",
            credentials:"same-origin",redirect:"error",signal:controller.signal});
        if(!response.ok)throw Error("The current saved call or workspace could not be confirmed.");
        const data=await response.json();
        if(controller.signal.aborted)throw Error("The saved call check stopped or timed out.");
        return data;
    }finally{clearTimeout(timer);signal.removeEventListener("abort",stop);}
}
function closeTaskHandoffReview() {
    const r=taskHandoffReview;
    if(!r)return;
    taskHandoffReview=null;r.controller.abort();r.dialog.close();r.dialog.remove();
}
function taskHandoffDestinationCurrent(t) {
    const s=t.scope;
    return sameHandoffOwner(s)&&activeThreadId==="__draft__"&&threadEpoch===t.epoch&&
        (t.view===null||workspaceViewEpoch===t.view)&&!chatSurface.hidden&&
        currentWorkspaceRoute()[0]==="chat"&&!window.draftProjectId&&
        (!window.draftProject||window.draftProject==="General")&&handoffIdle();
}
function retireTaskHandoffTransfer() {
    if(taskHandoffTransfer&&!taskHandoffDestinationCurrent(taskHandoffTransfer)){
        taskHandoffTransfer.controller.abort();taskHandoffTransfer=null;
    }
}
function taskHandoffEmptyDestination() {
    return input.value===""&&!selectedFiles.length&&!activeReplyQuote&&
        window.generalTaskDraftEmpty?.()===true&&window.delegatedTaskAllowed?.()===true;
}
function reviewTaskHandoff(s,turn,event) {
    if(!event.isTrusted||taskHandoffReview||taskHandoffTransfer||!handoffSourceCurrent(s)||!handoffTurn(turn))return;
    const d=document.createElement("dialog");d.className="delegated-task-dialog";
    d.setAttribute("aria-label","Review saved call task draft");d.id="tod-task-handoff-review";
    const node=(tag,text)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;return el;};
    const exact=Object.freeze({id:turn.id,content:turn.content});
    const heading=node("h2","Review saved call task draft");
    const original=node("p",exact.content);original.className="delegated-task-exact";
    const explanation=node("p","Copy only the edited request into a new ordinary General chat draft. The supported separate task is one exact linear integer equation in x. Review and create it there. Nothing is sent or started here.");
    const label=node("label","Edit the task request");
    const draft=node("input");draft.type="text";draft.maxLength=240;
    draft.value=window.delegatedTaskMatches?.(exact.content)?exact.content:"Create a separate task: "+exact.content;
    label.append(draft);
    const status=node("p");status.setAttribute("role","status");
    const cancel=node("button","Cancel");cancel.type="button";
    const copy=node("button","Copy to ordinary task draft");copy.type="button";copy.className="confirm";
    d.append(heading,node("p","Saved words you selected:"),original,explanation,label,status,cancel,copy);
    document.body.append(d);
    const r={dialog:d,scope:s,exact,controller:new AbortController(),busy:false};
    taskHandoffReview=r;
    d.addEventListener("close",()=>{
        if(taskHandoffReview===r){taskHandoffReview=null;r.controller.abort();}
        draft.value="";original.textContent="";d.remove();
    },{once:true});
    cancel.addEventListener("click",closeTaskHandoffReview);
    d.showModal();
    copy.addEventListener("click",async click=>{
        if(!click.isTrusted||taskHandoffReview!==r||r.busy)return;
        if(!handoffSourceCurrent(s)){closeTaskHandoffReview();return;}
        const edited=draft.value,text=edited.trim();
        if(!text||text.length>240||/\p{C}/u.test(text)||!window.delegatedTaskMatches?.(text)){
            status.textContent="Enter a bounded separate algebra task beginning with Create a separate task: or தனி பணி உருவாக்கு:. Nothing copied.";return;
        }
        if(!handoffDraftSafe()){
            status.textContent="Finish or preserve the current draft, files and quote, and clear the existing ordinary new-chat draft yourself before copying. Nothing was overwritten.";return;
        }
        r.busy=true;copy.disabled=draft.disabled=true;
        status.textContent="Checking the selected saved utterance…";
        try{
            const saved=await handoffGet("/api/calls/"+encodeURIComponent(s.session),r.controller.signal);
            if(taskHandoffReview!==r||!handoffSourceCurrent(s))return;
            if(!exactHandoffUtterance(saved,s,exact)||draft.value!==edited||!handoffDraftSafe()){
                status.textContent="The saved utterance or draft changed. Nothing copied. Review again.";return;
            }
            // The real route preserves the current stored text draft and
            // loads the existing ordinary draft. Never clear its contents.
            // Keep this one explicit operation, not a task or send receipt.
            taskHandoffReview=null;d.close();d.remove();
            const t={scope:s,controller:r.controller,epoch:s.epoch+1,view:null};
            taskHandoffTransfer=t;
            try{
                await switchThread("__draft__");
                if(taskHandoffTransfer!==t||!taskHandoffDestinationCurrent(t))return;
                t.view=workspaceViewEpoch;
                if(!taskHandoffEmptyDestination()){
                    showTurnStatus("The ordinary draft changed. Nothing copied or overwritten.",true);return;
                }
                // A same-owner deletion/lock or generation reset may occur
                // during navigation. The last authenticated read must check
                // the actual saved pair, not merely that a cookie is valid.
                const finalSaved=await handoffGet("/api/calls/"+encodeURIComponent(s.session),t.controller.signal);
                if(taskHandoffTransfer!==t||!taskHandoffDestinationCurrent(t))return;
                if(!exactHandoffUtterance(finalSaved,s,exact)||!taskHandoffEmptyDestination()){
                    showTurnStatus("The saved utterance or ordinary draft changed. Nothing copied or overwritten.",true);return;
                }
                // No await after the last saved-pair/session/draft check.
                // This copies local text, not an atomic server task authorization.
                input.value=text;input.dispatchEvent(new Event("input",{bubbles:true}));
                showTurnStatus(window.activeDraftStored?.()===true
                    ?"Reviewed text copied to this draft. Press Send to review a separate algebra task; nothing has been started."
                    :"Reviewed text copied here only; browser draft storage is unavailable. Nothing has been started.",
                    window.activeDraftStored?.()!==true);
                input.focus();
            }catch{
                if(taskHandoffTransfer===t&&taskHandoffDestinationCurrent(t))
                    showTurnStatus("The workspace could not be confirmed. Nothing copied or sent.",true);
            }finally{
                if(taskHandoffTransfer===t)taskHandoffTransfer=null;
                t.controller.abort();
            }
        }catch{
            if(taskHandoffReview===r&&handoffSourceCurrent(s))status.textContent="The saved utterance could not be confirmed. Nothing copied. Retry manually.";
        }finally{
            if(taskHandoffReview===r){r.busy=false;copy.disabled=draft.disabled=false;}
        }
    });
}

function transcriptLine({role, content, createdAt, sources = [], ...metadata},handoffScope=null) {
    const li = document.createElement("li");
    li.className = role;
    li.textContent = content;
    if (role === "user" && window.isReminder?.(content)) {
        li.append(prefButton("Review reminder", () => window.scheduleDot(content), "dot-review"));
    }
    const utterance={role,content,...metadata};
    if(handoffScope&&typeof handoffScope==="object"&&handoffSourceCurrent(handoffScope)&&handoffTurn(utterance)){
        const b=document.createElement("button");b.type="button";b.className="dot-review";
        b.textContent="Review for separate algebra task";b.dataset.callTaskHandoff="";
        b.addEventListener("click",event=>reviewTaskHandoff(handoffScope,utterance,event));
        li.append(b);
    }
    for (const source of sources) {
        if (!isSafeUrl(source.url)) continue;
        const link = document.createElement("a");
        Object.assign(link, {textContent:source.title, href:source.url, target:"_blank", rel:"noopener noreferrer"});
        li.append(link);
    }
    if (createdAt) {
        const time = document.createElement("time");
        time.dateTime = createdAt;
        time.textContent = new Date(createdAt).toLocaleTimeString([], {hour: "numeric", minute: "2-digit", second: "2-digit"});
        li.append(time);
    }
    return li;
}

function renderLiveTranscript(call) {
    if (!callViewVisible(call) || call.suspended) return;
    const preview = call.tinyInterim || call.preview || call.pendingSpeech?.assistant;
    if (activeCall === call) {
        const enabled = call.captions ?? defaultCallCaptions(call);
        captionToggle.setAttribute("aria-pressed", String(enabled));
        caption.textContent = !enabled ? "" :
            (preview || call.lines.at(-1)?.content || "").slice(-360);
        caption.scrollTop = caption.scrollHeight;
    }
    if (!transcriptOpen || transcriptSession !== call.id) return;
    const list = transcriptMessagesEl;
    const follow = list.scrollHeight - list.scrollTop - list.clientHeight < 56;
    list.replaceChildren(...call.lines.map(transcriptLine));
    downloadTranscript.hidden = !call.lines.length;
    if (!call.lines.length && !preview) {
        const hint = document.createElement("li");
        hint.className = "profile-meta";
        hint.textContent = "Your words and the replies will appear here as you talk.";
        list.append(hint);
    }
    if (preview) {
        list.append(transcriptLine({role:call.tinyInterim ? "user" : "assistant",content:preview}));
    }
    if (follow) list.scrollTop = list.scrollHeight;
}

function recordSpeech(call, role, content, sources = []) {
    call.lines.push({role, content, sources, createdAt: new Date().toISOString()});
    renderLiveTranscript(call);
}

function syncProfileToggle() {
    const modalOpen = Boolean(document.querySelector("#mobile-profile[open]"));
    const open = todViewVisible() && ((profileOpen && !mobileCall.matches && !browserOpen && !transcriptOpen) || modalOpen);
    for (const button of document.querySelectorAll("#profile-open, #profile-identity")) {
        const label = `${open ? "Close" : "Open"} ${assistantName}’s ${button.id === "profile-open" ? "summary" : "profile"}`;
        button.setAttribute("aria-expanded", String(open));
        button.setAttribute("aria-controls", modalOpen || mobileCall.matches ? "mobile-profile" : activeCall ? dockedProfile.id : "call-panel");
        button.setAttribute("aria-label", label);
        button.title = button.id === "profile-open" ? "Summary" : label;
    }
}

function syncMute(call) {
    callMuteLabel.textContent = call.muted ? "Unmute" : "Mute";
    callMute.title = callMuteLabel.textContent;
    callMute.setAttribute("aria-label", callMute.title);
    callMuteIcon.setAttribute("href", call.muted ? "#icon-muted" : "#icon-mic");
    callMute.setAttribute("aria-pressed", String(call.muted));
    barMute.setAttribute("aria-pressed", String(call.muted));
    barMute.setAttribute("aria-label", callMute.title);
    barMute.title = callMute.title;
    barMute.querySelector("use").setAttribute("href", call.muted ? "#icon-muted" : "#icon-mic");
}

// Thread identity alone is insufficient: full-page Plugins/Space/Settings
// can hide the chat without changing activeThreadId.
const todViewVisible = () => activeThreadId === "dot" && !chatSurface.hidden && !workspaceSessionBlocked;
const callViewVisible = call => Boolean(call && !chatSurface.hidden && !workspaceSessionBlocked &&
    activeThreadId === call.threadId);
// Background audio is a foreground-started, per-call permission. The
// full card, transcripts and camera never inherit this broader lifetime.
const backgroundTOD = call => Boolean(call?.mode === "dot" && call.background && call.connected);
window.todBackgroundAudioActive = () => backgroundTOD(activeCall);
const callOwnerCurrent = call => !workspaceSessionBlocked && tinyCallSettingsMatch(call) &&
    (!call.tinyAuto || (!window.sharedDemoSelected?.() && !sharedTODAvailable(call.threadId) && (call.personalVoice || location.hostname==="127.0.0.1"))) &&
    (!call.tinyASR || (call.tinyOwner===window.account && call.tinyContext===workspaceSessionContext)) && call.owner === window.account?.storageKey &&
    call.context === window.account?.sessionContext && call.generation === assistantGeneration &&
    (call.chatRevision || null)===(window.personalProvider?.revision || null) &&
    (call.chatProvider || null)===(window.personalProvider?.provider || null) &&
    (call.sttRevision || null)===(window.personalSpeech?.stt?.revision || null) &&
    (call.ttsRevision || null)===(window.personalSpeech?.tts?.revision || null) &&
    (!(call.personalVoice || call.sharedTOD) || personalVoiceThreadAllowed(call.threadId)) &&
    (!call.localToolPilot || (!window.personalProvider && !window.personalSpeech?.stt && !window.personalSpeech?.tts && !window.sharedDemoSelected?.() && window.publisherVoice?.enabled)) &&
    (!call.sharedTOD || (!window.personalProvider && !window.personalSpeech?.stt && !window.personalSpeech?.tts &&
        (!call.sharedModeSelected || window.sharedDemoSelected?.())));
const callMediaAllowed = call => Boolean(call && activeCall === call && callOwnerCurrent(call) && !call.suspended &&
    (!call.localToolPilot || performance.now()<call.localToolPilot.deadline) &&
    (backgroundTOD(call) || (callViewVisible(call) && !document.hidden)));
function syncCallTitle() {
    // The page title belongs to the visible workspace, not the call lifecycle.
    // The shared title renderer keeps the background-call indicator intact.
    window.syncWorkspaceTitle?.();
}
// Public call indicators expose only a fixed lifecycle state, not captions,
// provider error payloads or recognized text from the originating thread.
function todCallStatus(call) {
    if (call?.suspended) return {id:"paused", label:"audio paused"};
    if (call?.muted) return {id:"muted", label:"muted"};
    if (call?.phase==="Microphone unavailable") return {id:"unavailable", label:"microphone unavailable"};
    if (["Connecting","Reconnecting"].includes(call?.phase)) return {id:"connecting", label:"connecting microphone"};
    return {id:"active", label:"active"};
}
function syncCallBadge() {
    const indicator = document.querySelector("#sidebar-call-dot");
    const inCall = Boolean(activeCall?.mode === "dot" && activeCall.connected && callOwnerCurrent(activeCall));
    const state = inCall ? todCallStatus(activeCall) : null;
    indicator.hidden = !inCall;
    if(activeCall || workspaceSessionBlocked || endedAwayNotice?.account!==window.account ||
        endedAwayNotice?.context!==workspaceSessionContext)endedAwayNotice=null;
    const ended=Boolean(endedAwayNotice);
    awayControls.hidden=!ended && (!inCall || callViewVisible(activeCall));
    awayControls.setAttribute("aria-label",ended?"Ended TOD call":"Ongoing TOD call");
    awayDismiss.hidden=!ended;
    awayMute.hidden=awayEnd.hidden=ended;
    awayReturn.hidden=state?.id!=="unavailable";
    if(ended)awayStatus.textContent=endedAwayNotice.label;
    else if(!awayControls.hidden){
        const text="TOD call · "+state.label;
        if(awayStatus.textContent!==text)awayStatus.textContent=text;
        awayMute.disabled=Boolean(activeCall.suspended || activeCall.muted);
    }
    const launcher = document.querySelector("#dot-mode-btn");
    launcher.toggleAttribute("data-active-call", inCall);
    if (inCall) {
        launcher.dataset.callState=state.id;
        const guidance=state.id==="unavailable"?"Microphone unavailable. Open TOD to retry or end.":state.id==="paused"?"Call audio paused. Open TOD to resume or end.":state.id==="connecting"?"Connecting microphone. Open TOD to mute or end.":state.id==="muted"?"Call muted. Open TOD to change or end.":"Call in progress. Open TOD to mute or end.";
        launcher.setAttribute("aria-label", assistantName + (state.id==="active" ? ", call in progress" : ", call "+state.label));
        launcher.title = guidance;
        indicator.title = guidance;
    } else {
        delete launcher.dataset.callState;
        launcher.removeAttribute("aria-label");
        launcher.removeAttribute("title");
        indicator.title = "Open TOD to mute or end the call";
    }
    window.syncTodTabCallIndicator?.();
    syncCallTitle();
}
function floatingPlacement() {
    return {left:callPanel.style.left, top:callPanel.style.top};
}
function restoreFloatingPlacement(call) {
    const saved = call.floatPlacement || {};
    for (const key of ["left","top"]) {
        if (saved[key]) callPanel.style[key] = saved[key];
        else callPanel.style.removeProperty(key);
    }
    call.floatPlacement = null;
}
function canDockCall(call) {
    return Boolean(call && call.mode === "dot" && call.connected && callViewVisible(call) &&
        desktopDock.matches && !call.minimized && !browserOpen && !transcriptOpen &&
        !call.phaseDetail && !["Microphone unavailable","Recording limit reached","Call interrupted"].includes(call.phase) &&
        !(call.captions ?? defaultCallCaptions(call)) &&
        !callPanel.querySelector(".call-preview:not([hidden])"));
}
function syncDockToggle(call) {
    callDockToggle.hidden = !desktopDock.matches || call?.mode !== "dot";
    const label = call?.docked ? "Float call controls" : "Dock to TOD avatar";
    callDockToggle.setAttribute("aria-label", label);
    callDockToggle.title = label;
    callDockToggle.disabled = !(call?.docked || canDockCall(call));
}
function dockCall(call, placement) {
    if (!canDockCall(call) || call !== activeCall || document.hidden) return;
    call.floatPlacement = placement;
    call.docked = true;
    syncCallSurface();
    callMute.focus({preventScroll:true});
}
function undockCall(call, focus = false) {
    if (!call?.docked) return;
    call.docked = false;
    restoreFloatingPlacement(call);
    syncCallSurface();
    clampMovedCard();
    if (focus && !callPanel.hidden) document.querySelector("#call-title").focus({preventScroll:true});
}
function syncCallSurface() {
    if(taskHandoffReview&&!handoffSourceCurrent(taskHandoffReview.scope))closeTaskHandoffReview();
    for(const button of transcriptMessagesEl.querySelectorAll("[data-call-task-handoff]"))
        button.hidden=Boolean(activeCall||capture||handleCallText||workspaceSessionBlocked);
    window.syncSharedTODEntry?.();
    const inTOD = todViewVisible();
    const visibleCall = callViewVisible(activeCall) ? activeCall : null;
    const showBrowser = inTOD && browserOpen;
    const showTranscript = !chatSurface.hidden && !workspaceSessionBlocked && transcriptOpen &&
        (transcriptSession !== activeCall?.id || Boolean(visibleCall));
    const minimized = Boolean(visibleCall?.minimized);
    if (joinedDrag && (joinedDrag.call !== visibleCall || minimized || mobileCall.matches)) joinedDrag.cancel();
    const expanded = Boolean(visibleCall && mobileCall.matches && !minimized);
    const dotMode = visibleCall?.mode === "dot";
    if (visibleCall?.docked && !canDockCall(visibleCall)) {
        visibleCall.docked = false;
        restoreFloatingPlacement(visibleCall);
    }
    const docked = Boolean(visibleCall?.docked);
    centerCallDock.hidden = !docked;
    document.body.classList.toggle("tod-avatar-call-docked", docked);
    document.body.classList.toggle("dot-call-active", dotMode);
    document.body.classList.toggle("call-active", Boolean(visibleCall));
    document.body.classList.toggle("call-minimized", minimized);
    const fullProfile = profileOpen && inTOD && !mobileCall.matches && !showBrowser && !showTranscript && !visibleCall;
    const activeDock = profileOpen && inTOD && !mobileCall.matches && !showBrowser && !showTranscript && Boolean(visibleCall);
    document.body.classList.toggle("desktop-profile-open", fullProfile);
    document.body.classList.toggle("active-call-profile-open", activeDock);
    dockedProfile.hidden = !activeDock;
    // Summary changes the joined card's home, not the call session. Reparent
    // the same controls so their listeners, mute state and End action survive.
    const dockBody = dockedProfile.querySelector(".call-docked-profile-body");
    if (docked && activeDock) {
        if (centerCallDock.parentElement !== dockBody) {
            const identity = dockBody.querySelector(".summary-dock-identity");
            if (identity) identity.after(centerCallDock);
            else dockBody.prepend(centerCallDock);
        }
    } else if (centerCallDock.parentElement !== centerIdentityWrap.parentElement) {
        centerIdentityWrap.after(centerCallDock);
    }
    document.body.classList.toggle("with-side-panel", fullProfile || activeDock || showBrowser || showTranscript || Boolean(visibleCall && !docked && inTOD && !mobileCall.matches));
    document.body.classList.toggle("browser-open", showBrowser);
    document.body.classList.toggle("transcript-open", showTranscript);
    if (!showBrowser && !showTranscript) {
        document.body.classList.remove("rail-expanded");
    }
    callPanel.hidden = docked || !(expanded || (!mobileCall.matches && ((visibleCall && !minimized) || fullProfile)));
    const voiceMode = visibleCall?.mode === "voice";
    callOpen.setAttribute("aria-pressed", String(Boolean(visibleCall?.mode === "dot" && visibleCall.connected)));
    syncCallControls(dotMode);
    if (docked && callControls.parentElement !== centerCallDock) centerCallDock.append(callControls);
    else if (!docked && callControls.parentElement !== callContent)
        callContent.insertBefore(callControls, document.querySelector("#voice-open-chat"));
    syncDockToggle(visibleCall);
    syncBackgroundControl(visibleCall);
    if (!visibleCall) { callManual.hidden = true; callRetry.hidden = true; }
    if (dotMode) {
        if (interruptButton.parentElement !== secondaryMenu) secondaryMenu.append(interruptButton);
    } else if (interruptButton.parentElement !== callManual.parentElement) callManual.after(interruptButton);
    // A minimized card cannot preview a source. Do not allow a new share from
    // the separate header menu until the user restores the visible call card.
    const videoControl = document.querySelector("#call-video");
    if (videoControl) {videoControl.disabled = minimized || Boolean(visibleCall?.sharedTOD || visibleCall?.personalVoice || visibleCall?.localToolPilot);
        videoControl.hidden=Boolean(voiceMode&&visibleCall?.sharedTOD);}
    captionToggle.disabled = minimized || Boolean(visibleCall?.localToolPilot);
    callMinimize.disabled = minimized;
    callOptions.hidden=!visibleCall;callOptionsToggle.hidden=voiceMode;
    if(!visibleCall||minimized)setCallOptionsExpanded(false);
    callPanel.dataset.mode = activeCall?.mode || "dot";
    callPanel.classList.toggle("shared-normal-call",Boolean(voiceMode && visibleCall?.sharedTOD));
    callBar.dataset.mode = activeCall?.mode || "dot";
    for (const node of document.querySelectorAll(".standard-voice-name,.voice-orb")) node.hidden = !voiceMode;
    for (const node of document.querySelectorAll(".dot-call-name")) node.hidden = voiceMode;
    document.querySelector("#call-end-icon").setAttribute("href", voiceMode ? "#icon-close" : "#icon-end");
    const callEnd = document.querySelector("#call-end");
    callEnd.setAttribute("aria-label", voiceMode ? "Exit Voice" : "End call");
    callEnd.title = voiceMode ? "Exit Voice" : "End call";
    callEnd.querySelector(".end-btn-text").textContent = voiceMode ? "Exit Voice" : "End Call";
    document.querySelector("#voice-open-chat").hidden = !(voiceMode && expanded);
    const details = document.querySelector("#profile-details");
    if (!details.closest("dialog[open]")) {
        const target = activeDock ? dockedProfile.querySelector(".call-docked-profile-body") : callPanel.querySelector(".call-panel-content");
        if (details.parentElement !== target) target.append(details);
    }
    details.hidden = !fullProfile && !activeDock && !details.closest("dialog[open]");
    document.querySelector("#browser-pane").hidden = !showBrowser;
    if (transcriptPane) {
        transcriptPane.hidden = !showTranscript;
    }
    document.querySelector("#side-rail").hidden = callPanel.hidden && !activeDock && !showBrowser && !showTranscript;
    document.querySelector("#browser-entry").setAttribute("aria-expanded", String(showBrowser));
    window.syncBrowserModal?.(showBrowser);
    syncProfileToggle();
    document.querySelector("#call-timer").hidden = !visibleCall;
    const title = document.querySelector("#call-title");
    title.tabIndex = visibleCall && !mobileCall.matches ? 0 : -1;
    title.title = visibleCall && !mobileCall.matches ? "Drag toward the TOD avatar to dock. Arrow keys move the card; Home resets its position." : "";
    syncCallBadge();
    const avatarBtn = document.querySelector("#profile-avatar");
    if (avatarBtn) {
        avatarBtn.disabled = Boolean(activeCall);
        if (!activeCall) {
            avatarBtn.classList.remove("is-listening", "is-thinking", "is-speaking");
        }
    }
    const lastActive = document.querySelector("#profile-last-active");
    lastActive.hidden = Boolean(activeCall) || !lastActive.textContent;
    callBar.hidden = !(visibleCall && minimized);
    chatSurface.inert = expanded && voiceMode;
    liveTranscriptButton.hidden = !visibleCall;
    liveTranscriptButton.setAttribute("aria-expanded", String(Boolean(visibleCall && showTranscript && transcriptSession === visibleCall.id)));
}

const downloadTranscript = document.querySelector("#transcript-download");
downloadTranscript.addEventListener("click", () => {
    const lines = [...transcriptMessagesEl.querySelectorAll("li.user,li.assistant")];
    const text = lines.map(line => {
        const speaker = line.classList.contains("user") ? "You" : assistantName;
        const time = line.querySelector("time")?.dateTime;
        const sources = Array.from(line.querySelectorAll("a"), link => link.textContent + " — " + link.href);
        return [[speaker, time].filter(Boolean).join(" · "), line.firstChild.textContent, ...sources].join("\n");
    }).join("\n\n");
    if (!text) return;
    const link = document.createElement("a");
    const url = URL.createObjectURL(new Blob([text], {type:"text/plain;charset=utf-8"}));
    link.href = url;
    link.download = "oxygen-call-" + transcriptSession + ".txt";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
});

async function openCallTranscript(session) {
    if (chatSurface.hidden || workspaceSessionBlocked ||
        (activeCall?.id === session && !callViewVisible(activeCall))) return;
    closeTaskHandoffReview();retireTranscriptHandoffCheck();
    ++transcriptRevision;
    const scope=transcriptScope(session);
    const stillVisible=()=>transcriptScopeCurrent(scope);
    downloadTranscript.hidden = true;
    browserOpen = false;
    profileOpen = false;
    transcriptOpen = true;
    transcriptSession = session;
    syncCallSurface();
    if (activeCall?.id === session) {
        renderLiveTranscript(activeCall);
        return;
    }
    if (transcriptMessagesEl) {
        transcriptMessagesEl.replaceChildren();
        const loading = document.createElement("li");
        loading.className = "profile-meta";
        loading.textContent = "Loading call transcript…";
        transcriptMessagesEl.append(loading);
    }
    try {
        const data = await request(`/api/calls/${encodeURIComponent(session)}`,{cache:"no-store"});
        if (!transcriptMessagesEl || !stillVisible()) {
            return;
        }
        const turns = data.messages || [];
        if (!turns.length) {
            const empty = document.createElement("li");
            empty.className = "profile-meta";
            empty.textContent = data.recap || "No completed voice turns were saved for this call.";
            transcriptMessagesEl.replaceChildren(empty);
            return;
        }
        let handoff=null;
        if(handoffTranscriptMatches(data,scope)&&handoffSourceCurrent(scope)&&turns.some(handoffTurn)){
            // The saved response could have completed before a different
            // cookie replaced this document's session. Check once before
            // showing the new eligible handoff controls; no idle polling.
            const check=new AbortController();transcriptHandoffCheck=check;
            try{
                const current=await handoffGet("/api/session",check.signal);
                if(!stillVisible())return;
                if(transcriptHandoffCheck===check&&current?.ok===true&&handoffSourceCurrent(scope))handoff=scope;
            }catch{if(!stillVisible())return;}
            finally{if(transcriptHandoffCheck===check)transcriptHandoffCheck=null;check.abort();}
        }
        if(!stillVisible())return;
        transcriptMessagesEl.replaceChildren(...turns.map(turn=>transcriptLine(turn,handoff)));
        downloadTranscript.hidden = false;
    } catch (error) {
        if (transcriptMessagesEl && stillVisible()) {
            const err = document.createElement("li");
            err.className = "turn-status error";
            err.textContent = error.message || "Could not load call transcript.";
            transcriptMessagesEl.replaceChildren(err);
        }
    }
}

transcriptClose?.addEventListener("click", () => {
    closeTaskHandoffReview();retireTranscriptHandoffCheck();++transcriptRevision;
    transcriptOpen = false;
    transcriptSession = null;
    syncCallSurface();
});

transcriptExpand?.addEventListener("click", () => {
    document.body.classList.toggle("rail-expanded");
});

function updateCallTime(call) {
    const seconds = Math.floor((performance.now() - call.startedAt) / 1000);
    const elapsed = formatCallDuration(seconds).padStart(call.mode === "dot" ? 5 : 4,"0");
    for (const timer of callTimers) {
        timer.textContent = elapsed;
        timer.dateTime = `PT${seconds}S`;
    }
}

function minimizeCall() {
    window.cancelSharedVoiceScope?.("tod");
    if (!activeCall) return;
    window.stopCallVideo?.();
    activeCall.minimized = true;
    callActionsMenu.open = false;
    syncCallSurface();
    callRestore.focus();
}

function showCall(call, phase, detail = "") {
    if (!callMediaAllowed(call)) return;
    call.phase = phase;
    call.phaseDetail = detail;
    if (call.mode === "dot" && phase === "Listening" && !call.connected) {
        // Only the initiating visible call can accept the first mic grant.
        // This call's Start control discloses continuing audio, never infer a
        // grant from navigation, a previous call, or an account preference.
        call.connected = true;
        call.background = call.continueAfterConnect === true;
    }
    syncBackgroundControl(call);
    syncVoiceMonitor(call);
    if (call.mode === "dot") syncCallBadge();
    if (!callViewVisible(call)) return; // A background callback never paints another view.
    callPanel.style.setProperty("--level", "0");
    renderLiveTranscript(call);
    callPanel.dataset.phase = phase;
    callStatus.textContent = call.mode==="dot" && phase==="Listening" ? "Mic on" : phase;
    callPanel.classList.toggle("call-needs-attention", Boolean(detail) || ["Microphone unavailable", "Recording limit reached", "Call interrupted"].includes(phase));
    callDetail.textContent = detail || "";
    // Keep interruption functional, but the TOD call uses a quiet secondary
    // icon instead of repeatedly inserting an extra text row.
    interruptButton.hidden = !call.work?.abort;
    if (call.mode === "dot") {
        callOpen.setAttribute("aria-pressed", String(Boolean(call.connected)));
    }
    const ring = document.querySelector("#profile-avatar");
    if (ring) {
        ring.classList.toggle("is-listening", phase === "Listening");
        ring.classList.toggle("is-thinking", phase === "Thinking" || phase === "Transcribing" || phase === "Searching" || phase === "Search requested");
        ring.classList.toggle("is-speaking", phase === "Speaking");
    }
    syncMute(call);
    const listening = phase === "Listening";
    callManual.hidden = !(call.recording?.frames && (phase === "Recording limit reached" ||
        (listening && call.recording.frames >= MANUAL_FALLBACK && !call.recording.heardSpeech)));
    callRetry.hidden = phase !== "Microphone unavailable";
    if (call.docked && !canDockCall(call)) undockCall(call);
    syncDockToggle(call);
    syncThinking();
}

function interruptVoice(call) {
    if(call.localToolPilot){endCall(false);showTurnStatus("Private calculator call interrupted. No automatic restart.");return;}
    if(call.tinyASR && call.tinyTurn===call.work?.tinyRecording)closeTinyCallTurn(call);
    if(call.sharedTOD){
        if(call.mode==="dot"){endCall(false);showTurnStatus("Shared call stopped.");return;}
        const work=call.work;
        if(work?.rid)sharedTODControl("cancel",call.sharedTOD,work.rid);
        work?.abort?.abort();call.work=null;stopVoiceMonitor(call);stopReading();call.player?.pause();
        call.notice="Response interrupted.";
        return;
    }
    call.work.abort.abort();
    call.work = null;
    call.preview = "";
    if (call.pendingSpeech?.assistant) recordSpeech(call, "assistant", call.pendingSpeech.assistant);
    call.pendingSpeech = null;
    stopReading();
    stopVoiceMonitor(call);
}

function stopVoiceMonitor(call) {
    const monitor = call.monitor;
    call.monitor = null;
    if (monitor) { if(monitor.tinyRec)closeTinyCallTurn(call,monitor.tinyRec);releaseMic(monitor); }
}

// Optional local interruption detection. Keep half a second of speech so that
// transferring the live microphone to the next turn preserves the first word.
// A multi-sentence operation that starts on Mithi must never silently turn
// subsequent chunks into server TTS after a mutable preference changes.
const mithiReadPlans=new WeakMap();
function planMithiRead(signal,explicitApiVoice){
    let plan=mithiReadPlans.get(signal);
    if(!plan&&!explicitApiVoice&&window.mithiTTS?.selected(voicePreference())){
        plan={voice:voicePreference(),language:window.prefs?.speechLanguage||""};
        mithiReadPlans.set(signal,plan);
    }
    if(!plan)return null;
    return {...plan,changed:explicitApiVoice||voicePreference()!==plan.voice||(window.prefs?.speechLanguage||"")!==plan.language};
}
function selectedDeviceMithi(){
    return Boolean(!window.personalProvider?.unifiedSpeech && !window.personalProvider?.speech && !window.personalSpeech?.tts && window.mithiTTS?.selected(voicePreference()));
}
function syncVoiceMonitor(call) {
    if (!callMediaAllowed(call) || call.captureFault || call.sharedTOD || call.localToolPilot || call.tinyAuto || call.mithiStart || selectedDeviceMithi() || window.mithiTTS?.busy() || (call.tinyASR && !call.tinyRemember) || !window.prefs?.handsFree || call.muted || call.phase !== "Speaking" || !call.work?.abort) {
        stopVoiceMonitor(call);
        return;
    }
    if (call.monitor || call.device) return;
    const monitor = call.monitor = {};
    const current = () => callMediaAllowed(call) && (call.monitor === monitor || call.device === monitor);
    const recording = newCallRecording();
    const open=()=>openMicrophone(monitor, current, samples => {
        if (call.device === monitor) return callSamples(call, recording, samples);
        let energy = 0;
        for (const sample of samples) energy += sample * sample;
        recording.chunks.push(samples);
        recording.frames += samples.length;
        while (recording.frames > MIC_SAMPLE_RATE / 2 && recording.chunks.length > 1) {
            recording.frames -= recording.chunks.shift().length;
        }
        const loud = energy > .02 ** 2 * samples.length;
        recording.voiced = Math.max(0, recording.voiced + (loud ? 1 : -.5) * samples.length);
        if (recording.voiced < VOICE_ONSET || !call.work?.abort) return;
        call.monitor = null;
        call.device = monitor;
        recording.heardSpeech = true;
        recording.lastVoice = recording.frames;
        call.recording = recording;
        interruptVoice(call);
        if(call.tinyASR && !feedTinyCallAudio(call,recording,[]))return;
        showCall(call,"Listening");
    }, (error) => {
        if (!current()) return;
        callCaptureFailed(call, micCaptureMessage(error) || "Check your microphone and retry.");
    }, {verifyGrant:call.tinyASR?()=>confirmTinyCallAccount(call,recording):null});
    if(call.tinyASR)monitor.tinyRec=recording;
    (call.tinyASR ? prepareTinyCallTurn(call,recording).then(()=>current() && open()) : open()).catch(error => {
        if(current()) {
            const message=micCaptureMessage(error);
            if(message)callCaptureFailed(call,message);
            else if(call.tinyASR)stopTinyCallFailure(call,recording);
            else callCaptureFailed(call,"Could not start the microphone. Check your input device, then retry.");
        }
    });
}
window.addEventListener("prefchange", () => {
    if(window.tinyAsrAutoSelected?.()&&pendingCallSetup&&!pendingCallSetup.tinyAuto)clearCallSetup(pendingCallSetup);
    if (activeCall) {
        if(!tinyCallSettingsMatch(activeCall)||activeCall.tinyASR && !callOwnerCurrent(activeCall)){
            const visible=callViewVisible(activeCall);endCall(false,false);
            if(visible)showTurnStatus("Speech settings changed. Call ended; no automatic speech provider switch.",true);
            return;
        }
        if(activeCall.mithiStart && (!selectedDeviceMithi()||voicePreference()!==activeCall.mithiStart.voice||(window.prefs?.speechLanguage||"")!==activeCall.mithiStart.language)){
            endCall(false,false);showTurnStatus("Device voice changed. Start a new call to use it.");return;
        }
        if(activeCall.tinyASR && window.prefs?.liveTranscript===false)activeCall.tinyInterim="";
        syncVoiceMonitor(activeCall);
        renderLiveTranscript(activeCall);
    }
});

function stopCallMic(call) {
    const device = call.device;
    call.device = null;
    if (device) {
        releaseMic(device);
    }
}

function nextCallStep(call) {
    if (!callMediaAllowed(call) || call.work || assistantPaused) {
        return;
    }
    if (call.queuedText !== null && callViewVisible(call)) {
        const message = call.queuedText;
        call.queuedText = null;
        sendCallText(call, message);
    } else if (call.muted) {
        showCall(call, "Muted", call.notice);
    } else if (call.captureFault) {
        showCall(call,"Microphone unavailable",call.captureFault);
    } else if (call.recording?.full) {
        completeCallRecording(call, false);
    } else if (!call.device) {
        listenToCall(call);
    }
}

async function listenToCall(call) {
    if (call.captureFault) return;
    // A cancelled partial, typed interruption or unapproved TOD view change must
    // not silently re-download the model either. A new explicit tap re-arms it.
    if(call.tinyASR && !call.tinyRemember){
        if(call.tinyLoadPermit===false){
            call.muted=true;call.notice=tinyLoadNotice;syncCallBadge();showCall(call,"Muted",call.notice);return;
        }
        call.tinyLoadPermit=false;
    }
    const device = {};
    call.device = device;
    const current = () => callMediaAllowed(call) && call.device === device;
    const recording = call.recording ??= newCallRecording();
    // Starting a mic is not a permission failure. In TOD, keep the compact
    // status visually quiet while the native device grant or reconnect runs.
    // Only a real device/permission failure should show an actionable message.
    const phase = call.retries ? "Reconnecting" : "Connecting";
    showCall(call, phase, call.tinyAuto ? "Preparing installed private speech. Microphone is off; end the call to cancel." : call.mode === "dot" ? "" : "Waiting for microphone access. You can end the call to cancel.");
    try {
        if(call.tinyASR){
            try{await prepareTinyCallTurn(call,recording);}catch{if(current())stopTinyCallFailure(call,recording);return;}
            if(!current())return;
        }
        await openMicrophone(device, current, (samples) => callSamples(call, recording, samples),
            error => {
                if (!current()) return;
                callCaptureFailed(call, micCaptureMessage(error) || "Microphone disconnected. Check your input device, then retry.");
            }, {verifyGrant:call.tinyASR?()=>confirmTinyCallAccount(call,recording):null});
        if (current()) {
            call.retries = 0;
            showCall(call, "Listening", call.notice || "");
            call.notice = "";
        }
    } catch (error) {
        if (current()) {
            if(call.tinyASR && error.message==="Microphone account could not be confirmed after permission."){
                stopTinyCallFailure(call,recording);return;
            }
            if(call.mode==="dot" && call.connected && error.name==="NotAllowedError"){
                const visible=callViewVisible(call);endCall(false);
                if(visible)showTurnStatus("TOD call ended: microphone access is no longer available.",true);
                return;
            }
            callCaptureFailed(call, micCaptureMessage(error) || (error.name === "NotAllowedError"
                ? "Allow microphone access in your browser settings, then retry."
                : error.name === "NotFoundError" || error.name === "DevicesNotFoundError"
                    ? "No microphone found. Connect an input device, then retry."
                    : "Check your input device, then retry."));
        }
    }
}

// One decoder per turn, readied before the device opens. Preview is ephemeral: never
// a chat request/action/history item, and only painted back to the exact originating view.
function closeTinyCallTurn(call,turn=call.tinyTurn){
    if(!turn || call.tinyTurn!==turn)return;
    call.tinyTurn=null;call.tinyInterim="";clearTimeout(turn.tinyCheckTimer);
    turn.tinyAbort?.abort();turn.tinySession?.cancel();turn.tinySession=null;
    clearAutoCallPCM(turn);
    turn.chunks=[];turn.tinyPreview="";
    if(activeCall===call && callViewVisible(call))renderLiveTranscript(call);
}
function stopTinyCallFailure(call,turn){
    if(call!==activeCall || call.tinyTurn!==turn)return;
    const visible=callViewVisible(call);
    endCall(false,false);
    if(visible)showTurnStatus(tinyFailureText,true);
    else if(call.mode==="dot"){endedAwayNotice={account:window.account,context:workspaceSessionContext,label:"TOD call ended: on-device transcription unavailable."};syncCallBadge();}
}
async function confirmTinyCallAccount(call,turn){
    const valid=()=>call.tinyTurn===turn && callMediaAllowed(call) && !call.muted && !assistantPaused && !turn.tinyAbort.signal.aborted;
    if(!valid())return false;
    if(!window.account)return !workspaceSessionContext; // local single-user mode, no account
    if(!workspaceSessionContext||window.account.sessionContext!==workspaceSessionContext)return false;
    try{
        if(call.localToolPilot){
            const d=await privateCalculatorRequest("scope",{session:call.id,generation:call.generation,nonce:call.localToolPilot.nonce,turn:null},turn.tinyAbort.signal);
            return d?.ok===true&&d.session===call.id&&d.generation===call.generation&&d.turn===null&&valid();
        }
        const d=await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store"},5000,turn.tinyAbort.signal,"Call account unavailable.");
        return d?.ok===true && valid();
    }catch{return false;}
}
async function prepareTinyCallTurn(call,turn){
    if(call.tinyTurn===turn && (turn.tinySession||turn.autoLid))return;
    closeTinyCallTurn(call);
    turn.tinyAbort=new AbortController();call.tinyTurn=turn;
    const current=()=>call.tinyTurn===turn && callMediaAllowed(call) && !assistantPaused && !call.muted && !turn.tinyAbort.signal.aborted;
    if(!await confirmTinyCallAccount(call,turn))throw Error("Call account unavailable.");
    const savePreview=text=>{
        if(call.localToolPilot || !current() || call.recording!==turn || !callViewVisible(call) || document.hidden || window.prefs?.liveTranscript===false)return;
        if(!(call.captions ?? defaultCallCaptions(call)) && !(transcriptOpen && transcriptSession===call.id))return;
        turn.tinyPreview=String(text).slice(-1500);
        if(turn.tinyCheckTimer||turn.tinyChecking)return;
        turn.tinyCheckTimer=setTimeout(async()=>{
            turn.tinyCheckTimer=null;turn.tinyChecking=true;
            try{
                if(!await confirmTinyCallAccount(call,turn)){if(current())stopTinyCallFailure(call,turn);return;}
                if(current() && call.recording===turn && callViewVisible(call)&&!document.hidden && window.prefs?.liveTranscript!==false){
                    call.tinyInterim=turn.tinyPreview;renderLiveTranscript(call);
                }
            }finally{turn.tinyChecking=false;}
        },450);
    };
    if(call.tinyAuto){
        turn.autoPreview=savePreview;
        await prepareAutoCallLanguage(call,turn,current);
        if(!current()||!await confirmTinyCallAccount(call,turn)||!current())throw Error("Call account changed during language setup.");
        return;
    }
    if(call.localToolPilot && (!window.publisherVoice?.enabled || !await window.publisherVoice.have("asr",call.tinyLang) || !current()))throw Error("Install the private language pack explicitly, then start again.");
    const session=await window.openTinyAsrSession({lang:call.tinyLang,rememberModel:call.tinyRemember,
        mode:"stream",isCurrent:current,abortSignal:turn.tinyAbort.signal,onPreview:savePreview,
        onError:()=>{if(current())stopTinyCallFailure(call,turn);}});
    // Loading weights may have taken up to a minute. An unchanged page object
    // is not evidence that the browser still has its original signed-in cookie.
    // Both ordinary acquisition and barge-in share this check before getUserMedia.
    if(!current() || !await confirmTinyCallAccount(call,turn) || !current()){
        session.cancel();throw Error("Call account changed during on-device setup.");
    }
    turn.tinySession=session;
}
function feedTinyCallAudio(call,turn,chunk){
    if(!turn.heardSpeech)return true;
    // Retain only 0.5s of pre-onset audio. Once voice is detected no PCM is
    // kept by the call; backpressure is bounded inside the worker client.
    const slices=turn.tinyStarted ? (chunk.length?[chunk]:[]) : turn.chunks;
    turn.tinyStarted=true;turn.chunks=[];
    if(call.tinyAuto)return feedAutoCallLanguage(call,turn,slices);
    for(const a of slices)if(a.length && !turn.tinySession?.push(a)){stopTinyCallFailure(call,turn);return false;}
    return true;
}
function callMicFailed(call, message) {
    closeTinyCallTurn(call);
    stopCallMic(call);
    call.recording = null;
    showCall(call, "Microphone unavailable", message);
}
// A device/graph failure is not permission to acquire a new stream. Keep a
// background TOD session with its existing sanitized unavailable badge; the
// owning view exposes an explicit Retry. During an already authorized reply,
// finish without monitoring; nextCallStep retains the device fault.
function callCaptureFailed(call,message) {
    if (!callMediaAllowed(call)) return;
    call.captureFault=message;
    clearTimeout(call.retryTimer);
    stopVoiceMonitor(call);
    closeTinyCallTurn(call);
    stopCallMic(call);
    call.recording=null;
    if (call.work) {
        call.notice=message;
        if(callViewVisible(call))callDetail.textContent=message;
        return;
    }
    callMicFailed(call,message);
}

function callSamples(call, recording, samples) {
    if (!callMediaAllowed(call) || call.recording !== recording || !call.device || !samples.length) {
        return;
    }
    const limit = (call.sharedTOD ? 20 : call.tinyASR ? Math.min(60,micConfig?.maxSeconds||60) : micConfig.maxSeconds) * MIC_SAMPLE_RATE;
    const chunk = samples.subarray(0, limit - recording.frames);
    if (!chunk.length) return;
    if(!call.tinyASR || !recording.tinyStarted)recording.chunks.push(chunk);
    recording.frames += chunk.length;
    let energy = 0;
    for (const sample of chunk) {
        energy += sample * sample;
    }
    const rms = Math.sqrt(energy / chunk.length);
    const loud = rms >= Math.max(0.008, recording.noise * 3);
    if (loud) {
        recording.voiced += chunk.length;
        recording.lastVoice = recording.frames;
        recording.heardSpeech ||= recording.voiced >= VOICE_ONSET;
    } else {
        recording.voiced = Math.max(0, recording.voiced - chunk.length / 2);
        recording.noise += 0.02 * (rms - recording.noise);
    }
    if(call.tinyASR){
        if(!recording.heardSpeech){
            recording.tinyLeadFrames=(recording.tinyLeadFrames||0)+chunk.length;
            while(recording.chunks.length>1 && recording.tinyLeadFrames-recording.chunks[0].length>=MIC_SAMPLE_RATE/2){
                recording.tinyLeadFrames-=recording.chunks.shift().length;
            }
            // A long silence isn't permission to keep accumulating work. Input meter
            // may remain idle like the normal call; the retained pre-roll stays bounded.
            if(recording.frames>=limit){recording.frames=recording.tinyLeadFrames;recording.lastVoice=0;}
        }else if(!feedTinyCallAudio(call,recording,chunk))return;
    }
    if (!call.tinyASR && !recording.heardSpeech && (recording.frames > 20 * MIC_SAMPLE_RATE || recording.frames >= limit)) {
        // Never automatically transcribe an idle recording at the capture
        // boundary. Keep a short pre-roll and continue listening; no model
        // turn, transcript or summary should be invented from mere silence.
        trimSilentCallPreroll(recording, Math.max(1, Math.min(2 * MIC_SAMPLE_RATE, Math.floor(limit / 2))));
    } else if (recording.frames >= limit) {
        recording.full = true;
        stopCallMic(call);
        nextCallStep(call);
        return;
    }
    if (callViewVisible(call) && recording.frames % 512 < chunk.length) {
        callPanel.style.setProperty("--level", Math.min(1, rms * 10).toFixed(2));
    }
    if (recording.heardSpeech && recording.frames - recording.lastVoice >= pauseFrames()) {
        completeCallRecording(call, true);
    } else if (call.phase === "Listening" && callViewVisible(call)) {
        callManual.hidden = recording.frames < MANUAL_FALLBACK || recording.heardSpeech;
    }
}

function showCallTiming(timing) {
    if (!callViewVisible(activeCall)) return;
    callTiming.textContent = [
        ["End-of-speech wait", timing.silenceMs], [activeCall?.tinyASR ? "TinyASR" : micConfig?.test ? "Test transcription" : micConfig.cloud ? "OpenAI" : "Whisper", timing.whisperMs],
        ["Model first output", timing.modelFirstMs], ["Model complete", timing.modelCompleteMs],
        ["Browser playback start after detection", timing.playbackMs],
    ].filter(([, ms]) => ms != null).map(([label, ms]) => `${label} ${ms} ms`).join(" · ");
}

const SCRIPT_LANGUAGES = [
    [/[\u0b00-\u0b7f]/u, "or", "Odia"],
    [/[\u0b80-\u0bff]/u, "ta", "Tamil"],
    [/[\u0900-\u097f]/u, "hi", "Hindi"],
    [/[\u0c00-\u0c7f]/u, "te", "Telugu"],
    [/[\u0c80-\u0cff]/u, "kn", "Kannada"],
    [/[\u0d00-\u0d7f]/u, "ml", "Malayalam"],
    [/[\u0980-\u09ff]/u, "bn", "Bengali"],
    [/[\u0a80-\u0aff]/u, "gu", "Gujarati"],
    [/[\u0a00-\u0a7f]/u, "pa", "Punjabi"],
    [/[\u0600-\u06ff]/u, "ar", "Arabic"],
    [/[\u3040-\u30ff]/u, "ja", "Japanese"],
    [/[\uac00-\ud7af]/u, "ko", "Korean"],
    [/[\u4e00-\u9fff]/u, "zh", "Chinese"],
    [/[\u0400-\u04ff]/u, "ru", "Russian"],
];

function detectLanguageInfo(text) {
    for (const [pattern, code, label] of SCRIPT_LANGUAGES) {
        if (pattern.test(text)) {
            return { code, label };
        }
    }
    const lower = text.toLowerCase();
    if (/[¿¡ñ]/u.test(lower) || /\b(hola|gracias|cómo|estás|buenos|días|francia|español|bien)\b/u.test(lower)) {
        return { code: "es", label: "Spanish" };
    }
    if (/\b(bonjour|merci|comment|allez|vous|français|salut|très)\b/u.test(lower)) {
        return { code: "fr", label: "French" };
    }
    if (/\b(hallo|danke|guten|wie geht|deutsch)\b/u.test(lower)) {
        return { code: "de", label: "German" };
    }
    return { code: "en", label: "English" };
}

function voicePreference() {
    // One real browser voice per surface. Unknown/unavailable voices still use
    // the existing language-aware server/local fallback; no invented provider.
    const dotMode = activeCall ? activeCall.mode === "dot" : activeThreadId === "dot";
    return dotMode ? (window.prefs?.dotVoice ?? window.prefs?.voice) : window.prefs?.voice;
}

function localBrowserVoices() {
    // Browser-provided voices may be remote services. Only the browser's
    // positive localService signal qualifies for device speech/preview.
    return (window.speechSynthesis?.getVoices() || []).filter(voice => voice.localService === true);
}

function callVoice(text) {
    const { code } = detectLanguageInfo(text);
    const preferred = voicePreference();
    const voices = localBrowserVoices().filter(voice => String(voice.lang || "").toLowerCase().split("-")[0] === code);
    return voices.find((voice) => voice.voiceURI === preferred)
        ?? voices.find((voice) => voice.lang === window.prefs?.speechLanguage)
        ?? voices.find((voice) => voice.default) ?? voices[0];
}

function firstCompleteSentence(text) {
    if (!Intl.Segmenter || !/[.!?।]\s/u.test(text) || /[<>`]|https?:|www\./i.test(text)) {
        return "";
    }
    const segments = new Intl.Segmenter(undefined, {granularity: "sentence"}).segment(text)[Symbol.iterator]();
    const first = segments.next().value?.segment.trim();
    const next = segments.next().value?.segment.trim();
    if (!next || !/^\p{L}/u.test(next) || first.length < 8 || !/[.!?।]$/u.test(first) ||
        /(?:^|\s)(?:\p{L}(?:\.\p{L})*|\d+|mr|mrs|ms|dr|prof|sr|jr|st|vs|etc|no|fig|inc|ltd)\.$/iu.test(first)) {
        return "";
    }
    return first;
}

function splitCallSentences(text) {
    const trimmed = (text || "").trim();
    if (!trimmed) {
        return [];
    }
    if (!Intl.Segmenter) {
        return [trimmed];
    }
    const parts = [];
    let current = "";
    for (const seg of new Intl.Segmenter(undefined, { granularity: "sentence" }).segment(trimmed)) {
        const piece = seg.segment.trim();
        if (!piece) {
            continue;
        }
        current = current ? `${current} ${piece}` : piece;
        if (current.length >= 28 && /[.!?।]$/u.test(current)) {
            parts.push(current);
            current = "";
        }
    }
    if (current) {
        parts.push(current);
    }
    return parts.length ? parts : [trimmed];
}

async function fetchServerTtsBlob(text, signal) {
    if(window.personalProvider?.unifiedSpeech===true&&!unifiedSpeechSlotMatches("tts")){
        const error=new Error("The selected model connection has no supported spoken-reply capability.");
        error.status=403;throw error;
    }
    const response = await workspaceFetch("/api/tts", {
        method: "POST",
        headers: { ...window.providerHeaders(), "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
        signal,
    });
    if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        const error = new Error(err.error || "TTS unavailable.");
        error.status = response.status;
        throw error;
    }
    return await response.blob();
}

async function playTtsBlob(blob, signal, onStart, outputAllowed = () => true) {
    if (signal.aborted || !blob || !outputAllowed()) {
        return "";
    }
    const url = URL.createObjectURL(blob);
    const audio = activeCall?.player || new Audio();
    audio.src = url;
    activeSpeechAudio = audio;
    return await new Promise((resolve) => {
        let settled = false;
        const done = (notice = "") => {
            if (settled) {
                return;
            }
            settled = true;
            signal.removeEventListener("abort", onAbort);
            if (activeSpeechAudio === audio) {
                activeSpeechAudio = null;
            }
            audio.onplaying = audio.onended = audio.onerror = null;
            URL.revokeObjectURL(url);
            resolve(notice);
        };
        const onAbort = () => {
            try {
                audio.pause();
            } catch {
                // Ignore pause errors on abort.
            }
            done("");
        };
        signal.addEventListener("abort", onAbort, { once: true });
        audio.onplaying = () => {if(settled||signal.aborted)return;if(!outputAllowed()){if(!settled)onAbort();return;}onStart();};
        audio.onended = () => done("");
        audio.onerror = () => done("Audio playback failed.");
        const output = window.prefs?.speaker;
        const routed = output && audio.setSinkId ? audio.setSinkId(output).catch(() => audio.setSinkId("")) : Promise.resolve();
        routed.then(() => {
            if (signal.aborted || settled) return;
            if(!outputAllowed()){if(!settled)onAbort();return;}
            return audio.play();
        }).catch(() => done("Check your audio output and allow sound playback."));
    });
}

async function speakViaServerTts(text, signal, onStart, prefetchedPromise = null) {
    const blob = prefetchedPromise ? await prefetchedPromise : await fetchServerTtsBlob(text, signal);
    if (!blob) throw new Error("Audio unavailable.");
    return await playTtsBlob(blob, signal, onStart);
}

function spokenText(text) {
    return text.replace(/\[([^\]]+)\]\(https?:\/\/[^)]+\)/gi, "$1")
        .replace(/https?:\/\/\S+|\[\d+\]|[*#`]+/gi, "").trim();
}

async function speakCallSentence(text, voice, signal, onStart, prefetchedPromise = null) {
    text = spokenText(text);
    if (!text) return "";
    if (signal.aborted) {
        return "";
    }
    // Defensive guard for a voice obtained before a device/setting changed.
    if (voice?.localService !== true) voice = null;
    const unified=window.personalProvider?.unifiedSpeech===true;
    if(unified&&!unifiedSpeechSlotMatches("tts"))
        return "The selected model connection has no supported spoken-reply capability.";
    const explicitApiVoice = Boolean(unified || window.personalProvider?.speech || window.personalSpeech?.tts);
    const localMithi=planMithiRead(signal,explicitApiVoice);
    if(localMithi){
        if(localMithi.changed)return "Device voice changed. Start speech again.";
        // Only the exact, foreground-started, explicitly background-
        // authorized TOD operation may outlive the visible thread.
        const call=activeCall,work=call?.work,callBound=Boolean(work?.abort?.signal===signal);
        const readOwner=!localMithi.language&&typeof readController!=="undefined"&&readController?.signal===signal?readController:null;
        const ownedCall=()=>Boolean(callBound&&call.work===work&&!call.muted&&callMediaAllowed(call));
        const stillMithi=()=>{
            const explicit=Boolean(window.personalProvider?.unifiedSpeech||window.personalProvider?.speech||window.personalSpeech?.tts);
            return !planMithiRead(signal,explicit)?.changed&&(!callBound||ownedCall())&&(!readOwner||readController===readOwner&&!chatSurface.hidden);
        };
        const ownedBackground=()=>ownedCall()&&backgroundTOD(call);
        return window.mithiTTS.speak(text,localMithi.voice,signal,onStart,stillMithi,ownedBackground,stillMithi);
    }
    // The explicitly selected independent voice endpoint has a documented
    // short text limit. Split at grapheme boundaries and do not prefetch or
    // fall back to another voice if a selected provider fails.
    if(window.personalSpeech?.tts && text.length>200){
        const units=Intl.Segmenter ? Array.from(new Intl.Segmenter(undefined,{granularity:"grapheme"}).segment(text),x=>x.segment) : Array.from(text);
        let piece="";
        for(const unit of units){
            if(unit.length>200)return "Selected API voice cannot read this text.";
            if(piece.length+unit.length>200){
                if(signal.aborted)return "";
                const notice=await speakCallSentence(piece,voice,signal,onStart);
                if(notice)return notice;
                piece="";
            }
            piece+=unit;
        }
        return piece ? await speakCallSentence(piece,voice,signal,onStart) : "";
    }
    try {
        const preferred = voicePreference();
        if (explicitApiVoice || !voice || !preferred || voice.voiceURI !== preferred) {
            const notice = await speakViaServerTts(text, signal, onStart, prefetchedPromise);
            if (explicitApiVoice || !notice || !voice || signal.aborted) return notice;
        }
    } catch (error) {
        if (signal.aborted) {
            return "";
        }
        if (explicitApiVoice) return error?.status===429 ? OWN_TTS_LIMIT_NOTICE : ([401,403,409].includes(error?.status)
            ? OWN_TTS_CONNECTION_NOTICE : "Selected API voice is unavailable.");
        if (error?.status === 422 && !voice) {
            return error.message;
        }
    }
    // A Read aloud request might outlive a model selection change. Never
    // enter local fallback if a unified key became active while awaiting TTS.
    if(window.personalProvider?.unifiedSpeech===true)
        return OWN_TTS_CONNECTION_NOTICE;
    if (!voice || typeof window.SpeechSynthesisUtterance !== "function") {
        const { label } = detectLanguageInfo(text);
        return `No local ${label} voice is available.`;
    }
    return new Promise((resolve) => {
        const utterance = new SpeechSynthesisUtterance(text);
        utterance.voice = voice;
        utterance.lang = voice.lang;
        const error = "The local voice could not finish this reply.";
        const timeout = () => {
            finish(error);
            speech.cancel();
        };
        let timer = setTimeout(timeout, 5_000);
        function finish(notice = "") {
            clearTimeout(timer);
            signal.removeEventListener("abort", cancel);
            utterance.onstart = utterance.onend = utterance.onerror = null;
            resolve(notice);
        }
        function cancel() {
            finish();
            speech.cancel();
        }
        signal.addEventListener("abort", cancel, {once: true});
        utterance.onstart = () => {
            clearTimeout(timer);
            timer = setTimeout(timeout, 60_000);
            onStart();
        };
        utterance.onend = () => finish();
        utterance.onerror = () => finish(error);
        try {
            if (speech.paused) {
                speech.resume();
            }
            speech.speak(utterance);
        } catch {
            finish(error);
        }
    });
}

function sharedTODPlaybackCurrent(call, rid, signal) {
    return callMediaAllowed(call) && sharedTODSessionCurrent(call) && !call.muted && !signal.aborted &&
        call.work?.rid===rid && call.work?.abort.signal===signal && performance.now()<call.sharedDeadline;
}
async function sharedTODConfirmSession(call, rid, signal) {
    const current=()=>sharedTODPlaybackCurrent(call,rid,signal);
    if(!current())return false;
    const check=new AbortController();
    const cancel=()=>check.abort();
    signal.addEventListener("abort",cancel,{once:true});
    const interrupted=new Promise(resolve=>check.signal.addEventListener("abort",()=>resolve(false),{once:true}));
    const timer=setTimeout(cancel,5000);
    try {
        if(signal.aborted)cancel();
        // Exact current native owner/registry, workspace cookie, plan and
        // durable-storage eligibility, not merely an ordinary cached login.
        // This existing empty status route performs no inference/reservation.
        const verify=(async()=>{
            try {
                const response=await workspaceFetch("/api/shared-free-voice/status",{method:"POST",cache:"no-store",signal:check.signal});
                if(!response.ok||check.signal.aborted||!current())return false;
                const status=await response.json();
                return status?.available===true && status.transcription===true && status.reviewedText===true &&
                    !check.signal.aborted && current();
            } catch {return false;}
        })();
        return await Promise.race([verify,interrupted]);
    } finally {clearTimeout(timer);signal.removeEventListener("abort",cancel);}
}
async function sharedTODPlayback(call, text, rid, signal, onStart, deviceOnly=false) {
    const current=()=>sharedTODPlaybackCurrent(call,rid,signal);
    if(!current())return "";
    if(!deviceOnly && call.sharedReplyVoice?.startsWith("groq-")){
        let blob=null, failure="";
        try {
            const response=await workspaceFetch(SHARED_TOD+"cloud-speech",{method:"POST",signal,
                headers:{"X-Shared-Call-Session":call.sharedTOD,"X-Shared-Call-Request":rid}});
            if(!current())return "";
            if([401,403,409].includes(response.status))return "Shared call session changed.";
            if(response.status===429)failure="Selected Groq voice reached its shared usage limit.";
            else if(response.status===400)failure="Selected Groq voice cannot read this reply. Check its supported language and format.";
            else if(!response.ok || response.headers.get("Content-Type")!=="audio/wav" || Number(response.headers.get("Content-Length"))>2097152)failure="Selected Groq voice did not return usable audio.";
            else {
                blob=await response.blob();
                if(blob.size<44||blob.size>2097152){blob=null;failure="Selected Groq voice returned incomplete audio.";}
            }
        } catch {
            if(!current())return "";
            failure="Selected Groq voice connection did not complete.";
        }
        if(!current())return "";
        if(!await sharedTODConfirmSession(call,rid,signal))return "Shared call session changed.";
        if(blob) return playTtsBlob(blob,signal,onStart);
        // Only before any audio playback, and only if the caller specifically
        // selected on-device fallback at entry. Never call another API.
        if(failure && call.deviceVoiceFallback && callVoice(text)?.localService===true) {
            const notice=await sharedTODPlayback(call,text,rid,signal,onStart,true);
            return notice ? failure+" "+notice : "";
        }
        return failure || "Selected Groq voice unavailable.";
    }
    if(window.mithiTTS?.selected(voicePreference()) && (deviceOnly || call.sharedReplyVoice==="device")) {
        return window.mithiTTS.speak(text,voicePreference(),signal,onStart,
            async()=>current() && await sharedTODConfirmSession(call,rid,signal),
            ()=>backgroundTOD(call)&&current(),current);
    }
    const voice=callVoice(text);
    if(voice?.localService===true && typeof window.SpeechSynthesisUtterance==="function") {
        const result=await new Promise(resolve=>{
            const utterance=new SpeechSynthesisUtterance(text);utterance.voice=voice;utterance.lang=voice.lang;
            let done=false,progress=false;
            const stopDevice=()=>{try{window.speechSynthesis.cancel();return true;}catch{return false;}};
            const finish=(notice="",useServer=false)=>{
                if(done)return;
                done=true;clearTimeout(timer);signal.removeEventListener("abort",cancel);
                utterance.onstart=utterance.onend=utterance.onerror=utterance.onboundary=utterance.onmark=
                    utterance.onpause=utterance.onresume=null;
                if(useServer && !stopDevice()){notice="Local device playback could not be stopped.";useServer=false;}
                resolve({notice,useServer});
            };
            const cancel=()=>{finish();stopDevice();};
            const timer=setTimeout(()=>{finish("Local device playback timed out.");stopDevice();},25000);
            signal.addEventListener("abort",cancel,{once:true});
            utterance.onstart=()=>{progress=true;if(current())onStart();};
            utterance.onboundary=utterance.onmark=utterance.onpause=utterance.onresume=()=>{progress=true;};
            utterance.onend=()=>finish();
            utterance.onerror=event=>{
                // Only precise engine/voice availability failures before any
                // observable playback can switch to the already-consented
                // server-local engine. A timeout, interruption, generic error,
                // nonzero/unknown speech progress or denied sound is ambiguous.
                const missing=["voice-unavailable","language-unavailable","synthesis-unavailable"].includes(event?.error);
                const useServer=missing && !progress && event.charIndex===0 && event.elapsedTime===0 &&
                    window.speechSynthesis.speaking===false && current();
                finish(useServer?"":"Local device playback failed.",useServer);
            };
            try {if(!current())cancel();else window.speechSynthesis.speak(utterance);}
            catch {finish("Local device playback failed.");stopDevice();}
        });
        if(!current())return "";
        if(!result.useServer)return result.notice;
    }
    if(call.sharedPublic || deviceOnly)return "No compatible on-device voice. No automatic cloud fallback.";
    // No eligible device voice, or definite pre-playback availability failure.
    // The existing endpoint forces local server synthesis of only this reply,
    // once for the same call/request. Never send text or route through cloud TTS.
    if(!current())return "";
    const response=await workspaceFetch(SHARED_TOD+"local-speech",{method:"POST",signal,
        headers:{"X-Shared-Call-Session":call.sharedTOD,"X-Shared-Call-Request":rid}});
    if(!current())return "";
    if(!response.ok || response.headers.get("Content-Type")!=="audio/wav" || Number(response.headers.get("Content-Length"))>2097152)throw Error("No eligible local voice. No automatic cloud fallback.");
    const blob=await response.blob();if(blob.size<44||blob.size>2097152)throw Error("Local audio unavailable.");
    if(!await sharedTODConfirmSession(call,rid,signal)){
        if(current())endSharedCallWithNotice(call,"Shared call session could not be confirmed.","other",false);
        return "";
    }
    return playTtsBlob(blob,signal,onStart);
}
// Keep detailed text in the owning call view. A terminal status elsewhere
// may contain only a fixed label, never a provider error, transcript or reply.
function endSharedCallWithNotice(call, detail, reason="other", record=true) {
    if(activeCall!==call)return;
    const visible=callViewVisible(call) && !document.hidden;
    const sameOwner=sharedTODSessionCurrent(call) && callOwnerCurrent(call);
    endCall(false,record);
    if(!sameOwner)return;
    if(visible){showTurnStatus(detail,true);return;}
    if(call.mode!=="dot" || !call.connected)return;
    const labels={limit:"TOD call ended: shared usage limit reached.",turns:"TOD call ended: turn limit reached.",
        time:"TOD call ended: time limit reached.",audio:"TOD call ended: spoken reply unavailable."};
    endedAwayNotice={account:window.account,context:workspaceSessionContext,label:labels[reason] || "TOD call ended."};
    syncCallBadge();
}
async function completeSharedTODRecording(call) {
    const recording=call?.recording;
    if(!callMediaAllowed(call)||call.work||!recording?.frames||call.muted)return;
    stopCallMic(call);call.recording=null;
    if(recording.frames<4800){nextCallStep(call);return;}
    const body=encodeWav(recording);recording.chunks=[];
    const work={abort:new AbortController(),rid:sharedTODId()};call.work=work;
    const current=()=>callMediaAllowed(call)&&call.work===work&&!call.muted;
    // A Groq language-specific spoken call has an explicit matching
    // recognition language. Device mode retains the user's speech-language
    // selection, including true automatic detection.
    const language=call.sharedReplyVoice==="groq-en"?"en":call.sharedReplyVoice==="groq-ar"?"ar":
        (["ar","en","es","fr","hi","ja","ta","te","zh"].includes(recording.language)?recording.language:"auto");
    showCall(call,"Transcribing","Shared hosted speech · current call only.");
    let terminal="", reason="other";
    try {
        const response=await workspaceFetch(SHARED_TOD+"turn",{method:"POST",signal:work.abort.signal,body,
            headers:{"Content-Type":"audio/wav","X-Shared-Call-Session":call.sharedTOD,"X-Shared-Call-Request":work.rid,"X-Speech-Language":language}});
        if(!current())return;
        if(!response.ok){if(response.status===429)reason="limit";throw Error(sharedTODError(response.status));}
        const data=await response.json();if(!current())return;
        if(!Number.isInteger(data.remaining)||data.remaining<0||data.remaining>3)throw Error("Incomplete shared call response.");
        if(data.outcome==="no-speech"||data.outcome==="no-signal"){
            if(data.remaining===0){reason="turns";terminal="Shared call reached its turn limit.";}
            else call.notice=data.outcome==="no-signal"?"No usable microphone signal. Check the selected input.":"No words recognized by Groq Whisper. Try a shorter spoken turn.";
            return;
        }
        if(data.outcome!=="reply"||typeof data.reply!=="string"||!data.reply.trim()||data.reply.length>1800||typeof data.transcript!=="string"||!data.transcript.trim()||data.transcript.length>1800||!(/^[0-9a-f]{64}$/).test(data.receipt||""))throw Error("Incomplete shared call response.");
        if(!await sharedTODConfirmSession(call,work.rid,work.abort.signal)){
            if(current())terminal="Shared call session could not be confirmed.";
            return;
        }
        recordSpeech(call,"user",data.transcript);recordSpeech(call,"assistant",data.reply);
        // Only fully received, exact-session-confirmed text gets persisted.
        call.sharedTurns.push({turn:work.rid,transcript:data.transcript,reply:data.reply,receipt:data.receipt});
        showCall(call,"Speaking",`Shared call · ${data.remaining} turns remaining.`);
        let notice;
        try{notice=await sharedTODPlayback(call,data.reply,work.rid,work.abort.signal,()=>{if(current())showCall(call,"Speaking");});}
        catch(error){notice=error.message||"Local voice unavailable.";}
        if(!current())return;
        if(notice==="Shared call session changed.") terminal="Shared call session could not be confirmed.";
        else if(notice){
            reason=notice.startsWith("Selected Groq voice reached its shared usage limit.")?"limit":"audio";
            terminal=`${notice} Reply: ${data.reply}`;
        }else if(data.remaining===0){reason="turns";terminal="Shared call reached its three-turn limit.";}
        else call.notice=`${data.remaining} shared turns remaining.`;
    } catch(error) {if(current())terminal=error.message||"Shared call ended.";}
    finally {
        if(current()){
            call.work=null;work.abort.abort();stopVoiceMonitor(call);
            if(terminal)endSharedCallWithNotice(call,terminal,reason,terminal!=="Shared call session could not be confirmed.");
            else nextCallStep(call);
        }
    }
}

async function completeCallRecording(call, automatic = false) {
    if(call?.sharedTOD)return completeSharedTODRecording(call);
    const recording = call?.recording;
    if (!callMediaAllowed(call) || call.work || !recording?.frames) {
        return;
    }
    const detectedAt = performance.now();
    const timing = {
        silenceMs: automatic ? Math.round((recording.frames - recording.lastVoice) * 1000 / MIC_SAMPLE_RATE) : null,
    };
    showCallTiming(timing);
    stopCallMic(call);
    call.recording = null;
    const work = { abort: new AbortController() };
    call.work = work;
    const current = () => callMediaAllowed(call) && call.work === work;
    showCall(call, "Transcribing");
    try {
        let result;
        if(call.tinyASR){
            work.tinyRecording=recording;
            try{
                if(call.tinyTurn!==recording||!call.tinyAuto&&!recording.tinySession)throw Error(tinyFailureText);
                const text=call.tinyAuto?await finishAutoCallLanguage(call,recording):await recording.tinySession.finish();
                if(!current())return;
                if(!await confirmTinyCallAccount(call,recording)){if(current())stopTinyCallFailure(call,recording);return;}
                result={outcome:"transcript",text:typeof text==="string"?text:""};
            }catch{if(current())stopTinyCallFailure(call,recording);return;}
            finally{closeTinyCallTurn(call,recording);}
        }else result=await transcribeRecording(recording, work.abort.signal);
        if (!current()) {
            return;
        }
        timing.whisperMs = Math.round(performance.now() - detectedAt);
        showCallTiming(timing);
        const transcript = result.outcome === "transcript" ? result.text.trim() : "";
        if (!transcript || transcript.length > input.maxLength) {
            call.notice = transcript ? "The transcript was too long. Try a shorter turn." : "No words were recognized. Try speaking again.";
            return;
        }
        if((call.personalVoice || call.localToolPilot) && spokenEndCallCommand(transcript)){
            // This explicit control never goes to the chat model or consumes
            // a TTS request. Previously completed transcript text is saved
            // by the same normal End path; no synthetic assistant answer.
            const visible=callViewVisible(call);endCall(visible);
            if(visible)showTurnStatus("Call ended by your spoken instruction.");
            return;
        }
        if(call.localToolPilot){
            try{await privateCalculatorTurn(call,work,transcript,current);}
            catch(error){
                if(current()){
                    if(error.status===400)call.notice=error.message;
                    else {endCall(false); showTurnStatus("Private calculator call stopped. A completed answer may be saved in Call history. No fallback or automatic retry.",true);}
                }
            }
            return;
        }
        recordSpeech(call, "user", transcript);
        showCall(call, "Thinking");
        const voice = {session: call.id, turn: crypto.randomUUID()};
        call.pendingSpeech = {turn:voice.turn, user:transcript, started:new Date().toISOString()};
        const speak = (text, localVoice) => speakCallSentence(text, localVoice, work.abort.signal, () => {
            if (current()) {
                if (call.pendingSpeech && !call.pendingSpeech.assistant) {
                    call.pendingSpeech.assistant = text;
                    renderLiveTranscript(call);
                }
                timing.playbackMs ??= Math.round(performance.now() - detectedAt);
                showCallTiming(timing);
                showCall(call, "Speaking");
            }
        });
        let generating = true;
        let sources = [];
        let actualLookup = false;
        let prefix = "";
        let first = "";
        let earlyPlayback;
        const reply = await sendVoiceReply(transcript, voice, work.abort.signal, current, (event) => {
            if (!current()) return;
            if (Number.isFinite(event.modelFirstMs) || Number.isFinite(event.modelCompleteMs)) {
                timing.modelFirstMs = event.modelFirstMs ?? timing.modelFirstMs;
                timing.modelCompleteMs = event.modelCompleteMs ?? timing.modelCompleteMs;
                showCallTiming(timing);
            }
            if (event.viewing && current()) showCall(call,"Looking…");
            if (call.mode==="dot" && event.searching && event.searchActivity==="lookup") {
                actualLookup = true;
                window.dispatchEvent(new Event("todlookupchange"));
            }
            if (actualLookup && event.searching===false) {
                actualLookup = false;
                window.dispatchEvent(new Event("todlookupchange"));
            }
            if (event.searching && current()) showCall(call,event.searchActivity === "lookup" ? "Searching" : "Search requested");
            if (event.searching === false && ["Searching","Search requested"].includes(call.phase)) showCall(call,"Thinking");
            if (event.sources) sources = event.sources;
            if (event.fragment && current()) {
                call.preview = ((call.preview || "") + event.fragment).slice(-5000);
                renderLiveTranscript(call);
            }
            if (!call.personalVoice && !(call.mithiStart&&!call.mithiStart.language) && current() && !earlyPlayback && event.fragment && prefix.length < 2_048) {
                prefix += event.fragment;
                const sentence = firstCompleteSentence(prefix);
                const localVoice = sentence && (callVoice(sentence));
                if (sentence) {
                    first = sentence;
                    earlyPlayback = speak(first, localVoice).then((notice) => {
                        if (generating && current()) {
                            showCall(call, "Thinking");
                        }
                        return notice;
                    });
                }
            }
        });
        generating = false;
        if (!current() || !reply) {
            return;
        }
        call.pendingSpeech = null;
        call.preview = "";
        recordSpeech(call, "assistant", reply, sources);
        call.completedVoiceTurns.push(voice.turn);
        let notice = await earlyPlayback;
        if (!current()) {
            return;
        }
        if (!notice) {
            const remaining = reply.startsWith(first) ? reply.slice(first.length).trim() : (first ? "" : reply);
            if (remaining) {
                const chunks = (call.personalVoice || call.mithiStart&&!call.mithiStart.language ? [spokenText(remaining)] : splitCallSentences(spokenText(remaining))).filter(Boolean);
                const prefetch = !call.mithiStart && !mithiReadPlans.has(work.abort.signal) && !selectedDeviceMithi() && !window.personalSpeech?.tts && (window.personalProvider?.speech || !window.prefs?.voice);
                let nextBlobPromise = prefetch && chunks.length > 1 ? fetchServerTtsBlob(chunks[0], work.abort.signal).catch(() => null) : null;
                for (let i = 0; i < chunks.length && current(); i++) {
                    const currentPromise = nextBlobPromise;
                    nextBlobPromise = prefetch && i + 1 < chunks.length ? fetchServerTtsBlob(chunks[i + 1], work.abort.signal).catch(() => null) : null;
                    notice = await speakCallSentence(chunks[i], callVoice(chunks[i]), work.abort.signal, () => {
                        if (current()) {
                            timing.playbackMs ??= Math.round(performance.now() - detectedAt);
                            showCallTiming(timing);
                            showCall(call, "Speaking");
                        }
                    }, currentPromise);
                    if (notice) {
                        break;
                    }
                }
            }
        }
        if (current()) {
            if(call.personalVoice && notice===OWN_TTS_LIMIT_NOTICE){
                endCall(false);
                if(callViewVisible(call))showTurnStatus(notice+" Completed text is retained in your call history.",true);
                return;
            }
            if(call.personalVoice && notice===OWN_TTS_CONNECTION_NOTICE){
                endCall(false,false);
                if(callViewVisible(call))showTurnStatus(notice+" No automatic fallback.",true);
                return;
            }
            call.notice = notice ? `${notice} ${reply}` : "";
        }
    } catch (error) {
        if (current()) {
            if(call.personalVoice && error?.status===429){
                endCall(false);
                if(callViewVisible(call))showTurnStatus(error.message+" No automatic retry or fallback.",true);
                return;
            }
            if(call.personalVoice && [401,403,409].includes(error?.status)){
                endCall(false,false);
                if(callViewVisible(call))showTurnStatus(error.message+" Call stopped. No automatic fallback.",true);
                return;
            }
            call.notice = error.message;
        }
    } finally {
        if (current()) {
            work.abort.abort();
            call.preview = "";
            call.work = null;
            stopVoiceMonitor(call);
            if(call.tinyASR && !call.tinyRemember){
                // A non-retained pack would otherwise be downloaded again without a new gesture.
                call.muted=true;call.notice=tinyLoadNotice;
                syncCallBadge();
            }
            nextCallStep(call);
        }
    }
}

function submitCallText(call, turn) {
    if (call.queuedText !== null) {
        showTurnStatus("One message is already queued. Your draft is still here.");
        return false;
    }
    call.queuedText = turn;
    nextCallStep(call);
    return true;
}

async function sendCallText(call, turn) {
    const work = {};
    call.work = work;
    if(call.tinyASR){closeTinyCallTurn(call);call.recording=null;}
    stopCallMic(call);
    if (call.recording) {
        // Resume a partial recording without treating the model's wait as silence.
        call.recording.heardSpeech = false;
        call.recording.voiced = 0;
        call.recording.lastVoice = call.recording.frames;
    }
    showCall(call, "Thinking", "The typed reply will appear in chat.");
    try {
        if (await sendChatMessage(turn) && activeCall === call) {
            call.typedTurns++;
        }
    } finally {
        if (activeCall === call) {
            call.work = null;
            nextCallStep(call);
        }
    }
}

async function saveEndedCall(call, duration) {
    if (!callOwnerCurrent(call) || (call.sharedTOD && !call.sharedTurns.length)) return;
    const generation = call.generation;
    // The personal typed-call contract sends only the ongoing call's bounded
    // recent context to the chosen providers. Do not schedule an automatic recap
    // through any other model after the conversation ends.
    const completedVoiceTurns = !call.personalVoice && !call.localToolPilot && call.completedVoiceTurns.length <= 1000 ? call.completedVoiceTurns : [];
    try {
        const data = await request("/api/call-end", {
            method: "POST",
            headers: {"Content-Type": "application/json"},
            keepalive: true,
            body: JSON.stringify({
                session: call.id, generation, duration, voice: call.sharedTOD ? call.sharedTurns.length : call.completedVoiceTurns.length, typed: call.typedTurns,
                completedVoiceTurns, threadId: call.threadId, interrupted:call.pendingSpeech,
                ...(call.sharedTOD ? {sharedTurns:call.sharedTurns} : {}),
                ...(!call.sharedTOD&&call.mode==="dot"&&call.completedVoiceTurns.length<=1000
                    ? {handoffVoiceTurns:call.completedVoiceTurns} : {}),
            }),
        });
        if (callOwnerCurrent(call) && call.threadId === activeThreadId) {
            setCallCards(data.calls);
            if(call.mode==="dot") window.dispatchEvent(new Event("todlookupchange"));
            if (transcriptOpen && transcriptSession === call.id && !activeCall) {
                await openCallTranscript(call.id);
            }
        }
    } catch {
        if (callOwnerCurrent(call) && !chatSurface.hidden && call.threadId === activeThreadId) {
            showTurnStatus("The call ended, but its transcript or duration could not be saved.", true);
        }
    }
}

// Files in unsent call turns remain in this page only, never in browser storage.
const displacedCallDrafts = new Map();
const callDraftKey = thread => JSON.stringify([window.account?.storageKey || "", thread]);
function restoreQueuedCallDraft(turn) {
    restoreChatDraft(turn);
    input.dispatchEvent(new Event("input",{bubbles:true}));
}

function endCall(restoreFocus = true, record = true, notifyShared = true) {
    window.cancelSharedVoiceScope?.("tod");
    const call = activeCall;
    if (!call) {
        return;
    }
    if(call.sharedTOD){
        if(notifyShared && sharedTODSessionCurrent(call))sharedTODControl("end",call.sharedTOD);
        // Keep only authenticated completed text in memory until call-end
        // history commits. Revoked/stale accounts never submit history.
        if(!record || !sharedTODSessionCurrent(call)){
            record=false;call.sharedTurns=[];call.lines=[];
            transcriptOpen=false;transcriptSession=null;transcriptMessagesEl.replaceChildren();
        }
    }
    if(call.localToolPilot && notifyShared && !workspaceSessionBlocked && call.tinyOwner===window.account && call.tinyContext===workspaceSessionContext)
        endPrivateCalculator(call.id,call.generation);
    call.phase = "Ending";
    window.stopCallVideo?.();
    stopVoiceMonitor(call);
    caption.textContent = "";
    activeCall = null;
    interruptButton.hidden = true;
    clearTimeout(call.retryTimer);
    syncThinking();
    clearInterval(call.timer);
    handleCallText = null;
    syncDictationUI();
    call.work?.abort?.abort();
    closeTinyCallTurn(call);
    stopCallMic(call);
    call.recording = null;
    stopReading();
    call.player?.pause();
    call.player?.removeAttribute("src");
    callPanel.style.removeProperty("left");
    callPanel.style.removeProperty("top");
    call.phase = "Ended";
    callPanel.dataset.phase = "Ended";
    callStatus.textContent = "";
    callDetail.textContent = "";
    syncCallSurface();
    document.querySelectorAll("[data-audio]").forEach((button) => setAudioHint(button, false));
    callOpen.setAttribute("aria-label", "Start a call");
    callOpen.title = "Start a call";
    if (restoreFocus) {
        if (call.mode === "voice") {
            // Let the composer reveal Voice after syncVoiceButton's observer.
            window.syncVoiceButton?.();
            const control = document.querySelector("#voice-shortcut");
            if (control && !control.hidden && control.offsetWidth) control.focus();
            else if (!input.disabled) input.focus();
        } else callOpen.focus();
    }
    const preserveDraft = record && callOwnerCurrent(call);
    if (!preserveDraft) displacedCallDrafts.clear();
    if (preserveDraft) {
        void saveEndedCall(call, Math.floor((performance.now() - call.startedAt) / 1000));
    }
    if (call.queuedText !== null) {
        pendingTextTurns.delete(call.queuedText.id);
        if (preserveDraft) {
            if (activeThreadId === call.threadId) restoreQueuedCallDraft(call.queuedText);
            else displacedCallDrafts.set(callDraftKey(call.threadId), call.queuedText);
        }
        call.queuedText = null;
        showHistory(visibleMessages);
    }
}

let pendingCallSetup = null;
function clearCallSetup(attempt, notifyShared = true) {
    if (pendingCallSetup !== attempt) return;
    pendingCallSetup = null;
    attempt.controller?.abort();
    if(attempt.dialog?.open)attempt.dialog.close();
    if(notifyShared && attempt.startRequested && attempt.localId && !workspaceSessionBlocked && workspaceSessionContext===attempt.context && attempt.account===window.account)
        endPrivateCalculator(attempt.localId,attempt.generation);
    if(attempt.sharedId){
        if(notifyShared && !workspaceSessionBlocked && workspaceSessionContext===attempt.context &&
            attempt.account===window.account && window.account?.sessionContext===attempt.context)
            sharedTODControl("end",attempt.sharedId);
    }
    // Only clear this setup’s transient notice; a newer actionable error wins.
    if (turnStatus.textContent === "Checking microphone…" && !turnStatus.classList.contains("error")) showTurnStatus("");
    callOpen.removeAttribute("aria-busy");
    callOpen.setAttribute("aria-label", "Start a call");
    callOpen.title = "Start a call";
}
window.addEventListener("threadchange", () => {
    if (pendingCallSetup) clearCallSetup(pendingCallSetup);
});
callOpen.addEventListener("click", async () => {
    if(window.sharedDemoSelected?.()&&!activeCall&&(window.sharedDemoAudioLocked?.()||!sharedTODAvailable())){showTurnStatus("Select your connected model for calls. Shared demo text does not use your key.",true);return;}
    if(window.providerMutationBusy?.() && !activeCall){showTurnStatus("Wait for the model connection to finish changing.",true);return;}
    if (window.sharedVoiceBusy?.()) { showTurnStatus("Close the reviewed voice turn before starting a call.", true); return; }
    if (pendingCallSetup) {
        clearCallSetup(pendingCallSetup);
        return;
    }
    if(!activeCall&&!canStartWorkspaceCapture()){
        showTurnStatus("Wait for the current conversation and model connection before calling.",true);
        return;
    }
    const tinyAuto=window.tinyAsrAutoSelected?.()===true;
    const tinyASR=tinyCallSelection(),tinyLang=tinyASR&&!tinyAuto?window.tinyAsrLanguage?.():"",tinyRemember=window.prefs?.tinyAsrRememberModel===true;
    if(!activeCall && tinyASR && ((!tinyAuto&&!tinyLang) || typeof window.openTinyAsrSession!=="function")){
        showTurnStatus("Choose an available on-device transcription language in Voice settings before calling.",true);return;
    }
    const selectedProvider=selectedCallProvider();
    if(window.personalProvider?.unifiedSpeech===true&&!activeCall&&!eligiblePersonalVoice(selectedProvider)){
        showTurnStatus("The selected model connection requires supported microphone and spoken-reply capabilities before calling.",true);
        return;
    }
    if(selectedProvider.name==="agentrouter" && !activeCall){
        showTurnStatus("AgentRouter supports typed text only. Choose a voice-capable chat provider before calling.",true);return;
    }
    const personalVoice=eligiblePersonalVoice(selectedProvider);
    if(!activeCall&&tinyAuto&&(window.sharedDemoSelected?.()||sharedTODAvailable()||!personalVoice&&location.hostname!=="127.0.0.1")){
        showTurnStatus("Managed or hosted shared calls require their configured audio service. Automatic private speech is available for chat dictation and eligible ordinary local or connected-model calls. No audio was sent.",true);return;
    }
    if (typedCallProviders.has(selectedProvider.name) && !activeCall && !personalVoice) {
        showTurnStatus("Choose both speech-to-text and text-to-speech providers in Settings to use your selected API in a TOD call.",true);
        return;
    }
    if(personalVoice && !activeCall){
        if(!personalVoiceThreadAllowed(activeThreadId,true)){
            showTurnStatus("Own-key calls are available in TOD and ordinary unlocked chats, not Temporary, project, archived or Study chats.",true);return;
        }
        // The normal draft call creates a saved conversation. Don't
        // silently discard unsent attachments or an unresolved message.
        if(input.readOnly || input.disabled || !chatReady || assistantPaused || capture || selectedFiles.length || readingFiles ||
            activeSendingTurn() || pendingTextTurns.size || chatSurface.hidden){
            showTurnStatus("Finish the active recording, message or attachment before starting the call.",true);return;
        }
    }
    if (activeCall && !callViewVisible(activeCall)) {
        if (!chatSurface.hidden) showTurnStatus("Finish the other voice session before starting another.");
        return;
    }
    const offerCalculator=!activeCall&&privateCalculatorEligible(tinyASR,tinyAuto,tinyLang,tinyRemember,selectedProvider);
    if(!offerCalculator&&!activeCall&&!sharedTODAvailable()&&!window.sharedDemoSelected?.()&&window.publisherVoice?.setupReplyVoice?.())return;
    window.closeSkydive?.();
    if (!activeCall) {
        if (assistantPaused) {
            showTurnStatus("The assistant is paused. Choose Resume in Assistant actions.", true);
            return;
        }
        if (!micSupported) {
            showTurnStatus("Open the HTTPS site in a browser with microphone support.", true);
            return;
        }
        let startEpoch = threadEpoch, startThread = activeThreadId;
        const sharedModeSelected=Boolean(window.sharedDemoSelected?.());
        const startAccount=window.account,
            startContext=workspaceSessionContext,startGeneration=assistantGeneration;
        const tinySettings={tinyASR,tinyAuto,tinyLang,tinyRemember};
        const sameStart = () => tinyCallSettingsMatch(tinySettings) && !workspaceSessionBlocked && !document.hidden &&
            startEpoch === threadEpoch && startThread === activeThreadId && !chatSurface.hidden &&
            startAccount===window.account && startContext===workspaceSessionContext && startGeneration===assistantGeneration &&
            sameCallProvider(selectedProvider,selectedCallProvider()) && sharedModeSelected===Boolean(window.sharedDemoSelected?.());
        let localToolPilot=null;
        if(offerCalculator){
            const choose=pendingCallSetup={tinyAuto,account:startAccount,context:startContext,generation:startGeneration};
            let choice;
            try{choice=await privateCalculatorChoice(choose);}
            finally{if(pendingCallSetup===choose)clearCallSetup(choose);}
            if(!choice || !sameStart() || activeCall || assistantPaused)return;
            if(choice==="local"){
                if(!privateCalculatorEligible(tinyASR,tinyAuto,tinyLang,tinyRemember,selectedProvider))return;
                const attempt=pendingCallSetup={tinyAuto,controller:new AbortController(),account:startAccount,context:startContext,generation:startGeneration,localId:crypto.randomUUID()};
                const requestedAt=performance.now();
                try{
                    if(!await window.publisherVoice.have("asr",tinyLang)){
                        if(pendingCallSetup===attempt&&sameStart())showTurnStatus("Install the selected TinyASR language pack explicitly in Voice settings, then start again. No microphone opened.",true);
                        return;
                    }
                    if(pendingCallSetup!==attempt||!sameStart()||!privateCalculatorEligible(tinyASR,tinyAuto,tinyLang,tinyRemember,selectedProvider))return;
                    attempt.startRequested=true;
                    const data=await privateCalculatorRequest("start",{session:attempt.localId,generation:startGeneration,consent:true,language:tinyLang},attempt.controller.signal);
                    if(pendingCallSetup!==attempt||!sameStart()||!privateCalculatorEligible(tinyASR,tinyAuto,tinyLang,tinyRemember,selectedProvider))return;
                    if(data?.session!==attempt.localId||data.generation!==startGeneration||typeof data.nonce!=="string"||
                            !/^[A-Za-z0-9_-]{43}$/.test(data.nonce)||data.seconds!==300||data.turns!==20)throw Error("Invalid private calculator call setup.");
                    localToolPilot={session:attempt.localId,nonce:data.nonce,deadline:requestedAt+300000};
                    attempt.localId="";
                }catch(error){if(pendingCallSetup===attempt&&sameStart())showTurnStatus(error.message,true);return;}
                finally{if(pendingCallSetup===attempt)clearCallSetup(attempt);}
            }else if(window.publisherVoice?.setupReplyVoice?.())return;
        }
        if (!localToolPilot && !micConfig?.ready) {
            const attempt = pendingCallSetup = {tinyAuto};
            callOpen.setAttribute("aria-busy", "true");
            callOpen.setAttribute("aria-label", "Cancel call setup");
            callOpen.title = "Cancel call setup";
            showTurnStatus("Checking microphone…");
            try { await setupMic(); } finally {
                if (pendingCallSetup !== attempt) return;
                clearCallSetup(attempt);
            }
        }
        if (!sameStart() || assistantPaused) return;
        // Ask at the visible Start gesture, not as a permanent UI row or a
        // silently retained preference. Cancel chooses a foreground-only call.
        const continueAfterConnect=!localToolPilot && !tinyAuto && startThread==="dot" && todViewVisible() && !document.hidden &&
            window.confirm("Continue TOD audio across chats and tabs? OK keeps the microphone active when you switch away. Cancel limits audio to the TOD view. You can mute or end at any time.");
        if(!sameStart() || assistantPaused)return;
        let sharedSession=null, sharedDeadline=0, sharedPublic=false, sharedReplyVoice="device", sharedGroqTTS=false, deviceVoiceFallback=false;
        // A ready embedded Whisper adapter is not proof of a usable hosted
        // conversation. The normal handset selects the actual eligible shared
        // voice path before local capture, unless a personal provider is active.
        let eligibleShared=false;
        if(!localToolPilot && sharedTODAvailable()){
            const check=pendingCallSetup={controller:new AbortController()};
            callOpen.setAttribute("aria-busy","true");callOpen.setAttribute("aria-label","Cancel call setup");
            try {
                const response=await workspaceFetch("/api/shared-free-voice/status",{method:"POST",cache:"no-store",signal:check.controller.signal});
                if(pendingCallSetup!==check||!sameStart())return;
                if(response.ok){
                    const status=await response.json();
                    if(pendingCallSetup!==check||!sameStart())return;
                    eligibleShared=status?.available===true&&status.transcription===true&&status.reviewedText===true;
                    sharedPublic=status.scope==="verified-demo";sharedGroqTTS=sharedPublic?status.publicCallGroqTTS===true:status.ownerCallGroqTTS===true;
                } else if(response.status!==403&&response.status!==404) {
                    showTurnStatus(sharedTODError(response.status),true);return;
                }
            } catch {
                if(pendingCallSetup===check&&sameStart())showTurnStatus("Shared call eligibility could not be checked.",true);
                return;
            } finally {clearCallSetup(check);}
            if(!sameStart()||assistantPaused)return;
        }
        if(tinyASR && (eligibleShared || sharedModeSelected || tinyAuto&&sharedTODAvailable())){
            showTurnStatus("Managed shared calls require their configured audio service. No audio was sent. Choose the configured speech engine for a managed call, or use on-device dictation.",true);return;
        }
        if(eligibleShared) {
            if(!sharedTODAvailable()){showTurnStatus("Shared hosted call is not configured.",true);return;}
            if(activeCall||input.readOnly||capture||selectedFiles.length||readingFiles||activeSendingTurn()||pendingTextTurns.size||!sameStart()){showTurnStatus("Finish active recording before starting a shared call.",true);return;}
            if(!shareConsentCurrent()){
                if(!window.confirm("Use shared hosted voice for this signed-in session? Final spoken audio goes to Groq Whisper; the transcript and up to two recent exchanges go to the shared Qwen model. Completed text exchanges are saved privately in this account after the call; raw audio is not saved. Shared limits (up to 3 turns / 3 minutes) may end the call earlier. If you explicitly allowed continued audio, TOD keeps listening across chats and tabs until you mute or end it. Ordinary chat calls stop when you leave. No files or paid fallback."))return;
                if(!sameStart())return;
                sharedTODConsent={account:window.account,context:workspaceSessionContext};
            }
            if(!sameStart())return;
            if(sharedPublic||sharedGroqTTS){
                const choice=await new Promise(resolve=>{
                    const dialog=prefDialog("Choose spoken reply");
                    let done=false;
                    const finish=value=>{if(done)return;done=true;resolve(value);if(dialog.open)dialog.close();};
                    dialog.addEventListener("close",()=>finish(null),{once:true});
                    dialog.append(prefNode("p",window.mithiTTS?.selected(startThread==="dot"?window.prefs?.dotVoice:window.prefs?.voice)?"Device voice uses your selected Mithi Tiny voice pack. Speech is generated on this device.":"Device voice stays on this device and requires a compatible installed voice. No automatic alternative."));
                    dialog.append(prefButton("Device voice",()=>finish("device")));
                    if(sharedGroqTTS){
                        dialog.append(prefNode("p","Groq English recognizes and replies in English; Groq Arabic recognizes and replies in Arabic. Shared audio limits apply."));
                        const label=prefNode("label"), box=document.createElement("input");box.type="checkbox";
                        label.append(box,document.createTextNode(" If Groq audio fails, use a compatible on-device voice (no extra API request)."));
                        dialog.append(label);
                        dialog.append(prefButton("Groq English",()=>{deviceVoiceFallback=box.checked;finish("groq-en");}),prefButton("Groq Arabic",()=>{deviceVoiceFallback=box.checked;finish("groq-ar");}));
                    }
                    dialog.append(prefButton("Cancel",()=>finish(null)));
                });
                if(!choice||!sameStart()||activeCall||capture||assistantPaused)return;
                sharedReplyVoice=choice;
            }
            // Bind the shared call to a saved ordinary conversation before
            // opening the provider session. Preserve any unsent New Chat draft.
            if(startThread==="__draft__"){
                if(input.value){
                    input.dispatchEvent(new Event("input",{bubbles:true}));
                    try{
                        const key="assistant:"+(window.account?.storageKey||window.account?.email||"local")+":draft:__draft__";
                        if(JSON.parse(localStorage.getItem(key))!==input.value)throw Error();
                    }catch{showTurnStatus("Could not preserve your typed draft. Copy it before starting a call.",true);return;}
                }
                callOpen.dataset.connecting="true";
                try{
                    const {created,conversations}=await prefPost("/api/conversations",{action:"create",title:"Voice chat",space:"General"});
                    if(!sameStart()||activeCall)return;
                    threadListData=conversations;
                    const expectedEpoch=threadEpoch+1;
                    await switchThread(created.id);
                    if(threadEpoch!==expectedEpoch||activeThreadId!==created.id||activeCall||document.hidden||workspaceSessionBlocked||
                            startAccount!==window.account||startContext!==workspaceSessionContext||startGeneration!==assistantGeneration||
                            !sameCallProvider(selectedProvider,selectedCallProvider())||!window.sharedDemoSelected?.())return;
                    startThread=created.id;startEpoch=threadEpoch;
                }catch(error){showTurnStatus(error.message,true);return;}
                finally{delete callOpen.dataset.connecting;}
            }
            if(!sameStart()||!sharedTODAvailable())return;
            // Anchor the capture lifetime to consent, never a delayed response.
            sharedDeadline=performance.now()+180000;
            const attempt=pendingCallSetup={sharedId:sharedTODId(),controller:new AbortController(),
                context:workspaceSessionContext,account:window.account};
            callOpen.setAttribute("aria-busy","true");callOpen.setAttribute("aria-label","Cancel call setup");
            try{
                const response=await workspaceFetch(SHARED_TOD+"start",{method:"POST",signal:attempt.controller.signal,
                    headers:{"Content-Type":"application/json"},body:JSON.stringify({session:attempt.sharedId,consent:true,...(sharedPublic||sharedGroqTTS?{replyVoice:sharedReplyVoice}:{}),...(startThread!=="dot"?{threadId:startThread}:{})})});
                if(!response.ok)throw Error(sharedTODError(response.status));
                const data=await response.json();
                if(pendingCallSetup!==attempt||!sameStart()||assistantPaused||window.personalProvider||
                    attempt.account!==window.account||window.account?.sessionContext!==attempt.context)return;
                if(performance.now()>=sharedDeadline)throw Error("Shared call reached its time limit before microphone access.");
                if(data.session!==attempt.sharedId||data.seconds!==180||data.turns!==3||data.maxAudioSeconds!==20||(sharedPublic||sharedGroqTTS)&&data.replyVoice!==sharedReplyVoice||startThread!=="dot"&&data.threadId!==startThread)throw Error("Incomplete shared call setup.");
                sharedSession=attempt.sharedId;attempt.sharedId="";
            }catch(error){if(pendingCallSetup===attempt)showTurnStatus(error.message,true);return;}
            finally{clearCallSetup(attempt);}
        }
        if(window.sharedDemoSelected?.()&&!sharedSession){showTurnStatus("Shared call unavailable. No other speech provider will be used.",true);return;}
        if (!sharedSession && !tinyASR && !micConfig?.ready) {
            showTurnStatus(activeThreadId === "dot" && window.sharedVoiceConfigured?.() ?
                "Shared call is not available for this sign-in. Configure compatible speech to make a local call." : micDiagnostic.textContent, true);
            return;
        }
        if (activeCall || (!sharedSession&&!localToolPilot&&(input.disabled||!chatReady)) || input.readOnly || capture) {
            if(localToolPilot)endPrivateCalculator(localToolPilot.session,startGeneration);
            if(sharedSession)sharedTODControl("end",sharedSession);
            showTurnStatus("Call requires a ready microphone and chat. Finish any active recording or message first.", true);
            return;
        }
        if(tinyAuto){
            if(!tinyRemember||!window.publisherVoice?.enabled||!navigator.serviceWorker?.controller){showTurnStatus("Automatic private calls need the installed device language detector and retained models. No audio was sent.",true);return;}
            const check=pendingCallSetup={tinyAuto:true};
            callOpen.setAttribute("aria-busy","true");callOpen.setAttribute("aria-label","Cancel call setup");
            let available=false;
            try{available=await window.publisherVoice.have("lid");}
            catch{}finally{if(pendingCallSetup!==check)return;clearCallSetup(check);}
            if(!sameStart()||assistantPaused)return;
            if(!available){
                window.publisherVoice.dialog("lid",{enableAuto:true});
                showTurnStatus("Install the private language detector, then start the call again. No microphone was opened.");return;
            }
        }
        if(tinyASR && !localToolPilot){
            // This authorizes this call only. No reuse of the separate provider/audio consent.
            const keyNote=personalVoice?" Your existing selected chat and spoken-reply providers may charge under their own terms.":"";
            const modelNote=tinyAuto?"Automatic language detection is local; already installed language family only. This foreground-only call ends if you leave this view, another family must be installed, language is unclear, or the device cannot keep up. No model downloads during capture. " : window.publisherVoice?.enabled?"The selected installed model loads locally. If removed or evicted, reinstall explicitly in Voice settings; this call never downloads a new publisher pack.":tinyRemember
                ? "The selected 30–38 MiB language model is reused from this browser's cache when available. If evicted, it may download again during this call."
                : "The selected 30–38 MiB language model loads for one spoken turn at a time. It is not saved. Unmute after each turn to load it again.";
            if(!window.confirm("Use TinyASR on this device for this call? "+modelNote+" Microphone audio stays in this browser. At a pause, recognized text is sent to your configured chat for a reply, and reply text may go to your configured speech output. Completed text is saved in call history. No automatic speech-provider fallback."+keyNote))return;
            if(!sameStart())return;
        }else if(personalVoice){
            if(!personalVoiceConsentCurrent(selectedProvider)){
                if(!window.confirm("Use your three selected API connections for this voice call? Your microphone audio goes to the selected speech-to-text provider, each recognized spoken message and up to two recent question/reply pairs from this call only go to the selected chat provider, and its reply goes to the selected text-to-speech provider. Completed text is saved in your private call history in this conversation; raw audio and screen are not saved or sent to chat. You can say \"end the call\" or \"கால் கட் பண்ணு\" to end the call without another chat or speech request. If you explicitly allowed continued audio, TOD keeps listening across chats and tabs until you mute or end it. Ordinary chat calls stop when you leave. Your providers' own quotas or charges apply. No automatic provider fallback."))return;
                if(!sameStart())return;
                personalVoiceConsent={account:window.account,context:workspaceSessionContext,selection:selectedProvider};
            }
        } else if (!localToolPilot && !sharedSession && !allowTranscription()) return;
        if (activeThreadId === "__temp__") {
            showTurnStatus("Calls save a transcript. Leave temporary chat to start a call.", true);
            return;
        }
        // No background access before the first foreground device grant.
        const background = false;
        if (!sameStart()){if(sharedSession)sharedTODControl("end",sharedSession);if(localToolPilot)endPrivateCalculator(localToolPilot.session,startGeneration);return;}
        // Unlock one reusable output element during the tap, before any network wait.
        const player = new Audio();
        if(!localToolPilot){
            const silence = encodeWav({frames: 800, chunks: [new Float32Array(800)]});
            const silentURL = URL.createObjectURL(new Blob([silence], {type:"audio/wav"}));
            player.src = silentURL;
            player.play().catch(() => {}).finally(() => URL.revokeObjectURL(silentURL));
        }
        if (activeThreadId === "__draft__") {
            if (callOpen.dataset.connecting) return;
            if(personalVoice && input.value){
                // A new call gets its own saved ordinary conversation. Keep
                // the original unsent text in New chat, exactly as entered.
                input.dispatchEvent(new Event("input",{bubbles:true}));
                try{
                    if(!window.activeDraftStored?.())throw Error();
                }catch{
                    showTurnStatus("Could not preserve your typed draft. Send or copy it before starting a voice chat.",true);return;
                }
            }
            callOpen.dataset.connecting = "true";
            try {
                const {created, conversations} = await prefPost("/api/conversations", {
                    action:"create", title:"Voice chat", space:window.draftProject || "General", projectId:window.draftProjectId || undefined,
                });
                if (!sameStart() || activeCall) return;
                // Resolve the same title in the header and sidebar on the first render.
                threadListData = conversations;
                const expectedEpoch = threadEpoch + 1;
                await switchThread(created.id);
                if (threadEpoch !== expectedEpoch || activeCall || activeThreadId !== created.id || input.disabled || !chatReady || document.hidden || chatSurface.hidden || workspaceSessionBlocked) return;
            } catch (error) {
                showTurnStatus(error.message,true);
                return;
            } finally {
                delete callOpen.dataset.connecting;
            }
        }
        if(tinyASR && (!tinyCallSettingsMatch(tinySettings) || startAccount!==window.account || startContext!==workspaceSessionContext ||
            startGeneration!==assistantGeneration || !sameCallProvider(selectedProvider,selectedCallProvider()) || workspaceSessionBlocked ||
            document.hidden || chatSurface.hidden || assistantPaused || window.sharedDemoSelected?.() || tinyAuto&&sharedTODAvailable()))return;
        if(personalVoice && (startAccount!==window.account || startContext!==workspaceSessionContext ||
            startGeneration!==assistantGeneration || !sameCallProvider(selectedProvider,selectedCallProvider()) ||
            !personalVoiceThreadAllowed(activeThreadId) || document.hidden || workspaceSessionBlocked))return;
        stopReading();
        showTurnStatus("");
        const call = {
            player, background, continueAfterConnect, localToolPilot, tinyASR, tinyAuto, tinyLang, tinyRemember, tinyOwner:startAccount, tinyContext:startContext, sharedModeSelected, sharedTOD:sharedSession, sharedDeadline, sharedPublic, sharedReplyVoice, deviceVoiceFallback, owner:window.account?.storageKey, context:window.account?.sessionContext,
            generation:assistantGeneration, personalVoice, chatProvider:selectedProvider.name, chatRevision:selectedProvider.chat,
            sttRevision:selectedProvider.stt, ttsRevision:selectedProvider.tts, muted: false, minimized: false, queuedText: null, notice: "", startedAt: performance.now(),
            id: localToolPilot ? localToolPilot.session : sharedSession ? sharedSession.replace(/^(.{8})(.{4})(.{4})(.{4})(.{12})$/,"$1-$2-$3-$4-$5") : crypto.randomUUID(),
            threadId: activeThreadId, mode: activeThreadId === "dot" ? "dot" : "voice",
            lines: [], typedTurns: 0, completedVoiceTurns: [], sharedTurns:[], captions:tinyAuto||localToolPilot?true:undefined,
        };
        activeCall = call;
        if(!call.localToolPilot&&selectedDeviceMithi()&&(!call.sharedTOD||call.sharedReplyVoice==="device"))call.mithiStart={voice:voicePreference(),language:window.prefs?.speechLanguage||""};
        handleCallText = call.localToolPilot?privateCalculatorText:call.sharedTOD?()=>{showTurnStatus("End the shared voice call before sending typed chat.",true);return false;}:(turn)=>submitCallText(call,turn);
        syncDictationUI();
        if (call.mode !== "dot") profileOpen = false;
        syncCallSurface();
        callOpen.setAttribute("aria-label", "Active call");
        callOpen.title = "Active call";
        updateCallTime(call);
        call.timer = setInterval(() => {
            // Provider settings are mutable even without a view-change event.
            // Release microphone and in-flight work on revision change before
            // any subsequent utterance may be sent using a different key.
            if(!callOwnerCurrent(call)){endCall(false,false);return;}
            if(call.localToolPilot&&performance.now()>=call.localToolPilot.deadline){endCall(false);showTurnStatus("Private calculator call reached its time limit.");return;}
            if(call.sharedTOD&&performance.now()>=call.sharedDeadline){endSharedCallWithNotice(call,"Shared call reached its time limit.","time");return;}
            updateCallTime(call);
        }, 250);
        nextCallStep(call);
    }
    if (activeCall?.minimized) {
        activeCall.minimized = false;
        syncCallSurface();
    }
    if (activeCall) (activeCall.docked && !centerCallDock.hidden ? callMute : document.querySelector("#call-title")).focus();
});

// Hosted voice now uses the ordinary handset. The former More pilot
// controls intentionally no longer exist.
window.syncSharedTODEntry=()=>{};
const compactProfile = document.querySelector("#mobile-profile");
const profileDetails = document.querySelector("#profile-details");
compactProfile.addEventListener("close", () => {
    // A responsive handoff may already have moved the shared tab content,
    // and a delayed close event must not steal it from a reopened dialog.
    if (compactProfile.open) return;
    if (compactProfile.contains(profileDetails)) callContent.append(profileDetails);
    syncCallSurface();
});
compactProfile.addEventListener("click", event => {
    if (event.target === compactProfile || event.target.closest("#profile-details button:not([data-profile-tab])")) {
        compactProfile.close();
    }
});
function toggleProfile() {
    if (!todViewVisible()) return;
    if (mobileCall.matches || transcriptOpen) {
        compactProfile.querySelector(".assistant-dialog-actions").before(profileDetails);
        profileDetails.hidden = false;
        compactProfile.showModal();
        syncProfileToggle();
        return;
    }
    if (browserOpen) {
        closeBrowserPane();
        transcriptOpen = false;
        profileOpen = true;
    } else {
        profileOpen = !profileOpen;
    }
    syncCallSurface();
    // The same header Summary button opens and closes the desktop rail.
    // Move focus from the now-hidden center identity to that reachable toggle.
    if (profileOpen) document.querySelector("#profile-open").focus();
}
document.querySelector("#side-rail").addEventListener("keydown", event => {
    if (event.key === "Escape" && !event.defaultPrevented && profileOpen && !mobileCall.matches &&
        (dockedProfile.contains(event.target) || (!activeCall && callPanel.contains(event.target)))) {
        event.preventDefault();
        profileOpen = false;
        syncCallSurface();
        document.querySelector("#profile-open").focus();
    }
});

// A mobile Dot conversation has a quick path to a separate normal chat.
const dotNewChat = document.createElement("button");
dotNewChat.id = "dot-new-chat";
dotNewChat.className = "icon-btn";
dotNewChat.type = "button";
dotNewChat.setAttribute("aria-label", "New chat");
dotNewChat.title = "New chat";
dotNewChat.innerHTML = '<svg class="ui-icon" aria-hidden="true"><use href="#icon-newchat"/></svg>';
document.querySelector("#sidebar-toggle").after(dotNewChat);
dotNewChat.onclick = () => document.querySelector("#new-chat-btn").click();

document.querySelector("#profile-open").addEventListener("click", toggleProfile);
document.querySelector("#profile-identity").addEventListener("click", () => {
    toggleProfile();
    if (!compactProfile.open && profileOpen) document.querySelector("#profile-open").focus();
});
document.querySelector("#call-minimize").addEventListener("click", minimizeCall);
document.querySelector("#voice-open-chat").addEventListener("click", () => {
    if (activeCall?.mode !== "voice" || !mobileCall.matches) return;
    minimizeCall();
    if (!input.disabled && !input.readOnly) input.focus({preventScroll:true});
});
callRestore.addEventListener("click", () => {
    if (!activeCall) return;
    activeCall.minimized = false;
    // On narrow screens the transcript and full voice card are mutually
    // exclusive presentations. Keep recorded text, captions and call state;
    // close only the sheet so restored controls remain reachable.
    if(mobileCall.matches && activeCall.mode==="voice" && transcriptOpen){
        transcriptOpen=false;transcriptSession=null;
        document.body.classList.remove("rail-expanded");
    }
    syncCallSurface();
    document.querySelector("#call-title").focus();
});
document.querySelector("#call-end").addEventListener("click", () => endCall());
document.querySelector("#bar-end").addEventListener("click", () => endCall());
mobileCall.addEventListener("change", () => {
    if (!mobileCall.matches && compactProfile.open && !transcriptOpen && todViewVisible()) {
        profileOpen = true;
        compactProfile.close();
    } else if (mobileCall.matches && profileOpen) {
        const wasOpen = todViewVisible() && !browserOpen && !transcriptOpen;
        profileOpen = false;
        if (wasOpen && !compactProfile.open) {
            // Move the existing section, retaining selected tab and in-flight
            // load rather than closing Summary during idle/active resize.
            compactProfile.querySelector(".assistant-dialog-actions").before(profileDetails);
            profileDetails.hidden = false;
            compactProfile.showModal();
        }
    }
    syncCallSurface();
});
const grip = callPanel.querySelector(".call-identity");
function moveCard(x, y) {
    if (!activeCall || activeCall.minimized || mobileCall.matches || callPanel.hidden) return;
    const rect = callPanel.getBoundingClientRect();
    const bound = (v, max) => Math.max(8, Math.min(v, max - 8)) + "px";
    callPanel.style.left = bound(x, innerWidth - rect.width);
    callPanel.style.top = bound(y, innerHeight - rect.height);
}
// Arrow-key movement on the focused card title offers the same spatial
// adjustment without requiring a mouse. Home returns it to its default anchor.
const callTitle = document.querySelector("#call-title");
callTitle.addEventListener("keydown", event => {
    if (!activeCall || activeCall.minimized || mobileCall.matches) return;
    if (event.key === "Home") {
        callPanel.style.removeProperty("left");
        callPanel.style.removeProperty("top");
        event.preventDefault();
        return;
    }
    const vector = {ArrowLeft: [-1,0], ArrowRight: [1,0], ArrowUp: [0,-1], ArrowDown: [0,1]}[event.key];
    if (!vector) return;
    const rect = callPanel.getBoundingClientRect();
    const step = event.shiftKey ? 64 : 16;
    moveCard(rect.left + vector[0] * step, rect.top + vector[1] * step);
    event.preventDefault();
});
function nearCenterAvatar(call, x, y) {
    if (!canDockCall(call) || !centerIdentity.getClientRects().length ||
        getComputedStyle(centerIdentity).visibility === "hidden") return false;
    const r = centerIdentity.getBoundingClientRect(), margin = 28;
    const near = (px,py) => px >= r.left-margin && px <= r.right+margin &&
        py >= r.top-margin && py <= r.bottom+margin;
    const card = callPanel.getBoundingClientRect();
    return near(x,y) || near(card.left+card.width/2,card.top+card.height/2);
}
grip.addEventListener("pointerdown", event => {
    if (!activeCall || mobileCall.matches || event.target.closest("button") || event.button !== 0) return;
    const call = activeCall, original = floatingPlacement();
    const rect = callPanel.getBoundingClientRect();
    const dx = event.clientX - rect.left, dy = event.clientY - rect.top;
    const startX = event.clientX, startY = event.clientY;
    grip.setPointerCapture(event.pointerId);
    const matches = e => activeCall === call && e.pointerId === event.pointerId;
    const moved = e => Math.hypot(e.clientX-startX,e.clientY-startY) >= 8;
    const clear = () => {
        grip.onpointermove = grip.onpointerup = grip.onpointercancel = null;
        centerIdentityWrap.classList.remove("tod-dock-target");
    };
    grip.onpointermove = e => {
        if (!matches(e)) return;
        moveCard(e.clientX - dx, e.clientY - dy);
        centerIdentityWrap.classList.toggle("tod-dock-target", moved(e) && nearCenterAvatar(call,e.clientX,e.clientY));
    };
    grip.onpointerup = e => {
        const joining = matches(e) && moved(e) && nearCenterAvatar(call,e.clientX,e.clientY);
        clear();
        if (joining) dockCall(call,original);
    };
    grip.onpointercancel = clear;
    grip.onlostpointercapture = clear;
});
// The joined card's title and non-control background are also a direct
// drag surface. Once the pointer moves past the same 8px threshold used to
// join, expose the existing floating card and carry it with this pointer.
// Never re-create a call, change the timer, mute state or media device.
centerCallDock.addEventListener("pointerdown", event => {
    const call=activeCall;
    if (!call?.docked || !canDockCall(call) || event.button!==0 ||
        event.isPrimary===false || event.target.closest("button")) return;
    joinedDrag?.cancel();
    const initial=centerCallDock.getBoundingClientRect();
    const startX=event.clientX, startY=event.clientY;
    const dx=startX-initial.left, dy=startY-initial.top, pointer=event.pointerId;
    const controller=new AbortController();
    let detached=false;
    const cancel=()=>{
        if (joinedDrag?.cancel===cancel) joinedDrag=null;
        controller.abort();
        try {if(grip.hasPointerCapture(pointer))grip.releasePointerCapture(pointer);} catch {}
    };
    joinedDrag={call,cancel};
    const opts={capture:true,signal:controller.signal};
    window.addEventListener("pointermove", e=>{
        if(e.pointerId!==pointer)return;
        if(activeCall!==call || !callViewVisible(call) || call.minimized ||
            document.hidden || !desktopDock.matches) {cancel();return;}
        if(!detached) {
            if(Math.hypot(e.clientX-startX,e.clientY-startY)<8)return;
            if(!call.docked || !canDockCall(call)){cancel();return;}
            detached=true;
            undockCall(call,false);
            // The compact origin is hidden now. Transfer capture to the
            // visible floating grip so release outside it is still handled.
            try {grip.setPointerCapture(pointer);} catch {}
        }
        if(e.cancelable)e.preventDefault();
        moveCard(e.clientX-dx,e.clientY-dy);
    },opts);
    const finish=e=>{if(e.pointerId===pointer)cancel();};
    window.addEventListener("pointerup",finish,opts);
    window.addEventListener("pointercancel",finish,opts);
    window.addEventListener("blur",cancel,{signal:controller.signal});
    document.addEventListener("visibilitychange",()=>{
        if(document.hidden)cancel();
    },{signal:controller.signal});
});
function clampMovedCard() {
    if (!callPanel.style.left || callPanel.hidden || mobileCall.matches) return;
    const rect = callPanel.getBoundingClientRect();
    // Retain the user's exact inline floating placement unless the card is
    // actually outside its allowed viewport bounds. Reading a layout rect
    // and writing it back on every visibility/size change can quantize the
    // saved fractional position, even when no adjustment is necessary.
    const maxX = Math.max(8, innerWidth - rect.width - 8);
    const maxY = Math.max(8, innerHeight - rect.height - 8);
    const x = Math.max(8, Math.min(rect.left, maxX));
    const y = Math.max(8, Math.min(rect.top, maxY));
    if (Math.abs(x - rect.left) > .05 || Math.abs(y - rect.top) > .05) moveCard(x, y);
}
new ResizeObserver(clampMovedCard).observe(callPanel);
window.addEventListener("resize", () => {
    if (!activeCall) return;
    if (activeCall.docked && !desktopDock.matches) undockCall(activeCall);
    if (mobileCall.matches) {
        callPanel.style.removeProperty("left");
        callPanel.style.removeProperty("top");
    } else clampMovedCard();
    syncDockToggle(callViewVisible(activeCall) ? activeCall : null);
});
function toggleCallMute() {
    window.cancelSharedVoiceScope?.("tod");
    const call = activeCall;
    if (!call) return;
    call.muted = !call.muted;
    if(call.tinyASR && !call.muted)call.tinyLoadPermit=true;
    syncCallBadge();
    syncVoiceMonitor(call);
    if (call.muted) {
        closeTinyCallTurn(call);
        stopCallMic(call);
        call.recording = null;
        if(call.sharedTOD&&call.work){
            const work=call.work;call.work=null;work.abort?.abort();
            if(sharedTODSessionCurrent(call))sharedTODControl("cancel",call.sharedTOD,work.rid);
            stopReading();call.player?.pause();
        } else if((call.personalVoice || call.tinyASR) && call.work?.abort){
            // Muting a selected hosted microphone also cancels its unfinished
            // request; late transcript/model/audio must not start playback.
            interruptVoice(call);
            call.player?.pause();
        }
    }
    if (call.work) {
        syncMute(call);
    } else {
        nextCallStep(call);
    }
}
callMute.addEventListener("click", toggleCallMute);
barMute.addEventListener("click", toggleCallMute);
callManual.addEventListener("click", () => completeCallRecording(activeCall));
callRetry.addEventListener("click", () => {
    if (activeCall && callMediaAllowed(activeCall) && activeCall.phase === "Microphone unavailable" && !activeCall.muted && !activeCall.work) {
        if(activeCall.tinyASR)activeCall.tinyLoadPermit=true;
        activeCall.captureFault=null;
        activeCall.retries = 1;
        nextCallStep(activeCall);
    }
});
function closeCallViewPanels() {
    closeTaskHandoffReview();retireTranscriptHandoffCheck();++transcriptRevision;
    profileOpen = false;
    if (browserOpen) window.clearBrowserView?.();
    browserOpen = false;
    transcriptOpen = false;
    transcriptSession = null;
    transcriptMessagesEl.replaceChildren();
    downloadTranscript.hidden = true;
    if (compactProfile.open) compactProfile.close();
    document.body.classList.remove("rail-expanded");
    setCallOptionsExpanded(false);
    document.querySelector("#assistant-menu").open = false;
}
function suspendTODCall(call) {
    if (call.suspended) return;
    call.suspended = true;
    window.stopCallVideo?.();
    clearTimeout(call.retryTimer);
    closeTinyCallTurn(call);
    stopVoiceMonitor(call);
    stopCallMic(call);
    call.recording = null;
    if (call.sharedTOD && call.work) {
        const work=call.work;call.work=null;work.abort?.abort();
        if(sharedTODSessionCurrent(call))sharedTODControl("cancel",call.sharedTOD,work.rid);
        stopReading();
    } else if (call.work?.abort) interruptVoice(call);
    call.player?.pause();
    call.phase = "Suspended";
    call.notice = ""; // Do not carry an old status into the restored call.
    handleCallText = null;
    syncThinking();
    syncDictationUI();
}
function syncCallContext() {
    if(chatSurface.hidden||document.hidden)retireTaskHandoffTransfer();
    // A same-thread excursion through a non-chat view invalidates an
    // unconfirmed microphone setup, just like changing conversations.
    if ((chatSurface.hidden || document.hidden) && pendingCallSetup) clearCallSetup(pendingCallSetup);
    const call = activeCall;
    if (!todViewVisible() && (profileOpen || browserOpen || compactProfile.open)) closeCallViewPanels();
    if (chatSurface.hidden && transcriptOpen) closeCallViewPanels();
    if (call && !callOwnerCurrent(call)) {
        endCall(false, false);
        return;
    }
    if (call && (!callViewVisible(call) || document.hidden)) {
        if(call.tinyASR)call.tinyInterim="";
        closeCallViewPanels();
        if(call.tinyAuto || call.localToolPilot){
            endCall(false);
            if(!document.hidden)showTurnStatus("Private automatic call ended when leaving its foreground view. Tap Start to call again.");
        } else if (call.mode !== "dot" && (call.sharedTOD || call.personalVoice)) {
            endCall(false);
            showTurnStatus("Hosted call ended before leaving the foreground.");
        } else if (call.mode !== "dot" || !call.connected) {
            endCall(false);
        } else if (backgroundTOD(call)) {
            // Screen/camera sharing is always foreground-only. Another view's
            // composer is independent; keep only the explicitly allowed audio.
            window.stopCallVideo?.();
            if (!callViewVisible(call)) handleCallText = null;
            syncDictationUI();
        } else {
            suspendTODCall(call);
        }
    } else if (call) {
        if (call.suspended) {
            call.suspended = false;
            if (capture) cancelMic("", false);
        }
        handleCallText = call.localToolPilot?privateCalculatorText:call.sharedTOD?()=>{showTurnStatus("End the shared voice call before sending typed chat.",true);return false;}:turn=>submitCallText(call,turn);
        syncDictationUI();
        if (call.phase && call.phase !== "Suspended") showCall(call,call.phase,call.phaseDetail);
        // A failed connected microphone remains actionable in the owning
        // view; navigation must not automatically re-open it behind the HUD.
        if(call.phase !== "Microphone unavailable") nextCallStep(call);
    }
    syncThinking();
    syncCallSurface();
}
document.addEventListener("visibilitychange", syncCallContext);
document.addEventListener("visibilitychange",()=>{
    if(document.hidden){closeTaskHandoffReview();retireTranscriptHandoffCheck();retireTaskHandoffTransfer();}
});
document.addEventListener("keydown", event => {
    if (!backgroundTOD(activeCall) || !event.altKey || !event.shiftKey ||
        event.ctrlKey || event.metaKey || event.repeat || event.isComposing) return;
    if (event.code === "KeyE") { event.preventDefault(); endCall(callViewVisible(activeCall)); }
    if (event.code === "KeyM") {
        event.preventDefault();
        if (!activeCall.muted) toggleCallMute(); // Never turn capture back on from an unrelated page.
    }
});
window.addEventListener("threadchange", () => {
    closeTaskHandoffReview();retireTranscriptHandoffCheck();retireTaskHandoffTransfer();
    const call = activeCall;
    if (call && call.threadId !== activeThreadId && call.mode === "dot" && call.queuedText) {
        displacedCallDrafts.set(callDraftKey(call.threadId), call.queuedText);
        call.queuedText = null;
    }
    if (transcriptOpen) closeCallViewPanels();
    syncCallContext();
    const key = callDraftKey(activeThreadId), displaced = displacedCallDrafts.get(key);
    if (displaced) {
        displacedCallDrafts.delete(key);
        restoreQueuedCallDraft(displaced);
    }
    if (activeCall?.queuedText && !pendingTextTurns.has(activeCall.queuedText.id)) {
        activeCall.queuedText = null;
    }
});
// Full-page views can change without threadchange. Observe the actual chat
// container instead of guessing every current/future workspace destination.
new MutationObserver(syncCallContext).observe(chatSurface,{attributes:true,attributeFilter:["hidden"]});
callPanel.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && mobileCall.matches && activeCall) {
        event.preventDefault();
        minimizeCall();
    }
});
// A workspace-account change is not permission to capture or issue a
// cancel against the new account. Retire only this old shared mode locally.
window.addEventListener("storage",event=>{
    if(event.key!=="chattpg-workspace-changed")return;
    closeTaskHandoffReview();retireTranscriptHandoffCheck();
    if(taskHandoffTransfer){taskHandoffTransfer.controller.abort();taskHandoffTransfer=null;}
    endedAwayNotice=null;
    syncCallBadge();
    sharedTODConsent=null;
    personalVoiceConsent=null;
    if(pendingCallSetup)clearCallSetup(pendingCallSetup,false);
    if(activeCall?.sharedTOD || activeCall?.personalVoice || activeCall?.localToolPilot)endCall(false,false,false);
});
window.addEventListener("pagehide", () => {
    closeTaskHandoffReview();retireTranscriptHandoffCheck();
    if(taskHandoffTransfer){taskHandoffTransfer.controller.abort();taskHandoffTransfer=null;}
    if(pendingCallSetup?.sharedId || pendingCallSetup?.localId)clearCallSetup(pendingCallSetup);
    endCall(false); displacedCallDrafts.clear();
});

function audioGuidance() {
    const platform = navigator.userAgentData?.platform || navigator.platform;
    if (/Windows|Win32/i.test(platform)) {
        return "Choose your speaker or Bluetooth device in Windows Settings → System → Sound → Output.";
    }
    if (/iPhone|iPad/i.test(platform) || (platform === "MacIntel" && navigator.maxTouchPoints > 1)) {
        return "Choose your speaker or Bluetooth device in the audio controls in Control Center.";
    }
    if (/Android/i.test(platform) || /Android/i.test(navigator.userAgent)) {
        return "Choose your Bluetooth device in Android Settings → Connected devices, or use the system media output controls.";
    }
    if (/Mac/i.test(platform)) {
        return "Choose your device in System Settings → Sound → Output.";
    }
    return "Choose your speaker or Bluetooth device in your system sound settings.";
}

function setAudioHint(button, visible) {
    const hint = document.getElementById(button.dataset.audio);
    if (visible) {
        hint.textContent = audioGuidance();
    }
    hint.hidden = !visible;
    button.setAttribute("aria-expanded", String(visible));
}

document.querySelectorAll("[data-audio]").forEach((button) => {
    button.addEventListener("click", () => setAudioHint(button, button.getAttribute("aria-expanded") === "false"));
});

const themeChoices = document.querySelectorAll("[data-theme-choice]");
const themeKey = "local-assistant-theme:" + (window.account?.storageKey || window.account?.email || "local");

function applyTheme(choice, {persistAccount=true}={}) {
    if(window.chatTPGAppearance)window.chatTPGAppearance.paint(choice);
    else {
        document.documentElement.dataset.theme = choice;
        const themeColor=document.querySelector('meta[name="theme-color"]');
        if(themeColor)themeColor.content=choice==="black"?"#000000":choice==="dark"?"#12151a":"#ffffff";
    }
    for (const button of themeChoices) {
        button.setAttribute("aria-pressed", String(button.dataset.themeChoice === choice));
    }
    if(persistAccount)try {
        localStorage.setItem(themeKey, choice);
    } catch {
        // The current page still uses the theme if storage is unavailable.
    }
}

let savedAccountTheme;
try {savedAccountTheme=localStorage.getItem(themeKey);} catch {}
const validTheme = value => ["light", "dark", "black", "system"].includes(value);
// Migrate only this authenticated workspace's existing local, non-default
// appearance scalar, if no explicit same-browser choice already exists.
// Never enumerate other accounts' storage or silently change server prefs.
if(window.chatTPGAppearance&&!window.chatTPGAppearance.get()&&
   ["dark","black","system"].includes(savedAccountTheme)) window.chatTPGAppearance.choose(savedAccountTheme);
const sharedTheme=window.chatTPGAppearance?.get();
let savedTheme=validTheme(sharedTheme)?sharedTheme:savedAccountTheme;
applyTheme(validTheme(savedTheme)?savedTheme:"light", {persistAccount:!validTheme(sharedTheme)});

for (const button of themeChoices) {
    button.addEventListener("click", () => { const theme=button.dataset.themeChoice; if(window.prefsReady) void savePreferences({theme,background:"",foreground:""}).catch(()=>{}); else {window.chatTPGAppearance?.choose(theme);applyTheme(theme);} });
}
