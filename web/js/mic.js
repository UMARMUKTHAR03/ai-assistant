"use strict";

const mic = document.querySelector("#mic");
const micDiagnostic = document.querySelector("#mic-diagnostic");
const micStatus = document.querySelector("#mic-status");
const dictationBar = document.querySelector("#dictation-bar");
const dictationWave = document.querySelector("#dictation-wave");
const dictationPreviewState = document.querySelector("#dictation-preview-state");
const dictationCancel = document.querySelector("#dictation-cancel");
const dictationConfirm = document.querySelector("#dictation-confirm");
const MIC_SAMPLE_RATE = 16_000;
const CHUNK_SOFT_FRAMES = 18 * MIC_SAMPLE_RATE;
const CHUNK_HARD_FRAMES = 25 * MIC_SAMPLE_RATE;
const SILENCE_FLUSH_FRAMES = Math.round(0.4 * MIC_SAMPLE_RATE);
const LIVE_PHRASE_FRAMES = Math.round(1.25 * MIC_SAMPLE_RATE);
const LIVE_SILENCE_FRAMES = Math.round(0.65 * MIC_SAMPLE_RATE);
const PREVIEW_WINDOW_FRAMES = Math.round(6.5 * MIC_SAMPLE_RATE);
const PREVIEW_INTERVAL_MS = 1600;
// Own-key live text is a sequence of committed chunks, not duplicate
// speculative preview + final requests. One cloud request at a time.
const PERSONAL_LIVE_FRAMES = 6 * MIC_SAMPLE_RATE;
const DICTATION_PREVIEW_TIMEOUT_MS = 18000;
const DICTATION_CHUNK_TIMEOUT_MS = 45000;
const DICTATION_FINISH_TIMEOUT_MS = 60000;
const OWNER_SPEECH = "/api/shared-free-voice/";
const OWNER_SPEECH_TIMEOUT_MS = 24000;
const OWNER_LANGUAGES = new Set(["auto","ar","en","es","fr","hi","ja","ta","te","zh"]);
const MIN_DICTATION_PEAK = 64 / 32768;
const WAVE_BARS = 48;
const AudioContextClass = window.AudioContext || window.webkitAudioContext;
const micSupported = Boolean(navigator.mediaDevices?.getUserMedia && AudioContextClass && window.AudioWorkletNode);
let micConfig;
let capture = null;
let cloudApproved = false;
let personalAudioApproval = null;
const personalSTT = () => window.personalSpeech?.stt || null;
// Consent is tab-memory only, bound to the current authenticated workspace
// session and audio route. A different account/session or newly enabled live
// uploads requires explicit consent again. Never write authorization to storage.
let sharedDictationApproval = null;
function approveSharedDictation(route, live) {
    const account = window.account;
    const context = workspaceSessionContext;
    if (account && context && !workspaceSessionBlocked && !window.personalProvider && !personalSTT() &&
        sharedDictationApproval?.account === account && sharedDictationApproval.context === context &&
        sharedDictationApproval.route === route && (!live || sharedDictationApproval.live)) return true;
    const liveDetail = live ? (route === "owner"
        ? "One completed short phrase is sent to Groq while recording, then only the remaining audio when you choose Stop. Audio is not sent twice."
        : "Short live audio clips and the final recording are sent to Groq.")
        : "Only the final audio on Stop is sent to Groq.";
    const approved = window.confirm("Use shared free Groq dictation in this tab? " + liveDetail +
        " At 60 seconds the microphone stops; choose Stop to transcribe or Cancel. Shared usage limits apply. No paid fallback. Declining uses no Groq; if you selected Shared demo, no other provider is used.");
    if (!approved || window.account !== account || workspaceSessionContext !== context ||
        workspaceSessionBlocked || window.personalProvider || personalSTT()) return false;
    if (account && context) sharedDictationApproval = {account, context, route, live};
    return true;
}
// Own-key live dictation commits bounded, non-overlapping audio chunks.
// No cloud preview is dispatched in addition to those same samples.
const normalChatDictation = () => activeThreadId !== "dot" && !document.querySelector(".chat")?.hidden;
const sharedDictationAvailable = () => Boolean(!personalSTT() && micConfig?.sharedFreeDictation && normalChatDictation() && !micConfig.cloud);
const ownerDictationConfigured = () => Boolean(micConfig?.sharedSpeechPilotConfigured && window.account &&
    workspaceSessionContext && !window.personalProvider && !personalSTT() && !workspaceSessionBlocked);
const liveDictationAvailable = () => Boolean(capture?.tiny || (capture?.audioRevision ? capture.audioPreview :
    capture?.ownerShared || capture?.sharedFree || (micConfig?.ready && !micConfig.cloud)));
const livePreference = () => window.prefs?.liveTranscript !== false;
const dictationContextCurrent = (session, reviewing=false) => (reviewing ? capture===null : capture===session) && session.ownerAccount===window.account &&
    session.ownerContext===workspaceSessionContext && (!session.ownerAccount || session.ownerContext===window.account?.sessionContext) &&
    session.ownerThread===activeThreadId && session.ownerEpoch===threadEpoch &&
    session.ownerGeneration===assistantGeneration && !workspaceSessionBlocked &&
    session.providerRevision===(window.personalProvider?.revision||null) &&
    session.providerName===(window.personalProvider?.provider||null) &&
    session.sharedMode===Boolean(window.sharedDemoSelected?.()) &&
    session.audioRevision===(personalSTT()?.revision||null) && session.audioProvider===(personalSTT()?.provider||null) &&
    !assistantPaused && !document.hidden && !document.querySelector(".chat")?.hidden;
const ownerDictationCurrent = session => dictationContextCurrent(session) && !window.personalProvider && !personalSTT();
async function verifyDictationContext(session,signal,reviewing=false) {
    if(!dictationContextCurrent(session,reviewing)||signal.aborted)return false;
    if(!session.ownerAccount)return !session.ownerContext; // local single-user, no account cookie
    if(!session.ownerContext)return false; // reject malformed authenticated context
    try {
        // Local/default-on and legacy previews also need a current-cookie
        // check before visible text, not merely the static old page context.
        const data=await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store"},
            5000,signal,"Dictation session could not be confirmed.");
        return data?.ok===true&&dictationContextCurrent(session,reviewing)&&!signal.aborted;
    }catch{return false;}
}
const ownerSpeechId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
function ownerPreviewConsent() {
    return approveSharedDictation("owner", true);
}
async function ownerSpeechEligible(session, signal) {
    try {
        const data=await boundedDictationRequest(OWNER_SPEECH+"status",{method:"POST"},
            5000,signal,"Shared speech eligibility could not be confirmed.");
        if(session.checkingSpeech)session.sharedPrefixAvailable=data?.livePrefixAvailable===true;
        return ownerDictationCurrent(session)&&!signal.aborted&&data?.available===true&&
            data.transcription===true&&data.reviewedText===true;
    } catch {return false;}
}
async function ownerDictationRequest(session,wav,signal) {
    const rid=ownerSpeechId();
    const same=()=>ownerDictationCurrent(session)&&!signal.aborted;
    try {
        if(!same())throw new DOMException("Dictation cancelled.","AbortError");
        const data=await boundedDictationRequest(OWNER_SPEECH+"transcribe",{
            method:"POST",headers:{"Content-Type":"audio/wav","X-Shared-Voice-Request":rid,
                "X-Shared-Voice-Consent":"1","X-Speech-Language":OWNER_LANGUAGES.has(session.language)?session.language:"auto"},
            body:wav,
        },OWNER_SPEECH_TIMEOUT_MS,signal,"Shared transcription timed out.");
        if(!same())throw new DOMException("Dictation cancelled.","AbortError");
        // The actual HttpOnly cookie may have changed without a storage event.
        // Recheck the current exact owner before displaying any model text.
        if(!await ownerSpeechEligible(session,signal)){
            if(same())cancelMic("Shared speech sign-in could not be confirmed. No transcript shown.",false);
            throw new DOMException("Dictation cancelled.","AbortError");
        }
        if(!same())throw new DOMException("Dictation cancelled.","AbortError");
        if(data?.outcome==="transcript" && (data.model!=="whisper-large-v3" ||
            typeof data.text!=="string" || !data.text.trim() || data.text.length>2000 ||
            /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/.test(data.text) || /[\uD800-\uDFFF]/u.test(data.text)))
            throw Error("Invalid shared transcript.");
        if(!["transcript","no-speech","no-signal"].includes(data?.outcome))throw Error("Invalid shared transcript.");
        return data;
    } catch(error) {
        // Cancel the exact scoped request, never dispatch another provider.
        // The server also refuses a changed cookie/session; no quota refund.
        if(session.ownerAccount===window.account && session.ownerContext===workspaceSessionContext &&
            session.ownerContext===window.account?.sessionContext && !workspaceSessionBlocked&&!window.personalProvider)
            workspaceFetch(OWNER_SPEECH+"cancel",{method:"POST",headers:{"X-Shared-Voice-Request":rid}}).catch(()=>{});
        if(signal.aborted||!ownerDictationCurrent(session))throw new DOMException("Dictation cancelled.","AbortError");
        const message=error.status===429?"Shared speech limit reached. No automatic retry or fallback.":
            "Shared speech did not complete. No automatic retry or fallback.";
        throw Object.assign(Error(message),{status:error.status});
    }
}
function dictationProviderHeaders(session) {
    return {...voiceHeaders(), "X-Speech-Language": session.language,
        ...(session.sharedFree ? {"X-Workspace-Dictation":"groq-free-v1"} : {}),
        ...(session.audioRevision ? {"X-Oxygen-Audio-STT":session.audioRevision} : {})};
}
function consentSharedDictation() {
    return approveSharedDictation("legacy", livePreference());
}
const callOwnsMicrophone = () => Boolean(handleCallText || (typeof activeCall !== "undefined" && activeCall && !activeCall.suspended));
const otherCaptureOwnsMicrophone = () => callOwnsMicrophone() || Boolean(window.skydiveMicActive?.() || window.sharedVoiceBusy?.());
const voiceClips = [];

function voiceHeaders() {
    return {
        ...window.providerHeaders(),
        "Content-Type": "audio/wav",
        "X-Speech-Language": (window.prefs?.speechLanguage || "").split("-")[0],
    };
}

