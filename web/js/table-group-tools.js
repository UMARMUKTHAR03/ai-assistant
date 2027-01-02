/* Private exact CSV/TSV group summary, complete source-to-group review.
   No upload, model, formula evaluation, saved source, or automatic send. */
(()=>{
"use strict";
const URL_PATH="/table-device/5.7.2-690405964804-d2009fd09efa/group-bf7ce197c862.js",CAP=524288,OUTPUT=1048576,REVIEW=1048576,SOURCE_MS=10000,JOB_MS=15000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet();
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const format=name=>safeName(name)?(/\.csv$/i.test(name)?"csv":/\.tsv$/i.test(name)?"tsv":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=(requested,files)=>Array.isArray(files)&&files.length===1&&local(files[0])&&localSelections.has(files[0])&&format(files[0].name)===requested;
window.noteTableGroupLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.()&&window.tableDeviceAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof TextDecoder==="function"&&typeof TextEncoder==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;

// Exact quoted heading operands only, never arbitrary expressions. Ordinary
// explanations, reports and unrelated objects are not a local group command.
function intent(raw,files){
    if(typeof raw!=="string")return null;
    const t=raw.trim().replace(/^please +/i,""),lower=t.toLowerCase();
    const masked=t.replace(/"(?:[^"\\]|\\.)*"/g,'""');
    const selected=Array.isArray(files)&&files.some(f=>typeof f?.name==="string"&&/\.(csv|tsv)$/i.test(f.name));
    const localRef=/\b(?:this|my|selected|attached|the attached)\s+(?:(?:attached|selected)\s+)?(?:csv|tsv|table|spreadsheet|dataset)\b/i.test(masked);
    const en=/^(?:group\b|summari[sz]e\b|create (?:a )?grouped summary\b)/i.test(masked)&&
        (localRef&&(/^(?:group\b|create (?:a )?grouped summary\b)/i.test(masked)||/\b(?:by|group(?:ed|ing)?|aggregat\w*)\b/i.test(masked))||
         selected&&/^group\s+(?:rows|records|by)\b/i.test(masked)&&!/\b(?:contacts|email|calendar|images?|photos?|slides?)\b/i.test(masked));
    const ta=/^இந்த\s+(?:csv|tsv|அட்டவணை|கோப்பை)/u.test(lower)&&/குழுவாக்க/u.test(masked)&&!/எப்படி/u.test(masked);
    if(!en&&!ta)return null;
    if(t.length>2048||[...t].length>1024||new TextEncoder().encode(t).byteLength>4096||/[\x00-\x1f\x7f-\x9f]/u.test(t))return {invalid:true};
    const vals=[];let wrapper;
    try{wrapper=t.replace(/"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/g,token=>{
        const value=JSON.parse(token);if(!commandHeading(value))throw Error("Invalid heading");vals.push(value);return "\x01";
    }).toLowerCase();}catch{return {invalid:true};}
    const m=/^group this (csv|tsv) by \x01(?:, \x01)? and summarize \x01[.!]?$/.exec(wrapper)||
        /^இந்த (csv|tsv) கோப்பை \x01(?:, \x01)? அடிப்படையில் குழுவாக்கி \x01 மதிப்பை தொகுத்து கணக்கிடு[.!]?$/u.exec(wrapper);
    if(!m)return {invalid:true};
    const operation={keys:vals.slice(0,-1),value:vals[vals.length-1]};
    return operationOK(operation)?{type:m[1],operation}:{invalid:true};
}
window.tableGroupDraftRoute=(raw,files)=>{const c=intent(raw,files);if(!c||!scope()||!Array.isArray(files))return null;return c.invalid?"group-refuse":attached(c.type,files)?"group-summary":files.length?"group-refuse":"group-missing";};
window.routeDeviceTableGroup=(raw,files)=>{
    const c=intent(raw,files);if(!c)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(c.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(c.type,files)){showTurnStatus('Use one exact private group summary with one local CSV or TSV up to 512 KiB, e.g. Group this CSV by "Department" and summarize "Amount". No file or chat sent; your draft is retained.',true);return true;}
    if(!open(files[0]||null,c.type,c.operation))showTurnStatus("Private group-summary review unavailable. No file or chat sent; your draft is retained.",true);return true;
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
    for(const c of v){if(c==="\t"||c==="\r"||c==="\n")return false;if(/[\s\p{Cf}]/u.test(c))continue;return !/^[=+\-@−]/.test(c.normalize("NFKC"));}return true;
}
const eq=(a,b)=>Array.isArray(a)&&Array.isArray(b)&&a.length===b.length&&[...b].every((v,i)=>Object.hasOwn(a,i)&&Object.hasOwn(b,i)&&a[i]===v);

function commandLiteral(v,max,units=false){
    return typeof v==="string"&&v.length<=(units?max:2*max)&&(units?v.length:[...v].length)<=max&&!/[\x00-\x1f\x7f-\x9f]/u.test(v)&&
        ![...v].some(c=>{const n=c.codePointAt(0);return n>=0xd800&&n<=0xdfff;});
}
const commandHeading=v=>commandLiteral(v,160,true)&&safeCell(v,160)&&Boolean(v.replace(/[\s\p{Cf}]/gu,""));
const AGG_HEADER=["Row count","Valid count","Missing count","Sum","Min","Max"];
function operationOK(op){
    return keys(op,"keys,value")&&Array.isArray(op.keys)&&int(op.keys.length,1,2)&&[...op.keys].every(commandHeading)&&new Set(op.keys).size===op.keys.length&&commandHeading(op.value)&&!op.keys.includes(op.value)&&!op.keys.some(x=>AGG_HEADER.includes(x));
}
function sameOperation(a,b){return operationOK(a)&&operationOK(b)&&eq(a.keys,b.keys)&&a.value===b.value;}
function operationLabel(op){return "Group by "+op.keys.map(literal).join(", ")+"; summarize "+literal(op.value);}
function fixedDecimal(v){
    if(!plain(v))throw Error("Not an exact decimal.");
    const m=/^([+-]?)(\d+)(?:\.(\d+))?$/.exec(v);
    const n=BigInt(m[2]+(m[3]||"").padEnd(6,"0"));return m[1]==="-"?-n:n;
}
function canonical(n){
    if(n===null)return null;if(n===0n)return "0";
    const digits=(n<0n?-n:n).toString().padStart(7,"0"),whole=digits.slice(0,-6),frac=digits.slice(-6).replace(/0+$/,"");
    if(whole.length>12)throw Error("Grouped total exceeds the exact decimal limit.");
    return (n<0n?"-":"")+whole+(frac?"."+frac:"");
}
// Independent nested literal map (rather than the worker's serialized
// tuple map), independent digit-string arithmetic and complete row links.
function expectedGroups(header,rows,op){
    const cols=op.keys.map(k=>header.indexOf(k)),val=header.indexOf(op.value);
    if(cols.some(c=>c<0)||val<0)throw Error("Unknown heading.");
    const lookup=new Map(),order=[];
    rows.forEach((r,i)=>{
        const one=r[cols[0]],two=cols.length===2?r[cols[1]]:"";
        if(!lookup.has(one))lookup.set(one,new Map());const second=lookup.get(one);
        if(!second.has(two)){const q={key:cols.map(c=>r[c]),records:[],nums:[],missing:0};second.set(two,q);order.push(q);}
        const q=second.get(two);q.records.push(i+2);if(r[val]==="")q.missing++;else q.nums.push(fixedDecimal(r[val]));
    });
    return order.map(q=>{
        q.nums.sort((a,b)=>a<b?-1:a>b?1:0);const n=q.nums.length;
        return {key:q.key,records:q.records,count:q.records.length,valid:n,missing:q.missing,
            sum:n?canonical(q.nums.reduce((a,b)=>a+b,0n)):null,min:n?canonical(q.nums[0]):null,max:n?canonical(q.nums[n-1]):null};
    });
}
function outputRows(v){return v.groups.map(g=>[...g.key,String(g.count),String(g.valid),String(g.missing),g.sum??"",g.min??"",g.max??""]);}
const groupFields="key,records,count,valid,missing,sum,min,max";
function resultOK(v,snap,hash,op){
    if(!keys(v,"version,kind,verified,format,operation,source,header,sourceRows,sourceCells,groups,outputHeader,outputSize,outputSha256,bom,lineEnding,finalNewline,output")||
        v.version!==1||v.kind!=="group-summary"||v.verified!==true||v.format!==snap.type||!sameOperation(v.operation,op)||
        !validSHA(hash)||!validSHA(v.outputSha256)||v.bom!==true||v.lineEnding!=="CRLF"||v.finalNewline!==true||!(v.output instanceof ArrayBuffer)||!int(v.outputSize,1,OUTPUT)||v.output.byteLength!==v.outputSize)return false;
    const source=v.source;
    if(!keys(source,"size,sha256,rows,bom,lineEnding,finalNewline")||source.size!==snap.size||source.sha256!==hash||!int(source.rows,0,500)||
        typeof source.bom!=="boolean"||typeof source.finalNewline!=="boolean"||!["LF","CRLF","none"].includes(source.lineEnding)||source.lineEnding==="none"&&(source.rows!==0||source.finalNewline))return false;
    if(!Array.isArray(v.header)||!int(v.header.length,1,40)||!v.header.every(s=>safeCell(s,160)&&s.replace(/[\s\p{Cf}]/gu,""))||
        new Set(v.header).size!==v.header.length||v.sourceCells!==(source.rows+1)*v.header.length||v.sourceCells>10000||
        !Array.isArray(v.sourceRows)||v.sourceRows.length!==source.rows||!Array.isArray(v.groups)||v.groups.length>source.rows||
        !eq(v.outputHeader,[...op.keys,...AGG_HEADER]))return false;
    let chars=v.header.reduce((n,s)=>n+s.length,0);
    for(const row of v.sourceRows){if(!Array.isArray(row)||row.length!==v.header.length)return false;
        for(const val of row){if(!safeCell(val,2000)||(chars+=val.length)>CAP)return false;}}
    try{
        const expected=expectedGroups(v.header,v.sourceRows,op);
        if(v.groups.length!==expected.length||!expected.every((wanted,i)=>{const g=v.groups[i];return keys(g,groupFields)&&eq(g.key,wanted.key)&&eq(g.records,wanted.records)&&
            ["count","valid","missing","sum","min","max"].every(k=>g[k]===wanted[k]);}))return false;
        const meta={...v};delete meta.output;if(new TextEncoder().encode(JSON.stringify(meta)).byteLength>REVIEW)return false;
        const delimiter=v.format==="csv"?",":"\t",exact="\uFEFF"+[v.outputHeader,...outputRows(v)].map(r=>r.map(s=>'"'+s.replace(/"/g,'""')+'"').join(delimiter)+"\r\n").join("");
        return new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(v.output)===exact&&new TextEncoder().encode(exact).byteLength===v.outputSize;
    }catch{return false;}
}
// Independent native scanner verifies the COMPLETE returned source grid
// against the actual reread File bytes, including discarded values. The
// worker's vetted Papa parser is still authoritative for initial acceptance.
// This scanner does not normalize or create alternate accepted formats.
function sourceGridMatches(bytes,data){
    try{
        if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==data.source.size||bytes.byteLength>CAP)return false;
        let text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes),bom=text.startsWith("\uFEFF");
        if(bom)text=text.slice(1);
        if(bom!==data.source.bom||text.startsWith("\uFEFF")||!text)return false;
        const delimiter=data.format==="csv"?",":"\t",expected=[data.header,...data.sourceRows],width=data.header.length;
        let at=0,r=0,c=0,rowStart=0,ending=null,final=false;
        while(true){
            if(r>=expected.length||c>=width)return false;
            let value="";
            if(text[at]==='"'){
                at++;let closed=false;
                while(at<text.length){
                    const ch=text[at++];
                    if(ch==='"'){if(text[at]==='"'){value+='"';at++;}else{closed=true;break;}}
                    else value+=ch;
                    if(value.length>2000)return false;
                }
                if(!closed)return false;
            }else{
                const start=at;
                while(at<text.length&&text[at]!==delimiter&&text[at]!=="\r"&&text[at]!=="\n"){
                    if(text[at]==='"'||at-start>=2000)return false;
                    at++;
                }
                value=text.slice(start,at);
            }
            if(value!==expected[r][c])return false;
            if(text[at]===delimiter){at++;c++;continue;}
            if(c!==width-1||at===rowStart)return false;
            if(at===text.length){r++;final=false;break;}
            let e;
            if(text[at]==="\r"&&text[at+1]==="\n"){e="CRLF";at+=2;}
            else if(text[at]==="\n"){e="LF";at++;}
            else return false;
            if(ending&&ending!==e)return false;
            ending=e;r++;c=0;rowStart=at;
            if(at===text.length){final=true;break;}
        }
        return r===expected.length&&(ending||"none")===data.source.lineEnding&&final===data.source.finalNewline;
    }catch{return false;}
}
function open(fixed=null,requested="csv",operation){
    if(active||document.querySelector("dialog[open]")||!scope()||!operationOK(operation)||!["csv","tsv"].includes(requested)||fixed&&(!attached(requested,[fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog table-dedup-dialog table-group-dialog";d.setAttribute("aria-label","Summarize grouped table on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;
    const heading=el("header",null,d);el("strong","Summarize grouped table on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p",operationLabel(operation)+". Exact groups in first-seen source order. Literal keys including empty and space-only strings stay distinct; no trim, case folding, normalization, locale inference, formulas, automatic save/send. Original and draft remain unchanged.",d);
    el("small","UTF-8 CSV/TSV only, 512 KiB input, up to 500 data rows (header-only allowed), 40 columns, 10,000 cells including header, 2,000 UTF-16 units per field (160 per header). Formula-like text in any original cell, leading control whitespace, malformed/mixed record endings and blank physical records refused. Output and complete literal review each up to 1 MiB. Canonical UTF-8 BOM, all cells quoted, CRLF records and final newline. Spreadsheet import may auto-format literal text; choose Text columns if needed.",d);
    el("small","Every source record belongs to exactly one group. Count all source records; exact empty numeric strings count as missing, other invalid numeric values refuse the whole report. Valid numbers: signed plain decimal, 12 whole and 6 fractional digits. No rounding, no Other or truncation. Groups with no valid values have blank Sum/Min/Max. Over-limit aggregate totals or reserved output heading collisions refuse; no partial report.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){
        const label=el("label","Choose local CSV or TSV",source);picker=el("input",null,label);picker.type="file";picker.accept=requested==="csv"?".csv,text/csv":requested==="tsv"?".tsv,text/tab-separated-values":".csv,.tsv,text/csv,text/tab-separated-values";picker.setAttribute("aria-label","Choose local CSV or TSV");
    }
    const status=el("p","Choose the source and Review group summary to inspect the exact copy.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Review group summary",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified grouped table summary",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download grouped summary",exports,()=>void finish());download.className="ws-primary";
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===originalDraftFiles.length&&originalDraftFiles.every((f,i)=>f===selectedFiles[i]);
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function revoke(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=0;}if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}}
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Group summary stopped."));}}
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
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=matches(selected())?"Selected local source. Review group summary to continue.":"Choose a supported nonempty CSV or TSV within 512 KiB.";if(!busy)state(false);}});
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
    async function verifySource(snap,sha256,data){
        requireSame(snap);const v=await readHash(snap.file,true);
        try{requireSame(snap);if(v.sha256!==sha256||!sourceGridMatches(v.bytes,data))throw Error("The selected table or complete original-value review changed. Review again.");}
        finally{wipe(v.bytes);}
    }
    async function verifyOutput(data,snap){requireSame(snap);const value=await hash(data.output);requireSame(snap);if(value!==data.outputSha256)throw Error("Generated copy integrity mismatch.");}
    function job(type,buffer){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Group summary exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local group-summary worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.action==="group-summary")finish(null,v.data);else{wipe(v?.data?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Group summary failed."));}};
            try{worker.postMessage({id:1,action:"group-summary",format:type,buffer,operation},[buffer]);}catch(error){finish(error);}
        });
    }
    function present(data,snap,sha256){
        // All source/output integrity and real session checks already
        // completed. No await before showing the complete inert review.
        const r={data,snap,sha256};reviewed=r;
        const destinations=new Map();data.groups.forEach((g,i)=>g.records.forEach(n=>destinations.set(n,i+2)));
        const valid=data.groups.reduce((n,g)=>n+g.valid,0),missing=data.groups.reduce((n,g)=>n+g.missing,0);
        summary.textContent=operationLabel(operation)+". "+data.source.rows+" source records → "+data.groups.length+" complete groups; "+valid+" valid numeric values, "+missing+" exact empty numeric values. All groups included. "+data.outputSize+" bytes.";
        el("p","Source: "+literal(snap.name)+" · "+data.source.size+" bytes · SHA-256 "+data.source.sha256,details);
        el("small",(data.source.bom?"BOM":"no BOM")+" · "+data.source.lineEnding+" · "+(data.source.finalNewline?"final newline":"no final newline"),details);
        el("p","Output SHA-256: "+data.outputSha256+" · UTF-8 BOM · CRLF · all cells quoted · final newline",details);
        el("small","Complete source and output rows below, up to ten logical records per page (header record 1). Source row links are exact; grouped Sum/Min/Max are blank only when no valid numeric value exists. Text group keys and whitespace are literal.",preview);
        function paginated(label,headers,rows){
            el("strong",label,preview);const pageStatus=el("p",null,preview);pageStatus.setAttribute("aria-live","polite");
            const controls=el("nav",null,preview),prev=button("Previous 10 "+label.toLowerCase(),controls,()=>move(-1)),next=button("Next 10 "+label.toLowerCase(),controls,()=>move(1));
            const pageBody=el("div",null,preview);let page=0;function show(){const offset=page*10,end=Math.min(rows.length,offset+10);pageBody.replaceChildren();
                pageStatus.textContent=rows.length?label+" "+(offset+1)+"–"+end+" of "+rows.length+" (page "+(page+1)+" of "+Math.ceil(rows.length/10)+").":"Header-only table; no data records.";
                appendTable(pageBody,headers,rows.slice(offset,end));prev.disabled=page===0;next.disabled=end>=rows.length;}
            function move(step){if(busy||!visible()||reviewed!==r)return;page=Math.max(0,Math.min(Math.max(0,Math.ceil(rows.length/10)-1),page+step));show();}show();
        }
        paginated("Source records",["Source record","Grouped output record",...data.header],data.sourceRows.map((row,i)=>[String(i+2),String(destinations.get(i+2)),...row]));
        paginated("Output groups",["Output record","Source records",...data.outputHeader],outputRows(data).map((row,i)=>[String(i+2),data.groups[i].records.join(", "),...row]));
        result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading selected local table…";
        let buffer=null,data=null;
        try{
            const snap=snapshot();await confirmSession(snap);requireSame(snap);
            const v=await readHash(snap.file,true);buffer=v.bytes;requireSame(snap);
            status.textContent="Calculating complete exact grouped result and source links…";
            data=await job(snap.type,buffer);requireSame(snap);
            if(!resultOK(data,snap,v.sha256,operation))throw Error("Invalid verified group summary.");
            const original=data,meta={...original};delete meta.output;data={...JSON.parse(JSON.stringify(meta)),output:original.output.slice(0)};wipe(original.output);
            await verifyOutput(data,snap);await verifySource(snap,v.sha256,data);await confirmSession(snap);requireSame(snap);
            if(!resultOK(data,snap,v.sha256,operation))throw Error("Invalid verified group summary.");
            present(data,snap,v.sha256);data=null;status.textContent="Review every group and exact source record link. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No copy downloaded; your draft is retained.";}}
        finally{wipe(buffer);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking the original source and current workspace…";
        try{
            requireSame(r.snap);await verifySource(r.snap,r.sha256,r.data);await verifyOutput(r.data,r.snap);await confirmSession(r.snap);requireSame(r.snap);
            if(reviewed!==r||!visible()||!resultOK(r.data,r.snap,r.sha256,operation))throw Error("Group summary or workspace changed.");
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:r.data.format==="csv"?"text/csv;charset=utf-8":"text/tab-separated-values;charset=utf-8"}));
            const a=el("a",null,d);a.href=blobURL;a.download="grouped-summary."+r.data.format;a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed grouped summary downloaded. Original table and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No copy downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||start).focus();if(fixed)void run();return true;
}

})();
