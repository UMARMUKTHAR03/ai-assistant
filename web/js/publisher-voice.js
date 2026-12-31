/* Explicit, local public-model installation. No audio/text/account data to publishers. */
(() => {
    const enabled=!!document.querySelector('meta[name="chattpg-publisher-voice"][content="ready"]');
    let state=null,active=null;
    async function status(){
        if(!enabled||!navigator.serviceWorker?.controller||!navigator.locks||!self.caches){state=null;return null;}
        return new Promise(resolve=>{
            const c=new MessageChannel(),tm=setTimeout(()=>{state=null;c.port1.close();resolve(null);},2000);
            c.port1.onmessage=e=>{clearTimeout(tm);c.port1.close();state=e.data;resolve(state);};
            try{navigator.serviceWorker.controller.postMessage({type:"chattpg:publisher-status"},[c.port2]);}catch{state=null;clearTimeout(tm);c.port1.close();resolve(null);}
        });
    }
    async function have(group,lang){
        if(!enabled)return false;
        const s=await status();if(!s?.[group])return false;
        if(group==="mithi"||group==="lid"||group==="textLid")return s[group]==="all";
        try{return (await window.getTinyAsrCatalog()).languageToPack[lang]===s.asr;}catch{return false;}
    }
    async function purge(group){
        if(active?.group===group){active.abort();}
        if(group==="mithi"){try{if(window.mithiTTS?.busy()){stopReading();if(activeCall)endCall(false,false);window.closeSkydive?.();window.closeSharedVoice?.();}window.mithiTTS?.forget?.();}catch{}}
        if(group==="textLid"){try{if(!window.prefs?.speechLanguage&&window.mithiTTS?.busy()){stopReading();if(activeCall&&selectedDeviceMithi())endCall(false,false);window.closeSkydive?.();window.closeSharedVoice?.();window.mithiTTS.forget();}window.mithiTextLanguage?.forget();}catch{}}
        if(group==="lid"){try{if(capture?.autoTiny)cancelMic("Language detector removed.",false);}catch{}}
        if(group==="asr"){try{if(typeof forgetAutoSpeechHint==="function")forgetAutoSpeechHint();if(capture?.tiny)cancelMic("Device model removed.",false);if(activeCall?.tinyASR)endCall(false,false);window.closeSkydive?.();}catch{}}
        if(!navigator.locks)return false;
        try{await navigator.locks.request("chattpg-public-voice-install-v1",async()=>{
            for(const n of await caches.keys())if(n.startsWith("chattpg-public-voice-v1-")&&(n.endsWith("-"+group)||n.includes("-"+group+"-")))await caches.delete(n);
        });await status();return true;}catch{return false;}
    }
    // Cancellation is attempt-scoped. Never purge the group's current pack
    // on a failed/cancelled/limited attempt: a different tab may own it.
    async function discardAttempt(attempt){
        if(!navigator.locks)return;
        await navigator.locks.request("chattpg-public-voice-install-v1",async()=>{
            for(const name of await caches.keys()){
                if(!name.startsWith("chattpg-public-voice-v1-")||!name.endsWith("-"+attempt.group+"-"+attempt.id))continue;
                const idx=name.slice(0,-attempt.id.length-1);
                const index=(await caches.keys()).includes(idx)?await caches.open(idx):null;
                const marker=index?await index.match(new URL("/voice-install/marker/"+attempt.group,location.origin)):null;
                // The worker requested a fresh final permit before this atomic
                // pointer commit. A cancellation after commit must not undo
                // that verified public model or any later tab's installation.
                if(marker?.body){let data=null;const rd=marker.body.getReader(),buf=new Uint8Array(512);let n=0,valid=true;
                    try{for(;;){const {done,value}=await rd.read();if(done)break;if(n+value.length>buf.length){valid=false;break;}buf.set(value,n);n+=value.length;}if(valid)data=JSON.parse(new TextDecoder().decode(buf.subarray(0,n)));}catch{}finally{try{await rd.cancel();}catch{}rd.releaseLock();}
                    if(data?.id===attempt.id)continue;
                }
                await caches.delete(name);
            }
        });
    }
    async function install(group,lang,file,progress,enableAuto=false,extraGuard=()=>true){
        if(!enabled||active||activeCall||capture||assistantPaused||document.hidden||workspaceSessionBlocked||!navigator.locks||!navigator.serviceWorker?.controller)throw Error("Close active media, reload the workspace, then try installation.");
        const account=window.account,context=workspaceSessionContext,generation=assistantGeneration;
        const ctrl=new AbortController(),attempt={group,id:crypto.randomUUID(),abort:()=>ctrl.abort()};active=attempt;
        let worker,monitor;
        const mediaFree=()=>!assistantPaused&&!activeCall&&!capture&&!otherCaptureOwnsMicrophone()&&!window.mithiTTS?.busy();
        const valid=()=>active===attempt&&!ctrl.signal.aborted&&window.account===account&&workspaceSessionContext===context&&assistantGeneration===generation&&!workspaceSessionBlocked&&!document.hidden&&mediaFree()&&extraGuard();
        const changed=()=>{if(!valid())attempt.abort();};
        const logout=e=>{if(e.key==="chattpg-workspace-changed")attempt.abort();};
        const verify=async()=>{if(!valid()||!(await status())?.enabled||!valid())return false;if(!account)return !context&&location.hostname==="127.0.0.1";try{return (await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store"},5000,ctrl.signal,"Voice installation session unavailable.")).ok===true&&valid();}catch{return false;}};
        window.addEventListener("pagehide",attempt.abort,{once:true});window.addEventListener("storage",logout);
        document.addEventListener("visibilitychange",changed);monitor=setInterval(changed,200);
        try{
            if(!await verify()||!valid())throw Error("Confirm your current workspace first.");
            await new Promise((resolve,reject)=>{
                let ended=false,timer,authorizing=false;
                const finish=(error=null)=>{if(ended)return;ended=true;clearTimeout(timer);ctrl.signal.removeEventListener("abort",abort);worker?.terminate();error?reject(error):resolve();};
                const abort=()=>finish(Error("Installation cancelled."));
                ctrl.signal.addEventListener("abort",abort,{once:true});if(!valid())return abort();
                timer=setTimeout(attempt.abort,220000);
                try{
                    worker=new Worker("/voice-install/installer.js");
                    worker.onerror=()=>finish(Error("Publisher installer unavailable."));
                    worker.onmessage=async({data:m})=>{
                        if(ended||!valid())return abort();
                        if(m?.type==="authorize"){
                            if(authorizing||!(Number.isSafeInteger(m.stage)&&m.stage>=0&&m.stage<50||m.stage==="commit"))return abort();
                            authorizing=true;
                            try{if(!await verify()||!valid()||ended)return abort();worker.postMessage({type:"permit",stage:m.stage});}
                            catch{abort();}finally{authorizing=false;}
                        }
                        else if(m?.type==="progress")progress(m.done,m.total);
                        else if(m?.type==="installed")finish();
                        else if(m?.type==="failed")finish(Error(m.message));
                    };
                    if(!valid())return abort();
                    worker.postMessage({type:"install",group,lang,file,id:attempt.id});
                }catch{finish(Error("Publisher installer unavailable."));}
            });
            if(!await verify()||!valid()||!await have(group,lang)||!valid())throw Error("Verified pack or current workspace unavailable.");
            if(group==="asr"||group==="lid"&&enableAuto){await savePreferences(group==="lid"?{sttEngine:"tinyasr-auto",deviceDictationChoice:"auto",tinyAsrRememberModel:true}:{tinyAsrRememberModel:true},valid);if(!valid())throw Error("Installation cancelled.");}
            return true;
        }catch(e){if(worker)try{await discardAttempt(attempt);}catch{}throw e;}
        finally{clearInterval(monitor);window.removeEventListener("pagehide",attempt.abort);window.removeEventListener("storage",logout);document.removeEventListener("visibilitychange",changed);if(active===attempt)active=null;}
    }
    async function dialog(group,{lang:detected,enableAuto=false,source="detected"}={}){
        const lang=detected||window.prefs?.tinyAsrLanguage;
        if(group==="asr"&&!lang){showTurnStatus("Choose a TinyASR language in Voice settings first.",true);return;}
        if(!enabled)return;
        const scope={account:window.account,context:workspaceSessionContext,generation:assistantGeneration,thread:activeThreadId,epoch:threadEpoch};
        const stillCurrent=()=>scope.account===window.account&&scope.context===workspaceSessionContext&&scope.generation===assistantGeneration&&scope.thread===activeThreadId&&scope.epoch===threadEpoch&&!document.hidden&&!workspaceSessionBlocked&&!assistantPaused;
        const dlg=prefDialog(group==="lid"?"Enable automatic private speech":group==="asr"?"Install TinyASR model":"Install Mithi Tiny voice");
        dlg.append(prefNode("p",group==="lid"?"Download about 6.7 MB of verified open-source TinyLID language-detection assets. Your speech stays on this device. After you speak, a matching language model is installed only with your consent. Short, unclear or mixed speech may need a retry. Automatic mode covers normal and TOD dictation and eligible foreground ordinary local or connected-model calls. Sky Dive needs an explicitly selected supported engine; managed shared calls keep their required audio workflow.":group==="asr"?((detected?(source==="chosen"?"Selected language: ":"Detected language: ")+autoDisplayLanguage(detected)+". ":"")+"Download one selected 31–41 MB model from the pinned open-source TinyASR publisher on GitHub. Only one ASR pack is retained; a different language family replaces it. Automatic dictation remembers this explicitly installed language code in this tab to prepare the model before recording, then independently detects your speech."):"Download about 43 MB of pinned Mithi Tiny, Pyodide and ONNX Runtime public assets from their publishers on Hugging Face and jsDelivr."));
        dlg.append(prefNode("p","This explicit install retains verified public model bytes on this browser. Publisher requests can reveal your IP, this site’s origin and the selected model, but no chat text, microphone recording, cookies or API keys. No paid service or automatic retry. Up to three attempted publisher installs per browser in 15 minutes; existing verified packs and manual imports do not use the download budget. Mobile data charges may apply. Remove the pack from Voice settings at any time."));
        const message=prefNode("p","Choose download, or install an exact matching package from your device.");
        const picker=document.createElement("input");picker.type="file";picker.accept=".chattpg-voicepack";picker.setAttribute("aria-label","Choose verified model package");
        let busy=false;
        const close=prefButton("Close",()=>dlg.close());
        const run=async(file)=>{if(busy||!stillCurrent()){if(dlg.open)dlg.close();return;}busy=true;download.disabled=manual.disabled=picker.disabled=true;
            try{await install(group,lang,file,(done,total)=>{message.textContent="Verifying public assets ("+done+"/"+total+")…";},enableAuto);
                if(group==="asr"&&detected&&stillCurrent()&&typeof rememberAutoSpeechHint==="function")rememberAutoSpeechHint(lang);
                message.textContent=group==="lid"&&enableAuto?"Automatic language detection enabled. Close this dialog and tap the microphone to speak.":group==="asr"&&detected?"Detected-language model installed. Close and tap the microphone to speak again.": "Verified model installed. You can select it in Voice settings.";
                if(!fullSettingsViewEl.hidden&&activeSettingsCat==="voice")void renderFullSettings("voice");
            }catch(e){message.textContent=e.message;}
            finally{busy=false;download.disabled=manual.disabled=picker.disabled=false;}
        };
        const download=prefButton("Download & install",()=>{void run(null);});
        const manual=prefButton("Install selected file",()=>{const f=picker.files?.[0];if(f)void run(f);else message.textContent="Choose an exact model pack file first.";});
        dlg.append(message,download,picker,manual,close);
        const watch=setInterval(()=>{if(!stillCurrent()&&dlg.open)dlg.close();},250);
        dlg.addEventListener("close",()=>{clearInterval(watch);if(busy&&active?.group===group)active.abort();},{once:true});
    }
    let replyDialog=null;
    const explicitReplyProvider=()=>Boolean(window.personalProvider?.unifiedSpeech||window.personalProvider?.speech||window.personalSpeech?.tts);
    // Return true when this user gesture is reserved for setup. The actual
    // Read/Call action must be tapped again after async installation.
    function setupReplyVoice(force=false){
        if(!enabled||!window.account&&location.hostname!=="127.0.0.1")return false;
        if(explicitReplyProvider()){if(force)showTurnStatus("Your explicitly configured reply provider is unchanged.",true);return false;}
        const voice=voicePreference(),isMithi=window.mithiTTS?.selected(voice),language=window.prefs?.speechLanguage||"";
        if(voice&&!isMithi){if(force)showTurnStatus("Your explicitly selected device voice is unchanged. Choose Mithi or System default first.",true);return false;}
        if(!force&&!isMithi&&window.prefs.deviceReplyChoice==="configured")return false;
        const scope={account:window.account,context:workspaceSessionContext,generation:assistantGeneration,thread:activeThreadId,epoch:threadEpoch,voice:window.prefs.voice,dotVoice:window.prefs.dotVoice,language,choice:window.prefs.deviceReplyChoice};
        const current=()=>scope.account===window.account&&scope.context===workspaceSessionContext&&scope.generation===assistantGeneration&&scope.thread===activeThreadId&&scope.epoch===threadEpoch&&!document.hidden&&!workspaceSessionBlocked&&!assistantPaused&&!activeCall&&!capture&&!otherCaptureOwnsMicrophone()&&!explicitReplyProvider()&&scope.voice===window.prefs.voice&&scope.dotVoice===window.prefs.dotVoice&&scope.language===(window.prefs.speechLanguage||"")&&scope.choice===window.prefs.deviceReplyChoice;
        if(!current())return true;
        // Do not await setup on a normal user gesture. The synthesis path
        // rechecks current public pack status before using any bytes.
        if(!force&&isMithi&&state?.mithi==="all"&&(language||state?.textLid==="all"))return false;
        if(replyDialog?.open)return true;
        const dlg=replyDialog=prefDialog("Set up private reply voice"),setupAbort=new AbortController();
        dlg.append(prefNode("p","Enable Mithi Tiny for ChatTPG and TOD replies and Read aloud. Its two device voices support 11 spoken languages. A small private text-language detector identifies sufficiently clear replies; short, mixed or unsupported replies may need a supported language choice."));
        dlg.append(prefNode("p","The verified public voice pack is about 43 MB; the detector is about 1.5 MB. No speech or reply text is sent to a publisher. Only these packs will be installed after you choose Download & install; available verified packs are reused. Publishers may receive IP address, site origin and requested public model. No subscription or paid fallback. Up to three attempted public downloads per browser in 15 minutes. Mobile data charges may apply. You can remove either pack in Voice settings."));
        const message=prefNode("p","Choose private reply voice setup or keep your current voice. No playback or microphone will start here.");
        const voiceFile=document.createElement("input"),lidFile=document.createElement("input");
        voiceFile.type=lidFile.type="file";voiceFile.accept=lidFile.accept=".chattpg-voicepack";
        voiceFile.setAttribute("aria-label","Choose verified Mithi voice package");
        lidFile.setAttribute("aria-label","Choose verified text-language package");
        let busy=false,completed=false;
        const valid=()=>dlg.open&&!completed&&!setupAbort.signal.aborted&&current();
        const verified=async()=>{
            if(!valid())return false;
            if(!scope.account)return !scope.context&&location.hostname==="127.0.0.1";
            try{return (await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store",credentials:"same-origin",redirect:"error"},5000,setupAbort.signal,"Voice setup session unavailable.")).ok===true&&valid();}catch{return false;}
        };
        const setBusy=value=>{busy=value;download.disabled=manual.disabled=keep.disabled=voiceFile.disabled=lidFile.disabled=value;};
        const run=async(manualMode)=>{
            if(busy||!valid())return;
            if(manualMode&&(!voiceFile.files?.[0]||!lidFile.files?.[0])){message.textContent="Choose both exact verified pack files first.";return;}
            setBusy(true);
            try{
                if(!await verified())throw Error("Confirm your current workspace first.");
                const file=manualMode?voiceFile.files[0]:null,detector=manualMode?lidFile.files[0]:null;
                await install("mithi",null,file,(done,total)=>{message.textContent="Verifying voice assets ("+done+"/"+total+")…";},false,valid);
                if(!valid())return;
                await install("textLid",null,detector,(done,total)=>{message.textContent="Verifying language assets ("+done+"/"+total+")…";},false,valid);
                if(!await verified()||!await have("mithi")||!await have("textLid")||!valid())throw Error("Verified device voice setup unavailable.");
                // Set only previously unselected routes. Explicit alternate
                // browser/API voices and explicitly chosen language stay intact.
                const selected=isMithi?voice:"mithi:satvik";
                const changes={deviceReplyChoice:"mithi"};
                if(!scope.voice)changes.voice=selected;
                if(!scope.dotVoice)changes.dotVoice=selected;
                await savePreferences(changes,valid);
                completed=true;message.textContent="Private reply voice is ready. Close this dialog and tap Read aloud or Call again.";
                download.disabled=manual.disabled=keep.disabled=voiceFile.disabled=lidFile.disabled=true;
                if(!fullSettingsViewEl.hidden&&activeSettingsCat==="voice")void renderFullSettings("voice");
            }catch(e){if(dlg.open)message.textContent=e.message;}
            finally{if(!completed)setBusy(false);else busy=false;}
        };
        const download=prefButton("Download & install",()=>void run(false));
        const manual=prefButton("Install selected packages",()=>void run(true));
        const keep=prefButton("Keep existing voice",async()=>{
            if(busy||!valid())return;
            if(isMithi){dlg.close();return;}
            setBusy(true);
            try{if(!await verified())throw Error("Confirm your current workspace first.");await savePreferences({deviceReplyChoice:"configured"},valid);completed=true;dlg.close();}
            catch(e){if(dlg.open)message.textContent=e.message;}finally{setBusy(false);}
        });
        dlg.append(message,download,voiceFile,lidFile,manual,keep,prefButton("Close",()=>dlg.close()));
        const watch=setInterval(()=>{if(!completed&&!current()&&dlg.open)dlg.close();},200);
        dlg.addEventListener("close",()=>{clearInterval(watch);setupAbort.abort();if(busy&&["mithi","textLid"].includes(active?.group))active.abort();if(replyDialog===dlg)replyDialog=null;},{once:true});
        return true;
    }
    let before;
    window.addEventListener("prefchange",()=>{
        if(!enabled)return;const now=window.prefs?.tinyAsrRememberModel===true;
        if(before===true&&!now)void purge("asr");before=now;
    });
    if(enabled){navigator.serviceWorker?.ready.then(status).catch(()=>{});navigator.serviceWorker?.addEventListener("controllerchange",()=>void status());}
    window.publisherVoice=Object.freeze({enabled,have,status,purge,dialog,setupReplyVoice,get mithiInstalled(){return state?.mithi==="all";},get textLidInstalled(){return state?.textLid==="all";}});
})();
