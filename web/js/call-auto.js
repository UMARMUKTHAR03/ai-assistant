"use strict";
// Ordinary device calls only. Managed shared voice has its own authoritative
// audio receipt; never route client transcripts into that endpoint.
const callAutoCurrent=(call,turn)=>call.tinyAuto&&call.tinyTurn===turn&&callMediaAllowed(call)&&
    !document.hidden&&!assistantPaused&&!call.muted&&!turn.tinyAbort.signal.aborted;
function clearAutoCallPCM(turn){
    if(!turn)return;
    turn.autoLid?.close();turn.autoLid=null;
    cancelAutoCallWarm(turn);
    for(const part of turn.autoPCM||[])part.fill(0);
    turn.autoPCM=[];turn.autoPendingFrames=0;
    turn.autoPreview=null;
}
function cancelAutoCallWarm(turn){
    const warm=turn.autoWarm;if(!warm)return;
    turn.autoWarm=null;warm.controller.abort();warm.engine?.cancel();
}
function retireAutoCall(call,turn,message,lang=""){
    if(!callAutoCurrent(call,turn))return;
    const visible=callViewVisible(call),scope=autoScope();
    endCall(false);
    if(visible)showTurnStatus(message+" No current speech was sent.",true);
    if(lang&&visible&&autoScopeCurrent(scope)&&window.tinyAsrAutoSelected()&&!activeCall)
        window.publisherVoice.dialog("asr",{lang,source:"detected"});
}
async function prepareAutoCallLanguage(call,turn,current){
    turn.autoPCM=[];turn.autoPendingFrames=0;turn.autoNext=AUTO_STEP_FRAMES;
    turn.autoCatalog=await window.getTinyAsrCatalog(turn.tinyAbort.signal);
    if(!current())throw Error("Call session changed.");
    turn.autoLid=await openTinyLidSession({abort:turn.tinyAbort},()=>callAutoCurrent(call,turn));
    if(!current())throw Error("Call session changed.");
    const hint=readAutoSpeechHint(turn.autoCatalog);
    if(hint&&typeof AbortSignal.any==="function"&&await window.publisherVoice.have("asr",hint)&&current()){
        const warm={lang:hint,controller:new AbortController(),engine:null,promoted:false};turn.autoWarm=warm;
        const owns=()=>callAutoCurrent(call,turn)&&!warm.controller.signal.aborted&&(turn.autoWarm===warm||warm.promoted);
        if(!await confirmTinyCallAccount(call,turn)||!owns())throw Error("Call account changed.");
        warm.engine=await window.openTinyAsrSession({lang:hint,autoScope:true,rememberModel:true,mode:"stream",
            isCurrent:owns,abortSignal:AbortSignal.any([turn.tinyAbort.signal,warm.controller.signal]),
            onPreview:text=>{if(warm.promoted&&owns())turn.autoPreview?.(text);},
            onError:()=>{if(warm.promoted&&owns())stopTinyCallFailure(call,turn);}});
        if(!owns()||!await confirmTinyCallAccount(call,turn)||!owns()){warm.engine.cancel();throw Error("Call account changed.");}
    }
}
function flattenAutoCallPCM(turn){
    const out=new Float32Array(turn.autoPendingFrames);let at=0;
    for(const part of turn.autoPCM){out.set(part,at);at+=part.length;}return out;
}
async function drainAutoCall(call,turn){
    if(!callAutoCurrent(call,turn)||!turn.tinySession)return;
    if(turn.autoDrain)return turn.autoDrain;
    const task=(async()=>{
        while(callAutoCurrent(call,turn)&&turn.autoPendingFrames){
            const pcm=flattenAutoCallPCM(turn);
            for(const part of turn.autoPCM)part.fill(0);
            turn.autoPCM=[];turn.autoPendingFrames=0;
            try{await turn.tinySession.write(pcm);}finally{pcm.fill(0);}
        }
    })();
    turn.autoDrain=task;try{await task;}finally{if(turn.autoDrain===task)turn.autoDrain=null;}
}
async function useAutoCallLanguage(call,turn,lang){
    if(!callAutoCurrent(call,turn)||turn.tinySession)return;
    if(!await confirmTinyCallAccount(call,turn)||!callAutoCurrent(call,turn))throw Error("Call account changed.");
    const installed=await window.publisherVoice.have("asr",lang);
    // A detected language is user speech metadata. Recheck the actual
    // account after asynchronous pack status, before even showing its UI.
    if(!callAutoCurrent(call,turn)||!await confirmTinyCallAccount(call,turn)||!callAutoCurrent(call,turn))throw Error("Call account changed.");
    if(!installed){
        retireAutoCall(call,turn,"Detected "+autoDisplayLanguage(lang)+". Install this language, then start the call again.",lang);
        return;
    }
    turn.autoLid?.close();turn.autoLid=null;
    const warm=turn.autoWarm?.lang===lang?turn.autoWarm:null;
    if(!warm)cancelAutoCallWarm(turn);
    const engine=warm?.engine||await window.openTinyAsrSession({lang,autoScope:true,rememberModel:true,mode:"stream",
        isCurrent:()=>callAutoCurrent(call,turn),abortSignal:turn.tinyAbort.signal,
        onPreview:text=>{if(callAutoCurrent(call,turn))turn.autoPreview?.(text);},
        onError:()=>{if(callAutoCurrent(call,turn))stopTinyCallFailure(call,turn);}});
    if(!callAutoCurrent(call,turn)||!await confirmTinyCallAccount(call,turn)||!callAutoCurrent(call,turn)||warm&&turn.autoWarm!==warm){
        engine.cancel();throw Error("Call account changed.");
    }
    if(warm){warm.promoted=true;turn.autoWarm=null;}
    turn.autoLang=lang;turn.tinySession=engine;
    if(callViewVisible(call)&&call.recording===turn)showCall(call,"Listening","Detected "+autoDisplayLanguage(lang)+". Microphone audio stays here.");
    await drainAutoCall(call,turn);
}
async function detectAutoCallLanguage(call,turn,final=false){
    if(!callAutoCurrent(call,turn)||turn.tinySession||!turn.autoLid)return;
    if(turn.autoEval)return turn.autoEval;
    const count=turn.autoPendingFrames;if(!count)return;
    const task=(async()=>{
        const r=await turn.autoLid.predict(flattenAutoCallPCM(turn));
        if(!callAutoCurrent(call,turn))return;
        const lang=autoMapLanguage(r.code,turn.autoCatalog),strong=r.voiced>=2&&r.p>=.80&&r.gap>=.20;
        const stable=strong&&lang&&turn.autoStrong?.lang===lang&&count-turn.autoStrong.frames>=16000&&r.voiced-turn.autoStrong.voiced>=1&&!turn.autoConflict;
        if(strong){
            if(turn.autoWarm&&turn.autoWarm.lang!==lang)cancelAutoCallWarm(turn);
            if(turn.autoStrong&&turn.autoStrong.lang!==lang){turn.autoConflict=true;cancelAutoCallWarm(turn);}
            if(!turn.autoStrong||turn.autoStrong.lang!==lang||r.voiced-turn.autoStrong.voiced>=1)turn.autoStrong={lang,frames:count,voiced:r.voiced};
        }
        if(stable||final&&strong&&lang&&!turn.autoConflict){await useAutoCallLanguage(call,turn,lang);return;}
        if(final)retireAutoCall(call,turn,"Could not identify a supported spoken language confidently. Try a longer single-language phrase or use editable dictation.");
    })();
    turn.autoEval=task;
    try{await task;}finally{if(turn.autoEval===task)turn.autoEval=null;
        if(callAutoCurrent(call,turn)&&call.recording===turn&&!turn.tinySession&&turn.autoPendingFrames>=turn.autoNext&&turn.autoPendingFrames>count){
            turn.autoNext=turn.autoPendingFrames+AUTO_STEP_FRAMES;
            void detectAutoCallLanguage(call,turn).catch(()=>stopTinyCallFailure(call,turn));
        }}
}
function feedAutoCallLanguage(call,turn,slices){
    if(!callAutoCurrent(call,turn))return false;
    for(const chunk of slices){
        if(!chunk.length)continue;
        if(turn.autoPendingFrames+chunk.length>AUTO_LID_FRAMES){
            retireAutoCall(call,turn,"Private speech buffer limit reached. Retry with a shorter phrase.");return false;
        }
        turn.autoPCM.push(chunk.slice());turn.autoPendingFrames+=chunk.length;
    }
    if(turn.tinySession)void drainAutoCall(call,turn).catch(()=>stopTinyCallFailure(call,turn));
    else if(!turn.autoEval&&turn.autoPendingFrames>=turn.autoNext){
        turn.autoNext=turn.autoPendingFrames+AUTO_STEP_FRAMES;
        void detectAutoCallLanguage(call,turn).catch(()=>stopTinyCallFailure(call,turn));
    }
    return true;
}
async function finishAutoCallLanguage(call,turn){
    if(turn.autoEval)await turn.autoEval;
    if(!callAutoCurrent(call,turn))return "";
    if(!turn.tinySession)await detectAutoCallLanguage(call,turn,true);
    if(!callAutoCurrent(call,turn)||!turn.tinySession)return "";
    await drainAutoCall(call,turn);
    if(!callAutoCurrent(call,turn))return "";
    return turn.tinySession.finish();
}