function allowTranscription(session = null, live = false) {
    if (session?.audioRevision) {
        const stt=personalSTT();
        if (!stt || stt.revision!==session.audioRevision || stt.provider!==session.audioProvider ||
            !dictationContextCurrent(session)) return false;
        if (personalAudioApproval?.revision===session.audioRevision &&
            personalAudioApproval.account===session.ownerAccount && personalAudioApproval.context===session.ownerContext &&
            (!live || personalAudioApproval.live)) return true;
        const provider=({groq:"Groq",openai:"OpenAI",gemini:"Google Gemini"})[stt.provider] || "your selected API provider";
        const message=live ? "Send recorded speech in short consecutive chunks as you speak, without sending the same audio again, to " : "Send your recorded speech to ";
        if (!window.confirm(message+provider+" using your own API key? Your provider’s usage limits and charges may apply. This choice applies to this tab and selected speech provider.")) return false;
        if (!dictationContextCurrent(session)) return false;
        personalAudioApproval={revision:session.audioRevision,account:session.ownerAccount,context:session.ownerContext,live};
        return true;
    }
    // Never submit an old recording history clip to a newly selected own-key route.
    if (personalSTT()) return false;
    if (!micConfig?.cloud || cloudApproved) return true;
    cloudApproved = window.confirm("Send your voice audio to OpenAI for transcription while using this tab?");
    return cloudApproved;
}

function rememberClip(wav, session) {
    if (activeThreadId === "__temp__" || session.ownerShared || session.audioRevision) return null;
    const clip = { wav, at: new Date(), text: "", sharedFree:session.sharedFree, language:session.language };
    voiceClips.unshift(clip);
    voiceClips.length = Math.min(voiceClips.length, 5);
    return clip;
}

// Short-lived clips never enter browser storage. Retry and playback are
// available only in the current tab and never submit the resulting text.
window.showVoiceHistory = function() {
    const dialog = document.createElement("dialog");
    dialog.id = "voice-history";
    dialog.className = "settings-dialog";
    dialog.setAttribute("aria-label", "Recording history");
    const cleanup = new AbortController();
    const urls = [];
    function button(parent, label, fn) {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = label;
        b.addEventListener("click", fn);
        parent.append(b);
        return b;
    }
    button(dialog, "Close", () => dialog.close());
    const title = document.createElement("h2");
    title.textContent = "Recording history";
    dialog.append(title);
    const note = document.createElement("p");
    note.textContent = voiceClips.length ? "Last five dictation clips from this tab. Reloading clears them." : "No recent dictation clips.";
    dialog.append(note);
    for (const clip of voiceClips) {
        const row = document.createElement("article");
        const audio = document.createElement("audio");
        audio.controls = true;
        audio.src = URL.createObjectURL(new Blob([clip.wav], {type:"audio/wav"}));
        urls.push(audio.src);
        const detail = document.createElement("p");
        detail.textContent = clip.text || "No transcript yet.";
        row.append(clip.at.toLocaleTimeString(), audio, detail);
        const retry = button(row, "Retry transcription", async () => {
            if (clip.sharedFree) {
                if (!sharedDictationAvailable()) {detail.textContent="Shared free dictation is not available in this view.";return;}
                if (!consentSharedDictation()) return;
            } else if (!allowTranscription()) return;
            retry.disabled = true;
            detail.textContent = "Transcribing…";
            try {
                const data = await request("/api/transcribe", { method:"POST", headers:dictationProviderHeaders(clip),
                    body:clip.wav, signal:cleanup.signal });
                clip.text = data.text || "";
                detail.textContent = clip.text || "No speech detected.";
            } catch (error) {
                detail.textContent = error.message;
            } finally {
                retry.disabled = false;
            }
        });
        button(row, "Delete", () => {
            audio.pause();
            URL.revokeObjectURL(audio.src);
            voiceClips.splice(voiceClips.indexOf(clip),1);
            row.remove();
            if (!voiceClips.length) dialog.close();
        });
        dialog.append(row);
    }
    dialog.addEventListener("close", () => {
        cleanup.abort();
        dialog.querySelectorAll("audio").forEach(a => a.pause());
        urls.forEach(url => URL.revokeObjectURL(url));
        dialog.remove();
    }, {once:true});
    document.body.append(dialog);
    dialog.showModal();
};

function showMicError(message = "") {
    micStatus.textContent = message;
    micStatus.classList.toggle("error", Boolean(message));
    if(typeof autoQuotaAction==="function")autoQuotaAction(message);
}
function showMicNotice(message = "") {
    micStatus.textContent = message;
    micStatus.classList.remove("error");
}
// Explicit on-device speech choice. It is independent of the chat/TTS provider.
// A selected but unavailable local recognizer fails closed; never choose cloud STT for it.
window.tinyAsrSelected=()=>window.prefs?.sttEngine==="tinyasr";
window.tinyAsrLanguage=()=>typeof window.prefs?.tinyAsrLanguage==="string"?window.prefs.tinyAsrLanguage:"";
const tinyAsrRevision="c2e03f26442ab2e4b9e14c3919a85eede2f86d84";
const tinyAsrCatalogDigest="f12060d5e8a2e2fb7e8adc8697b2a7be064518d6e6587e5eb5395a3309a5cc9a";
let tinyAsrCatalogMemo=null;
window.getTinyAsrCatalog=async(signal)=>{
    if(signal?.aborted)throw Error("Speech setup cancelled.");
    if(tinyAsrCatalogMemo)return tinyAsrCatalogMemo;
    const ctrl=new AbortController();
    const stop=()=>ctrl.abort();
    if(signal?.aborted)stop();
    signal?.addEventListener("abort",stop,{once:true});
    const timer=setTimeout(stop,10000);
    let reader;
    try{
        const r=await fetch("/tinyasr/catalog.json",{method:"GET",mode:"same-origin",credentials:"omit",redirect:"error",referrerPolicy:"no-referrer",cache:"no-store",signal:ctrl.signal});
        if(!r.ok||r.redirected||!r.body)throw Error();
        reader=r.body.getReader();const bytes=new Uint8Array(65536);let size=0;
        while(true){const v=await reader.read();if(v.done)break;if(!v.value?.length||size+v.value.length>bytes.length)throw Error();bytes.set(v.value,size);size+=v.value.length;}
        const payload=bytes.subarray(0,size);
        const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",payload)),v=>v.toString(16).padStart(2,"0")).join("");
        if(digest!==tinyAsrCatalogDigest||ctrl.signal.aborted)throw Error();
        const c=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(payload));
        const codes=c?.languageToPack,keys=codes&&typeof codes==="object"?Object.keys(codes):[];
        if(c.upstream!==tinyAsrRevision||Array.isArray(codes)||!keys.length||keys.length>150||
           keys.some(k=>!/^[\p{L}\p{N}_-]{2,28}$/u.test(k)||typeof codes[k]!=="string"||!Object.hasOwn(c?.assets||{},codes[k])))throw Error();
        Object.freeze(c.languageToPack);for(const entry of Object.values(c.assets))Object.freeze(entry);Object.freeze(c.assets);
        return tinyAsrCatalogMemo=Object.freeze(c);
    }catch{throw Error("On-device speech model catalog unavailable. No other speech service will be used.");}
    finally {clearTimeout(timer);signal?.removeEventListener("abort",stop);if(reader){try{await reader.cancel();}catch{}reader.releaseLock();}}
};
// Dedicated worker session, shared by dictation / explicitly opted-in call and Sky Dive surfaces.
// No capture, preferences, provider calls, or consent is implicit here.
let tinyAsrLease=null;
window.openTinyAsrSession=async({lang,mode="stream",onPreview=()=>{},onError=()=>{},isCurrent=()=>true,abortSignal,rememberModel=false,autoScope=false}={})=>{
    if(tinyAsrLease)throw Error("Another on-device speech session is active.");
    if(!["file","stream"].includes(mode))throw Error("Unknown on-device speech operation.");
    const retained=rememberModel===true&&window.prefs?.tinyAsrRememberModel===true;
    const selected=()=>((autoScope&&window.tinyAsrAutoSelected?.())||(!autoScope&&window.tinyAsrSelected()&&window.tinyAsrLanguage()===lang))&&
        (window.prefs?.tinyAsrRememberModel===true)===retained;
    const allowed=()=>{try{return !abortSignal?.aborted&&selected()&&isCurrent();}catch{return false;}};
    if(!allowed())throw Error("On-device speech selection or session changed.");
    const lease={};tinyAsrLease=lease;
    const ctrl=new AbortController();
    let worker,watchdog,initTimer,ackTimer,finishTimer,closed=false,started=false,ending=false,finishSent=false,inflight=false;
    let count=0,queued=0,pending=[],committed="",tail="",writing=false;
    const drainWaiters=[];
    function deferred(){let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});void promise.catch(()=>{});return {promise,resolve,reject};}
    const ready=deferred(),done=deferred();
    function cleanup(){
        if(closed)return;closed=true;
        clearInterval(watchdog);clearTimeout(initTimer);clearTimeout(ackTimer);clearTimeout(finishTimer);
        abortSignal?.removeEventListener("abort",abortSession);ctrl.abort();
        worker?.terminate();worker=null;pending=[];queued=0;committed=tail="";
        if(tinyAsrLease===lease)tinyAsrLease=null;
    }
    function fail(message,notify=true){
        if(closed)return;
        const err=Error(message||"On-device transcription failed. No audio was uploaded.");
        cleanup();ready.reject(err);done.reject(err);for(const waiter of drainWaiters.splice(0))waiter.reject(err);
        if(notify)try{onError(err.message);}catch{}
    }
    function abortSession(){fail("On-device transcription cancelled. No audio was uploaded.",false);}
    abortSignal?.addEventListener("abort",abortSession,{once:true});
    function check(){
        if(closed)return false;
        if(!allowed()){fail("On-device speech session changed. No audio was uploaded.");return false;}return true;
    }
    watchdog=setInterval(check,250);
    initTimer=setTimeout(()=>fail("On-device speech setup timed out. No audio was uploaded."),60000);
    function words(value,spaced){
        if(!Array.isArray(value)||value.length>1250)throw Error("Unexpected transcript");
        let out="";
        for(const w of value){
            if(typeof w?.text!=="string"||w.text.length>300||/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/.test(w.text)||/[\uD800-\uDFFF]/u.test(w.text))throw Error("Unexpected transcript word");
            if((out||spaced)&&!w.join&&!/^\s/.test(w.text))out+=" ";
            out+=w.text;if(out.length>5000)throw Error("Transcript too long");
        }return out;
    }
    function apply(events){
        if(!Array.isArray(events)||events.length>128)throw Error("Unexpected transcription response");
        for(const e of events){
            if(e?.type==="commit"){committed+=words(e.words,!!committed);tail="";}
            else if(e?.type==="replace"){committed=words(e.words,false);tail="";}
            else if(e?.type==="partial"){const head=words(e.open,!!committed);tail=head+words(e.tail,!!(committed||head));}
            else if(e?.type!=="eou")throw Error("Unexpected event type");
            if(committed.length+tail.length>5000)throw Error("Transcript too long");
        }
        if(events.length&&mode==="stream")onPreview((committed+tail).trim());
    }
    function pump(){
        if(!started||!check()||inflight)return;
        if(queued>=3200||((ending||writing)&&queued)){
            const n=Math.min(queued,16000),pcm=new Float32Array(n);let off=0;
            while(off<n){const chunk=pending[0],k=Math.min(chunk.length,n-off);pcm.set(chunk.subarray(0,k),off);off+=k;
                if(k===chunk.length)pending.shift();else pending[0]=chunk.subarray(k);}
            queued-=n;inflight=true;ackTimer=setTimeout(()=>fail("Speech processing could not keep up. No audio was uploaded."),20000);
            try{worker.postMessage({op:"pcm",pcm},[pcm.buffer]);}catch{fail();}
            return;
        }
        if(!queued){for(const waiter of drainWaiters.splice(0))waiter.resolve();}
        if(ending&&!queued&&!finishSent){
            finishSent=true;try{worker.postMessage({op:"finish"});}catch{fail();}
        }
    }
    function enqueue(pcm){
        if(!started||!check()||ending||!(pcm instanceof Float32Array)||!pcm.length)return false;
        if(count+pcm.length>60*16000||queued+pcm.length>32000){fail("On-device speech limit reached or this device could not keep up. No audio was uploaded.");return false;}
        for(const v of pcm)if(!Number.isFinite(v)||Math.abs(v)>1){fail("Invalid audio input. No audio was uploaded.");return false;}
        pending.push(pcm.slice());queued+=pcm.length;count+=pcm.length;pump();return !closed;
    }
    try{
        if(window.publisherVoice?.enabled&&!await window.publisherVoice.have("asr",lang))throw Error("Install the selected public language pack in Settings → Voice first.");
        if(!check())throw Error("On-device speech setup cancelled.");
        const c=await window.getTinyAsrCatalog(ctrl.signal);
        if(!check())throw Error("On-device speech session changed.");
        if(!Object.hasOwn(c.languageToPack,lang))throw Error("Choose a supported on-device speech language in Voice settings.");
        if(!window.isSecureContext||typeof Worker!=="function")throw Error("On-device speech needs a supported secure browser.");
        if(!window.publisherVoice?.enabled&&retained&&window.prepareTinyAsrOfflineWorker){
            try{await window.prepareTinyAsrOfflineWorker(ctrl.signal);}catch{}
            if(!check())throw Error("Speech setup cancelled.");
        }
        worker=new Worker("/tinyasr/worker.js");
        worker.onerror=()=>fail();worker.onmessageerror=()=>fail();
        worker.onmessage=({data:m})=>{
            if(!check())return;
            try{
                if(m?.type==="initialized"&&!started&&m.lang===lang&&m.mode===mode){started=true;clearTimeout(initTimer);ready.resolve();}
                else if(m?.type==="events"&&(inflight||finishSent)){apply(m.events);inflight=false;clearTimeout(ackTimer);pump();}
                else if(m?.type==="finished"&&finishSent&&!inflight&&!queued&&m.frames===count){const text=committed.trim();cleanup();done.resolve(text);}
                else fail("On-device transcription failed. No other speech service was used.");
            }catch{fail("On-device transcription returned an invalid result. No audio was uploaded.");}
        };
        worker.postMessage({op:"start",lang,mode,rememberModel:retained&&!window.publisherVoice?.enabled});
        await ready.promise;
        if(!check())throw Error("On-device speech session changed.");
    }catch(e){fail(e?.message||"Could not prepare on-device speech.",false);throw e;}
    return {
        push(pcm){if(writing){fail("Overlapping speech input.");return false;}return enqueue(pcm);},
        async write(pcm){
            if(writing||queued||inflight||ending||!check()||!(pcm instanceof Float32Array)||pcm.length+count>60*16000)throw Error("On-device transcription stream unavailable or limit reached.");
            writing=true;
            try{for(let i=0;i<pcm.length;i+=16000){
                    const waiter=deferred();drainWaiters.push(waiter);
                    if(!enqueue(pcm.subarray(i,Math.min(i+16000,pcm.length))))throw Error("On-device transcription stopped.");
                    await waiter.promise;if(!check())throw Error("Speech session changed.");
                }
            }finally{writing=false;}
        },
        finish(){
            if(writing){fail("Cannot finish during a speech write.");return done.promise;}
            if(check()&&!ending){ending=true;finishTimer=setTimeout(()=>fail("On-device transcription timed out. No audio was uploaded."),45000);pump();}
            return done.promise;
        },
        cancel:abortSession
    };
};

