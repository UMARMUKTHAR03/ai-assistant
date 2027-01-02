/* Explicit local two-file unique-key table join. Only genuine local
   selections, no upload, provider, saved mutation or automatic Send. */
(()=>{
"use strict";
const URL_PATH="/table-device/5.7.2-690405964804-d2009fd09efa/join-48873280d85a.js",CAP=524288,OUTPUT=1048576,REVIEW=1048576,SOURCE_MS=10000,JOB_MS=15000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat");
let active=null;
// Only selections originating in the local composer picker/drop/paste are
// eligible; Space and project downloads also produce File objects.
const localSelections=new WeakSet();
window.noteTableJoinLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const format=name=>safeName(name)?(/\.csv$/i.test(name)?"csv":/\.tsv$/i.test(name)?"tsv":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const selection=files=>Array.isArray(files)&&files.length>=1&&files.length<=2&&files.every(local)&&files.every(f=>format(f.name)===format(files[0].name))&&new Set(files).size===files.length&&files.reduce((n,f)=>n+f.size,0)<=OUTPUT;
const pair=files=>selection(files)&&files.length===2;
const allowed=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&!workspaceSessionBlocked&&typeof Worker==="function"&&typeof FileReader==="function"&&Boolean(window.crypto?.subtle)&&typeof TextDecoder==="function";
const scope=()=>allowed()&&window.tableDeviceAllowed?.()&&!window.delegatedTaskPending?.()&&window.isSecureContext&&typeof TextEncoder==="function"&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden;
const Q=/"(?:[^"\\\x00-\x1f]|\\["\\/bfnrt]|\\u[0-9a-fA-F]{4})*"/.source;
const enJoin=new RegExp("^(left|inner) join these two (csv|tsv) files on ("+Q+")[.!]?$","i");
const taJoin=new RegExp("^இந்த இரண்டு (csv|tsv) கோப்புகளை ("+Q+") அடிப்படையில் (இடது இணைப்பு|உள் இணைப்பு) செய்[.!]?$","iu");
function intent(raw,files){
    if(typeof raw!=="string")return null;
    const t=raw.trim().replace(/^please +/i,""),bounded=t.slice(0,4096),masked=bounded.replace(/"(?:[^"\\]|\\.)*"/g,'""');
    const localSelected=Array.isArray(files)&&files.some(f=>Boolean(format(f?.name)));
    const explicit=/^(?:inner|left|right|full|outer|cross)(?: outer)? join (?:these|the|attached|selected|my) (?:two )?(?:csv|tsv)(?: files)?(?=$|[\s.,!?;])/i.test(masked);
    const localTable=/^(?:inner|left|right|full|outer|cross)(?: outer)? join (?:these|the|attached|selected) (?:two )?(?:tables|files)(?=$|[\s.,!?;])/i.test(masked);
    const tamil=/^இந்த இரண்டு (?:csv|tsv) கோப்புகளை(?=$|\s)/iu.test(masked)&&/(?:இடது|உள்|வலது|முழு|வெளி|குறுக்கு) இணைப்பு/u.test(masked);
    const invalid=(explicit||tamil||localSelected&&localTable)?{invalid:true}:null;
    if(!/\b(?:attached|selected|local)\b/i.test(masked)&&/\b(?:from|in) (?:my |the )?(?:google drive|onedrive|dropbox|sharepoint|github|sql|a database)(?=$|[\s.,!?;])/i.test(masked))return null;
    if(typeof TextEncoder!=="function"||t.length!==bounded.length||[...t].length>1024||new TextEncoder().encode(t).byteLength>4096||/[\r\n]/.test(t))return invalid;
    const en=enJoin.exec(t),ta=taJoin.exec(t);if(!en&&!ta)return invalid;
    try{const operation=en?{kind:en[1].toLowerCase(),key:JSON.parse(en[3])}:{kind:ta[3]==="இடது இணைப்பு"?"left":"inner",key:JSON.parse(ta[2])};
        return operationOK(operation)?{format:(en?en[2]:ta[1]).toLowerCase(),operation}:{invalid:true};
    }catch{return {invalid:true};}
}
const matches=(type,files)=>selection(files)&&format(files[0].name)===type;
const matchPair=(type,files)=>pair(files)&&matches(type,files);
const attachedMatch=(type,files)=>matches(type,files)&&files.every(f=>localSelections.has(f));
window.tableJoinDraftRoute=(raw,files)=>{
    const v=intent(raw,files);if(!v||!scope()||!Array.isArray(files))return null;
    if(v.invalid)return "join-refuse";
    if(files.length===2&&attachedMatch(v.format,files))return "join";
    if(!files.length||files.length===1&&attachedMatch(v.format,files))return "join-missing";
    return "join-refuse";
};
window.routeDeviceTableJoin=(raw,files)=>{
    const v=intent(raw,files);if(!v)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(v.invalid||!scope()||!Array.isArray(files)||files.length&&!attachedMatch(v.format,files)){
        showTurnStatus("Use one exact left or inner join with a quoted key and two distinct same-format CSV or TSV files in an ordinary signed-in General chat. No file or chat sent; your draft is retained.",true);return true;
    }
    if(!open(files.length?[...files]:null,v.format,v.operation))showTurnStatus("Private table join is unavailable. No file or chat sent.",true);
    return true;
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
const keys=(v,k)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===k.split(",").sort().join(",");
const int=(n,a,b)=>Number.isSafeInteger(n)&&n>=a&&n<=b;
const plain=v=>/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(v);
function safeCell(v,max){
    if(typeof v!=="string"||v.length>max)return false;
    for(const c of v){const n=c.codePointAt(0);if(n<32&&c!=="\n"&&c!=="\r"&&c!=="\t"||n>=127&&n<=159||n>=0xd800&&n<=0xdfff)return false;}
    if(plain(v))return true;
    for(const c of v){if(c==="\t"||c==="\r"||c==="\n")return false;if(/[\s\p{Cf}]/u.test(c))continue;return !/^[=+\-@−]/.test(c.normalize("NFKC"));}return true;
}
const eq=(a,b)=>Array.isArray(a)&&Array.isArray(b)&&a.length===b.length&&a.every((v,i)=>v===b[i]);

function commandLiteral(v,max,units=false){
    return typeof v==="string"&&v.length<=(units?max:2*max)&&(units?v.length:[...v].length)<=max&&!/[\x00-\x1f\x7f-\x9f]/u.test(v)&&
        ![...v].some(c=>{const n=c.codePointAt(0);return n>=0xd800&&n<=0xdfff;});
}
const commandHeading=v=>commandLiteral(v,160,true)&&safeCell(v,160)&&Boolean(v.replace(/[\s\p{Cf}]/gu,""));
function operationOK(op){return keys(op,"kind,key")&&["left","inner"].includes(op.kind)&&commandHeading(op.key);}
function buildJoin(sources,op){
    const [a,b]=sources,ia=a.header.indexOf(op.key),ib=b.header.indexOf(op.key);
    if(ia<0||ib<0)return null;
    for(const [source,ix] of [[a,ia],[b,ib]]){
        const values=source.rows.map(r=>r[ix]);
        if(values.some(v=>!v.replace(/[\s\p{Cf}]/gu,""))||new Set(values).size!==values.length)return null;
    }
    const cols=b.header.map((_,i)=>i).filter(i=>i!==ib),header=a.header.concat(cols.map(i=>b.header[i]));
    if(header.length>40||new Set(header).size!==header.length)return null;
    // Independent bounded sorted lookup (worker uses a Map). Ordering only
    // affects the private lookup index, never output row order or key text.
    const indexed=b.rows.map((r,i)=>({key:r[ib],i})).sort((x,y)=>x.key===y.key?0:x.key<y.key?-1:1);
    const lookup=key=>{let a=0,b=indexed.length;while(a<b){const m=(a+b)>>1,v=indexed[m];if(v.key===key)return v.i;if(v.key<key)a=m+1;else b=m;}return -1;};
    const pairs=[],rows=[],unmatchedLeft=[],used=new Set();
    for(let i=0;i<a.rows.length;i++){
        const l=a.rows[i],j=lookup(l[ia]),leftRecord=i+2,rightRecord=j<0?null:j+2;
        if(j<0)unmatchedLeft.push(leftRecord);else used.add(rightRecord);
        if(j<0&&op.kind==="inner")continue;
        if((rows.length+2)*header.length>10000)return null;
        pairs.push({leftRecord,rightRecord});
        rows.push(l.concat(cols.map(c=>j<0?"":b.rows[j][c])));
    }
    const unusedRight=b.rows.map((_,i)=>i+2).filter(n=>!used.has(n));
    return {header,rows,pairs,unmatchedLeft,unusedRight,matched:used.size};
}
function resultOK(v,snap,hashes,op){
    if(!keys(v,"format,operation,verified,sources,header,pairs,unmatchedLeft,unusedRight,matched,rows,columns,cells,outputSize,outputSha256,bom,lineEnding,finalNewline,output")||
        !operationOK(op)||!operationOK(v.operation)||v.operation.kind!==op.kind||v.operation.key!==op.key||v.format!==snap[0].format||v.verified!==true||
        !Array.isArray(v.sources)||v.sources.length!==2||!(v.output instanceof ArrayBuffer)||!int(v.outputSize,1,OUTPUT)||v.output.byteLength!==v.outputSize||
        !validSHA(v.outputSha256)||v.bom!==true||v.lineEnding!=="CRLF"||v.finalNewline!==true)return false;
    for(let i=0;i<2;i++){
        const source=v.sources[i];
        if(!keys(source,"size,sha256,header,rows,bom,lineEnding,finalNewline")||source.size!==snap[i].size||source.sha256!==hashes[i]||!validSHA(source.sha256)||
            typeof source.bom!=="boolean"||!["LF","CRLF","none"].includes(source.lineEnding)||typeof source.finalNewline!=="boolean"||
            !Array.isArray(source.header)||!int(source.header.length,1,40)||!source.header.every(h=>safeCell(h,160)&&h.replace(/[\s\p{Cf}]/gu,""))||
            new Set(source.header).size!==source.header.length||!Array.isArray(source.rows)||!int(source.rows.length,0,500)||(source.rows.length+1)*source.header.length>10000)return false;
        let chars=source.header.reduce((n,h)=>n+h.length,0);
        for(const row of source.rows){if(!Array.isArray(row)||row.length!==source.header.length)return false;
            for(const val of row)if(!safeCell(val,2000)||(chars+=val.length)>CAP)return false;}
    }
    try{
        const m=buildJoin(v.sources,op);
        if(!m||!eq(v.header,m.header)||v.rows!==m.rows.length||v.columns!==m.header.length||v.cells!==(m.rows.length+1)*m.header.length||
            v.matched!==m.matched||!eq(v.unmatchedLeft,m.unmatchedLeft)||!eq(v.unusedRight,m.unusedRight)||!Array.isArray(v.pairs)||v.pairs.length!==m.pairs.length||
            !v.pairs.every((p,i)=>keys(p,"leftRecord,rightRecord")&&p.leftRecord===m.pairs[i].leftRecord&&p.rightRecord===m.pairs[i].rightRecord))return false;
        const meta={...v};delete meta.output;
        if(new TextEncoder().encode(JSON.stringify(meta)).byteLength>REVIEW)return false;
        const delimiter=v.format==="csv"?",":"\t",expected="\uFEFF"+[m.header,...m.rows].map(r=>r.map(x=>'"'+x.replace(/"/g,'""')+'"').join(delimiter)+"\r\n").join("");
        return new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(v.output)===expected&&new TextEncoder().encode(expected).byteLength===v.outputSize;
    }catch{return false;}
}
function sourceGridMatches(bytes,source,format){
    try{
        if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==source.size||bytes.byteLength>CAP)return false;
        let text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes),bom=text.startsWith("\uFEFF");
        if(bom)text=text.slice(1);
        if(bom!==source.bom||text.startsWith("\uFEFF")||!text)return false;
        const delimiter=format==="csv"?",":"\t",expected=[source.header,...source.rows],width=source.header.length;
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
        return r===expected.length&&(ending||"none")===source.lineEnding&&final===source.finalNewline;
    }catch{return false;}
}
function open(attached=null,requested,operation){
    if(active||!scope()||!operationOK(operation)||!["csv","tsv"].includes(requested)||attached&&(!attachedMatch(requested,attached)||attached.length!==selectedFiles.length||!attached.every((f,i)=>f===selectedFiles[i])))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog table-combine-dialog";d.setAttribute("aria-label","Join tables on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;
    const heading=el("header",null,d);el("strong","Join tables on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Use the exact same quoted unique nonblank key heading in both files. "+(operation.kind==="left"?"Left join keeps every first-file row, adding explicit empty cells for unmatched second-file values.":"Inner join keeps only matched first-file rows.")+" First-file order and literal values are retained. No model or upload; both originals and your message/attachments stay unchanged.",d);
    el("small","UTF-8 only. Up to 512 KiB each and 1 MiB combined, 500 data rows and 40 columns per file, 10,000 cells per source and output including headings. Exact keys only, no trim/coercion, blank/duplicate keys or non-key header collisions, mixed types, formula-like cells and ambiguous blank lines refuse. The copy has one UTF-8 BOM, quoted literal cells and CRLF records; spreadsheet import may auto-format text such as leading zeros (choose Text columns if needed).",d);
    el("p",(operation.kind==="left"?"Left join":"Inner join")+" on exact heading "+literal(operation.key),d);
    const cards=el("div",null,d);cards.className="table-combine-sources";
    const status=el("p","Choose two distinct files and review their order.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const controls=el("nav",null,d),swap=button("Swap source order",controls,()=>{if(busy||!visible())return;slots.reverse();labels();changed("Order swapped. Join again.");});
    const start=button("Join",controls,()=>void run());start.className="ws-primary";
    button("Cancel",controls,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified joined copy",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download joined table",exports,()=>void finish());download.className="ws-primary";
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
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Join stopped."));}}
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
            s.picker.addEventListener("change",()=>changed("Review the selected source order, then Join."));}
        return s;
    }
    const slots=[slot(attached?.[0]||null),slot(attached?.[1]||null)];
    function labels(){slots.forEach((s,i)=>{const label="Source "+(i+1);s.title.textContent=label;if(s.picker){s.label.textContent="Choose "+label+" file";s.picker.setAttribute("aria-label","Choose "+label+" file");}cards.append(s.card);});}
    function state(value){busy=value;start.disabled=swap.disabled=value;for(const s of slots)if(s.picker)s.picker.disabled=value;download.disabled=value||!reviewed;}
    function changed(message){revision++;clear();if(visible()){status.textContent=message;if(!busy)state(false);}}
    const selected=s=>s.fixed||s.picker?.files[0]||null;
    function snapshot(){
        const files=slots.map(selected);
        if(!matchPair(requested,files))throw Error("Choose two distinct CSV or two TSV files (512 KiB each, 1 MiB total), in the same format.");
        return {revision,items:slots.map((s,i)=>({slot:s,file:files[i],name:files[i].name,size:files[i].size,mtime:files[i].lastModified,format:format(files[i].name)}))};
    }
    function same(snap){return visible()&&revision===snap.revision&&snap.items.every((v,i)=>{const f=selected(slots[i]);return v.slot===slots[i]&&f===v.file&&f?.name===v.name&&f.size===v.size&&f.lastModified===v.mtime&&format(f.name)===v.format;});}
    function requireSame(snap){if(!same(snap))throw Error("The source selection or workspace changed. Join again.");}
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
            const stop=()=>finish(Error("Joined copy verification stopped/timed out."));
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the joined copy.")));}catch{finish(Error("Could not verify the joined copy."));}
        });
    }
    async function verifySources(snap,hashes,data){
        for(let i=0;i<2;i++){
            requireSame(snap);const v=await readHash(snap.items[i].file,true);
            try{requireSame(snap);if(v.sha256!==hashes[i])throw Error("A selected source changed. Join again.");
                if(!sourceGridMatches(v.bytes,data.sources[i],data.format))throw Error("Original table grid does not match the reviewed values.");
            }finally{wipe(v.bytes);}
        }
    }
    function indistinguishable(snap,hashes){const [a,b]=snap.items;return a.file===b.file||a.name===b.name&&a.size===b.size&&a.mtime===b.mtime&&hashes[0]===hashes[1];}
    function job(format,buffers){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Table join exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified table join worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.action==="join")finish(null,v.data);else{wipe(v?.data?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Table join failed."));}};
            try{worker.postMessage({id:1,action:"join",format,buffers,operation},buffers);}catch(error){finish(error);}
        });
    }
    function present(data,snap,hashes){
        const plan=buildJoin(data.sources,operation);
        reviewed={data,snap,hashes};
        summary.textContent=data.rows+" output rows · "+data.columns+" columns · "+data.matched+" exact matches · "+data.unmatchedLeft.length+" unmatched first-file rows · "+data.unusedRight.length+" unused second-file rows. "+data.outputSize+" bytes; UTF-8 BOM, all cells quoted, CRLF.";
        el("p","Joined SHA-256: "+data.outputSha256,details);
        el("small","Complete paginated literal values. Record 1 is the header; quoted multiline cells count as one logical record. Unmatched placeholder blanks are explicitly identified; actual existing empty text remains literal.",preview);
        const leftMap=new Map(data.pairs.map((p,i)=>[p.leftRecord,i+2])),rightMap=new Map(data.pairs.filter(p=>p.rightRecord!==null).map((p,i)=>[p.rightRecord,p.leftRecord]));
        const leftMiss=new Set(data.unmatchedLeft),rightMiss=new Set(data.unusedRight);
        function paginated(parent,header,rows){
            const nav=el("nav",null,parent),label=el("span","",nav),pane=el("div",null,parent);
            let page=0;const pages=Math.max(1,Math.ceil(rows.length/10));
            const prev=button("Previous records",nav,()=>paint(page-1)),next=button("Next records",nav,()=>paint(page+1));
            function paint(i){if(!visible()||reviewed?.data!==data||!int(i,0,pages-1))return;page=i;pane.replaceChildren();appendPreview(pane,header,rows.slice(i*10,(i+1)*10));label.textContent="Page "+(i+1)+" of "+pages;prev.disabled=i===0;next.disabled=i===pages-1;}
            paint(0);
        }
        for(let i=0;i<2;i++){
            const source=data.sources[i],card=el("section",null,preview);
            el("strong","Source "+(i+1)+": "+literal(snap.items[i].name)+" — "+source.rows.length+" rows",card);
            el("small",source.size+" bytes · SHA-256 "+source.sha256+" · "+(source.bom?"BOM":"no BOM")+" · "+source.lineEnding+" · "+(source.finalNewline?"final newline":"no final newline"),card);
            const rows=source.rows.map((row,j)=>{const record=j+2,status=i===0?(leftMiss.has(record)?"Unmatched"+(operation.kind==="left"?" / output "+leftMap.get(record):" / omitted"):"Matched / output "+leftMap.get(record)):rightMiss.has(record)?"Unused":"Matched first record "+rightMap.get(record);return [String(record),status,...row];});
            paginated(card,["Source record","Join status",...source.header],rows);
        }
        const card=el("section",null,preview);el("strong","Complete joined output",card);
        paginated(card,["Output record","First record","Second record",...data.header],plan.rows.map((r,i)=>[String(i+2),String(data.pairs[i].leftRecord),data.pairs[i].rightRecord===null?"Unmatched / new empty cells":String(data.pairs[i].rightRecord),...r]));
        result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying current workspace and reading selected local tables…";
        let buffers=[],data=null;
        try{
            const snap=snapshot(),hashes=[];await confirmSession(snap);requireSame(snap);
            for(const item of snap.items){const source=await readHash(item.file,true);buffers.push(source.bytes);hashes.push(source.sha256);requireSame(snap);}
            if(indistinguishable(snap,hashes))throw Error("These selections identify the same file. Choose two distinct sources; duplicate data rows remain allowed.");
            status.textContent="Joining and re-parsing exact literal cell values on this device…";
            data=await job(snap.items[0].format,buffers);requireSame(snap);
            if(!resultOK(data,snap.items,hashes,operation))throw Error("Invalid joined copy result.");
            // Snapshot verified bounded worker result before asynchronous
            // reread/authorization; worker event references cannot alter review.
            const original=data,metadata={...original};delete metadata.output;
            data={...JSON.parse(JSON.stringify(metadata)),output:original.output.slice(0)};
            wipe(original.output);
            const actual=await hashOutput(data.output);requireSame(snap);
            if(actual!==data.outputSha256)throw Error("Combined output integrity mismatch.");
            await verifySources(snap,hashes,data);requireSame(snap);await confirmSession(snap);requireSame(snap);
            if(!resultOK(data,snap.items,hashes,operation))throw Error("Invalid joined copy result.");
            present(data,snap,hashes);data=null;status.textContent="Review the source order and verified copy. No files uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No copy downloaded; your draft is retained.";}}
        finally{for(const bytes of buffers)wipe(bytes);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking both local sources and the current workspace…";
        try{
            requireSame(r.snap);if(!resultOK(r.data,r.snap.items,r.hashes,operation))throw Error("Invalid joined copy result.");
            await verifySources(r.snap,r.hashes,r.data);requireSame(r.snap);
            const outputHash=await hashOutput(r.data.output);requireSame(r.snap);
            if(outputHash!==r.data.outputSha256)throw Error("The joined copy changed. Join again.");
            await confirmSession(r.snap);requireSame(r.snap);if(reviewed!==r||!visible())return;
            if(!resultOK(r.data,r.snap.items,r.hashes,operation))throw Error("Invalid joined copy result.");
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:r.data.format==="csv"?"text/csv;charset=utf-8":"text/tab-separated-values;charset=utf-8"}));
            const a=el("a",null,d);a.href=blobURL;a.download="joined-tables."+r.data.format;a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed joined copy downloaded. Both originals and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No copy downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    labels();state(false);d.showModal();(slots.find(s=>s.picker)?.picker||start).focus();return true;
}
})();
