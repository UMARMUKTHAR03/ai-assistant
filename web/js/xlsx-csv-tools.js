/* Private local selected visible XLSX sheet CSV review. No upload,
   model, auto-send, original mutation, formula caches or numeric analysis. */
(()=>{
"use strict";
const URL_PATH="/table-device/5.7.2-690405964804-d2009fd09efa/xlsx-csv-2.0.1-567d46133fae.js",CAP=2097152,REVIEW=1048576,SOURCE_MS=10000,JOB_MS=20000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet(),enc=new TextEncoder();
let active=null;
const safeName=n=>typeof n==="string"&&n.length>0&&n.length<=160&&/\.xlsx$/i.test(n)&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(n);
const local=f=>f instanceof File&&safeName(f.name)&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=files=>Array.isArray(files)&&files.length===1&&local(files[0])&&localSelections.has(files[0]);
window.noteXlsxCsvLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.()&&window.tableDeviceAllowed?.())&&
 !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&currentWorkspaceRoute()[0]==="chat"&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof DecompressionStream==="function"&&window.isSecureContext&&Boolean(window.crypto?.subtle);
function intent(raw){
 if(typeof raw!=="string")return false;const t=raw.trim().replace(/^please +/i,"");
 return t.length<=160&&!/[\r\n]/.test(t)&&(/^(?:Convert this (?:XLSX(?: file)?|Excel (?:file|workbook)) to CSV|Export a worksheet from this XLSX to CSV)[.!]?$/i.test(t)||/^இந்த (?:xlsx|excel) கோப்பை csv ஆக மாற்று[.!]?$/iu.test(t));
}
window.xlsxCsvDraftRoute=(raw,files)=>{
 if(!intent(raw)||!scope()||!Array.isArray(files))return null;
 return attached(files)?"sheet-csv":files.length?"sheet-csv-refuse":"sheet-csv-missing";
};
window.routeDeviceXlsxCsv=(raw,files)=>{
 if(!intent(raw))return false;
 if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
 if(!scope()||!Array.isArray(files)||files.length&&!attached(files)){showTurnStatus("Choose one genuine local XLSX up to 2 MiB in an ordinary signed-in General chat. No file or chat sent; your draft is retained.",true);return true;}
 if(!open(files[0]||null))showTurnStatus("Private worksheet CSV export is unavailable. No file or chat sent; your draft is retained.",true);
 return true;
};
const el=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==null)node.textContent=text;parent?.append(node);return node;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const literal=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
function appendPreview(parent,header,rows){
    const wrap=el("div",null,parent);wrap.className="table-device-scroll";wrap.tabIndex=0;wrap.setAttribute("aria-label","Literal text table preview");
    const table=el("table",null,wrap),head=el("tr",null,el("thead",null,table)),body=el("tbody",null,table);
    for(const h of header)el("th",literal(h),head).scope="col";
    for(const row of rows){const tr=el("tr",null,body);for(const v of row)el("td",literal(v),tr);}
}
const keys=(v,k)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===k.split(",").sort().join(",");
const int=(n,a,b)=>Number.isSafeInteger(n)&&n>=a&&n<=b;
const plain=v=>/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(v);
function safeCell(v,max){
    if(typeof v!=="string"||v.length>max)return false;
    for(const c of v){const n=c.codePointAt(0);if(n<32&&c!=="\n"&&c!=="\r"&&c!=="\t"||n>=127&&n<=159||n>=0xd800&&n<=0xdfff)return false;}
    if(plain(v))return true;
    for(const c of v){if(c==="\t"||c==="\r"||c==="\n")return false;if(/[\s\p{Cf}]/u.test(c))continue;return !/^[=+\-@−]/.test(c.normalize("NFKC"));}return true;
}

