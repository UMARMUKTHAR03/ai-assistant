// Shared hosted speech is intentionally separate from persistent calls and local
// dictation. A record, reviewed message and optional readout are distinct opt-ins.
(() => {
    const PREFIX = "/api/shared-free-voice/";
    const TEXT = "/api/shared-free-text";
    const languages = ["auto","ar","en","es","fr","hi","ja","ta","te","zh"];
    const names = ["Auto","Arabic","English","Spanish","French","Hindi","Japanese","Tamil","Telugu","Chinese"];
    const bytes = new TextEncoder();
    let openTurn = null;
    const configured = () => Boolean(window.account && workspaceSessionContext && micConfig?.sharedSpeechPilotConfigured &&
        !window.personalProvider && !workspaceSessionBlocked);
    // The TOD review pilot is no longer a separate More menu option.
    // Sky Dive may still use this explicit reviewed speech helper.
    window.sharedVoiceConfigured = configured;
    window.syncSharedVoiceEntry = () => {
        window.syncSkySharedVoice?.();
        window.syncSharedTODEntry?.();
        if (openTurn && !valid(openTurn)) close();
    };
    window.sharedVoiceBusy = () => Boolean(openTurn);
    const sameSession = turn => window.account?.storageKey === turn.owner &&
        workspaceSessionContext === turn.context && window.account?.sessionContext === turn.context && !workspaceSessionBlocked && !window.personalProvider;
    const valid = turn => openTurn === turn && configured() && !window.tinyAsrAutoSelected?.() && sameSession(turn) &&
        window.account === turn.account && activeThreadId === turn.thread && threadEpoch === turn.epoch &&
        assistantGeneration === turn.generation && !assistantPaused && !document.hidden &&
        !activeCall && !pendingCallSetup && !capture && !window.skydiveMicActive?.() && !chatSurface.hidden &&
        (turn.scope === "tod" ? activeThreadId === "dot" : turn.scope === "sky" && turn.current?.() === true);
    const id = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2,"0")).join("");
    const blip = (turn, text) => { if (valid(turn)) turn.status.textContent = text; };
    const errorText = code => code === 429 ? "Shared limit reached. No automatic retry." :
        code === 403 || code === 404 ? "Shared speech is unavailable for this sign-in." :
        "The shared request did not complete. No automatic retry or fallback.";
    const fail = response => { if (!response.ok) throw Error(errorText(response.status)); };
    const safeReply = text => typeof text === "string" && text.length <= 12000 && text.trim() &&
        !/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/.test(text);
    const safeMessage = text => safeReply(text) && text.length <= 500 && !/[\uD800-\uDFFF]/u.test(text);
    function ttsLanguage(text) {
        if (!text || !text.trim() || bytes.encode(text.trim()).length > 200 ||
            /[\p{C}\[\]]/u.test(text)) return "";
        if (/^[A-Za-z0-9 ,.?!:;’'"()\-]+$/.test(text.trim())) return "en";
        if (/[\u0600-\u06ff]/.test(text) &&
            [...text].every(c => !/\p{L}/u.test(c) || /[\u0600-\u06ff]/.test(c))) return "ar";
        return "";
    }
    function localVoice(text) {
        const code = /[\u0B80-\u0BFF]/.test(text) ? "ta" : detectLanguageInfo(text).code;
        return localBrowserVoices().find(v => String(v.lang || "").toLowerCase().split("-")[0] === code);
    }
    function clearPlayback(turn) {
        turn.mithiAbort?.abort();turn.mithiAbort=null;
        if (turn.audio) {
            turn.audio.pause(); turn.audio.removeAttribute("src"); turn.audio.load(); turn.audio.hidden = true;
        }
        if (turn.url) URL.revokeObjectURL(turn.url);
        turn.url = null;
        if (turn.utterance) {
            turn.utterance.onend = turn.utterance.onerror = null;
            turn.utterance = null;
            window.speechSynthesis?.cancel();
        }
    }
    function release(turn) {
        clearTimeout(turn.timer);
        if (turn.recording) releaseMic(turn.recording);
        turn.recording = null;
    }
    function cancelOp(turn, remote) {
        const op = turn.op;
        turn.op = null;
        if (!op) return;
        op.controller.abort();
        // Never cancel against a different account/context/provider. A local
        // stop is binding even if the server has already published a result.
        if (remote && op.rid && sameSession(turn)) {
            const path = op.text ? TEXT + "/cancel" : PREFIX + "cancel";
            const options = {method:"POST", ...(op.text ?
                {headers:{"Content-Type":"application/json"},body:JSON.stringify({requestId:op.rid})} :
                {headers:{"X-Shared-Voice-Request":op.rid}})};
            workspaceFetch(path, options).catch(() => {});
        }
    }
    function close(restore = true, remote = true) {
        const turn = openTurn;
        if (!turn) return;
        openTurn = null;
        clearInterval(turn.guard);
        release(turn); cancelOp(turn,remote); clearPlayback(turn);
        turn.draft.value = ""; turn.response.textContent = ""; turn.reply = "";
        if (turn.dialog.open) turn.dialog.close();
        turn.dialog.remove();
        if (restore && turn.focus?.isConnected && turn.focus.getClientRects().length) turn.focus.focus({preventScroll:true});
        if (!workspaceSessionBlocked) syncDictationUI();
    }
    window.closeSharedVoice = close;
    window.cancelSharedVoiceScope = scope => { if (openTurn?.scope === scope) close(); };
    const startOp = (turn, kind, rid) => turn.op = {controller:new AbortController(),rid,text:kind==="text"};
    const current = (turn, op) => valid(turn) && turn.op === op && !op.controller.signal.aborted;
    function finishOp(turn, op) { if (turn.op === op) turn.op = null; }
    function stage(turn, name) {
        if (!valid(turn)) return;
        turn.stage = name;
        turn.record.hidden = name !== "idle";
        turn.finish.hidden = !["capturing","held"].includes(name);
        turn.language.disabled = name !== "idle";
        turn.review.hidden = name !== "review";
        turn.draft.disabled = name !== "review";
        turn.send.disabled = name !== "review" || !canSend(turn);
        turn.readouts.hidden = name !== "reply";
        turn.cloud.disabled = !ttsLanguage(turn.reply) || !turn.ttsLanguages?.includes(ttsLanguage(turn.reply));
        turn.device.disabled = !turn.reply || !(window.mithiTTS?.selected(voicePreference()) || localVoice(turn.reply));
    }
    function canSend(turn) {
        const text = turn.draft.value.trim();
        return turn.scope === "tod" ? safeMessage(text) : Boolean(safeReply(text) && text.length<=2000);
    }
    function hold(turn) {
        if (!valid(turn) || turn.stage !== "capturing") return;
        clearTimeout(turn.timer); releaseMic(turn.recording);
        stage(turn,"held"); blip(turn,"Recording stopped at the limit. Choose Transcribe or Cancel; no audio has been sent.");
    }
    async function record(turn) {
        if (!valid(turn) || turn.stage !== "idle" || !micSupported) return;
        if(window.tinyAsrAutoSelected?.()){blip(turn,"Choose the configured service explicitly for this shared recording. Automatic device dictation uses the chat composer. No audio was sent.");return;}
        if (!window.confirm("Allow this one recording to be transcribed by shared Groq speech? No audio is sent until you stop and choose Transcribe. Shared limits apply.")) {
            blip(turn,"Not approved. Microphone and shared provider were not contacted."); return;
        }
        if (!valid(turn)) return;
        stage(turn,"checking"); blip(turn,"Checking this sign-in’s shared speech eligibility…");
        const check = startOp(turn,"status");
        try {
            const response = await workspaceFetch(PREFIX+"status",{method:"POST",signal:check.controller.signal});
            if (!current(turn,check)) return;
            fail(response);
            const status = await response.json();
            if (!current(turn,check)) return;
            if (status.available !== true || status.transcription !== true ||
                (turn.scope==="tod" && status.reviewedText !== true)) throw Error("Shared speech is unavailable for this sign-in.");
            turn.ttsLanguages = Array.isArray(status.ttsLanguages) ? status.ttsLanguages : [];
            finishOp(turn,check);
            const session = turn.recording = {chunks:[],frames:0,peak:0};
            stage(turn,"opening"); blip(turn,"Waiting for microphone permission. Cancel to stop.");
            const captureCurrent = () => valid(turn) && turn.recording === session && ["opening","capturing"].includes(turn.stage);
            await openMicrophone(session,captureCurrent,samples=>{
                if (!captureCurrent() || turn.stage !== "capturing") return;
                const room = turn.seconds*MIC_SAMPLE_RATE-session.frames;
                const part = samples.slice(0,room);
                for (const sample of part) session.peak = Math.max(session.peak,Math.abs(Number.isFinite(sample)?sample:0));
                session.chunks.push(part); session.frames+=part.length;
                if (session.frames >= turn.seconds*MIC_SAMPLE_RATE) hold(turn);
            },error=>{
                if(!captureCurrent())return;
                release(turn);stage(turn,"idle");
                blip(turn,(micCaptureMessage(error) || "Microphone disconnected. Check your input device, then retry.")+" No audio was sent.");
            },{requireSelectedDevice:true});
            if (!captureCurrent()) { releaseMic(session); return; }
            stage(turn,"capturing"); blip(turn,"Microphone active. Stop & transcribe when ready, or Cancel without sending.");
            turn.timer = setTimeout(()=>hold(turn),turn.seconds*1000);
        } catch(error) {
            if (valid(turn)) {
                release(turn); finishOp(turn,check); stage(turn,"idle");
                blip(turn,(micCaptureMessage(error) || "Could not start this reviewed recording.")+" No audio was sent; no automatic retry.");
            }
        }
    }
    async function transcribe(turn) {
        if (!valid(turn) || !["capturing","held"].includes(turn.stage) || !turn.recording) return;
        clearTimeout(turn.timer);
        const session = turn.recording;
        releaseMic(session);
        turn.recording = null;
        stage(turn,"transcribing");
        if (session.frames < 4800 || session.peak < MIN_DICTATION_PEAK) {
            session.chunks=[]; stage(turn,"idle"); blip(turn,"No usable speech captured. No audio sent."); return;
        }
        const body = encodeWav(session);
        session.chunks=[];
        const op = startOp(turn,"speech",id());
        blip(turn,"Transcribing the final audio only…");
        try {
            const response = await workspaceFetch(PREFIX+"transcribe",{method:"POST",signal:op.controller.signal,
                headers:{"Content-Type":"audio/wav","X-Shared-Voice-Request":op.rid,"X-Shared-Voice-Consent":"1","X-Speech-Language":turn.language.value},body});
            if (!current(turn,op)) return;
            fail(response); const data = await response.json();
            if (!current(turn,op)) return;
            if (data.outcome !== "transcript" || !safeReply(data.text) || data.text.length>2000) {
                stage(turn,"idle"); blip(turn,"No usable transcript returned. Nothing sent as a message or action."); return;
            }
            turn.draft.value=data.text.trim();
            stage(turn,"review"); blip(turn,"Review or edit the transcript. Nothing has been sent as text or run.");
            turn.draft.focus();
        } catch(e) {
            if (current(turn,op)) { stage(turn,"idle"); blip(turn,e.message || "Transcription unavailable."); }
        } finally { finishOp(turn,op); }
    }
    async function reviewed(turn) {
        if (!valid(turn) || turn.stage !== "review" || !canSend(turn)) return;
        const message = turn.draft.value.trim();
        if (turn.scope === "sky") {
            // Transfer only the editable draft. No execution or model request.
            close(false); turn.accept(message); return;
        }
        if (!window.confirm("Send only this reviewed text to the shared Groq text model? It receives no chat history, files, or tools. Shared limits apply.")) return;
        if (!valid(turn)) return;
        const op = startOp(turn,"text",id());
        stage(turn,"sending"); blip(turn,"Sending one reviewed text message…");
        try {
            const response = await workspaceFetch(TEXT,{method:"POST",signal:op.controller.signal,
                headers:{"Content-Type":"application/json"},body:JSON.stringify({requestId:op.rid,message,consent:true})});
            if (!current(turn,op)) return;
            fail(response); const data = await response.json();
            if (!current(turn,op)) return;
            if (!safeReply(data.reply)) throw Error("No usable reply.");
            turn.reply = data.reply; turn.response.textContent = data.reply;
            stage(turn,"reply"); blip(turn,"One reply received. This is not a continuous call or saved chat.");
        } catch(e) {
            if(current(turn,op)) {stage(turn,"review");blip(turn,e.message || "Shared text unavailable.");}
        } finally { finishOp(turn,op); }
    }
    async function readout(turn) {
        const language = ttsLanguage(turn.reply);
        if (!valid(turn) || turn.stage!=="reply" || turn.op || !language || !turn.ttsLanguages.includes(language)) return;
        if (!window.confirm("Send this reply text to shared Groq speech to create a short "+(language==="en"?"English":"Arabic")+" audio clip? Shared limits apply; playback is manual.")) return;
        if (!valid(turn)) return;
        clearPlayback(turn);
        const op = startOp(turn,"speech",id());
        turn.cloud.disabled = true; blip(turn,"Creating a short speech clip…");
        try {
            const response = await workspaceFetch(PREFIX+"tts",{method:"POST",signal:op.controller.signal,
                headers:{"Content-Type":"application/json","X-Shared-Voice-Request":op.rid,"X-Shared-Voice-Consent":"1"},
                body:JSON.stringify({text:turn.reply.trim(),language})});
            if (!current(turn,op)) return;
            fail(response);
            const cap=2097152, declared=Number(response.headers.get("Content-Length")||0);
            if (response.headers.get("Content-Type")!=="audio/wav" || declared>cap || !response.body) throw Error("Audio unavailable.");
            const reader=response.body.getReader(),chunks=[];let size=0;
            while(true) {
                const {done,value}=await reader.read();
                if(!current(turn,op)){await reader.cancel();return;}
                if(done)break;
                size+=value.byteLength;
                if(size>cap){await reader.cancel();throw Error("Audio unavailable.");}
                chunks.push(value);
            }
            if(size<44 || !current(turn,op))return;
            turn.url=URL.createObjectURL(new Blob(chunks,{type:"audio/wav"}));
            turn.audio.src=turn.url;turn.audio.hidden=false;
            blip(turn,"Audio clip ready. Press Play or Close.");
        } catch(e) {
            if(current(turn,op))blip(turn,e.message || "Speech unavailable.");
        } finally {
            if(current(turn,op))turn.cloud.disabled=false;
            finishOp(turn,op);
        }
    }
    function open(options) {
        if(window.tinyAsrAutoSelected?.()){showTurnStatus("Automatic private dictation uses the composer. Choose the configured speech service explicitly before shared voice.",true);return;}
        if (openTurn || !configured() || document.hidden || activeCall || pendingCallSetup || capture || assistantPaused ||
            !micSupported || chatSurface.hidden || window.skydiveMicActive?.()) return;
        if (options.scope==="tod" && activeThreadId!=="dot")return;
        if (typeof stopReading==="function") stopReading();
        const title=options.scope==="sky"?"Shared speech — review Sky Dive draft":"Shared voice — one reviewed turn";
        const dialog=prefNode("dialog",null,"settings-dialog pref-dialog");
        dialog.id="shared-voice-dialog";dialog.setAttribute("aria-label",title);
        const turn=openTurn={...options,account:window.account,owner:window.account.storageKey,context:workspaceSessionContext,
            thread:activeThreadId,epoch:threadEpoch,generation:assistantGeneration,dialog,focus:document.activeElement,reply:""};
        if(!valid(turn)){openTurn=null;return;}
        const heading=prefNode("h2",title),exit=prefButton("×",()=>close());exit.setAttribute("aria-label","Close reviewed voice");heading.append(exit);
        const summary=prefNode("p",options.scope==="sky"?"Record a single phrase (up to 20 seconds). Review the transcript before copying it to Sky Dive. No action runs automatically.":
            "Record one phrase (up to 60 seconds), review it, then choose whether to send one text message. No background call, saved chat history, tools or recap. Shared limits apply.");
        turn.language=prefNode("select");turn.language.setAttribute("aria-label","Speech language");
        languages.forEach((code,i)=>turn.language.add(new Option(names[i],code)));
        const preferred=(window.prefs?.speechLanguage||"").split("-")[0];
        turn.language.value=languages.includes(preferred)?preferred:"auto";
        turn.status=prefNode("p","Microphone is off. Record only when ready.");turn.status.setAttribute("role","status");
        turn.record=prefButton("Record one turn",()=>record(turn));
        turn.finish=prefButton("Stop & transcribe",()=>transcribe(turn));
        turn.review=prefNode("div");turn.draft=prefNode("textarea");turn.draft.setAttribute("aria-label","Review transcript");turn.draft.maxLength=2000;turn.draft.rows=4;
        turn.send=prefButton(options.scope==="sky"?"Copy reviewed draft":"Send reviewed text",()=>reviewed(turn));
        turn.draft.addEventListener("input",()=>{turn.send.disabled=!canSend(turn);});
        turn.review.append(turn.draft,turn.send);
        turn.response=prefNode("p");turn.response.style.whiteSpace="pre-wrap";turn.response.setAttribute("aria-live","polite");
        turn.readouts=prefNode("div");
        turn.device=prefButton("Play with a local device voice",async()=>{
            if(!valid(turn)||turn.stage!=="reply")return;
            if(window.mithiTTS?.selected(voicePreference())){
                const stopping=!!turn.mithiAbort;
                clearPlayback(turn);turn.device.textContent="Play with a local device voice";
                if(stopping)return;
                const ctrl=turn.mithiAbort=new AbortController();turn.device.textContent="Stop device voice";
                const replyCurrent=()=>valid(turn)&&turn.stage==="reply"&&!turn.recording;
                const notice=await window.mithiTTS.speak(spokenText(turn.reply),voicePreference(),ctrl.signal,()=>{},replyCurrent,()=>false,replyCurrent);
                if(turn.mithiAbort===ctrl){turn.mithiAbort=null;turn.device.textContent="Play with a local device voice";if(notice)blip(turn,notice);}
                return;
            }
            const voice=localVoice(turn.reply);if(!voice)return;
            clearPlayback(turn);const utterance=turn.utterance=new SpeechSynthesisUtterance(turn.reply);
            utterance.voice=voice;utterance.lang=voice.lang;window.speechSynthesis.speak(utterance);
        });
        turn.cloud=prefButton("Create shared English / Arabic audio",()=>readout(turn));
        turn.audio=prefNode("audio");turn.audio.controls=true;turn.audio.hidden=true;turn.audio.preload="none";
        turn.readouts.append(turn.device,turn.cloud,turn.audio,prefNode("p","Shared audio supports eligible short English or Arabic replies only. Other languages need an installed local device voice or text."));
        dialog.append(heading,summary,turn.language,turn.status,turn.record,turn.finish,turn.review,turn.response,turn.readouts,prefButton("Cancel turn",()=>close()));
        dialog.addEventListener("cancel",event=>{event.preventDefault();close();});
        dialog.addEventListener("close",()=>{if(openTurn===turn)close();});
        document.body.append(dialog);stage(turn,"idle");dialog.showModal();syncDictationUI();
        turn.guard=setInterval(()=>{if(!valid(turn))close(false);},200);
    }
    window.openSharedVoice=open;
    window.addEventListener("prefchange",()=>{if(openTurn&&window.tinyAsrAutoSelected?.())close(false);});
    window.addEventListener("threadchange",()=>close(false));
    window.addEventListener("pagehide",()=>close(false));
    window.addEventListener("storage",event=>{if(event.key==="chattpg-workspace-changed")close(false,false);});
    document.addEventListener("visibilitychange",()=>{if(document.hidden)close(false);else window.syncSharedVoiceEntry();});
    window.syncSharedVoiceEntry();
})();
