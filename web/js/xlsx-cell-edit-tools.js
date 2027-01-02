/* Private exact existing inline-string XLSX cell copy. No upload,
   model, auto-send, original mutation or formula calculation. */
(()=>{
"use strict";
const URL_PATH="/table-device/5.7.2-690405964804-d2009fd09efa/xlsx-cell-edit-2.0.1-173dd929c8bb.js",CAP=2097152,REVIEW=1048576,SOURCE_MS=10000,JOB_MS=20000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet(),enc=new TextEncoder();
let active=null;
const safeName=n=>typeof n==="string"&&n.length>0&&n.length<=160&&/\.xlsx$/i.test(n)&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(n);
const local=f=>f instanceof File&&safeName(f.name)&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=files=>Array.isArray(files)&&files.length===1&&local(files[0])&&localSelections.has(files[0]);
window.noteXlsxCellLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.()&&window.tableDeviceAllowed?.())&&
 !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&currentWorkspaceRoute()[0]==="chat"&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof DecompressionStream==="function"&&window.isSecureContext&&Boolean(window.crypto?.subtle);
const el=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==null)node.textContent=text;parent?.append(node);return node;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const literal=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
const keys=(v,k)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===k.split(",").sort().join(",");
const int=(n,a,b)=>Number.isSafeInteger(n)&&n>=a&&n<=b;
const LITERAL=1024;
const valueLiteral=s=>typeof s==="string"&&s.length<=LITERAL&&!/_x[0-9a-f]{4}_/iu.test(s)&&Array.from(s).every(ch=>{const n=ch.codePointAt(0);return n>=32&&!(n>=127&&n<=159)&&!(n>=0xd800&&n<=0xdfff)&&!(n>=0xfdd0&&n<=0xfdef)&&(n&0xffff)<0xfffe;});
function safeValue(s){if(!valueLiteral(s))return false;if(/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(s))return true;for(const ch of s){if(/[\s\p{Cf}]/u.test(ch))continue;return !/^[=+\-@−]/.test(ch.normalize("NFKC"));}return true;}
function coordinate(s){const m=typeof s==="string"&&/^([A-Z]{1,2})([1-9][0-9]{0,3})$/.exec(s);if(!m)return null;let col=0;for(const c of m[1])col=col*26+c.charCodeAt(0)-64;const row=Number(m[2]);return int(col,1,40)&&int(row,2,2001)?{row,col}:null;}
const label=s=>valueLiteral(s)&&s.length>=1&&s.length<=31&&s.trim()===s&&!/[\\/:*?\[\]]/.test(s)&&!s.startsWith("'")&&!s.endsWith("'");
const operationOK=o=>keys(o,"cell,sheet,value")&&label(o.sheet)&&coordinate(o.cell)&&safeValue(o.value);

