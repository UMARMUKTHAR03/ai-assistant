/* Private one-local-delimited-table conversion to verified all-text XLSX.
   No saved workbook input, model, upload, formula execution or automatic send. */
(()=>{
"use strict";
const URL_PATH="/table-device/5.7.2-690405964804-d2009fd09efa/csv-xlsx-2.0.1-dc96c5f3b8d5.js",CAP=524288,OUTPUT=2097152,SOURCE_MS=10000,JOB_MS=20000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet();
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const format=name=>safeName(name)?(/\.csv$/i.test(name)?"csv":/\.tsv$/i.test(name)?"tsv":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=CAP&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=(requested,files)=>Array.isArray(files)&&files.length===1&&local(files[0])&&files[0].size<=ATTACHMENT_UPLOAD_BYTES&&localSelections.has(files[0])&&(requested==="any"||format(files[0].name)===requested);
window.noteCsvXlsxLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.()&&window.tableDeviceAllowed?.())&&
    !workspaceSessionBlocked&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof WritableStream==="function"&&Boolean(window.crypto?.subtle);
function intent(raw){
    if(typeof raw!=="string"||raw.length>160||/[\r\n]/.test(raw))return null;
    const t=raw.trim().toLowerCase().replace(/^please +/,"").replace(/[.!]$/,"");
    const en=/^(?:convert|turn|save|export) (?:this |the |attached )?(csv|tsv)(?: file)? (?:to|into|as) (?:an? )?(?:xlsx|excel(?: file| workbook)?)(?: on (?:this|my) device)?$/.exec(t);
    if(en)return en[1];
    const ta=/^இந்த (csv|tsv) கோப்பை (?:xlsx|excel) ஆக மாற்று$/.exec(t);if(ta)return ta[1];
    return /^(?:convert|turn|save|export) (?:this |the |attached )?table (?:to|into|as) (?:an? )?(?:xlsx|excel(?: file| workbook)?)(?: on (?:this|my) device)?$/.test(t)||
        /^இந்த அட்டவணையை (?:xlsx|excel) ஆக மாற்று$/.test(t)?"any":null;
}
window.csvXlsxAllowed=scope;
window.csvXlsxSelection=files=>scope()&&attached("any",files);
window.csvXlsxDraftRoute=(raw,files)=>{
    const type=intent(raw);if(!type||!scope()||!Array.isArray(files))return null;
    if(attached(type,files))return "convert";
    return !files.length?"missing":"refuse";
};
window.routeDeviceCsvXlsx=(raw,files)=>{
    const type=intent(raw);if(!type)return false;
    if(!scope()||files.length&&!attached(type,files)){
        showTurnStatus("Choose one local CSV or TSV up to 512 KiB in an ordinary signed-in General chat. No file sent; your draft is retained.",true);return true;
    }
    if(!open(files[0]||null,type))showTurnStatus("The private spreadsheet conversion is unavailable. No file sent; your draft is retained.",true);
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
const col=n=>n<=26?String.fromCharCode(64+n):"A"+String.fromCharCode(64+n-26);
function resultOK(v,snap,hash){
    if(!v||v.kind!=="converted"||v.verified!==true||v.sourceType!==snap.type||v.sourceSize!==snap.size||v.sourceSha256!==hash||!validSHA(v.outputSha256)||
       typeof v.bom!=="boolean"||!["LF","CRLF"].includes(v.lineEnding)||typeof v.finalNewline!=="boolean"||
       !Array.isArray(v.header)||v.header.length<1||v.header.length>40||v.header.some(h=>typeof h!=="string"||!h.replace(/[\s\p{Cf}]/gu,"")||h.length>160)||new Set(v.header).size!==v.header.length||
       !Number.isSafeInteger(v.rows)||v.rows<1||v.rows>1000||v.columns!==v.header.length||v.cells!==(v.rows+1)*v.columns||v.cells>20000||v.sheet!=="Data"||v.range!=="A1:"+col(v.columns)+(v.rows+1)||
       !(v.output instanceof ArrayBuffer)||v.output.byteLength<22||v.output.byteLength>OUTPUT||v.output.byteLength!==v.outputSize)return false;
    const rowOK=row=>Array.isArray(row)&&row.length===v.columns&&row.every(s=>typeof s==="string"&&s.length<=101);
    if(!Array.isArray(v.first)||v.first.length!==Math.min(v.rows,5)||!v.first.every(rowOK)||!rowOK(v.last))return false;
    const b=new DataView(v.output);return b.getUint32(0,true)===0x04034b50&&b.getUint32(v.outputSize-22,true)===0x06054b50&&b.getUint16(v.outputSize-12,true)===5;
}
function open(fixed=null,requested="any"){
    if(active||!scope()||!["any","csv","tsv"].includes(requested)||fixed&&(!attached(requested,[fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog csv-xlsx-dialog";d.setAttribute("aria-label","Create XLSX from table on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;
    const heading=el("header",null,d);el("strong","Create XLSX from table on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Create one new Excel workbook with a single Data sheet. Every heading and cell is stored as literal text, including dates, long numbers, leading zeros, explicit empty fields and multiline text. No numeric/date inference, formula calculation, upload, model or original change.",d);
    el("small","UTF-8 CSV/TSV only, 512 KiB source, 1–1,000 data rows, 40 columns, 20,000 cells including headings, 2,000 UTF-16 characters per cell (160 per heading), 2 MiB generated XLSX. Exact ordered unique nonblank headings; malformed/blank physical records, unsupported XML characters, Excel escape-like _xHHHH_ text and unsafe formula-like cells refused rather than altered. Explicit empty cells are text values with empty contents; spreadsheet display is blank.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){
        const label=el("label","Choose local CSV or TSV",source);picker=el("input",null,label);picker.type="file";picker.accept=requested==="csv"?".csv,text/csv":requested==="tsv"?".tsv,text/tab-separated-values":".csv,.tsv,text/csv,text/tab-separated-values";picker.setAttribute("aria-label","Choose local CSV or TSV");
    }
    const status=el("p","Choose the source and Create XLSX to review literal values.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Create XLSX",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified values-as-text XLSX",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download XLSX",exports,()=>void finish());download.className="ws-primary";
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
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=matches(selected())?"Review the selected local source, then Create XLSX.":"Choose a supported nonempty CSV or TSV within 512 KiB.";if(!busy)state(false);}});
    function snapshot(){
        const f=selected();if(!matches(f))throw Error("Choose a supported local CSV or TSV within 512 KiB.");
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
            const stop=()=>{finish(Error("Selected table read or digest stopped/timed out. Retry the selection."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected table."));}};
            reader.onerror=()=>finish(Error("Could not read the selected table."));reader.onabort=stop;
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
    async function verifySource(snap,sha256){requireSame(snap);const v=await readHash(snap.file);requireSame(snap);if(v.sha256!==sha256)throw Error("The selected table changed. Convert again.");}
    async function verifyOutput(data,snap){requireSame(snap);const value=await hash(data.output);requireSame(snap);if(value!==data.outputSha256)throw Error("Generated workbook integrity mismatch.");}
    function job(type,buffer){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Workbook conversion exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local XLSX worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind==="converted")finish(null,v);else{wipe(v?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Workbook conversion failed."));}};
            try{worker.postMessage({id:1,action:"convert",type,buffer},[buffer]);}catch(error){finish(error);}
        });
    }
    function present(data,snap,sha256){
        // All asynchronous source/output/session verification has finished.
        // No awaits or hidden external rendering between the final scope
        // check and publication of this literal text-only review.
        reviewed={data,snap,sha256};
        summary.textContent="One Data sheet · "+data.range+" · "+data.rows+" data rows · "+data.columns+" columns · "+data.cells+" text cells including headings · "+data.outputSize+" bytes. Exact ordered cell values re-read and verified; no type coercion.";
        el("p","Source: "+literal(snap.name)+" · "+data.sourceSize+" bytes · SHA-256 "+data.sourceSha256,details);
        el("small",(data.bom?"BOM":"no BOM")+" · "+data.lineEnding+" · "+(data.finalNewline?"final newline":"no final newline"),details);
        el("p","Workbook SHA-256: "+data.outputSha256,details);
        el("small","Preview shows the first five data rows and final row if more. Values over 100 characters clipped only here. Quoted values expose whitespace and explicit empty fields; the complete workbook preserves every value as text.",preview);
        appendPreview(preview,data.header,data.first);
        if(data.rows>5){el("small","Final data row",preview);appendPreview(preview,data.header,[data.last]);}
        result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading selected local table…";
        let buffer=null,data=null;
        try{
            const snap=snapshot();await confirmSession(snap);requireSame(snap);
            const v=await readHash(snap.file,true);buffer=v.bytes;requireSame(snap);
            status.textContent="Creating one literal-text worksheet and verifying every value…";
            data=await job(snap.type,buffer);requireSame(snap);
            if(!resultOK(data,snap,v.sha256))throw Error("Invalid verified workbook result.");
            await verifyOutput(data,snap);await verifySource(snap,v.sha256);await confirmSession(snap);requireSame(snap);
            present(data,snap,v.sha256);data=null;status.textContent="Review the literal text worksheet. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No workbook downloaded; your draft is retained.";}}
        finally{wipe(buffer);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking the original source and current workspace…";
        try{
            requireSame(r.snap);await verifySource(r.snap,r.sha256);await verifyOutput(r.data,r.snap);await confirmSession(r.snap);requireSame(r.snap);
            if(reviewed!==r||!visible())return;
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}));
            const a=el("a",null,d);a.href=blobURL;a.download="table-values.xlsx";a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed XLSX downloaded. Original table and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No workbook downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||start).focus();return true;
}
window.openCsvXlsxDevice=open;
})();