function showPreviewIssue(session, message, seconds=0) {
    if (capture !== session || !session.liveEnabled) return;
    session.previewIssue = message;
    // Keep the preview cooldown even across off/on; Stop stays available.
    if (seconds) session.previewRetryAt = performance.now()+seconds*1000;
    showMicNotice(message);
    syncDictationUI();
}

function syncDictationUI() {
    const active = capture !== null;
    const transcribing = capture?.phase === "transcribing";
    const ready = Boolean(chatReady && canStartWorkspaceCapture() && (window.tinyAsrSelected() || window.tinyAsrAutoSelected?.() || micConfig?.ready || sharedDictationAvailable() || ownerDictationConfigured()) && micSupported);
    dictationBar.hidden = !active;
    mic.hidden = active || window.prefs?.dictation === false;
    // A stopped recording no longer has a waveform. Keep one genuine
    // processing status and Cancel available until the bounded final arrives.
    dictationBar.classList.toggle("has-live-preview", Boolean(capture?.liveEnabled || transcribing));
    dictationWave.hidden = !active || transcribing || capture?.phase==="held";
    dictationWave.setAttribute("aria-pressed", String(Boolean(capture?.liveEnabled && !transcribing)));
    dictationWave.setAttribute("aria-disabled", String(capture?.phase !== "recording" || !liveDictationAvailable()));
    if (dictationPreviewState) {
        // The waveform gets the entire available row while recording.
        // Only genuine processing / capped states need a visible label.
        dictationPreviewState.hidden = !active || !(transcribing || capture?.phase === "held");
        dictationPreviewState.textContent = transcribing ? "Transcribing…" :
            capture?.phase === "held" ? (capture.ownUploadBlocked ? "Keep recognized text" : "Stop to transcribe") : "";
    }
    const hint = capture?.phase === "starting" ? "Waiting for microphone permission"
        : !liveDictationAvailable() ? "Recording waveform. Stop to transcribe."
        : capture?.liveEnabled ? "Recording waveform. Pause live transcript"
        : "Recording waveform. Enable live transcript";
    dictationWave.setAttribute("aria-label", hint);
    dictationWave.title = hint;
    dictationConfirm.setAttribute("aria-label", capture?.ownUploadBlocked ? "Keep recognized transcript" : "Stop recording and transcribe");
    dictationConfirm.hidden = !active || transcribing;
    mic.disabled = !ready || active || otherCaptureOwnsMicrophone();
    dictationCancel.disabled = !active;
    dictationConfirm.disabled = !["recording","held"].includes(capture?.phase);
    if (typeof resizeComposer === "function") resizeComposer();
    if (typeof syncSendButton === "function") syncSendButton();
}

function setCapture(session) {
    capture = session;
    syncDictationUI();
}

function drawWaveform(levels) {
    if (!dictationWave) {
        return;
    }
    const rect = dictationWave.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.max(120, Math.round((rect.width || 240) * dpr));
    const height = Math.max(24, Math.round((rect.height || 34) * dpr));
    if (dictationWave.width !== width || dictationWave.height !== height) {
        dictationWave.width = width;
        dictationWave.height = height;
    }
    const ctx = dictationWave.getContext("2d");
    if (!ctx) {
        return;
    }
    ctx.clearRect(0, 0, width, height);
    const color = getComputedStyle(dictationWave).color || "#176054";
    ctx.fillStyle = color;
    const count = levels.length;
    const step = width / count;
    const gap = Math.min(step * 0.45, 3 * dpr);
    const barWidth = Math.max(0.5, step - gap);
    const mid = height / 2;
    for (let i = 0; i < count; i++) {
        const amp = Math.max(0.08, Math.min(1, levels[i]));
        const barHeight = Math.max(3 * dpr, amp * (height - 4 * dpr));
        const x = i * step + gap / 2;
        const y = mid - barHeight / 2;
        ctx.beginPath();
        if (ctx.roundRect) {
            ctx.roundRect(x, y, barWidth, barHeight, barWidth / 2);
        } else {
            ctx.rect(x, y, barWidth, barHeight);
        }
        ctx.fill();
    }
}

// Capturing a live stream does not prove its PCM is flowing. Browsers may
// grant a muted track or interrupt the Web Audio graph (e.g. another call).
// Treat empty callbacks differently from ordinary silent audio; never lower
// the speech threshold or automatically reacquire another microphone.
const MIC_CAPTURE_START_MS = 5000;
const MIC_CAPTURE_STALL_MS = 5000;
const MIC_CAPTURE_STATE_GRACE_MS = 2500;
function micCaptureError(reason) {
    const messages = {
        muted: "Microphone input is muted or interrupted. Close other apps or calls using the microphone, then retry.",
        context: "Browser audio is interrupted. Close other apps or calls using the microphone, then retry.",
        stalled: "No audio data reached the microphone recorder. Check the input device and browser, then retry.",
        ended: "Microphone disconnected. Check your input device, then retry.",
        setup: "Microphone audio setup timed out. Close other apps or calls using the microphone, then retry.",
    };
    const error = new Error(messages[reason] || messages.stalled);
    error.name = "MicCaptureError";
    return error;
}
function micCaptureMessage(error) {
    return error?.name === "MicCaptureError" ? error.message : "";
}
function releaseMic(session) {
    const cleanup = session.micCleanup;
    session.micCleanup = null;
    // Detach ownership first. Cleanup is idempotent even when a native device
    // is already gone or the browser has closed its audio context.
    const {stream, source, node, context} = session;
    session.stream = session.source = session.node = session.context = null;
    try { cleanup?.(); } catch {}
    closeMicResources(stream,source,node,context);
}
function closeMicResources(stream,source,node,context) {
    for (const track of stream?.getTracks() || []) { try { track.stop(); } catch {} }
    try { source?.disconnect?.(); } catch {}
    if (node) {
        node.port.onmessage = null;
        try { node.port.close(); } catch {}
        try { node.disconnect(); } catch {}
    }
    if (context && context.state !== "closed") {
        try { Promise.resolve(context.close()).catch(() => {}); } catch {}
    }
}

