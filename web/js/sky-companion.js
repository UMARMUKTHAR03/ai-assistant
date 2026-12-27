// No requests, installation, pairing or desktop capture on page load.
(() => {
    "use strict";
    const id="bakciggekpepahnceggcmgfklgjjjagc";
    const origin="https://bot-assistant-umarmukthar03.onrender.com";
    let session=null;
    function stop() {
        const old=session; session=null;
        if (!old) return;
        try { old.port?.postMessage({stop:true}); } catch {}
        try { old.port?.disconnect(); } catch {}
        if (old.dialog.open) old.dialog.close();
    }
    function open() {
        stop();
        const d=prefDialog("Windows document companion");
        const status=prefNode("p","Optional local pilot, not whole-computer control. Requires the reviewed Chrome extension and Windows helper. Screen sharing alone cannot control apps.");
        status.setAttribute("role","status");
        const instructions=prefNode("p","Open a non-sensitive Notepad document. Click the companion extension in the Chrome toolbar on this ChatTPG tab, then Connect. Select and approve the document in the Windows helper.");
        const form=prefNode("form");
        const kind=prefNode("select");kind.setAttribute("aria-label","Document action");
        for(const [v,label] of [["find","Find a visible label"],["click","Click a label in Notepad text"],["insert","Insert a short line in Notepad"],["up","Scroll up one line"],["down","Scroll down one line"]]) {
            const option=prefNode("option",label);option.value=v;kind.append(option);
        }
        const value=prefNode("input");value.maxLength=120;value.autocomplete="off";value.setAttribute("aria-label","Visible label or text to insert");
        kind.onchange=()=>{value.hidden=["up","down"].includes(kind.value);};
        const send=prefButton("Request local review",()=>{}); send.type="submit";
        const connect=prefButton("Connect Windows companion",()=>{
            if (location.origin!==origin || !window.chrome?.runtime?.connect) {
                status.textContent="Companion unavailable. Use the approved Chrome pilot build on the official ChatTPG site. No desktop control is active.";return;
            }
            connect.disabled=true;
            try {
                const port=window.chrome.runtime.connect(id,{name:"skydive-v1"});
                s.port=port;
                status.textContent="Waiting for local permission. No document access yet.";
                port.onMessage.addListener(m=>{
                    if(session!==s || port!==s.port) return;
                    if(!s.key && typeof m?.paired==="string" && /^[\w-]{43}$/.test(m.paired) &&
                       ["Notepad","WordPad (read only)"].includes(m.product)){
                        s.key=m.paired;
                        form.hidden=false;send.disabled=false;
                        for(const opt of kind.options) if(["insert","click"].includes(opt.value)) opt.disabled=m.product!=="Notepad";
                        status.textContent="Connected to "+m.product+". The helper asks before every action.";
                    } else if(s.busy && m?.seq===s.seq && typeof m.ok==="boolean" && typeof m.status==="string"){
                        s.busy=false;send.disabled=false;value.value="";status.textContent=m.status.slice(0,160);
                    }
                });
                port.onDisconnect.addListener(()=>{
                    void window.chrome.runtime.lastError;
                    if(session!==s || port!==s.port) return;
                    s.key="";s.port=null;s.busy=false;s.seq=0;form.hidden=true;value.value="";
                    connect.disabled=false;
                    status.textContent="Disconnected. If the pilot is installed, click its toolbar icon and try again. No desktop control is active.";
                });
            } catch { connect.disabled=false; status.textContent="No companion connection. No action taken."; }
        });
        const s=session={dialog:d,port:null,key:"",seq:0,busy:false};
        form.hidden=true;form.append(kind,value,send);
        form.onsubmit=e=>{
            e.preventDefault();
            if(session!==s || !s.key || !s.port || s.busy) return;
            const scroll=["up","down"].includes(kind.value), text=scroll?kind.value:value.value;
            if(!text.trim()) {status.textContent="Enter a visible label or one short line.";return;}
            s.busy=true;send.disabled=true;
            try {s.port.postMessage({key:s.key,seq:++s.seq,kind:scroll?"scroll":kind.value,value:text});}
            catch {stop();return;}
            status.textContent="Awaiting your local review. Nothing executes automatically.";
        };
        d.append(status,instructions,connect,form,prefButton("Stop & disconnect",stop));
        d.addEventListener("close",()=>{if(session===s) stop();},{once:true});
    }
    window.addEventListener("pagehide",stop);
    window.chatTPGDocumentCompanion=Object.freeze({open,stop});
})();
