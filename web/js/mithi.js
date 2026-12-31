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
    // One dedicated worker per complete reply. Bound input and runtime, never
    // invoke a remote speech service or guess English when evidence is unclear.
    let languageWorker=null;
    function forgetLanguage(){languageWorker?.abort();languageWorker=null;}
    // Legacy prebundled builds had no text detector. Keep the explicitly
    // chosen Mithi voice usable for a single distinct supported script
    // (including short Tamil), without guessing Latin or shared scripts.
    // This is script compatibility, not recognition of every language.
    function prebundledScript(text){
        if(typeof text!=="string"||text.length>maxReply)return "";
        const letters=[...text.normalize("NFC")].filter(c=>/\p{L}/u.test(c));
        if(letters.length<2)return "";
        const scripts={gu:/\p{Script=Gujarati}/u,kn:/\p{Script=Kannada}/u,ml:/\p{Script=Malayalam}/u,or:/\p{Script=Oriya}/u,pa:/\p{Script=Gurmukhi}/u,ta:/\p{Script=Tamil}/u,te:/\p{Script=Telugu}/u};
        return Object.entries(scripts).find(([,script])=>letters.every(c=>script.test(c)))?.[0]||"";
    }
    async function automaticLanguage(text,signal){
        if(signal.aborted)return "";
        if(!window.publisherVoice?.enabled)return document.querySelector('meta[name="chattpg-mithi"][content="ready"]')?prebundledScript(text):"";
        if(!(await window.publisherVoice.have("textLid"))||signal.aborted)return "";
        if(typeof text!=="string"||text.length>maxReply||!text.trim()||languageWorker)return "";
        return new Promise(resolve=>{
            let worker,timer,done=false;
            const finish=lang=>{
                if(done)return;done=true;clearTimeout(timer);worker?.terminate();
                signal.removeEventListener("abort",abort);if(languageWorker?.abort===abort)languageWorker=null;resolve(lang);
            };
            const abort=()=>finish("");
            languageWorker={abort};signal.addEventListener("abort",abort,{once:true});
            timer=setTimeout(abort,20000);
            try{
                if(signal.aborted)return abort();
                worker=new Worker("/voice-install/text-lid-worker.mjs",{type:"module",name:"ChatTPG-private-text-language"});
                worker.onerror=abort;worker.onmessage=({data})=>finish(data?.type==="result"&&languages.includes(data.language)?data.language:"");
                worker.postMessage({type:"classify",text});
            }catch{abort();}
        });
    }
    async function speak(text,voice,callerSignal,onStart,guard=()=>true,backgroundGuard=()=>false,scopeGuard=()=>true){
        // Snapshot before any asynchronous status and never re-own old
        // automatic speech. Explicit manual language keeps its prior policy.
        const account=window.account,context=workspaceSessionContext,generation=assistantGeneration;
        const thread=activeThreadId,epoch=threadEpoch,setting=window.prefs?.speechLanguage||"";
        const configured=setting.split("-")[0],scopeController=configured?null:new AbortController();
        const signal=scopeController?.signal||callerSignal;
        let owner=null,monitor=null;
        const current=()=>{try{
            return !signal.aborted&&!callerSignal.aborted&&!workspaceSessionBlocked&&window.account===account&&workspaceSessionContext===context&&assistantGeneration===generation&&(configured||((!document.hidden&&activeThreadId===thread&&threadEpoch===epoch)||backgroundGuard())&&scopeGuard())&&(window.prefs?.speechLanguage||"")===setting&&voicePreference()===voice;
        }catch{return false;}};
        const stopped=()=>callerSignal.aborted?"":"Reply playback stopped because its voice or workspace changed. No other speech service was used.";
        const abortCaller=()=>scopeController?.abort();
        const scopeLost=()=>{if(scopeController&&!current())scopeController.abort();};
        const leavePage=()=>scopeController?.abort();
        const workspaceChanged=e=>{if(account&&e.key==="chattpg-workspace-changed")scopeController?.abort();};
        // Guard again at the actual player routing/play boundary. Even a
        // silent owner change between monitor ticks cannot start late audio.
        const outputAllowed=()=>{if(current())return true;scopeLost();return false;};
        const events=["threadchange","prefchange"];
        const confirmOwner=async()=>{
            if(!current())return false;
            if(!account)return !context;
            if(!context || account.sessionContext!==context)return false;
            try{const data=await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store",credentials:"same-origin",redirect:"error"},5000,signal,"Voice account unavailable.");return data?.ok===true&&current();}catch{return false;}
        };
        try{
            if(scopeController){
                callerSignal.addEventListener("abort",abortCaller,{once:true});
                if(callerSignal.aborted)abortCaller();
                document.addEventListener("visibilitychange",scopeLost);
                for(const event of events)window.addEventListener(event,scopeLost);
                window.addEventListener("pagehide",leavePage,{once:true});
                window.addEventListener("storage",workspaceChanged);
                // Only synchronous in-memory scope checks; never poll account
                // or shared quota endpoints while speech is playing.
                monitor=setInterval(scopeLost,200);
            }
            if(!current())return stopped();
            if(window.publisherVoice?.enabled)await window.publisherVoice.status();
            if(!current()||!await guard())return stopped();
            if(!installed())return "The selected Mithi Tiny voice pack is not installed on this site. No other speech service was used.";
            if(configured&&!languages.includes(configured))return "Mithi Tiny does not support this language. Select another voice in Settings.";
            if(speechOwner)return "Local reply speech is already active. Stop it before playing another reply.";
            owner={};speechOwner=owner;
            if(!current()||!await guard()||!await confirmOwner())return signal.aborted?stopped():"Voice account could not be confirmed. No reply was played.";
            const lang=configured||await automaticLanguage(text,signal);
            if(!current()||!await guard())return stopped();
            if(!lang)return "The reply language is unclear, unsupported or the private detector is not installed. Choose a supported speech language in Voice settings. No other speech service was used.";
            for(const chunk of parts(text)){
                if(!current()||!await guard())return stopped();
                if(!await confirmOwner())return signal.aborted?stopped():"Voice account could not be confirmed. No reply was played.";
                const audio=await synth(chunk,lang,voice,signal);
                if(!current()||!await guard())return stopped();
                if(!await confirmOwner())return signal.aborted?stopped():"Voice account could not be confirmed. No reply was played.";
                const notice=scopeController?await playTtsBlob(audio,signal,onStart,outputAllowed):await playTtsBlob(audio,signal,onStart);
                if(scopeController&&!current())return stopped();
                if(notice)return notice;
            }
            return "";
        }catch{return signal.aborted?stopped():"Mithi Tiny playback is unavailable on this device. No reply text was sent for speech.";}
        finally{
            if(scopeController){
                clearInterval(monitor);
                callerSignal.removeEventListener("abort",abortCaller);
                document.removeEventListener("visibilitychange",scopeLost);
                for(const event of events)window.removeEventListener(event,scopeLost);
                window.removeEventListener("pagehide",leavePage);
                window.removeEventListener("storage",workspaceChanged);
            }
            if(owner&&speechOwner===owner)speechOwner=null;
        }
    }
    window.addEventListener("pagehide",()=>{forgetLanguage();active?.();close();});
    window.mithiTextLanguage=Object.freeze({forget:forgetLanguage});
    window.mithiTTS=Object.freeze({voices,languages,speak,get installed(){return installed();},forget:()=>{forgetLanguage();active?.();close();},busy:()=>Boolean(speechOwner),selected:v=>Object.hasOwn(voices,v)});
})();
