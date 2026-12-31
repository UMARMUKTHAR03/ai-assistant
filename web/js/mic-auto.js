"use strict";
// Automatic device dictation is independent of provider selection. The
// current bounded pilot covers the normal and TOD chat composers, not the
// managed call's authoritative WAV receipt or reviewed Sky Dive actions.
window.tinyAsrAutoSelected=()=>window.prefs?.sttEngine==="tinyasr-auto";
const AUTO_LID_FRAMES=12*16000, AUTO_STEP_FRAMES=2*16000;
const autoScope=()=>({account:window.account,context:workspaceSessionContext,thread:activeThreadId,epoch:threadEpoch,generation:assistantGeneration});
const autoScopeCurrent=scope=>scope.account===window.account&&scope.context===workspaceSessionContext&&scope.thread===activeThreadId&&scope.epoch===threadEpoch&&scope.generation===assistantGeneration&&!workspaceSessionBlocked&&!document.hidden&&!assistantPaused;
function autoSetupAvailable(){
    return Boolean(window.publisherVoice?.enabled && navigator.serviceWorker && navigator.locks && self.caches &&
        !window.personalProvider && !personalSTT() && (ownerDictationConfigured() || location.hostname==="127.0.0.1"&&micConfig?.ready) && !otherCaptureOwnsMicrophone());
}
// Only the explicitly installed language code is remembered in this tab,
// scoped to the current account. It is a cache startup hint, never a forced
// language or a mic grant; no audio, transcript, or server preference write.
const autoSpeechHintKey="chattpg-auto-speech-hint-v1";
const autoSpeechHintScope=()=>workspaceSessionBlocked?"":window.account&&typeof workspaceSessionContext==="string"&&
    /^[a-f0-9]{64}$/.test(workspaceSessionContext)&&window.account.sessionContext===workspaceSessionContext?
    workspaceSessionContext:!window.account&&!workspaceSessionContext&&location.hostname==="127.0.0.1"?"local":"";
