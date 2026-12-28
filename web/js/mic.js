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
const DICTATION_PREVIEW_TIMEOUT_MS = 18000;
const DICTATION_CHUNK_TIMEOUT_MS = 45000;
const DICTATION_FINISH_TIMEOUT_MS = 60000;
const OWNER_SPEECH = "/api/shared-free-voice/";
const OWNER_SPEECH_TIMEOUT_MS = 24000;
const OWNER_PREVIEW_MIN_FRAMES = Math.round(2.5 * MIC_SAMPLE_RATE);
const OWNER_LANGUAGES = new Set(["auto","ar","en","es","fr","hi","ja","ta","te","zh"]);
const MIN_DICTATION_PEAK = 64 / 32768;
const WAVE_BARS = 48;
const AudioContextClass = window.AudioContext || window.webkitAudioContext;
const micSupported = Boolean(navigator.mediaDevices?.getUserMedia && AudioContextClass && window.AudioWorkletNode);
let micConfig;
let capture = null;
let cloudApproved = false;
// Personal cloud providers do not expose a preview endpoint. Do not show a
// toggle that promises live text or dispatch additional paid requests.
const normalChatDictation = () => activeThreadId !== "dot" && !document.querySelector(".chat")?.hidden;
const sharedDictationAvailable = () => Boolean(micConfig?.sharedFreeDictation && normalChatDictation() && !micConfig.cloud);
const ownerDictationConfigured = () => Boolean(micConfig?.sharedSpeechPilotConfigured && window.account &&
    workspaceSessionContext && !window.personalProvider && !workspaceSessionBlocked);
const liveDictationAvailable = () => Boolean(capture?.ownerShared || capture?.sharedFree || (micConfig?.ready && !micConfig.cloud));
const livePreference = () => window.prefs?.liveTranscript !== false;
const dictationContextCurrent = session => capture===session && session.ownerAccount===window.account &&
    session.ownerContext===workspaceSessionContext && (!session.ownerAccount || session.ownerContext===window.account?.sessionContext) &&
    session.ownerThread===activeThreadId && session.ownerEpoch===threadEpoch &&
    session.ownerGeneration===assistantGeneration && !workspaceSessionBlocked &&
    session.providerRevision===(window.personalProvider?.revision||null) &&
    session.providerName===(window.personalProvider?.provider||null) &&
    !assistantPaused && !document.hidden && !document.querySelector(".chat")?.hidden;
