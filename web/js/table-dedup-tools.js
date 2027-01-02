/* Private exact full-row CSV/TSV duplicate removal and complete review.
   No upload, model, formula evaluation, saved source, or automatic send. */
(()=>{
"use strict";
const URL_PATH="/table-device/5.7.2-690405964804-d2009fd09efa/dedup-ebeb71f59600.js",CAP=524288,OUTPUT=1048576,REVIEW=1048576,SOURCE_MS=10000,JOB_MS=15000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet();
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const format=name=>safeName(name)?(/\.csv$/i.test(name)?"csv":/\.tsv$/i.test(name)?"tsv":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=(requested,files)=>Array.isArray(files)&&files.length===1&&local(files[0])&&localSelections.has(files[0])&&format(files[0].name)===requested;
window.noteTableDedupLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.()&&window.tableDeviceAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof TextDecoder==="function"&&typeof TextEncoder==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;
function intent(raw,files){
    if(typeof raw!=="string")return null;const t=raw.trim().toLowerCase();
    const selected=Array.isArray(files)&&files.some(f=>typeof f?.name==="string"&&/\.(csv|tsv)$/i.test(f.name));
    // Broad recognition is REFUSAL-only. An imperative near-match with a
    // selected local table must not fall through to a ready provider.
    const lead=selected&&/^(?:please\s+)?(?:remove|delete)\s+(?:duplicate\s+rows|duplicates)(?=$|[\s,;.!?:])/.exec(t);
    const rest=lead?t.slice(lead[0].length).trim():null;
    // Selected local table plus a clear duplicate-removal imperative with an
    // unsupported compound/qualifier or local source reference is refusal
    // only. Requests concerning other objects (contacts, database, image)
    // and ordinary questions are not claimed.
    const selectedNear=lead&&(!rest||/^[.!?]$/.test(rest)||/^(?:[,;]\s*)?(?:and|then|also|by|using|based\s+on|where|with|except|unless)\b/.test(rest)||
        /^(?:from|in)\s+(?:(?:this|the|my|selected)\s+)?(?:(?:attached|selected)\s+)?["“]?(?:csv|tsv|table|file)\b/.test(rest));
    const candidate=/^remove\s+duplicate\s+rows\s+from\s+this\s+(?:csv|tsv)\b/.test(t)||selectedNear||
        (/^இந்த\s+(?:csv|tsv)\s+கோப்பில்(?:\s|$)/u.test(t)||selected&&/^இந்த\s+["“]?(?:csv|tsv)["”]?\s+கோப்பில்(?:\s|$)/u.test(t))&&/ஒரே\s+மாதிரியான|வரிசைகளை\s+நீக்கு/u.test(t);
    if(!candidate)return null;
    if(t.length>160||/[\r\n]/.test(t))return {invalid:true};
    const en=/^remove duplicate rows from this (csv|tsv)$/.exec(t),ta=/^இந்த (csv|tsv) கோப்பில் உள்ள ஒரே மாதிரியான வரிசைகளை நீக்கு$/u.exec(t);
    const type=en?.[1]??ta?.[1];return type?{type}:{invalid:true};
}
window.tableDedupAllowed=scope;
window.tableDedupDraftRoute=(raw,files)=>{const c=intent(raw,files);if(!c||!scope()||!Array.isArray(files))return null;return c.invalid?"refuse":attached(c.type,files)?"dedup":files.length?"refuse":"missing";};
window.routeDeviceTableDedup=(raw,files)=>{
    const c=intent(raw,files);if(!c)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(c.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(c.type,files)){showTurnStatus("Use Remove duplicate rows from this CSV (or TSV), with one supported local file up to 512 KiB. No file or chat sent; your draft is retained.",true);return true;}
    if(!open(files[0]||null,c.type))showTurnStatus("Private duplicate-row review unavailable. No file or chat sent; your draft is retained.",true);return true;
};
const el=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==null)node.textContent=text;parent?.append(node);return node;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const literal=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
function appendTable(parent,header,rows){
    const wrap=el("div",null,parent);wrap.className="table-device-scroll table-dedup-scroll";wrap.tabIndex=0;wrap.setAttribute("aria-label","Complete literal table review");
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
    for(const c of v){if(/[\s\p{Cf}]/u.test(c))continue;return !/^[=+\-@−]/.test(c.normalize("NFKC"));}return true;
}
const eq=(a,b)=>Array.isArray(a)&&Array.isArray(b)&&a.length===b.length&&a.every((v,i)=>v===b[i]);
function resultOK(v,snap,hash){
    if(!keys(v,"version,kind,verified,format,source,header,columns,sourceCells,retained,removed,retainedRows,emptyBefore,emptyAfter,outputSize,outputSha256,bom,lineEnding,finalNewline,output")||v.version!==1||v.kind!=="deduplicated"||v.verified!==true||v.format!==snap.type||!validSHA(v.outputSha256)||v.bom!==true||v.lineEnding!=="CRLF"||v.finalNewline!==true||!(v.output instanceof ArrayBuffer)||!int(v.outputSize,1,OUTPUT)||v.output.byteLength!==v.outputSize)return false;
    const source=v.source;if(!keys(source,"size,sha256,rows,bom,lineEnding,finalNewline")||source.size!==snap.size||source.sha256!==hash||!int(source.rows,0,500)||typeof source.bom!=="boolean"||typeof source.finalNewline!=="boolean"||!["LF","CRLF","none"].includes(source.lineEnding)||source.lineEnding==="none"&&(source.rows!==0||source.finalNewline))return false;
    if(!int(v.columns,1,40)||!Array.isArray(v.header)||v.header.length!==v.columns||!v.header.every(s=>safeCell(s,160)&&s.replace(/[\s\p{Cf}]/gu,""))||new Set(v.header).size!==v.columns||v.sourceCells!==(source.rows+1)*v.columns||v.sourceCells>10000)return false;
    const rowOK=r=>Array.isArray(r)&&r.length===v.columns&&r.every(s=>safeCell(s,2000));
    if(!Array.isArray(v.retained)||!Array.isArray(v.removed)||!Array.isArray(v.retainedRows)||v.retained.length!==v.retainedRows.length||v.retained.length+v.removed.length!==source.rows||!v.retainedRows.every(rowOK))return false;
    const ordered=Array(source.rows),first=new Map(),emptyBefore=Array(v.columns).fill(0),emptyAfter=Array(v.columns).fill(0);let last=1;
    for(let i=0;i<v.retained.length;i++){const m=v.retained[i];if(!keys(m,"sourceRecord,outputRecord")||!int(m.sourceRecord,2,source.rows+1)||m.sourceRecord<=last||m.outputRecord!==i+2||ordered[m.sourceRecord-2])return false;last=m.sourceRecord;ordered[m.sourceRecord-2]={keep:true,sourceRecord:m.sourceRecord,outputRecord:m.outputRecord,row:v.retainedRows[i]};}
    last=1;for(const m of v.removed){if(!keys(m,"sourceRecord,keptSourceRecord,keptOutputRecord,values")||!int(m.sourceRecord,2,source.rows+1)||m.sourceRecord<=last||!int(m.keptSourceRecord,2,m.sourceRecord-1)||!int(m.keptOutputRecord,2,v.retained.length+1)||!rowOK(m.values)||ordered[m.sourceRecord-2])return false;last=m.sourceRecord;ordered[m.sourceRecord-2]={keep:false,...m,row:m.values};}
    for(let i=0;i<ordered.length;i++){const m=ordered[i];if(!m||m.sourceRecord!==i+2)return false;const key=JSON.stringify(m.row),prior=first.get(key);m.row.forEach((s,j)=>{if(s==="")emptyBefore[j]++;});if(m.keep){if(prior)return false;first.set(key,m);m.row.forEach((s,j)=>{if(s==="")emptyAfter[j]++;});}else if(!prior||prior.sourceRecord!==m.keptSourceRecord||prior.outputRecord!==m.keptOutputRecord||!eq(prior.row,m.row))return false;}
    if(!eq(emptyBefore,v.emptyBefore)||!eq(emptyAfter,v.emptyAfter))return false;
    const meta={...v};delete meta.output;if(new TextEncoder().encode(JSON.stringify(meta)).byteLength>REVIEW)return false;
    // Verify independently reconstructed canonical exact bytes. The worker
    // also independently reparses generated CSV/TSV before emitting.
    const delimiter=v.format==="csv"?",":"\t",expected="\uFEFF"+[v.header,...v.retainedRows].map(r=>r.map(s=>'"'+s.replace(/"/g,'""')+'"').join(delimiter)+"\r\n").join("");
    try{return new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(v.output)===expected&&new TextEncoder().encode(expected).byteLength===v.outputSize;}catch{return false;}
}
function open(fixed=null,requested="csv"){
    if(active||!scope()||!["csv","tsv"].includes(requested)||fixed&&(!attached(requested,[fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog table-dedup-dialog";d.setAttribute("aria-label","Remove duplicate rows on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;
    const heading=el("header",null,d);el("strong","Remove duplicate rows on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Remove exact duplicate rows only, keeping the first occurrence in original order. Every ordered cell value is compared as literal text; no trim, case folding, type conversion, missing-value deletion or selected-key inference. Both the original and your draft remain unchanged.",d);
    el("small","UTF-8 CSV/TSV only, 512 KiB input, up to 500 data rows (header-only allowed), 40 columns, 10,000 cells including header, 2,000 UTF-16 units per field (160 per header). Formula-like text even in removed rows, malformed/mixed record endings and blank physical records refused. Output and complete literal review each up to 1 MiB. Canonical UTF-8 BOM, all cells quoted, CRLF records and final newline. Spreadsheet import may auto-format literal text; choose Text columns if needed.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){
        const label=el("label","Choose local CSV or TSV",source);picker=el("input",null,label);picker.type="file";picker.accept=requested==="csv"?".csv,text/csv":requested==="tsv"?".tsv,text/tab-separated-values":".csv,.tsv,text/csv,text/tab-separated-values";picker.setAttribute("aria-label","Choose local CSV or TSV");
    }
    const status=el("p","Choose the source and Review duplicates to inspect the exact copy.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Review duplicates",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified duplicate-row review",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download reviewed table",exports,()=>void finish());download.className="ws-primary";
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
    const matches=f=>local(f)&&format(f.name)===requested;
    function state(value){busy=value;start.disabled=value||!matches(selected());if(picker)picker.disabled=value;download.disabled=value||!reviewed;}
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=matches(selected())?"Selected local source. Review duplicates to continue.":"Choose a supported nonempty CSV or TSV within 512 KiB.";if(!busy)state(false);}});
    function snapshot(){
        const f=selected();if(!matches(f))throw Error("Choose a supported local CSV or TSV within 512 KiB.");
        return {revision,file:f,name:f.name,size:f.size,mtime:f.lastModified,type:format(f.name)};
    }
    function same(snap){const f=selected();return visible()&&revision===snap.revision&&f===snap.file&&f?.name===snap.name&&f.size===snap.size&&f.lastModified===snap.mtime&&format(f.name)===snap.type;}
    function requireSame(snap){if(!same(snap))throw Error("The source selection or workspace changed. Review again.");}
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
            const stop=()=>finish(Error("Copy verification stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the copy.")));}catch{finish(Error("Could not verify the copy."));}
        });
    }
    async function verifySource(snap,sha256){requireSame(snap);const v=await readHash(snap.file);requireSame(snap);if(v.sha256!==sha256)throw Error("The selected table changed. Review again.");}
    async function verifyOutput(data,snap){requireSame(snap);const value=await hash(data.output);requireSame(snap);if(value!==data.outputSha256)throw Error("Generated copy integrity mismatch.");}
    function job(type,buffer){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Duplicate-row review exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local duplicate-row worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.action==="dedup")finish(null,v.data);else{wipe(v?.data?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Duplicate-row review failed."));}};
            try{worker.postMessage({id:1,action:"dedup",format:type,buffer},[buffer]);}catch(error){finish(error);}
        });
    }
    function present(data,snap,sha256){
        // All async source/output/session verification completed. No await
        // after this scope check before publishing full inert local review.
        const entries=Array(data.source.rows);
        data.retained.forEach((m,i)=>{entries[m.sourceRecord-2]={record:m.sourceRecord,status:"Keep → output record "+m.outputRecord,values:data.retainedRows[i]};});
        data.removed.forEach(m=>{entries[m.sourceRecord-2]={record:m.sourceRecord,status:"Remove duplicate of source record "+m.keptSourceRecord+" → output record "+m.keptOutputRecord,values:m.values};});
        const r={data,snap,sha256,entries};reviewed=r;
        summary.textContent=data.source.rows+" original data rows · "+data.retained.length+" retained · "+data.removed.length+" exact duplicate rows removed · "+data.columns+" columns · "+data.outputSize+" bytes. Exact ordered values verified. "+(data.removed.length?"First occurrence kept.":"No duplicates; canonical copy preserves all values.");
        el("p","Source: "+literal(snap.name)+" · "+data.source.size+" bytes · SHA-256 "+data.source.sha256,details);
        el("small",(data.source.bom?"BOM":"no BOM")+" · "+data.source.lineEnding+" · "+(data.source.finalNewline?"final newline":"no final newline"),details);
        el("p","Output SHA-256: "+data.outputSha256+" · UTF-8 BOM · CRLF · all cells quoted · final newline",details);
        el("strong","Exact empty-string counts by column",preview);appendTable(preview,["Count",...data.header],[["Before",...data.emptyBefore.map(String)],["After",...data.emptyAfter.map(String)]]);
        el("small","Complete source logical records (header = record 1), every original value and first-retained mapping, up to 10 records per page. Values are safely quoted without truncation, so empty strings and whitespace are visible. Quoted multiline fields are one logical record, not physical line numbers.",preview);
        const pageStatus=el("p",null,preview);pageStatus.setAttribute("aria-live","polite");const controls=el("nav",null,preview),prev=button("Previous 10 records",controls,()=>move(-1)),next=button("Next 10 records",controls,()=>move(1));
        const pageBody=el("div",null,preview);let page=0;function show(){const offset=page*10,end=Math.min(entries.length,offset+10);pageBody.replaceChildren();
            pageStatus.textContent=entries.length?"Source records "+(offset+2)+"–"+(end+1)+" of "+entries.length+" data rows (page "+(page+1)+" of "+Math.ceil(entries.length/10)+").":"Header-only table; no data records.";
            appendTable(pageBody,["Source record","Disposition",...data.header],entries.slice(offset,end).map(e=>[String(e.record),e.status,...e.values]));prev.disabled=page===0;next.disabled=end>=entries.length;}
        function move(step){if(busy||!visible()||reviewed!==r)return;page=Math.max(0,Math.min(Math.max(0,Math.ceil(entries.length/10)-1),page+step));show();}show();result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading selected local table…";
        let buffer=null,data=null;
        try{
            const snap=snapshot();await confirmSession(snap);requireSame(snap);
            const v=await readHash(snap.file,true);buffer=v.bytes;requireSame(snap);
            status.textContent="Removing only exact duplicate rows and verifying complete literal review…";
            data=await job(snap.type,buffer);requireSame(snap);
            if(!resultOK(data,snap,v.sha256))throw Error("Invalid verified duplicate-row result.");
            await verifyOutput(data,snap);await verifySource(snap,v.sha256);await confirmSession(snap);requireSame(snap);
            present(data,snap,v.sha256);data=null;status.textContent="Review the complete duplicate-row mapping and verified copy. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No copy downloaded; your draft is retained.";}}
        finally{wipe(buffer);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking the original source and current workspace…";
        try{
            requireSame(r.snap);await verifySource(r.snap,r.sha256);await verifyOutput(r.data,r.snap);await confirmSession(r.snap);requireSame(r.snap);
            if(reviewed!==r||!visible())return;
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:r.data.format==="csv"?"text/csv;charset=utf-8":"text/tab-separated-values;charset=utf-8"}));
            const a=el("a",null,d);a.href=blobURL;a.download="deduplicated-table."+r.data.format;a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed deduplicated table downloaded. Original table and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No copy downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||start).focus();if(fixed)void run();return true;
}

})();
