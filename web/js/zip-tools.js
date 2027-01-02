/* Private generated-only flat ZIP packaging. No ZIP input parser,
   decompression, member interpretation, provider or automatic send. */
(()=>{
"use strict";
const URL_PATH="/zip-device/cebf8dabc207/pack.js",MiB=1048576,COUNT=8,FILE=4*MiB,TOTAL=8*MiB,NAME=96,
    OUT=TOTAL+COUNT*(30+46+2*NAME)+22,SOURCE_MS=10000,PHASE_MS=20000,JOB_MS=15000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakMap();
let active=null;
const int=(v,min,max)=>Number.isSafeInteger(v)&&v>=min&&v<=max;
const keys=(v,k)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===k.split(",").sort().join(",");
const shaOK=v=>typeof v==="string"&&/^[0-9a-f]{64}$/.test(v);
const crcOK=v=>typeof v==="string"&&/^[0-9a-f]{8}$/.test(v);
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
function nameOK(name){
    if(typeof name!=="string"||name.length>NAME||!/^[A-Za-z0-9][A-Za-z0-9._ -]*$/.test(name)||/[ .]$/.test(name)||name.includes(".."))return false;
    const dot=name.lastIndexOf(".");
    if(dot<1||!["txt","md","csv","tsv","pdf","png","jpg","jpeg","webp","docx","xlsx","pptx"].includes(name.slice(dot+1).toLowerCase()))return false;
    // Independently compare normalized ASCII stem to reserved portable names.
    const first=name.split(".",1)[0].trimEnd().toUpperCase();
    return !["CON","PRN","AUX","NUL"].includes(first)&&!/^COM[0-9]$|^LPT[0-9]$/.test(first);
}
const local=f=>f instanceof File&&nameOK(f.name)&&int(f.size,0,FILE)&&int(f.lastModified,0,Number.MAX_SAFE_INTEGER)&&
    (f.webkitRelativePath===undefined||f.webkitRelativePath==="");
function selection(files,min=2,max=COUNT){
    return Array.isArray(files)&&int(files.length,min,max)&&files.every(local)&&new Set(files).size===files.length&&
        new Set(files.map(f=>f.name.toLowerCase())).size===files.length&&files.reduce((n,f)=>n+f.size,0)<=TOTAL;
}
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&currentClockScope()&&activeThreadId!=="__temp__"&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;
window.noteZipLocalFiles=files=>{
    if(!scope())return;
    for(const f of files)if(local(f))localSelections.set(f,{owner:window.account,context:workspaceSessionContext,generation:assistantGeneration,thread:activeThreadId});
};
function genuine(f){
    const v=localSelections.get(f);
    return v?.owner===window.account&&v.context===workspaceSessionContext&&v.generation===assistantGeneration&&v.thread===activeThreadId;
}
const attachedSelection=(files,min=2)=>selection(files,min,ATTACHMENT_LIMIT)&&files.every(f=>genuine(f)&&f.size>0&&f.size<=ATTACHMENT_UPLOAD_BYTES);
// Bounded exact commands. Broad explicit local ZIP/archive near-matches
// refuse without forwarding attachments. Ordinary explanations, ZIP codes,
// remote repository/cloud requests and other file tools are not claimed.
function intent(raw,files){
    if(typeof raw!=="string")return null;
    const t=raw.trim(),lower=t.toLowerCase(),selected=Array.isArray(files)&&files.length>0;
    const exact=/^(?:create a zip(?: archive)? from these files|zip these files)$/i.test(t)||
        /^(?:இந்த கோப்புகளை ஒரே zip ஆக உருவாக்கு|இந்த கோப்புகளை zip ஆக மாற்று)$/u.test(lower);
    if(exact)return "pack";
    const context=t.replace(/"(?:[^"\\]|\\.)*"/g,token=>/^"(?:zip|tar(?:\.(?:gz|bz2|xz))?|tgz|7z|rar|gzip)"$/i.test(token)?token.slice(1,-1):'""');
    const localRef=/\b(?:these|this|the|my|selected|attached|local)\s+(?:(?:selected|attached|local)\s+)?(?:files?|documents?|attachments?|images?|photos?|pdfs?|folders?|director(?:y|ies)|zip|archives?|tar(?:\.(?:gz|bz2|xz))?|tgz|7z|rar|gzip)\b/i.test(context);
    const explicitRef=/\b(?:these|this|selected|attached|local|the attached|the selected)\s+(?:(?:selected|attached|local)\s+)?(?:files?|documents?|attachments?|images?|photos?|pdfs?|folders?|director(?:y|ies)|zip|archives?|tar(?:\.(?:gz|bz2|xz))?|tgz|7z|rar|gzip)\b/i.test(context);
    const direct=/^(?:please\s+)?(?:zip|unzip|tar(?:\.(?:gz|bz2|xz))?|untar|tgz|7z|rar|unrar|gzip|gunzip)\b/i.test(context),
        archiveVerb=/^(?:please\s+)?(?:pack|bundle|archive|package)\b/i.test(context)||/^(?:please\s+)?compress\s+(?:these|the attached|the selected|local)\s+files\b/i.test(context),
        action=/^(?:please\s+)?(?:create|make|pack|bundle|archive|compress|package|combine|extract|unpack|decompress|open|inspect|encrypt|decrypt|protect)\b/i.test(context);
    const zipCode=/\bzip\s+code\b/i.test(context);
    // Recognize named archive formats in a local archive action, not a
    // material/object mention such as "tar road". Unsupported formats and
    // extraction remain refusal-only; the exact ZIP grammar above is sole execution.
    const namedArchive=/\b(?:tar(?:\.(?:gz|bz2|xz))?|tgz|7z|rar|gzip)\b(?=\s*(?:$|[.!?,;])|\s+(?:archives?|files?|from|of|into|as|using|with|and|then|to|for)\b)/i.test(context);
    const archiveContext=(/\b(?:zip|archives?)\b/i.test(context)||namedArchive)&&!zipCode;
    // Ordinary report/guide/code/remote-object requests are not ZIP
    // packaging, even with a selected file or a ZIP mention. Unsupported
    // local archive/extract/other-format commands remain refusal-only.
    const ordinaryPrimary=/^(?:please\s+)?(?:create|make|generate|write|prepare)\s+(?:(?:a|an|the|new)\s+)?(?:report|guide|tutorial|summary|document|presentation|chart|diagram|explanation)\b/i.test(context);
    const otherObject=!explicitRef&&(
        /\b(?:from|of|to|into|in|on)\s+(?:(?:my|the|a|this)\s+)?(?:github|google drive|onedrive|cloud|server|repository|website|webpage)\b/i.test(context)||
        /\b(?:in|using|with)\s+(?:python|javascript|typescript|node(?:\.js)?|java|bash|powershell|shell)\b/i.test(context));
    const directBare=/^(?:please\s+)?(?:zip|unzip|tar(?:\.(?:gz|bz2|xz))?|untar|tgz|7z|rar|unrar|gzip|gunzip)[.!?]?$/i.test(context);
    const primary=/^(?:please\s+)?(?:create|make|pack|bundle|archive|compress|package|combine|extract|unpack|decompress|open|inspect|encrypt|decrypt|protect)\s+(?:(?:a|an|the|new|password-protected|encrypted|compressed|zip|tar|7z|rar)\s+){0,4}(?:zip|archive|tar(?:\.(?:gz|bz2|xz))?|tgz|7z|rar|gzip)\b/i.test(context);
    const intoArchive=action&&/\b(?:into|as|to)\s+(?:(?:a|an|the|password-protected|encrypted)\s+){0,3}(?:zip|archive|tar(?:\.(?:gz|bz2|xz))?|tgz|7z|rar|gzip)\b/i.test(context);
    const english=!zipCode&&!otherObject&&!ordinaryPrimary&&((direct||archiveVerb||action&&archiveContext)&&localRef||
        selected&&(directBare||action&&archiveContext&&(primary||intoArchive)));
    const tamilLocal=/^(?:இந்த|தேர்ந்தெடுத்த|இணைத்த)\s+(?:கோப்புகளை|கோப்புகள்|கோப்பை|கோப்பிலிருந்து|கோப்புகளில்)/u.test(lower)||
        /^(?:இந்த|தேர்ந்தெடுத்த|இணைத்த)\s+(?:zip|ஜிப்|tar(?:\.(?:gz|bz2|xz))?|tgz|7z|rar|gzip)\s+(?:கோப்பை|கோப்பிலிருந்து|கோப்புகளை|காப்பகத்தை)/u.test(lower);
    const tamil=tamilLocal&&/(?:zip|ஜிப்|காப்பக|\b(?:tar(?:\.(?:gz|bz2|xz))?|tgz|7z|rar|gzip)\b)/u.test(lower)&&
        /(?:உருவாக்கு|மாற்று|தொகு|சேர்|சுருக்கு|பிரி|திற|பிரித்தெடு|வெளியேற்று)/u.test(lower)&&!/எப்படி|என்ன|எத்தனை/u.test(lower);
    return english||tamil?"refuse":null;
}
window.zipDeviceAllowed=scope;
window.zipComposerSelection=(files,raw)=>scope()&&intent(raw,files)==="pack"&&attachedSelection(files,1);
window.zipDeviceDraftRoute=(raw,files)=>{
    const action=intent(raw,files);if(!action||!scope()||!Array.isArray(files))return null;
    if(action!=="pack")return "refuse";
    return !files.length?"missing":attachedSelection(files)?"pack":"refuse";
};
window.routeDeviceZip=(raw,files)=>{
    const action=intent(raw,files);if(!action)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(action!=="pack"||!scope()||!Array.isArray(files)||files.length&&!attachedSelection(files)){
        showTurnStatus("Use Create a ZIP from these files, with 2–8 distinct local files, safe supported document/table/image filenames and no more than 8 MiB total. No file or chat sent; your draft is retained.",true);return true;
    }
    if(!open(files.length?[...files]:null))showTurnStatus("Private ZIP review unavailable. No file or chat sent; your draft is retained.",true);
    return true;
};
const el=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==null)n.textContent=text;parent?.append(n);return n;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
// Independent exact generated output verification. Expected member names,
// lengths and sequential offsets come from local source snapshots, never a
// ZIP import or untrusted member/path parser. CRC is independently computed.
const table=new Uint32Array(256);
for(let i=0;i<table.length;i++){let v=i;for(let bit=0;bit<8;bit++)v=(v>>>1)^((v&1)?0xedb88320:0);table[i]=v>>>0;}
function crc32(bytes){let crc=0xffffffff;for(let i=0;i<bytes.length;i++)crc=table[(crc^bytes[i])&0xff]^(crc>>>8);return (~crc)>>>0;}
const crcText=n=>n.toString(16).padStart(8,"0");
function resultOK(v,snap,hashes){
    if(!keys(v,"version,kind,verified,inputBytes,outputSize,outputSha256,centralOffset,centralSize,members,output")||
        v.version!==1||v.kind!=="packed"||v.verified!==true||!(v.output instanceof ArrayBuffer)||
        !int(v.outputSize,22,OUT)||v.output.byteLength!==v.outputSize||!shaOK(v.outputSha256)||
        !Array.isArray(snap)||!int(snap.length,2,COUNT)||!Array.isArray(hashes)||hashes.length!==snap.length||
        !Array.isArray(v.members)||v.members.length!==snap.length)return false;
    if(!snap.every(x=>x&&nameOK(x.name)&&int(x.size,0,FILE))||new Set(snap.map(x=>x.name.toLowerCase())).size!==snap.length||!hashes.every(shaOK))return false;
    const inputBytes=snap.reduce((n,x)=>n+x.size,0);
    if(inputBytes>TOTAL||v.inputBytes!==inputBytes)return false;
    const localSize=snap.reduce((n,x)=>n+30+x.name.length+x.size,0),centralSize=snap.reduce((n,x)=>n+46+x.name.length,0);
    if(v.centralOffset!==localSize||v.centralSize!==centralSize||v.outputSize!==localSize+centralSize+22)return false;
    const b=new Uint8Array(v.output),d=new DataView(v.output),u16=p=>d.getUint16(p,true),u32=p=>d.getUint32(p,true);
    const nameAt=(p,s)=>{for(let i=0;i<s.length;i++)if(b[p+i]!==s.charCodeAt(i))return false;return true;};
    try{
        let local=0,central=localSize;
        for(let i=0;i<snap.length;i++){
            const src=snap[i],m=v.members[i],n=src.name.length,size=src.size,at=local,data=at+30+n,end=data+size,c=central;
            if(!keys(m,"name,size,crc32,sha256,localOffset,dataOffset")||m.name!==src.name||m.size!==size||m.sha256!==hashes[i]||
               !crcOK(m.crc32)||m.localOffset!==at||m.dataOffset!==data||end>localSize||c+46+n>v.outputSize-22)return false;
            const crc=crc32(b.subarray(data,end));
            if(m.crc32!==crcText(crc)||u32(at)!==0x04034b50||u16(at+4)!==20||u16(at+6)!==0||u16(at+8)!==0||
               u16(at+10)!==0||u16(at+12)!==33||u32(at+14)!==crc||u32(at+18)!==size||u32(at+22)!==size||
               u16(at+26)!==n||u16(at+28)!==0||!nameAt(at+30,src.name))return false;
            if(u32(c)!==0x02014b50||u16(c+4)!==20||u16(c+6)!==20||u16(c+8)!==0||u16(c+10)!==0||
               u16(c+12)!==0||u16(c+14)!==33||u32(c+16)!==crc||u32(c+20)!==size||u32(c+24)!==size||
               u16(c+28)!==n||u16(c+30)!==0||u16(c+32)!==0||u16(c+34)!==0||u16(c+36)!==0||u32(c+38)!==0||
               u32(c+42)!==at||!nameAt(c+46,src.name))return false;
            local=end;central=c+46+n;
        }
        return local===localSize&&central===localSize+centralSize&&central+22===b.length&&
           u32(central)===0x06054b50&&u16(central+4)===0&&u16(central+6)===0&&u16(central+8)===snap.length&&
           u16(central+10)===snap.length&&u32(central+12)===centralSize&&u32(central+16)===localSize&&u16(central+20)===0;
    }catch{return false;}
}
function open(attached=null){
    if(active||document.querySelector("dialog[open]")||!scope()||attached&&(!attachedSelection(attached)||
        attached.length!==selectedFiles.length||attached.some((f,i)=>f!==selectedFiles[i])))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,draftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;
    d.className="ws-dialog table-device-dialog table-dedup-dialog zip-pack-dialog";d.setAttribute("aria-label","Create ZIP on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0,files=attached?[...attached]:[],mode=attached?"attached":"picker";
    const title=el("header",null,d);el("strong","Create ZIP on device",title);button("×",title,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Package only the explicitly selected local files, unchanged, into one reviewed ZIP. Nothing is uploaded, sent to a model, opened, extracted, or added to the chat. Your original files and chat draft stay unchanged.",d);
    el("small","2–8 distinct TXT, MD, CSV, TSV, PDF, PNG, JPG/JPEG, WebP, DOCX, XLSX or PPTX files, 4 MiB each and 8 MiB total. Portable flat ASCII names up to 96 characters, no duplicate names ignoring case, two consecutive dots, paths, hidden or reserved device names, trailing dot/space. Empty files are allowed in this private picker. ZIP is stored without compression, password or encryption; no original timestamps or paths are added. Extension checks do not validate the contents: copied exactly as provided, not scanned or sanitized. Open only trusted files.",d);
    const label=el("label","Choose 2–8 local files",d),picker=el("input",null,label);picker.type="file";picker.multiple=true;picker.accept=".txt,.md,.csv,.tsv,.pdf,.png,.jpg,.jpeg,.webp,.docx,.xlsx,.pptx";picker.setAttribute("aria-label","Choose 2–8 local files");
    const list=el("ol",null,d);list.setAttribute("aria-label","Selected ZIP members in order");
    const status=el("p",attached?"Review the selected member order, then Create ZIP.":"Choose 2–8 local files to package.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const nav=el("nav",null,d),start=button("Create ZIP",nav,()=>void run());start.className="ws-primary";button("Cancel",nav,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified private ZIP",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download ZIP",exports,()=>void finish());download.className="ws-primary";
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===draftFiles.length&&draftFiles.every((f,i)=>f===selectedFiles[i]);
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function revoke(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=0;}if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}}
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("ZIP packaging stopped."));}}
    function clear(){if(reviewed)wipe(reviewed.data.output);reviewed=null;revoke();summary.textContent="";details.replaceChildren();preview.replaceChildren();result.hidden=true;download.disabled=true;}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();picker.value="";files=[];list.replaceChildren();
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    }
    d.addEventListener("close",cleanup,{once:true});
    function redraw(){
        list.replaceChildren();
        for(const f of files){const row=el("li",null,list);el("strong",f.name,row);el("small"," · "+f.size+" bytes",row);}
    }
    function selectionCurrent(){
        return selection(files)&&(mode==="attached"?picker.files.length===0&&attachedSelection(files):
            picker.files.length===files.length&&files.every((f,i)=>f===picker.files[i]));
    }
    function state(value){
        busy=value;picker.disabled=value;start.disabled=value||!selectionCurrent();download.disabled=value||!reviewed;redraw();
    }
    picker.addEventListener("change",()=>{
        if(!visible())return;
        revision++;clear();mode="picker";const next=[...picker.files];
        if(!selection(next)){files=[];picker.value="";status.textContent="Choose 2–8 distinct allowed local names and files within the size limit. No copy made.";}
        else{files=next;status.textContent="Review the member order, then Create ZIP.";}
        if(!busy)state(false);else status.textContent="Source selection changed. Create again.";
    });
    function snapshot(){
        if(!selectionCurrent())throw Error("Choose 2–8 distinct local files within the ZIP limits.");
        return {revision,mode,items:files.map(f=>({file:f,name:f.name,size:f.size,mtime:f.lastModified}))};
    }
    function same(snap){
        return visible()&&revision===snap.revision&&mode===snap.mode&&selectionCurrent()&&files.length===snap.items.length&&
            snap.items.every((x,i)=>{const f=files[i];return f===x.file&&f.name===x.name&&f.size===x.size&&f.lastModified===x.mtime;});
    }
    function requireSame(snap){if(!same(snap))throw Error("The source selection or workspace changed. Create again.");}
    async function confirmSession(snap){
        requireSame(snap);const abort=new AbortController(),signal=controller.signal,stop=()=>abort.abort(),deadline=performance.now()+SOURCE_MS;
        signal.addEventListener("abort",stop,{once:true});if(signal.aborted)stop();const timer=setTimeout(stop,SOURCE_MS);
        try{
            const response=await workspaceFetch("/api/session",{method:"GET",cache:"no-store",mode:"same-origin",credentials:"same-origin",redirect:"error",signal:abort.signal});
            if(!response.ok||(await response.json())?.ok!==true||performance.now()>deadline)throw Error("The current workspace could not be confirmed.");requireSame(snap);
        }finally{clearTimeout(timer);signal.removeEventListener("abort",stop);}
    }
    function timeLeft(deadline){return Math.min(SOURCE_MS,Math.floor(deadline-performance.now()));}
    function readHash(file,keep,deadline){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal,reader=new FileReader(),end=Math.min(deadline,performance.now()+SOURCE_MS);let done=false,held=null,timer=0;
            const finish=(error,sha256)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);
                if(!error&&performance.now()>end)error=Error("Selected ZIP source phase timed out.");
                const bytes=!error&&keep?held:null;if(!bytes)wipe(held);held=null;error?reject(error):resolve({sha256,bytes});};
            const stop=()=>{finish(Error("Selected ZIP file read or digest stopped/timed out."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});const ms=timeLeft(deadline);if(signal.aborted||ms<=0){stop();return;}timer=setTimeout(stop,ms);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("Selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected file."));}};
            reader.onerror=()=>finish(Error("Could not read the selected file."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function hash(bytes,deadline){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal,end=Math.min(deadline,performance.now()+SOURCE_MS);let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);
                if(!error&&performance.now()>end)error=Error("ZIP verification phase timed out.");error?reject(error):resolve(value);};
            const stop=()=>finish(Error("ZIP verification stopped/timed out."));
            signal.addEventListener("abort",stop,{once:true});const ms=timeLeft(deadline);if(signal.aborted||ms<=0){stop();return;}timer=setTimeout(stop,ms);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify ZIP bytes.")));}catch{finish(Error("Could not verify ZIP bytes."));}
        });
    }
    async function verifySources(snap,hashes){
        const deadline=performance.now()+PHASE_MS;
        for(let i=0;i<snap.items.length;i++){requireSame(snap);const r=await readHash(snap.items[i].file,false,deadline);requireSame(snap);
            if(r.sha256!==hashes[i])throw Error("A selected source file changed. Create again.");}
    }
    async function verifyOutput(data,snap,hashes){
        requireSame(snap);const deadline=performance.now()+PHASE_MS;
        if(!resultOK(data,snap.items,hashes))throw Error("Invalid ZIP layout or original member metadata.");
        const digest=await hash(data.output,deadline);requireSame(snap);
        if(digest!==data.outputSha256)throw Error("Generated ZIP integrity mismatch.");
        for(let i=0;i<data.members.length;i++){
            requireSame(snap);const m=data.members[i],member=await hash(new Uint8Array(data.output,m.dataOffset,m.size),deadline);requireSame(snap);
            if(member!==hashes[i])throw Error("A generated member no longer matches its exact source.");
        }
    }
    function job(snap,buffers){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;const deadline=performance.now()+JOB_MS;
            const timer=setTimeout(()=>finish(Error("ZIP packaging exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;
                if(!error&&performance.now()>deadline){if(data)wipe(data.output);data=null;error=Error("ZIP packaging exceeded its time limit.");}
                if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=err=>finish(err);worker.onerror=()=>finish(Error("Verified local ZIP worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid ZIP worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.action==="pack")finish(null,v.data);
                else{wipe(v?.data?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"ZIP packaging failed."));}};
            try{worker.postMessage({id:1,action:"pack",files:snap.items.map((x,i)=>({name:x.name,buffer:buffers[i]}))},buffers);}
            catch(error){finish(error);}
        });
    }
    function present(data,snap,hashes){
        // Final authenticated session/actual selection already checked;
        // no asynchronous step before revealing verified metadata.
        const r={data,snap,hashes};reviewed=r;
        summary.textContent=data.members.length+" files · "+data.inputBytes+" original bytes → "+data.outputSize+" ZIP bytes. Exact stored bytes verified; no compression.";
        el("p","ZIP SHA-256: "+data.outputSha256,details);
        el("small","Member names and order are exact. Neutral timestamp 1980-01-01; no original file paths, timestamps, encryption or extra ZIP metadata. Contents were not opened or scanned.",details);
        const scroll=el("div",null,preview);scroll.className="table-device-scroll table-dedup-scroll";scroll.tabIndex=0;scroll.setAttribute("aria-label","Verified ZIP member metadata");
        const table=el("table",null,scroll),head=el("tr",null,el("thead",null,table)),body=el("tbody",null,table);
        for(const h of ["Order","Original filename","Bytes","CRC32","SHA-256"])el("th",h,head).scope="col";
        data.members.forEach((m,i)=>{const row=el("tr",null,body);for(const v of [String(i+1),m.name,String(m.size),m.crc32,m.sha256])el("td",v,row);});
        result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading local files…";
        const buffers=[];let data=null;
        try{
            const snap=snapshot();await confirmSession(snap);requireSame(snap);
            const hashes=[],deadline=performance.now()+PHASE_MS;
            for(const item of snap.items){requireSame(snap);const r=await readHash(item.file,true,deadline);buffers.push(r.bytes);hashes.push(r.sha256);requireSame(snap);}
            status.textContent="Building and verifying the exact stored ZIP…";
            data=await job(snap,buffers);requireSame(snap);await verifyOutput(data,snap,hashes);await verifySources(snap,hashes);await confirmSession(snap);requireSame(snap);
            present(data,snap,hashes);data=null;status.textContent="Review every member name, size and checksum. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No ZIP downloaded; your draft is retained.";}}
        finally{for(const b of buffers)wipe(b);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking every source and the reviewed ZIP…";
        try{
            requireSame(r.snap);await verifySources(r.snap,r.hashes);await verifyOutput(r.data,r.snap,r.hashes);await confirmSession(r.snap);requireSame(r.snap);
            if(reviewed!==r||!visible())return;
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:"application/zip"}));
            const a=el("a",null,d);a.href=blobURL;a.download="local-files.zip";a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed ZIP downloaded. Original files and chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No ZIP downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(attached?start:picker).focus();
    if(attached)void run();
    return true;
}
})();
