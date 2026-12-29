// A revision binds each send to the provider the user actually selected in this tab.
(() => {
    const usageLinks=Object.freeze({openai:"https://platform.openai.com/usage","openai-typed":"https://platform.openai.com/usage",
        gemini:"https://aistudio.google.com/usage","gemini-typed":"https://aistudio.google.com/usage",groq:"https://console.groq.com/",
        anthropic:"https://console.anthropic.com/settings/usage",deepseek:"https://platform.deepseek.com/",openrouter:"https://openrouter.ai/activity","openrouter-free-key":"https://openrouter.ai/activity"});
    const usageLink=provider=>{
        const a=prefNode("a","Official provider usage dashboard");a.href=usageLinks[provider];a.target="_blank";a.rel="noopener noreferrer";return a;
    };
    window.providerHeaders = () => window.personalProvider
        ? {"X-Oxygen-Provider": window.personalProvider.revision} : {};
    window.syncSearch = () => {
        const api = window.personalProvider;
        document.querySelector("#research-indicator").hidden = api ? api.search === "off" : !profile?.onlineResearch;
    };
    window.setPersonalProvider = value => {
        if (window.personalProvider?.revision !== value?.revision) {
            window.closeSharedVoice?.();
            if(pendingCallSetup?.sharedId)clearCallSetup(pendingCallSetup);
            if(activeCall?.sharedTOD)endCall(false,false);
            window.closeSkydive?.();
            window.stopCallVideo?.();
        }
        window.personalProvider = value || null;
        if(typeof refreshPendingTextRetryLabels==="function")refreshPendingTextRetryLabels();
        window.syncSharedVoiceEntry?.();
        window.syncSearch();
    };

    const choose = (title, pairs, selected) => {
        const label = prefNode("label", title);
        const select = prefNode("select");
        select.setAttribute("aria-label",title);
        for (const [value, text] of pairs) select.add(new Option(text, value));
        if (selected) select.value = selected;
        label.append(select);
        return {label, select};
    };
    const modelWorkBusy=()=>typeof providerWorkBusy==="function"?providerWorkBusy():Boolean(activeCall || capture || pendingTextTurns.size || window.sharedVoiceBusy?.());
    const providerNames=Object.freeze({
        openai:"OpenAI","openai-typed":"OpenAI",gemini:"Google Gemini","gemini-typed":"Google Gemini",
        deepseek:"DeepSeek",anthropic:"Claude",groq:"Groq",openrouter:"OpenRouter","openrouter-free-key":"OpenRouter",agentrouter:"AgentRouter"
    });
    const textOnlyProviders=new Set(["openai-typed","gemini-typed","deepseek","anthropic","groq","openrouter-free-key","agentrouter"]);
    const caption=(text,css="api-caption")=>prefNode("p",text,css);
    const consentBox=text=>{
        const field=prefNode("label",null,"api-consent"),input=prefNode("input");
        input.type="checkbox";
        field.append(input,prefNode("span",text));
        return {field,input};
    };
    const actions=(...controls)=>{
        const row=prefNode("div",null,"api-actions");row.append(...controls);return row;
    };
    const details=(title,...nodes)=>{
        const box=prefNode("details",null,"api-details");
        box.append(prefNode("summary",title), ...nodes);
        return box;
    };
    const keyField=(placeholder="Paste your API key")=>{
        const label=prefNode("label","API key"),key=prefNode("input");
        Object.assign(key,{type:"password",autocomplete:"off",spellcheck:false,maxLength:512,placeholder});
        key.setAttribute("autocapitalize","none");label.append(key);
        return {label,key};
    };
    function modelPanel(title="Model & API", hasVoice=false, initial="chat") {
        const dlg=prefDialog(title);dlg.classList.add("api-panel","api-unified");
        const scope=window.account?.sessionContext;
        const current=()=>dlg.open && !workspaceSessionBlocked && scope===window.account?.sessionContext;
        const content=prefNode("div",null,"api-fields"),info=caption("Checking your connection…","api-status");
        info.setAttribute("role","status");info.setAttribute("aria-atomic","true");
        const chat=prefNode("section",null,"api-section");chat.append(content,info);
        const voice=prefNode("section",null,"api-section");voice.hidden=true;
        const nav=prefNode("div",null,"api-tabs");
        nav.setAttribute("role","group");nav.setAttribute("aria-label","Provider settings sections");
        let lock=false, section="chat", voiceReady=false, initVoice, voiceCleanup;
        const chatTab=prefButton("Chat & model",()=>select("chat"));
        const voiceTab=prefButton("Voice settings",()=>select("voice"));
        function select(next){
            if(!current() || lock || next===section || next==="voice"&&!hasVoice)return;
            // A model key awaiting confirmation stays in this dialog. The
            // voice view never opens a second modal or discards a chat draft.
            section=next;chat.hidden=next!=="chat";voice.hidden=next!=="voice";
            chatTab.setAttribute("aria-pressed",String(next==="chat"));
            voiceTab.setAttribute("aria-pressed",String(next==="voice"));
            if(next==="voice" && !voiceReady && initVoice){voiceReady=true;void initVoice();}
        }
        chatTab.setAttribute("aria-pressed","true");voiceTab.setAttribute("aria-pressed","false");
        if(hasVoice){nav.append(chatTab,voiceTab);dlg.append(nav);}
        dlg.append(chat,voice);
        return {dlg,chat,voice,content,info,current,select,
            setLocked(value){lock=value;chatTab.disabled=value;voiceTab.disabled=value;},
            setupVoice(init){initVoice=init;if(initial==="voice"){select("voice");}},
            setVoiceCleanup(fn){voiceCleanup=fn;},
            refreshVoice(){
                voiceCleanup?.();voiceCleanup=null;voiceReady=false;voice.replaceChildren();
                select("voice");
            },
        };
    }
    window.openProvider = async (forceOAuth = false, initialSection = "chat") => {
        const hosted = window.account?.hostedPersonalAPI === true;
        const verifiedText = window.account?.hostedVerifiedTextBYOK === true;
        const ownerRouter = window.account?.hostedOwnerRouterKey === true;
        const localText = !hosted && !verifiedText && !ownerRouter && window.account?.localTextBYOK === true;
        const strict = hosted || localText || verifiedText || ownerRouter;
        const activeRouter = window.personalProvider?.provider === "openrouter" && window.account?.openRouterOAuth;
        if (activeRouter || forceOAuth === true && window.account?.openRouterOAuth || !hosted && !verifiedText && !ownerRouter && (!document.querySelector('#settings-form[data-local-personal-keys="true"]') || !window.account)) {
            if (!window.account?.openRouterOAuth) {
                if(initialSection==="voice" && window.account?.personalAudioBYOK===true){
                    if(modelWorkBusy())return prefDialog("Model & API").append(caption("Finish your active recording, call or reply first."));
                    const panel=modelPanel("Model & API",true,initialSection);
                    panel.content.append(caption("Chat model switching is unavailable in this workspace."));
                    panel.setupVoice(()=>initVoice(panel));
                    return;
                }
                return openSettingsDialog();
            }
            if (modelWorkBusy()) {
                prefDialog("Model & API").append(prefNode("p","Finish your call, recording or reply before switching models."));
                return;
            }
            const panel=modelPanel("Model & API",window.account?.personalAudioBYOK===true,initialSection);
            const {dlg,content,info}=panel;
            info.textContent="Checking this sign-in session…";
            panel.setupVoice(()=>initVoice(panel));
            const reload=prefButton("Refresh workspace",()=>location.reload());
            const refreshNeeded=message=>{
                content.replaceChildren(prefNode("p",message),reload);
                info.textContent="Refresh before sending a message with a different model.";
            };
            // This account flag is only the page's initial capability hint.
            // Inspect the current session, not just a cached tab revision: a
            // one-hour key can expire or be changed in another tab.
            const readCurrent=()=>Promise.all([
                request("/provider-auth/status",{cache:"no-store"}), request("/api/status",{cache:"no-store"})
            ]);
            try {
                const [capabilities, status] = await readCurrent();
                if (!dlg.open || workspaceSessionBlocked) return;
                if (capabilities.openrouter!==true) {
                    refreshNeeded("OpenRouter free text chat is no longer available for this login.");
                    return;
                }
                const active=status.personal?.provider==="openrouter";
                const cached=window.personalProvider?.provider==="openrouter";
                if (active!==cached || (active && status.personal.revision!==window.personalProvider.revision)) {
                    // Never silently fall back to the host model or adopt a new
                    // provider revision on an older tab. Its existing send
                    // guard remains bound to the original revision until reload.
                    refreshNeeded(active?"This tab's OpenRouter connection changed in another tab.":"The OpenRouter connection ended or expired for this login.");
                    return;
                }
                content.append(prefNode("p",active?"OpenRouter free text chat is connected for this login. Each typed Send shares only the current message, not chat history, files, memory or instructions.":"Connect your own OpenRouter account for free text chat. Each typed Send shares only that message with OpenRouter and its routed model provider. No previous messages, files, saved memory, project instructions or evidence are shared. Replies lack previous context. No voice, images, web tools or paid fallback."));
                const action=prefButton(active?"Disconnect":"Connect with OpenRouter",async()=>{
                    if (modelWorkBusy() || workspaceSessionBlocked) {
                        info.textContent="Finish your call, recording or reply before switching models.";
                        return;
                    }
                    action.disabled=true;
                    info.textContent=active?"Disconnecting this login…":"Preparing provider authorization…";
                    try {
                        // Another tab can change this login while the dialog
                        // is open. Recheck before requesting the mutation.
                        const [latestCapabilities, latest] = await readCurrent();
                        if (!dlg.open || workspaceSessionBlocked) return;
                        if (latestCapabilities.openrouter!==true || (latest.personal?.provider==="openrouter")!==active ||
                            (active && latest.personal.revision!==status.personal.revision)) {
                            refreshNeeded("The OpenRouter connection changed while this dialog was open.");
                            return;
                        }
                        if (modelWorkBusy()) throw Error();
                        const route="/provider-auth/openrouter/"+(active?"disconnect":"start");
                        const result=await prefPost(route,{});
                        if(!dlg.open || workspaceSessionBlocked)return;
                        if(active) {
                            location.reload();
                        } else {
                            const destination=new URL(result.url);
                            if(destination.origin!=="https://openrouter.ai" || destination.pathname!=="/auth" || destination.username || destination.password || destination.hash)throw Error();
                            location.assign(destination.href);
                        }
                    } catch {if(dlg.open){info.textContent="Connection could not be changed. Refresh or try again.";action.disabled=false;}}
                });
                content.append(action,usageLink("openrouter"));

                if(active)content.append(prefNode("p","Disconnect removes the key from this login. Revoke the app key in your OpenRouter account if you want to cancel the provider credential."));
                info.textContent=active?"OpenRouter is connected for this login.":"Not connected.";
            } catch (error) {
                if (!dlg.open || workspaceSessionBlocked) return;
                if (error.status===404) refreshNeeded("OpenRouter free text chat is unavailable for this login.");
                else refreshNeeded("Could not verify the current OpenRouter connection.");
            }
            return;
        }
        if (modelWorkBusy()) {
            const wait = prefDialog("Model & API");
            wait.append(prefNode("p","Finish your call, recording or reply before switching models."));
            return;
        }
        const panel=modelPanel("Model & API",window.account?.personalAudioBYOK===true,initialSection);
        const {dlg:dialog,content,info,current}=panel;
        panel.setupVoice(()=>initVoice(panel));
        let pending, busy = false;
        const change = async (data,{voiceAfter=false}={}) => {
            if (busy || !current() || modelWorkBusy()) return;
            if (strict) data.activeRevision = window.personalProvider?.revision || "";
            busy = true;
            panel.setLocked(true);content.inert = true;
            dialog.querySelector("h2 button").disabled=true;
            info.textContent = data.action === "discover" ? "Getting your models…" : "Updating connection…";
            try {
                const result = await prefPost("/api/provider", data);
                if (result.pending) {
                    pending = result.pending;
                    if (current()) showModels(pending);
                    else discard();
                    return;
                }
                pending = null;
                if(!current())return;
                window.setPersonalProvider(result.personal);
                const settings = await request("/api/settings");
                window.refreshModel(settings);
                chatReady = Boolean(settings.modelStatus.ready);
                syncLockState();
                await setupMic();
                showTurnStatus(result.personal?.provider==="agentrouter"
                    ? "AgentRouter model saved. Confirm your free-credit balance before testing. No automatic app retry or fallback."
                    : result.personal ? "Connected to " + result.personal.model + ". Verify your quota, then send a test message." : "Back to the host model.");
                if(voiceAfter && result.personal && window.account?.personalAudioBYOK && current()){
                    showModels(result.personal);panel.setLocked(false);panel.refreshVoice();
                }else dialog.close();
                if (document.querySelector("#full-settings-view:not([hidden])")) renderFullSettings("general");
            } catch (error) {
                info.textContent = error.message;
            } finally {
                busy = content.inert = false;
                panel.setLocked(false);
                dialog.querySelector("h2 button").disabled=false;
            }
        };
        const discard = () => {
            if (pending) prefPost("/api/provider", {action:"discard", revision:pending.revision}).catch(()=>{});
            pending = null;
        };
        dialog.addEventListener("close", discard);
        dialog.addEventListener("cancel", event => {if (busy) event.preventDefault();});
        const connect = (extended=false) => {
            discard();
            info.textContent = "";
            const typedEnabled=localText || verifiedText || ownerRouter;
            // Both the verified owner and local typed mode use the same
            // provider menu. Legacy full keys are still supported where the
            // server explicitly exposes them.
            const choices=typedEnabled && !extended?[["openai-typed","OpenAI"],["gemini-typed","Google Gemini"]]:[["openai","OpenAI"],["gemini","Google Gemini"]];
            if (!extended && (typedEnabled || hosted && window.account?.hostedDeepSeekAPI === true)) choices.push(["deepseek","DeepSeek"]);
            if (!extended && (typedEnabled || hosted && window.account?.hostedAnthropicAPI === true)) choices.push(["anthropic","Claude"]);
            if (!extended && (typedEnabled || hosted && window.account?.hostedGroqAPI === true)) choices.push(["groq","Groq"]);
            if(typedEnabled&&!extended)choices.push(["openrouter-free-key","OpenRouter · free models only"]);
            // This limited catalog preview is scoped to the exact owner gate
            // or local typed mode, not the general verified-user pilot.
            if(!extended && (ownerRouter || localText))choices.push(["agentrouter","AgentRouter · own credits"]);
            const provider = choose("Provider",choices);
            const {label,key}=keyField();
            dialog.addEventListener("close", () => { key.value = ""; }, {once:true});
            const consent=consentBox("Use my own key on this ChatTPG server and selected provider. Charges may apply to my account.");
            const providerNotice=caption("");
            const catalogPrompt=caption("");
            const freeCredit=consentBox("I confirm my AgentRouter account has only granted free credits: no payment card, paid funding or top-ups. I will stop if those free credits run out.");
            const linkNotice="Only connect AgentRouter if your account has granted free credits and no paid funding. This app cannot independently verify the balance or daily allowance. Requests go to agentrouter.org; no automatic app retry, top-up or alternate-provider fallback.";
            const syncProviderNotice=()=>{
                const ar=provider.select.value==="agentrouter";
                catalogPrompt.textContent=ar?"Request the AgentRouter model catalog with your key. This does not prove generation access.":"Verify your key to load the real models available from this provider. No chat request is sent.";
                providerNotice.textContent=ar?linkNotice:"Only OpenRouter connections are constrained to free models. For other providers, check your own free tier or budget.";
                consent.field.querySelector("span").textContent=ar
                    ?"Authorize the ChatTPG server to use my own AgentRouter key for its catalog and manually sent text."
                    :"Use my own key on this ChatTPG server and selected provider. Charges may apply to my account.";
                if(ar)consent.field.after(freeCredit.field);
                else freeCredit.field.remove();
            };
            provider.select.onchange=()=>{key.value="";consent.input.checked=freeCredit.input.checked=false;syncProviderNotice();};
            const getModels = prefButton("Get models", () => {
                if (strict && !consent.input.checked) {consent.input.focus(); return;}
                const agentrouter=provider.select.value==="agentrouter";
                if(agentrouter && !freeCredit.input.checked){freeCredit.input.focus();return;}
                const value = key.value.trim();
                if (!value) {key.focus(); return;}
                key.value = "";
                change({action:"discover", provider:provider.select.value, key:value, ...(strict ? {consent:true} : {}), ...(agentrouter?{freeCreditOnly:true}:{})});
            }, "primary");
            key.onkeydown = e => { if (e.key === "Enter") getModels.click(); };
            content.replaceChildren(caption(extended?"Advanced · Connect extended model tools":"1 of 2 · Connect a provider","api-step"),provider.label,label,
                catalogPrompt,providerNotice);
            if (strict) content.append(consent.field);
            syncProviderNotice();
            content.append(actions(getModels),details("Key security & usage",caption("Enter an API key, not your account password. Use a restricted key with a spending limit, only on a host you trust. The server holds the key in memory for this login for up to six hours; disconnect or sign out to remove it. Catalog access does not verify quota or inference access.")));
            if(window.personalProvider)content.append(actions(prefButton("Back to current model",()=>showModels(window.personalProvider))));
            if(extended)content.append(actions(prefButton("Standard provider setup",()=>connect())));
            else {
                const extra=[];
                if(typedEnabled && (localText || hosted))extra.push(caption("Extended model connections can send more context and may use paid tools."),prefButton("Extended OpenAI / Gemini tools",()=>connect(true)));
                if ((verifiedText || ownerRouter) && window.account?.openRouterOAuth && !window.personalProvider) extra.push(prefButton("OpenRouter free connection",()=>{dialog.close();window.openProvider(true);}));
                if(extra.length)content.append(details("More connection options",...extra));
            }
        };
        const showModels = conn => {
            const agentrouter=conn.provider==="agentrouter";
            const typed=textOnlyProviders.has(conn.provider);
            const name=providerNames[conn.provider]||"Provider";
            const model = choose((conn.provider==="openrouter-free-key"?"OpenRouter free":name)+" model", conn.models.map(id => [id,id]), conn.model);
            const search = choose("Web search",typed ? [["off","Off · text only"]] : [["auto","Auto · current questions"],["always","Always"],["off","Off"]], conn.search);
            const speech = choose("Dictation & voice", [["","Host or device audio"],
                ...["alloy","ash","coral","echo","fable","nova","onyx","sage","shimmer"].map(name => [name,"OpenAI · " + name])], conn.speech);
            content.replaceChildren(caption(pending?"2 of 2 · Select a model":"Connected provider","api-step"),
                prefNode("div",name,"api-provider-name"),model.label,search.label);
            if(typed) search.select.disabled=true; // Keep unavailable capability visible, never imply it works.
            if (conn.provider === "openai") content.append(speech.label,caption("Provider dictation and AI voice may have additional charges."));
            const disclosure=agentrouter
                ? "Sends only each manually submitted text to AgentRouter, which may route it to the selected model provider. No history, memory, files, voice, images, web search or computer control. Free credits are account-attested, not independently verified here. No automatic app retry, paid top-up or alternate-provider fallback."
                : typed
                ? "Sends only current text to "+name+". No history, memory, files, web search, image generation or computer control through this chat model."
                : "Sends messages and relevant history, instructions, memory and attachments to "+name+". Model, search and audio charges may apply.";
            content.append(caption(disclosure));
            const consent=consentBox(agentrouter?"I authorize the selected AgentRouter model to receive my manually submitted current message.":"I authorize the selected provider to receive this content and charge my own account. No automatic paid fallback.");
            const freeCredit=consentBox("I confirm I will use only granted AgentRouter free credits; this account has no payment card, paid funding or top-ups. No automatic app retry or fallback.");
            const useModel=(voiceAfter=false)=>{
                if (strict && !consent.input.checked) {consent.input.focus(); return;}
                if(agentrouter && !freeCredit.input.checked){freeCredit.input.focus();return;}
                change({action: pending ? "connect" : "update", model:model.select.value,
                    search:search.select.value, speech:speech.select.value, revision:conn.revision,
                    ...(strict ? {consent:true} : {}), ...(agentrouter?{freeCreditOnly:true}:{})},{voiceAfter});
            };
            const apply = prefButton(pending ? "Connect" : "Save changes", () => useModel(), "primary");
            if (strict) content.append(consent.field);
            if(agentrouter)content.append(freeCredit.field);
            content.append(actions(apply));
            if(pending && window.account?.personalAudioBYOK && conn.linkedSpeechSlots?.length)
                content.append(actions(prefButton("Connect & set up voice",()=>useModel(true))));
            const secondary=actions(prefButton(pending?"Back":"Use another key",()=>connect()));
            if (!pending) secondary.append(prefButton("Disconnect", () => change({action:"disconnect"})));
            content.append(secondary);
            if(pending && window.account?.personalAudioBYOK && conn.linkedSpeechSlots?.length)content.append(caption("Connect this model first, then set up mic and spoken replies in Voice settings."));
            if(agentrouter){
                const link=prefNode("a","Open AgentRouter account");link.href="https://agentrouter.org/";link.target="_blank";link.rel="noopener noreferrer";
                content.append(details("Usage & limits",caption("Daily free allowance, expiry and billing entitlement are not verified by this catalog."),link));
            }
            if(usageLinks[conn.provider])content.append(details("Usage & limits",caption("Provider quota is not verified by catalog discovery."),usageLink(conn.provider)));
            if(!pending && conn.provider==="openrouter-free-key")content.append(actions(prefButton("Check free quota",async()=>{
                if(!current() || busy)return;
                info.textContent="Checking OpenRouter usage…";
                try{
                    const result=await request("/api/provider/usage",{method:"POST",body:"",headers:window.providerHeaders()});
                    if(current())info.textContent=result.quotaKnown?result.remaining+" of "+result.limit+" daily free requests remaining (OpenRouter).":"Exact quota unavailable; open the official dashboard.";
                }catch{if(current())info.textContent="Could not verify quota. Open the official dashboard.";}
            })));
            info.textContent = agentrouter
                ? pending?"Model catalog returned. Connect within five minutes. Key inference access, free credits and actual reply still need checking.":"Connected using your free-credit confirmation. Verify available credits before testing."
                : pending ? "Key accepted; choose a model and connect within five minutes. A reply still needs testing." : "Connected for this login.";
        };
        try {
            const status = await request("/api/status");
            if(!current())return;
            if (strict && (status.personal?.revision || "") !== (window.personalProvider?.revision || "")) {
                content.replaceChildren(prefNode("p","Connection changed. Refresh before switching models."),prefButton("Refresh workspace",()=>location.reload()));
                info.textContent=""; return;
            }
            if (status.personal) showModels(status.personal);
            else connect();
        } catch (e) {if(current())info.textContent = e.message;}
    };

    // Voice and chat share one modal. The optional voice overrides are kept
    // in their own form so switching sections does not erase a selected model.
    window.openAudioProviders=()=>window.openProvider(false,"voice");
    async function initVoice(panel){
        const {dlg,voice,current}=panel;
        if(!window.account?.personalAudioBYOK || !current())return;
        const content=prefNode("div",null,"api-fields"),status=caption("Checking voice settings…","api-status");
        status.setAttribute("role","status");voice.append(content,status);
        let slot="stt",pending=null,busy=false,active={stt:null,tts:null};
        let continueWithTTS=false;
        const discard=()=>{if(!pending)return;const old=pending;pending=null;prefPost("/api/provider/audio",{action:"discard",slot:old.slot,revision:old.revision}).catch(()=>{});};
        dlg.addEventListener("close",discard);dlg.addEventListener("cancel",e=>{if(busy)e.preventDefault();});
        panel.setVoiceCleanup(discard);
        const mutate=async data=>{
            if(busy || !current() || modelWorkBusy())return;
            busy=true;panel.setLocked(true);content.inert=true;dlg.querySelector("h2 button").disabled=true;
            const selected=slot;
            status.textContent=data.action.startsWith("discover")?"Checking key and loading compatible voice models…":"Updating voice settings…";
            try{
                const result=await prefPost("/api/provider/audio",{...data,slot:selected,activeRevision:active[selected]?.revision||""});
                if(result.pending){pending={...result.pending,slot:selected};if(!current()){discard();return;}showPending(pending);return;}
                if(!current())return;
                pending=null;active=result.personalSpeech;window.personalSpeech=active;
                window.dispatchEvent(new Event("personal-speech-change"));window.closeSkydive?.();window.closeSharedVoice?.();
                if(activeCall)endCall(false,false);
                if(data.action==="connect" && selected==="stt" && continueWithTTS && !active.tts){slot="tts";continueWithTTS=false;}
                show();
            }catch(error){if(current())status.textContent=error.message;}
            finally{busy=false;content.inert=false;panel.setLocked(false);dlg.querySelector("h2 button").disabled=false;}
        };
        const showPending=conn=>{
            const model=choose("Choose supported model",conn.models.map(m=>[m,m]));
            const speaker=choose("Voice",[]);
            const sync=()=>{speaker.select.replaceChildren();for(const name of conn.voices?.[model.select.value]||[])speaker.select.add(new Option(name,name));};
            model.select.onchange=sync;sync();
            const consent=consentBox(slot==="stt"?"Authorize my recordings to be sent to this provider. Usage may be billed.":"Authorize reply text to be sent for AI-generated speech. Usage may be billed.");
            content.replaceChildren(caption(slot==="stt"?"Mic & dictation · Select model":"Spoken replies · Select model","api-step"),
                prefNode("div",providerNames[conn.provider]||conn.provider,"api-provider-name"),model.label);
            if(slot==="tts")content.append(speaker.label);
            content.append(consent.field,actions(prefButton("Connect",()=>{
                if(!consent.input.checked){consent.input.focus();return;}
                mutate({action:"connect",revision:conn.revision,model:model.select.value,voice:slot==="tts"?speaker.select.value:"",consent:true,version:"audio-byok-v1"});
            },"primary")),actions(prefButton("Back",()=>{discard();continueWithTTS=false;show();})),
                details("Usage & limits",usageLink(conn.provider)));
            status.textContent="Compatible catalog loaded. Quota and inference access still need testing.";
        };
        const show=()=>{
            // Re-read the in-page connection when this panel is shown, not
            // when it was initially constructed. Never reuse an old revision.
            const chat=window.personalProvider;
            const linkedSlots=Array.isArray(chat?.linkedSpeechSlots)?chat.linkedSpeechSlots:[];
            const mode=choose("Voice feature",[["stt","Mic & dictation"],["tts","Spoken replies & call"]],slot);
            mode.select.onchange=()=>{discard();continueWithTTS=false;slot=mode.select.value;show();};
            const connected=slot=>active[slot]?"Connected":"Not set";
            const overview=prefNode("div",null,"api-overview");
            for(const [id,name] of [["stt","Mic & dictation"],["tts","Spoken replies"]]){
                const row=prefNode("div");row.append(prefNode("span",name),prefNode("strong",connected(id)));overview.append(row);
            }
            content.replaceChildren(caption("Voice settings","api-step"),overview,
                caption("Connect mic and spoken replies to use TOD call. Choose a supported key once for each provider."),mode.label);
            const activeConn=active[slot];
            if(activeConn)content.append(prefNode("div",providerNames[activeConn.provider]+" · "+activeConn.model+(activeConn.voice?" · "+activeConn.voice:"")+(activeConn.linked?" · Chat key":""),"api-provider-name"),
                actions(prefButton("Disconnect "+(slot==="stt"?"mic":"spoken replies"),()=>mutate({action:"disconnect"}))));
            if(chat?.provider==="agentrouter"){
                content.append(caption("AgentRouter supports typed text only in this app. Switch to a supported chat provider before configuring or using voice."),actions(prefButton("Choose chat model",()=>panel.select("chat"))));
                status.textContent="No speech request can use AgentRouter.";
                return;
            }
            if(linkedSlots.includes(slot)){
                const consent=consentBox("Check my connected "+providerNames[chat.provider]+" key for "+(slot==="stt"?"microphone":"speech playback")+" models. Usage may be billed.");
                content.append(consent.field,actions(prefButton("Use connected key",()=>{
                    if(!consent.input.checked){consent.input.focus();return;}
                    continueWithTTS=slot==="stt" && linkedSlots.includes("tts") && !active.tts;
                    mutate({action:"discover-linked",chatRevision:chat.revision,consent:true,version:"audio-byok-v1"});
                },"primary")));
            } else if(chat)content.append(caption("This chat provider cannot supply "+(slot==="stt"?"microphone":"speech playback")+" with the current adapter. Select a supported voice provider below."));
            else content.append(caption("Connect a chat provider first to reuse its key, or choose a separate key below."));
            const options=slot==="stt"?[["gemini","Google Gemini"],["groq","Groq"],["openai","OpenAI"]]:[["gemini","Google Gemini"],["groq","Groq · English / Saudi Arabic only"]];
            const provider=choose("Provider",options),{key,label}=keyField("Paste your own restricted key");
            dlg.addEventListener("close",()=>{key.value="";},{once:true});
            const consent=consentBox("Validate my own restricted key and list compatible voice models. Usage may be billed.");
            provider.select.onchange=()=>{key.value="";consent.input.checked=false;};
            const advanced=details("Use a different provider or key",provider.label,label,consent.field,actions(prefButton("Get models",()=>{
                if(!consent.input.checked){consent.input.focus();return;}
                const value=key.value.trim();if(!value){key.focus();return;}key.value="";
                continueWithTTS=false;
                mutate({action:"discover",provider:provider.select.value,key:value,consent:true,version:"audio-byok-v1"});
            },"primary")));
            // If no linked key is available, this is the direct setup path,
            // not a hidden or prohibited feature.
            advanced.open=!linkedSlots.includes(slot);
            content.append(advanced);
            if(activeConn)content.append(details("Usage & limits",usageLink(activeConn.provider)));
            status.textContent="Quota is not verified. No automatic paid or alternate-provider fallback.";
        };
        try{const data=await request("/api/mic",{cache:"no-store"});if(!current())return;active=data.personalSpeech||{stt:null,tts:null};show();}
        catch(error){if(current())status.textContent=error.message;}
    }
    const demoStatus=()=>request("/api/demo/status",{method:"POST",cache:"no-store",body:""});
    function showDemo(snapshot){
        if(!snapshot||snapshot.version!=="hosted-demo-v1"||!snapshot.appLedgerOnly||workspaceSessionBlocked)return;
        const dlg=prefDialog("Hosted free demo");
        dlg.append(prefNode("p",snapshot.scope==="owner"?"This signed-in account is eligible for the limited shared demo. Public access is not granted by this notice.":"This verified account can try the shared free demo."));
        dlg.append(prefNode("p","The demo quota is common to all users. Counts below are reservations enforced by this app; providers may have a lower allowance or outages. Your own API key does not grant unlimited cloud usage."));
        const titles={chat:"Groq chat",stt:"Groq speech-to-text / microphone",tts:"Groq text-to-speech",call:"TOD call (uses chat and microphone quota)",images:"Cloudflare images"};
        for(const [feature,value] of Object.entries(snapshot.features||{})){
            if(!Object.hasOwn(titles,feature))continue;
            let summary=value.unknown?"Unavailable / cannot verify":value.available?"App quota available":"App quota exhausted or unavailable";
            if(Number.isInteger(value.sharedDailyRemaining))summary+=" · "+Math.max(0,value.sharedDailyRemaining)+" shared daily attempts left";
            if(Number.isInteger(value.sharedDailyFeatureRemaining))summary+=" · "+value.sharedDailyFeatureRemaining+" for this feature";
            if(Number.isInteger(value.resetAt))summary+=" · next app window "+new Date(value.resetAt*1000).toLocaleString();
            dlg.append(prefNode("h3",titles[feature]),prefNode("p",summary));
        }
        dlg.append(prefNode("p","Hosted text goes to Groq. If you later opt into the hosted microphone route, audio clips and final recording go to Groq. This informational notice grants no audio access. No paid fallback."));
        dlg.append(prefButton("Use my API key",()=>{dlg.close();window.openProvider();}),prefButton("Continue",()=>dlg.close(),"primary"));return dlg;
    }
    window.openDemoUsage=async()=>{
        try{showDemo(await demoStatus());}catch{prefDialog("Hosted free demo").append(prefNode("p","Shared demo availability is not configured or verified for this login."));}
    };
    // The workspace already fetches model status during boot. Reuse that
    // result, instead of starting another status request on window.load.
    // A rapid navigation or session change while the notice is loading must
    // not hijack a newer view or open a stale account's dialog.
    window.maybeShowHostedDemoNotice=async model=>{
        if(!model?.sharedDemoConfigured||!window.account?.referenceCatalog||
                !window.account.sessionContext||workspaceSessionBlocked)return;
        const account=window.account,context=workspaceSessionContext;
        const viewEpoch=workspaceViewEpoch,selectionEpoch=threadEpoch;
        const key="chattpg-demo-notice-v1:"+account.sessionContext;
        try{
            if(sessionStorage.getItem(key))return;
            const snapshot=await demoStatus();
            if(workspaceSessionBlocked||window.account!==account||workspaceSessionContext!==context||
                    account.sessionContext!==context||workspaceViewEpoch!==viewEpoch||threadEpoch!==selectionEpoch||
                    document.querySelector("dialog[open]")||activeCall||capture)return;
            const dlg=showDemo(snapshot);if(dlg)sessionStorage.setItem(key,"seen");
        }catch{}
    };
})();
