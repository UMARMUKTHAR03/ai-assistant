// Narrow owner-only typing surface for the existing reviewed shared text route.
// This is separate from the ordinary composer, voice and general free panel.
(() => {
    const TEXT="/api/shared-free-text", MODEL="qwen/qwen3.8-27b", MAX=500;
    const eligibleProofs=new WeakSet();
    let panel=null;
    const id=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    const same=p=>p.account===window.account && p.owner===window.account?.storageKey &&
        p.context===workspaceSessionContext && p.context===window.account?.sessionContext &&
        !workspaceSessionBlocked && !window.personalProvider;
    const foreground=p=>same(p) && p.epoch===threadEpoch && p.generation===assistantGeneration &&
        p.thread===activeThreadId && !document.hidden && !chatSurface.hidden && !assistantPaused &&
        !activeCall && !pendingCallSetup && !capture && !window.skydiveMicActive?.() &&
        !window.sharedVoiceBusy?.() && !pendingTextTurns.size;
    const valid=p=>panel===p && foreground(p);
    const post=(path,data,signal)=>workspaceFetch(path,{method:"POST",signal,
        ...(data?{headers:{"Content-Type":"application/json"},body:JSON.stringify(data)}:{})});
    const safeMessage=text=>typeof text==="string" && text.trim().length>0 && text.length<=MAX &&
        !/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/.test(text) && !/[\uD800-\uDFFF]/u.test(text);
    const safeReply=text=>typeof text==="string" && text.trim().length>0 && text.length<=12000 &&
        !/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f]/.test(text) && !/[\uD800-\uDFFF]/u.test(text);
    const statusError=code=>code===429?"Shared free capacity is exhausted or busy. No automatic retry or paid fallback.":
        [401,403,404].includes(code)?"Shared text is unavailable for this sign-in.":
        "Shared text did not complete. No automatic retry or fallback.";
    const readyStatus=data=>data?.available===true && data.model===MODEL &&
        data.maxChars===MAX && data.currentMessageOnly===true;
    window.checkOwnerSharedText=async signal=>{
        if(!window.account || !workspaceSessionContext || panel)return null;
        const proof={account:window.account,owner:window.account.storageKey,context:workspaceSessionContext,
            thread:activeThreadId,epoch:threadEpoch,generation:assistantGeneration};
        if(!foreground(proof)||signal?.aborted)return null;
        try {
            const r=await post(TEXT+"/status",null,signal);
            if(!r.ok || !foreground(proof) || signal?.aborted)return null;
            const data=await r.json();
            if(!foreground(proof)||signal?.aborted||!readyStatus(data))return null;
            eligibleProofs.add(proof);
            return proof;
        }catch{return null;}
    };
    function cancel(p,remote=true) {
        const op=p.op;p.op=null;
        if(!op)return;
        op.controller.abort();
        // Never send old cancellation credentials into a new sign-in/provider.
        if(remote && same(p))post(TEXT+"/cancel",{requestId:op.rid}).catch(()=>{});
    }
    function close(p,remote=true) {
        if(panel!==p)return;
        panel=null;
        cancel(p,remote);
        clearInterval(p.guard);clearTimeout(p.deadline);
        p.reviewed=null;
        p.messages.replaceChildren();p.input.value="";
        if(p.dialog.open)p.dialog.close();
        p.dialog.remove();
    }
    window.closeOwnerSharedText=(remote=true)=>{if(panel)close(panel,remote);};
    function controls(p) {
        const busy=Boolean(p.op)||p.ended;
        const reviewing=p.reviewed!==null;
        p.send.hidden=reviewing;
        p.send.disabled=busy||reviewing||!safeMessage(p.input.value.trim());
        p.input.disabled=busy;
        p.review.hidden=!reviewing;
        p.approve.disabled=busy||!reviewing;
        p.stop.hidden=!p.op;
    }
    function dismissReview(p,focus=false) {
        p.reviewed=null;controls(p);
        if(focus&&valid(p))p.input.focus();
    }
    function review(p) {
        if(!valid(p)||p.op||p.ended||p.reviewed!==null)return;
        const message=p.input.value.trim();
        if(!safeMessage(message))return;
        p.reviewed=message;controls(p);
        // Default focus is the non-sending choice. Reviewing a message is
        // never itself consent or an upstream request.
        p.reviewCancel.focus();
    }
    function add(p,who,text) {
        const item=prefNode("div");
        item.append(prefNode("strong",who),prefNode("p",text));
        p.messages.append(item);p.messages.scrollTop=p.messages.scrollHeight;
    }
    async function send(p) {
        if(!valid(p)||p.op||p.ended||p.reviewed===null)return;
        const message=p.input.value.trim();
        // The in-app approval is single-use and tied to the exact draft.
        // Even a programmatic edit without an input event invalidates it.
        if(!safeMessage(message)||p.reviewed!==message){dismissReview(p,true);return;}
        p.reviewed=null;
        const op={controller:new AbortController(),rid:id()};p.op=op;
        controls(p);p.status.textContent="Sending…";
        const current=()=>valid(p)&&p.op===op&&!op.controller.signal.aborted;
        let verifying=false;
        const rejectPublication=()=>{
            if(!current())return;
            // No reply may be published or retained if the actual current
            // cookie/verified owner cannot be proved after the response.
            // Do not send an old request cancellation into a replaced login.
            close(p,false);
            if(!workspaceSessionBlocked)showTurnStatus("Owner eligibility could not be confirmed. No reply shown.",true);
        };
        try {
            const r=await post(TEXT,{requestId:op.rid,message,consent:true},op.controller.signal);
            if(!current())return;
            if(!r.ok){
                if([401,403,404].includes(r.status)){rejectPublication();return;}
                p.status.textContent=statusError(r.status);return;
            }
            const data=await r.json();
            if(!current())return;
            if(data?.model!==MODEL||!safeReply(data.reply)){
                p.status.textContent="Incomplete shared reply. No fallback.";return;
            }
            // A replacement HttpOnly cookie need not trigger a storage event.
            // Reauthorize using the actual browser cookie and same request
            // context just before publishing. This does not reserve quota,
            // send contents or contact the model, and shares Stop's abort.
            verifying=true;
            p.status.textContent="Checking current owner eligibility before showing the reply…";
            const check=await post(TEXT+"/status",null,op.controller.signal);
            if(!current())return;
            if(!check.ok){rejectPublication();return;}
            const checkData=await check.json();
            if(!current())return;
            if(!readyStatus(checkData)){rejectPublication();return;}
            add(p,"You",message);add(p,"ChatTPG",data.reply);
            p.input.value="";p.status.textContent="";
        }catch{
            if(current()){
                if(verifying)rejectPublication();
                else p.status.textContent="Shared text did not complete. No automatic retry or fallback.";
            }
        }finally{
            if(current()){
                p.op=null;controls(p);
                if(!p.ended)p.input.focus();
            }
        }
    }
    window.openOwnerSharedText=proof=>{
        if(panel||!proof||!eligibleProofs.has(proof)||!foreground(proof))return;
        eligibleProofs.delete(proof);
        const dlg=prefDialog("Qwen · Shared");
        dlg.id="owner-shared-text-dialog";
        const p=panel={...proof,dialog:dlg,op:null,ended:false,reviewed:null};
        p.messages=prefNode("div",null,"general-free-messages");
        p.messages.setAttribute("role","log");p.messages.setAttribute("aria-label","Temporary text replies");
        p.messages.style.maxHeight="36vh";p.messages.style.overflowY="auto";
        p.status=prefNode("p");
        p.status.setAttribute("role","status");
        p.input=prefNode("textarea");p.input.maxLength=MAX;p.input.rows=3;
        p.input.placeholder="Type a message";
        p.input.setAttribute("aria-label","Shared text message");
        p.send=prefButton("Send",()=>review(p),"primary");
        p.review=prefNode("div");
        p.review.setAttribute("role","group");p.review.setAttribute("aria-label","Review message");
        const consent=prefNode("p","Send only this message to Groq? No chat history or files. Shared limits apply; no paid fallback.");
        consent.id="owner-shared-text-consent";
        p.review.setAttribute("aria-describedby",consent.id);
        p.reviewCancel=prefButton("Cancel",()=>dismissReview(p,true));
        p.approve=prefButton("Send to Groq",()=>send(p),"primary");
        p.approve.setAttribute("aria-describedby",consent.id);
        p.review.append(consent,p.reviewCancel,p.approve);
        p.stop=prefButton("Stop",()=>{
            if(!valid(p))return;
            cancel(p);controls(p);p.status.textContent="Stopped. Draft kept; no automatic retry.";
        });
        p.input.addEventListener("input",()=>dismissReview(p));
        dlg.append(prefNode("p","Temporary chat · 500-character limit. ChatTPG doesn't save messages here."),
            p.status,p.messages,p.input,p.send,p.review,p.stop);
        dlg.addEventListener("close",()=>close(p));
        dlg.addEventListener("cancel",e=>{e.preventDefault();close(p);});
        p.guard=setInterval(()=>{if(!valid(p))close(p,same(p));},200);
        p.deadline=setTimeout(()=>{if(panel===p){close(p,same(p));showTurnStatus("Shared free text preview reached its time limit.");}},600000);
        controls(p);p.input.focus();
    };
    for(const event of ["threadchange","pagehide"])window.addEventListener(event,()=>{if(panel)close(panel,same(panel));});
    window.addEventListener("storage",e=>{if(panel&&e.key==="chattpg-workspace-changed")close(panel,false);});
    document.addEventListener("visibilitychange",()=>{if(panel&&document.hidden)close(panel,same(panel));});
})();