function rememberAutoSpeechHint(lang){
    const scope=autoSpeechHintScope();
    if(scope&&window.tinyAsrAutoSelected()&&typeof lang==="string"&&/^[\p{L}\p{N}_-]{2,28}$/u.test(lang))
        try{sessionStorage.setItem(autoSpeechHintKey,JSON.stringify({scope,lang}));}catch{}
}
function forgetAutoSpeechHint(){try{sessionStorage.removeItem(autoSpeechHintKey);}catch{}}
window.addEventListener("threadchange",()=>{if(workspaceSessionBlocked)forgetAutoSpeechHint();});
function readAutoSpeechHint(catalog){
    const scope=autoSpeechHintScope();
    if(!scope)return "";
    try{
        const raw=sessionStorage.getItem(autoSpeechHintKey);if(!raw||raw.length>256)return "";
        const saved=JSON.parse(raw);
        if(saved?.scope!==scope){forgetAutoSpeechHint();return "";}
        if(typeof saved.lang==="string"&&Object.hasOwn(catalog.languageToPack,saved.lang))return saved.lang;
    }catch{}
    return "";
}
let autoSetupDialog=null,autoOverride=null;
function offerAutoDictation(force=false){
    if(!autoSetupAvailable()||capture||window.tinyAsrSelected()||window.tinyAsrAutoSelected()||autoSetupDialog)return false;
    if(!force&&window.prefs?.deviceDictationChoice==="configured")return false;
    const scope=autoScope(),valid=()=>autoScopeCurrent(scope)&&autoSetupAvailable()&&!capture;
    const dlg=autoSetupDialog=prefDialog("Choose dictation");
    dlg.append(prefNode("p","Automatic private speech detects supported spoken languages on this device. Enable a small language detector once; a matching speech model is downloaded only after you consent. It never uploads your voice. Automatic detection covers normal and TOD dictation and eligible foreground ordinary local or connected-model calls. Managed shared calls and Sky Dive still require an explicit supported speech setting; choosing automatic mode does not silently switch them to another service."),
        prefNode("p",ownerDictationConfigured()?"Configured shared speech has strict free limits; live text may be unavailable. No paid fallback.":"Keep using the configured speech service, or install private automatic speech."),
        prefButton("Enable automatic speech",()=>{if(!valid())return dlg.close();dlg.close();window.publisherVoice.dialog("lid",{enableAuto:true});}),
        prefButton(ownerDictationConfigured()?"Continue limited speech":"Continue configured speech",async()=>{if(!valid())return dlg.close();try{await savePreferences({deviceDictationChoice:"configured",sttEngine:"configured"},valid);if(valid())showMicNotice("Configured speech selected. Tap the microphone to speak. Limits may apply.");}catch{if(valid())showMicError("Could not save your speech choice. No audio was sent.");}finally{if(dlg.open)dlg.close();}}),
        prefButton("Cancel",()=>dlg.close()));
    dlg.addEventListener("close",()=>{if(autoSetupDialog===dlg)autoSetupDialog=null;},{once:true});
    // Account/visibility changes close the choice without downloading or
    // selecting a service in another workspace.
    const watch=setInterval(()=>{if(!valid()&&dlg.open)dlg.close();},250);
    dlg.addEventListener("close",()=>clearInterval(watch),{once:true});
    return true;
}
function autoQuotaAction(message){
    if(!capture&&typeof message==="string"&&message.includes("Shared speech limit reached. No automatic retry or fallback.")&&autoSetupAvailable()&&!window.tinyAsrAutoSelected()){
        const b=document.createElement("button");b.type="button";b.className="turn-model-action auto-voice-action";b.textContent="Use private speech";
        b.addEventListener("click",()=>offerAutoDictation(true));micStatus.append(" ",b);
    }
}
function autoDisplayLanguage(code){
    try{return new Intl.DisplayNames(["en"],{type:"language"}).of(code)||code;}catch{return code;}
}
function autoMapLanguage(code,catalog){
    const canonical=({no:"no-Bokmål",zh:"zh-Hans",uz:"uz-Cyrl"})[code]||code;
    return Object.hasOwn(catalog.languageToPack,canonical)?canonical:"";
}
function autoClear(s){
    autoCancelWarm(s);s.autoLid?.close();s.autoLid=null;for(const part of s.autoPCM||[])part.fill(0);s.autoPCM=[];s.autoPendingFrames=0;s.autoStrong=null;s.autoConflict=false;
}
const autoSpeechCurrent=s=>tinyCurrent(s)&&s.autoTiny;
async function openTinyLidSession(s,owns=()=>autoSpeechCurrent(s)){
    const current=()=>owns()&&!s.abort.signal.aborted;
    if(!current()||!await window.publisherVoice?.have("lid")||!current())throw Error("Install the automatic language detector first.");
    const worker=new Worker("/voice-install/lid-worker.js");
    let ended=false,seq=0,pending=null;
    function close(){
        if(ended)return;ended=true;
        if(pending){clearTimeout(pending.timer);pending.reject(Error("Language detection cancelled."));pending=null;}
        s.abort.signal.removeEventListener("abort",close);worker.terminate();
    }
    s.abort.signal.addEventListener("abort",close,{once:true});
    worker.onerror=close;worker.onmessageerror=close;
    worker.onmessage=({data:m})=>{
        if(!current()||!pending||m?.id!==pending.id)return close();
        const op=pending;pending=null;clearTimeout(op.timer);
        if(m.error){op.reject(Error("Private language detection failed."));close();return;}
        op.resolve(m.result);
    };
    function ask(op,pcm=null){
        if(ended||!current()||pending)return Promise.reject(Error("Language detection unavailable."));
        return new Promise((resolve,reject)=>{
            const id=++seq,timer=setTimeout(close,12000);pending={id,timer,resolve,reject};
            try{worker.postMessage({id,op,pcm},pcm?[pcm.buffer]:[]);}catch{close();}
        });
    }
    try{if((await ask("init"))?.classes!==79||!current())throw Error("Language detector unavailable.");}
    catch(e){close();throw e;}
    return {
        close,
        async predict(pcm){
            const r=await ask("predict",pcm);
            if(!current()||!Number.isFinite(r?.voiced)||r.voiced<0||r.voiced>12||!Number.isSafeInteger(r.memory)||r.memory>64*1048576)throw Error("Invalid language result.");
            if(!r.final)return {voiced:r.voiced,code:"",p:0,gap:0};
            const scores=r.final.top;
            if(!Array.isArray(scores)||scores.length!==3||scores.some(x=>!Array.isArray(x)||x.length!==2||typeof x[0]!=="string"||!/^[-a-zA-Z]{2,20}$/.test(x[0])||!Number.isFinite(x[1])||x[1]<0||x[1]>1)||scores[0][1]<scores[1][1]||scores[1][1]<scores[2][1])throw Error("Invalid language probabilities.");
            return {voiced:r.voiced,code:scores[0][0],p:scores[0][1],gap:scores[0][1]-scores[1][1]};
        }
    };
}
function autoFlatten(s){
    const pcm=new Float32Array(s.autoPendingFrames);let offset=0;
    for(const part of s.autoPCM){pcm.set(part,offset);offset+=part.length;}
    return pcm;
}
function autoNextLanguage(s){
    if(autoOverride&&autoScopeCurrent(autoOverride.scope)){const lang=autoOverride.lang;autoOverride=null;return lang;}
    autoOverride=null;return "";
}
function autoInstallDetected(s,lang){
    if(!autoSpeechCurrent(s))return;
    // No recorded PCM is retained through an installation. The user sees
    // which language was detected and explicitly chooses the one download.
    const scope=autoScope();
    cancelMic((s.autoManualOverride?"Selected ":"Detected ")+autoDisplayLanguage(lang)+". Install this language once, then speak again. No voice audio was uploaded.",false);
    if(autoScopeCurrent(scope)&&window.tinyAsrAutoSelected())window.publisherVoice.dialog("asr",{lang,source:s.autoManualOverride?"chosen":"detected"});
}
async function autoAskLanguage(s,message){
    if(!autoSpeechCurrent(s))return;
    const scope=autoScope(),catalog=s.autoCatalog;
    cancelMic(message+" No audio was uploaded. Try again or choose a language for one recording.",false);
    if(!autoScopeCurrent(scope)||!window.tinyAsrAutoSelected())return;
    const dlg=prefDialog("Language not clear");
    dlg.append(prefNode("p","Please speak a longer single-language phrase, or choose a language just for your next recording. Nothing was uploaded."));
    const select=document.createElement("select");select.setAttribute("aria-label","Language for next recording");
    const blank=document.createElement("option");blank.value="";blank.textContent="Choose language";select.append(blank);
    for(const code of Object.keys(catalog.languageToPack).sort((a,b)=>autoDisplayLanguage(a).localeCompare(autoDisplayLanguage(b)))){
        const option=document.createElement("option");option.value=code;option.textContent=autoDisplayLanguage(code)+" ("+code+")";select.append(option);
    }
    dlg.append(select,prefButton("Use once",async()=>{
        const lang=select.value;if(!Object.hasOwn(catalog.languageToPack,lang)||!autoScopeCurrent(scope)||!window.tinyAsrAutoSelected())return;
        autoOverride={scope,lang};dlg.close();
        if(!await window.publisherVoice.have("asr",lang)){
            if(autoScopeCurrent(scope)&&autoOverride?.lang===lang)window.publisherVoice.dialog("asr",{lang,source:"chosen"});
        }else if(autoScopeCurrent(scope))showMicNotice("Language selected for one recording. Tap the microphone to speak.");
    }),prefButton("Speak again",()=>dlg.close()));
    const watch=setInterval(()=>{if(!autoScopeCurrent(scope)&&dlg.open)dlg.close();},250);
    dlg.addEventListener("close",()=>clearInterval(watch),{once:true});
}
async function autoDrain(s){
    if(!s.tinyEngine||!autoSpeechCurrent(s))return;
    if(s.autoDrain)return s.autoDrain;
    const task=(async()=>{
        while(autoSpeechCurrent(s)&&s.autoPendingFrames){
            const pcm=autoFlatten(s);s.autoPCM=[];s.autoPendingFrames=0;
            try{await s.tinyEngine.write(pcm);}finally{pcm.fill(0);}
        }
    })();
    s.autoDrain=task;
    try{await task;}finally{if(s.autoDrain===task)s.autoDrain=null;}
}
// Once a first strong voiced observation suggests a language, prepare only
// that already installed verified decoder. No PCM is fed until normal stable
// confidence/ownership checks succeed. Never download/cycle speculative packs.
function autoCancelWarm(s){
    const warm=s.autoWarm;if(!warm)return;s.autoWarm=null;warm.controller.abort();warm.engine?.cancel();
}
function autoWarmLanguage(s,lang){
    if(typeof AbortSignal.any!=="function"||s.autoWarmAttempted||s.autoWarm||s.tinyEngine||!autoSpeechCurrent(s))return;
    s.autoWarmAttempted=true;
    const warm={lang,controller:new AbortController(),engine:null,promoted:false,started:false};s.autoWarm=warm;
    const current=()=>autoSpeechCurrent(s)&&!warm.controller.signal.aborted&&(s.autoWarm===warm||warm.promoted);
    const signal=AbortSignal.any([s.abort.signal,warm.controller.signal]);
    warm.ready=(async()=>{
        if(!current()||!await window.publisherVoice.have("asr",lang)||!current()||
            !await verifyDictationContext(s,signal)||!current())return null;
        warm.started=true;
        const engine=await window.openTinyAsrSession({lang,autoScope:true,rememberModel:s.tinyRemember,abortSignal:signal,isCurrent:current,
            onError:message=>{if(warm.promoted&&current())tinyStopCapture(s,message);},
            onPreview:text=>{if(warm.promoted&&current()){s.tinyLatest=text;askTinyPreview(s);}}});
        if(!current()){engine.cancel();return null;}warm.engine=engine;return engine;
    })().catch(()=>null);
}
async function autoUseLanguage(s,lang){
    if(!autoSpeechCurrent(s)||s.tinyEngine)return;
    if(!await window.publisherVoice.have("asr",lang)){
        autoCancelWarm(s);if(autoSpeechCurrent(s))autoInstallDetected(s,lang);return;
    }
    if(!autoSpeechCurrent(s)||!await verifyDictationContext(s,s.abort.signal)||!autoSpeechCurrent(s))throw Error("Dictation session could not be confirmed.");
    s.tinyLang=lang;s.autoLid?.close();s.autoLid=null;
    showMicNotice((s.autoManualOverride?"Selected ":"Detected ")+autoDisplayLanguage(lang)+". Preparing private live text…");
    let engine=null,promote=null;
    if(s.autoWarm?.lang===lang){
        const warm=s.autoWarm;engine=await warm.ready;
        if(!autoSpeechCurrent(s)||s.autoWarm!==warm){engine?.cancel();return;}
        if(engine)promote=warm;
        else{const attempted=warm.started;autoCancelWarm(s);if(attempted)throw Error("Retained decoder could not be prepared. Retry explicitly.");}
    }else autoCancelWarm(s);
    if(!engine)engine=await window.openTinyAsrSession({lang,autoScope:true,rememberModel:s.tinyRemember,abortSignal:s.abort.signal,isCurrent:()=>autoSpeechCurrent(s),
        onError:message=>tinyStopCapture(s,message),onPreview:text=>{if(autoSpeechCurrent(s)){s.tinyLatest=text;askTinyPreview(s);}}});
    // Slow retained-worker readiness may outlive the actual HttpOnly
    // cookie even when this page's account object has not changed. Recheck
    // the exact session immediately before any captured PCM can be fed.
    if(!autoSpeechCurrent(s)||promote&&s.autoWarm!==promote||!await verifyDictationContext(s,s.abort.signal)||
        !autoSpeechCurrent(s)||promote&&s.autoWarm!==promote){
        engine.cancel();tinyStopCapture(s,"Dictation session could not be confirmed. No audio was uploaded.");return;
    }
    if(promote){promote.promoted=true;s.autoWarm=null;}
    s.tinyEngine=engine;showMicNotice(s.phase==="held"?"Microphone paused. Processing private text locally; choose Stop to finish or Cancel.":(s.autoManualOverride?"Selected ":"Detected ")+autoDisplayLanguage(lang)+". Speech stays on this device.");
    await autoDrain(s);
}
async function autoDetect(s,final=false){
    if(!autoSpeechCurrent(s)||s.tinyEngine||!s.autoLid)return;
    if(s.autoEval)return s.autoEval;
    const count=s.autoPendingFrames; if(!count)return;
    const task=(async()=>{
        const pcm=autoFlatten(s);
        const result=await s.autoLid.predict(pcm);
        if(!autoSpeechCurrent(s))return;
        const lang=autoMapLanguage(result.code,s.autoCatalog),strong=result.voiced>=2&&result.p>=.80&&result.gap>=.20;
        // No early preview until two different-length confident observations
        // agree; short clips can confidently be wrong. Never switch a running
        // decoder. A final low-confidence result explicitly asks the user.
        const stable=strong&&lang&&s.autoStrong?.lang===lang&&count-s.autoStrong.frames>=16000&&result.voiced-s.autoStrong.voiced>=1&&!s.autoConflict;
        if(strong){
            if(s.autoWarm&&s.autoWarm.lang!==lang)autoCancelWarm(s);
            if(s.autoStrong&&s.autoStrong.lang!==lang){s.autoConflict=true;autoCancelWarm(s);}
            if(!s.autoStrong||s.autoStrong.lang!==lang||result.voiced-s.autoStrong.voiced>=1)s.autoStrong={lang,frames:count,voiced:result.voiced};
            if(!final&&lang&&!s.autoConflict&&!stable)autoWarmLanguage(s,lang);
        }
        if(stable||final&&strong&&lang&&!s.autoConflict){await autoUseLanguage(s,lang);return;}
        if(final){
            if(strong&&!lang){cancelMic("Detected language is not available in this private speech model. No audio was uploaded.",false);return;}
            if(result.voiced<.25){cancelMic("No spoken language detected. Speak again. No audio was uploaded.",false);return;}
            await autoAskLanguage(s,"Could not identify the language confidently.");
        }
    })();
    s.autoEval=task;
    try{await task;}finally{if(s.autoEval===task)s.autoEval=null;
        if(autoSpeechCurrent(s)&&!s.tinyEngine&&s.phase==="recording"&&s.autoPendingFrames>=s.autoNext&&s.autoPendingFrames>count){s.autoNext=s.autoPendingFrames+AUTO_STEP_FRAMES;void autoDetect(s).catch(()=>tinyStopCapture(s,"Private language detection failed. No audio was uploaded."));}}
}
function autoCaptureSamples(s,data){
    if(!autoSpeechCurrent(s)||s.phase!=="recording")return;
    const room=Math.min(60*16000-s.totalFrames,s.tinyEngine?AUTO_LID_FRAMES-s.autoPendingFrames:AUTO_LID_FRAMES-s.totalFrames);
    const part=data.slice(0,Math.max(0,room));if(part.length){
        s.autoPCM.push(part);s.autoPendingFrames+=part.length;s.totalFrames+=part.length;let peak=0;for(const v of part)peak=Math.max(peak,Math.abs(v));
        if(peak>MIN_DICTATION_PEAK)s.anySignal=true;
        if(performance.now()-s.meterUpdated>60){s.meterUpdated=performance.now();s.levels.shift();s.levels.push(Math.max(.08,Math.min(1,peak*3)));drawWaveform(s.levels);}
    }
    if(s.tinyEngine){void autoDrain(s).catch(()=>tinyStopCapture(s,"Device could not keep up. No audio was uploaded."));}
    else if(!s.autoEval&&s.autoPendingFrames>=s.autoNext){
        s.autoNext=s.autoPendingFrames+AUTO_STEP_FRAMES;void autoDetect(s).catch(()=>tinyStopCapture(s,"Private language detection failed. No audio was uploaded."));
    }
    if(s.totalFrames>=60*16000||!s.tinyEngine&&s.totalFrames>=AUTO_LID_FRAMES||s.autoPendingFrames>=AUTO_LID_FRAMES){
        tinyHold(s);if(capture===s)showMicNotice("Microphone paused. Stop to finish the language check or Cancel.");
    }
}
async function beginAutoTinyCapture(s){
    try{
        s.autoPCM=[];s.autoPendingFrames=0;s.autoNext=AUTO_STEP_FRAMES;s.autoCatalog=await window.getTinyAsrCatalog(s.abort.signal);
        if(!autoSpeechCurrent(s))return tinyStopCapture(s);
        if(!await window.publisherVoice?.have("lid")){
            const scope=autoScope();tinyStopCapture(s,"Install private language detection once, then tap the microphone.");
            if(autoScopeCurrent(scope))window.publisherVoice?.dialog("lid",{enableAuto:true});return;
        }
        showMicNotice("Preparing private language detection. Microphone is off.");
        const override=autoNextLanguage(s);
        if(override){
            s.autoManualOverride=true;
            if(!await window.publisherVoice.have("asr",override)){autoInstallDetected(s,override);return;}
            await autoUseLanguage(s,override);
        }else{
            const hint=readAutoSpeechHint(s.autoCatalog);
            if(hint&&await window.publisherVoice.have("asr",hint)&&autoSpeechCurrent(s)){
                showMicNotice("Preparing your installed private language model. Microphone is off.");
                const lid=openTinyLidSession(s);
                // Both workers consume public verified bytes only. The mic is
                // still OFF, and the ASR worker receives no PCM until LID
                // independently confirms a stable language for this recording.
                autoWarmLanguage(s,hint);s.autoLid=await lid;
                const warm=s.autoWarm,ready=await warm?.ready;
                if(!autoSpeechCurrent(s))return tinyStopCapture(s);
                if(!ready){
                    const started=warm?.started;autoCancelWarm(s);
                    if(started){forgetAutoSpeechHint();tinyStopCapture(s,"Installed speech model could not be prepared. Tap again to retry or reinstall it in Voice. No microphone was opened.");return;}
                    s.autoWarmAttempted=false;
                }
            }else{
                if(!autoSpeechCurrent(s))return tinyStopCapture(s);
                s.autoLid=await openTinyLidSession(s);
            }
        }
        if(!autoSpeechCurrent(s)||!await verifyDictationContext(s,s.abort.signal)||!autoSpeechCurrent(s))return tinyStopCapture(s);
        s.ownerTimer=setTimeout(()=>tinyHold(s),60000);
        await openMicrophone(s,()=>autoSpeechCurrent(s),data=>autoCaptureSamples(s,data),error=>tinyStopCapture(s,((typeof micCaptureMessage==="function"&&micCaptureMessage(error))||"Microphone stopped.")+" No audio was uploaded."),
            {verifyGrant:()=>verifyDictationContext(s,s.abort.signal)});
        if(!autoSpeechCurrent(s)||!await verifyDictationContext(s,s.abort.signal)||!autoSpeechCurrent(s))return tinyStopCapture(s);
        s.phase="recording";syncDictationUI();if(!s.tinyEngine)showMicNotice("Listening. Identifying spoken language…");
    }catch(e){const reason=typeof micCaptureMessage==="function"&&micCaptureMessage(e);tinyStopCapture(s,reason?reason+" No audio was uploaded.":"Automatic device speech could not start. No audio was uploaded. Retry after checking the microphone and installed language detector.");}
}
async function finishAutoTiny(s){
    if(s.autoEval)await s.autoEval;
    if(!autoSpeechCurrent(s))return null;
    if(!s.tinyEngine){
        if(!s.autoPendingFrames){tinyStopCapture(s,"No usable microphone signal. No audio was uploaded.");return null;}
        await autoDetect(s,true);
    }
    if(!autoSpeechCurrent(s)||!s.tinyEngine)return null;
    await autoDrain(s);
    if(!autoSpeechCurrent(s))return null;
    return s.tinyEngine.finish();
}