async function openMicrophone(session, current, onSamples, onEnded, {requireSelectedDevice = false, verifyGrant = null} = {}) {
    let context;
    try { context = new AudioContextClass({sampleRate:MIC_SAMPLE_RATE}); }
    catch { context = new AudioContextClass(); }
    session.context = context;
    const control = new AbortController();
    const owns = () => session.context === context && !control.signal.aborted && current();
    const cancelled = () => new DOMException("Microphone setup canceled.", "AbortError");
    const deferred = () => {
        let resolve, reject;
        const promise = new Promise((a,b) => {resolve=a;reject=b;});
        void promise.catch(() => {});
        return {promise,resolve,reject};
    };
    const stopped = deferred(), setupDeadline = deferred(), firstPCM = deferred();
    let setupTimer, firstTimer, healthTimer, stream, track, source, node, ready = false,
        hasFrames = false, lastFrameAt = 0, badSince = null;
    const listeners = [];
    function watch(target, name, handler) {
        target.addEventListener?.(name, handler);
        listeners.push(() => target.removeEventListener?.(name, handler));
    }
    function cleanupOperation() {
        if (control.signal.aborted) return;
        control.abort();
        clearTimeout(setupTimer);
        clearTimeout(firstTimer);
        clearInterval(healthTimer);
        for (const remove of listeners) remove();
        stopped.reject(cancelled());
    }
    session.micCleanup = cleanupOperation;
    function retireIfUnowned() {
        if (owns()) return false;
        // Release only this operation. A stale timer never clears a newer
        // device stored in a reused session object, but must still stop its
        // own old track/graph and settle the pending first-PCM promise.
        if (!control.signal.aborted) {
            if (session.context === context) releaseMic(session);
            else {
                cleanupOperation();
                closeMicResources(stream,source,node,context);
            }
        }
        return true;
    }
    function healthReason() {
        if (track?.readyState === "ended") return "ended";
        if (track?.muted === true || track?.enabled === false) return "muted";
        if (context.state !== "running") return "context";
        return "";
    }
    function failed(reason) {
        if (retireIfUnowned()) return;
        const error = micCaptureError(reason);
        if (!ready) { firstPCM.reject(error); return; }
        releaseMic(session);
        // Health faults are terminal for this explicit capture; no automatic
        // getUserMedia retry, provider fallback, or stale PCM callback.
        onEnded(error);
    }
    function healthCheck() {
        if (retireIfUnowned() || !ready) return;
        const reason = healthReason(), now = performance.now();
        if (reason) {
            badSince ??= now;
            if (reason === "ended" || now-badSince >= MIC_CAPTURE_STATE_GRACE_MS) failed(reason);
        } else {
            badSince = null;
            if (now-lastFrameAt >= MIC_CAPTURE_STALL_MS) failed("stalled");
        }
    }
    try {
        const permission = navigator.mediaDevices.getUserMedia({ audio: {
            echoCancellation: true,
            noiseSuppression: true,
            deviceId: window.prefs?.microphone ? (requireSelectedDevice ? {exact: window.prefs.microphone} : {ideal: window.prefs.microphone}) : undefined,
        } }).then((grantedStream) => {
            if (!owns()) {
                grantedStream.getTracks().forEach((track) => track.stop());
                throw cancelled();
            }
            stream = session.stream = grantedStream;
            track = stream.getAudioTracks()[0];
            if (!track || track.readyState === "ended") throw micCaptureError("ended");
            // Do not count the browser's native permission prompt against the
            // audio setup deadline. Cancel still releases a late grant.
            setupTimer = setTimeout(() => setupDeadline.reject(micCaptureError(healthReason() || "setup")), MIC_CAPTURE_START_MS);
            // Check exact ownership as soon as a track exists, including while
            // post-grant verification and first PCM are still pending.
            healthTimer = setInterval(healthCheck, 500);
        });
        const setup = Promise.all([context.resume(), permission, context.audioWorklet.addModule("/mic-capture.js")]);
        await Promise.race([setup, setupDeadline.promise, stopped.promise]);
        clearTimeout(setupTimer);
        if (!owns()) throw cancelled();
        // A permission prompt can outlive the signed-in cookie. A TinyASR
        // caller still supplies a fresh-account gate before any PCM callback.
        if (verifyGrant) {
            let confirmed = false;
            try { confirmed = await Promise.race([verifyGrant(), stopped.promise]); } catch {}
            if (!confirmed || !owns()) throw new Error("Microphone account could not be confirmed after permission.");
        }
        track = session.stream.getAudioTracks()[0];
        if (!track || track.readyState === "ended") throw micCaptureError("ended");
        node = new AudioWorkletNode(context, "mic-capture", {
            channelCount: 1, channelCountMode: "explicit",
        });
        session.node = node;
        // Some mobile browsers ignore the requested 16 kHz context sample rate.
        // Resample continuously including the fractional remainder.
        const rate = context.sampleRate || MIC_SAMPLE_RATE, ratio = rate / MIC_SAMPLE_RATE;
        let phase = 0, sum = 0, weight = 0;
        node.port.onmessage = ({data}) => {
            if (retireIfUnowned() || !(data instanceof Float32Array) || !data.length || healthReason()) return;
            if (!data.every(Number.isFinite)) return;
            lastFrameAt = performance.now();
            badSince = null;
            if (!hasFrames) {
                // A single valid frame proves the graph is delivering PCM;
                // quiet PCM is valid. No samples enter the recognizer until
                // the caller's UI and session have completed setup.
                hasFrames = true;
                firstPCM.resolve();
                return;
            }
            if (!ready) return;
            if (rate === MIC_SAMPLE_RATE) return onSamples(data);
            const converted = [];
            for (const sample of data) {
                let remaining = 1;
                while (remaining > 1e-8) {
                    const part = Math.min(remaining, ratio - phase);
                    sum += sample * part;
                    weight += part;
                    phase += part;
                    remaining -= part;
                    if (phase >= ratio - 1e-8) {
                        converted.push(sum / weight);
                        phase = sum = weight = 0;
                    }
                }
            }
            if (converted.length) onSamples(Float32Array.from(converted));
        };
        watch(track, "ended", () => failed("ended"));
        watch(track, "mute", healthCheck);
        watch(track, "unmute", healthCheck);
        watch(context, "statechange", healthCheck);
        watch(node, "processorerror", () => failed("stalled"));
        source = session.source = context.createMediaStreamSource(stream);
        source.connect(node).connect(context.destination);
        firstTimer = setTimeout(() => failed(healthReason() || "stalled"), MIC_CAPTURE_START_MS);
        await Promise.race([firstPCM.promise, stopped.promise]);
        clearTimeout(firstTimer);
        if (!owns()) throw cancelled();
        const reason = healthReason();
        if (reason) throw micCaptureError(reason);
        ready = true;
        return track;
    } catch (error) {
        // A released older setup must not stop a successor using a different
        // device/session. Its delayed native grant is independently stopped.
        if (session.context === context) releaseMic(session);
        else if (!control.signal.aborted) {
            cleanupOperation();
            closeMicResources(stream,source,node,context);
        }
        throw error;
    }
}

function encodeWav(session, frames = session.frames, startFrame = session.frames - frames) {
    const data = new DataView(new ArrayBuffer(44 + frames * 2));
    for (const [offset, text] of [[0, "RIFF"], [8, "WAVEfmt "], [36, "data"]]) {
        for (let i = 0; i < text.length; i++) {
            data.setUint8(offset + i, text.charCodeAt(i));
        }
    }
    data.setUint32(4, data.byteLength - 8, true);
    data.setUint32(16, 16, true);
    data.setUint16(20, 1, true);
    data.setUint16(22, 1, true);
    data.setUint32(24, MIC_SAMPLE_RATE, true);
    data.setUint32(28, MIC_SAMPLE_RATE * 2, true);
    data.setUint16(32, 2, true);
    data.setUint16(34, 16, true);
    data.setUint32(40, frames * 2, true);
    let offset = 44;
    let skip = startFrame;
    for (const chunk of session.chunks) {
        if (skip >= chunk.length) {
            skip -= chunk.length;
            continue;
        }
        const take = Math.min(chunk.length, skip + (data.byteLength - offset) / 2);
        for (const sample of chunk.subarray(skip, take)) {
            const value = Math.max(-1, Math.min(1, sample));
            data.setInt16(offset, value < 0 ? value * 32768 : value * 32767, true);
            offset += 2;
        }
        skip = 0;
        if (offset === data.byteLength) break;
    }
    return data.buffer;
}

function transcribeRecording(recording, signal, {localDiagnostic = false} = {}) {
    const body = encodeWav(recording);
    recording.chunks = [];
    return request("/api/transcribe", {
        method: "POST",
        headers: {...voiceHeaders(),
            "X-Speech-Language": recording.language ?? (window.prefs?.speechLanguage || "").split("-")[0],
            ...(localDiagnostic ? {"X-Skydive-Local-Diagnostic": "1"} : {})},
        body,
        signal,
    });
}

function joinDraftParts(base, parts) {
    let out = base || "";
    for (const part of parts) {
        const cleaned = (part || "").trim();
        if (!cleaned) {
            continue;
        }
        const sep = out && !/\s$/.test(out) ? " " : "";
        out += sep + cleaned;
    }
    return out;
}

function dictationDraftChanged(session) {
    return session.edited || input.value !== session.appliedDraft;
}

function writeDictationDraft(session, draft) {
    session.appliedDraft = draft;
    input.value = draft;
    resizeComposer();
    syncSendButton();
}

