// Optional signed-in shared image pilot. No chat/attachment context, storage,
// automatic inference, paid fallback, or credentials ever enter this client.
(() => {
    "use strict";
    const prefix="/api/shared-free-image/", maximum=3*1024*1024, maxSide=1024;
    let active=null;
    const make=(tag,text,parent,classname)=>{
        const element=document.createElement(tag);
        if(text!=null)element.textContent=text;
        if(classname)element.className=classname;
        parent?.append(element);
        return element;
    };
    function button(parent,label,callback,cls){
        const node=make("button",label,parent,cls);
        node.type="button";node.addEventListener("click",callback);
        return node;
    }
    const sameAccount=t=>t.account===window.account && t.owner===window.account?.storageKey &&
        t.context===workspaceSessionContext && t.context===window.account?.sessionContext && !workspaceSessionBlocked;
    const eligible=t=>sameAccount(t) && Boolean(t.account&&t.context) && !window.personalProvider;
    const valid=t=>active===t && t.dialog.open && sameAccount(t) && threadEpoch===t.thread &&
        workspaceViewEpoch===t.view && !document.hidden;
    const liveOperation=(t,op)=>valid(t)&&eligible(t)&&t.op===op&&!op.controller.signal.aborted;
    const identifier=()=>Array.from(crypto.getRandomValues(new Uint8Array(16)),n=>n.toString(16).padStart(2,"0")).join("");
    const validPrompt=p=>p.trim().length>0&&p.length<=1000&&!/[\u0000-\u0008\u000b\u000c\u000e-\u001f\uD800-\uDFFF]/u.test(p);
    function clearPreview(t){
        t.preview.hidden=true;t.download.hidden=true;
        t.preview.removeAttribute("src");
        if(t.url)URL.revokeObjectURL(t.url);
        t.url=null;
    }
    function cancelOp(t){
        const op=t.op;t.op=null;
        if(!op)return;
        op.controller.abort();
        // The captured context must still match the current document/session.
        // A replacement-session cookie cannot authorize cancel of an old turn.
        // The backend independently checks session validity and disconnected
        // clients; closing the old request is binding locally regardless.
        if(op.rid&&sameAccount(t)&&t.context){
            void workspaceFetch(prefix+"cancel",{method:"POST",headers:{"Content-Type":"application/json"},
                body:JSON.stringify({requestId:op.rid}),keepalive:true}).catch(()=>{});
        }
    }
    function sync(t){
        t.consent.disabled=t.retired||Boolean(t.op)||!eligible(t);
        t.prompt.disabled=t.retired||Boolean(t.op)||!eligible(t);
        t.check.disabled=t.retired||Boolean(t.op)||!eligible(t)||!t.consent.checked||t.ready;
        t.generate.disabled=t.retired||Boolean(t.op)||!eligible(t)||!t.consent.checked||!t.ready||!validPrompt(t.prompt.value);
        t.stop.hidden=!t.op;
        t.local.disabled=t.poster.disabled=Boolean(t.op);
    }
    function retire(t,status){
        cancelOp(t);clearPreview(t);
        t.ready=false;t.retired=true;t.consent.checked=false;t.prompt.value="";
        t.status.textContent=status;sync(t);
    }
    function close(restore=true){
        const t=active;
        if(!t)return;
        active=null;
        clearInterval(t.guard);cancelOp(t);clearPreview(t);
        t.prompt.value="";t.consent.checked=false;t.ready=false;
        if(t.dialog.open)t.dialog.close();
        t.dialog.remove();
        if(restore&&t.focus?.isConnected&&t.focus.getClientRects().length&&!workspaceSessionBlocked)
            t.focus.focus({preventScroll:true});
    }
    const failure=code=>code===429?"Shared free image limit reached. No automatic retry.":
        code===403||code===404?"Shared free images are unavailable for this sign-in or host.":
        code===409?"Image request stopped or already reserved. No automatic retry.":
        "Shared free images unavailable. No automatic retry or fallback.";
    async function bytes(response,cap,t,op){
        const length=response.headers.get("content-length");
        const coding=response.headers.get("content-encoding");
        const identity=coding===null||coding.trim().toLowerCase()==="identity";
        // Fetch transparently decodes HTTP content codings. The wire length
        // cannot be compared to the decoded stream, which has its own hard
        // byte cap below. Unknown/stacked encodings remain unsupported.
        if(!identity&&!/^(gzip|deflate|br|zstd)$/i.test(coding.trim()))throw Error("Unsupported image tool response encoding.");
        if(length!==null&&(!/^\d+$/.test(length)||Number(length)>cap))throw Error("Response exceeds the image tool limit.");
        if(!response.body)throw Error("Image tool response unavailable.");
        const reader=response.body.getReader(),parts=[];
        let size=0;
        try{
            while(true){
                const {done,value}=await reader.read();
                if(!liveOperation(t,op)){await reader.cancel();throw Error("Stopped");}
                if(done)break;
                size+=value.byteLength;
                if(size>cap){await reader.cancel();throw Error("Response exceeds the image tool limit.");}
                parts.push(value);
            }
        }finally{reader.releaseLock();}
        if(!size||(identity&&length!==null&&Number(length)!==size))throw Error("Incomplete image tool response.");
        const data=new Uint8Array(size);
        let pos=0;for(const part of parts){data.set(part,pos);pos+=part.byteLength;}
        return data;
    }
    async function check(t){
        if(!valid(t)||!eligible(t)||!t.consent.checked||t.op||t.retired)return;
        const op=t.op={controller:new AbortController()};
        t.status.textContent="Checking this sign-in’s eligibility…";sync(t);
        try{
            // No prompt or other payload is sent in the availability check.
            const response=await workspaceFetch(prefix+"status",{method:"POST",signal:op.controller.signal});
            if(!liveOperation(t,op))return;
            if(!response.ok)throw Error(failure(response.status));
            if(response.headers.get("content-type")?.split(";")[0].trim()!=="application/json")
                throw Error(failure(503));
            const result=JSON.parse(new TextDecoder().decode(await bytes(response,4096,t,op)));
            if(!liveOperation(t,op))return;
            if(result?.available!==true||result.provider!=="Cloudflare Workers AI"||result.model!=="FLUX.1 schnell"||
                result.promptOnly!==true||result.persistent!==false)throw Error(failure(503));
            t.ready=true;
            t.status.textContent="Available for this sign-in: Cloudflare Workers AI · FLUX.1 schnell. Generation still requires your explicit click.";
        }catch(error){
            if(liveOperation(t,op)){
                const known=[403,409,429,503].map(failure);
                retire(t,known.includes(error.message)?error.message:failure(503));
            }
        }
        finally{if(liveOperation(t,op)){t.op=null;sync(t);}}
    }
    function pngDimensions(data){
        if(data.length<45||![137,80,78,71,13,10,26,10].every((v,i)=>v===data[i]))throw Error("Invalid image.");
        const view=new DataView(data.buffer,data.byteOffset,data.byteLength);
        if(view.getUint32(8)!==13||view.getUint32(12)!==0x49484452)throw Error("Invalid image.");
        const width=view.getUint32(16),height=view.getUint32(20);
        if(!width||!height||width>maxSide||height>maxSide||data[24]!==8||data[25]!==2||
            data[26]!==0||data[27]!==0||data[28]!==0)throw Error("Invalid image.");
        // The server returns an RGB raster, not the provider's arbitrary file.
        // Only canonical structural PNG chunks accepted; no animated images,
        // ancillary metadata, trailing payload, SVG, HTML or external source.
        let pos=8,header=false,images=false,end=false;
        while(pos+12<=data.length){
            const n=view.getUint32(pos),type=view.getUint32(pos+4);
            if(n>data.length-pos-12)throw Error("Invalid image.");
            if(type===0x49484452){if(header||pos!==8||n!==13)throw Error("Invalid image.");header=true;}
            else if(type===0x49444154){if(!header||end||!n)throw Error("Invalid image.");images=true;}
            else if(type===0x49454e44){if(!images||n||pos+12!==data.length)throw Error("Invalid image.");end=true;}
            else throw Error("Invalid image.");
            pos+=n+12;
        }
        if(!end||pos!==data.length)throw Error("Invalid image.");
        return [width,height];
    }
    async function generate(t){
        const prompt=t.prompt.value.trim();
        if(!valid(t)||!eligible(t)||t.op||t.retired||!t.ready||!t.consent.checked||!validPrompt(prompt))return;
        const rid=identifier(),op=t.op={controller:new AbortController(),rid};
        t.ready=false;clearPreview(t);t.status.textContent="Generating one image…";sync(t);
        try{
            const response=await workspaceFetch(prefix+"generate",{method:"POST",signal:op.controller.signal,
                headers:{"Content-Type":"application/json"},body:JSON.stringify({requestId:rid,prompt,consent:true})});
            if(!liveOperation(t,op))return;
            if(!response.ok)throw Error(failure(response.status));
            if(response.headers.get("content-type")?.trim().toLowerCase()!=="image/png")throw Error("Invalid image.");
            const data=await bytes(response,maximum,t,op);
            if(!liveOperation(t,op))return;
            const [width,height]=pngDimensions(data);
            const blob=new Blob([data],{type:"image/png"});
            const bitmap=await createImageBitmap(blob);
            try{if(bitmap.width!==width||bitmap.height!==height)throw Error("Invalid image.");}
            finally{bitmap.close();}
            if(!liveOperation(t,op))return;
            // A delayed response may arrive after another tab replaces its
            // cookie but before the session-change notification is received.
            // Recheck the ordinary signed-in context before making pixels
            // visible. This endpoint does not process the image or prompt.
            const session=await workspaceFetch("/api/status",{signal:op.controller.signal});
            if(!liveOperation(t,op))return;
            if(!session.ok)throw Error(failure(403));
            if(session.body)void session.body.cancel().catch(()=>{});
            t.url=URL.createObjectURL(blob);
            t.preview.src=t.url;t.preview.hidden=false;t.download.hidden=false;
            t.retired=true;t.consent.checked=false;t.prompt.value="";
            t.status.textContent="One image generated. This preview is temporary; Download saves it to your device. It is not saved to chat or Space.";
        }catch(error){
            if(liveOperation(t,op)){
                const known=[403,409,429,503].map(failure);
                retire(t,known.includes(error.message)?error.message:"No verified image received. No automatic retry or fallback.");
            }
        }finally{if(liveOperation(t,op)){t.op=null;sync(t);}}
    }
    function open({focus=document.activeElement,fromSpace=false}={}){
        if(workspaceSessionBlocked)return;
        close(false);
        const dialog=make("dialog",null,document.body,"shell-dialog shared-image-dialog");
        dialog.setAttribute("aria-label","Create image");
        make("h2","Create image",dialog);
        make("p","Existing chat image tools",dialog,"shared-image-heading");
        make("p","Prepare a normal chat request for the optional local AI model or a text poster. The configured local image model takes priority; otherwise text posters are offline layouts, not AI scenes.",dialog);
        const localActions=make("div",null,dialog,"shared-image-actions");
        const t={dialog,focus,fromSpace,account:window.account,owner:window.account?.storageKey,
            context:workspaceSessionContext,thread:threadEpoch,view:workspaceViewEpoch,ready:false,retired:false,op:null,url:null};
        const local=kind=>{
            if(!valid(t)||t.op)return;
            close(false);
            if(fromSpace)closeSpaceView();
            window.prepareImageDraft(kind);
        };
        t.local=button(localActions,"Local image request",()=>local("image"));
        t.poster=button(localActions,"Text-poster request",()=>local("poster"));
        make("hr",null,dialog);
        make("p","Shared free AI image (optional pilot)",dialog,"shared-image-heading");
        make("p","If eligible, Cloudflare Workers AI (FLUX.1 schnell) receives only the image description entered below. Do not include sensitive or personal information. No chat, files or history are sent. Free allowance is limited; stopping may still consume it.",dialog);
        const label=make("label","Image description",dialog);
        t.prompt=make("textarea",null,label);t.prompt.placeholder="Describe the image";t.prompt.maxLength=1000;
        const consentLabel=make("label",null,dialog,"shared-image-consent");
        t.consent=make("input",null,consentLabel);t.consent.type="checkbox";
        make("span","I consent to send only this image description to Cloudflare after I choose Generate.",consentLabel);
        t.status=make("p","Not checked. No request has been sent.",dialog,"shared-image-status");
        t.status.setAttribute("role","status");
        const actions=make("div",null,dialog,"shared-image-actions");
        t.check=button(actions,"Check availability",()=>void check(t));
        t.generate=button(actions,"Generate",()=>void generate(t),"confirm");
        t.stop=button(actions,"Stop",()=>retire(t,"Stopped. Late results are discarded; provider allowance may still have been used."));
        t.preview=make("img",null,dialog,"shared-image-preview");t.preview.alt="Generated image preview";
        t.download=button(dialog,"Download image",async()=>{
            if(!valid(t)||!eligible(t)||!t.url||t.preview.hidden||t.download.disabled)return;
            const url=t.url;
            t.download.disabled=true;
            try{
                const session=await workspaceFetch("/api/status");
                if(!valid(t)||!eligible(t)||t.url!==url)return;
                if(!session.ok){retire(t,failure(403));return;}
                if(session.body)void session.body.cancel().catch(()=>{});
                const link=make("a");link.href=url;link.download="chattpg-image.png";link.click();
            }catch(error){
                if(valid(t))retire(t,"Download unavailable. The preview was cleared.");
            }finally{if(valid(t))t.download.disabled=false;}
        });
        const footer=make("footer",null,dialog);
        button(footer,"Close",()=>close());
        t.prompt.addEventListener("input",()=>sync(t));
        t.consent.addEventListener("change",()=>{if(!t.consent.checked)t.ready=false;sync(t);});
        dialog.addEventListener("cancel",event=>{event.preventDefault();close();});
        dialog.addEventListener("close",()=>{if(active===t)close();},{once:true});
        dialog.addEventListener("click",event=>{
            const r=dialog.getBoundingClientRect();
            if(event.target===dialog&&(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom))close();
        });
        active=t;clearPreview(t);dialog.showModal();
        if(!eligible(t))t.status.textContent="Shared free images are unavailable for this sign-in. Existing chat tools remain separate.";
        sync(t);
        const openedEligible=eligible(t);
        t.guard=setInterval(()=>{if(!valid(t)||(openedEligible&&!eligible(t)))close(false);else if(!eligible(t))sync(t);},200);
        t.prompt.disabled?t.local.focus():t.prompt.focus();
    }
    window.openSharedImagePicker=open;
    window.addEventListener("threadchange",()=>close(false));
    window.addEventListener("pagehide",()=>close(false));
    document.addEventListener("visibilitychange",()=>{if(document.hidden)close(false);});
})();
