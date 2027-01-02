// Deliberately one closed local algebra task; never infer generic work or
// forward a claimed task to a model, attachment handler, or voice feature.
(() => {
    "use strict";
    const prefix=/^(?:Create a separate task:|தனி பணி உருவாக்கு:)\s*/iu;
    let dialog=null, card=null, task=null, timer=null, routeToken=0, busy=false;
    let mode="unknown",bound=null,checking=null,notice="",recoveryReload=null;
    const terminal=new Set(["completed","failed","cancelled"]);
    const states=new Set(["queued","running","paused"]);
    const matches=message=>typeof message==="string"&&prefix.test(message.trim());
    const pending=()=>Boolean(task&&states.has(task.state));
    function allowed(){
        return Boolean(workspaceSessionContext&&currentClockScope()&&activeThreadId!=="__temp__"&&
            !selectedFiles.length&&!activeReplyQuote&&!readingFiles&&!composing&&!handleCallText&&!capture&&!activeCall&&
            !input.disabled&&!input.readOnly&&!pending());
    }
    window.delegatedTaskMatches=matches;
    window.delegatedTaskAllowed=allowed;
    window.delegatedTaskPending=pending;
    const post=data=>request("/api/delegated-tasks",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
    // Only saved-task recovery/discovery has this new bounded wait. The
    // original known-enabled polling, review and mutation requests are intact.
    async function recoveryRequest(path,options={}){
        const controller=new AbortController(),sessionSignal=workspaceSessionAbort.signal;
        const abort=()=>controller.abort();
        if(sessionSignal.aborted)abort();
        else sessionSignal.addEventListener("abort",abort,{once:true});
        const timer=setTimeout(abort,8000);
        try{return await request(path,{...options,signal:controller.signal});}
        finally{clearTimeout(timer);sessionSignal.removeEventListener("abort",abort);}
    }
    const still=scope=>scope.context===workspaceSessionContext&&!workspaceSessionBlocked&&
        scope.thread===activeThreadId&&scope.epoch===threadEpoch&&scope.generation===assistantGeneration;
    const scope=()=>({context:workspaceSessionContext,thread:activeThreadId,epoch:threadEpoch,generation:assistantGeneration});
    const el=(tag,text)=>{const e=document.createElement(tag);if(text!==undefined)e.textContent=text;return e;};
    function button(label,action){
        const b=el("button",label);b.type="button";b.addEventListener("click",action);return b;
    }
    function closeModal(){
        if(dialog){const d=dialog;dialog=null;d.close();d.remove();}
    }
    function newModal(title){
        closeModal();
        const d=el("dialog");d.className="delegated-task-dialog";d.setAttribute("aria-label",title);
        d.append(el("h2",title));document.body.append(d);dialog=d;
        d.addEventListener("close",()=>{if(dialog===d)dialog=null;d.remove();});
        d.showModal();return d;
    }
    async function review(message){
        if(!allowed()){showTurnStatus("Use an ordinary signed-in General chat for a separate task. No message or file was sent to a model.",true);return;}
        if(dialog||busy)return;
        const captured=scope(),requestId=crypto.randomUUID();
        const d=newModal("Review separate task"),status=el("p","Checking the exact algebra request…");
        status.setAttribute("role","status");d.append(status);
        const cancel=button("Cancel",closeModal);d.append(cancel);
        const payload={message,sourceThread:captured.thread,requestId,generation:captured.generation};
        try{
            const reviewed=await post({action:"preview",...payload});
            if(dialog!==d||!still(captured)){if(dialog===d)closeModal();return;}
            status.textContent="One private algebra task, performed by the app without a model, API key, files, or chat history.";
            const exact=el("p",reviewed.text);exact.className="delegated-task-exact";d.append(exact);
            d.append(el("p","Creates a separate ordinary chat with only this request. Work runs when the service is awake. Closing before confirmation creates nothing. Once confirmed, the task can finish after you close this page."));
            const confirm=button("Create task",async()=>{
                if(busy||dialog!==d||!still(captured)||composerCommand()!==message||!allowed()){
                    status.textContent="The conversation or draft changed. Review again.";return;
                }
                busy=true;confirm.disabled=true;
                status.textContent="Creating the reviewed task…";
                try{
                    const result=await post({action:"create",...payload,epoch:reviewed.epoch,sourceRevision:reviewed.sourceRevision,
                        digest:reviewed.digest,expires:reviewed.expires,proof:reviewed.proof});
                    if(dialog!==d||!still(captured))return;
                    if(result.retired){status.textContent="This reviewed task was retired. Nothing was recreated.";return;}
                    if(!savedRouteId(result.threadId))throw Error("Task response unavailable. Recheck your chats.");
                    closeModal();
                    if(composerCommand()===message){
                        window.clearSentDraft?.();input.value="";resizeComposer();syncSendButton();
                    }
                    await loadConversations();
                    if(still(captured))await switchThread(result.threadId);
                }catch(e){
                    if(dialog===d&&still(captured)){
                        // The same confirmed review is retried, never a new task UUID.
                        status.textContent=(e.message||"Task status uncertain.")+" Recheck your chats or retry this same review.";
                        confirm.textContent="Retry this review";
                        if(e.message?.includes("Task record limit reached")&&!d.querySelector("[data-task-reset]")){
                            const reset=button("Reset task records…",resetReview);reset.dataset.taskReset="1";d.append(reset);
                        }
                    }
                }finally{busy=false;if(dialog===d)confirm.disabled=false;}
            });
            confirm.className="confirm";d.append(confirm);
        }catch(e){
            if(dialog===d&&still(captured))status.textContent=e.message||"Task review unavailable. Nothing was sent to a model.";
        }
    }
    window.routeDelegatedTask=(message,files)=>{
        if(!matches(message))return false;
        if(files.length){showTurnStatus("Separate algebra tasks do not take files. Nothing was uploaded.",true);return true;}
        void review(message);return true;
    };
    function ensureCard(){
        if(card)return card;
        card=el("section");card.className="delegated-task-status";card.hidden=true;
        card.setAttribute("aria-label","Separate task status");
        document.querySelector("#conversation")?.append(card);
        return card;
    }
    function stopPoll(){if(timer!==null){clearTimeout(timer);timer=null;}}
    function visible(){return !document.hidden&&!document.querySelector(".chat")?.hidden&&!workspaceSessionBlocked;}
    function schedule(){
        stopPoll();
        // Only an authoritatively enabled execution path may poll. Recovery
        // (or unresolved/outage status) never schedules idle network checks.
        if(mode==="enabled"&&pending()&&visible())timer=setTimeout(poll,1500);
    }
    function render(){
        const panel=ensureCard();
        panel.replaceChildren();panel.hidden=!task;
        if(!task)return;
        const statusText=task.state==="queued"?"Queued":task.state==="running"?"Running one algebra task":
                         task.state==="paused"?"Task paused":task.state==="completed"?"Task completed":
                         task.state==="failed"?"Task failed; no unverified answer was added":"Task cancelled";
        let text=statusText;
        if(mode==="enabled"&&task.state==="queued")text+=" · runs when the service is awake";
        if(mode!=="enabled"){
            // Running/queued is the persisted prior state, not a claim that
            // execution continues on a disabled or unavailable host.
            text="Saved state: "+task.state+" · "+(mode==="unknown"?"Checking task availability":
                mode==="recovery"?"Task execution disabled on this host":
                mode==="disabled"?"Task execution unavailable on this host":"Task status unavailable; saved state retained");
        }
        if(notice)text+=". "+notice;
        const status=el("p",text);status.setAttribute("role","status");
        if(task.globalPaused&&states.has(task.state)&&mode==="enabled")status.textContent+=" · Assistant globally paused";
        panel.append(status);
        const actions=el("div");
        if(mode==="enabled"){
            if(states.has(task.state)){
                const action=task.state==="paused"?"resume":"pause";
                actions.append(button(action==="resume"?"Resume task":"Pause task",()=>void control(action)));
                actions.append(button("Cancel task",()=>void control("cancel")));
            }
            actions.append(button("Reset task records…",resetReview));
        }else if(mode==="recovery"||mode==="unavailable"){
            if(mode==="recovery"&&pending())actions.append(button("Cancel task",()=>void control("cancel")));
            actions.append(button("Recheck task",()=>{if(!busy&&!checking&&!recoveryReload)void poll();}));
        }
        panel.append(actions);
    }
    function recoveryMeta(status,id){
        const next=status?.task;
        return status?.enabled===false&&status.recoveryEnabled===true&&status.executionEnabled===false&&
            next&&next.id===id&&(states.has(next.state)||terminal.has(next.state))&&
            typeof next.globalPaused==="boolean"&&(next.reason===null||typeof next.reason==="string")?next:null;
    }
    async function reloadRecoveryTerminal(next,captured,token){
        if(!still(captured)||token!==routeToken||!task||next.id!==task.id||!terminal.has(next.state))return;
        const guard={captured,token,id:task.id,state:next.state};recoveryReload=guard;
        notice="Checking saved terminal history before unlocking this chat.";render();
        // Keep prior pending state until the authoritative reload confirms
        // the same task and terminal state. An error/mismatch is no unlock.
        try{await loadThreadHistory(captured.epoch,workspaceViewEpoch,{preserveView:true,boot:true});}
        catch(e){/* keep prior pending state */}
        finally{if(recoveryReload===guard){recoveryReload=null;if(still(captured)&&token===routeToken){mode="unavailable";notice="Saved task history could not be confirmed. Recheck manually.";render();syncLockState();}}}
    }
    async function control(action){
        if(!task||busy)return;
        const captured=scope(),id=task.id,token=routeToken,isRecovery=mode==="recovery";
        if(isRecovery&&(action!=="cancel"||!pending()||checking||recoveryReload)||!isRecovery&&mode!=="enabled")return;
        busy=true;
        try{
            if(isRecovery){
                const result=await recoveryRequest("/api/delegated-tasks",{method:"POST",headers:{"Content-Type":"application/json"},
                    body:JSON.stringify({action:"cancel",taskId:id,targetThread:captured.thread,generation:captured.generation})});
                if(!still(captured)||token!==routeToken)return;
                const next=recoveryMeta(result,id);
                if(!next||!terminal.has(next.state))throw Error("Saved task cancellation is uncertain.");
                await reloadRecoveryTerminal(next,captured,token);
            }else{
                await post({action,taskId:id,generation:captured.generation});
                if(still(captured))await poll(true);
            }
        }catch(e){if(still(captured)&&token===routeToken){
            if(isRecovery){mode="unavailable";notice="Cancellation status uncertain. Recheck manually; no automatic retry.";render();syncLockState();}
            else showTurnStatus(e.message||"Task state unavailable.",true);
        }}finally{busy=false;}
    }
    function resetReview(){
        const captured=scope(),d=newModal("Reset task records");
        d.append(el("p","This revokes all pending task approvals and removes task receipts. Existing ordinary chats and their saved messages are kept."));
        const label=el("label","Type RESET TASKS to confirm"),field=el("input");field.type="text";field.autocomplete="off";label.append(field);d.append(label);
        const status=el("p");status.setAttribute("role","status");d.append(status);
        const confirm=button("Reset task records",async()=>{
            if(busy||!still(captured)||field.value!=="RESET TASKS")return;
            busy=true;confirm.disabled=true;
            try{
                await post({action:"reset",generation:captured.generation,confirmation:"RESET TASKS"});
                if(still(captured)){
                    closeModal();
                    if(savedRouteId(activeThreadId))await loadThreadHistory(threadEpoch,workspaceViewEpoch,{preserveView:true,boot:true});
                    else showTurnStatus("Task records reset. Ordinary chats are kept.");
                }
            }catch(e){if(dialog===d)status.textContent=e.message||"Reset status uncertain. Recheck your task records.";}
            finally{busy=false;if(dialog===d)confirm.disabled=field.value!=="RESET TASKS";}
        });
        confirm.disabled=true;field.addEventListener("input",()=>confirm.disabled=field.value!=="RESET TASKS"||busy);
        d.append(button("Cancel",closeModal),confirm);
    }
    async function poll(force=false){
        stopPoll();if(!task||!visible()||checking&&!force)return;
        const captured=scope(),token=routeToken,last=task.state,id=task.id,mark={};checking=mark;
        try{
            const read=mode==="enabled"?request:recoveryRequest;
            const status=await read("/api/delegated-tasks?thread="+encodeURIComponent(captured.thread),{cache:"no-store"});
            if(!still(captured)||token!==routeToken||checking!==mark)return;
            notice="";
            if(status?.enabled===true){
                mode="enabled";task=status.task||null;render();syncLockState();
                if(!task||states.has(last)&&!states.has(task.state)){
                    await loadThreadHistory(captured.epoch,workspaceViewEpoch,{preserveView:true,boot:true});
                }else schedule();
            }else if(status?.enabled===false&&status.recoveryEnabled===true&&status.executionEnabled===false){
                const next=recoveryMeta(status,id);
                if(!next||terminal.has(last)&&next.state!==last){mode="unavailable";notice="Saved task status could not be confirmed. Recheck manually.";render();return;}
                mode="recovery";
                if(states.has(last)&&terminal.has(next.state))await reloadRecoveryTerminal(next,captured,token);
                else{task=next;render();syncLockState();}
            }else if(status?.enabled===false){mode="disabled";render();}
            else throw Error("Invalid task status.");
        }catch(e){
            if(still(captured)&&token===routeToken&&checking===mark){
                mode="unavailable";notice="Recheck the saved task manually. No automatic retry.";render();stopPoll();
            }
        }finally{if(checking===mark)checking=null;}
    }
    window.syncDelegatedTask=meta=>{
        const next=meta?.id===activeThreadId?meta.delegatedTask||null:null;
        if(recoveryReload){
            const guard=recoveryReload;recoveryReload=null;
            if(still(guard.captured)&&guard.token===routeToken){
                if(next?.id===guard.id&&next.state===guard.state&&terminal.has(next.state)){
                    routeToken++;checking=null;stopPoll();task=next;mode="recovery";notice="";render();syncLockState();return;
                }
                mode="unavailable";notice="Saved task history could not be confirmed. Recheck manually.";render();syncLockState();return;
            }
        }
        // Repeated history refresh of the same disabled task is not permission
        // for background polling or clearing a previously confirmed pending lock.
        if(bound&&still(bound)&&task&&mode!=="enabled"){
            if(mode==="unknown"&&!checking&&visible())void poll();
            return;
        }
        const keepEnabled=bound&&still(bound)&&mode==="enabled";
        routeToken++;checking=null;stopPoll();bound=scope();task=next;notice="";
        // Preserve existing enabled polling across same-thread history reloads,
        // but never assume execution is enabled on opening a fresh route.
        if(!task){mode="unknown";render();return;}
        if(keepEnabled){render();schedule();return;}
        mode="unknown";render();if(visible())void poll();
    };
    window.addEventListener("threadchange",()=>{
        routeToken++;checking=null;bound=null;recoveryReload=null;mode="unknown";notice="";stopPoll();closeModal();task=null;render();
    });
    document.addEventListener("visibilitychange",()=>{if(visible()){if(mode==="enabled")schedule();else if(mode==="unknown"&&task&&!checking)void poll();}else stopPoll();});
})();