function revertDictationDraft(session) {
    if (!dictationDraftChanged(session)) writeDictationDraft(session, session.baseDraft);
}

function renderDictationDraft(session) {
    // While Stop resolves the final chunk, the committed text is still
    // private to this session until the last account/context verification.
    // A bounded auto-held microphone is already OFF; locally decoded partial
    // text may still appear after the exact account check. No final or server
    // preview is published in held/transcribing state; Stop commits the draft.
    const autoHeld=session.autoTiny&&session.phase==="held"&&session.tinyEngine&&tinyCurrent(session);
    if (capture !== session || (session.phase !== "recording"&&!autoHeld) || !session.liveEnabled || dictationDraftChanged(session)) {
        return;
    }
    const draft = joinDraftParts(session.baseDraft, [...session.segments, ...session.previewParts, session.livePreview]);
    if (draft.length <= input.maxLength) {
        writeDictationDraft(session, draft);
    }
}

function abortLivePreview(session) {
    session.previewAbort?.abort();
    session.previewAbort = null;
    session.previewPending = false;
    session.previewRevision++;
}

// Guard both the actual network fetch and the waiting UI. An interrupted
// response cannot keep a stopped recording stuck forever, and late replies
// belong only to their original recording.
function boundedDictationRequest(path, options, timeout, parentSignal, label) {
    const controller = new AbortController();
    let timer, onAbort;
    const bounded = new Promise((resolve, reject) => {
        const abort = () => {
            controller.abort();
            reject(new DOMException("Dictation cancelled.", "AbortError"));
        };
        onAbort = abort;
        if (parentSignal.aborted) return abort();
        parentSignal.addEventListener("abort", onAbort, {once:true});
        timer = setTimeout(() => {
            controller.abort();
            reject(new Error(label));
        }, timeout);
        Promise.resolve().then(() => request(path, {...options, signal:controller.signal})).then(resolve, reject);
    });
    return bounded.finally(() => {
        clearTimeout(timer);
        parentSignal.removeEventListener("abort", onAbort);
    });
}

async function enqueueLivePreview(session) {
    if (session.ownerShared || session.audioRevision || !dictationContextCurrent(session) || session.phase !== "recording" || !session.liveEnabled || session.previewPending ||
        session.pendingChunks || dictationDraftChanged(session) || (session.previewRetryAt || 0)>performance.now()) {
        return;
    }
    const startFrame = session.previewOffset;
    const windowFrames = session.sharedFree ? 6*MIC_SAMPLE_RATE : PREVIEW_WINDOW_FRAMES;
    const sliceFrames = Math.min(session.frames-startFrame, windowFrames);
    if (sliceFrames < MIC_SAMPLE_RATE*0.5 || session.chunkPeak < MIN_DICTATION_PEAK) return;
    // Each full preview window is retained as provisional text; later
    // previews revise only the current window, not the entire transcript.
    // Final transcription still consumes the original recording exactly once.
    const wav = encodeWav(session, sliceFrames, startFrame);
    const index = session.chunkIndex;
    session.previewPending = true;
    syncDictationUI();
    session.lastPreviewAt = performance.now();
    const revision = session.previewRevision;
    const controller = new AbortController();
    session.previewAbort = controller;
    try {
        const data = await boundedDictationRequest("/api/transcribe/preview", {
                method: "POST", headers: dictationProviderHeaders(session), body: wav,
            }, DICTATION_PREVIEW_TIMEOUT_MS, controller.signal, "Live transcription timed out.");
        if(data.outcome==="transcript"&&!await verifyDictationContext(session,controller.signal)){
            if(capture===session&&!controller.signal.aborted)cancelMic("Dictation sign-in could not be confirmed. No transcript shown.",false);
            return;
        }
        if (capture === session && session.phase === "recording" && session.liveEnabled && revision === session.previewRevision && index === session.chunkIndex &&
            ["transcript","no-speech","no-signal"].includes(data.outcome)) {
            const text = data.outcome === "transcript" && typeof data.text === "string" ? data.text.trim() : "";
            session.livePreview = text;
            if (sliceFrames === windowFrames) {
                if (text) session.previewParts.push(text);
                session.previewOffset += sliceFrames;
                session.livePreview = "";
            }
            session.previewIssue = "";
            showMicNotice(text ? "" : "No words recognized yet. Stop for the final transcript.");
            renderDictationDraft(session);
        } else if (capture === session && session.liveEnabled && revision===session.previewRevision &&
                ["preview-slow","preview-skipped","preview-unavailable"].includes(data.outcome)) {
            showPreviewIssue(session, "Live draft delayed. Stop to transcribe your recording.", 2);
        }
    } catch (error) {
        if (!controller.signal.aborted && capture===session && revision===session.previewRevision) {
            const wait = Number.isInteger(error.retryAfter) ? error.retryAfter : error.status===429 ? 60 : 5;
            showPreviewIssue(session, error.status===429 ? "Live draft quota reached. Stop to finalize; shared limits apply."
                : "Live draft unavailable right now. Stop to transcribe your recording.", wait);
        }
    } finally {
        if (session.previewAbort === controller) {
            session.previewAbort = null;
            session.previewPending = false;
            if(capture===session)syncDictationUI();
        }
    }
}

function scheduleDictationPreview(session) {
    if(session.ownerShared){
        // One committed prefix only. Reserve at most two requests per recording,
        // with no overlapping samples or retries. Wait for a pause (or six seconds).
        if(session.phase==="recording"&&session.liveEnabled&&session.ownerPreviewApproved&&!session.ownerPreviewUsed&&
            !session.pendingChunks&&!session.ownUploadBlocked&&!dictationDraftChanged(session)&&session.chunkPeak>=MIN_DICTATION_PEAK&&
            (session.frames>=PERSONAL_LIVE_FRAMES||(session.frames>=LIVE_PHRASE_FRAMES&&session.silenceFrames>=LIVE_SILENCE_FRAMES))){
            session.ownerPreviewUsed=true;enqueueDictationChunk(session,false);
        }
        return;
    }
    if(session.audioRevision){
        // A live phrase and its final Stop transcript are the same provider
        // response. Do not submit a second request over its audio.
        if(session.phase==="recording" && session.liveEnabled && !session.pendingChunks &&
            !session.ownUploadBlocked && session.chunkPeak>=MIN_DICTATION_PEAK &&
            (session.frames>=PERSONAL_LIVE_FRAMES || (session.frames>=LIVE_PHRASE_FRAMES &&
                session.silenceFrames>=LIVE_SILENCE_FRAMES)))enqueueDictationChunk(session,false);
        return;
    }
    if(session.previewPending)return;
    void enqueueLivePreview(session);
}

function enqueueDictationChunk(session, finalFlush = false) {
    if((session.audioRevision||session.ownerShared) && session.ownUploadBlocked){
        session.chunks=[];session.frames=0;session.chunkPeak=0;return;
    }
    if (!session.frames || (!finalFlush && session.frames < MIC_SAMPLE_RATE * 0.25)) {
        if (finalFlush) {
            session.chunks = [];
            session.frames = 0;
        }
        return;
    }
    const peak = session.chunkPeak;
    const chunkSession = { chunks: session.chunks, frames: session.frames };
    session.chunks = [];
    session.frames = 0;
    session.chunkPeak = 0;
    if (peak < MIN_DICTATION_PEAK) {
        return;
    }
    session.anySignal = true;
    session.chunkIndex++;
    abortLivePreview(session);
    session.livePreview = "";
    session.previewParts = [];
    session.previewOffset = 0;
    session.pendingChunks++;
    if((session.audioRevision||session.ownerShared) && session.phase==="recording" && session.liveEnabled)showMicNotice("Transcribing words…");
    const wav = encodeWav(chunkSession, chunkSession.frames);
    chunkSession.chunks = [];
    const clip = rememberClip(wav, session);
    if (clip) session.clips.push(clip);
    session.queue = session.queue.then(async () => {
        if((session.audioRevision||session.ownerShared) && session.ownUploadBlocked)return;
        if (!dictationContextCurrent(session)) {
            if (capture===session) cancelMic("Dictation provider or account changed. No recording was sent.",false);
            return;
        }
        const data = session.ownerShared ? await ownerDictationRequest(session,wav,session.abort.signal) :
            await boundedDictationRequest("/api/transcribe", {
                method:"POST",headers:dictationProviderHeaders(session),body:wav,
            }, DICTATION_CHUNK_TIMEOUT_MS,session.abort.signal,"Transcription timed out. Try a shorter recording.");
        if (capture !== session) {
            return;
        }
        if(!session.ownerShared && data.outcome==="transcript" && !await verifyDictationContext(session,session.abort.signal)){
            if(capture===session&&!session.abort.signal.aborted)cancelMic("Dictation sign-in could not be confirmed. No transcript shown.",false);
            return;
        }
        if (data.outcome === "transcript" && typeof data.text === "string" && data.text.trim()) {
            if (clip) clip.text = data.text.trim();
            session.segments.push(data.text.trim());
            if(session.ownerShared&&!finalFlush)session.ownerPartial=data.text.trim();
            if((session.audioRevision||session.ownerShared) && session.phase==="recording")showMicNotice("");
            renderDictationDraft(session);
        } else if (data.outcome === "transcript" && typeof data.text !== "string" ||
                session.audioRevision && !["transcript","no-speech","no-signal"].includes(data.outcome)) {
            throw new Error(session.audioRevision ? "Selected speech provider returned an invalid transcript." : "Whisper returned an invalid transcript.");
        } else if((session.audioRevision||session.ownerShared) && session.phase==="recording") {
            if(session.ownerShared)session.chunkError="No words recognized in the first audio segment.";
            showMicNotice("No words recognized yet. Stop to finish remaining audio.");
        }
    }).catch(error => {
        if (capture !== session) return;
        session.chunkError = error.message;
        if(session.audioRevision||session.ownerShared){
            // An unsuccessful cloud chunk cannot be reconstructed from a
            // later transcript. Stop automatic uploads, keep only recognized
            // text, and let Stop finish the editable, explicitly partial draft.
            session.ownUploadBlocked=true;
            if(session.phase==="recording"){
                session.phase="held";
                releaseMic(session);
                syncDictationUI();
            }
        }
        showMicError(session.chunkError);
    }).finally(() => { session.pendingChunks--; });
}

