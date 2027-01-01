/* Generated-only, private local image-to-PDF. No arbitrary PDF import,
   saved source access, provider, attachment upload, or automatic chat send. */
(()=>{
"use strict";
const WORKER="/image-device/cc2de4624278/compose-1657078dea40.js",CAP=8*1024*1024,COUNT=4,PIXELS=8*1024*1024,AGG_PIXELS=12*1024*1024,SOURCE_MS=10000,JOB_MS=30000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet();
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const imageType=name=>safeName(name)?(/\.png$/i.test(name)?"png":/\.jpe?g$/i.test(name)?"jpeg":/\.webp$/i.test(name)?"webp":null):null;
const local=f=>f instanceof File&&Boolean(imageType(f.name))&&Number.isSafeInteger(f.size)&&f.size>=12&&f.size<=CAP&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const selection=files=>Array.isArray(files)&&files.length>=1&&files.length<=COUNT&&files.every(local)&&new Set(files).size===files.length&&files.reduce((n,f)=>n+f.size,0)<=CAP;
const attachedSelection=files=>selection(files)&&files.every(f=>f.size<=ATTACHMENT_UPLOAD_BYTES&&localSelections.has(f));
window.noteImagePdfLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.()&&window.imageDeviceAllowed?.())&&
    !workspaceSessionBlocked&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&Boolean(window.crypto?.subtle);
function intent(raw){
    if(typeof raw!=="string"||raw.length>160||/[\r\n]/.test(raw))return null;
    const t=raw.trim().toLowerCase().replace(/^please +/,"").replace(/[.!]$/,"");
    if(/^(?:convert|turn|save|export) (?:this |the )?(?:image|photo|picture) (?:to|into|as) (?:a )?pdf(?: on (?:this|my) device)?$/.test(t)||
       /^இந்த (?:படத்தை|புகைப்படத்தை) pdf ஆக மாற்று$/.test(t))return "one";
    if(/^(?:convert|turn|save|export|combine) (?:these |the |attached )?(?:images|photos|pictures) (?:to|into|as) (?:a |one )?pdf(?: on (?:this|my) device)?$/.test(t)||
       /^(?:create|make) (?:a |one )?pdf from (?:these |the |attached )?(?:images|photos|pictures)$/.test(t)||
       /^இந்த (?:படங்களை|புகைப்படங்களை) (?:ஒரே )?pdf ஆக மாற்று$/.test(t))return "many";
    return null;
}
const maxFor=mode=>mode==="one"?1:COUNT,minFor=mode=>mode==="many"?2:1;
const countOK=(mode,files)=>selection(files)&&files.length>=minFor(mode)&&files.length<=maxFor(mode);
window.imagePdfAllowed=scope;
window.imagePdfSelection=files=>scope()&&attachedSelection(files);
// Do not widen the existing one-image editor's attachment picker while
// its command is already typed. A blank/ordinary draft may select images
// before asking for a PDF, or a known PDF request may select its own count.
window.imagePdfComposerSelection=(files,raw)=>{
    if(!scope()||!attachedSelection(files))return false;
    const mode=intent(raw);
    if(mode)return files.length<=maxFor(mode);
    return !window.imageDeviceDraftRoute?.(raw,files);
};
window.imagePdfDraftRoute=(raw,files)=>{
    const mode=intent(raw);if(!mode||!scope()||!Array.isArray(files))return null;
    if(files.length&&attachedSelection(files)&&countOK(mode,files))return "create";
    if(!files.length||files.length<minFor(mode)&&attachedSelection(files))return "missing";
    return "refuse";
};
window.routeDeviceImagePdf=(raw,files)=>{
    const mode=intent(raw);if(!mode)return false;
    if(!scope()||files.length&&(!attachedSelection(files)||files.length>maxFor(mode))){
        showTurnStatus("Choose 1–4 distinct local PNG, JPEG or WebP images in an ordinary signed-in General chat. No file sent; your draft is retained.",true);return true;
    }
    if(!open(files.length?[...files]:null,mode))showTurnStatus("The private image-to-PDF tool is unavailable. No file sent; your draft is retained.",true);
    return true;
};
const el=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==null)node.textContent=text;parent?.append(node);return node;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const literal=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
const positive=(n,max)=>Number.isSafeInteger(n)&&n>0&&n<=max;
const round=n=>Math.round(n*1000)/1000;
function resultOK(v,snap,hashes){
    if(!v||v.kind!=="composed"||!(v.output instanceof ArrayBuffer)||!positive(v.size,CAP)||v.output.byteLength!==v.size||!validSHA(v.sha256)||
       !positive(v.xref,v.size-1)||v.objects!==2+3*snap.length||!positive(v.pixels,AGG_PIXELS)||!positive(v.encoded,CAP)||!Array.isArray(v.pages)||v.pages.length!==snap.length)return false;
    const b=new Uint8Array(v.output),ascii=(s,n)=>String.fromCharCode(...b.subarray(s,s+n));
    if(ascii(0,9)!=="%PDF-1.4\n"||ascii(v.xref,5)!=="xref\n"||ascii(v.size-6,6)!=="%%EOF\n")return false;
    let pixels=0,encoded=0,end=0;
    for(let i=0;i<v.pages.length;i++){
        const p=v.pages[i],src=snap[i];
        if(!p||p.sourceSize!==src.size||p.sourceType!==src.type||p.sourceSha256!==hashes[i]||!validSHA(p.imageSha256)||
           !positive(p.originalW,4096)||!positive(p.originalH,4096)||p.originalW*p.originalH>PIXELS||!positive(p.orientation,8)||
           !positive(p.w,2048)||!positive(p.h,2048)||![1,3].includes(p.color)||!positive(p.offset,v.xref-1)||!positive(p.length,CAP)||p.length<12||p.offset<end||p.offset+p.length>=v.xref||
           b[p.offset]!==255||b[p.offset+1]!==216||b[p.offset+p.length-2]!==255||b[p.offset+p.length-1]!==217)return false;
        const ow=p.orientation>=5?p.originalH:p.originalW,oh=p.orientation>=5?p.originalW:p.originalH,scale=Math.min(1,2048/ow,2048/oh);
        if(p.w!==Math.max(1,Math.round(ow*scale))||p.h!==Math.max(1,Math.round(oh*scale)))return false;
        const pw=p.w>p.h?841.89:595.28,ph=p.w>p.h?595.28:841.89,r=Math.min((pw-36)/p.w,(ph-36)/p.h),dw=round(p.w*r),dh=round(p.h*r);
        if(p.pageW!==pw||p.pageH!==ph||p.drawW!==dw||p.drawH!==dh||p.x!==round((pw-dw)/2)||p.y!==round((ph-dh)/2))return false;
        pixels+=p.originalW*p.originalH;encoded+=p.length;end=p.offset+p.length;
    }
    return pixels===v.pixels&&encoded===v.encoded;
}
const errors={invalid:"An image is malformed or unsupported.",size:"Choose nonempty PNG, JPEG or WebP files up to 8 MiB combined.",dimensions:"An image exceeds the 4096-side or 8-mebipixel limit.",animated:"Animated or multi-picture images are not supported.",aggregate:"The selected images exceed the aggregate input or decoded pixel limits.",encoder:"This browser could not encode the reviewed JPEG pages.",output:"The generated PDF failed integrity verification.", "pdf-size":"The generated PDF exceeds the 8 MiB output limit. Choose fewer or smaller images.",unavailable:"Local image processing is unavailable in this browser.",settings:"Unsupported image-to-PDF request.",busy:"A local PDF job is already running."};
function open(attached=null,mode="any"){
    if(active||!scope()||!["any","one","many"].includes(mode)||attached&&(!attachedSelection(attached)||attached.length>maxFor(mode)||attached.length!==selectedFiles.length||!attached.every((f,i)=>f===selectedFiles[i])))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog image-pdf-dialog";d.setAttribute("aria-label","Create PDF from images on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,downloadURL=null,revokeTimer=0;
    const urls=new Set();let files=attached?[...attached]:[];
    const heading=el("header",null,d);el("strong","Create PDF from images on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Select 1–4 local PNG, JPEG or WebP images. Each makes one centered A4 page, portrait or landscape to fit the full image. Change the order before creating the PDF; no crop, upload, model, or chat submission.",d);
    el("small","Images are EXIF-orientation corrected, reduced to at most 2,048 pixels per side (no upscale), flattened onto white, and re-encoded as lossy JPEG. Image-only PDF: no OCR, selectable text, original metadata, or PDF import/edit/merge. Up to 8 MiB per image and total inputs/encoded pages/output, 4,096 side and 8 mebipixels per input, 12 mebipixels total decoded.",d);
    const label=el("label","Choose local images",d),picker=el("input",null,label);picker.type="file";picker.accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp";picker.multiple=mode!=="one";picker.setAttribute("aria-label","Choose local images");
    const cards=el("div",null,d);cards.className="image-pdf-sources";
    const status=el("p","Choose images and review their page order.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const nav=el("nav",null,d),start=button("Create PDF",nav,()=>void run());start.className="ws-primary";button("Cancel",nav,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified image-only PDF",result);
    const summary=el("p","",result),preview=el("div",null,result);preview.className="image-pdf-previews";
    const exportNav=el("nav",null,result),download=button("Download PDF",exportNav,()=>void finish());download.className="ws-primary";
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===originalDraftFiles.length&&originalDraftFiles.every((f,i)=>f===selectedFiles[i]);
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function revokeDownload(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=0;}if(downloadURL){URL.revokeObjectURL(downloadURL);downloadURL=null;}}
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("PDF creation stopped."));}}
    function clear(){if(reviewed)wipe(reviewed.data.output);reviewed=null;revokeDownload();for(const u of urls)URL.revokeObjectURL(u);urls.clear();summary.textContent="";preview.replaceChildren();result.hidden=true;download.disabled=true;}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();picker.value="";files=[];
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    }
    d.addEventListener("close",cleanup,{once:true});
    function redraw(){
        cards.replaceChildren();
        for(let i=0;i<files.length;i++){
            const card=el("section",null,cards);el("strong","Page "+(i+1)+": "+literal(files[i].name),card);el("small",files[i].size+" bytes",card);
            const controls=el("div",null,card);
            const up=button("Move up",controls,()=>{if(!busy&&visible()&&i>0){[files[i-1],files[i]]=[files[i],files[i-1]];changed("Page order changed. Create again.");}});up.setAttribute("aria-label","Move page "+(i+1)+" up");up.disabled=busy||i===0;
            const down=button("Move down",controls,()=>{if(!busy&&visible()&&i<files.length-1){[files[i+1],files[i]]=[files[i],files[i+1]];changed("Page order changed. Create again.");}});down.setAttribute("aria-label","Move page "+(i+1)+" down");down.disabled=busy||i===files.length-1;
            const remove=button("Remove",controls,()=>{if(!busy&&visible()){files.splice(i,1);changed("Page removed. Review the selection.");}});remove.setAttribute("aria-label","Remove page "+(i+1));remove.disabled=busy;
        }
    }
    function state(value){busy=value;picker.disabled=value||files.length>=maxFor(mode);start.disabled=value||!countOK(mode,files);download.disabled=value||!reviewed;redraw();}
    function changed(message){revision++;clear();if(visible()){status.textContent=message;if(!busy)state(false);}}
    picker.addEventListener("change",()=>{
        const chosen=[...picker.files];picker.value="";
        if(!visible())return;
        if(busy){changed("Source selection changed. Create again.");return;}
        if(!chosen.length)return;
        const next=[...files,...chosen];
        if(!selection(next)||next.length>maxFor(mode)){changed("Choose distinct supported images within the page and 8 MiB total limits. Existing selection retained; create again.");return;}
        files=next;changed("Review the page order, then Create PDF.");
    });
    function snapshot(){
        if(!countOK(mode,files))throw Error("Choose the supported number of local images.");
        return {revision,items:files.map(f=>({file:f,name:f.name,size:f.size,mtime:f.lastModified,type:imageType(f.name)}))};
    }
    function same(snap){return visible()&&revision===snap.revision&&files.length===snap.items.length&&snap.items.every((v,i)=>{const f=files[i];return f===v.file&&f?.name===v.name&&f.size===v.size&&f.lastModified===v.mtime&&imageType(f.name)===v.type;});}
    function requireSame(snap){if(!same(snap))throw Error("Source selection or workspace changed. Create again.");}
    async function confirmSession(snap){
        requireSame(snap);const abort=new AbortController(),stop=()=>abort.abort(),signal=controller.signal;
        signal.addEventListener("abort",stop,{once:true});if(signal.aborted)stop();const timer=setTimeout(stop,SOURCE_MS);
        try{const response=await workspaceFetch("/api/session",{method:"GET",cache:"no-store",mode:"same-origin",credentials:"same-origin",redirect:"error",signal:abort.signal});
            if(!response.ok||(await response.json())?.ok!==true)throw Error("The current workspace could not be confirmed.");requireSame(snap);
        }finally{clearTimeout(timer);signal.removeEventListener("abort",stop);}
    }
    function readHash(file,keep=false){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal,reader=new FileReader();let done=false,held=null,timer=0;
            const finish=(error,sha256)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);const bytes=!error&&keep?held:null;if(!bytes)wipe(held);held=null;error?reject(error):resolve({sha256,bytes});};
            const stop=()=>{finish(Error("Selected image read or digest stopped/timed out. Retry the selection."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected image."));}};
            reader.onerror=()=>finish(Error("Could not read the selected image."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function hash(bytes){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error("PDF verification stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the PDF.")));}catch{finish(Error("Could not verify the PDF."));}
        });
    }
    async function verifySources(snap,hashes){
        for(let i=0;i<snap.items.length;i++){requireSame(snap);const {sha256}=await readHash(snap.items[i].file);requireSame(snap);if(sha256!==hashes[i])throw Error("A selected image changed. Create again.");}
    }
    async function verifyOutput(data,snap){
        requireSame(snap);const value=await hash(data.output);requireSame(snap);if(value!==data.sha256)throw Error("Generated PDF integrity mismatch.");
        for(const p of data.pages){requireSame(snap);const image=await hash(new Uint8Array(data.output,p.offset,p.length));requireSame(snap);if(image!==p.imageSha256)throw Error("A generated page image changed.");}
    }
    function job(types,buffers){
        return new Promise((resolve,reject)=>{
            worker=new Worker(WORKER);let done=false;
            const timer=setTimeout(()=>finish(Error("PDF creation exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local image-to-PDF worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind==="composed")finish(null,v);else{wipe(v?.output);finish(Error(Object.prototype.hasOwnProperty.call(errors,v?.code)?errors[v.code]:"Image-to-PDF creation failed."));}};
            try{worker.postMessage({id:1,action:"compose",types,buffers},buffers);}catch(error){finish(error);}
        });
    }
    function showImage(img,url,p){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=error=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);img.removeEventListener("load",load);img.removeEventListener("error",bad);error?reject(error):resolve();};
            const stop=()=>finish(Error("Embedded image preview stopped/timed out."));
            const bad=()=>finish(Error("Could not display a verified embedded image."));
            const load=()=>img.naturalWidth===p.w&&img.naturalHeight===p.h?finish(null):bad();
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            img.addEventListener("load",load,{once:true});img.addEventListener("error",bad,{once:true});img.src=url;
            if(img.complete&&img.naturalWidth)load();
        });
    }
    async function present(data,snap,hashes){
        summary.textContent=data.pages.length+" A4 pages · "+data.size+" bytes · SHA-256 "+data.sha256+". Review actual embedded JPEG images and their page positions (not a PDF viewer).";
        for(let i=0;i<data.pages.length;i++){
            const p=data.pages[i],source=snap.items[i],card=el("section",null,preview);el("strong","Page "+(i+1)+": "+literal(source.name),card);
            el("small","Source "+source.size+" bytes · SHA-256 "+p.sourceSha256+" · "+p.originalW+" × "+p.originalH+" → "+p.w+" × "+p.h+" pixels · orientation "+p.orientation+" · "+(p.pageW>p.pageH?"A4 landscape":"A4 portrait"),card);
            const page=el("div",null,card);page.className="image-pdf-page";page.style.aspectRatio=p.pageW+" / "+p.pageH;
            const img=el("img",null,page);img.alt="Embedded JPEG preview, page "+(i+1);img.style.width=(100*p.drawW/p.pageW)+"%";img.style.height=(100*p.drawH/p.pageH)+"%";
            const url=URL.createObjectURL(new Blob([new Uint8Array(data.output,p.offset,p.length)],{type:"image/jpeg"}));urls.add(url);await showImage(img,url,p);requireSame(snap);
        }
        // Native image load is an asynchronous boundary. A different cookie
        // can replace the session without a storage event while previews are
        // being decoded. Keep the section hidden and the result unreviewed
        // until a final authenticated check immediately before publication.
        await confirmSession(snap);requireSame(snap);
        reviewed={data,snap,hashes};result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading selected local images…";
        let buffers=[],data=null;
        try{
            const snap=snapshot(),hashes=[];await confirmSession(snap);requireSame(snap);
            for(const item of snap.items){const v=await readHash(item.file,true);buffers.push(v.bytes);hashes.push(v.sha256);requireSame(snap);}
            for(let i=0;i<snap.items.length;i++)for(let j=0;j<i;j++){
                const a=snap.items[i],b=snap.items[j];if(a.file===b.file||a.name===b.name&&a.size===b.size&&a.mtime===b.mtime&&hashes[i]===hashes[j])throw Error("These selections identify the same image. Choose distinct files.");
            }
            status.textContent="Creating and verifying bounded JPEG pages on this device…";
            data=await job(snap.items.map(v=>v.type),buffers);requireSame(snap);
            if(!resultOK(data,snap.items,hashes))throw Error("Invalid verified PDF result.");
            await verifyOutput(data,snap);await verifySources(snap,hashes);await confirmSession(snap);requireSame(snap);
            await present(data,snap,hashes);requireSame(snap);data=null;status.textContent="Review the page order and embedded images. No file uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No PDF downloaded; your draft is retained.";}}
        finally{for(const bytes of buffers)wipe(bytes);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking the source images and current workspace…";
        try{
            requireSame(r.snap);await verifySources(r.snap,r.hashes);await verifyOutput(r.data,r.snap);await confirmSession(r.snap);requireSame(r.snap);
            if(reviewed!==r||!visible())return;
            revokeDownload();downloadURL=URL.createObjectURL(new Blob([r.data.output],{type:"application/pdf"}));
            const a=el("a",null,d);a.href=downloadURL;a.download="images.pdf";a.click();a.remove();revokeTimer=setTimeout(revokeDownload,1000);
            status.textContent="Reviewed PDF downloaded. Original images and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No PDF downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker.disabled?start:picker).focus();return true;
}
window.openImagePdfDevice=open;
})();
