// No requests, installation, pairing or desktop capture on page load.
// Typed requests are a narrow local grammar, not a model or arbitrary command interpreter.
(() => {
    "use strict";
    const id="bakciggekpepahnceggcmgfklgjjjagc";
    const origin="https://bot-assistant-umarmukthar03.onrender.com";
    let session=null;
    const labelPattern=/^[\p{L}\p{N}_][\p{L}\p{N}_ -]{0,55}$/u;
    function proposal(option, text, product) {
        if (option==="up" || option==="down") return {kind:"scroll",value:option};
        if (option==="find" || option==="click") {
            if (option==="click" && product!=="Notepad") return null;
            if (!labelPattern.test(text) || text.trim().split(/ +/).length>8) return null;
            return {kind:option,value:text};
        }
        if (option==="insert" && product==="Notepad" && text.trim() &&
            [...text].length<=120 && [...text].every(c=>c===" " || !/[\p{C}\p{Z}]/u.test(c))) {
            return {kind:option,value:text};
        }
        return null;
    }
    function typedProposal(text, product) {
        // Anchored one-action grammar; never interpret instructions from OCR,
        // a document, a model response, raw audio or a remote page.
        if (/[\r\n]/.test(text)) return null;
        const scroll=/^scroll (up|down)(?: one line)?$/i.exec(text.trim());
        if (scroll) return proposal(scroll[1].toLowerCase(),"",product);
        const find=/^(?:find|locate|where is) (.+?)\??$/iu.exec(text.trim());
        if (find) return proposal("find",find[1],product);
        const click=/^click (.+)$/iu.exec(text.trim());
        if (click) return proposal("click",click[1],product);
        const insert=/^(?:type|insert): (.+)$/iu.exec(text);
        if (insert) return proposal("insert",insert[1],product);
        return null;
    }
    function launchProposal(text) {
        if(typeof text!=="string" || /[\r\n]/.test(text))return null;
        const match=/^open notepad(?: and (?:type|insert)(?::)? (.+))?[.!]?$/iu.exec(text.trim());
        if(!match)return null;
        if(!match[1])return {draft:""};
        // Everything after the exact positive command is literal document
        // text, not a command, hotkey, file path, or program instruction.
        const item=proposal("insert",match[1],"Notepad");
        return item?{draft:"Type: "+item.value}:null;
    }
    function describe(item) {
        if(item.kind==="find") return "Find visible label "+JSON.stringify(item.value)+".";
        if(item.kind==="click") return "Click the visible document label "+JSON.stringify(item.value)+".";
        if(item.kind==="insert") return "Insert literal text "+JSON.stringify(item.value)+" at the current caret.";
        return "Scroll the selected document "+item.value+" one line.";
    }
    function stop() {
        const old=session; session=null;
        if (!old) return;
        clearTimeout(old.pairTimer);
        old.check?.abort();
        try { old.port?.postMessage({stop:true}); } catch {}
        try { old.port?.disconnect(); } catch {}
        if (old.dialog.open) old.dialog.close();
    }
    function open(initialDraft = "") {
        stop();
        const account=window.account, context=workspaceSessionContext;
        const sameWorkspace=()=>Boolean(account && context && account===window.account &&
            account.sessionContext===context && workspaceSessionContext===context && !workspaceSessionBlocked);
        if(!sameWorkspace())return;
        async function verify(s) {
            if(session!==s || !sameWorkspace() || document.hidden)return false;
            const controller=s.check=new AbortController();
            try{
                const data=await boundedDictationRequest("/api/session",{method:"GET",cache:"no-store",
                    credentials:"same-origin",redirect:"error"},5000,controller.signal,"Windows companion session could not be confirmed.");
                return data?.ok===true && session===s && sameWorkspace() && !document.hidden && !controller.signal.aborted;
            }catch{return false;}
            finally{if(s.check===controller)s.check=null;}
        }
        function revoke(s) {
            if(session!==s)return;
            stop();
            if(typeof showTurnStatus==="function")showTurnStatus("Windows companion disconnected. Could not confirm this workspace session.",true);
        }
        // An explicit, reviewed transfer from the web prompt is still only a
        // draft. No pairing or local request occurs until the normal buttons.
        const launch=launchProposal(initialDraft);
        let transferred = launch ? launch.draft : typeof initialDraft === "string" && initialDraft.length<=140 &&
            typedProposal(initialDraft,"Notepad") ? initialDraft : "";
        const d=prefDialog("Windows document companion");
        d.classList.add("sky-companion-dialog");
        const status=prefNode("p","Optional local pilot, not whole-computer control. Requires the reviewed Chrome extension and Windows helper. Screen sharing alone cannot control apps.");
        status.setAttribute("role","status");
        if(transferred)status.textContent+=" Your reviewed request will appear as an editable draft after pairing.";
        const prerequisites=prefNode("p","Supported setup: Windows desktop, approved Chrome extension, locally installed and registered Windows helper, official ChatTPG tab. Other browsers (including Opera), phones and an ordinary website cannot be assumed to support this pilot. No installation or desktop action happens here.");
        const instructions=prefNode("p",launch
            ? "Click the companion extension in the Chrome toolbar on this ChatTPG tab, then Connect. In the visible Windows helper, click Open installed Notepad to approve the actual launch. Refresh windows and select the intended non-sensitive note. Typing still requires local review and approval."
            : "Open a non-sensitive Notepad document, or choose Open installed Notepad in the Windows helper. Click the companion extension in the Chrome toolbar on this ChatTPG tab, then Connect. Select and approve the document in the Windows helper.");
        const tools=prefNode("section");
        tools.setAttribute("aria-label","Document requests");
        const typedLabel=prefNode("label","Type one request");
        const typed=prefNode("input");typed.id="sky-native-command";typed.type="text";typed.maxLength=140;typed.autocomplete="off";
        typedLabel.htmlFor=typed.id;
        typed.placeholder="Find BLUEBIRD";
        const typedHelp=prefNode("small","Examples: Find BLUEBIRD · Click BLUEBIRD · Type: Hello · Scroll down. No multi-step or other-app actions.");
        typedHelp.id="sky-native-command-help";typed.setAttribute("aria-describedby",typedHelp.id);
        const interpret=prefButton("Preview typed request",()=>{
            if(session!==s || !s.key || s.busy) return;
            const next=typedProposal(typed.value,s.product);
            if(!next){
                kind.value="find";value.value="";
                updateDraft();
                draft.textContent="Unsupported request. Try one of the listed examples; no request sent.";
                return;
            }
            kind.value=next.kind==="scroll"?next.value:next.kind;
            value.value=next.kind==="scroll"?"":next.value;
            typed.value="";
            updateDraft();
            send.focus({preventScroll:true});
        });
        const form=prefNode("form");
        form.setAttribute("aria-label","Review document request");
        const kind=prefNode("select");kind.setAttribute("aria-label","Document action");
        for(const [v,label] of [["find","Find a visible label"],["click","Click a label in Notepad text"],["insert","Insert a short line in Notepad"],["up","Scroll up one line"],["down","Scroll down one line"]]) {
            const option=prefNode("option",label);option.value=v;kind.append(option);
        }
        const value=prefNode("input");value.maxLength=120;value.autocomplete="off";value.setAttribute("aria-label","Visible label or text to insert");
        const draft=prefNode("p","Choose an action and check the exact request.","sky-native-draft");
        draft.setAttribute("role","status");
        draft.setAttribute("aria-label","Request preview");
        const send=prefButton("Request local review",()=>{});send.type="submit";
        function updateDraft(){
            const scroll=["up","down"].includes(kind.value);
            value.hidden=scroll;
            value.placeholder=kind.value==="insert"?"Literal text":"Visible label";
            const item=proposal(kind.value,value.value,s.product);
            send.disabled=!item || s.busy || !s.key;
            draft.textContent=item?describe(item)+" The local helper must still review and approve it.":"Choose a supported action and enter a valid label or short line.";
        }
        kind.addEventListener("change",()=>{typed.value=value.value="";updateDraft();});
        value.addEventListener("input",()=>{typed.value="";updateDraft();});
        typed.addEventListener("input",()=>{
            kind.value="find";value.value="";
            updateDraft();
            draft.textContent="Preview typed request before sending.";
        });
        typed.addEventListener("keydown",e=>{
            if(e.key==="Enter" && !e.isComposing){e.preventDefault();interpret.click();}
        });
        function busy(on){
            s.busy=on;
            typed.disabled=interpret.disabled=kind.disabled=value.disabled=on;
            updateDraft();
        }
        const connect=prefButton("Connect Windows companion",async event=>{
            if(!event.isTrusted || session!==s || s.check)return;
            if(!sameWorkspace()){revoke(s);return;}
            if (location.origin!==origin || !window.chrome?.runtime?.connect) {
                status.textContent="Cannot reach companion from this browser or site. On Windows, open the official ChatTPG site in Chrome with the approved pilot installed and armed via its toolbar icon. No desktop control is active.";return;
            }
            connect.disabled=true;
            if(!await verify(s)){revoke(s);return;}
            try {
                const port=window.chrome.runtime.connect(id,{name:"skydive-v1"});
                s.port=port;
                status.textContent="Waiting for local permission. Check the visible Windows helper and approve the intended Notepad document. No document access yet.";
                s.pairTimer=setTimeout(()=>{
                    if(session!==s||s.port!==port||s.key)return;
                    s.port=null;connect.disabled=false;
                    try{port.postMessage({stop:true});port.disconnect();}catch{}
                    status.textContent="Pairing timed out. Check the Chrome toolbar extension and Windows helper registration, then arm this tab and Connect again. No action taken.";
                },35000);
                port.onMessage.addListener(m=>{
                    if(session!==s || port!==s.port) return;
                    if(!sameWorkspace()){revoke(s);return;}
                    if(!s.key && typeof m?.paired==="string" && /^[\w-]{43}$/.test(m.paired) &&
                       ["Notepad","WordPad (read only)"].includes(m.product)){
                        clearTimeout(s.pairTimer);s.key=m.paired;s.product=m.product;
                        tools.hidden=false;
                        for(const opt of kind.options) if(["insert","click"].includes(opt.value)) opt.disabled=m.product!=="Notepad";
                        kind.value="find";value.value="";
                        typed.value=transferred;
                        transferred="";
                        busy(false);
                        if(typed.value) draft.textContent="Check the transferred words, then preview the request. Nothing was sent.";
                        status.textContent="Connected to "+m.product+". The helper asks before every action; pairing lasts up to 3 minutes.";
                        typed.focus({preventScroll:true});
                    } else if(s.busy && m?.seq===s.seq && typeof m.ok==="boolean" && typeof m.status==="string"){
                        typed.value=value.value="";
                        busy(false);
                        status.textContent=(m.ok?"Completed: ":"Not completed: ")+m.status.slice(0,160);
                        typed.focus({preventScroll:true});
                    }
                });
                port.onDisconnect.addListener(()=>{
                    const failure=String(window.chrome.runtime.lastError?.message||"");
                    if(session!==s || port!==s.port) return;
                    clearTimeout(s.pairTimer);
                    const paired=Boolean(s.key);
                    s.key="";s.port=null;s.product="";s.seq=0;
                    tools.hidden=true;typed.value=value.value="";kind.value="find";
                    busy(false);
                    connect.disabled=false;
                    status.textContent=paired?"Disconnected. The previous reviewed action may not have completed; no desktop control is active."
                        :/receiving end|could not establish|extension context/i.test(failure)
                            ?"Cannot reach companion extension. In Windows Chrome, verify the approved extension is enabled, click its toolbar icon on this ChatTPG tab, then Connect. No action taken."
                            :/native messaging|native host/i.test(failure)
                                ?"Cannot reach the Windows helper. Confirm the approved native helper is installed and registered for Chrome, then arm this tab again. No action taken."
                                :"Disconnected before pairing. Check the approved Chrome extension is armed on this tab and the Windows helper is registered and visible. If using Opera or mobile, use the supported Windows Chrome setup instead. No desktop control is active.";
                    connect.focus({preventScroll:true});
                });
            } catch { clearTimeout(s.pairTimer);connect.disabled=false; status.textContent="No companion connection. Check the Windows Chrome extension and registered helper. No action taken."; }
        });
        const s=session={dialog:d,port:null,key:"",product:"",seq:0,busy:false,pairTimer:null,check:null};
        tools.hidden=true;
        form.append(kind,value,draft,send);
        tools.append(typedLabel,typed,typedHelp,interpret,form);
        // requestSubmit() may produce a trusted submit event. Require the
        // actual user's click or Enter on this reviewed, unchanged proposal.
        let submitGesture=null;
        function noteGesture(e) {
            if(e.isTrusted && !e.isComposing && !s.busy)
                submitGesture={at:performance.now(),kind:kind.value,value:value.value};
        }
        send.addEventListener("click",noteGesture);
        form.addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.repeat)noteGesture(e);});
        form.onsubmit=async e=>{
            e.preventDefault();
            const gesture=submitGesture;submitGesture=null;
            if(!e.isTrusted || !gesture || performance.now()-gesture.at>=1000 ||
                gesture.kind!==kind.value || gesture.value!==value.value ||
                session!==s || !s.key || !s.port || s.busy || s.check)return;
            if(!sameWorkspace()){revoke(s);return;}
            const item=proposal(kind.value,value.value,s.product);
            if(!item){updateDraft();return;}
            const port=s.port,key=s.key,seq=s.seq,product=s.product;
            busy(true);
            if(!await verify(s)){revoke(s);return;}
            // A stale response cannot post to a newly paired/edited document.
            if(session!==s || s.port!==port || s.key!==key || s.seq!==seq ||
                s.product!==product || gesture.kind!==kind.value || gesture.value!==value.value){revoke(s);return;}
            try {port.postMessage({key,seq:++s.seq,...item});}
            catch {stop();return;}
            status.textContent="Awaiting your local review. Use the Windows helper to review or decline, or Stop & disconnect here. Nothing executes automatically.";
        };
        d.append(status,prerequisites,instructions,connect,tools,prefButton("Stop & disconnect",()=>{window.dispatchEvent(new Event("skydive-document-stop"));stop();}));
        d.addEventListener("close",()=>{if(session===s) stop();},{once:true});
    }
    window.addEventListener("pagehide",stop);
    window.chatTPGDocumentCompanion=Object.freeze({open,stop,active:()=>Boolean(session),isDocumentRequest:text=>typeof text==="string" && text.length<=160 && Boolean(launchProposal(text) || typedProposal(text,"Notepad"))});
})();