function cancelMic(errorMessage = "", focus = true) {
    if (!capture) {
        return;
    }
    const session = capture;
    if(session.tiny)closeTinyCapture(session);
    session.abort.abort();
    abortLivePreview(session);
    releaseMic(session);
    revertDictationDraft(session);
    session.chunks = [];
    session.segments = [];
    session.livePreview = "";
    session.previewParts = [];
    clearTimeout(session.finishTimer);clearTimeout(session.ownerTimer);clearTimeout(session.ownerHoldTimer);
    // Cancel discards this recording's temporary history, including chunks
    // committed while live preview was active.
    for (const clip of session.clips) {
        const index = voiceClips.indexOf(clip);
        if (index >= 0) voiceClips.splice(index,1);
    }
    session.clips.length=0;
    setCapture(null);
    showMicError(errorMessage);
    if (typeof resizeComposer === "function") {
        resizeComposer();
    }
    if (typeof syncSendButton === "function") {
        syncSendButton();
    }
    if (focus) input.focus({preventScroll:true});
}

function holdOwnerRecording(session) {
    if(capture!==session||!(session.ownerShared||session.sharedFree))return;
    if(session.phase==="starting" || session.phase==="recording"&&!session.totalFrames){
        cancelMic("Recording limit reached without usable audio. No final recording was sent.",false);return;
    }
    if(session.phase!=="recording")return;
    clearTimeout(session.ownerTimer);
    session.phase="held";
    releaseMic(session);
    showMicNotice("Recording limit reached. Microphone is off. Choose Stop to send the final recording or Cancel.");
    syncDictationUI();
    // Consent only authorizes a final upload on explicit Stop. Auto-discard
    // if the user never confirms, including stalled/quiet input devices.
    session.ownerHoldTimer=setTimeout(()=>{
        if(capture===session&&session.phase==="held")cancelMic("Recording discarded. No final recording was sent.",false);
    },20000);
}

function closeTinyCapture(s){
    if(s.autoTiny)autoClear(s);
    clearTimeout(s.tinyPreviewTimer);s.tinyEngine?.cancel();s.tinyEngine=null;
    s.tinyLatest="";
}
function tinyStopCapture(s,message){
    if(capture===s)cancelMic(message??"On-device dictation stopped. No audio was uploaded.",false);
}
function tinyCurrent(s){
    return dictationContextCurrent(s)&&(s.autoTiny?window.tinyAsrAutoSelected?.():window.tinyAsrSelected()&&window.tinyAsrLanguage()===s.tinyLang)&&
        (window.prefs?.tinyAsrRememberModel===true)===s.tinyRemember;
}
function askTinyPreview(s){
    const previewPhase=()=>s.phase==="recording"||s.autoTiny&&s.phase==="held"&&s.tinyEngine;
    if(s.tinyChecking||s.tinyPreviewTimer||!s.liveEnabled||!previewPhase()||dictationDraftChanged(s))return;
    s.tinyPreviewTimer=setTimeout(async()=>{
        s.tinyPreviewTimer=null;
        if(!tinyCurrent(s)||!previewPhase()||!s.liveEnabled||dictationDraftChanged(s))return;
        s.tinyChecking=true;
        try{
            if(!await verifyDictationContext(s,s.abort.signal)){tinyStopCapture(s,"Dictation session could not be confirmed.");return;}
            if(tinyCurrent(s)&&previewPhase()&&s.liveEnabled&&!dictationDraftChanged(s)){
                s.livePreview=s.tinyLatest;renderDictationDraft(s);
            }
        }finally{s.tinyChecking=false;}
    },350);
}
function tinyHold(s){
    if(capture!==s)return;
    if(s.phase!=="recording"){tinyStopCapture(s);return;}
    clearTimeout(s.ownerTimer);releaseMic(s);s.phase="held";syncDictationUI();
    showMicNotice("60-second limit. Mic off. Choose Stop or Cancel.");
    s.ownerHoldTimer=setTimeout(()=>tinyStopCapture(s,s.autoTiny?"Microphone was paused at the local limit. The unconfirmed recording was discarded. Tap to retry; no audio was uploaded.":undefined),20000);
}
function tinySamples(s,data){
    if(!tinyCurrent(s)){tinyStopCapture(s);return;}
    const n=Math.min(data.length,60*MIC_SAMPLE_RATE-s.totalFrames);
    if(n){
        const part=data.subarray(0,n);
        if(!s.tinyEngine.push(part)){tinyStopCapture(s,"On-device speech could not keep up. No audio was uploaded.");return;}
        s.totalFrames+=n;let peak=0;
        for(const v of part)peak=Math.max(peak,Math.abs(v));
        if(peak>MIN_DICTATION_PEAK)s.anySignal=true;
        if(performance.now()-s.meterUpdated>60){s.meterUpdated=performance.now();s.levels.shift();s.levels.push(Math.max(.08,Math.min(1,peak*3)));drawWaveform(s.levels);}
    }
    if(s.totalFrames===60*MIC_SAMPLE_RATE)tinyHold(s);
}
async function beginTinyCapture(s){
    try {
        const detail=s.tinyRemember?"If supported, this browser retains one verified model pack for reuse, not recordings.":"No model cache was requested.";
        if(!window.confirm((window.publisherVoice?.enabled?"Use TinyASR on this device? Load the previously installed selected model before opening the microphone; no new publisher download. Your recorded audio stays on this device. ":"Use TinyASR on this device? Download the selected language model (about 30–38 MiB) before the microphone opens. Your recorded audio stays on this device. ")+detail+" Stop keeps an editable draft; it does not send. Recognition may be inaccurate.")){tinyStopCapture(s,"");return;}
        if(!tinyCurrent(s)){tinyStopCapture(s);return;}
        showMicNotice("Preparing on-device speech recognition. Microphone is off.");
        const engine=await window.openTinyAsrSession({lang:s.tinyLang,rememberModel:s.tinyRemember,abortSignal:s.abort.signal,
            isCurrent:()=>tinyCurrent(s),onError:message=>tinyStopCapture(s,message),onPreview:text=>{if(tinyCurrent(s)){s.tinyLatest=text;askTinyPreview(s);}}});
        if(!tinyCurrent(s)){engine.cancel();tinyStopCapture(s);return;}s.tinyEngine=engine;
        if(!await verifyDictationContext(s,s.abort.signal)||!tinyCurrent(s)){tinyStopCapture(s);return;}
        s.ownerTimer=setTimeout(()=>tinyHold(s),60000);showMicNotice("");
        await openMicrophone(s,()=>tinyCurrent(s),data=>{if(tinyCurrent(s)&&s.phase==="recording")tinySamples(s,data);},
            (error)=>tinyStopCapture(s,(micCaptureMessage(error) || "Microphone disconnected.")+" No audio was uploaded."),{verifyGrant:()=>verifyDictationContext(s,s.abort.signal)});
        // The physical permission prompt can outlive the verified cookie.
        // The capture callback discards all arriving PCM while phase=starting.
        if(!tinyCurrent(s)||!await verifyDictationContext(s,s.abort.signal)||!tinyCurrent(s)){
            tinyStopCapture(s,"Dictation session could not be confirmed. No audio was uploaded.");return;
        }
        s.phase="recording";syncDictationUI();
    } catch(e){tinyStopCapture(s,typeof e?.message==="string"&&e.message.length<=230?e.message+" No other speech service was used.":"On-device speech unavailable. No audio was uploaded.");}
}

