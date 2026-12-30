// The compact shell uses the same actions, composer and active thread as desktop.
(() => {
    const phone = matchMedia("(max-width:42rem)");
    const $ = selector => document.querySelector(selector);
    const node = (tag, cls, text) => {
        const el = document.createElement(tag);
        el.className = cls;
        if (text) el.textContent = text;
        return el;
    };
    const shapes = {
        home:'<path d="M3 10 12 3l9 7v9a2 2 0 0 1-2 2h-4v-7H9v7H5a2 2 0 0 1-2-2Z"/>',
        dot:'<use href="#icon-sidebar-tod"/>',
        more:'<use href="#icon-sidebar-more-dots"/>',
        folder:'<path d="M3 5q0-1 2-1h5l2 3h8q1 0 1 2v9q0 2-2 2H5q-2 0-2-2ZM3 10h18"/>',
        photo:'<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="9" cy="9" r="2"/><path d="m4 18 6-5 3 3 4-5 4 4"/>',
        clock:'<circle cx="12" cy="12" r="9"/><path d="M12 6v6l-3 4"/>',
        code:'<rect x="2" y="3" width="20" height="18" rx="5"/><path d="m6 8 4 4-4 4m7 0h5"/>',
        voice:'<path d="M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4"/>',
        menu:'<path d="M4 8h16M4 15h9"/>',
        mail:'<rect x="2" y="5" width="20" height="14" rx="3"/><path d="m3 7 9 6 9-6"/>',
        slides:'<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M12 17v5M8 22h8M12 2v2"/>',
        week:'<rect x="3" y="5" width="18" height="16" rx="3"/><path d="M7 3v4m10-4v4M4 10h16"/>'
    };
    const svg = name => {
        const el = document.createElementNS("http://www.w3.org/2000/svg","svg");
        el.setAttribute("viewBox","0 0 24 24");
        el.setAttribute("class","ui-icon");
        el.setAttribute("aria-hidden","true");
        el.innerHTML = shapes[name] || '<use href="#icon-'+name+'"/>';
        return el;
    };
    function control(label, icon, cb) {
        const el = node("button","phone-action");
        el.type = "button";
        el.setAttribute("aria-label",label);
        el.title = label;
        el.append(svg(icon));
        el.onclick = cb;
        return el;
    }
    // Mobile uses the actual sidebar for every workspace destination.
    // Legacy mobile favorites and compact-tabs preferences deliberately have
    // no rendering path; saved values cannot reintroduce a bottom bar.
    const threadMore=control("Chat actions","settings",event=>{
        event.stopPropagation();
        const meta=threadListData.find(c=>c.id===activeThreadId);
        if(meta)openThreadContextMenu(meta,threadMore);
    });
    threadMore.id="phone-chat-more";
    threadMore.hidden=true;
    threadMore.setAttribute("aria-controls","thread-context-menu");
    threadMore.setAttribute("aria-expanded","false");
    $(".header-actions").append(threadMore);
    const startVoice=control("Start Voice","voice",()=>callOpen.click());
    startVoice.id="phone-voice";
    $(".header-actions").append(startVoice);
    const intro=node("section","phone-intro");
    $(".chat").append(intro);
    const title=node("h1","","Happy "+new Intl.DateTimeFormat(undefined,{weekday:"long"}).format(new Date()));
    const subtitle=node("p","","What’s on your mind today?");
    const tips=node("div","phone-tips");
    intro.append(title,subtitle,tips);
    const toggle=$("#sidebar-toggle");
    const stack=$(".composer-stack");
    let holdingExpandedTap=false, tapFallback;
    const syncInput=()=>{
        // A tap from the editor to another composer control can move focus
        // before Chromium dispatches its click. Freeze only an already expanded
        // layout for that gesture, not ordinary keyboard focus or collapsed taps.
        const expanded=document.activeElement===input || holdingExpandedTap || !!input.value || !!selectedFiles.length ||
            !$("#dictation-bar").hidden || !$("#reply-preview").hidden || !$(".model-select").hidden;
        stack.classList.toggle("phone-expanded",expanded);
        const keyboardOpen=window.visualViewport && window.visualViewport.scale===1 &&
            innerHeight-window.visualViewport.height>120;
        // Recompute composer geometry for keyboard and focus changes.
        const inComposer=document.activeElement===input || holdingExpandedTap || keyboardOpen ||
            !$("#dictation-bar").hidden || !$(".model-select").hidden || !$("#attachment-menu").hidden;
        const changed=document.body.classList.contains("phone-composer-engaged")!==Boolean(inComposer);
        document.body.classList.toggle("phone-composer-engaged",Boolean(inComposer));
        if(changed)requestAnimationFrame(resizeComposer);
        if (phone.matches && activeThreadId==="__draft__" && !input.disabled) input.placeholder="Ask anything";
        document.body.classList.toggle("editing-draft", expanded && activeThreadId==="__draft__");
        startVoice.disabled=!chatReady || input.disabled;
    };
    const releaseTap=()=>{
        clearTimeout(tapFallback);
        if (!holdingExpandedTap) return;
        holdingExpandedTap=false;
        syncInput();
    };
    stack.addEventListener("pointerdown",event=>{
        if (!phone.matches || event.button!==0 || !stack.classList.contains("phone-expanded")) return;
        clearTimeout(tapFallback);
        holdingExpandedTap=true;
    },true);
    // A touch click can follow pointerup/focus in a later browser task. Keep
    // the fallback short for gestures whose click is canceled (e.g. dragging).
    window.addEventListener("pointerup",()=>{
        if (holdingExpandedTap) tapFallback=setTimeout(releaseTap,400);
    },true);
    window.addEventListener("pointercancel",releaseTap,true);
    stack.addEventListener("click",()=>requestAnimationFrame(releaseTap));
    window.visualViewport?.addEventListener("resize",syncInput);
    input.addEventListener("input",syncInput);
    stack.addEventListener("focusin",syncInput);
    stack.addEventListener("focusout",()=>requestAnimationFrame(syncInput));
    new MutationObserver(syncInput).observe(stack,{attributes:true,attributeFilter:["hidden","disabled"],subtree:true});
    window.refreshPhone=()=>{
        document.body.classList.toggle("phone-home",activeThreadId==="__draft__" && workMode!=="work");
        threadMore.hidden=!phone.matches || !threadListData.some(c=>c.id===activeThreadId) || activeThreadId==="dot";
        if (phone.matches) {
            title.textContent="Happy "+new Intl.DateTimeFormat(undefined,{weekday:"long"}).format(new Date())+(window.prefs?.nickname?.trim()?", "+window.prefs.nickname.trim():"");
            tips.replaceChildren();
            for (const item of $("#home-suggestions").querySelectorAll(".home-suggestion-row")) {
                const source=item.querySelector(".suggestion-choice");
                const name=source.textContent;
                const tip=control(name,({envelope:"mail",space:"slides",reminder:"week"})[source.dataset.symbol]||"mail",()=>source.click());
                tip.classList.add("suggestion-choice");
                tip.dataset.symbol=source.dataset.symbol;
                tip.append(node("span","suggestion-label",name));
                const dismiss=control(item.querySelector(".suggestion-dismiss").getAttribute("aria-label"),"close",()=>item.querySelector(".suggestion-dismiss").click());
                dismiss.classList.add("suggestion-dismiss");
                const row=node("div","home-suggestion-row");
                row.append(tip,dismiss);tips.append(row);
            }
            const restore=$("#home-suggestions .suggestion-restore");
            if(restore){const button=node("button","suggestion-restore",restore.textContent);button.type="button";button.onclick=()=>restore.click();tips.append(button);}
            tips.hidden=$("#home-suggestions").hidden;
        }
        syncInput();
    };
    function adapt() {
        toggle.replaceChildren(svg(phone.matches ? "menu":"sidebar"));
        $("#profile-identity").setAttribute("aria-controls",phone.matches ? "mobile-profile" : "call-panel");
        window.syncShell();
    }
    phone.addEventListener("change",adapt);
    window.addEventListener("DOMContentLoaded",adapt);
})();