const ownerDictationCurrent = session => dictationContextCurrent(session) && !window.personalProvider;
async function verifyDictationContext(session,signal) {
    if(!dictationContextCurrent(session)||signal.aborted)return false;
    if(!session.ownerAccount||!session.ownerContext)return true; // local single-user, no account cookie
    try {
        // Local/default-on and legacy previews also need a current-cookie
        // check before visible text, not merely the static old page context.
        const data=await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store"},
            5000,signal,"Dictation session could not be confirmed.");
        return data?.ok===true&&dictationContextCurrent(session)&&!signal.aborted;
    }catch{return false;}
}
const ownerSpeechId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
function ownerPreviewConsent() {
    return window.confirm("Allow one short live draft (up to 6 seconds) to be sent to shared free Groq Whisper? The final recording is sent only on Stop. Shared speech permits at most two owner attempts per hour; capacity may end sooner. No paid fallback.");
}
async function ownerSpeechEligible(session, signal) {
    try {
        const data=await boundedDictationRequest(OWNER_SPEECH+"status",{method:"POST"},
            5000,signal,"Shared speech eligibility could not be confirmed.");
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
        ...(session.sharedFree ? {"X-Workspace-Dictation":"groq-free-v1"} : {})};
}
function consentSharedDictation() {
    return window.confirm("Use shared free Groq dictation for this recording? Audio is sent to Groq, including short rolling live drafts when enabled. Recording stops and transcribes at 60 seconds; you can also stop earlier, edit or cancel. Shared free limits apply. Cancel uses server-local Whisper only if available.");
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

function allowTranscription() {
    if (!micConfig?.cloud || cloudApproved) return true;
    cloudApproved = window.confirm("Send your voice audio to OpenAI for transcription while using this tab?");
    return cloudApproved;
}

function rememberClip(wav, session) {
    if (activeThreadId === "__temp__" || session.ownerShared) return null;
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
}
function showMicNotice(message = "") {
    micStatus.textContent = message;
    micStatus.classList.remove("error");
}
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
    const ready = Boolean((micConfig?.ready || sharedDictationAvailable() || ownerDictationConfigured()) && micSupported);
    dictationBar.hidden = !active;
    mic.hidden = active || window.prefs?.dictation === false;
    // A stopped recording no longer has a waveform. Keep one genuine
    // processing status and Cancel available until the bounded final arrives.
    dictationBar.classList.toggle("has-live-preview", Boolean(capture?.liveEnabled || transcribing));
    dictationWave.hidden = !active || transcribing || capture?.phase==="held";
    dictationWave.setAttribute("aria-pressed", String(Boolean(capture?.liveEnabled && !transcribing)));
    dictationWave.setAttribute("aria-disabled", String(capture?.phase !== "recording" || !liveDictationAvailable()));
    if (dictationPreviewState) {
        dictationPreviewState.hidden = !active;
        dictationPreviewState.textContent = transcribing ? "Transcribing…" : capture?.phase === "starting" ?
            (capture.checkingSpeech ? "Checking speech…" : "Starting…") :
            capture?.phase==="held" ? "Stop to transcribe" :
            capture?.previewPending ? "Live draft…" : capture?.ownerShared && capture.ownerPreviewUsed ? "Preview used" :
            capture?.liveEnabled ? "Live draft on" : liveDictationAvailable() ? "Live draft off" : "Stop to transcribe";
    }
    const hint = capture?.phase === "starting" ? "Waiting for microphone permission"
        : !liveDictationAvailable() ? "Live preview unavailable for this transcription provider. Stop to transcribe."
        : capture?.liveEnabled ? "Hide live transcript preview"
        : "Show live transcript preview";
    dictationWave.setAttribute("aria-label", hint);
    dictationWave.title = hint;
    dictationConfirm.setAttribute("aria-label", "Stop recording and transcribe");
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
    const gap = Math.max(2, Math.round(width / (count * 2.2)));
    const barWidth = Math.max(2, (width - gap * (count - 1)) / count);
    const mid = height / 2;
    for (let i = 0; i < count; i++) {
        const amp = Math.max(0.08, Math.min(1, levels[i]));
        const barHeight = Math.max(3 * dpr, amp * (height - 4 * dpr));
        const x = i * (barWidth + gap);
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

function releaseMic(session) {
    session.stream?.getTracks().forEach((track) => track.stop());
    if (session.node) {
        session.node.port.onmessage = null;
        session.node.port.close();
        session.node.disconnect();
    }
    if (session.context && session.context.state !== "closed") {
        session.context.close().catch(() => {});
    }
    session.stream = session.node = session.context = null;
}

async function openMicrophone(session, current, onSamples, onEnded, {requireSelectedDevice = false} = {}) {
    let context;
    try { context = new AudioContextClass({sampleRate:MIC_SAMPLE_RATE}); }
    catch { context = new AudioContextClass(); }
    session.context = context;
    const permission = navigator.mediaDevices.getUserMedia({ audio: {
        echoCancellation: true,
        noiseSuppression: true,
        deviceId: window.prefs?.microphone ? (requireSelectedDevice ? {exact: window.prefs.microphone} : {ideal: window.prefs.microphone}) : undefined,
    } }).then((stream) => {
        if (current()) {
            session.stream = stream;
        } else {
            stream.getTracks().forEach((track) => track.stop());
        }
    });
    await Promise.all([context.resume(), permission, context.audioWorklet.addModule("/mic-capture.js")]);
    if (!current()) {
        return;
    }
    const node = new AudioWorkletNode(context, "mic-capture", {
        channelCount: 1, channelCountMode: "explicit",
    });
    session.node = node;
    // Some mobile browsers ignore the requested 16kHz context sample rate.
    // Resample continuously, including the fractional remainder across packets,
    // so the WAV header always matches the actual samples.
    const rate = context.sampleRate || MIC_SAMPLE_RATE;
    const ratio = rate / MIC_SAMPLE_RATE;
    let phase = 0, sum = 0, weight = 0;
    node.port.onmessage = ({ data }) => {
        if (!current() || !(data instanceof Float32Array)) return;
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
    const track = session.stream.getAudioTracks()[0];
    track.addEventListener("ended", () => {
        if (current()) {
            onEnded();
        }
    });
    context.createMediaStreamSource(session.stream).connect(node).connect(context.destination);
    return track;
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
    if (capture !== session || !session.liveEnabled || dictationDraftChanged(session)) {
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
    if (capture !== session || session.phase !== "recording" || !session.liveEnabled || session.previewPending ||
        session.pendingChunks || dictationDraftChanged(session) || (session.previewRetryAt || 0)>performance.now()) {
        return;
    }
    if(session.ownerShared && (!session.ownerPreviewApproved || session.ownerPreviewUsed))return;
    const startFrame = session.previewOffset;
    const windowFrames = (session.sharedFree || session.ownerShared) ? 6*MIC_SAMPLE_RATE : PREVIEW_WINDOW_FRAMES;
    const sliceFrames = Math.min(session.frames-startFrame, windowFrames);
    if (sliceFrames < (session.ownerShared ? OWNER_PREVIEW_MIN_FRAMES : MIC_SAMPLE_RATE*0.5) || session.chunkPeak < MIN_DICTATION_PEAK) return;
    // Each full preview window is retained as provisional text; later
    // previews revise only the current window, not the entire transcript.
    // Final transcription still consumes the original recording exactly once.
    const wav = encodeWav(session, sliceFrames, startFrame);
    const index = session.chunkIndex;
    session.previewPending = true;
    if(session.ownerShared)session.ownerPreviewUsed=true;
    syncDictationUI();
    session.lastPreviewAt = performance.now();
    const revision = session.previewRevision;
    const controller = new AbortController();
    session.previewAbort = controller;
    try {
        const data = session.ownerShared ? await ownerDictationRequest(session,wav,controller.signal) :
            await boundedDictationRequest("/api/transcribe/preview", {
                method: "POST", headers: dictationProviderHeaders(session), body: wav,
            }, DICTATION_PREVIEW_TIMEOUT_MS, controller.signal, "Live transcription timed out.");
        if(!session.ownerShared&&data.outcome==="transcript"&&!await verifyDictationContext(session,controller.signal)){
            if(capture===session&&!controller.signal.aborted)cancelMic("Dictation sign-in could not be confirmed. No transcript shown.",false);
            return;
        }
        if(session.ownerShared && ownerDictationCurrent(session) && !controller.signal.aborted &&
            revision===session.previewRevision && data.outcome==="transcript" && typeof data.text==="string")
            session.ownerPartial=data.text.trim();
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
            showMicNotice(text ? (session.ownerShared ? "One live draft received. Continue speaking; Stop sends the final recording." : "") :
                "No words recognized in this live clip. Continue speaking or Stop for the final transcript.");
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
    if(session.previewPending)return;
    const pending=enqueueLivePreview(session);
    if(session.ownerShared)session.ownerPreviewPromise=pending;
}

function enqueueDictationChunk(session, finalFlush = false) {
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
    const wav = encodeWav(chunkSession, chunkSession.frames);
    chunkSession.chunks = [];
    const clip = rememberClip(wav, session);
    if (clip) session.clips.push(clip);
    session.queue = session.queue.then(async () => {
        if (capture !== session) {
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
            renderDictationDraft(session);
        } else if (data.outcome === "transcript" && typeof data.text !== "string") {
            throw new Error("Whisper returned an invalid transcript.");
        }
    }).catch(error => {
        if (capture !== session) return;
        session.chunkError = error.message;
        showMicError(session.chunkError);
    }).finally(() => { session.pendingChunks--; });
}

function cancelMic(errorMessage = "", focus = true) {
    if (!capture) {
        return;
    }
    const session = capture;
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
    if(capture!==session||!session.ownerShared)return;
    if(session.phase==="starting" || session.phase==="recording"&&!session.frames){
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

async function startMic() {
    if (["deepseek","anthropic","groq","openai-typed","gemini-typed"].includes(window.personalProvider?.provider) && !capture) {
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
    if (input.disabled || input.readOnly || composing) {
        return;
    }

    const sharedFree = sharedDictationAvailable() && consentSharedDictation();
    const ownerCandidate=ownerDictationConfigured()&&!sharedFree;
    if (!sharedFree && !micConfig?.ready && !ownerCandidate) {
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
        ownerPartial:"",ownerPreviewPromise:null,checkingSpeech:ownerCandidate,
        ownerAccount:window.account,ownerContext:workspaceSessionContext,ownerThread:activeThreadId,
        ownerEpoch:threadEpoch,ownerGeneration:assistantGeneration,
        providerRevision:window.personalProvider?.revision||null,providerName:window.personalProvider?.provider||null,
        language: (window.prefs?.speechLanguage || "").split("-")[0] || "auto",
        // Server-local dictation honors the explicit stored live preference.
        // The older optional shared path retains its own waveform opt-in.
        liveEnabled:!sharedFree && Boolean(micConfig?.ready && !micConfig.cloud) && livePreference(),
        previewIssue: "",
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
    setCapture(session);
    drawWaveform(session.levels);
    try {
        if(ownerCandidate){
            const eligible=await ownerSpeechEligible(session,session.abort.signal);
            if(capture!==session || !ownerDictationCurrent(session)){if(capture===session)cancelMic("",false);return;}
            session.checkingSpeech=false;
            if(eligible){
                const live=livePreference();
                const approved=window.confirm(live ?
                    "Use shared free Groq Whisper for this recording, including one short live draft (up to 6 seconds) and the final recording on Stop (up to 60 seconds)? At the cap the microphone stops; you must still choose Stop to send. At most two owner speech attempts per hour; shared limits may end earlier. OK uses Groq. Cancel uses server-local Whisper if available." :
                    "Use shared free Groq Whisper for the final recording on Stop (up to 60 seconds)? At the cap the microphone stops; choose Stop to send. No live audio unless separately approved. Shared limits apply. OK uses Groq. Cancel uses server-local Whisper if available.");
                if(capture!==session || !ownerDictationCurrent(session)){if(capture===session)cancelMic("",false);return;}
                if(approved){
                    session.ownerShared=true;session.ownerPreviewApproved=live;session.liveEnabled=live;
                    // Wall clock is anchored to consent, not a delayed device
                    // permission or a steady PCM stream. The cap never uploads.
                    session.ownerTimer=setTimeout(()=>holdOwnerRecording(session),60000);
                }
            }
        }
        if(!session.ownerShared&&!sharedFree&&(!micConfig?.ready||!allowTranscription())){
            cancelMic("Dictation unavailable without a configured, consented speech service.",false);return;
        }
        syncDictationUI();
        await openMicrophone(session, () => capture === session, (data) => {
            if (session.phase !== "recording" || document.querySelector(".chat")?.hidden) {
                return;
            }
            if (session.sharedFree || session.ownerShared) data = data.subarray(0, Math.max(0, 60*MIC_SAMPLE_RATE-session.frames));
            session.chunks.push(data);
            session.frames += data.length;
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
                if (session.frames >= 60*MIC_SAMPLE_RATE) {
                    if(session.ownerShared)holdOwnerRecording(session);else void finishMic(session);
                } else if (session.liveEnabled && now-session.lastPreviewAt >= 2200) scheduleDictationPreview(session);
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
        }, () => cancelMic("Microphone disconnected. Check your input device."));
        if (capture !== session) {
            return;
        }
        session.phase = "recording";
        syncDictationUI();
    } catch (error) {
        if (capture !== session) {
            return;
        }
        clearTimeout(session.ownerTimer);clearTimeout(session.ownerHoldTimer);
        releaseMic(session);
        setCapture(null);
        const message = error.name === "NotAllowedError"
            ? "Microphone permission denied. Allow access in your browser."
            : "Could not start the microphone. Check your input device.";
        showMicError(message);
    }
}

async function finishMic(session) {
    if (capture !== session || !["recording","held"].includes(session.phase)) {
        return;
    }
    clearTimeout(session.ownerTimer);clearTimeout(session.ownerHoldTimer);
    session.phase = "transcribing";
    // A selected owner preview and final share a single provider slot. Stop
    // releases the microphone immediately, waits only on its bounded pending
    // request, then submits one final recording (never simultaneous retry).
    const pendingPreview=session.ownerShared&&session.previewPending?session.ownerPreviewPromise:null;
    if(!pendingPreview)abortLivePreview(session);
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
        if(pendingPreview)await pendingPreview;
        if(capture!==session)return;
        abortLivePreview(session);
        enqueueDictationChunk(session, true);
        await session.queue;
        if (capture !== session) {
            return;
        }
        const text = session.segments.join(" ").trim();
        if(!text && session.ownerShared && session.ownerPartial){
            // A final quota/error may also arrive after a silent replacement
            // cookie. Verify the owner again before offering prior partial.
            if(!await ownerSpeechEligible(session,session.abort.signal)){
                if(capture===session)cancelMic("Shared speech sign-in could not be confirmed. No transcript shown.",false);
                return;
            }
        }
        if(capture!==session)return;
        const baseDraft = session.baseDraft || "";
        session.livePreview = "";
        setCapture(null);
        if (!session.anySignal) {
            revertDictationDraft(session);
            showMicError("No usable microphone signal. Check your input device.");
            return;
        }
        if (!text) {
            revertDictationDraft(session);
            if(session.ownerShared && session.ownerPartial){
                showMicError(session.chunkError || "Final recording returned no usable words.");
                reviewDictation(session.ownerPartial,"Final recording did not complete. This is only the earlier recognized live draft, not the full recording. Review or keep your original draft.");
            }else showMicError(session.chunkError || "Audio was captured, but no words were recognized. Try a shorter phrase or check your speech language.");
            return;
        }
        const draft = joinDraftParts(baseDraft, [text]);
        if (dictationDraftChanged(session) || draft.length > input.maxLength) {
            const edited = dictationDraftChanged(session);
            revertDictationDraft(session);
            reviewDictation(text, edited
                ? "Your edits were kept. Review the transcript separately."
                : "Dictation exceeds the message length limit. Review the transcript separately.");
            return;
        }
        input.value = draft;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        showMicError(session.chunkError ? "Part of the dictation failed. Retry it from Voice settings." : "");
        syncDictationUI();
        if (typeof resizeComposer === "function") {
            resizeComposer();
        }
        input.focus();
        input.setSelectionRange(draft.length, draft.length);
    } catch (error) {
        if (capture === session) {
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
function reviewDictation(text, message) {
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
    insert.onclick = () => {
        const next = joinDraftParts(input.value, [field.value]);
        if (next.length > input.maxLength) {
            detail.textContent = "The combined draft is too long. Edit or copy the transcript first.";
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
    if(capture.ownerShared&&!capture.liveEnabled){
        if(capture.ownerPreviewUsed){showMicNotice("This recording's live draft was already used. Stop for the final transcript.");return;}
        if(!capture.ownerPreviewApproved){if(!ownerPreviewConsent())return;capture.ownerPreviewApproved=true;}
    }
    capture.liveEnabled = !capture.liveEnabled;
    syncDictationUI();
    if (capture.liveEnabled) {
        renderDictationDraft(capture);
        scheduleDictationPreview(capture);
    } else {
        abortLivePreview(capture);
        capture.livePreview = "";
        if(capture.ownerShared){capture.ownerPartial="";capture.previewParts=[];}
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

async function setupMic() {
    try {
        micConfig = await request("/api/mic");
        window.syncSharedVoiceEntry?.();
        micDiagnostic.textContent = !micSupported
            ? "Microphone capture is unavailable in this browser. Check browser permission and use a supported HTTPS page."
            : micConfig.sharedSpeechPilotConfigured ? "Verified owner dictation may offer shared Groq Whisper after consent. A short live draft and final recording have shared limits. " + micConfig.message
            : micConfig.sharedFreeDictation ? "Normal chat can use Groq shared free dictation after consent. Calls and TOD retain their separately configured speech service. " + micConfig.message
            : micConfig.test ? "Test adapter. " + micConfig.message : micConfig.message;
        mic.title = micSupported && (micConfig.ready || sharedDictationAvailable() || ownerDictationConfigured()) ? "Dictate" : micDiagnostic.textContent;
        if (!micSupported || (!micConfig.ready && !sharedDictationAvailable() && !ownerDictationConfigured())) showMicError(micDiagnostic.textContent);
        syncDictationUI();
    } catch {
        micDiagnostic.textContent = "Could not check microphone setup. Reload the page to try again.";
        showMicError(micDiagnostic.textContent);
    }
}

window.addEventListener("prefchange", () => {
    if (capture?.liveEnabled && window.prefs?.liveTranscript === false) {
        capture.liveEnabled=false;
        abortLivePreview(capture);
        capture.livePreview="";
        if(capture.ownerShared){capture.ownerPartial="";capture.previewParts=[];}
        revertDictationDraft(capture);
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
setupMic();