async function startMic() {
    const autoSelected=window.tinyAsrAutoSelected?.()===true,tinySelected=window.tinyAsrSelected()||autoSelected,tinyLang=window.tinyAsrLanguage();
    if(!capture&&!canStartWorkspaceCapture()){showTurnStatus("Wait for the current conversation and model connection before using the microphone.",true);return;}
    if(!tinySelected&&window.sharedDemoSelected?.()&&!capture&&(window.sharedDemoAudioLocked?.()||!ownerDictationConfigured())){showTurnStatus("Select your connected model for microphone access. Shared demo text does not use your key.",true);return;}
    if(window.providerMutationBusy?.() && !capture){showTurnStatus("Wait for the model connection to finish changing.",true);return;}
    if(!tinySelected && window.personalProvider?.provider==="agentrouter" && !capture){
        showTurnStatus("AgentRouter supports typed text only. Choose a voice-capable chat provider before dictating.",true);return;
    }
    if (!tinySelected && !personalSTT() && ["deepseek","anthropic","groq","openai-typed","gemini-typed","openrouter-free-key"].includes(window.personalProvider?.provider) && !capture) {
        showTurnStatus("Personal API pilot supports typed text only. Disconnect for dictation.",true);
        return;
    }
    if (capture || mic.disabled || document.querySelector(".chat")?.hidden || otherCaptureOwnsMicrophone()) {
        return;
    }
    if (assistantPaused) {
        showMicError("Resume the assistant before dictating.");
        return;
    }
    if (!chatReady || input.disabled || input.readOnly || composing) {
        return;
    }

    if(!tinySelected&&offerAutoDictation())return;
    if(tinySelected&&!autoSelected&&!tinyLang){showMicError("Choose an on-device speech language in Voice settings. No other speech service was used.");return;}
    const sharedFree = !tinySelected && !window.sharedDemoSelected?.() && sharedDictationAvailable() && consentSharedDictation();
    const ownerCandidate=!tinySelected&&ownerDictationConfigured()&&!sharedFree;
    if (!tinySelected && !sharedFree && !micConfig?.ready && !ownerCandidate) {
        showMicError("Dictation unavailable without consent to the configured shared speech service.");
        return;
    }
    stopReading();
    showMicError("");
    const session = {
        phase: "starting",
        abort: new AbortController(),
        baseDraft: input.value,
        appliedDraft: input.value,
        edited: false,
        sharedFree,ownerShared:false,ownerPreviewUsed:false,ownerPreviewApproved:false,
        ownerPartial:"",checkingSpeech:ownerCandidate,
        sharedMode:Boolean(window.sharedDemoSelected?.()),totalFrames:0,
        ownerAccount:window.account,ownerContext:workspaceSessionContext,ownerThread:activeThreadId,
        ownerEpoch:threadEpoch,ownerGeneration:assistantGeneration,
        providerRevision:window.personalProvider?.revision||null,providerName:window.personalProvider?.provider||null,
        audioRevision:personalSTT()?.revision||null,audioProvider:personalSTT()?.provider||null,audioPreview:Boolean(personalSTT()?.preview),
        language: (window.prefs?.speechLanguage || "").split("-")[0] || "auto",
        // Server-local dictation honors the explicit stored live preference.
        // The older optional shared path retains its own waveform opt-in.
        liveEnabled:(personalSTT() ? Boolean(personalSTT()?.preview) : sharedFree || Boolean(micConfig?.ready && !micConfig.cloud)) && livePreference(),
        previewIssue: "",
        ownUploadBlocked:false,
        previewRetryAt: 0,
        chunkIndex: 0,
        previewRevision: 0,
        previewAbort: null,
        pendingChunks: 0,
        clips: [],
        livePreview: "",
        previewParts: [],
        previewOffset: 0,
        previewPending: false,
        lastPreviewAt: performance.now(),
        chunks: [],
        frames: 0,
        chunkPeak: 0,
        anySignal: false,
        silenceFrames: 0,
        levels: new Array(WAVE_BARS).fill(0.08),
        meterPeak: 0,
        meterUpdated: performance.now(),
        segments: [],
        queue: Promise.resolve(),
    };
    if(tinySelected){session.tiny=true;session.autoTiny=autoSelected;session.tinyLang=autoSelected?"":tinyLang;session.tinyRemember=window.prefs?.tinyAsrRememberModel===true;session.liveEnabled=livePreference();}
    setCapture(session);
    drawWaveform(session.levels);
    if(tinySelected){await (autoSelected?beginAutoTinyCapture(session):beginTinyCapture(session));return;}
    try {
        if(ownerCandidate){
            const eligible=await ownerSpeechEligible(session,session.abort.signal);
            if(capture!==session || !ownerDictationCurrent(session)){if(capture===session)cancelMic("",false);return;}
            session.checkingSpeech=false;
            if(eligible){
                const live=livePreference()&&session.sharedPrefixAvailable;
                const approved=approveSharedDictation("owner", live);
                if(capture!==session || !ownerDictationCurrent(session)){if(capture===session)cancelMic("",false);return;}
                if(approved){
                    session.ownerShared=true;session.ownerPreviewApproved=live;session.liveEnabled=live;
                    if(livePreference()&&!session.sharedPrefixAvailable)showMicNotice("Shared live text unavailable under the current app limits. Stop to transcribe the final recording.");
                    // Wall clock is anchored to consent, not a delayed device
                    // permission or a steady PCM stream. The cap never uploads.
                    session.ownerTimer=setTimeout(()=>holdOwnerRecording(session),60000);
                }
            }
        }
        if(window.sharedDemoSelected?.()&&!session.ownerShared){cancelMic("Shared demo microphone unavailable. No other speech provider will be used.",false);return;}
        if (sharedFree) session.ownerTimer=setTimeout(()=>holdOwnerRecording(session),60000);
        if(!session.ownerShared&&!sharedFree&&(!micConfig?.ready||!allowTranscription(session,session.liveEnabled))){
            cancelMic("Dictation unavailable without a configured, consented speech service.",false);return;
        }
        syncDictationUI();
        await openMicrophone(session, () => capture === session, (data) => {
            if (session.phase !== "recording" || document.querySelector(".chat")?.hidden) {
                return;
            }
            if (session.sharedFree || session.ownerShared) data = data.subarray(0, Math.max(0, 60*MIC_SAMPLE_RATE-session.totalFrames));
            session.chunks.push(data);
            session.frames += data.length;
            session.totalFrames += data.length;
            let chunkPeak = 0;
            for (let i = 0; i < data.length; i++) {
                const abs = Math.abs(data[i]);
                if (abs > chunkPeak) {
                    chunkPeak = abs;
                }
            }
            if (chunkPeak > session.chunkPeak) {
                session.chunkPeak = chunkPeak;
            }
            if (chunkPeak > session.meterPeak) {
                session.meterPeak = chunkPeak;
            }
            if (chunkPeak < 0.012) {
                session.silenceFrames += data.length;
            } else {
                session.silenceFrames = 0;
            }
            const now = performance.now();
            if (now - session.meterUpdated >= 50) {
                const normalized = Math.min(1, Math.pow(session.meterPeak * 3.2, 0.72));
                session.levels.shift();
                session.levels.push(Math.max(0.08, normalized));
                drawWaveform(session.levels);
                session.meterPeak = 0;
                session.meterUpdated = now;
            }
            // A complete utterance followed by a pause can be committed while
            // recording. This uses the existing configured local transcriber,
            // not a second provider; final Stop cannot duplicate it.
            if (session.sharedFree || session.ownerShared) {
                // Owner mode reserves no more than one short draft and one
                // final call via the durable owner ledger. Never re-enable
                // the anonymous legacy gate for the verified owner path.
                if (session.totalFrames >= 60*MIC_SAMPLE_RATE) {
                    holdOwnerRecording(session);
                } else if (session.liveEnabled && (now-session.lastPreviewAt >= 2200 ||
                    (session.ownerShared && (session.frames>=PERSONAL_LIVE_FRAMES || (session.frames >= LIVE_PHRASE_FRAMES &&
                     session.silenceFrames >= LIVE_SILENCE_FRAMES))))) scheduleDictationPreview(session);
                return;
            }
            if(session.audioRevision){
                // Commit one genuine completed phrase or bounded continuous
                // chunk; while it is pending, accumulate new audio only. A
                // stalled provider cannot grow the recording without bound.
                if(session.frames>=CHUNK_HARD_FRAMES && session.pendingChunks){
                    session.phase="held";
                    releaseMic(session);
                    showMicNotice("Microphone paused while speech is processing. Choose Stop to finish or Cancel.");
                    syncDictationUI();
                }else if(session.frames>=CHUNK_HARD_FRAMES && !session.liveEnabled){
                    session.phase="held";
                    releaseMic(session);
                    showMicNotice("Recording limit reached. Choose Stop to transcribe or Cancel.");
                    syncDictationUI();
                }else if(session.frames>=CHUNK_HARD_FRAMES){
                    enqueueDictationChunk(session,false);
                }else if(session.liveEnabled){
                    scheduleDictationPreview(session);
                }
                return;
            }
            const phraseReady = session.liveEnabled && !session.pendingChunks &&
                session.chunkPeak >= MIN_DICTATION_PEAK && session.frames >= LIVE_PHRASE_FRAMES &&
                session.silenceFrames >= LIVE_SILENCE_FRAMES;
            if (session.frames >= CHUNK_HARD_FRAMES || phraseReady ||
                (session.frames >= CHUNK_SOFT_FRAMES && session.silenceFrames >= SILENCE_FLUSH_FRAMES)) {
                enqueueDictationChunk(session, false);
            } else if (session.liveEnabled && now - session.lastPreviewAt >= PREVIEW_INTERVAL_MS) {
                scheduleDictationPreview(session);
            }
        }, (error) => cancelMic(micCaptureMessage(error) || "Microphone disconnected. Check your input device.", false));
        if (capture !== session) {
            return;
        }
        // Preview timing starts when capture is actually ready, not before
        // the provider eligibility check or browser permission prompt.
        session.lastPreviewAt = performance.now();
        session.phase = "recording";
        syncDictationUI();
    } catch (error) {
        if (capture !== session) {
            return;
        }
        clearTimeout(session.ownerTimer);clearTimeout(session.ownerHoldTimer);
        releaseMic(session);
        setCapture(null);
        const message = micCaptureMessage(error) || (error.name === "NotAllowedError"
            ? "Microphone permission denied. Allow access in your browser."
            : "Could not start the microphone. Check your input device.");
        showMicError(message);
    }
}

async function finishMic(session) {
    if (capture !== session || !["recording","held"].includes(session.phase)) {
        return;
    }
    clearTimeout(session.ownerTimer);clearTimeout(session.ownerHoldTimer);
    session.phase = "transcribing";
    // Stop releases capture immediately; the bounded committed owner prefix
    // queue is awaited before only the unsent remainder may be submitted.
    abortLivePreview(session);
    releaseMic(session);
    showMicNotice("");
    syncDictationUI();
    // Multiple queued chunks can otherwise outlast their individual
    // deadlines. Cancel the unfinished recording and restore the base draft
    // after a bounded final window; no speculative/late text is submitted.
    session.finishTimer = setTimeout(() => {
        if (capture === session) cancelMic("Transcription timed out. Try a shorter recording.");
    }, DICTATION_FINISH_TIMEOUT_MS);
    try {
        if(capture!==session)return;
        if(session.ownerShared)await session.queue;
        if(capture!==session)return;
        if(session.tiny){
            const recognized=await (session.autoTiny?finishAutoTiny(session):session.tinyEngine.finish());
            if(capture!==session || !tinyCurrent(session)){tinyStopCapture(session);return;}
            session.segments=[recognized];closeTinyCapture(session);
        }else{
            enqueueDictationChunk(session,true);
            await session.queue;
        }
        if (capture !== session) {
            return;
        }
        const text = session.segments.join(" ").trim();
        if(session.ownerShared){
            // A final quota/error may also arrive after a silent replacement
            // cookie. Verify the owner again before offering prior partial.
            if(!await ownerSpeechEligible(session,session.abort.signal)){
                if(capture===session)cancelMic("Shared speech sign-in could not be confirmed. No transcript shown.",false);
                return;
            }
        }
        // Stop may have no new frames, or a final provider failure may leave
        // only previously committed segments. Those words were authorized
        // earlier, not necessarily under the current HttpOnly cookie. This
        // last bounded, exact-session check is mandatory for every final
        // draft, even if no final audio request was made.
        if(!await verifyDictationContext(session,session.abort.signal)){
            if(capture===session)cancelMic("Dictation sign-in could not be confirmed. No transcript shown.",false);
            return;
        }
        if(capture!==session)return;
        const baseDraft = session.baseDraft || "";
        session.livePreview = "";
        setCapture(null);
        if (!session.anySignal) {
            revertDictationDraft(session);
            showMicError("No usable microphone signal. Check your input device and volume. If another app or call is using the microphone, close it and retry.");
            return;
        }
        if (!text) {
            revertDictationDraft(session);
            if(session.ownerShared && session.ownerPartial){
                // Preserve only genuine partial text when the final cannot
                // complete. Keep edits and explicitly label the draft partial.
                const partialDraft = joinDraftParts(baseDraft, [session.ownerPartial]);
                if (!dictationDraftChanged(session) && partialDraft.length <= input.maxLength) {
                    input.value = partialDraft;
                    input.dispatchEvent(new Event("input", {bubbles:true}));
                    showMicError((session.chunkError || "Final recording returned no usable words.") +
                        " Only the earlier live transcript is in your draft.");
                    input.focus();
                    input.setSelectionRange(partialDraft.length, partialDraft.length);
                } else {
                    showMicError(session.chunkError || "Final recording returned no usable words.");
                    reviewDictation(session,session.ownerPartial,"Final recording did not complete. This is only the earlier recognized live draft, not the full recording. Review or keep your original draft.");
                }
            }else showMicError(session.chunkError || "Audio was captured, but no words were recognized. Try a shorter phrase or check your speech language.");
            return;
        }
        const draft = joinDraftParts(baseDraft, [text]);
        if (dictationDraftChanged(session) || draft.length > input.maxLength) {
            const edited = dictationDraftChanged(session);
            revertDictationDraft(session);
            const reviewMessage = edited
                ? "Your edits were kept. Review the transcript separately."
                : "Dictation exceeds the message length limit. Review the transcript separately.";
            if(session.chunkError && (session.audioRevision||session.ownerShared))showMicError("Only the recognized part was kept. "+session.chunkError+(session.ownerShared?"":" No automatic retry."));
            reviewDictation(session,text,session.chunkError && (session.audioRevision||session.ownerShared) ?
                reviewMessage+" Only the recognized part is shown." : reviewMessage);
            return;
        }
        input.value = draft;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        showMicError(session.chunkError ? ((session.audioRevision||session.ownerShared)
            ? "Only the recognized part was kept. " + session.chunkError + (session.ownerShared?"":" No automatic retry.")
            : "Part of the dictation failed. Retry it from Voice settings.") : "");
        syncDictationUI();
        if (typeof resizeComposer === "function") {
            resizeComposer();
        }
        input.focus();
        input.setSelectionRange(draft.length, draft.length);
    } catch (error) {
        if (capture === session) {
            if(session.tiny)closeTinyCapture(session);
            revertDictationDraft(session);
            setCapture(null);
            showMicError(error.message || "Transcription failed. Try again.");
        }
    } finally {
        clearTimeout(session.finishTimer);
    }
}

