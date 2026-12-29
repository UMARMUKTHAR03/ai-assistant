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
    const sameChatProvider=t=>t.chatRevision===(window.personalProvider?.revision||null)&&
        t.chatProvider===(window.personalProvider?.provider||null);
    const imageHeaders=(t,extra={})=>t.chatRevision?{...extra,"X-Oxygen-Provider":t.chatRevision}:extra;
    const eligible=t=>sameAccount(t) && sameChatProvider(t) && Boolean(t.account&&t.context);
    const valid=t=>active===t && t.dialog.open && sameAccount(t) && threadEpoch===t.thread &&
        workspaceViewEpoch===t.view && !document.hidden;
    const liveOperation=(t,op)=>valid(t)&&eligible(t)&&t.op===op&&!op.controller.signal.aborted;
    const statusReasons={"configuration-unavailable":"Image configuration unavailable. No automatic retry or fallback.",
        "storage-unavailable":"Image budget storage unavailable. No automatic retry or fallback.",
        "pending-review":"Image generation unavailable while a previous attempt awaits review. No automatic retry or fallback."};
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
        if(op.rid&&sameAccount(t)&&sameChatProvider(t)&&t.context){
            void workspaceFetch(prefix+"cancel",{method:"POST",headers:imageHeaders(t,{"Content-Type":"application/json"}),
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
            const response=await workspaceFetch(prefix+"status",{method:"POST",headers:imageHeaders(t),signal:op.controller.signal});
            if(!liveOperation(t,op))return;
            if(!response.ok){
                if(response.status===503&&response.headers.get("content-type")?.split(";")[0].trim()==="application/json"){
                    const result=JSON.parse(new TextDecoder().decode(await bytes(response,4096,t,op)));
                    if(Object.hasOwn(statusReasons,result?.reason))throw Error(statusReasons[result.reason]);
                }
                throw Error(failure(response.status));
            }
            if(response.headers.get("content-type")?.split(";")[0].trim()!=="application/json")
                throw Error(failure(503));
            const result=JSON.parse(new TextDecoder().decode(await bytes(response,4096,t,op)));
            if(!liveOperation(t,op))return;
            if(result?.available!==true||result.provider!=="Cloudflare Workers AI"||result.model!=="FLUX.1 schnell"||
                result.promptOnly!==true||result.persistent!==false)throw Error(failure(503));
            t.ready=true;
            t.status.textContent="Available for this sign-in: Cloudflare Workers AI · FLUX.1 schnell. Eligibility and ledger checked; provider quota and model access not verified. Generation requires your explicit click.";
        }catch(error){
            if(liveOperation(t,op)){
                const known=[...Object.values(statusReasons),...[403,409,429,503].map(failure)];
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
                headers:imageHeaders(t,{"Content-Type":"application/json"}),body:JSON.stringify({requestId:rid,prompt,consent:true})});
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
            chatRevision:window.personalProvider?.revision||null,chatProvider:window.personalProvider?.provider||null,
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
        make("p","Independent of your chat provider. If eligible, the reviewed free Cloudflare Workers AI account (FLUX.1 schnell) receives only the image description entered below. Do not include sensitive or personal information. No chat, files or history are sent. Free allowance is limited; stopping may still consume it.",dialog);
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

    // A separate local processor, never an AI image request. Account and view
    // guards mirror the existing ephemeral image pilot, including late results.
    const conversionCap=8*1024*1024;
    const conversionTypes={png:["image/png","converted-image.png"],jpeg:["image/jpeg","converted-image.jpg"],webp:["image/webp","converted-image.webp"]};
    let converter=null;
    const conversionEligible=()=>!workspaceSessionBlocked&&Boolean(workspaceSessionContext&&
        window.account?.sessionContext===workspaceSessionContext&&
        (window.account.hostedOwnerRouterKey===true||window.account.publicLocalImageTools===true||
            (!window.account.referenceCatalog&&window.account.localTextBYOK===true)));
    window.imageConversionEligible=conversionEligible;
    function conversionCurrent(t){return converter===t&&t.dialog.open&&sameAccount(t)&&conversionEligible()&&
        t.thread===threadEpoch&&t.view===workspaceViewEpoch&&!document.hidden;}
    function clearConversion(t){
        t.url&&URL.revokeObjectURL(t.url);t.url=null;t.download.hidden=true;t.filename=null;
    }
    function closeConverter(restore=true){
        const t=converter;if(!t)return;
        converter=null;clearInterval(t.guard);t.operation?.abort();clearConversion(t);t.file.value="";
        if(t.dialog.open)t.dialog.close();t.dialog.remove();
        if(restore&&!workspaceSessionBlocked&&t.focus?.isConnected&&t.focus.getClientRects().length)
            t.focus.focus({preventScroll:true});
    }
    function conversionSync(t){
        const size=field=>/^\d{1,4}$/.test(field.value)&&Number(field.value)>=1&&Number(field.value)<=2048;
        const file=t.file.files[0];
        t.convert.disabled=Boolean(t.operation||!file||!file.size||file.size>conversionCap||!size(t.width)||!size(t.height)||!Object.hasOwn(conversionTypes,t.target.value));
        for(const field of [t.file,t.target,t.width,t.height])field.disabled=Boolean(t.operation);
    }
    async function convert(t){
        if(!conversionCurrent(t)||t.convert.disabled||t.operation)return;
        const file=t.file.files[0],target=t.target.value,[mime,filename]=conversionTypes[target];
        const op=t.operation=new AbortController(),current=()=>conversionCurrent(t)&&t.operation===op&&!op.signal.aborted;
        clearConversion(t);conversionSync(t);t.status.textContent="Converting on the ChatTPG server…";
        try{
            const response=await workspaceFetch("/api/image/convert",{method:"POST",body:file,signal:op.signal,
                headers:{"Content-Type":"application/octet-stream","X-Oxygen-Image-Consent":"1","X-Oxygen-Image-Target":target,
                    "X-Oxygen-Image-Width":String(Number(t.width.value)),"X-Oxygen-Image-Height":String(Number(t.height.value))}});
            if(!current())return;
            if(!response.ok)throw Error(response.status===429?"Conversion is busy or rate limited. Try later.":response.status===403?"Conversion is unavailable for this sign-in.":"Could not convert this image. Check that it is a single valid PNG, JPEG or WebP within the size limits.");
            const length=response.headers.get("content-length"),coding=response.headers.get("content-encoding");
            const identity=coding===null||coding.trim().toLowerCase()==="identity";
            if(!identity&&!/^(gzip|deflate|br|zstd)$/i.test(coding.trim()))throw Error("Unsupported conversion response encoding.");
            if(response.headers.get("content-type")?.split(";")[0].trim()!==mime||
                length!==null&&(!/^\d+$/.test(length)||Number(length)>conversionCap)||!response.body)
                throw Error("Invalid conversion response.");
            const reader=response.body.getReader(),parts=[];let size=0;
            try{
                while(true){const {done,value}=await reader.read();if(!current()){await reader.cancel();return;}if(done)break;
                    size+=value.byteLength;if(size>conversionCap){await reader.cancel();throw Error("Converted image exceeds the download limit.");}parts.push(value);}
            }finally{reader.releaseLock();}
            if(!size||(identity&&length!==null&&Number(length)!==size))throw Error("Incomplete conversion response.");
            const blob=new Blob(parts,{type:mime}),prefix=new Uint8Array(await blob.slice(0,12).arrayBuffer());
            const ascii=(start,end)=>String.fromCharCode(...prefix.slice(start,end));
            if(target==="png"&&!(prefix[0]===137&&ascii(1,4)==="PNG"&&prefix[4]===13&&prefix[5]===10&&prefix[6]===26&&prefix[7]===10)||
                target==="jpeg"&&!(prefix[0]===255&&prefix[1]===216)||
                target==="webp"&&!(ascii(0,4)==="RIFF"&&ascii(8,12)==="WEBP"))throw Error("Invalid converted image data.");
            // Reject even an already completed response from an old login.
            const session=await workspaceFetch("/api/session",{cache:"no-store",signal:op.signal});
            if(!current())return;
            if(!session.ok)throw Error("Sign-in changed; no converted image delivered.");
            if(session.body)void session.body.cancel().catch(()=>{});
            t.url=URL.createObjectURL(blob);t.filename=filename;t.download.hidden=false;
            t.status.textContent="Converted successfully. Download your image below.";
        }catch(error){if(current())t.status.textContent=error.message||"Conversion unavailable. No automatic retry.";}
        finally{if(current()){t.operation=null;conversionSync(t);}}
    }
    function openConverter({focus=document.activeElement}={}){
        if(!conversionEligible())return;
        closeConverter(false);
        const dialog=make("dialog",null,document.body,"shell-dialog shared-image-dialog image-convert-dialog");
        dialog.setAttribute("aria-label","Convert image");
        make("h2","Convert image",dialog);
        make("p","Resize or change a single PNG, JPEG or WebP (up to 8 MiB). The image is sent only to this ChatTPG server when you press Convert; no AI provider, API key or model is used. Output metadata is removed.",dialog);
        const t={dialog,focus,account:window.account,owner:window.account?.storageKey,context:workspaceSessionContext,
            thread:threadEpoch,view:workspaceViewEpoch,operation:null,url:null,filename:null};
        const label=make("label","Choose image",dialog);t.file=make("input",null,label);t.file.type="file";t.file.accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp";
        const format=make("label","Output format",dialog);t.target=make("select",null,format);
        for(const [value,name] of [["png","PNG"],["jpeg","JPEG"],["webp","WebP"]]){const opt=make("option",name,t.target);opt.value=value;}
        const bounds=make("div",null,dialog,"image-convert-bounds");
        for(const [key,name] of [["width","Maximum width (px)"],["height","Maximum height (px)"]]){
            const wrap=make("label",name,bounds);const field=t[key]=make("input",null,wrap);field.type="number";field.min="1";field.max="2048";field.step="1";field.value="2048";
        }
        make("p","Aspect ratio preserved; smaller images are not enlarged. JPEG makes transparent pixels white.",dialog);
        t.status=make("p","Choose an image, format and size.",dialog,"shared-image-status");t.status.setAttribute("role","status");
        const footer=make("div",null,dialog,"shared-image-actions");
        t.convert=button(footer,"Convert",()=>void convert(t),"confirm");
        t.download=button(footer,"Download image",async()=>{
            if(!conversionCurrent(t)||!t.url||!t.filename)return;
            const url=t.url,name=t.filename;
            try{const response=await workspaceFetch("/api/session",{cache:"no-store"});if(!conversionCurrent(t)||!response.ok||url!==t.url)return;
                if(response.body)void response.body.cancel().catch(()=>{});
                const link=make("a");link.href=url;link.download=name;link.click();}
            catch{if(conversionCurrent(t))t.status.textContent="Download unavailable. Sign in again if needed.";}
        });t.download.hidden=true;
        button(footer,"Close",()=>closeConverter());
        for(const field of [t.file,t.target,t.width,t.height])field.addEventListener("change",()=>{
            clearConversion(t);conversionSync(t);
            t.status.textContent=t.file.files[0]?.size>conversionCap?"Choose an image no larger than 8 MiB.":"Choose Convert when ready.";
        });
        for(const field of [t.width,t.height])field.addEventListener("input",()=>{clearConversion(t);conversionSync(t);});
        dialog.addEventListener("cancel",e=>{e.preventDefault();closeConverter();});
        dialog.addEventListener("close",()=>{if(converter===t)closeConverter();},{once:true});
        converter=t;dialog.showModal();conversionSync(t);
        t.guard=setInterval(()=>{if(!conversionCurrent(t))closeConverter(false);},200);
    }
    window.openImageConverter=openConverter;
    window.addEventListener("threadchange",()=>closeConverter(false));
    window.addEventListener("pagehide",()=>closeConverter(false));
    document.addEventListener("visibilitychange",()=>{if(document.hidden)closeConverter(false);});

    window.openSharedImagePicker=open;
    window.addEventListener("threadchange",()=>close(false));
    window.addEventListener("pagehide",()=>close(false));
    document.addEventListener("visibilitychange",()=>{if(document.hidden)close(false);});
})();
