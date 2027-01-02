/* Private outline TXT/MD -> generated-only editable PPTX review.
   Local source stays on device; no model, upload, Markdown rendering or automatic send. */
(()=>{
"use strict";
const URL_PATH="/pptx-device/2.0.1-86f69f710ab6-0e27a928cb68/outline-pptx-dee77612eef1.js",CAP=32768,OUTPUT=524288,SOURCE_MS=10000,JOB_MS=20000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet();
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const format=name=>safeName(name)?(/\.txt$/i.test(name)?"txt":/\.md$/i.test(name)?"md":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=CAP&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=(requested,files)=>Array.isArray(files)&&files.length===1&&local(files[0])&&files[0].size<=ATTACHMENT_UPLOAD_BYTES&&localSelections.has(files[0])&&(requested==="any"||format(files[0].name)===requested);
window.noteOutlinePptxLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof TextDecoder==="function"&&typeof TextEncoder==="function"&&typeof WritableStream==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;
function intent(raw){
    if(typeof raw!=="string")return null;const t=raw.trim();
    // Broad whitespace recognition is for refusal only. Ordinary generated
    // deck requests or questions are not claimed by this local file slice.
    const candidate=/^(?:please\s+)?convert\s+this\s+outline\s+to\s+(?:powerpoint|pptx)(?:\b|$)/i.test(t)||
        /^இந்த\s+குறிப்புக்\s+கோப்பை\s+(?:powerpoint|pptx)(?:\b|$)/i.test(t);
    if(!candidate)return null;
    if(t.length>160||/[\r\n]/.test(t))return {invalid:true};
    return /^(?:please +)?convert this outline to powerpoint[.!]?$/i.test(t)||/^இந்த குறிப்புக் கோப்பை powerpoint ஆக மாற்று[.!]?$/i.test(t)?{type:"any"}:{invalid:true};
}
window.outlinePptxAllowed=scope;
window.outlinePptxDraftRoute=(raw,files)=>{const c=intent(raw);if(!c||!scope()||!Array.isArray(files))return null;return c.invalid?"refuse":attached(c.type,files)?"convert":!files.length?"missing":"refuse";};
window.routeDeviceOutlinePptx=(raw,files)=>{
    const c=intent(raw);if(!c)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(c.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(c.type,files)){showTurnStatus('Use Convert this outline to PowerPoint with one local TXT or Markdown up to 32 KiB in an ordinary signed-in General chat. No file or chat sent; your draft is retained.',true);return true;}
    if(!open(files[0]||null,c.type))showTurnStatus("Private outline conversion unavailable. No file or chat sent; your draft is retained.",true);return true;
};
const el=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==null)node.textContent=text;parent?.append(node);return node;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const literal=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
function validLine(v,max){
    if(typeof v!=="string"||v.length>max)return false;
    for(const ch of v){
        const n=ch.codePointAt(0);
        if(n<32||n>=127&&n<=159||n>=0xd800&&n<=0xdfff||n>=0xfdd0&&n<=0xfdef||(n&0xffff)>=0xfffe||n===0x2028||n===0x2029||/\p{Cf}/u.test(ch)&&n!==0x200c&&n!==0x200d)return false;
    }
    return true;
}
function resultOK(v,snap,sha256){
    if(!v||v.kind!=="converted"||v.verified!==true||v.sourceType!==snap.type||v.sourceSize!==snap.size||v.sourceSha256!==sha256||!validSHA(v.outputSha256)||
       typeof v.bom!=="boolean"||!["none","LF","CRLF"].includes(v.lineEnding)||typeof v.finalNewline!=="boolean"||
       !Array.isArray(v.slides)||v.slides.length<1||v.slides.length>12||
       !(v.output instanceof ArrayBuffer)||v.output.byteLength<22||v.output.byteLength>OUTPUT||v.output.byteLength!==v.outputSize)return false;
    let paragraphs=0,shapes=0;const lines=[];
    for(const slide of v.slides){
        if(!validLine(slide?.title,60)||!/[^\s\p{Cf}]/u.test(slide.title)||!Array.isArray(slide.body)||slide.body.length>6||
           slide.body.some(line=>!validLine(line,72)||line.startsWith("# ")||/^#(?:$|[^# ])/u.test(line)))return false;
        shapes+=slide.body.length?2:1;paragraphs+=1+slide.body.length;lines.push("# "+slide.title,...slide.body);
    }
    if(v.paragraphs!==paragraphs||v.shapes!==shapes||(v.lineEnding==="none")!==(lines.length===1)||v.finalNewline!==(lines.length>1&&lines.at(-1)===""))return false;
    const b=new DataView(v.output),entries=9+2*v.slides.length;
    return b.getUint32(0,true)===0x04034b50&&b.getUint32(v.outputSize-22,true)===0x06054b50&&b.getUint16(v.outputSize-12,true)===entries;
}
function sourceBytes(data){
    const newline=data.lineEnding==="CRLF"?"\r\n":"\n",text=data.slides.flatMap(s=>["# "+s.title,...s.body]).join(newline);
    return new TextEncoder().encode((data.bom?"\uFEFF":"")+text).buffer;
}
function open(fixed=null,requested="any"){
    if(active||!scope()||!["any","txt","md"].includes(requested)||fixed&&(!attached(requested,[fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog outline-pptx-dialog";d.setAttribute("aria-label","Create PowerPoint from outline on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;
    const heading=el("header",null,d);el("strong","Create PowerPoint from outline on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Create an editable 16:9 text-only PowerPoint PPTX. Each line starting with # and one space begins a new slide title; following lines are literal body paragraphs until the next title. Other Markdown syntax remains literal. No images, links, rich styling, AI, upload or source change.",d);
    el("small","One UTF-8 TXT/MD up to 32 KiB; 1–12 slides, titles up to 60 UTF-16 characters, up to six body paragraphs per slide (72 each, including blank and final blank). LF/CRLF become paragraph breaks; optional starting BOM and # marker omitted from deck text but disclosed. No preamble, tabs, mixed/bare CR, malformed or unsupported controls. Text review is not a rendered slide preview; fonts/layout depend on the presentation app.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){
        const label=el("label","Choose local TXT or Markdown",source);picker=el("input",null,label);picker.type="file";picker.accept=requested==="txt"?".txt,text/plain":requested==="md"?".md,text/markdown":".txt,.md,text/plain,text/markdown";picker.setAttribute("aria-label","Choose local TXT or Markdown");
    }
    const status=el("p","Choose the outline and Create PPTX to review every slide.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Create PPTX",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified editable outline PPTX",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download PPTX",exports,()=>void finish());download.className="ws-primary";
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===originalDraftFiles.length&&originalDraftFiles.every((f,i)=>f===selectedFiles[i]);
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function revoke(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=0;}if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}}
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Conversion stopped."));}}
    function clear(){if(reviewed)wipe(reviewed.data.output);reviewed=null;revoke();summary.textContent="";details.replaceChildren();preview.replaceChildren();result.hidden=true;download.disabled=true;}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();if(picker)picker.value="";
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    }
    d.addEventListener("close",cleanup,{once:true});
    const selected=()=>fixed||picker?.files[0]||null;
    const matches=f=>local(f)&&(requested==="any"||format(f.name)===requested);
    function state(value){busy=value;start.disabled=value||!matches(selected());if(picker)picker.disabled=value;download.disabled=value||!reviewed;}
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=matches(selected())?"Review the selected local source, then Create PPTX.":"Choose a supported nonempty TXT or Markdown outline within 32 KiB.";if(!busy)state(false);}});
    function snapshot(){
        const f=selected();if(!matches(f))throw Error("Choose a supported local TXT or Markdown outline within 32 KiB.");
        return {revision,file:f,name:f.name,size:f.size,mtime:f.lastModified,type:format(f.name)};
    }
    function same(snap){const f=selected();return visible()&&revision===snap.revision&&f===snap.file&&f?.name===snap.name&&f.size===snap.size&&f.lastModified===snap.mtime&&format(f.name)===snap.type;}
    function requireSame(snap){if(!same(snap))throw Error("The source selection or workspace changed. Convert again.");}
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
            const stop=()=>{finish(Error("Selected outline read or digest stopped/timed out. Retry the selection."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected outline."));}};
            reader.onerror=()=>finish(Error("Could not read the selected outline."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function hash(bytes){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error("PowerPoint deck verification stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the PowerPoint deck.")));}catch{finish(Error("Could not verify the PowerPoint deck."));}
        });
    }
    async function verifySource(snap,sha256){requireSame(snap);const v=await readHash(snap.file);requireSame(snap);if(v.sha256!==sha256)throw Error("The selected outline changed. Convert again.");}
    async function verifyOutput(data,snap){requireSame(snap);const value=await hash(data.output);requireSame(snap);if(value!==data.outputSha256)throw Error("Generated PowerPoint deck integrity mismatch.");}
    function job(type,buffer){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Presentation conversion exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local presentation worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind==="converted")finish(null,v);else{wipe(v?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Presentation conversion failed."));}};
            try{worker.postMessage({id:1,action:"convert",type,buffer},[buffer]);}catch(error){finish(error);}
        });
    }
    function present(data,snap,sha256){
        // The exact source, generated bytes and final authenticated workspace
        // are already rechecked. No asynchronous gap before reveal.
        reviewed={data,snap,sha256};
        summary.textContent=data.slides.length+" editable 16:9 slides · "+data.shapes+" text boxes · "+data.paragraphs+" exact stored paragraphs · "+data.outputSize+" bytes.";
        el("p","Source: "+literal(snap.name)+" · "+data.sourceSize+" bytes · SHA-256 "+data.sourceSha256,details);
        el("small",(data.bom?"UTF-8 BOM omitted from deck text":"UTF-8 no BOM")+" · "+data.lineEnding+" · "+(data.finalNewline?"final newline preserved as blank body paragraph":"no final newline")+" · # title marker omitted; all title/body text retained",details);
        el("p","Presentation SHA-256: "+data.outputSha256,details);
        el("small","Ordered literal stored-text review, not a rendered slide. Quotes expose whitespace and empty paragraphs; no Markdown formatting or active links.",preview);
        const rows=el("div",null,preview);rows.className="text-docx-preview";rows.tabIndex=0;rows.setAttribute("aria-label","Literal slides");
        for(let i=0;i<data.slides.length;i++){
            const slide=data.slides[i],row=el("div",null,rows);el("strong","Slide "+(i+1),row);
            el("small","Title",row);el("pre",literal(slide.title),row);
            if(!slide.body.length)el("small","Title-only slide (no body text box).",row);
            for(let j=0;j<slide.body.length;j++){el("small","Body paragraph "+(j+1),row);el("pre",literal(slide.body[j]),row);}
        }
        result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading selected local outline…";
        let buffer=null,data=null;
        try{
            const snap=snapshot();await confirmSession(snap);requireSame(snap);
            const v=await readHash(snap.file,true);buffer=v.bytes;requireSame(snap);
            status.textContent="Creating editable slides and verifying exact title/body paragraphs…";
            data=await job(snap.type,buffer);requireSame(snap);
            if(!resultOK(data,snap,v.sha256))throw Error("Invalid verified presentation result.");
            // Reconstruct the complete outline including marker, source BOM
            // and record endings; independent from the worker's own reparse.
            const original=sourceBytes(data);
            try{if(original.byteLength!==snap.size||await hash(original)!==v.sha256)throw Error("Stored slide text does not reconstruct the exact original outline.");requireSame(snap);}finally{wipe(original);}
            await verifyOutput(data,snap);await verifySource(snap,v.sha256);await confirmSession(snap);requireSame(snap);
            present(data,snap,v.sha256);data=null;status.textContent="Review exact slide title and body text. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No PowerPoint deck downloaded; your draft is retained.";}}
        finally{wipe(buffer);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking the original source and current workspace…";
        try{
            requireSame(r.snap);await verifySource(r.snap,r.sha256);await verifyOutput(r.data,r.snap);await confirmSession(r.snap);requireSame(r.snap);
            if(reviewed!==r||!visible())return;
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:"application/vnd.openxmlformats-officedocument.presentationml.presentation"}));
            const a=el("a",null,d);a.href=blobURL;a.download="outline-slides.pptx";a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed PPTX downloaded. Original outline and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No PowerPoint deck downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||start).focus();if(fixed)void run();return true;
}
})();
