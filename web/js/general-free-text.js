// Distinct verified-account, no-visitor-key chat panel. It never silently
// changes the current composer/provider or attaches saved workspace context.
(() => {
    const PREFIX="/api/general-free-text/";
    let panel=null;
    const id=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    const same=p=>p.account===window.account&&p.owner===window.account?.storageKey&&
        p.context===workspaceSessionContext&&p.context===window.account?.sessionContext&&
        !workspaceSessionBlocked&&!window.personalProvider;
    const valid=p=>panel===p&&same(p)&&p.epoch===threadEpoch&&p.generation===assistantGeneration&&
        p.thread===activeThreadId&&!document.hidden&&!chatSurface.hidden&&!assistantPaused&&!activeCall&&!capture;
    const fail=r=>{if(!r.ok)throw Object.assign(Error(r.status===429?"Shared free capacity is exhausted or busy. No automatic retry or paid fallback.":
        r.status===403||r.status===404?"Shared free chat is unavailable for this verified sign-in.":"Shared chat did not complete. No automatic fallback."),{status:r.status});};
    const post=(path,data,signal)=>workspaceFetch(PREFIX+path,{method:"POST",signal,...(data?{headers:{"Content-Type":"application/json"},body:JSON.stringify(data)}:{})});
    function cancel(p,remote=true){
        const op=p.op;p.op=null;
        if(!op)return;
        op.controller.abort();
        if(remote&&op.rid&&p.session&&same(p))post("cancel",{sessionId:p.session,requestId:op.rid}).catch(()=>{});
    }
    function close(p,remote=true){
        if(panel!==p)return;
        panel=null;cancel(p,remote);clearInterval(p.guard);clearTimeout(p.deadline);
        if(remote&&p.session&&same(p))post("end",{sessionId:p.session}).catch(()=>{});
        p.messages.replaceChildren();p.input.value="";p.consent.checked=false;
        if(p.dialog.open)p.dialog.close();p.dialog.remove();
    }
    function controls(p){
        p.begin.hidden=Boolean(p.session);p.recentLabel.hidden=Boolean(p.session);p.send.disabled=!p.session||Boolean(p.op)||!p.consent.checked||!p.input.value.trim();
        p.input.disabled=!p.session||Boolean(p.op);p.consent.disabled=!p.session||Boolean(p.op);p.stop.hidden=!p.op?.rid;
    }
    async function begin(p){
        if(!valid(p)||p.op||p.session)return;
        const recent=p.recent.checked;
        if(!window.confirm(recent?"Start shared Qwen chat? Each message you approve and up to two recent question/reply pairs in this panel may be sent to Groq. No saved chats, files, memory or account data. Shared limits apply.":"Start shared Qwen chat? Each message you approve is sent to Groq. Earlier messages, saved chats, files, memory and account data are not sent. Shared limits apply."))return;
        if(!valid(p))return;
        const session=id(),op={controller:new AbortController()};p.op=op;p.session=session;controls(p);p.status.textContent="Starting verified free chat…";
        try{
            const r=await post("start",{sessionId:session,consent:true,recent},op.controller.signal);fail(r);const data=await r.json();
            if(!valid(p)||p.op!==op)return;
            if(data.sessionId!==session||data.recent!==recent||data.seconds!==600||data.remaining!==6)throw Error("Free chat panel could not be confirmed.");
            p.mode=recent;p.status.textContent=recent?"Recent context on: up to two previous question/reply pairs in this panel only. 6 maximum attempts; shared capacity may end earlier.":"Current-message only. Prior replies are visible here but are not sent. 6 maximum attempts; shared capacity may end earlier.";
            p.deadline=setTimeout(()=>{if(valid(p)){close(p);showTurnStatus("Shared free chat reached its time limit.");}},600000);
        }catch(e){if(valid(p)&&p.op===op){if(same(p))post("end",{sessionId:session}).catch(()=>{});p.session="";p.status.textContent=e.message||"Shared free chat unavailable.";}}
        finally{if(valid(p)&&p.op===op){p.op=null;controls(p);if(p.session)p.input.focus();}}
    }
    function add(p,who,text){const item=prefNode("div");item.append(prefNode("strong",who),prefNode("p",text));p.messages.append(item);p.messages.scrollTop=p.messages.scrollHeight;}
    async function send(p){
        if(!valid(p)||!p.session||p.op||!p.consent.checked)return;
        const message=p.input.value.trim();if(!message||message.length>500)return;
        const op={controller:new AbortController(),rid:id()};p.op=op;controls(p);p.status.textContent="Contacting the shared free model…";
        try {
            const r=await post("send",{sessionId:p.session,requestId:op.rid,message,consent:true},op.controller.signal);fail(r);const data=await r.json();
            if(!valid(p)||p.op!==op)return;
            if(typeof data.reply!=="string"||!data.reply.trim()||data.reply.length>12000||data.model!=="qwen/qwen3.8-27b"||!Number.isInteger(data.remaining)||data.remaining<0||data.remaining>6||!Number.isInteger(data.recentPairsUsed)||data.recentPairsUsed<0||data.recentPairsUsed>2||!Number.isInteger(data.recentPairsRetained)||data.recentPairsRetained<0||data.recentPairsRetained>2||(!p.mode&&(data.recentPairsUsed!==0||data.recentPairsRetained!==0)))throw Error("Incomplete shared reply. No fallback.");
            add(p,"You",message);add(p,"ChatTPG",data.reply);p.input.value="";
            p.status.textContent=`${data.remaining} maximum panel attempts left, subject to shared limits. ${p.mode?`${data.recentPairsUsed} prior panel pairs used; ${data.recentPairsRetained} retained.`:"Only your current message was sent."}`;
            if(data.remaining===0){if(same(p))post("end",{sessionId:p.session}).catch(()=>{});p.session="";p.begin.disabled=true;p.recent.disabled=true;p.status.textContent="Panel limit reached. Messages were not saved. Close the panel; no automatic retry.";}
        }catch(e){if(valid(p)&&p.op===op){p.status.textContent=e.message||"Shared free chat unavailable.";if(e.status===409||e.status===403||e.status===404){p.session="";p.begin.disabled=true;p.recent.disabled=true;}}}
        finally{if(valid(p)&&p.op===op){p.op=null;p.consent.checked=false;controls(p);if(p.session)p.input.focus();}}
    }
    window.openGeneralFreeText=async()=>{
        if(panel||!window.account||!workspaceSessionContext||window.personalProvider||workspaceSessionBlocked||activeCall||capture||pendingTextTurns.size||assistantPaused||chatSurface.hidden||document.hidden)return;
        const dlg=prefDialog("Shared free chat · Qwen");dlg.id="general-free-text-dialog";
        const p=panel={dialog:dlg,account:window.account,owner:window.account.storageKey,context:workspaceSessionContext,thread:activeThreadId,epoch:threadEpoch,generation:assistantGeneration,session:"",mode:false};
        p.messages=prefNode("div",null,"general-free-messages");p.messages.setAttribute("role","log");p.messages.setAttribute("aria-label","Temporary chat messages");
        // Accessible, bounded scroll; no saved history, external markup or HTML.
        p.messages.style.maxHeight="36vh";p.messages.style.overflowY="auto";
        p.status=prefNode("p","Checking verified sign-in…");p.status.setAttribute("role","status");
        p.recent=prefNode("input");p.recent.type="checkbox";p.recentLabel=prefNode("label","Include up to two recent question/reply pairs from this panel only (optional)");p.recentLabel.prepend(p.recent);
        p.begin=prefButton("Start free chat",()=>begin(p));p.begin.disabled=true;
        p.input=prefNode("textarea");p.input.maxLength=500;p.input.rows=3;p.input.placeholder="Type a message (up to 500 characters)";p.input.setAttribute("aria-label","Free chat message");
        p.consent=prefNode("input");p.consent.type="checkbox";const consentLabel=prefNode("label","I agree to send this message (and recent panel pairs only if enabled) to Groq. Shared limits apply.");consentLabel.prepend(p.consent);
        p.send=prefButton("Send",()=>send(p),"primary");p.stop=prefButton("Stop",()=>{if(valid(p)){cancel(p);p.consent.checked=false;controls(p);p.status.textContent="Stopped. No automatic retry.";}});
        p.input.oninput=()=>controls(p);p.consent.onchange=()=>controls(p);
        dlg.append(prefNode("p","No personal API key required. This is a temporary text-only panel, not saved chat history. No files, tools, voice, personal history or automatic paid fallback. Visitor demo: 8 shared attempts and 4 per verified account in a rolling 24-hour window; upstream capacity may be lower."),p.status,p.messages,p.recentLabel,p.begin,p.input,consentLabel,p.send,p.stop);
        dlg.addEventListener("close",()=>close(p));dlg.addEventListener("cancel",e=>{e.preventDefault();close(p);});
        p.guard=setInterval(()=>{if(!valid(p))close(p,same(p));},200);
        controls(p);const op={controller:new AbortController()};p.op=op;
        try{const r=await post("status",null,op.controller.signal);fail(r);const data=await r.json();if(!valid(p)||p.op!==op)return;
            if(data.available!==true||data.model!=="qwen/qwen3.8-27b")throw Error("Shared free chat unavailable.");
            p.status.textContent="Eligible for shared Qwen text, subject to shared capacity. Choose whether to include recent panel context, then start.";p.begin.disabled=false;
        }catch(e){if(valid(p)&&p.op===op)p.status.textContent=e.message||"Shared free chat unavailable.";}
        finally{if(valid(p)&&p.op===op){p.op=null;controls(p);}}
    };
    window.closeGeneralFreeText=()=>{if(panel)close(panel,same(panel));};
    for(const event of ["threadchange","pagehide"])window.addEventListener(event,()=>{if(panel)close(panel,same(panel));});
    window.addEventListener("storage",e=>{if(panel&&e.key==="chattpg-workspace-changed")close(panel,false);});
    document.addEventListener("visibilitychange",()=>{if(panel&&document.hidden)close(panel,same(panel));});
})();