const col=n=>n<=26?String.fromCharCode(64+n):"A"+String.fromCharCode(38+n);
const clone=v=>JSON.parse(JSON.stringify(v));
const sameJSON=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function listShape(v){
 return Array.isArray(v.sheets)&&int(v.sheets.length,1,32)&&int(v.hidden,0,32)&&v.hidden+v.sheets.length<=32&&
 new Set(v.sheets.map(s=>s.index)).size===v.sheets.length&&new Set(v.sheets.map(s=>s.label)).size===v.sheets.length&&
 v.sheets.every(s=>keys(s,"index,label")&&int(s.index,0,31)&&typeof s.label==="string"&&int(s.label.length,1,31)&&!/[\x00-\x1f\x7f-\x9f]/u.test(s.label)&&![...s.label].some(c=>c.codePointAt(0)>=0xd800&&c.codePointAt(0)<=0xdfff));
}
function listOK(v,s,sha){
 return keys(v,"hidden,id,kind,ok,sheets,sourceSha256,sourceSize")&&v.id===1&&v.ok===true&&v.kind==="xlsx-csv-list"&&v.sourceSize===s.size&&v.sourceSha256===sha&&validSHA(sha)&&listShape(v);
}
function metadataOK(v,s,sha,book,choice){
 return v.id===1&&v.ok===true&&v.verified===true&&v.sourceSize===s.size&&v.sourceSha256===sha&&validSHA(sha)&&sameJSON(v.sheets,book.sheets)&&v.hidden===book.hidden&&listShape(v)&&
 keys(v.sheet,"cached,index,label,range")&&v.sheet.index===choice.index&&v.sheet.label===choice.label&&v.sheet.cached===0&&
 int(v.rows,1,2000)&&int(v.columns,1,40)&&v.cells===(v.rows+1)*v.columns&&v.cells<=40000&&v.sheet.range==="A1:"+col(v.columns)+(v.rows+1)&&
 validSHA(v.gridSha256)&&validSHA(v.outputSha256)&&int(v.outputSize,1,CAP)&&v.bom===false&&v.lineEnding==="LF"&&v.finalNewline===true;
}
const PROOF_FIELDS="bom,cells,columns,finalNewline,gridSha256,hidden,id,kind,lineEnding,ok,outputSha256,outputSize,rows,sheet,sheets,sourceSha256,sourceSize,verified";
function proofOK(v,s,sha,book,choice){return keys(v,PROOF_FIELDS)&&v.kind==="xlsx-csv-proof"&&metadataOK(v,s,sha,book,choice);}
function resultOK(v,s,sha,book,choice){
 if(!keys(v,PROOF_FIELDS+",grid,output")||v.kind!=="xlsx-csv-export"||!metadataOK(v,s,sha,book,choice)||!(v.output instanceof ArrayBuffer)||v.output.byteLength!==v.outputSize||
 !Array.isArray(v.grid)||v.grid.length!==v.rows+1||!v.grid.every(r=>Array.isArray(r)&&r.length===v.columns&&r.every(x=>safeCell(x,2000)))||
 !v.grid[0].every(h=>h.trim()&&h.length<=160))return false;
 try{
  const meta={...v};delete meta.output;if(enc.encode(JSON.stringify(meta)).byteLength>REVIEW)return false;
  const csv=v.grid.map(r=>r.map(v=>'"'+v.replace(/"/g,'""')+'"').join(",")).join("\n")+"\n";
  return new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(v.output)===csv&&enc.encode(csv).byteLength===v.outputSize;
 }catch{return false;}
}
function proofMatches(v,p,s,sha,book,choice){
 if(!proofOK(p,s,sha,book,choice)||!resultOK(v,s,sha,book,choice))return false;
 const m={...v};delete m.output;delete m.grid;m.kind="xlsx-csv-proof";
 return Object.keys(p).every(k=>sameJSON(p[k],m[k]));
}
function open(fixed){
 if(active||!scope()||fixed&&(!attached([fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
 const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
 const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog csv-xlsx-dialog xlsx-csv-dialog";d.setAttribute("aria-label","Export Excel worksheet CSV on device");
 let busy=false,closed=false,pending=null,worker=null,revision=0,sheetRevision=0,book=null,reviewed=null,blobURL=null,revokeTimer=0;
 const heading=el("header",null,d);el("strong","Export Excel worksheet CSV on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
 el("p","Choose one visible worksheet and review every supported stored cell as literal text, even when no column is numeric. No numeric analysis, model, upload, or original workbook change.",d);
 el("small","Simple supported XLSX, up to 2 MiB; one visible formula-free sheet, 2,000 data rows, 40 columns, 40,000 cells including headings and 2,000 UTF-16 units per cell. Duplicate headings are retained. Unsupported formats, selected formulas (no cached values), unsafe spreadsheet prefixes and unsupported content are refused. CSV uses exact UTF-8, no BOM, all fields quoted and LF with final newline. This is stored values, not layout or style. Choose text columns when importing to avoid spreadsheet type inference.",d);
 const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
 let picker=null;if(!fixed){const label=el("label","Choose local XLSX",source);picker=el("input",null,label);picker.type="file";picker.accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";picker.setAttribute("aria-label","Choose local XLSX");}
 const status=el("p","Choose the original and Open workbook.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
 const actions=el("nav",null,d),start=button("Open workbook",actions,()=>void load());start.className="ws-primary";button("Cancel",actions,()=>d.close());
 const sheetPanel=el("section",null,d);sheetPanel.hidden=true;const bookDetails=el("p","",sheetPanel);
 const sheetLabel=el("label","Choose visible worksheet",sheetPanel),sheet=el("select",null,sheetLabel);sheet.setAttribute("aria-label","Choose visible worksheet");
 const prepare=button("Prepare worksheet CSV",sheetPanel,()=>void run());prepare.className="ws-primary";
 const result=el("section",null,d);result.hidden=true;el("strong","Verified worksheet CSV",result);
 const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
 const controls=el("nav",null,result),download=button("Download worksheet CSV",controls,()=>void finish());download.className="ws-primary";
 const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===originalDraftFiles.length&&originalDraftFiles.every((f,i)=>f===selectedFiles[i]);
 const visible=()=>current()&&!document.hidden,retire=()=>{if(d.open&&!current())d.close();},hide=()=>{if(document.hidden&&d.open)d.close();else retire();},storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();},end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
 window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
 function revoke(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=null;}if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}}
 function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Worksheet export stopped."));}}
 function clear(){if(reviewed)wipe(reviewed.data.output);reviewed=null;revoke();summary.textContent="";details.replaceChildren();preview.replaceChildren();result.hidden=true;download.disabled=true;}
 function clearBook(){clear();book=null;sheetRevision++;sheet.replaceChildren();sheetPanel.hidden=true;bookDetails.textContent="";}
 function cleanup(){if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clearBook();if(picker)picker.value="";
  window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
  if(active===d)active=null;d.remove();}
 d.addEventListener("close",cleanup,{once:true});
 const selected=()=>fixed||picker?.files[0]||null;
 const choice=()=>book?.data.sheets.find(v=>String(v.index)===sheet.value)||null;
 function state(v){busy=v;start.disabled=v||!local(selected());if(picker)picker.disabled=v;sheet.disabled=v||!book;prepare.disabled=v||!choice();download.disabled=v||!reviewed;}
 picker?.addEventListener("change",()=>{revision++;clearBook();if(visible()){status.textContent=local(selected())?"Open the selected local workbook.":"Choose one supported XLSX up to 2 MiB.";if(!busy)state(false);}});
 sheet.addEventListener("change",()=>{sheetRevision++;clear();if(visible()){status.textContent="Choose one visible formula-free worksheet, then Prepare worksheet CSV.";if(!busy)state(false);}});
 function snapshot(){const f=selected();if(!local(f))throw Error("Choose one supported local XLSX up to 2 MiB.");return {revision,file:f,name:f.name,size:f.size,mtime:f.lastModified};}
 function same(s){const f=selected();return visible()&&revision===s.revision&&f===s.file&&f?.name===s.name&&f.size===s.size&&f.lastModified===s.mtime&&local(f)&&
  (!s.book||s.book===book&&s.sheetRevision===sheetRevision&&choice()?.index===s.choice.index&&choice()?.label===s.choice.label);}
 function requireSame(s){if(!same(s))throw Error("The source selection, worksheet or workspace changed. Open again.");}
 function chosen(){if(!book||!choice())throw Error("Choose one visible worksheet.");const s={...book.snap,book,sheetRevision,choice:{...choice()}};requireSame(s);return s;}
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

 async function verifyOutput(data,s){requireSame(s);const output=await hash(data.output);requireSame(s);if(output!==data.outputSha256)throw Error("Generated CSV integrity mismatch.");
  const bytes=enc.encode(JSON.stringify(data.grid));try{const h=await hash(bytes);requireSame(s);if(h!==data.gridSha256)throw Error("Worksheet grid integrity mismatch.");}finally{wipe(bytes);}
 }
 function job(action,buffer,s,deadline){
  return new Promise((resolve,reject)=>{
   const ms=deadline-performance.now();if(ms<=0||worker||!visible()){reject(Error("Worksheet export exceeded time limit or scope changed."));return;}
   worker=new Worker(URL_PATH);let done=false;
   const timer=setTimeout(()=>finish(Error("Worksheet export exceeded its time limit.")),ms);
   function finish(error,data){if(done){wipe(data?.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
   pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local worksheet export worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
   worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind==="xlsx-csv-"+action)finish(null,v);else{wipe(v?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Worksheet export failed."));}};
   const message={id:1,action,buffer};if(action!=="list"){message.index=s.choice.index;message.label=s.choice.label;}try{worker.postMessage(message,[buffer]);}catch(e){finish(e);}
  });
 }
 async function load(){
  if(busy||!visible())return;state(true);clearBook();status.textContent="Verifying workspace and reading selected workbook…";let buffer=null,checkBuffer=null;
  try{
   const s=snapshot();await confirmSession(s);const v=await readHash(s.file,true);buffer=v.bytes;requireSame(s);
   const deadline=performance.now()+JOB_MS;checkBuffer=buffer.slice(0);
   const data=await job("list",buffer,s,deadline);requireSame(s);if(!listOK(data,s,v.sha256))throw Error("Invalid workbook sheet list.");
   const copy=clone(data);
   // A fresh worker independently verifies the visible-sheet identity list
   // before any names appear; one shared bounded job deadline.
   const checked=await job("list",checkBuffer,s,deadline);requireSame(s);
   if(!listOK(checked,s,v.sha256)||!sameJSON(copy,checked))throw Error("Original workbook sheet list proof mismatch.");
   await verifySource(s,v.sha256);await confirmSession(s);requireSame(s);
   book={data:copy,snap:s,sha:v.sha256};
   const empty=el("option","Choose worksheet",sheet);empty.value="";
   for(const x of copy.sheets){const o=el("option",x.label,sheet);o.value=String(x.index);}
   sheet.value="";bookDetails.textContent=copy.sheets.length+" visible worksheet(s); "+copy.hidden+" hidden worksheet(s) not available. Source SHA-256 "+copy.sourceSha256;sheetPanel.hidden=false;
   status.textContent="Select one visible worksheet explicitly. Nothing uploaded.";sheet.focus();
  }catch(e){kill();if(visible()){clearBook();status.textContent=e.message+" No file or chat sent; your draft is retained.";}}
  finally{wipe(buffer);wipe(checkBuffer);if(current())state(false);else retire();}
 }
 function present(data,s,proof){
  reviewed={data,s,proof};
  summary.textContent="Worksheet "+literal(data.sheet.label)+" · "+data.sheet.range+" · "+data.rows+" data rows · "+data.columns+" columns · "+data.cells+" stored cells including headings · "+data.outputSize+" bytes. Formula-free selected sheet, no numeric analysis.";
  el("p","Source: "+literal(s.name)+" · "+data.sourceSize+" bytes · SHA-256 "+data.sourceSha256,details);
  el("p","CSV SHA-256: "+data.outputSha256+" · UTF-8 (no BOM) · all fields quoted · LF · final newline",details);
  el("small","Full literal stored grid, not rendered workbook styles. Quoted values show blanks, whitespace and text; worksheet row numbers are original physical rows.",preview);
  const nav=el("nav",null,preview),label=el("span","",nav),pane=el("div",null,preview);let page=0,pages=Math.ceil(data.rows/10);
  const prev=button("Previous rows",nav,()=>paint(page-1)),next=button("Next rows",nav,()=>paint(page+1));
  function paint(i){if(!visible()||reviewed?.data!==data||!int(i,0,pages-1))return;page=i;pane.replaceChildren();appendPreview(pane,["Worksheet row",...data.grid[0]],data.grid.slice(1+i*10,1+(i+1)*10).map((row,j)=>[String(i*10+j+2),...row]));label.textContent="Page "+(i+1)+" of "+pages;prev.disabled=i===0;next.disabled=i===pages-1;}
  paint(0);result.hidden=false;
 }
 async function run(){
  if(busy||!visible()||!choice())return;state(true);clear();status.textContent="Checking exact selected worksheet and its literal CSV…";let buffer=null,proofBuffer=null,data=null;
  try{
   const s=chosen();await confirmSession(s);const v=await readHash(s.file,true);buffer=v.bytes;requireSame(s);if(v.sha256!==s.book.sha)throw Error("The selected workbook changed. Open again.");
   const deadline=performance.now()+JOB_MS;proofBuffer=buffer.slice(0);
   const actual=await job("proof",proofBuffer,s,deadline);requireSame(s);if(!proofOK(actual,s,v.sha256,s.book.data,s.choice))throw Error("Invalid original worksheet proof.");
   const proof=clone(actual);
   data=await job("export",buffer,s,deadline);requireSame(s);if(!proofMatches(data,proof,s,v.sha256,s.book.data,s.choice))throw Error("Selected worksheet proof mismatch.");
   const original=data,meta={...original};delete meta.output;data={...clone(meta),output:original.output.slice(0)};wipe(original.output);
   await verifyOutput(data,s);await verifySource(s,v.sha256);await confirmSession(s);requireSame(s);
   if(!proofMatches(data,proof,s,v.sha256,s.book.data,s.choice))throw Error("Selected worksheet proof mismatch.");
   present(data,s,proof);data=null;status.textContent="Review the complete selected stored worksheet. Nothing uploaded or sent to a model.";
  }catch(e){kill();if(visible()){clear();status.textContent=e.message+" No CSV downloaded; formula caches are not accepted by this export.";}}
  finally{wipe(buffer);wipe(proofBuffer);wipe(data?.output);if(current())state(false);else retire();}
 }
 async function finish(){
  if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking exact worksheet, original source and current workspace…";
  try{
   const {data,s,proof}=r;requireSame(s);if(!proofMatches(data,proof,s,s.book.sha,s.book.data,s.choice))throw Error("Selected worksheet proof mismatch.");
   await verifyOutput(data,s);await verifySource(s,s.book.sha);await confirmSession(s);requireSame(s);
   if(reviewed!==r||!visible()||!proofMatches(data,proof,s,s.book.sha,s.book.data,s.choice))throw Error("Selected worksheet proof or scope changed.");
   revoke();blobURL=URL.createObjectURL(new Blob([data.output],{type:"text/csv;charset=utf-8"}));
   const a=el("a",null,d);a.href=blobURL;a.download="selected-worksheet.csv";a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
   status.textContent="Reviewed worksheet CSV downloaded. Original and chat draft unchanged.";
  }catch(e){if(visible()){clear();status.textContent=e.message+" No CSV downloaded.";}}
  finally{if(current())state(false);else retire();}
 }
 state(false);d.showModal();(picker||start).focus();return true;
}
})();