const Q=/"(?:[^"\\\x00-\x1f]|\\["\\/bfnrt]|\\u[0-9a-fA-F]{4})*"/.source;
const A='([A-Za-z]{1,2}[0-9]{1,4})';
const forms=[
 [new RegExp("^Set cell "+A+" in worksheet ("+Q+") of this XLSX to ("+Q+")[.!]?$","i"),m=>({cell:m[1].toUpperCase(),sheet:JSON.parse(m[2]),value:JSON.parse(m[3])})],
 [new RegExp("^Clear cell "+A+" in worksheet ("+Q+") of this XLSX[.!]?$","i"),m=>({cell:m[1].toUpperCase(),sheet:JSON.parse(m[2]),value:""})],
 [new RegExp("^இந்த XLSX கோப்பில் ("+Q+") பணித்தாளில் "+A+" கலத்தை ("+Q+") என மாற்று[.!]?$","iu"),m=>({cell:m[2].toUpperCase(),sheet:JSON.parse(m[1]),value:JSON.parse(m[3])})],
 [new RegExp("^இந்த XLSX கோப்பில் ("+Q+") பணித்தாளில் "+A+" கலத்தை காலியாக்கு[.!]?$","iu"),m=>({cell:m[2].toUpperCase(),sheet:JSON.parse(m[1]),value:""})]
];
function parse(raw){
 if(typeof raw!=="string")return null;const t=raw.trim().replace(/^please +/i,"");
 if(t.length<=4096&&!/[\r\n]/.test(t))for(const [re,build] of forms){const m=re.exec(t);if(m){try{const op=build(m);return operationOK(op)?op:{invalid:true};}catch{return {invalid:true};}}}
 // Unsupported explicit workbook-cell wording needs a local clarification;
 // unrelated ordinary questions and document/table operations remain unchanged.
 const view=t.slice(0,4096).replace(/"(?:[^"\\]|\\.)*"/g,'""');
 if(/^(?:set|clear|edit|fill|change) (?:the )?cell\b/i.test(view)&&/\b(?:this|the attached|this attached|selected|local) (?:xlsx|excel (?:file|workbook))\b/i.test(view)||
 /^இந்த XLSX கோப்பில்(?=\s|$)/u.test(view)&&/கலத்தை/u.test(view))return {invalid:true};
 return null;
}
window.xlsxCellDraftRoute=(raw,files)=>{
 const op=parse(raw);if(!op||!scope()||!Array.isArray(files))return null;
 return op.invalid||files.length&&!attached(files)?"sheet-cell-refuse":attached(files)?"sheet-cell":"sheet-cell-missing";
};
window.routeDeviceXlsxCell=(raw,files)=>{
 const op=parse(raw);if(!op)return false;
 if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
 if(op.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(files)){showTurnStatus('Use one exact Set cell or Clear cell command and one genuine local XLSX up to 2 MiB in an ordinary signed-in General chat. No file or chat sent; your draft is retained.',true);return true;}
 if(!open(files[0]||null,op))showTurnStatus("Private workbook cell editing is unavailable. No file or chat sent; your draft is retained.",true);
 return true;
};
const sameJSON=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
const clone=v=>JSON.parse(JSON.stringify(v));
const memberName=n=>typeof n==="string"&&/^(?:\[Content_Types\]\.xml|_rels\/\.rels|xl\/(?:workbook\.xml|_rels\/workbook\.xml\.rels|styles\.xml|sharedStrings\.xml|theme\/theme1\.xml|worksheets\/sheet[1-9][0-9]{0,2}\.xml)|docProps\/(?:core|app|custom)\.xml)$/.test(n);
const FIELDS="after,before,editedGridSha256,id,kind,members,ok,operation,originalGridSha256,outputSha256,outputSize,part,sheet,sourceSha256,sourceSize,verified";
function metadataOK(v,s,sha,op,action){
 if(!keys(v,FIELDS+(action==="edit"?",output":""))||v.id!==1||v.ok!==true||v.verified!==true||v.kind!=="xlsx-cell-"+action||v.sourceSize!==s.size||v.sourceSha256!==sha||!validSHA(sha)||
 !operationOK(v.operation)||!sameJSON(v.operation,op)||!valueLiteral(v.before)||v.before===v.after||v.after!==op.value||
 !keys(v.sheet,"cached,index,label,range")||v.sheet.cached!==0||v.sheet.label!==op.sheet||!int(v.sheet.index,0,31)||typeof v.sheet.range!=="string"||!/^A1:[A-Z]{1,2}[1-9][0-9]{0,3}$/.test(v.sheet.range)||
 !/^xl\/worksheets\/sheet[1-9][0-9]{0,2}\.xml$/.test(v.part)||!validSHA(v.originalGridSha256)||!validSHA(v.editedGridSha256)||v.originalGridSha256===v.editedGridSha256||
 !int(v.outputSize,22,CAP)||!validSHA(v.outputSha256)||!Array.isArray(v.members)||!int(v.members.length,4,100))return false;
 let total=22,target=0;const names=new Set();
 for(const e of v.members){
  if(!keys(e,"crc32,name,sha256,size,sourceSha256,sourceSize")||!memberName(e.name)||names.has(e.name.toLowerCase())||!int(e.size,1,CAP)||!int(e.sourceSize,1,CAP)||!validSHA(e.sha256)||!validSHA(e.sourceSha256)||typeof e.crc32!=="string"||!/^[0-9a-f]{8}$/.test(e.crc32))return false;
  names.add(e.name.toLowerCase());total+=76+2*e.name.length+e.size;
  if(e.name===v.part){target++;if(e.sha256===e.sourceSha256)return false;}
  else if(e.size!==e.sourceSize||e.sha256!==e.sourceSha256)return false;
 }
 if(target!==1||total!==v.outputSize||!["[content_types].xml","_rels/.rels","xl/workbook.xml","xl/_rels/workbook.xml.rels"].every(n=>names.has(n)))return false;
 if(action==="edit"&&(!(v.output instanceof ArrayBuffer)||v.output.byteLength!==v.outputSize))return false;
 try{const m={...v};delete m.output;return enc.encode(JSON.stringify(m)).byteLength<=REVIEW;}catch{return false;}
}
function proofMatches(v,p,s,sha,op){
 if(!metadataOK(p,s,sha,op,"proof")||!metadataOK(v,s,sha,op,"edit"))return false;
 const m={...v};delete m.output;m.kind="xlsx-cell-proof";return Object.keys(p).every(k=>sameJSON(p[k],m[k]));
}
function open(fixed,op){
 if(active||!scope()||!operationOK(op)||fixed&&(!attached([fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
 const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
 const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog csv-xlsx-dialog xlsx-cell-dialog";d.setAttribute("aria-label","Edit Excel cell on device");

 let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;
 const heading=el("header",null,d);el("strong","Edit Excel cell on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
 el("p","Review one editable XLSX copy setting or clearing an existing simple inline-string data cell. All other worksheet XML and package member payload bytes, including styles, remain unchanged. Original unchanged.",d);
 el("small","Only the exact visible named worksheet and existing physical inline text leaf, not headings, merged/hidden cells, absent cells, numeric/shared-string cells, formula-bearing workbooks or unsupported content. Original and new text up to 1,024 UTF-16 units (single line), source and uncompressed copy up to 2 MiB. ZIP metadata is rewritten; no rendered Excel layout or recalculation. No upload, model or automatic Send.",d);
 el("p","Requested worksheet "+literal(op.sheet)+" · cell "+op.cell+" · "+(op.value===""?"clear":"set to "+literal(op.value)),d);
 const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
 let picker=null;if(!fixed){const label=el("label","Choose local XLSX",source);picker=el("input",null,label);picker.type="file";picker.accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";picker.setAttribute("aria-label","Choose local XLSX");}
 const status=el("p","Choose the original and prepare the cell copy.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
 const actions=el("nav",null,d),start=button("Prepare cell copy",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
 const result=el("section",null,d);result.hidden=true;el("strong","Verified Excel cell copy",result);
 const summary=el("p","",result),details=el("div",null,result);
 const controls=el("nav",null,result),download=button("Download edited XLSX",controls,()=>void finish());download.className="ws-primary";
 const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===originalDraftFiles.length&&originalDraftFiles.every((f,i)=>f===selectedFiles[i]);
 const visible=()=>current()&&!document.hidden,retire=()=>{if(d.open&&!current())d.close();},hide=()=>{if(document.hidden&&d.open)d.close();else retire();},storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();},end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
 window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
 function revoke(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=null;}if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}}
 function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Worksheet export stopped."));}}

 function clear(){if(reviewed)wipe(reviewed.data.output);reviewed=null;revoke();summary.textContent="";details.replaceChildren();result.hidden=true;download.disabled=true;}
 function cleanup(){if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();if(picker)picker.value="";
  window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
  if(active===d)active=null;d.remove();}
 d.addEventListener("close",cleanup,{once:true});
 const selected=()=>fixed||picker?.files[0]||null;

 function state(v){busy=v;start.disabled=v||!local(selected());if(picker)picker.disabled=v;download.disabled=v||!reviewed;}
 picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=local(selected())?"Prepare the selected original workbook.":"Choose one local XLSX up to 2 MiB.";if(!busy)state(false);}});
 function snapshot(){const f=selected();if(!local(f))throw Error("Choose one supported local XLSX up to 2 MiB.");return {revision,file:f,name:f.name,size:f.size,mtime:f.lastModified};}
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
            const stop=()=>{finish(Error("Selected workbook read or digest stopped/timed out. Retry the selection."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected workbook."));}};
            reader.onerror=()=>finish(Error("Could not read the selected workbook."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function hash(bytes){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error("Workbook verification stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the workbook.")));}catch{finish(Error("Could not verify the workbook."));}
        });
    }
    async function verifySource(snap,sha256){requireSame(snap);const v=await readHash(snap.file);requireSame(snap);if(v.sha256!==sha256)throw Error("The selected workbook changed. Open again.");}


 async function verifyOutput(data,s){requireSame(s);const output=await hash(data.output);requireSame(s);if(output!==data.outputSha256)throw Error("Generated workbook integrity mismatch.");}
 function job(action,buffer,s,deadline){
  return new Promise((resolve,reject)=>{
   const ms=deadline-performance.now();if(ms<=0||worker||!visible()){reject(Error("Workbook cell edit exceeded time limit or scope changed."));return;}
   worker=new Worker(URL_PATH);let done=false;
   const timer=setTimeout(()=>finish(Error("Workbook cell edit exceeded its time limit.")),ms);
   function finish(error,data){if(done){wipe(data?.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
   pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local workbook cell edit worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
   worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind==="xlsx-cell-"+action)finish(null,v);else{wipe(v?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Workbook cell edit failed."));}};
   const message={id:1,action,buffer,operation:op};try{worker.postMessage(message,[buffer]);}catch(e){finish(e);}
  });
 }

 function present(data,s,proof){
  reviewed={data,s,proof};summary.textContent="Worksheet "+literal(data.sheet.label)+" · "+data.sheet.range+" · cell "+op.cell;
  el("p","Before: "+literal(data.before),details);el("p","After: "+literal(data.after),details);
  el("p","Source: "+literal(s.name)+" · "+data.sourceSize+" bytes · SHA-256 "+data.sourceSha256,details);
  el("p","Edited XLSX: "+data.outputSize+" bytes · SHA-256 "+data.outputSha256+" · "+(data.members.length-1)+" other package members preserved byte-for-byte.",details);
  el("small","Only the selected stored inline text leaf was replaced; all other stylesheet and worksheet bytes preserved. Editable copy, not a rendered view.",details);
  result.hidden=false;
 }
 async function run(){
  if(busy||!visible())return;state(true);clear();status.textContent="Checking exact selected cell and verifying the editable workbook copy…";let buffer=null,proofBuffer=null,data=null;
  try{
   const s=snapshot();await confirmSession(s);const v=await readHash(s.file,true);buffer=v.bytes;requireSame(s);
   const deadline=performance.now()+JOB_MS;proofBuffer=buffer.slice(0);
   const actual=await job("proof",proofBuffer,s,deadline);requireSame(s);if(!metadataOK(actual,s,v.sha256,op,"proof"))throw Error("Invalid original workbook proof.");
   const proof=clone(actual);data=await job("edit",buffer,s,deadline);requireSame(s);if(!proofMatches(data,proof,s,v.sha256,op))throw Error("Original workbook proof mismatch.");
   const original=data,meta={...original};delete meta.output;data={...clone(meta),output:original.output.slice(0)};wipe(original.output);
   await verifyOutput(data,s);await verifySource(s,v.sha256);await confirmSession(s);requireSame(s);
   if(!proofMatches(data,proof,s,v.sha256,op))throw Error("Original workbook proof mismatch.");
   present(data,s,proof);data=null;status.textContent="Review the exact cell before and after. Nothing uploaded or sent to a model.";
  }catch(e){kill();if(visible()){clear();status.textContent=e.message+" No copy made; your draft is retained.";}}
  finally{wipe(buffer);wipe(proofBuffer);wipe(data?.output);if(current())state(false);else retire();}
 }
 async function finish(){
  if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking exact original workbook, copy and current workspace…";
  try{
   const {data,s,proof}=r;requireSame(s);if(!proofMatches(data,proof,s,proof.sourceSha256,op))throw Error("Original workbook proof mismatch.");
   await verifyOutput(data,s);await verifySource(s,proof.sourceSha256);await confirmSession(s);requireSame(s);
   if(reviewed!==r||!visible()||!proofMatches(data,proof,s,proof.sourceSha256,op))throw Error("Original workbook proof or scope changed.");
   revoke();blobURL=URL.createObjectURL(new Blob([data.output],{type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}));
   const a=el("a",null,d);a.href=blobURL;a.download="edited-workbook.xlsx";a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
   status.textContent="Reviewed editable XLSX downloaded. Original and chat draft unchanged.";
  }catch(e){if(visible()){clear();status.textContent=e.message+" No XLSX downloaded.";}}
  finally{if(current())state(false);else retire();}
 }
 state(false);d.showModal();(picker||start).focus();return true;
}
})();
