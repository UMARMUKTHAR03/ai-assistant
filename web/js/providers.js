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
    window.fixedResearchSelected=()=>Boolean(window.sharedDemoSelected?.() ||
        ["gemini-typed","openai-typed","groq","anthropic","deepseek","openrouter-free-key","agentrouter","openrouter"].includes(window.personalProvider?.provider));
    window.syncSearch = () => {
        const api = window.personalProvider;
        const current=window.fixedResearchSelected();
        const indicator=document.querySelector("#research-indicator");
        indicator.hidden=current ? false : (api ? api.search === "off" : !profile?.onlineResearch);
        indicator.textContent=current ? ("Online research "+(profile?.onlineResearch?"on":"off")) : "Online research on";
        if(current)indicator.title="Supported current weather, news and scores use separately enabled public sources, not provider web tools.";
        else indicator.removeAttribute("title");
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
    let compactSwitchBusy=false,panelMutations=0;
    window.providerMutationBusy=()=>compactSwitchBusy||panelMutations>0;
    const modelWorkBusy=()=>workspaceModelPendingEpoch!==null || window.providerMutationBusy() || (typeof providerWorkBusy==="function"?providerWorkBusy():Boolean(activeCall || capture || pendingTextTurns.size || window.sharedVoiceBusy?.()));
    const providerNames=Object.freeze({
        openai:"OpenAI","openai-typed":"OpenAI",gemini:"Google Gemini","gemini-typed":"Google Gemini",
        deepseek:"DeepSeek",anthropic:"Claude",groq:"Groq",openrouter:"OpenRouter","openrouter-free-key":"OpenRouter",agentrouter:"AgentRouter"
    });
    const textOnlyProviders=new Set(["openai-typed","gemini-typed","deepseek","anthropic","groq","openrouter-free-key","agentrouter"]);
    window.providerDisplayName=id=>providerNames[id]||id||"Host model";
    // Published Gemini pricing as of 2026-12-30; account entitlement and
    // remaining quota are not available from the provider's Models API.
    // https://ai.google.dev/gemini-api/docs/pricing
    const geminiPaidOnly=new Set(["gemini-4-carbon","gemini-4-neon","gemini-3.1-pro-preview"]);
    const geminiFreeTier=new Set(["gemini-helium","gemini-4-hydrogen","gemini-3.8-flash",
        "gemini-3.6-flash","gemini-3.5-flash-lite","gemini-3.1-flash-lite"]);
    window.providerModelTier=(provider,model)=>{
        if(!["gemini","gemini-typed"].includes(provider))return "";
        return geminiPaidOnly.has(model)?"Paid tier only":geminiFreeTier.has(model)?"Free tier available":
            model==="gemini-2.5-flash-lite"?"Legacy access only":"";
    };
    window.providerIsTextOnly=id=>textOnlyProviders.has(id)||id==="openrouter";
    window.canSelectConnectedModel=conn=>{
        const local=window.account?.localTextBYOK===true;
        const owner=window.account?.hostedOwnerRouterKey===true;
        const publicEnabled=window.account?.hostedVerifiedTextBYOK===true&&window.account?.hostedPublicPersonalBYOK===true;
        return Boolean(conn&&(local||owner||publicEnabled)&&(textOnlyProviders.has(conn.provider)||
            local&&["openai","gemini"].includes(conn.provider)));
    };
    // An explicit model click reuses the existing authorized credential and
    // catalog. It must never invent a new consent or silently switch a stale tab.
    window.selectConnectedModel=async(model,revision)=>{
        const before=window.personalProvider,account=window.account,context=workspaceSessionContext;
        const current=()=>!workspaceSessionBlocked && account===window.account && context===workspaceSessionContext;
        if(!current()||!before||before.revision!==revision||!window.canSelectConnectedModel(before)||
            !Array.isArray(before.models)||!before.models.includes(model))throw Error("The model connection changed. Refresh the workspace.");
        if(model===before.model)return before;
        if(modelWorkBusy())throw Error("Finish your call, recording or reply before switching models.");
        compactSwitchBusy=true;
        const previousReady=chatReady,previousResolved=workspaceStatusResolved;let changed=false;
        const mutationEpoch=beginWorkspaceModelMutation();
        try{
            const result=await prefPost("/api/provider",{action:"select-model",activeRevision:revision,model});
            changed=true;
            if(!current()||!currentWorkspaceModelEpoch(mutationEpoch)||!result.personal||result.personal.provider!==before.provider||result.personal.model!==model||
                !result.personal.revision)throw Error("Model selection changed. Refresh the workspace.");
            const settings=await request("/api/settings",{cache:"no-store"});
            if(!current()||!currentWorkspaceModelEpoch(mutationEpoch)||settings.modelStatus?.personal?.revision!==result.personal.revision)
                throw Error("Model selection changed. Refresh the workspace.");
            settleWorkspaceModelMutation(mutationEpoch);
            window.setPersonalProvider(result.personal);
            window.confirmPersonalProviderSelection?.(result.personal.revision);
            if(Object.hasOwn(result,"personalSpeech"))window.personalSpeech=result.personalSpeech;
            window.refreshModel(settings);
            chatReady=Boolean(settings.modelStatus?.ready);
            syncLockState();
            await setupMic();
            if(current()&&currentWorkspaceModelEpoch(mutationEpoch))showTurnStatus("");
            return result.personal;
        }catch(error){
            if(current()&&currentWorkspaceModelEpoch(mutationEpoch)){
                // A validation/rate response is not itself proof the old
                // revision survived. Reconfirm that exact connection before
                // restoring readiness; unknown network/commit failures stay
                // locked until an explicit recheck/reload.
                let verified=null;
                if(!changed&&previousResolved&&[400,429].includes(error.status)){
                    try{
                        const status=await routeRead("/api/status");
                        if(current()&&currentWorkspaceModelEpoch(mutationEpoch)&&
                            status.personal?.revision===before.revision&&status.personal?.provider===before.provider&&
                            status.personal?.model===before.model&&typeof status.ready==="boolean")verified=status;
                    }catch{}
                }
                if(current()&&currentWorkspaceModelEpoch(mutationEpoch)){
                    settleWorkspaceModelMutation(mutationEpoch);
                    chatReady=Boolean(verified?.ready&&previousReady);
                    workspaceStatusResolved=Boolean(verified);
                    if(verified)window.refreshModel({modelStatus:verified});
                    syncLockState();
                }
            }
            throw error;
        }finally{settleWorkspaceModelMutation(mutationEpoch);compactSwitchBusy=false; if(current())syncSendButton();}
    };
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
    function modelPanel(title="Model & API", hasVoice=false, initial="chat", mount=null) {
        const embedded=Boolean(mount);let dlg,closePanel;
        if(embedded){
            dlg=prefNode("dialog",null,"settings-dialog pref-dialog api-embedded");
            dlg.setAttribute("aria-label",title);
            const header=prefNode("h2","Model & API");
            const close=prefButton("×",()=>closePanel());close.setAttribute("aria-label","Close");
            header.append(close);dlg.append(header);mount.append(dlg);
            let departing=false;
            const cleanup=()=>{
                departing=true;if(dlg.open)dlg.close();dlg.remove();
                if(window.closeEmbeddedProviderSettings===cleanup)window.closeEmbeddedProviderSettings=null;
            };
            window.closeEmbeddedProviderSettings?.();window.closeEmbeddedProviderSettings=cleanup;
            // Explicit close (including a completed connection) is a
            // navigation intent, not an eventual dialog event. Publish the
            // restored chat route synchronously before a possible reload.
            // A retired panel must never close a successor settings page.
            closePanel=()=>{
                if(!departing&&dlg.open&&window.closeEmbeddedProviderSettings===cleanup&&
                    mount.isConnected&&!fullSettingsViewEl.hidden)closeFullSettings();
                else if(dlg.open)dlg.close();
            };
            dlg.addEventListener("close",()=>{
                dlg.remove();
                if(window.closeEmbeddedProviderSettings===cleanup)window.closeEmbeddedProviderSettings=null;
                if(!departing && mount.isConnected && !fullSettingsViewEl.hidden)closeFullSettings();
            });
            dlg.show();
        }else{dlg=prefDialog(title);closePanel=()=>dlg.close();}
        dlg.classList.add("api-panel","api-unified");
        const scope=window.account?.sessionContext;
        const current=()=>dlg.open && dlg.isConnected && !workspaceSessionBlocked && scope===window.account?.sessionContext &&
            (!embedded||mount.isConnected&&!fullSettingsViewEl.hidden);
        const content=prefNode("div",null,"api-fields"),info=caption("Checking your connection…","api-status");
        info.setAttribute("role","status");info.setAttribute("aria-atomic","true");
        const chat=prefNode("section",null,"api-section");chat.append(content,info);
        const voice=prefNode("section",null,"api-section");
        const advanced=details("Advanced voice settings",voice);
        const summary=advanced.querySelector("summary");
        let lock=false, focusBeforeLock=null, voiceReady=false, initVoice, voiceCleanup;
        function unloadVoice(){
            voiceCleanup?.();voiceCleanup=null;voiceReady=false;voice.replaceChildren();
        }
        function select(next){
            if(!current()||lock||!hasVoice)return;
            advanced.open=next==="voice";
            if(advanced.open&&!voiceReady&&initVoice){voiceReady=true;void initVoice();}
            if(!advanced.open)unloadVoice();
        }
        // Move the interaction lock with the panel, not a single subform.
        // Keep the two live status regions readable while both sides are busy.
        dlg.addEventListener("click",event=>{
            if(lock && event.target.closest("button,select,input,summary,a[href]")){
                event.preventDefault();event.stopImmediatePropagation();
            }
        },true);
        dlg.addEventListener("keydown",event=>{
            if(lock && ["Enter"," "].includes(event.key)&&event.target.closest("button,select,input,summary,a[href]")){
                event.preventDefault();event.stopImmediatePropagation();
            }
        },true);
        advanced.addEventListener("toggle",()=>{
            if(!current()||lock)return;
            if(advanced.open&&!voiceReady&&initVoice){voiceReady=true;void initVoice();}
            if(!advanced.open)unloadVoice();
        });
        dlg.append(chat);
        if(hasVoice)dlg.append(advanced);
        return {dlg,chat,voice,content,info,current,select,embedded,close:closePanel,
            setLocked(value){
                if(value)focusBeforeLock=dlg.contains(document.activeElement)?document.activeElement:null;
                lock=value;
                summary.setAttribute("aria-disabled",String(value));
                content.inert=value;
                voice.querySelector(":scope > .api-fields")?.toggleAttribute("inert",value);
                const secondary=dlg.querySelector(":scope > .api-secondary-options");
                if(secondary){
                    for(const item of secondary.children){
                        if(item===advanced||item.tagName==="SUMMARY"){
                            if(item.tagName==="SUMMARY")item.setAttribute("aria-disabled",String(value));
                            continue;
                        }
                        item.inert=value;
                    }
                }
                if(!value){
                    const previous=focusBeforeLock;focusBeforeLock=null;
                    if(current()&&previous?.isConnected&&!previous.disabled&&!previous.closest("[inert]"))previous.focus();
                }
            },
            setupVoice(init){initVoice=init;if(initial==="voice")select("voice");},
            setVoiceCleanup(fn){voiceCleanup=fn;},
            refreshVoice(){unloadVoice();if(advanced.open)select("voice");},
            hideVoice(){if(advanced.open){advanced.open=false;unloadVoice();}},
        };
    }
    window.openProviderSettings=({section="chat",changeProvider=false}={})=>{
        if(!window.account)return window.openProvider(false,section);
        showPreferences("provider",{section,changeProvider});
    };
    window.openProvider = async (forceOAuth = false, initialSection = "chat", mount=null, startChange=false) => {
        const hosted = window.account?.hostedPersonalAPI === true;
        const verifiedText = window.account?.hostedVerifiedTextBYOK === true;
        const ownerRouter = window.account?.hostedOwnerRouterKey === true;
        const publicPersonal = verifiedText && window.account?.hostedPublicPersonalBYOK === true;
        const localText = !hosted && !verifiedText && !ownerRouter && window.account?.localTextBYOK === true;
        const strict = hosted || localText || verifiedText || ownerRouter;
        const activeRouter = window.personalProvider?.provider === "openrouter" && window.account?.openRouterOAuth;
        if (activeRouter || forceOAuth === true && window.account?.openRouterOAuth || !hosted && !verifiedText && !ownerRouter && (!document.querySelector('#settings-form[data-local-personal-keys="true"]') || !window.account)) {
            if (!window.account?.openRouterOAuth) {
                if(initialSection==="voice" && window.account?.personalAudioBYOK===true){
                    if(modelWorkBusy())return modelPanel("Model & API",false,"chat",mount).content.append(caption("Finish your active recording, call or reply first."));
                    const panel=modelPanel("Model & API",true,initialSection,mount);
                    panel.content.append(caption("Chat model switching is unavailable in this workspace."));
                    panel.setupVoice(()=>initVoice(panel));
                    return;
                }
                if(mount)return modelPanel("Model & API",false,"chat",mount).content.append(caption("Personal API connections are not enabled for this account."));
                return openSettingsDialog();
            }
            if (modelWorkBusy()) {
                modelPanel("Model & API",false,"chat",mount).content.append(prefNode("p","Finish your call, recording or reply before switching models."));
                return;
            }
            const panel=modelPanel("Model & API",window.account?.personalAudioBYOK===true,initialSection,mount);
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
            const wait = modelPanel("Model & API",false,"chat",mount);
            wait.content.append(prefNode("p","Finish your call, recording or reply before switching models."));
            return;
        }
        // Settings' compact chat connection has one transaction. Keep voice
        // overrides in the distinct Voice setting and legacy local dialogs.
        if(mount&&initialSection==="chat"){
            return openCompactConnection(mount,startChange,{hosted,verifiedText,ownerRouter,publicPersonal,localText,strict});
        }
        const panel=modelPanel("Model & API",window.account?.personalAudioBYOK===true,initialSection,mount);
        const {dlg:dialog,content,info,current}=panel;
        // Only the embedded Manage Providers page uses this layout. Leave the
        // approved composer picker, OAuth flow and separate voice editor alone.
        const simple=Boolean(mount) && initialSection==="chat";
        if(simple){
            dialog.classList.add("api-simple");
            mount.classList.add("api-settings-page");
            // Keep the Settings navigation, existing close control and modal
            // label. The right pane needs one visible title, not two.
            mount.querySelector("#settings-page-heading").textContent="Models & API";
            mount.querySelector(".settings-page-description").textContent="Choose a provider and model for your chats.";
            const heading=dialog.querySelector("h2");
            heading.firstChild.remove();heading.setAttribute("role","presentation");
        }
        const niceName=p=>providerNames[p]||p;
        function compactOptions(){
            if(!simple)return;
            const voice=panel.voice.closest("details");
            const voiceAttached=Boolean(voice && dialog.contains(voice));
            const previous=dialog.querySelector(":scope > .api-secondary-options");
            const more=previous||details("More settings");
            more.classList.add("api-secondary-options");
            more.replaceChildren(more.querySelector("summary"));
            for(const option of content.querySelectorAll(":scope > details")){
                if(["Usage & limits","Key security & usage","Manage connection"].includes(option.firstElementChild?.textContent)){
                    const section=prefNode("section",null,"api-secondary-group");
                    section.append(prefNode("h3",option.firstElementChild.textContent),...Array.from(option.children).slice(1));
                    option.remove();more.append(section);
                }else more.append(option);
            }
            if(voiceAttached)more.append(voice);
            if(more.children.length>1)dialog.append(more);else more.remove();
        }

        panel.setupVoice(()=>initVoice(panel));
        let pending, busy = false, setupGeneration=0;
        const change = async data => {
            if (busy || !current() || modelWorkBusy()) return;
            if (strict) data.activeRevision = window.personalProvider?.revision || "";
            busy = true;++panelMutations;syncSendButton();
            const willMutate=["connect","update","disconnect"].includes(data.action);
            const mutationEpoch=willMutate?beginWorkspaceModelMutation():workspaceModelEpoch;
            const requestGeneration=setupGeneration;
            const currentModel=()=>current()&&currentWorkspaceModelEpoch(mutationEpoch)&&setupGeneration===requestGeneration;
            panel.setLocked(true);content.inert = true;
            dialog.querySelector("h2 button").disabled=true;
            info.textContent = data.action === "discover" ? "Getting your models…" : "Updating connection…";
            try {
                const result = await prefPost("/api/provider", data);
                if (result.pending) {
                    pending = result.pending;
                    if (currentModel()) showModels(pending);
                    else discard();
                    return;
                }
                pending = null;
                if(!currentModel())return;
                const settings = await request("/api/settings",{cache:"no-store"});
                if(!currentModel())return;
                if(strict && (settings.modelStatus?.personal?.revision||"")!==(result.personal?.revision||""))
                    throw Error("Model connection changed. Refresh the workspace.");
                if(willMutate)settleWorkspaceModelMutation(mutationEpoch);
                window.setPersonalProvider(result.personal);
                if(["connect","update"].includes(data.action)&&result.personal)window.confirmPersonalProviderSelection?.(result.personal.revision);
                if(data.action==="disconnect")window.confirmProviderDisconnect?.();
                if(Object.hasOwn(result,"personalSpeech"))window.personalSpeech=result.personalSpeech;
                window.refreshModel(settings);
                chatReady = Boolean(settings.modelStatus.ready);
                syncLockState();
                await setupMic();
                // The model pill already names the selection. Errors remain visible;
                // don't leave a connected/quota/test-message instruction in the chat.
                if(!currentModel())return;
                showTurnStatus("");
                const voiceNeedsAttention=result.speechSetup && Object.values(result.speechSetup).some(state=>
                    !["connected","already-connected","kept-override","not-supported"].includes(state));
                if(result.speechSetup && result.personal && (!simple||voiceNeedsAttention)){
                    showModels(result.personal);
                    const statuses={"connected":"connected","already-connected":"already connected","kept-override":"existing custom connection kept","unavailable":"unavailable","not-supported":"not supported","changed":"connection changed; retry"};
                    info.textContent="Mic: "+(statuses[result.speechSetup.stt]||"not confirmed")+" · Spoken replies: "+(statuses[result.speechSetup.tts]||"not confirmed")+". Catalog access does not verify quota or actual audio.";
                    panel.hideVoice();
                }else panel.close();
                if (!mount && document.querySelector("#full-settings-view:not([hidden])")) renderFullSettings("general");
            } catch (error) {
                info.textContent = error.message;
            } finally {
                busy = content.inert = false;
                if(willMutate)settleWorkspaceModelMutation(mutationEpoch);
                --panelMutations;syncSendButton();
                panel.setLocked(false);
                dialog.querySelector("h2 button").disabled=false;
                if(current()&&data.action==="discover"){
                    if(pending&&currentModel())content.querySelector("select")?.focus();
                    else if(currentModel())content.querySelector('input[type="password"]')?.focus();
                }
            }
        };
        const discard = () => {
            if (pending) prefPost("/api/provider", {action:"discard", revision:pending.revision}).catch(()=>{});
            pending = null;
        };
        dialog.addEventListener("close", discard);
        dialog.addEventListener("cancel", event => {if (busy) event.preventDefault();});
        const connect = (extended=false,selected="") => {
            if(!current()||busy||modelWorkBusy())return;
            ++setupGeneration;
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
            if(!extended && (ownerRouter || localText || publicPersonal))choices.push(["agentrouter","AgentRouter · own credits"]);
            const provider = choose("Provider",choices,choices.some(([id])=>id===selected)?selected:"");
            const {label,key}=keyField();
            dialog.addEventListener("close", () => { key.value = ""; }, {once:true});
            const consent=consentBox("Use my own key on this ChatTPG server and selected provider. Charges may apply to my account.");
            const providerNotice=caption("");
            const catalogPrompt=caption("");
            const freeCredit=consentBox("I confirm my AgentRouter account has only granted free credits: no payment card, paid funding or top-ups. I will stop if those free credits run out.");
            const linkNotice="Only connect AgentRouter if your account has granted free credits and no paid funding. This app cannot independently verify the balance or daily allowance. Requests go to agentrouter.org; no automatic app retry, top-up or alternate-provider fallback.";
            const syncProviderNotice=()=>{
                const ar=provider.select.value==="agentrouter";
                catalogPrompt.textContent=simple&&!ar?"Get models sends this key to "+niceName(provider.select.value)+" through ChatTPG to list models. It does not send a chat message.":ar?"Request the AgentRouter model catalog with your key. This does not prove generation access.":"Verify your key to load the real models available from this provider. No chat request is sent.";
                providerNotice.hidden=simple&&!ar;providerNotice.textContent=ar?linkNotice:"Only OpenRouter connections are constrained to free models. For other providers, check your own free tier or budget.";
                consent.field.querySelector("span").textContent=ar
                    ?"Authorize the ChatTPG server to use my own AgentRouter key for its catalog and manually sent text."
                    :"Use my own key on this ChatTPG server and selected provider. Charges may apply to my account.";
                consent.field.hidden=simple&&!ar;
                if(ar)consent.field.after(freeCredit.field);
                else freeCredit.field.remove();
            };
            provider.select.onchange=()=>{key.value="";consent.input.checked=freeCredit.input.checked=false;syncProviderNotice();};
            const getModels = prefButton("Get models", () => {
                if(!current()||busy||modelWorkBusy())return;
                if (strict && (!simple||provider.select.value==="agentrouter") && !consent.input.checked) {consent.input.focus(); return;}
                const agentrouter=provider.select.value==="agentrouter";
                if(agentrouter && !freeCredit.input.checked){freeCredit.input.focus();return;}
                const value = key.value.trim();
                if (!value) {key.focus(); return;}
                key.value = "";
                change({action:"discover", provider:provider.select.value, key:value, ...(strict ? {consent:true} : {}), ...(agentrouter?{freeCreditOnly:true}:{})});
            }, "primary");
            if(simple){
                catalogPrompt.id="provider-catalog-disclosure";
                getModels.setAttribute("aria-describedby",catalogPrompt.id);
            }
            key.onkeydown = e => { if (e.key === "Enter") getModels.click(); };
            content.replaceChildren(...(simple?[]:[caption(extended?"Advanced · Connect extended model tools":"1 of 2 · Connect a provider","api-step")]),provider.label,label,
                caption("API key, not your account password."),catalogPrompt,providerNotice);
            if (strict) content.append(consent.field);
            syncProviderNotice();
            const getActions=actions(getModels);if(simple)getActions.classList.add("api-form-footer");
            if(simple){
                const awaiting=prefNode("div",null,"api-reference-field");
                awaiting.append(prefNode("span","Model ID"),prefNode("div","Available after key verification","api-model-awaiting"));
                content.append(awaiting);
            }
            content.append(getActions,details("Key security & usage",caption("Enter an API key, not your account password. Use a restricted key with a spending limit, only on a host you trust. The server holds the key in memory for this login for up to six hours; disconnect or sign out to remove it. Catalog access does not verify quota or inference access.")));
            if(window.personalProvider)content.append(actions(prefButton("Back to current model",()=>showModels(window.personalProvider))));
            if(extended)content.append(actions(prefButton("Standard provider setup",()=>connect())));
            else {
                const extra=[];
                if(typedEnabled && (localText || hosted))extra.push(caption("Extended model connections can send more context and may use paid tools."),prefButton("Extended OpenAI / Gemini tools",()=>connect(true)));
                if ((verifiedText || ownerRouter) && window.account?.openRouterOAuth && !window.personalProvider) extra.push(prefButton("OpenRouter free connection",()=>{
                    if(mount){window.closeEmbeddedProviderSettings?.();window.openProvider(true,"chat",mount);}
                    else{dialog.close();window.openProvider(true);}
                }));
                if(extra.length)content.append(details("More connection options",...extra));
            }
            compactOptions();
        };
        // These fields are projections of session metadata; never reconstruct or
        // return even a partial key to the browser. Discovery is not a connection.
        function sessionFields(conn,isPending){
            const provider=prefNode("div",null,"api-reference-field");
            const changeProvider=prefButton(niceName(conn.provider),()=>{
                const extended=["openai","gemini"].includes(conn.provider)&&(localText||verifiedText||ownerRouter);
                connect(extended,conn.provider);
                content.querySelector("select")?.focus();
            },"api-field-choice");
            changeProvider.setAttribute("aria-label","Change provider: "+niceName(conn.provider));
            provider.append(prefNode("span","Provider"),changeProvider);
            const key=prefNode("div",null,"api-reference-field");
            const mask=prefNode("div","••••••••","api-key-mask");
            mask.setAttribute("aria-hidden","true");
            const state=prefNode("span",isPending?"Models loaded":"Connected","api-connection-state");
            state.dataset.connected=String(!isPending);
            state.setAttribute("aria-label",isPending?"Catalog loaded; not yet connected":niceName(conn.provider)+" connected");
            const statusRow=prefNode("div",null,"api-state-line");
            statusRow.append(state);
            if(!isPending){
                const check=prefButton("Check status",async()=>{
                    if(!current()||busy||check.disabled)return;
                    check.disabled=true;
                    const readEpoch=workspaceModelEpoch;
                    try{
                        const result=await request("/api/status",{cache:"no-store"});
                        if(!current()||!check.isConnected||!currentWorkspaceModelEpoch(readEpoch)||workspaceModelPendingEpoch!==null)return;
                        if(result.personal?.revision!==conn.revision||window.personalProvider?.revision!==conn.revision){
                            invalidateWorkspaceModelStatus();
                            panel.hideVoice();
                            dialog.querySelector(":scope > .api-secondary-options")?.remove();
                            content.replaceChildren(caption("This connection changed or expired."),prefButton("Refresh workspace",()=>location.reload()));
                            info.textContent="Refresh before using this connection.";
                            return;
                        }
                        info.textContent="Connected for this login. No chat or provider request was sent.";
                    }catch{if(current()&&check.isConnected)info.textContent="Could not check the connection. Try again.";}
                    finally{check.disabled=false;}
                },"api-status-check");
                statusRow.append(check);
            }
            key.append(prefNode("span","API key"),mask,statusRow);
            return [provider,key];
        }
        const showModels = (conn,edit=false,selectedModel=conn.model) => {
            const agentrouter=conn.provider==="agentrouter";
            const typed=textOnlyProviders.has(conn.provider);
            const name=providerNames[conn.provider]||"Provider";
            if(simple&&!pending&&!edit){
                const model=choose("Model ID",conn.models.map(id=>[id,id]),conn.model);
                // Selecting a different model is a draft. Reuse the approved
                // connection, disclose its scope, and wait for explicit Save.
                // No second catalog request and no credential re-entry.
                model.select.onchange=()=>{if(!busy&&!modelWorkBusy()&&model.select.value!==conn.model){
                    showModels(conn,true,model.select.value);content.querySelector("select")?.focus();
                }};
                const manage=details("Manage connection",prefButton("Use another key",()=>connect(false,conn.provider)),
                    prefButton("Edit connection",()=>showModels(conn,true)),
                    prefButton("Disconnect",()=>change({action:"disconnect"})));
                content.replaceChildren(...sessionFields(conn,false),model.label,manage);
                if(usageLinks[conn.provider])content.append(details("Usage & limits",usageLink(conn.provider)));
                info.textContent="";compactOptions();return;
            }

            const modelLabel=(conn.provider==="openrouter-free-key"?"OpenRouter free":name)+" model";
            const model = choose(simple?"Model ID":modelLabel, conn.models.map(id => [id,id]), selectedModel);
            const search = choose("Web search",typed ? [["off","Off · text only"]] : [["auto","Auto · current questions"],["always","Always"],["off","Off"]], conn.search);
            const speech = choose("Dictation & voice", [["","Host or device audio"],
                ...["alloy","ash","coral","echo","fable","nova","onyx","sage","shimmer"].map(name => [name,"OpenAI · " + name])], conn.speech);
            content.replaceChildren(...(simple?[]:[caption(pending?"2 of 2 · Select a model":"Connected provider","api-step")]),
                ...(simple?sessionFields(conn,Boolean(pending)):[prefNode("div",name,"api-provider-name")]),model.label);
            if(!typed)content.append(search.label); // Unsupported search is disclosed below, not a misleading disabled control.
            if (conn.provider === "openai") content.append(speech.label,caption("Provider dictation and AI voice may have additional charges."));
            const disclosure=agentrouter
                ? "Sends only each manually submitted text to AgentRouter, which may route it to the selected model provider. No history, memory, files, voice, images, web search or computer control. Free credits are account-attested, not independently verified here. No automatic app retry, paid top-up or alternate-provider fallback."
                : typed
                ? "Sends only current text to "+name+". No history, memory, files, web search, image generation or computer control through this chat model."
                : "Sends messages and relevant history, instructions, memory and attachments to "+name+". Model, search and audio charges may apply.";
            content.append(caption(disclosure));
            const canAutoSpeech=Boolean(window.account?.personalAudioBYOK && window.canSelectConnectedModel(conn) && conn.autoSpeechSlots?.length);
            const consent=consentBox(agentrouter?"I authorize the selected AgentRouter model to receive my manually submitted current message.":"I authorize the selected provider to receive this content and charge my own account. No automatic paid fallback.");
            const freeCredit=consentBox("I confirm I will use only granted AgentRouter free credits; this account has no payment card, paid funding or top-ups. No automatic app retry or fallback.");
            // Chat is the default. Never turn a chat grant into a mic/voice grant.
            const audioChoice=consentBox(simple?"Also use this key for supported voice features":"Chat only (do not configure voice now)");
            const withVoice=()=>canAutoSpeech&&(simple?audioChoice.input.checked:!audioChoice.input.checked);
            if(pending&&canAutoSpeech){
                const syncConsent=()=>{
                    consent.input.checked=false;
                    consent.field.querySelector("span").textContent=!withVoice()
                        ?"Authorize this model for chat on my own account. Usage may be billed."
                        :"Authorize chat and configure compatible microphone and spoken replies with this same key. Future recordings and spoken reply text use this provider. No recording starts now. Confirm your free quota; usage may be billed.";
                };
                syncConsent();audioChoice.input.addEventListener("change",syncConsent);
            }
            if(simple)model.select.addEventListener("change",()=>{
                consent.input.checked=false;freeCredit.input.checked=false;
            });
            const useModel=()=>{
                if(!current()||busy||modelWorkBusy())return;
                if (strict && !consent.input.checked) {consent.input.focus(); return;}
                if(agentrouter && !freeCredit.input.checked){freeCredit.input.focus();return;}
                change({action: pending ? "connect" : "update", model:model.select.value,
                    search:search.select.value, speech:speech.select.value, revision:conn.revision,
                    ...(strict ? {consent:true} : {}), ...(agentrouter?{freeCreditOnly:true}:{}), ...(pending&&withVoice()?{autoSpeech:true}:{})});
            };
            const apply = prefButton(pending ? "Connect" : "Save changes", () => useModel(), "primary");
            if (strict) content.append(consent.field);
            if(agentrouter)content.append(freeCredit.field);
            if(pending&&canAutoSpeech)content.append(simple?audioChoice.field:details("Connection options",audioChoice.field));
            if(simple){
                const toolbar=actions(prefButton(pending?"Back":"Cancel",()=>pending?connect(["openai","gemini"].includes(conn.provider)&&(localText||verifiedText||ownerRouter),conn.provider):showModels(conn)),apply);
                toolbar.classList.add("api-form-footer");
                content.append(toolbar);
            }else{
                content.append(actions(apply));
                const secondary=actions(prefButton(pending?"Back":"Use another key",()=>connect()));
                if(!pending)secondary.append(prefButton("Disconnect",()=>change({action:"disconnect"})));
                content.append(secondary);
            }
            if(pending&&!canAutoSpeech)content.append(caption(conn.linkedSpeechSlots?.length&&window.account?.personalAudioBYOK
                ?"Automatic voice setup is unavailable for this connection. Compatible manual voice options are in Advanced voice settings."
                :"Voice is not configured by this chat connection."));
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
            if(!pending&&window.account?.personalAudioBYOK){
                const speech=window.personalSpeech||{};
                content.append(caption("Mic: "+(speech.stt?"connected":"not configured")+" · Spoken replies: "+(speech.tts?"connected":"not configured")+"."));
            }
            info.textContent = agentrouter
                ? pending?"Model catalog returned. Connect within five minutes. Key inference access, free credits and actual reply still need checking.":"Connected using your free-credit confirmation. Verify available credits before testing."
                : pending ? "Key accepted; choose a model and connect within five minutes. A reply still needs testing." : "Connected for this login.";
            if(simple&&pending&&!agentrouter)info.textContent="";
            compactOptions();
        };
        try {
            const readEpoch=workspaceModelEpoch;
            const status = await request("/api/status");
            if(!current()||!currentWorkspaceModelEpoch(readEpoch)||workspaceModelPendingEpoch!==null)return;
            if (strict && (status.personal?.revision || "") !== (window.personalProvider?.revision || "")) {
                invalidateWorkspaceModelStatus();
                content.replaceChildren(prefNode("p","Connection changed. Refresh before switching models."),prefButton("Refresh workspace",()=>location.reload()));
                info.textContent=""; return;
            }
            if (status.personal && !startChange) showModels(status.personal);
            else connect();
        } catch (e) {if(current())info.textContent = e.message;}
    };


    // Public, pre-key browsing only (official directories checked 2026-12-31).
    // Snapshot names do not authorize calls and cannot override the keyed list.
    const openaiCandidates=("gpt-6.3-astra gpt-6.2-astra gpt-6.2-sol gpt-6.1-terra gpt-6-luna gpt-6-astra gpt-6.1-sol gpt-6-sol gpt-5.6-sol gpt-5.6-terra gpt-5.6-luna gpt-5.5 gpt-5.5-pro gpt-5.4 gpt-5.4-pro gpt-5.4-mini gpt-5.2 gpt-5.2-pro chat-latest").split(" ");
    const geminiCandidates=("gemini-4-carbon gemini-4-neon gemini-helium gemini-4-hydrogen gemini-3.8-flash gemini-3.6-flash gemini-3.5-flash-lite gemini-3.1-flash-lite").split(" ");
    const connectionCandidates=Object.freeze({
        openai:openaiCandidates,"openai-typed":openaiCandidates,gemini:geminiCandidates,"gemini-typed":geminiCandidates,
        deepseek:["deepseek-flash","deepseek-v4-pro"],
        anthropic:("claude-fable-5-2 claude-fable-5-1 claude-fable-5 claude-opus-5-6 claude-opus-5-5 claude-opus-5 claude-opus-4-8 claude-opus-4-7 claude-opus-4-6 claude-sonnet-5-6 claude-sonnet-5-5 claude-sonnet-5 claude-sonnet-4-6 claude-haiku-5-5 claude-haiku-4-5-20251001 claude-mythos-5-2 claude-mythos-5-1 claude-mythos-5").split(" "),
        groq:["openai/gpt-oss-120b","openai/gpt-oss-20b","qwen/qwen3.8-27b","llama-3.1-8b-instant","llama-3.3-70b-versatile","minimaxai/minimax-m2.7","meta-models/muse-spark-open"],
        "openrouter-free-key":["openrouter/free"]
    });
    const catalogHome=Object.freeze({
        openai:"https://developers.openai.com/api/docs/models/all",gemini:"https://aistudio.google.com/docs/models",
        anthropic:"https://platform.claude.com/docs/en/models/overview",groq:"https://console.groq.com/docs/models",
        deepseek:"https://api-docs.deepseek.com/quick_start/pricing/", "openrouter-free-key":"https://openrouter.ai/models",
        agentrouter:"https://agentrouter.org/"
    });
    const publicSpecialties={
        openai:{retiredVideo:"sora-2 sora-2-pro",image:"gpt-image-2.6-sunburst gpt-image-2.6-flare gpt-image-2.5-sunburst gpt-image-2.5-flare",
            realtime:"gpt-live-1.2 gpt-live-1.1 gpt-realtime-2.1 gpt-realtime-2.1-mini gpt-realtime-translate gpt-realtime-1.5",
            transcription:"gpt-live-transcribe gpt-realtime-whisper gpt-transcribe",audio:"gpt-audio-1.5",
            embedding:"text-embedding-3-large text-embedding-3-small text-embedding-ada-002",moderation:"omni-moderation-latest"},
        gemini:{realtime:"gemini-live-1 gemini-live-duplex-1 gemini-4-live gemini-4-live-translate gemini-3.8-live gemini-3.8-live-extended-thinking",
            speech:"gemini-3.8-flash-tts gemini-3.8-flash-lite-tts",transcription:"gemini-transcribe-1 gemini-transcribe-live-1 gemini-3.5-transcribe gemini-3.5-transcribe-live",
            image:"gemini-nano-banana-3 gemini-nano-banana-2.1 gemini-3.1-flash-image gemini-3.1-flash-lite-image gemini-3-pro-image",
            video:"gemini-omni-1.2-flash",embedding:"gemini-embedding-2 gemini-embedding-001",world:"genie-4"},
        groq:{transcription:"whisper-large-v3 whisper-large-v3-turbo",speech:"canopylabs/orpheus-arabic-saudi canopylabs/orpheus-v1-english",
            moderation:"meta-llama/llama-prompt-guard-2-22m meta-llama/llama-prompt-guard-2-86m openai/gpt-oss-safeguard-20b"}
    };
    const catalogKind={text:"Text",audio:"Audio",image:"Image",video:"Video",speech:"Speech synthesis",
        retiredVideo:"Video (retired September 2026)",transcription:"Transcription",realtime:"Realtime",embedding:"Embeddings",moderation:"Moderation",rerank:"Reranking",world:"World model",unknown:"Type not supplied"};
    const baseProvider=id=>id.replace(/-typed$/,"");
    async function openCompactConnection(mount,startChange,scope){
        const {hosted,verifiedText,ownerRouter,publicPersonal,localText,strict}=scope;
        const panel=modelPanel("Model & API",false,"chat",mount);
        const {dlg,content,info,current}=panel;
        dlg.classList.add("api-simple","api-single-connect");
        mount.classList.add("api-settings-page");
        mount.querySelector("#settings-page-heading").textContent="Models & API";
        mount.querySelector(".settings-page-description").textContent="Choose a provider and model for your chats.";
        const header=dlg.querySelector("h2");
        header.firstChild.remove();header.setAttribute("role","presentation");
        const close=header.querySelector("button");
        const typed=localText||verifiedText||ownerRouter;
        const choices=typed?[["openai-typed","OpenAI"],["gemini-typed","Google Gemini"]]:[["openai","OpenAI"],["gemini","Google Gemini"]];
        if(typed||hosted&&window.account?.hostedDeepSeekAPI===true)choices.push(["deepseek","DeepSeek"]);
        if(typed||hosted&&window.account?.hostedAnthropicAPI===true)choices.push(["anthropic","Claude"]);
        if(typed||hosted&&window.account?.hostedGroqAPI===true)choices.push(["groq","Groq"]);
        if(typed)choices.push(["openrouter-free-key","OpenRouter · free models only"]);
        if(ownerRouter||localText||publicPersonal)choices.push(["agentrouter","AgentRouter · own credits"]);
        // Preserve an existing explicitly authorized extended local
        // connection; new setup defaults to the bounded typed adapter.
        let active=null,busy=false,pending=null,pendingExpiry=null,formGeneration=0;
        const discard=()=>{
            clearTimeout(pendingExpiry);pendingExpiry=null;
            const rev=pending?.revision;pending=null;
            if(rev)prefPost("/api/provider",{action:"discard",revision:rev}).catch(()=>{});
        };
        dlg.addEventListener("close",discard);
        dlg.addEventListener("cancel",event=>{if(busy)event.preventDefault();});
        function scopeCopy(id,existing){
            if(id==="agentrouter")return "Connect uses your key through this ChatTPG server and AgentRouter. You confirm only granted free credits (no payment card, paid funding or top-ups) and sharing current text. Balance is not independently verified.";
            const name=providerNames[id]||id;
            const audio=Boolean(window.account?.personalAudioBYOK&&["gemini-typed","gemini","groq"].includes(id)&&(localText||ownerRouter||publicPersonal));
            const sharing=textOnlyProviders.has(id)?"current text only":"chat messages, relevant history, instructions, memory and attachments";
            return "Connect uses your key through this ChatTPG server and authorizes "+name+" to receive "+sharing+
                (audio?". Compatible voice models are configured with this key; future recordings and spoken reply text go to "+name+" only when you use voice.":"")+
                ". Your provider usage may be billed. No recording starts now; no paid fallback.";
        }
        function render(selected=active?.provider||choices[0][0],modelValue=active?.model||""){
            if(!current())return;
            ++formGeneration;
            const allChoices=choices.some(([id])=>id===active?.provider)||!active?choices:[...choices,[active.provider,providerNames[active.provider]||active.provider]];
            const provider=choose("Provider",allChoices,selected);
            const field=prefNode("label","Choose model");
            let model=prefNode("input");
            const list=prefNode("datalist");list.id="provider-model-candidates";
            const configureModelInput=control=>{
                control.type="text";control.autocomplete="off";control.spellcheck=false;control.maxLength=200;
                control.placeholder="Choose or enter a model";control.setAttribute("list",list.id);
            };
            configureModelInput(model);field.append(model,list);
            const candidateNote=caption("","api-catalog-note");
            candidateNote.id="provider-catalog-note";
            const modelTier=caption("","api-catalog-note");
            modelTier.id="provider-model-tier";modelTier.hidden=true;
            const {key,label}=keyField();key.setAttribute("aria-label","API key");
            const status=prefNode("span","","api-connection-state");
            const check=caption("API key, not your account password.");
            const consent=caption("");
            const directory=prefNode("a","Official model directory");
            directory.target="_blank";directory.rel="noopener noreferrer";
            function updateCandidates(values,confirmed,rows=[]){
                const id=provider.select.value,base=baseProvider(id),isAgent=id==="agentrouter";
                const kinds=new Map();
                for(const [type,names] of Object.entries(publicSpecialties[base]||{}))
                    for(const name of names.split(" "))kinds.set(name,type);
                const display=confirmed?new Map(rows):new Map(kinds);
                for(const value of values)if(!display.has(value))display.set(value,kinds.get(value)||"text");
                const selectable=new Set(values);
                const wantedTag=(isAgent||confirmed)?"SELECT":"INPUT";
                const oldValue=model.value;
                if(model.tagName!==wantedTag){
                    const control=prefNode(wantedTag.toLowerCase());
                    if(wantedTag==="INPUT")configureModelInput(control);
                    model.replaceWith(control);model=control;wireModel();
                }
                const options=()=>Array.from(display,([mid,kind])=>{
                    const active=selectable.has(mid);
                    const tag=kind==="unknown"&&kinds.has(mid)?kinds.get(mid):kind;
                    const label=String(tag).split(",").map(k=>catalogKind[k]||"Type not supplied").join("/");
                    const tier=window.providerModelTier(id,mid)||(!confirmed&&base==="anthropic"&&mid.startsWith("claude-mythos-")?"Restricted access":
                        !confirmed&&base==="groq"&&["llama-3.1-8b-instant","llama-3.3-70b-versatile","minimaxai/minimax-m2.7","meta-models/muse-spark-open"].includes(mid)?"Enterprise access":"");
                    const o=new Option(mid+(active?"":" · "+label+" · not selectable for chat")+(tier?" · "+tier:""),mid);
                    o.label=o.text;o.disabled=confirmed&&!active;
                    return o;
                });
                const readable=options();
                if(wantedTag==="SELECT"){
                    const placeholder=isAgent&&!confirmed?"Discover from AgentRouter":confirmed?"Choose a model":"Choose or discover models";
                    model.replaceChildren(new Option(placeholder,""),...readable);
                    model.value=selectable.has(oldValue)?oldValue:"";
                }
                list.replaceChildren(...options());
                const official=catalogHome[base]||catalogHome[id];
                directory.hidden=!official;if(official)directory.href=official;else directory.removeAttribute("href");
                candidateNote.textContent=confirmed?
                    "Models listed for this connection. Chat access, billing and quota are not verified.":
                    "Published examples, not account access. Leave model blank and Connect to list models with your key.";
            }
            const same=()=>active&&provider.select.value===active.provider;
            const needsAuto=()=>Boolean(same()&&window.account?.personalAudioBYOK&&(localText||ownerRouter||publicPersonal)&&
                active.autoSpeechSlots?.some(slot=>!window.personalSpeech?.[slot]?.linked));
            const capabilityStatus=caption("","api-catalog-note");
            const syncConsent=()=>{
                const matching=same();
                const tier=window.providerModelTier(provider.select.value,model.value.trim());
                modelTier.textContent=tier==="Paid tier only"?"Paid tier only. Not available on the Gemini Free tier.":
                    tier==="Free tier available"?"Free tier available; your remaining quota is not verified.":
                    tier==="Legacy access only"?"Legacy access only: requires previous Gemini 2.5 access.":"";
                modelTier.hidden=!modelTier.textContent;
                consent.hidden=Boolean(!pending&&matching&&active.unifiedSpeech&&!needsAuto()&&model.value.trim()===active.model&&!key.value);
                capabilityStatus.textContent=!pending&&matching&&active.unifiedSpeech?
                    "Mic: "+(window.personalSpeech?.stt?.linked?"connected":"unavailable")+" · Voice: "+(window.personalSpeech?.tts?.linked?"connected":"unavailable"):"";
                capabilityStatus.hidden=!capabilityStatus.textContent;
            };
            function wireModel(){
                model.setAttribute("aria-label","Choose model");
                model.setAttribute("aria-describedby",candidateNote.id+" "+modelTier.id);
                model.addEventListener("input",syncConsent);
                model.addEventListener("change",syncConsent);
                if(model.tagName==="INPUT")model.onkeydown=event=>{if(event.key==="Enter"){event.preventDefault();void commit(event);}};
            }
            wireModel();
            key.addEventListener("input",()=>{
                if(!busy){
                    if(key.value.trim()){
                        const hadCatalog=Boolean(pending||same()&&model.tagName==="SELECT");
                        if(pending)discard();
                        if(hadCatalog){
                            updateCandidates(connectionCandidates[provider.select.value]||[],false);
                            model.value="";
                        }
                        status.textContent=active?"Current connection retained until Connect":"Not connected";
                        status.dataset.connected="false";
                        key.placeholder="Paste your API key";info.textContent="";
                    }else if(!pending&&same()){
                        updateCandidates(active.models||[],true,active.listedCatalog||[]);model.value=active.model;
                        status.textContent="Connected";status.dataset.connected="true";
                        key.placeholder="•••••••• · Saved for this login";
                    }
                }
                syncConsent();
            });
            const sync=({keepModel=false}={})=>{
                const id=provider.select.value,matching=same();
                updateCandidates(matching?active.models||[]:connectionCandidates[id]||[],Boolean(matching),matching?active.listedCatalog||[]:[]);
                if(!keepModel)model.value=matching?active.model:"";
                key.value="";
                key.placeholder=matching?"•••••••• · Saved for this login":"Paste your API key";
                status.textContent=matching?"Connected":"Not connected";
                status.dataset.connected=String(Boolean(matching));
                consent.textContent=scopeCopy(id,matching);
                if(active&&id!==active.provider)status.textContent="Not connected · current connection retained until Connect";
                syncConsent();
            };
            provider.select.addEventListener("change",()=>{if(!busy){discard();sync();info.textContent="";}});
            const commit=async event=>{
                if(!event?.isTrusted||!current()||busy||modelWorkBusy())return;
                const selectedProvider=provider.select.value,selectedModel=model.value.trim(),newKey=key.value.trim();
                const isAgent=selectedProvider==="agentrouter";
                const usePending=Boolean(!newKey&&pending?.provider===selectedProvider&&(!isAgent||pending.freeCreditOnly===true));
                const listOnly=Boolean(!selectedModel&&!pending&&(newKey||same()));
                if(!selectedModel&&!listOnly){if(usePending||same())model.focus();else key.focus();return;}
                if(!newKey&&!same()&&!usePending){key.focus();return;}
                const previous=active;
                const reselect=!newKey&&!usePending&&same()&&selectedModel===active.model&&active.unifiedSpeech&&!needsAuto();
                if(usePending){clearTimeout(pendingExpiry);pendingExpiry=null;}
                key.value="";
                const generation=formGeneration,sessionContext=window.account?.sessionContext,workspaceContext=workspaceSessionContext;
                const epoch=beginWorkspaceModelMutation();
                const sameSession=()=>currentWorkspaceModelEpoch(epoch)&&window.account?.sessionContext===sessionContext&&workspaceSessionContext===workspaceContext;
                const valid=()=>sameSession()&&current()&&formGeneration===generation;
                async function restorePrevious(){
                    if(!sameSession())return null;
                    let verified=null;
                    try{
                        const v=await request("/api/status",{cache:"no-store"});
                        if(sameSession()&&(v.personal?.revision||"")===(previous?.revision||"")&&typeof v.ready==="boolean")verified=v;
                    }catch{}
                    if(sameSession()){
                        settleWorkspaceModelMutation(epoch);workspaceStatusResolved=Boolean(verified);chatReady=Boolean(verified?.ready);
                        if(verified){window.refreshModel({modelStatus:verified});syncLockState();}
                    }
                    return verified;
                }
                const activeRevision=previous?.revision||"";
                const fixed={consent:true,activeRevision};
                const attestation=selectedProvider==="agentrouter"?{freeCreditOnly:true}:{};
                const search=textOnlyProviders.has(selectedProvider)||strict?"off":"auto";
                busy=true;++panelMutations;panel.setLocked(true);close.disabled=true;syncSendButton();
                info.textContent=listOnly?"Discovering provider models…":newKey?"Verifying key and selected model…":"Updating selected model…";
                let committed=false,keepPending=false;
                const connectPending=async()=>{
                    if(!pending?.models?.includes(selectedModel))throw Error("Choose a model listed for this key.");
                    const auto=Boolean(window.account?.personalAudioBYOK&&(localText||ownerRouter||publicPersonal)&&pending.autoSpeechSlots?.length);
                    const result=await prefPost("/api/provider",{action:"connect",revision:pending.revision,model:selectedModel,search,speech:"",unifiedSpeech:true,...fixed,...attestation,...(auto?{autoSpeech:true}:{})});
                    pending=null;return result;
                };
                try{
                    let result;
                    // A retained credential is not the active recipient while the
                    // free demo is selected. Recheck this exact authorized model
                    // on our server without rediscovery, mutation or a provider call.
                    if(usePending)result=await connectPending();
                    else if(reselect)result={personal:previous};
                    else if(listOnly||newKey||!previous?.models?.includes(selectedModel)){
                        const found=await prefPost("/api/provider",newKey?
                            {action:"discover",provider:selectedProvider,key:newKey,unifiedSpeech:true,...fixed,...attestation}:
                            {action:"discover-retained",provider:selectedProvider,unifiedSpeech:true,...fixed,...attestation});
                        pending=found.pending;
                        if(!pending?.revision||!Array.isArray(pending.models)||pending.provider!==selectedProvider)throw Error("Provider catalog was not verified.");
                        if(!valid()){discard();await restorePrevious();return;}
                        if(listOnly||!pending.models.includes(selectedModel)){
                            // Catalog visibility cannot establish protocol
                            // compatibility or free-credit balance. Keep the
                            // server's five-minute pending connection, not the
                            // raw key, and require a deliberate model choice.
                            if(isAgent&&pending.freeCreditOnly!==true)throw Error("AgentRouter catalog was not verified.");
                            const verified=await restorePrevious();
                            if(!valid()||!verified)throw Error("Connection changed. Refresh workspace.");
                            updateCandidates(pending.models,true,pending.listedCatalog||[]);model.value="";
                            key.placeholder="•••••••• · Key checked";
                            status.textContent=active?"Model selection pending · current connection retained":"Not connected yet";
                            status.dataset.connected="false";
                            info.textContent=(!pending.models.length?"Provider catalog loaded; none are supported by this chat adapter.":(!listOnly?"That model is not available for chat with this key. ":"")+"Choose a listed chat model, then Connect within five minutes.")+" No generation was sent.";
                            keepPending=true;
                            const revision=pending.revision;
                            pendingExpiry=setTimeout(()=>{
                                if(pending?.revision!==revision)return;
                                discard();
                                if(current()&&formGeneration===generation){sync();info.textContent="Model selection expired. Enter your key and Connect again.";}
                            },295000);
                            syncConsent();return;
                        }
                        result=await connectPending();
                    }else{
                        if(!previous?.models?.includes(selectedModel))throw Error("Choose a model previously listed for this key, or enter a new key.");
                        const auto=Boolean(window.account?.personalAudioBYOK&&(localText||ownerRouter||publicPersonal)&&previous.autoSpeechSlots?.length&&(!previous.unifiedSpeech||needsAuto()));
                        const selectable=previous.unifiedSpeech&&!auto&&window.canSelectConnectedModel(previous);
                        result=await prefPost("/api/provider",selectable?
                            {action:"select-model",activeRevision,model:selectedModel}:
                            {action:"update",revision:activeRevision,model:selectedModel,search:previous.search||search,speech:"",unifiedSpeech:true,...fixed,...attestation,...(auto?{autoSpeech:true}:{})});
                    }
                    committed=true;
                    if(!valid())return;
                    if(result.personal?.provider!==selectedProvider||result.personal?.model!==selectedModel||!result.personal?.revision)
                        throw Error("Connection changed. Refresh workspace.");
                    const settings=await request("/api/settings",{cache:"no-store"});
                    const confirmed=settings.modelStatus?.personal;
                    if(!valid()||confirmed?.revision!==result.personal.revision||
                        confirmed.provider!==selectedProvider||confirmed.model!==selectedModel||
                        (reselect&&window.personalProvider?.revision!==activeRevision))
                        throw Error("Connection changed. Refresh workspace.");
                    settleWorkspaceModelMutation(epoch);
                    active=confirmed;
                    window.setPersonalProvider(active);window.confirmPersonalProviderSelection?.(active.revision);
                    if(!reselect)window.personalSpeech=Object.hasOwn(result,"personalSpeech")?result.personalSpeech:null;
                    window.refreshModel(settings);chatReady=Boolean(settings.modelStatus?.ready);syncLockState();
                    await setupMic();
                    if(!valid())return;
                    showTurnStatus("");
                    render(active.provider,active.model);
                    const voiceStates=result.speechSetup;
                    const voiceNotice=voiceStates?Object.entries(voiceStates).filter(([,state])=>!["connected","already-connected"].includes(state)).map(([slot,state])=>(slot==="stt"?"Mic":"Spoken replies")+": "+(state==="not-supported"?"not supported":state==="kept-override"?"existing separate connection retained":"not verified")).join(" · "):"";
                    info.textContent="Connected for this login."+(voiceNotice?" "+voiceNotice+".":"")+" Actual usage depends on provider access and quota.";
                }catch(error){
                    discard();
                    // Only restore an exactly verified previous session; an
                    // uncertain commit never silently routes to a fallback.
                    const verified=!committed?await restorePrevious():null;
                    if(valid()){
                        info.textContent=verified?error.message:"Connection status uncertain. Refresh workspace before sending.";
                        if(!verified)content.append(prefButton("Refresh workspace",()=>location.reload()));
                    }
                }finally{
                    if(!keepPending)discard();settleWorkspaceModelMutation(epoch);
                    busy=false;--panelMutations;panel.setLocked(false);close.disabled=false;syncSendButton();
                    if(current()&&formGeneration===generation&&!committed){
                        if(keepPending)model.focus();
                        else{if(isAgent)sync();key.focus();}
                    }
                }
            };
            const connectButton=prefButton("Connect",commit,"primary");
            key.onkeydown=event=>{if(event.key==="Enter"){event.preventDefault();void commit(event);}};
            // Disconnect is an actual credential revoke, not a hidden
            // advanced-settings action or a cosmetic UI toggle.
            const disconnect=prefButton("Disconnect",async event=>{
                if(!event?.isTrusted||!active||busy||!current()||modelWorkBusy())return;
                discard();
                const epoch=beginWorkspaceModelMutation(),revision=active.revision;
                busy=true;++panelMutations;panel.setLocked(true);close.disabled=true;
                info.textContent="Disconnecting…";
                try{
                    const result=await prefPost("/api/provider",{action:"disconnect",activeRevision:revision,unifiedSpeech:true});
                    const settings=await request("/api/settings",{cache:"no-store"});
                    if(!current()||!currentWorkspaceModelEpoch(epoch)||result.personal||settings.modelStatus?.personal)throw Error("Connection changed.");
                    settleWorkspaceModelMutation(epoch);active=null;window.setPersonalProvider(null);window.personalSpeech=null;window.confirmProviderDisconnect?.();
                    window.refreshModel(settings);chatReady=Boolean(settings.modelStatus?.ready);syncLockState();await setupMic();
                    if(current()&&currentWorkspaceModelEpoch(epoch)){showTurnStatus("");render();info.textContent="Disconnected.";}
                }catch{if(current())info.textContent="Connection status uncertain. Refresh workspace."; }
                finally{settleWorkspaceModelMutation(epoch);busy=false;--panelMutations;panel.setLocked(false);close.disabled=false;syncSendButton();}
            });
            dlg.addEventListener("close",()=>{key.value="";},{once:true});
            const footer=actions(...(active?[disconnect]:[]),connectButton);footer.classList.add("api-form-footer");
            content.replaceChildren(provider.label,field,candidateNote,modelTier,label,status,capabilityStatus,check,consent,directory,footer);
            sync({keepModel:true});model.value=modelValue;syncConsent();
            // A genuine existing OAuth connection remains separately managed
            // by its sanctioned OAuth path, not a guessed or pasted key.
        }
        try{
            const epoch=workspaceModelEpoch,status=await request("/api/status",{cache:"no-store"});
            if(!current()||!currentWorkspaceModelEpoch(epoch)||workspaceModelPendingEpoch!==null)return;
            if((status.personal?.revision||"")!==(window.personalProvider?.revision||"")){
                invalidateWorkspaceModelStatus();content.replaceChildren(caption("Connection changed. Refresh the workspace."),prefButton("Refresh workspace",()=>location.reload()));info.textContent="";return;
            }
            active=status.personal||null;render();info.textContent="";
        }catch{if(current())info.textContent="Could not check the connection. Refresh workspace.";}
    }

    // Voice and chat share one modal. The optional voice overrides are kept
    // in their own form so switching sections does not erase a selected model.
    window.openAudioProviders=()=>window.openProviderSettings({section:"voice"});
    async function initVoice(panel){
        const {dlg,voice}=panel;
        const voiceOpen=()=>panel.current()&&voice.isConnected&&voice.closest("details")?.open;
        if(!window.account?.personalAudioBYOK || !voiceOpen())return;
        const content=prefNode("div",null,"api-fields"),status=caption("Checking voice settings…","api-status");
        const current=()=>voiceOpen()&&content.isConnected;
        status.setAttribute("role","status");voice.append(content,status);
        let slot="stt",pending=null,busy=false,active={stt:null,tts:null};
        let continueWithTTS=false;
        const discard=()=>{if(!pending)return;const old=pending;pending=null;prefPost("/api/provider/audio",{action:"discard",slot:old.slot,revision:old.revision}).catch(()=>{});};
        dlg.addEventListener("close",discard);dlg.addEventListener("cancel",e=>{if(busy)e.preventDefault();});
        panel.setVoiceCleanup(discard);
        const mutate=async data=>{
            if(busy || !current() || modelWorkBusy())return;
            busy=true;++panelMutations;syncSendButton();panel.setLocked(true);content.inert=true;dlg.querySelector("h2 button").disabled=true;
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
            finally{busy=false;--panelMutations;syncSendButton();content.inert=false;panel.setLocked(false);dlg.querySelector("h2 button").disabled=false;}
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
            if(chat?.unifiedSpeech){
                content.replaceChildren(caption("Voice follows the selected provider and API key."),
                    caption("Microphone: "+(active.stt?.linked?"Connected":"Unavailable")+" · Spoken replies: "+(active.tts?.linked?"Connected":"Unavailable")));
                status.textContent="Change the provider in Models & API to configure its compatible features.";
                return;
            }
            const linkedSlots=Array.isArray(chat?.linkedSpeechSlots)?chat.linkedSpeechSlots:[];
            const mode=choose("Voice feature",[["stt","Mic & dictation"],["tts","Spoken replies & call"]],slot);
            mode.select.onchange=()=>{discard();continueWithTTS=false;slot=mode.select.value;show();};
            const connected=slot=>active[slot]?"Connected":"Not set";
            const overview=prefNode("div",null,"api-overview");
            for(const [id,name] of [["stt","Mic & dictation"],["tts","Spoken replies"]]){
                const row=prefNode("div");row.append(prefNode("span",name),prefNode("strong",connected(id)));overview.append(row);
            }
            content.replaceChildren(caption("Voice overrides","api-step"),overview,
                caption("Optional overrides for microphone and spoken replies. Keep the connected key wherever compatible."),mode.label);
            const activeConn=active[slot];
            if(activeConn)content.append(prefNode("div",providerNames[activeConn.provider]+" · "+activeConn.model+(activeConn.voice?" · "+activeConn.voice:"")+(activeConn.linked?" · Chat key":""),"api-provider-name"),
                actions(prefButton("Disconnect "+(slot==="stt"?"mic":"spoken replies"),()=>mutate({action:"disconnect"}))));
            if(chat?.provider==="agentrouter"){
                content.append(caption("AgentRouter supports typed text only in this app. Switch to a supported chat provider before configuring or using voice."),actions(prefButton("Choose chat model",()=>panel.select("chat"))));
                status.textContent="No speech request can use AgentRouter.";
                return;
            }
            if(chat?.autoSpeechSlots?.length && window.canSelectConnectedModel(chat) &&
                chat.autoSpeechSlots.some(id=>!active[id])){
                const consentAuto=consentBox("Configure compatible mic and spoken replies with this connected key. Future recordings and spoken reply text go to this provider. No recording starts now; usage may be billed.");
                const auto=prefButton("Configure both with connected key",async()=>{
                    if(!consentAuto.input.checked){consentAuto.input.focus();return;}
                    if(busy||!current()||modelWorkBusy())return;
                    busy=true;++panelMutations;syncSendButton();panel.setLocked(true);content.inert=true;dlg.querySelector("h2 button").disabled=true;
                    try{
                        const result=await prefPost("/api/provider",{action:"auto-speech",activeRevision:chat.revision,consent:true});
                        if(!current()||window.personalProvider?.revision!==chat.revision)return;
                        if(Object.hasOwn(result,"personalSpeech"))window.personalSpeech=active=result.personalSpeech;
                        window.dispatchEvent(new Event("personal-speech-change"));await setupMic();
                        show();status.textContent="Compatible voice connection checked. Verify quota and test audio.";
                    }catch(error){if(current())status.textContent=error.message;}
                    finally{busy=false;--panelMutations;syncSendButton();content.inert=false;panel.setLocked(false);dlg.querySelector("h2 button").disabled=false;}
                },"primary");
                content.append(details("Configure both automatically",consentAuto.field,actions(auto)));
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
            const advanced=details("Use a different provider or key",provider.label,label,caption("API key, not your account password."),consent.field,actions(prefButton("Get models",()=>{
                if(!current()||busy||modelWorkBusy())return;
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
    const demoStatus=()=>request("/api/demo/status",{method:"POST",cache:"no-store",body:"",
        headers:window.personalProvider?.revision?{"X-Oxygen-Provider":window.personalProvider.revision}:{}});
    function showDemo(snapshot){
        if(!snapshot||snapshot.version!=="hosted-demo-v1"||!snapshot.appLedgerOnly||workspaceSessionBlocked)return;
        const dlg=prefDialog("Hosted free demo");
        const publicText=snapshot.scope==="verified-demo";
        const imageOnlyOwner=snapshot.scope==="owner"&&Object.hasOwn(snapshot.features||{},"images")&&!Object.hasOwn(snapshot.features||{},"chat");
        const publicVoice=publicText&&["stt","tts","call"].some(feature=>Object.hasOwn(snapshot.features||{},feature));
        dlg.append(prefNode("p",imageOnlyOwner?"This signed-in account has a separately reviewed image pilot. Your chat provider remains unchanged.":snapshot.scope==="owner"?"This signed-in account is eligible for the limited shared demo. Public access is not granted by this notice.":publicText?"This verified account can try the limited public shared demo.":"This verified account can try the shared free demo."));
        if(publicText){
            const publicCap=snapshot.publicDailyCap??snapshot.features?.chat?.publicDailyCap;
            const personalCap=snapshot.personalDailyCap??snapshot.features?.chat?.personalDailyCap;
            const caps=Number.isInteger(publicCap)&&Number.isInteger(personalCap)
                ? "Up to "+publicCap+" shared attempts across eligible users and "+personalCap+" per account in a rolling day."
                : "Shared and per-account rolling-day limits apply.";
            dlg.append(prefNode("p",caps+(publicVoice?" Listed voice features have separate limits.":" Text only.")+" No public shared images or paid fallback."));
        }
        dlg.append(prefNode("p","Shared demo quotas are separate from your own optional API key. Counts below are app-enforced reservations; providers may have a lower allowance or outages."));
        const titles={chat:"Groq chat",stt:"Groq speech-to-text / microphone",tts:"Groq text-to-speech",call:"TOD call (uses chat and microphone quota)",images:"Cloudflare images"};
        for(const [feature,value] of Object.entries(snapshot.features||{})){
            if(!Object.hasOwn(titles,feature)||publicText&&feature==="images")continue;
            let summary=value.unknown?"Unavailable / cannot verify":value.available?"App quota available":"App quota exhausted or unavailable";
            if(Number.isInteger(value.sharedDailyRemaining))summary+=" · "+Math.max(0,value.sharedDailyRemaining)+(publicText?" public shared attempts left":" shared daily attempts left");
            if(publicText&&Number.isInteger(value.personalDailyRemaining))summary+=" · "+Math.max(0,value.personalDailyRemaining)+" attempts left for your account";
            if(Number.isInteger(value.sharedDailyFeatureRemaining))summary+=" · "+value.sharedDailyFeatureRemaining+" for this feature";
            if(Number.isInteger(value.resetAt))summary+=" · next app window "+new Date(value.resetAt*1000).toLocaleString();
            dlg.append(prefNode("h3",titles[feature]),prefNode("p",summary));
        }
        dlg.append(prefNode("p",imageOnlyOwner?"Cloudflare receives only an explicitly consented image description. This notice does not contact the image provider or grant shared text or voice access. No paid fallback.":publicText?(publicVoice?"Shared text goes to Groq. Voice is limited to the listed features; microphone audio is sent only after you opt in. No image requests or paid fallback.":"Shared text requests go to Groq. No microphone or image requests are enabled by this notice. No paid fallback."):"Hosted text goes to Groq. If you later opt into the hosted microphone route, audio clips and final recording go to Groq. This informational notice grants no audio access. No paid fallback."));
        dlg.append(prefButton("Use my API key",()=>{dlg.close();window.openProviderSettings({changeProvider:true});}),prefButton("Continue",()=>dlg.close(),"primary"));return dlg;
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
