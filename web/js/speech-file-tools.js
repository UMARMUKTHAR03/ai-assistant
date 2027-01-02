/* Private selected/local PCM WAV speech review. Reuses the existing exact
   TinyASR file session and PCM parser; no recording, upload, model fallback
   or automatic pack installation. Legacy manual entry keeps its old scope. */
(()=>{
"use strict";
const CAP=12*1024*1024,SOURCE_MS=10000,SESSION_MS=5000,JOB_MS=120000,MAX_TEXT=20000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localFiles=new WeakSet();
let active=null;
const validName=n=>typeof n==="string"&&n.length>=5&&n.length<=160&&/\.wav$/i.test(n)&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(n);
const local=f=>f instanceof File&&validName(f.name)&&Number.isSafeInteger(f.size)&&f.size>=44&&f.size<=CAP&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const selectedSource=files=>Array.isArray(files)&&files.length===1&&local(files[0])&&files[0].size<=ATTACHMENT_UPLOAD_BYTES&&localFiles.has(files[0]);
window.noteSpeechFileLocalFiles=files=>{for(const f of files)if(local(f))localFiles.add(f);};
const idle=()=>!workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&canStartWorkspaceCapture()&&!assistantPaused&&!input.disabled&&!input.readOnly&&!readingFiles&&!composing&&!capture&&!activeCall&&!activeSendingTurn()&&!document.hidden&&!chat.hidden&&!window.providerMutationBusy?.();
const privateScope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&
    activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!activeReplyQuote&&!handleCallText&&idle()&&typeof FileReader==="function"&&Boolean(window.crypto?.subtle)&&typeof Worker==="function"&&window.isSecureContext;
const legacyScope=()=>chatReady&&idle()&&typeof FileReader==="function"&&Boolean(window.crypto?.subtle)&&typeof Worker==="function"&&window.isSecureContext;
const selectedEngine=()=>Boolean(window.tinyAsrSelected?.()&&window.tinyAsrLanguage?.()&&typeof window.openTinyAsrSession==="function");
function intent(raw){
    if(typeof raw!=="string"||raw.length>160||/[\r\n]/.test(raw))return false;
    const t=raw.trim().toLowerCase().replace(/^please +/,"").replace(/[.!]$/,"");
    return /^(?:transcribe|convert to text) (?:this |the |attached )?(?:wav(?: file| recording)?|audio(?: file| recording)?|speech recording|recording)(?: on (?:this|my) device)?$/.test(t)||
        /^transcribe (?:this |the |attached )?(?:wav(?: file| recording)?|audio(?: file| recording)?|recording) to text$/.test(t)||
        /^இந்த (?:ஆடியோவை|ஒலிப்பதிவை|wav கோப்பை) (?:எழுத்தாக|உரையாக) மாற்று$/.test(t);
}
window.speechFileSelection=files=>privateScope()&&selectedSource(files);
window.speechFileDraftRoute=(raw,files)=>{
    if(!intent(raw)||!privateScope()||!Array.isArray(files))return null;
    if(files.length&&!selectedSource(files))return "refuse";
    if(!selectedEngine())return "setup";
    return files.length?"transcribe":"missing";
};
window.routeDeviceSpeechFile=(raw,files)=>{
    if(!intent(raw))return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(!privateScope()||files.length&&!selectedSource(files)){
        showTurnStatus("Choose one local 16-bit PCM WAV in an ordinary signed-in General chat. No audio or chat sent; your draft is retained.",true);return true;
    }
    if(!open(files[0]||null,false))showTurnStatus("Private speech file review unavailable. No audio or chat sent.",true);
    return true;
};
// Manual entry: preserve legacy selected-engine policy and existing caller.
window.openTinyAudioFile=()=>{
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return;}
    if(!window.tinyAsrSelected?.()||typeof window.openTinyAsrSession!=="function"){
        showTurnStatus("Select TinyASR in Speech settings first. Regular uploads keep their configured speech engine.",true);return;
    }
    open(null,true);
};
const el=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==null)node.textContent=text;parent?.append(node);return node;};
const button=(text,parent,fn)=>{const node=el("button",text,parent);node.type="button";node.onclick=fn;return node;};
const safeLiteral=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),x=>x.toString(16).padStart(2,"0")).join("");
const printable=s=>typeof s==="string"&&s.length<=MAX_TEXT&&s.trim()&&!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\uD800-\uDFFF]/u.test(s);
function open(fixed,manual){
    const usePrivate=privateScope();
    if(active||!usePrivate&&(!manual||!legacyScope())||fixed&&(!usePrivate||!selectedSource([fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
    stopReading();setAttachmentMenu(false);
    const owner=window.account,context=workspaceSessionContext,origin=draftPickerOrigin(),view=workspaceViewEpoch,generation=assistantGeneration,
          draft=input.value,originalFiles=[...selectedFiles],engine=window.prefs?.sttEngine,lang=window.tinyAsrLanguage?.()||"",rememberModel=window.prefs?.tinyAsrRememberModel===true,engineReady=selectedEngine();
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="settings-dialog private-speech-file-dialog";d.setAttribute("aria-label","Transcribe audio on this device");
    let busy=false,closed=false,job=null,session=null,revision=0,editRevision=0,reviewed=null,blobURL=null,revokeTimer=0;
    el("h2","Transcribe audio on this device",d);
    el("p","Choose a 16-bit PCM WAV (mono/stereo, 8–48 kHz, 0.1–60 seconds, max 12 MiB). Only speech is recognized; review and correct the words before downloading or adding text to your draft. No microphone, audio upload, automatic send, or other speech provider.",d);
    el("p",window.publisherVoice?.enabled?"Only the already installed selected language pack is used. If missing, use explicit Voice settings installation, then return and try again. No new publisher download here.":"The selected existing provisioned model may transfer its public pinned bytes from this app on your first explicit Transcribe action; the recording stays on this device. No new publisher installation.",d);
    el("p","Selected language: "+(lang&&engineReady?lang:"Not set / choose TinyASR in Voice settings"),d);
    const source=el("div",fixed?"Selected local recording: "+safeLiteral(fixed.name)+" · "+fixed.size+" bytes":null,d);let picker=null;
    if(!fixed){picker=el("input",null,source);picker.type="file";picker.accept=".wav,audio/wav,audio/x-wav";picker.setAttribute("aria-label","Choose a WAV recording");}
    const approve=button("Transcribe on device",d,()=>void run());
    const setup=button("Open Voice settings",d,()=>void openSetup());setup.hidden=engineReady;
    const status=el("p",engineReady?"":"Select TinyASR and a language in Voice settings, then return. Nothing uploaded.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const result=el("section",null,d);result.hidden=true;
    const info=el("p","",result),review=el("textarea",null,result);review.rows=6;review.maxLength=MAX_TEXT;review.setAttribute("aria-label","Review audio transcript");
    const digestStatus=el("p","",result);digestStatus.setAttribute("role","status");
    const actions=el("div",null,result);const download=button("Download reviewed TXT",actions,()=>void output("download"));
    const add=button(fixed?"Add reviewed text and remove WAV attachment":"Add reviewed text to draft",actions,()=>void output("add"));
    if(fixed)el("small","Adding reviewed text explicitly removes only this exact WAV attachment from the composer, so a later Send does not upload the recording. It does not alter the original file on your device. Download or Cancel keeps the attachment and draft unchanged.",result);
    else el("small","Adding reviewed text appends it to your current draft without sending. Download or Cancel leaves the draft unchanged.",result);
    const cancelButton=button("Cancel",d,()=>d.close());
    const selected=()=>fixed||picker?.files[0]||null;
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&(usePrivate?privateScope():legacyScope())&&window.account===owner&&(!owner||owner.sessionContext===context)&&workspaceSessionContext===context&&assistantGeneration===generation&&workspaceViewEpoch===view&&matchesDraftPicker(origin)&&
        input.value===draft&&selectedFiles.length===originalFiles.length&&originalFiles.every((f,i)=>f===selectedFiles[i])&&
        window.prefs?.sttEngine===engine&&(window.tinyAsrLanguage?.()||"")===lang&&(window.prefs?.tinyAsrRememberModel===true)===rememberModel;
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hidden=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();};
    const watchdog=setInterval(retire,200);
    for(const e of ["threadchange","prefchange","workspacecontextchange"])window.addEventListener(e,retire);
    window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hidden);
    function revoke(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=0;}if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}}
    function clear(){reviewed=null;review.value="";info.textContent="";digestStatus.textContent="";result.hidden=true;editRevision++;revoke();download.disabled=add.disabled=true;cancelButton.textContent="Cancel";}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watchdog);controller.abort();job?.abort();session?.cancel();session=null;clear();if(picker)picker.value="";
        for(const e of ["threadchange","prefchange","workspacecontextchange"])window.removeEventListener(e,retire);
        window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hidden);
        if(active===d)active=null;d.remove();if(attach.isConnected&&!attach.disabled&&!chat.hidden)attach.focus({preventScroll:true});
    }
    d.addEventListener("close",cleanup,{once:true});
    function state(value){busy=value;approve.disabled=value||!engineReady;if(picker)picker.disabled=value;setup.disabled=value;review.disabled=value;download.disabled=add.disabled=value||!reviewed||!printable(review.value);}
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=local(selected())?"Choose Transcribe on device. Nothing sent.":"Choose a supported PCM WAV.";if(!busy)state(false);}});
    review.addEventListener("input",()=>{editRevision++;digestStatus.textContent="Edited locally; review your text before Download or Add.";if(!busy){download.disabled=add.disabled=!reviewed||!printable(review.value);}});
    const snapFile=()=>{const f=selected();if(!local(f))throw Error("Choose one supported 16-bit PCM WAV and a TinyASR language.");return {revision,file:f,name:f.name,size:f.size,mtime:f.lastModified};};
    const same=snap=>{const f=selected();return visible()&&revision===snap.revision&&f===snap.file&&f?.name===snap.name&&f.size===snap.size&&f.lastModified===snap.mtime;};
    const requireSame=(snap,signal)=>{if(signal?.aborted)throw Error("Local speech processing stopped or timed out.");if(!same(snap))throw Error("The selected recording or workspace changed. Transcribe again.");};
    async function ownerCurrent(signal){
        if(!visible()||signal?.aborted)return false;
        if(!owner)return !context; // Existing trusted local manual path only.
        if(!context)return false;
        try{const data=await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store"},SESSION_MS,signal||controller.signal,"Workspace could not be confirmed.");return data?.ok===true&&visible()&&!signal?.aborted;}catch{return false;}
    }
    async function confirmSession(snap,signal){requireSame(snap,signal);if(!await ownerCurrent(signal))throw Error("Workspace could not be confirmed. No transcript displayed or exported.");requireSame(snap,signal);}
    async function openSetup(){
        if(busy||!visible())return;
        if(!await ownerCurrent(controller.signal)||!visible()){if(visible())status.textContent="Workspace could not be confirmed. Voice setup not opened; no recording sent.";else retire();return;}
        d.close();if(typeof showPreferences==="function")showPreferences("voice");
    }
    function readHash(file,signal,keep=false){
        return new Promise((resolve,reject)=>{
            const reader=new FileReader();let done=false,held=null,timer=0;
            const finish=(error,sha256)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);const bytes=!error&&keep?held:null;if(!bytes)wipe(held);held=null;error?reject(error):resolve({sha256,bytes});};
            const stop=()=>{finish(Error("Selected WAV read or digest stopped/timed out. Retry the selection."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected recording."));}};
            reader.onerror=()=>finish(Error("Could not read the selected recording."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    async function verifySource(snap,sha,signal){
        requireSame(snap,signal);const v=await readHash(snap.file,signal);requireSame(snap,signal);if(v.sha256!==sha)throw Error("The selected recording changed. Transcribe again.");
    }
    async function run(){
        if(busy||!visible()||!engineReady)return;
        let snap;try{snap=snapFile();}catch(error){status.textContent=error.message;return;}
        state(true);clear();const attempt=new AbortController();job=attempt;
        const stop=()=>attempt.abort();controller.signal.addEventListener("abort",stop,{once:true});if(controller.signal.aborted)stop();
        const timer=setTimeout(stop,JOB_MS),signal=attempt.signal;let raw=null,pcm=null;
        try{
            status.textContent="Confirming current workspace and selected public speech model…";
            await confirmSession(snap,signal);
            // This call only checks the existing verified publisher marker;
            // no publisher install, language change, retry or microphone.
            if(window.publisherVoice?.enabled&&!await window.publisherVoice.have("asr",lang)){
                requireSame(snap,signal);setup.hidden=false;throw Error("Install the selected TinyASR language pack in Voice settings first, then return and try again.");
            }
            requireSame(snap,signal);
            status.textContent="Reading and verifying local recording…";
            const v=await readHash(snap.file,signal,true);raw=v.bytes;requireSame(snap,signal);
            const metadata={};pcm=pcmWaveTo16k(raw,metadata);wipe(raw);raw=null;requireSame(snap,signal);
            if(!pcm.some(x=>Math.abs(x)>=64/32768))throw Error("No audible signal detected in this recording.");
            status.textContent="Preparing the selected TinyASR model on your device…";
            session=await window.openTinyAsrSession({lang,mode:"file",rememberModel,isCurrent:()=>same(snap)&&!signal.aborted,abortSignal:signal,onError:message=>{if(same(snap)&&!signal.aborted)status.textContent=message;}});
            requireSame(snap,signal);status.textContent="Transcribing speech on this device…";
            await session.write(pcm);pcm.fill(0);pcm=null;requireSame(snap,signal);
            const text=await session.finish();session=null;requireSame(snap,signal);
            if(!printable(text))throw Error("No usable words recognized. Review the recording or choose a shorter clip.");
            await verifySource(snap,v.sha256,signal);
            // No asynchronous work after the final authenticated session and
            // source/selection check before the reviewed text becomes visible.
            await confirmSession(snap,signal);requireSame(snap,signal);
            reviewed={snap,sha256:v.sha256,metadata};review.value=text;editRevision++;
            info.textContent="Source "+safeLiteral(snap.name)+" · "+snap.size+" bytes · "+metadata.duration.toFixed(2)+" s · "+metadata.channels+" ch · "+metadata.rate+" Hz · SHA-256 "+v.sha256+" · TinyASR "+lang;
            digestStatus.textContent="Recognized text; edit any errors before Download or Add.";
            result.hidden=false;status.textContent="Review detected words. Nothing sent.";cancelButton.textContent="Close";review.focus();
        }catch(error){if(visible()){clear();if(/model catalog unavailable|Choose a supported on-device speech language|model.*unavailable|Could not prepare on-device speech/i.test(error?.message||""))setup.hidden=false;status.textContent=(error?.message||"On-device transcription unavailable.")+" No server transcription was attempted.";}}
        finally{clearTimeout(timer);controller.signal.removeEventListener("abort",stop);wipe(raw);pcm?.fill(0);session?.cancel();session=null;if(job===attempt)job=null;if(current())state(false);else retire();}
    }
    function actionSame(r,edit,text){return reviewed===r&&same(r.snap)&&editRevision===edit&&review.value===text&&printable(text);}
    function requireAction(r,edit,text){
        if(actionSame(r,edit,text))return;
        const changed=reviewed===r&&same(r.snap)&&(editRevision!==edit||review.value!==text);
        const error=Error(changed?"Reviewed text changed; review it again.":"Reviewed text or source changed; transcribe again.");error.keepReview=changed;throw error;
    }
    async function output(kind){
        if(busy||!visible()||!reviewed||!printable(review.value))return;
        const r=reviewed,text=review.value,edit=editRevision;
        if(kind==="add"){
            const prefix=input.value,value=prefix+(prefix&&text&&!prefix.endsWith("\n")?"\n":"")+text;
            if(value.length>input.maxLength){status.textContent="Make room in your draft and try again. Original draft kept.";return;}
        }
        state(true);status.textContent="Rechecking the selected recording and current workspace…";
        try{
            requireSame(r.snap,controller.signal);await verifySource(r.snap,r.sha256,controller.signal);
            requireAction(r,edit,text);
            await confirmSession(r.snap,controller.signal);
            requireAction(r,edit,text);
            if(kind==="download"){
                revoke();blobURL=URL.createObjectURL(new Blob([text],{type:"text/plain;charset=utf-8"}));
                const a=el("a",null,d);a.href=blobURL;a.download="reviewed-transcript.txt";a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
                status.textContent="Reviewed TXT downloaded. Original recording and chat draft unchanged.";
            }else if(kind==="add"){
                const prefix=input.value,value=prefix+(prefix&&text&&!prefix.endsWith("\n")?"\n":"")+text;
                if(value.length>input.maxLength)throw Error("Make room in your draft and try again. Original draft kept.");
                // The attached-source action explicitly promises to remove
                // only that exact local WAV, not the device file or other
                // draft content. A later Send will not include raw audio.
                if(fixed){if(selectedFiles.length!==1||selectedFiles[0]!==fixed)throw Error("Selected recording changed. Draft unchanged.");selectedFiles=selectedFiles.filter(f=>f!==fixed);renderAttachments();}
                input.value=value;window.notePrivateReviewedDraft?.(value);input.dispatchEvent(new Event("input",{bubbles:true}));d.close();input.focus();
            }
        }catch(error){if(visible()){if(!error.keepReview||reviewed!==r)clear();status.textContent=error.message+" No text downloaded or added."}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||setup.hidden&&approve||setup).focus();return true;
}
})();
