/* Private exact supported image-PDF physical page copy. No upload,
   model, auto-send, original mutation or general PDF parsing/rendering. */
(()=>{
"use strict";
const URL_PATH="/image-device/cc2de4624278/pages-fa1602159677.js",CAP=5*1024*1024,REVIEW=1048576,SOURCE_MS=10000,JOB_MS=20000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet(),enc=new TextEncoder();
let active=null;
const safeName=n=>typeof n==="string"&&n.length>0&&n.length<=160&&/\.pdf$/i.test(n)&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(n);
const local=f=>f instanceof File&&safeName(f.name)&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=files=>Array.isArray(files)&&files.length===1&&local(files[0])&&localSelections.has(files[0]);
window.noteImagePdfPagesLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&
 !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&currentWorkspaceRoute()[0]==="chat"&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof createImageBitmap==="function"&&window.isSecureContext&&Boolean(window.crypto?.subtle);
const el=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==null)node.textContent=text;parent?.append(node);return node;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const literal=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
const keys=(v,k)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===k.split(",").sort().join(",");
const int=(n,a,b)=>Number.isSafeInteger(n)&&n>=a&&n<=b;


const COUNT=4,PIXELS=12*1024*1024;
const operationOK=o=>keys(o,"kind,pages")&&["extract","reorder"].includes(o.kind)&&Array.isArray(o.pages)&&int(o.pages.length,1,COUNT)&&new Set(o.pages).size===o.pages.length&&o.pages.every(n=>int(n,1,COUNT));
const LIST="([1-9][0-9]?(?: *, *[1-9][0-9]?){0,3})";
const forms=[
 [new RegExp("^Extract pages? "+LIST+" from this image PDF[.!]?$","i"),"extract"],
 [new RegExp("^Reorder pages "+LIST+" in this image PDF[.!]?$","i"),"reorder"],
 [new RegExp("^இந்த image PDF கோப்பில் பக்கங்கள் "+LIST+" ஐ பிரித்தெடு[.!]?$","iu"),"extract"],
 [new RegExp("^இந்த image PDF கோப்பில் பக்கங்களை "+LIST+" வரிசையில் மாற்று[.!]?$","iu"),"reorder"]
];
function parse(raw){
 if(typeof raw!=="string")return null;const t=raw.trim().replace(/^please +/i,"");
 if(t.length<=160&&!/[\r\n]/.test(t))for(const [re,kind] of forms){const m=re.exec(t);if(m){const op={kind,pages:m[1].split(",").map(x=>Number(x.trim()))};return operationOK(op)?op:{invalid:true};}}
 if(/^(?:extract|reorder) pages?\b/i.test(t)&&/\b(?:this|the attached|this attached|selected|local) image PDF\b/i.test(t.slice(0,4096))||/^இந்த image PDF கோப்பில்(?=\s|$)/iu.test(t)&&/பக்க/u.test(t.slice(0,4096)))return {invalid:true};
 return null;
}
window.imagePdfPagesDraftRoute=(raw,files)=>{
 const op=parse(raw);if(!op||!scope()||!Array.isArray(files))return null;
 return op.invalid||files.length&&!attached(files)?"image-pages-refuse":attached(files)?"image-pages":"image-pages-missing";
};
window.routeDeviceImagePdfPages=(raw,files)=>{
 const op=parse(raw);if(!op)return false;
 if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
 if(op.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(files)){showTurnStatus("Use one exact image-PDF page Extract or Reorder command and one genuine local PDF up to 5 MiB in an ordinary signed-in General chat. Only the supported fixed image-PDF format, not ordinary PDFs. No file or chat sent; your draft is retained.",true);return true;}
 if(!open(files[0]||null,op))showTurnStatus("Private image-PDF page selection is unavailable. No file or chat sent; your draft is retained.",true);
 return true;
};
const clone=v=>JSON.parse(JSON.stringify(v)),sameJSON=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const round=n=>Math.round(n*1000)/1000;
const pageFields="color,drawH,drawW,h,imageSha256,index,length,pageH,pageW,w,x,y";
function pageOK(p,output=false){
 if(!keys(p,pageFields+(output?",offset":""))||!int(p.index,1,4)||!int(p.w,1,2048)||!int(p.h,1,2048)||![1,3].includes(p.color)||!int(p.length,12,CAP)||!validSHA(p.imageSha256))return false;
 const pw=p.w>p.h?841.89:595.28,ph=p.w>p.h?595.28:841.89,r=Math.min((pw-36)/p.w,(ph-36)/p.h),dw=round(p.w*r),dh=round(p.h*r);
 return p.pageW===pw&&p.pageH===ph&&p.drawW===dw&&p.drawH===dh&&p.x===round((pw-dw)/2)&&p.y===round((ph-dh)/2);
}
const FIELDS="id,kind,objects,ok,operation,outputSha256,outputSize,pages,sourceEncoded,sourcePages,sourcePixels,sourceSha256,sourceSize,verified,xref";
function metadataOK(v,s,sha,op,action){
 if(!keys(v,FIELDS+(action==="edit"?",output":""))||v.id!==1||v.ok!==true||v.verified!==true||v.kind!=="image-pdf-pages-"+action||v.sourceSize!==s.size||v.sourceSha256!==sha||!validSHA(sha)||
 !operationOK(v.operation)||!sameJSON(v.operation,op)||!Array.isArray(v.sourcePages)||!int(v.sourcePages.length,1,COUNT)||!v.sourcePages.every((p,i)=>pageOK(p)&&p.index===i+1)||
 !Array.isArray(v.pages)||v.pages.length!==op.pages.length||!int(v.outputSize,22,CAP)||!validSHA(v.outputSha256)||!int(v.xref,1,v.outputSize-1)||v.objects!==2+3*v.pages.length||
 !v.sourcePages.every(p=>p.w*p.h<=PIXELS)||v.sourcePixels!==v.sourcePages.reduce((n,p)=>n+p.w*p.h,0)||!int(v.sourcePixels,1,PIXELS)||
 v.sourceEncoded!==v.sourcePages.reduce((n,p)=>n+p.length,0)||!int(v.sourceEncoded,1,s.size)||!op.pages.every(n=>n<=v.sourcePages.length)||
 (op.kind==="extract"?op.pages.length>=v.sourcePages.length:op.pages.length!==v.sourcePages.length||!op.pages.some((n,i)=>n!==i+1)))return false;
 let end=0;
 for(let i=0;i<v.pages.length;i++){
  const p=v.pages[i];if(!pageOK(p,true)||p.index!==op.pages[i]||!int(p.offset,1,v.xref-1)||p.offset<end||p.offset+p.length>=v.xref)return false;
  const m={...p};delete m.offset;if(!sameJSON(m,v.sourcePages[p.index-1]))return false;end=p.offset+p.length;
 }
 if(action==="edit"){
  if(!(v.output instanceof ArrayBuffer)||v.output.byteLength!==v.outputSize)return false;
  const b=new Uint8Array(v.output),ascii=(s,n)=>String.fromCharCode(...b.subarray(s,s+n));
  if(ascii(0,9)!=="%PDF-1.4\n"||ascii(v.xref,5)!=="xref\n"||ascii(v.outputSize-6,6)!=="%%EOF\n"||!v.pages.every(p=>b[p.offset]===255&&b[p.offset+1]===216&&b[p.offset+p.length-2]===255&&b[p.offset+p.length-1]===217))return false;
 }
 return true;
}
function proofMatches(v,p,s,sha,op){
 if(!metadataOK(p,s,sha,op,"proof")||!metadataOK(v,s,sha,op,"edit"))return false;
 const m={...v};delete m.output;m.kind="image-pdf-pages-proof";return Object.keys(p).every(k=>sameJSON(p[k],m[k]));
}
const errors={selection:"Choose unique existing physical page numbers: an extraction must select fewer pages; a reorder must change the full page order.",size:"Choose one supported image PDF up to 5 MiB, within the existing local attachment limit.",dimensions:"An embedded JPEG exceeds the supported image dimensions or cannot be decoded.",aggregate:"The source exceeds the supported aggregate image dimensions or size.",unavailable:"Native image decoding is unavailable in this browser.",output:"The generated PDF failed exact output verification.",busy:"A local page selection is already running."};
const unsupported="This PDF does not match the exact supported image-only PDF format. Ordinary text/scanned PDFs, other PDF structures and arbitrary PDF editing are not supported.";
function open(fixed,op){
 if(active||!scope()||!operationOK(op)||fixed&&(!attached([fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
 const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
 const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog image-pdf-dialog image-pdf-pages-dialog";d.setAttribute("aria-label","Select image PDF pages on device");

 let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;const urls=new Set();
 const heading=el("header",null,d);el("strong","Select image PDF pages on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
 el("p","Select a subset or new order of physical pages from the exact supported image-only PDF format (as created by the image-to-PDF tool). A new PDF preserves the selected embedded JPEGs and their fixed A4 geometry. Original unchanged.",d);
 el("small","Only exact canonical 1–4-page image PDFs up to 5 MiB, with fixed image objects, no text layer, other content, metadata or active objects. Ordinary PDFs, OCR/scanned PDFs in other formats, arbitrary PDF editing, encryption, other page structures or duplicate page indices are not supported. This is not a general PDF viewer, sanitizer or antivirus. No image re-encoding, source upload, model or automatic Send.",d);
 el("p",(op.kind==="extract"?"Extract physical pages ":"Reorder physical pages ")+op.pages.join(", "),d);
 const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
 let picker=null;if(!fixed){const label=el("label","Choose local image PDF",source);picker=el("input",null,label);picker.type="file";picker.accept=".pdf,application/pdf";picker.setAttribute("aria-label","Choose local image PDF");}
 const status=el("p","Choose the original image PDF and prepare the selected pages.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
 const actions=el("nav",null,d),start=button("Prepare selected pages",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
 const result=el("section",null,d);result.hidden=true;el("strong","Verified image PDF page copy",result);
 const summary=el("p","",result),details=el("div",null,result);
 details.className="image-pdf-previews";const controls=el("nav",null,result),download=button("Download selected-page PDF",controls,()=>void finish());download.className="ws-primary";
 const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===originalDraftFiles.length&&originalDraftFiles.every((f,i)=>f===selectedFiles[i]);
 const visible=()=>current()&&!document.hidden,retire=()=>{if(d.open&&!current())d.close();},hide=()=>{if(document.hidden&&d.open)d.close();else retire();},storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();},end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
 window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
 function revoke(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=null;}if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}}
 function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Image PDF page selection stopped."));}}

 function clear(){if(reviewed)wipe(reviewed.data.output);reviewed=null;revoke();for(const u of urls)URL.revokeObjectURL(u);urls.clear();summary.textContent="";details.replaceChildren();result.hidden=true;download.disabled=true;}
 function cleanup(){if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();if(picker)picker.value="";
  window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
  if(active===d)active=null;d.remove();}
 d.addEventListener("close",cleanup,{once:true});
 const selected=()=>fixed||picker?.files[0]||null;

 function state(v){busy=v;start.disabled=v||!local(selected());if(picker)picker.disabled=v;download.disabled=v||!reviewed;}
 picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=local(selected())?"Prepare the selected supported image PDF.":"Choose one local supported image PDF up to 5 MiB.";if(!busy)state(false);}});
 function snapshot(){const f=selected();if(!local(f))throw Error("Choose one supported local image PDF up to 5 MiB.");return {revision,file:f,name:f.name,size:f.size,mtime:f.lastModified};}
 function same(s){const f=selected();return visible()&&revision===s.revision&&f===s.file&&f?.name===s.name&&f.size===s.size&&f.lastModified===s.mtime&&local(f);}
 function requireSame(s){if(!same(s))throw Error("The source selection or workspace changed. Open again.");}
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
            const stop=()=>{finish(Error("Selected PDF read or digest stopped/timed out. Retry the selection."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected PDF."));}};
            reader.onerror=()=>finish(Error("Could not read the selected PDF."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function hash(bytes){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error("Workbook verification stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the PDF.")));}catch{finish(Error("Could not verify the PDF."));}
        });
    }
    async function verifySource(snap,sha256){requireSame(snap);const v=await readHash(snap.file);requireSame(snap);if(v.sha256!==sha256)throw Error("The selected PDF changed. Open again.");}


 async function verifyOutput(data,s){requireSame(s);const output=await hash(data.output);requireSame(s);if(output!==data.outputSha256)throw Error("Generated PDF integrity mismatch.");for(const p of data.pages){const digest=await hash(data.output.slice(p.offset,p.offset+p.length));requireSame(s);if(digest!==p.imageSha256)throw Error("Embedded JPEG integrity mismatch.");}}
 function job(action,buffer,s,deadline){
  return new Promise((resolve,reject)=>{
   const ms=deadline-performance.now();if(ms<=0||worker||!visible()){reject(Error("Image PDF page selection exceeded time limit or scope changed."));return;}
   worker=new Worker(URL_PATH);let done=false;
   const timer=setTimeout(()=>finish(Error("Image PDF page selection exceeded its time limit.")),ms);
   function finish(error,data){if(done){wipe(data?.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
   pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local image PDF page selection worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
   worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind==="image-pdf-pages-"+action)finish(null,v);else{wipe(v?.output);finish(Error(errors[v?.code]||unsupported));}};
   const message={id:1,action,buffer,operation:op};try{worker.postMessage(message,[buffer]);}catch(e){finish(e);}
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
 async function present(data,s,proof){
  summary.textContent="Source "+literal(s.name)+" · "+data.sourcePages.length+" physical pages · "+data.sourceSize+" bytes · SHA-256 "+data.sourceSha256+". New "+data.pages.length+" pages · "+data.outputSize+" bytes · SHA-256 "+data.outputSha256;
  el("small","Review actual embedded JPEGs and the unchanged A4 page geometry, not a PDF renderer.",details);
  for(let i=0;i<data.pages.length;i++){
   const p=data.pages[i],card=el("section",null,details);el("strong","Output page "+(i+1)+" ← original page "+p.index,card);
   el("small",p.w+" × "+p.h+" pixels · "+(p.pageW>p.pageH?"A4 landscape":"A4 portrait")+" · exact JPEG SHA-256 "+p.imageSha256,card);
   const page=el("div",null,card);page.className="image-pdf-page";page.style.aspectRatio=p.pageW+" / "+p.pageH;
   const img=el("img",null,page);img.alt="Original image PDF page "+p.index;img.style.width=(100*p.drawW/p.pageW)+"%";img.style.height=(100*p.drawH/p.pageH)+"%";
   const url=URL.createObjectURL(new Blob([new Uint8Array(data.output,p.offset,p.length)],{type:"image/jpeg"}));urls.add(url);await showImage(img,url,p);requireSame(s);
  }
  // Native image loads are asynchronous: no visible preview or reviewed
  // export until the fresh same-source and authenticated session checks.
  await verifySource(s,proof.sourceSha256);await confirmSession(s);requireSame(s);
  if(!proofMatches(data,proof,s,proof.sourceSha256,op))throw Error("Original PDF proof mismatch.");
  reviewed={data,s,proof};result.hidden=false;
 }
 async function run(){
  if(busy||!visible())return;state(true);clear();status.textContent="Recognizing exact supported image PDF and verifying selected pages…";let buffer=null,proofBuffer=null,data=null;
  try{
   const s=snapshot();await confirmSession(s);const v=await readHash(s.file,true);buffer=v.bytes;requireSame(s);
   const deadline=performance.now()+JOB_MS;proofBuffer=buffer.slice(0);
   const actual=await job("proof",proofBuffer,s,deadline);requireSame(s);if(!metadataOK(actual,s,v.sha256,op,"proof"))throw Error("Invalid original PDF proof.");
   const proof=clone(actual);data=await job("edit",buffer,s,deadline);requireSame(s);if(!proofMatches(data,proof,s,v.sha256,op))throw Error("Original PDF proof mismatch.");
   const original=data,meta={...original};delete meta.output;data={...clone(meta),output:original.output.slice(0)};wipe(original.output);
   await verifyOutput(data,s);await verifySource(s,v.sha256);await confirmSession(s);requireSame(s);
   if(!proofMatches(data,proof,s,v.sha256,op))throw Error("Original PDF proof mismatch.");
   await present(data,s,proof);requireSame(s);data=null;status.textContent="Review the selected page order and unchanged embedded JPEGs. Nothing uploaded or sent to a model.";
  }catch(e){kill();if(visible()){clear();status.textContent=e.message+" No copy made; your draft is retained.";}}
  finally{wipe(buffer);wipe(proofBuffer);wipe(data?.output);if(current())state(false);else retire();}
 }
 async function finish(){
  if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking exact original PDF, copy and current workspace…";
  try{
   const {data,s,proof}=r;requireSame(s);if(!proofMatches(data,proof,s,proof.sourceSha256,op))throw Error("Original PDF proof mismatch.");
   await verifyOutput(data,s);await verifySource(s,proof.sourceSha256);await confirmSession(s);requireSame(s);
   if(reviewed!==r||!visible()||!proofMatches(data,proof,s,proof.sourceSha256,op))throw Error("Original PDF proof or scope changed.");
   revoke();blobURL=URL.createObjectURL(new Blob([data.output],{type:"application/pdf"}));
   const a=el("a",null,d);a.href=blobURL;a.download="selected-image-pages.pdf";a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
   status.textContent="Reviewed image PDF downloaded. Original and chat draft unchanged.";
  }catch(e){if(visible()){clear();status.textContent=e.message+" No PDF downloaded.";}}
  finally{if(current())state(false);else retire();}
 }
 state(false);d.showModal();(picker||start).focus();return true;
}
})();
