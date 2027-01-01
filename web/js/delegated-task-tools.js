// Deliberately one closed local algebra task; never infer generic work or
// forward a claimed task to a model, attachment handler, or voice feature.
(() => {
    "use strict";
    const prefix=/^(?:Create a separate task:|தனி பணி உருவாக்கு:)\s*/iu;
    let dialog=null, card=null, task=null, timer=null, routeToken=0, busy=false;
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
        if(pending()&&visible())timer=setTimeout(poll,1500);
    }
    function render(){
        const panel=ensureCard();
        panel.replaceChildren();panel.hidden=!task;
        if(!task)return;
        const status=el("p",task.state==="queued"?"Queued · runs when the service is awake":
                           task.state==="running"?"Running one algebra task":
                           task.state==="paused"?"Task paused":
                           task.state==="completed"?"Task completed":
                           task.state==="failed"?"Task failed; no unverified answer was added":
                           "Task cancelled");
        status.setAttribute("role","status");
        if(task.globalPaused&&states.has(task.state))status.textContent+=" · Assistant globally paused";
        panel.append(status);
        const actions=el("div");
        if(states.has(task.state)){
            const action=task.state==="paused"?"resume":"pause";
            actions.append(button(action==="resume"?"Resume task":"Pause task",()=>void control(action)));
            actions.append(button("Cancel task",()=>void control("cancel")));
        }
        actions.append(button("Reset task records…",resetReview));
        panel.append(actions);
    }
    async function control(action){
        if(!task||busy)return;
        const captured=scope(),id=task.id;
        busy=true;
        try{
            await post({action,taskId:id,generation:captured.generation});
            if(still(captured))await poll();
        }catch(e){if(still(captured))showTurnStatus(e.message||"Task state unavailable.",true);}
        finally{busy=false;}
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
    async function poll(){
        stopPoll();if(!task||!visible())return;
        const captured=scope(),token=routeToken,last=task.state;
        try{
            const status=await request("/api/delegated-tasks?thread="+encodeURIComponent(captured.thread),{cache:"no-store"});
            if(!still(captured)||token!==routeToken)return;
            if(!status.enabled){const panel=ensureCard();panel.replaceChildren(el("p","Task execution unavailable on this host."));return;}
            const next=status.task||null;
            if(JSON.stringify(task)!==JSON.stringify(next)){task=next;render();syncLockState();}
            if(!task||states.has(last)&&!states.has(task.state)){
                await loadThreadHistory(captured.epoch,workspaceViewEpoch,{preserveView:true,boot:true});
            }else schedule();
        }catch(e){
            if(still(captured)&&token===routeToken){
                const panel=ensureCard();
                const p=panel.querySelector("[role=status]");
                if(p)p.textContent="Task status unavailable. Reopen this chat to check.";
                stopPoll(); // don't keep sending a failing request automatically
            }
        }
    }
    window.syncDelegatedTask=meta=>{
        routeToken++;stopPoll();
        task=meta?.id===activeThreadId?meta.delegatedTask||null:null;
        render();schedule();
    };
    window.addEventListener("threadchange",()=>{
        routeToken++;stopPoll();closeModal();task=null;render();
    });
    document.addEventListener("visibilitychange",()=>{if(visible())schedule();else stopPoll();});
})();
