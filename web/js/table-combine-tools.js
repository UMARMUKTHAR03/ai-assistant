/* Explicit private two-local-table combination. No saved/guest/Temporary/TOD
   or shared conversation, no upload, provider, auto-send or original mutation.
   A normal signed-in chat's shared text provider selection is not a shared
   conversation; the local tool never uses that provider or quota. */
(()=>{
"use strict";
const URL_PATH="/table-device/5.7.2-690405964804-d2009fd09efa/combine-dfe69798bef3.js",CAP=2*1024*1024,SOURCE_MS=10000,JOB_MS=15000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat");
let active=null;
// Only selections originating in the local composer picker/drop/paste are
// eligible; Space and project downloads also produce File objects.
const localSelections=new WeakSet();
window.noteTableCombineLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const format=name=>safeName(name)?(/\.csv$/i.test(name)?"csv":/\.tsv$/i.test(name)?"tsv":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=CAP&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const selection=files=>Array.isArray(files)&&files.length>=1&&files.length<=2&&files.every(local)&&files.every(f=>format(f.name)===format(files[0].name))&&new Set(files).size===files.length&&files.reduce((n,f)=>n+f.size,0)<=CAP;
const pair=files=>selection(files)&&files.length===2;
const allowed=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&!workspaceSessionBlocked&&typeof Worker==="function"&&typeof FileReader==="function"&&Boolean(window.crypto?.subtle)&&typeof TextDecoder==="function";
const scope=()=>allowed()&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden;
function intent(raw){
    if(typeof raw!=="string"||raw.length>160||/[\r\n]/.test(raw))return null;
    const t=raw.trim().toLowerCase().replace(/^please +/,"").replace(/[.!]$/,"");
    const en=/^(?:combine|merge|append) (?:these|the|attached) two (csv|tsv)(?: files)?(?: on (?:this|my) device)?$/.exec(t);
    if(en)return en[1];
    const ta=/^இந்த இரண்டு (csv|tsv) கோப்புகளை (?:இணை|ஒன்றாக இணை)$/.exec(t);if(ta)return ta[1];
    return /^(?:combine|merge|append) (?:these|the|attached) two (?:tables|table files)(?: on (?:this|my) device)?$/.test(t)||/^இந்த இரண்டு அட்டவணைகளை (?:இணை|ஒன்றாக இணை)$/.test(t)?"any":null;
}
const matches=(type,files)=>selection(files)&&(type==="any"||format(files[0].name)===type);
const matchPair=(type,files)=>pair(files)&&matches(type,files);
const attachedMatch=(type,files)=>matches(type,files)&&files.every(f=>localSelections.has(f));
window.tableCombineAllowed=scope;
window.tableCombineSelection=files=>scope()&&attachedMatch("any",files);
window.tableCombineDraftRoute=(raw,files)=>{
    const type=intent(raw);if(!type||!scope()||!Array.isArray(files))return null;
    if(files.length===2&&attachedMatch(type,files))return "combine";
    if(!files.length||files.length===1&&attachedMatch(type,files))return "missing";
    return "refuse";
};
window.routeDeviceTableCombine=(raw,files)=>{
    const type=intent(raw);if(!type)return false;
    if(!scope()||files.length&&!attachedMatch(type,files)){
        showTurnStatus("Choose two distinct same-format CSV or TSV files in an ordinary signed-in General chat. No file sent; your draft is retained.",true);return true;
    }
    open(files.length?[...files]:null,type);return true;
};
const el=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==null)node.textContent=text;parent?.append(node);return node;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const literal=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
function appendPreview(parent,header,rows){
    const wrap=el("div",null,parent);wrap.className="table-device-scroll";wrap.tabIndex=0;wrap.setAttribute("aria-label","Literal table preview");
    const table=el("table",null,wrap),head=el("tr",null,el("thead",null,table)),body=el("tbody",null,table);
    for(const h of header)el("th",literal(h),head).scope="col";
    for(const row of rows){const tr=el("tr",null,body);for(const v of row)el("td",literal(v),tr);}
}
function resultOK(v,snap,hashes){
    if(!v||v.format!==snap[0].format||v.verified!==true||!Array.isArray(v.header)||v.header.length<1||v.header.length>40||
        v.header.some(h=>typeof h!=="string"||!h.replace(/[\s\p{Cf}]/gu,"")||h.length>160)||new Set(v.header).size!==v.header.length||
        v.columns!==v.header.length||!Number.isSafeInteger(v.rows)||v.rows<0||v.rows>2000||v.cells!==(v.rows+1)*v.columns||v.sourceCells!==(v.rows+2)*v.columns||v.sourceCells>40000||
        !Array.isArray(v.sources)||v.sources.length!==2||!(v.output instanceof ArrayBuffer)||v.output.byteLength<1||v.output.byteLength>CAP||v.size!==v.output.byteLength||!validSHA(v.outputSha256)||v.bom!==true||v.lineEnding!=="CRLF"||v.finalNewline!==true)return false;
    const rowOK=row=>Array.isArray(row)&&row.length===v.columns&&row.every(s=>typeof s==="string"&&s.length<=101);
    if(!v.sources.every((source,i)=>source&&source.size===snap[i].size&&source.sha256===hashes[i]&&typeof source.bom==="boolean"&&["none","LF","CRLF"].includes(source.lineEnding)&&typeof source.finalNewline==="boolean"&&
       Number.isSafeInteger(source.rows)&&source.rows>=0&&source.rows<=2000&&Array.isArray(source.first)&&source.first.length===Math.min(5,source.rows)&&source.first.every(rowOK)&&
       (source.rows===0?source.last===null:rowOK(source.last))))return false;
    if(v.sources[0].rows+v.sources[1].rows!==v.rows)return false;
    const b=new Uint8Array(v.output);return b.length>=5&&b[0]===239&&b[1]===187&&b[2]===191&&b[b.length-2]===13&&b[b.length-1]===10;
}
function open(attached=null,requested="any"){
    if(active||!scope()||!["any","csv","tsv"].includes(requested)||attached&&(!attachedMatch(requested,attached)||attached.length!==selectedFiles.length||!attached.every((f,i)=>f===selectedFiles[i])))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog table-combine-dialog";d.setAttribute("aria-label","Combine tables on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;
    const heading=el("header",null,d);el("strong","Combine tables on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Append rows from Source 1, then Source 2, to a separate local copy. Choose two CSV files or two TSV files with the exact same ordered, unique nonblank headings. No model or upload; both originals and your message/attachments stay unchanged.",d);
    el("small","UTF-8 only. Up to 2 MiB each and 2 MiB combined, 2,000 data rows, 40 columns, 40,000 source cells including headings. Formula-like cells, mixed types and ambiguous blank lines are refused, not changed. The copy has one UTF-8 BOM, quoted literal cells and CRLF records; spreadsheet import may auto-format text such as leading zeros (choose Text columns if needed).",d);
    const cards=el("div",null,d);cards.className="table-combine-sources";
    const status=el("p","Choose two distinct files and review their order.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const controls=el("nav",null,d),swap=button("Swap source order",controls,()=>{if(busy||!visible())return;slots.reverse();labels();changed("Order swapped. Combine again.");});
    const start=button("Combine",controls,()=>void run());start.className="ws-primary";
    button("Cancel",controls,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified combined copy",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download combined table",exports,()=>void finish());download.className="ws-primary";
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&
        input.value===draft&&selectedFiles.length===originalDraftFiles.length&&originalDraftFiles.every((f,i)=>f===selectedFiles[i]);
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();};
    const watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function revoke(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=0;}if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}}
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Combination stopped."));}}
    function clear(){if(reviewed)wipe(reviewed.data.output);reviewed=null;revoke();summary.textContent="";details.replaceChildren();preview.replaceChildren();result.hidden=true;download.disabled=true;}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();
        for(const slot of slots)if(slot.picker)slot.picker.value="";
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    }
    d.addEventListener("close",cleanup,{once:true});
    function slot(fixed){
        const card=el("section",null,cards),title=el("strong","",card),s={card,title,fixed,picker:null,label:null};
        if(fixed)el("p",literal(fixed.name)+" · "+fixed.size+" bytes",card);
        else{const l=el("label",null,card);s.label=el("span","",l);s.picker=el("input",null,l);s.picker.type="file";s.picker.accept=requested==="csv"?".csv,text/csv":requested==="tsv"?".tsv,text/tab-separated-values":".csv,.tsv,text/csv,text/tab-separated-values";
            s.picker.addEventListener("change",()=>changed("Review the selected source order, then Combine."));}
        return s;
    }
    const slots=[slot(attached?.[0]||null),slot(attached?.[1]||null)];
    function labels(){slots.forEach((s,i)=>{const label="Source "+(i+1);s.title.textContent=label;if(s.picker){s.label.textContent="Choose "+label+" file";s.picker.setAttribute("aria-label","Choose "+label+" file");}cards.append(s.card);});}
    function state(value){busy=value;start.disabled=swap.disabled=value;for(const s of slots)if(s.picker)s.picker.disabled=value;download.disabled=value||!reviewed;}
    function changed(message){revision++;clear();if(visible()){status.textContent=message;if(!busy)state(false);}}
    const selected=s=>s.fixed||s.picker?.files[0]||null;
    function snapshot(){
        const files=slots.map(selected);
        if(!matchPair(requested,files))throw Error("Choose two distinct CSV or two TSV files (2 MiB total), in the same format.");
        return {revision,items:slots.map((s,i)=>({slot:s,file:files[i],name:files[i].name,size:files[i].size,mtime:files[i].lastModified,format:format(files[i].name)}))};
    }
    function same(snap){return visible()&&revision===snap.revision&&snap.items.every((v,i)=>{const f=selected(slots[i]);return v.slot===slots[i]&&f===v.file&&f?.name===v.name&&f.size===v.size&&f.lastModified===v.mtime&&format(f.name)===v.format;});}
    function requireSame(snap){if(!same(snap))throw Error("The source selection or workspace changed. Combine again.");}
    async function confirmSession(snap){
        requireSame(snap);const abort=new AbortController(),stop=()=>abort.abort(),signal=controller.signal;
        signal.addEventListener("abort",stop,{once:true});if(signal.aborted)stop();const timer=setTimeout(stop,SOURCE_MS);
        try{const response=await workspaceFetch("/api/session",{method:"GET",cache:"no-store",mode:"same-origin",credentials:"same-origin",redirect:"error",signal:abort.signal});
            if(!response.ok||(await response.json())?.ok!==true)throw Error("The current workspace could not be confirmed.");
            requireSame(snap);
        }finally{clearTimeout(timer);signal.removeEventListener("abort",stop);}
    }
    // A single source deadline covers read and digest. Late bytes are wiped,
    // canceled work never becomes a reviewed output (including a late digest).
    function readHash(file,keep=false){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal,reader=new FileReader();let done=false,held=null,timer=0;
            const finish=(error,sha256)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);
                const bytes=!error&&keep?held:null;if(!bytes)wipe(held);held=null;
                if(error)reject(error);else resolve({sha256,bytes});};
            const stop=()=>{finish(Error("Selected table read or digest stopped/timed out. Choose it again or retry."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}
            timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}
                held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected source."));}};
            reader.onerror=()=>finish(Error("Could not read the selected source."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function hashOutput(bytes){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error("Combined copy verification stopped/timed out."));
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the combined copy.")));}catch{finish(Error("Could not verify the combined copy."));}
        });
    }
    async function verifySources(snap,hashes){
        for(let i=0;i<2;i++){requireSame(snap);const {sha256}=await readHash(snap.items[i].file);requireSame(snap);if(sha256!==hashes[i])throw Error("A selected source changed. Combine again.");}
    }
    function indistinguishable(snap,hashes){const [a,b]=snap.items;return a.file===b.file||a.name===b.name&&a.size===b.size&&a.mtime===b.mtime&&hashes[0]===hashes[1];}
    function job(format,buffers){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Table combination exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified table combination worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.action==="combine")finish(null,v.data);else{wipe(v?.data?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Table combination failed."));}};
            try{worker.postMessage({id:1,action:"combine",format,buffers},buffers);}catch(error){finish(error);}
        });
    }
    function present(data,snap,hashes){
        reviewed={data,snap,hashes};result.hidden=false;
        summary.textContent=data.rows+" data rows, "+data.columns+" columns, "+data.cells+" output cells; UTF-8 BOM + CRLF, "+data.size+" bytes. Exact ordered cell values re-parsed and verified. Duplicate rows retained.";
        el("p","Combined SHA-256: "+data.outputSha256,details);
        el("small","Literal previews show up to the first five rows of each source plus the final row if more. Cells over 100 characters are clipped only in this preview. Quoted view exposes whitespace/empty strings; the full output preserves all values exactly.",preview);
        for(let i=0;i<2;i++){
            const source=data.sources[i],card=el("section",null,preview);
            el("strong","Source "+(i+1)+": "+literal(snap.items[i].name)+" — "+source.rows+" rows",card);
            el("small",source.size+" bytes · SHA-256 "+source.sha256+" · "+(source.bom?"BOM":"no BOM")+" · "+source.lineEnding+" · "+(source.finalNewline?"final newline":"no final newline"),card);
            appendPreview(card,data.header,source.first);
            if(source.rows>5){el("small","Final data row",card);appendPreview(card,data.header,[source.last]);}
        }
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying current workspace and reading selected local tables…";
        let buffers=[],data=null;
        try{
            const snap=snapshot(),hashes=[];await confirmSession(snap);requireSame(snap);
            for(const item of snap.items){const source=await readHash(item.file,true);buffers.push(source.bytes);hashes.push(source.sha256);requireSame(snap);}
            if(indistinguishable(snap,hashes))throw Error("These selections identify the same file. Choose two distinct sources; duplicate data rows remain allowed.");
            status.textContent="Combining and re-parsing exact ordered cell values on this device…";
            data=await job(snap.items[0].format,buffers);requireSame(snap);
            if(!resultOK(data,snap.items,hashes))throw Error("Invalid combined copy result.");
            const actual=await hashOutput(data.output);requireSame(snap);
            if(actual!==data.outputSha256)throw Error("Combined output integrity mismatch.");
            await verifySources(snap,hashes);requireSame(snap);await confirmSession(snap);requireSame(snap);
            present(data,snap,hashes);data=null;status.textContent="Review the source order and verified copy. No files uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No copy downloaded; your draft is retained.";}}
        finally{for(const bytes of buffers)wipe(bytes);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking both local sources and the current workspace…";
        try{
            requireSame(r.snap);await verifySources(r.snap,r.hashes);requireSame(r.snap);
            const outputHash=await hashOutput(r.data.output);requireSame(r.snap);
            if(outputHash!==r.data.outputSha256)throw Error("The combined copy changed. Combine again.");
            await confirmSession(r.snap);requireSame(r.snap);if(reviewed!==r||!visible())return;
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:r.data.format==="csv"?"text/csv;charset=utf-8":"text/tab-separated-values;charset=utf-8"}));
            const a=el("a",null,d);a.href=blobURL;a.download="combined-tables."+r.data.format;a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed combined copy downloaded. Both originals and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No copy downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    labels();state(false);d.showModal();(slots.find(s=>s.picker)?.picker||start).focus();return true;
}
window.openTableCombineDevice=open;
})();