// Keep the user's edits, and present the final text separately when the
// field was changed mid-dictation. No automatic message submission.
function reviewDictation(session, text, message) {
    const dialog = document.createElement("dialog");
    dialog.className = "shell-dialog";
    dialog.id = "dictation-review";
    dialog.setAttribute("aria-label", "Review dictation");
    const title = document.createElement("h2");
    title.textContent = "Review dictation";
    const detail = document.createElement("p");
    detail.textContent = message;
    const field = document.createElement("textarea");
    field.value = text;
    field.setAttribute("aria-label", "Transcribed text");
    const actions = document.createElement("footer");
    const close = document.createElement("button");
    close.type = "button";
    close.textContent = "Keep current draft";
    close.onclick = () => dialog.close();
    const insert = document.createElement("button");
    insert.type = "button";
    insert.textContent = "Append transcript";
    const reviewAbort = new AbortController();
    insert.onclick = async () => {
        if (insert.disabled) return;
        insert.disabled = true;
        // The review dialog may remain open while the session is silently
        // replaced in another tab. Do not append prior account text.
        if (!await verifyDictationContext(session,reviewAbort.signal,true)) {
            if (dialog.open && !reviewAbort.signal.aborted) {
                field.value="";
                dialog.close();
                showMicError("Dictation sign-in could not be confirmed. No transcript shown.");
            }
            return;
        }
        if(!dialog.open||reviewAbort.signal.aborted)return;
        const next = joinDraftParts(input.value, [field.value]);
        if (next.length > input.maxLength) {
            detail.textContent = "The combined draft is too long. Edit or copy the transcript first.";
            insert.disabled = false;
            return;
        }
        input.value = next;
        input.dispatchEvent(new Event("input", {bubbles:true}));
        dialog.close();
    };
    actions.append(close, insert);
    dialog.append(title, detail, field, actions);
    const leave = () => dialog.close();
    window.addEventListener("threadchange", leave);
    dialog.addEventListener("close", () => {
        reviewAbort.abort();
        field.value="";
        window.removeEventListener("threadchange", leave);
        dialog.remove();
        input.focus({preventScroll:true});
    }, {once:true});
    document.body.append(dialog);
    dialog.showModal();
}

input.addEventListener("input", () => {
    if (capture && input.value !== capture.appliedDraft) {
        capture.edited = true;
        abortLivePreview(capture);
    }
});
mic.addEventListener("click", () => startMic());
function toggleLiveTranscribe() {
    if (!capture || capture.phase !== "recording" || !liveDictationAvailable()) {
        return;
    }
    if(capture.tiny){
        capture.liveEnabled=!capture.liveEnabled;syncDictationUI();
        if(capture.liveEnabled)askTinyPreview(capture);
        else {capture.livePreview="";revertDictationDraft(capture);}
        return;
    }
    if(capture.ownerShared&&!capture.liveEnabled){
        if(!capture.sharedPrefixAvailable){showMicNotice("Shared live text unavailable under current app limits. Stop to transcribe the final recording.");return;}
        if(capture.ownerPreviewUsed){showMicNotice("This recording’s one live segment was already sent. Stop to transcribe only remaining audio.");return;}
        if(!capture.ownerPreviewApproved){if(!ownerPreviewConsent())return;capture.ownerPreviewApproved=true;}
    }
    if (capture.sharedFree && !capture.liveEnabled && !approveSharedDictation("legacy", true)) return;
    if (capture.audioRevision && !capture.liveEnabled && !allowTranscription(capture,true)) return;
    capture.liveEnabled = !capture.liveEnabled;
    syncDictationUI();
    if (capture.liveEnabled) {
        renderDictationDraft(capture);
        scheduleDictationPreview(capture);
    } else {
        abortLivePreview(capture);
        capture.livePreview = "";
        if(capture.ownerShared){capture.previewParts=[];}
        capture.previewIssue = "";
        showMicNotice("");
        revertDictationDraft(capture);
    }
}
dictationWave?.addEventListener("click", toggleLiveTranscribe);
dictationWave?.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        toggleLiveTranscribe();
    }
});
dictationConfirm.addEventListener("click", () => {
    if (["recording","held"].includes(capture?.phase)) {
        void finishMic(capture);
    }
});
dictationCancel.addEventListener("click", () => {
    cancelMic();
});
document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && capture && !event.isComposing) {
        event.preventDefault();
        cancelMic();
    }
});
document.addEventListener("visibilitychange", () => {
    if (document.hidden && capture) {
        cancelMic();
    }
});
window.addEventListener("pagehide", () => cancelMic());

let micSetupRevision=0;
async function setupMic() {
    const revision=++micSetupRevision;
    const account=window.account, context=workspaceSessionContext;
    try {
        const next=await request("/api/mic");
        if(revision!==micSetupRevision || (account && (window.account!==account || workspaceSessionContext!==context)))return;
        micConfig = next;
        if (Object.prototype.hasOwnProperty.call(micConfig,"personalSpeech"))
            window.personalSpeech=micConfig.personalSpeech;
        window.syncSharedVoiceEntry?.();
        micDiagnostic.textContent = !micSupported
            ? "Microphone capture is unavailable in this browser. Check browser permission and use a supported HTTPS page."
            : window.tinyAsrAutoSelected?.()?"Automatic on-device language detection selected. Audio stays on this device.":window.tinyAsrSelected() ? "On-device TinyASR selected. Audio stays on this device."
            : micConfig.sharedSpeechPilotConfigured ? "Verified owner dictation may offer shared Groq Whisper after consent. One short live segment and remaining audio have shared limits; no duplicate uploads. " + micConfig.message
            : micConfig.sharedFreeDictation ? "Normal chat can use Groq shared free dictation after consent. Calls and TOD retain their separately configured speech service. " + micConfig.message
            : micConfig.test ? "Test adapter. " + micConfig.message : micConfig.message;
        mic.title = micSupported && (window.tinyAsrSelected() || window.tinyAsrAutoSelected?.() || micConfig.ready || sharedDictationAvailable() || ownerDictationConfigured()) ? "Dictate" : micDiagnostic.textContent;
        if (!micSupported || (!window.tinyAsrSelected() && !window.tinyAsrAutoSelected?.() && !micConfig.ready && !sharedDictationAvailable() && !ownerDictationConfigured())) showMicError(micDiagnostic.textContent);
        syncDictationUI();
    } catch {
        if (revision!==micSetupRevision) return;
        micDiagnostic.textContent = "Could not check microphone setup. Reload the page to try again.";
        showMicError(micDiagnostic.textContent);
    }
}

window.addEventListener("prefchange", () => {
    if(capture && (Boolean(capture.tiny)!==(window.tinyAsrSelected()||window.tinyAsrAutoSelected?.()===true) || capture.tiny && !tinyCurrent(capture))){
        cancelMic("Speech selection changed. Your typed draft was kept.",false);return;
    }
    if (capture?.liveEnabled && window.prefs?.liveTranscript === false) {
        capture.liveEnabled=false;
        abortLivePreview(capture);
        capture.livePreview="";
        if(capture.ownerShared){capture.previewParts=[];}
        revertDictationDraft(capture);
    }
    if(!capture&&(window.tinyAsrSelected()||window.tinyAsrAutoSelected?.())&&micSupported){
        micDiagnostic.textContent="On-device TinyASR selected. Audio stays on this device.";mic.title="Dictate";
        showMicError("");
    }
    syncDictationUI();
});
window.addEventListener("threadchange", () => {
    if (capture) {
        const nextDraft = input.value;
        cancelMic();
        input.value = nextDraft;
        resizeComposer();
    }
    syncDictationUI();
});
// A normal chat recording must not capture while Plugins/Space/Settings
// hides the chat without changing its thread.
new MutationObserver(() => {
    if (document.querySelector(".chat")?.hidden && capture) cancelMic("", false);
    syncDictationUI();
}).observe(document.querySelector(".chat"), {attributes:true, attributeFilter:["hidden"]});
window.refreshMicConfig=setupMic;
window.addEventListener("personal-speech-change", () => {
    if(capture)cancelMic("Speech provider changed. Your typed draft was kept.",false);
    personalAudioApproval=null;
    void setupMic();
});
setupMic();
