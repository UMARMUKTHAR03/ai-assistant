/* Explicitly selected, on-device synthesis. The page never sends reply text in a request.
   Only the model worker's fixed same-origin assets may be loaded. No implicit API voice. */
(() => {
    "use strict";
    const installed=()=>Boolean(document.querySelector('meta[name="chattpg-mithi"][content="ready"]')||window.publisherVoice?.mithiInstalled);
    const languages = Object.freeze(["hi","en","bn","gu","kn","ml","mr","or","pa","ta","te"]);
    const voices = Object.freeze({"mithi:satvik":"Mithi Tiny · Satvik","mithi:charvi":"Mithi Tiny · Charvi"});
    const maxFrames = 24_000 * 45, maxChars = 160, maxReply = 4000;
    const workerUrl="/mithi/worker.mjs";
    let worker=null, ready=false, idle=0, active=null, serial=0, speechOwner=null;
    function close(){
        clearTimeout(idle); worker?.terminate(); worker=null; ready=false;
    }
    function wav(blocks,length) {
        const b=new ArrayBuffer(44+length*2), d=new DataView(b);
        const str=(i,s)=>{for (const c of s)d.setUint8(i++,c.charCodeAt(0));};
        str(0,"RIFF"); d.setUint32(4,36+2*length,true);str(8,"WAVE");str(12,"fmt ");
        d.setUint32(16,16,true);d.setUint16(20,1,true);d.setUint16(22,1,true);
        d.setUint32(24,24000,true);d.setUint32(28,48000,true);d.setUint16(32,2,true);d.setUint16(34,16,true);
        str(36,"data");d.setUint32(40,length*2,true);let i=44;
        for(const a of blocks) for(const f of a){if(!Number.isFinite(f))throw Error();d.setInt16(i,Math.round(Math.max(-1,Math.min(1,f))*32767),true);i+=2;}
        return new Blob([b],{type:"audio/wav"});
    }
    async function synth(text,lang,voice,signal) {
        if(!Object.hasOwn(voices,voice)||!languages.includes(lang)||!text||text.length>maxChars*2)throw Error("Invalid speech input");
        if(signal.aborted)throw new DOMException("Stopped","AbortError");
        if(active)throw Error("Device voice is busy");
        clearTimeout(idle);
        return new Promise((resolve,reject)=>{
            const id=++serial; let frames=0,blocks=[],finished=false,timer;
            const end=(error,blob)=>{
                if(finished)return; finished=true; clearTimeout(timer);active=null;blocks=[];
                signal.removeEventListener("abort",abort);
                if(error){close();reject(error);}else{worker.onmessage=worker.onerror=null;idle=setTimeout(close,25000);resolve(blob);}
            };
            const abort=()=>end(new DOMException("Stopped","AbortError"));
            const fail=()=>end(Error("Mithi Tiny could not synthesize on this device."));
            active=abort;signal.addEventListener("abort",abort,{once:true});
            timer=setTimeout(fail,75000);
            try{
                if(!worker)worker=new Worker(workerUrl,{type:"module",name:"ChatTPG-local-speech"});
                const run=()=>worker.postMessage({type:"synth",id,text,lang,voice:voice.slice(6),opts:{seed:2}});
                worker.onerror=fail;worker.onmessage=({data:m})=>{
                    if(finished)return;
                    if(m?.type==="error")return fail();
                    if(!ready&&m?.type==="ready"){ready=true;run();return;}
                    if(m?.id!==id)return;
                    if(m.type==="plan" && (!Number.isFinite(m.seconds)||m.seconds>45))return fail();
                    if(m.type==="chunk"){const a=m.audio;if(!(a instanceof Float32Array)||!a.length||(frames+=a.length)>maxFrames)return fail();blocks.push(a);}
                    if(m.type==="done"){if(!frames)return fail();try{end(null,wav(blocks,frames));}catch{fail();}}
                };
                if(ready)run();else worker.postMessage({type:"init",base:new URL("/mithi/",location.origin).href,threads:1});
            }catch{fail();}
        });
    }
    // Split without breaking Unicode graphemes; refuse pathological oversized tokens, never silently truncate.
    function parts(text){
        if(text.length>maxReply || !Intl.Segmenter)throw Error("Device voice text limit");
        const chunks=[];let acc="";
        for(const {segment} of new Intl.Segmenter(undefined,{granularity:"grapheme"}).segment(text)){
            if(segment.length>maxChars)throw Error("Device voice text limit");
            if(acc.length+segment.length>maxChars){chunks.push(acc);acc="";}acc+=segment;
        }
        if(acc.trim())chunks.push(acc);return chunks;
    }
    async function speak(text,voice,signal,onStart,guard=()=>true){
        if(window.publisherVoice?.enabled)await window.publisherVoice.status();
        if(!installed())return "The selected Mithi Tiny voice pack is not installed on this site. No other speech service was used.";
        const configured=(window.prefs?.speechLanguage||"").split("-")[0];
        const automatic=detectLanguageInfo(text).code;
        // Auto cannot identify all Latin-script languages or distinguish Hindi from Marathi.
        // Never assign unsupported scripts the general site's English default; language selection stays available.
        if (!configured && /[\p{L}]/u.test(text) && automatic==="en" && /[^\p{Script=Latin}\p{M}\p{N}\p{P}\p{S}\p{Z}\s]/u.test(text))return "Choose a supported Mithi Tiny language in Voice settings.";
        const lang=configured||automatic;
        if(!languages.includes(lang))return "Mithi Tiny does not support this language. Select another voice in Settings.";
        if(speechOwner)return "Local reply speech is already active. Stop it before playing another reply.";
        const owner={};speechOwner=owner;
        const account=window.account,context=workspaceSessionContext,generation=assistantGeneration;
        const current=()=>!signal.aborted&&!workspaceSessionBlocked&&window.account===account&&workspaceSessionContext===context&&assistantGeneration===generation;
        const confirmOwner=async()=>{
            if(!current())return false;
            if(!account)return !context;
            if(!context || account.sessionContext!==context)return false;
            try{const data=await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store",credentials:"same-origin",redirect:"error"},5000,signal,"Voice account unavailable.");return data?.ok===true&&current();}catch{return false;}
        };
        try{
            for(const chunk of parts(text)){
                if(!current()||!await guard())return "";
                if(!await confirmOwner())return signal.aborted?"":"Voice account could not be confirmed. No reply was played.";
                const audio=await synth(chunk,lang,voice,signal);
                if(!current()||!await guard())return "";
                if(!await confirmOwner())return signal.aborted?"":"Voice account could not be confirmed. No reply was played.";
                const notice=await playTtsBlob(audio,signal,onStart);
                if(notice)return notice;
            }
            return "";
        }catch{return signal.aborted?"":"Mithi Tiny playback is unavailable on this device. No reply text was sent for speech.";}
        finally{if(speechOwner===owner)speechOwner=null;}
    }
    window.addEventListener("pagehide",()=>{active?.();close();});
    window.mithiTTS=Object.freeze({voices,languages,speak,get installed(){return installed();},forget:()=>{active?.();close();},busy:()=>Boolean(speechOwner),selected:v=>Object.hasOwn(voices,v)});
})();
