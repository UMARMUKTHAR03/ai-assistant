/* Private literal TXT/MD -> generated-only editable DOCX review.
   Local source stays on device; no model, upload, Markdown rendering or automatic send. */
(()=>{
"use strict";
const URL_PATH="/docx-device/2.0.1-1ee8648a570a-0e27a928cb68/text-docx-3ecc51c98170.js",CAP=262144,OUTPUT=2097152,SOURCE_MS=10000,JOB_MS=20000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet();
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const format=name=>safeName(name)?(/\.txt$/i.test(name)?"txt":/\.md$/i.test(name)?"md":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=CAP&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=(requested,files)=>Array.isArray(files)&&files.length===1&&local(files[0])&&files[0].size<=ATTACHMENT_UPLOAD_BYTES&&localSelections.has(files[0])&&(requested==="any"||format(files[0].name)===requested);
window.noteTextDocxLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof TextDecoder==="function"&&typeof WritableStream==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;
function intent(raw){
    if(typeof raw!=="string"||raw.length>160||/[\r\n]/.test(raw))return null;
    const t=raw.trim().toLowerCase().replace(/^please +/,"").replace(/[.!]$/,"");
    const en=/^(?:convert|turn|save|export) (?:this |the |attached )?(txt|md|markdown|text)( file)? (?:to|into|as) (?:an? )?(?:docx|word(?: document| file)?)(?: on (?:this|my) device)?$/.exec(t);
    // “Save this text as Word” can refer to a generated chat answer. Only
    // claim ambiguous prose nouns when the user explicitly names a file.
    if(en)return ["text","markdown"].includes(en[1])&&!en[2]?null:en[1]==="text"?"any":en[1]==="markdown"?"md":en[1];
    const ta=/^இந்த (txt|md|markdown) கோப்பை (?:docx|word) ஆக மாற்று$/.exec(t);if(ta)return ta[1]==="markdown"?"md":ta[1];
    return null;
}
window.textDocxAllowed=scope;
window.textDocxSelection=files=>scope()&&attached("any",files);
window.textDocxDraftRoute=(raw,files)=>{const type=intent(raw);if(!type||!scope()||!Array.isArray(files))return null;return attached(type,files)?"convert":!files.length?"missing":"refuse";};
window.routeDeviceTextDocx=(raw,files)=>{
    const type=intent(raw);if(!type)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(!scope()||files.length&&!attached(type,files)){showTurnStatus("Choose one local TXT or Markdown up to 256 KiB for literal Word conversion in an ordinary signed-in General chat. No file or chat sent; your draft is retained.",true);return true;}
    if(!open(files[0]||null,type))showTurnStatus("Private Word conversion unavailable. No file or chat sent; your draft is retained.",true);return true;
};
const el=(tag,text,parent)=>{const node=document.createElement(tag);if(text!==null)node.textContent=text;parent?.append(node);return node;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const literal=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
function resultOK(v,snap,hash){
    if(!v||v.kind!=="converted"||v.verified!==true||v.sourceType!==snap.type||v.sourceSize!==snap.size||v.sourceSha256!==hash||!validSHA(v.outputSha256)||
       typeof v.bom!=="boolean"||!["none","LF","CRLF"].includes(v.lineEnding)||typeof v.finalNewline!=="boolean"||
       !Number.isSafeInteger(v.paragraphs)||v.paragraphs<1||v.paragraphs>1000||!Array.isArray(v.lines)||v.lines.length!==v.paragraphs||
       !Number.isSafeInteger(v.tabs)||v.tabs<0||v.tabs>16000||!(v.output instanceof ArrayBuffer)||v.output.byteLength<22||v.output.byteLength>OUTPUT||v.output.byteLength!==v.outputSize)return false;
    if(v.lineEnding==="none"&&(v.paragraphs!==1||v.finalNewline)||v.lineEnding!=="none"&&v.paragraphs<2||v.finalNewline!==(v.paragraphs>1&&v.lines.at(-1)===""))return false;
    let units=v.paragraphs-1,tabs=0,nonblank=false;
    for(const line of v.lines){
        if(typeof line!=="string"||line.length>4096||/[\r\n\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\uD800-\uDFFF\ufffe\uffff]/u.test(line))return false;
        units+=line.length;tabs+=(line.match(/\t/g)||[]).length;nonblank ||= /[^\s\p{Cf}]/u.test(line);
        if(units>100000||tabs>16000)return false;
    }
    if(!nonblank||tabs!==v.tabs)return false;
    const b=new DataView(v.output);return b.getUint32(0,true)===0x04034b50&&b.getUint32(v.outputSize-22,true)===0x06054b50&&b.getUint16(v.outputSize-12,true)===3;
}
function open(fixed=null,requested="any"){
    if(active||!scope()||!["any","txt","md"].includes(requested)||fixed&&(!attached(requested,[fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog text-docx-dialog";d.setAttribute("aria-label","Create Word from text on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;
    const heading=el("header",null,d);el("strong","Create Word from text on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Create a new editable Word DOCX whose main-body paragraphs preserve your literal UTF-8 text, spaces, tabs and blank lines. Markdown syntax remains literal; no rich Markdown, links, styling, model, upload or original change.",d);
    el("small","UTF-8 TXT/MD only, 256 KiB source, up to 100,000 UTF-16 characters, 1,000 logical paragraphs including blank and final blank, 4,096 per line, 16,000 tabs, 2 MiB generated DOCX. LF/CRLF become paragraph breaks; original ending/BOM disclosed. Bare CR, mixed endings, unsupported character, malformed, empty or over-limit input refused. No page layout guarantee.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){
        const label=el("label","Choose local TXT or Markdown",source);picker=el("input",null,label);picker.type="file";picker.accept=requested==="txt"?".txt,text/plain":requested==="md"?".md,text/markdown":".txt,.md,text/plain,text/markdown";picker.setAttribute("aria-label","Choose local TXT or Markdown");
    }
    const status=el("p","Choose the source and Create DOCX to review literal paragraphs.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Create DOCX",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified literal-text DOCX",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download DOCX",exports,()=>void finish());download.className="ws-primary";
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
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=matches(selected())?"Review the selected local source, then Create DOCX.":"Choose a supported nonempty TXT or Markdown within 256 KiB.";if(!busy)state(false);}});
    function snapshot(){
        const f=selected();if(!matches(f))throw Error("Choose a supported local TXT or Markdown within 256 KiB.");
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
            const stop=()=>{finish(Error("Selected text read or digest stopped/timed out. Retry the selection."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected text."));}};
            reader.onerror=()=>finish(Error("Could not read the selected text."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function hash(bytes){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error("Word document verification stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the Word document.")));}catch{finish(Error("Could not verify the Word document."));}
        });
    }
    async function verifySource(snap,sha256){requireSame(snap);const v=await readHash(snap.file);requireSame(snap);if(v.sha256!==sha256)throw Error("The selected text changed. Convert again.");}
    async function verifyOutput(data,snap){requireSame(snap);const value=await hash(data.output);requireSame(snap);if(value!==data.outputSha256)throw Error("Generated Word document integrity mismatch.");}
    function job(type,buffer){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Word conversion exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local Word worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind==="converted")finish(null,v);else{wipe(v?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Word conversion failed."));}};
            try{worker.postMessage({id:1,action:"convert",type,buffer},[buffer]);}catch(error){finish(error);}
        });
    }
    function present(data,snap,sha256){
        // All awaited output/source/session verification is complete. No
        // asynchronous gap between the final authenticated check and review.
        reviewed={data,snap,sha256};
        summary.textContent=data.paragraphs+" ordered literal paragraphs · "+data.tabs+" tabs · "+data.outputSize+" bytes. Complete stored text re-read and verified. No styling, type inference or Markdown rendering.";
        el("p","Source: "+literal(snap.name)+" · "+data.sourceSize+" bytes · SHA-256 "+data.sourceSha256,details);
        el("small",(data.bom?"UTF-8 BOM omitted from document body":"UTF-8 no BOM")+" · "+data.lineEnding+" · "+(data.finalNewline?"final newline preserved as blank final paragraph":"no final newline")+" · line endings represented by Word paragraphs",details);
        el("p","Document SHA-256: "+data.outputSha256,details);
        el("small","Literal review of every paragraph; quotes expose empty text/leading/trailing spaces, tabs and invisible controls. The document stores the exact text, not these review escapes.",preview);
        const controls=el("nav",null,preview),prev=button("Previous paragraphs",controls,()=>paint(page-1)),label=el("span","",controls),next=button("Next paragraphs",controls,()=>paint(page+1));
        const rows=el("div",null,preview);rows.className="text-docx-preview";rows.tabIndex=0;rows.setAttribute("aria-label","Literal Word paragraphs");
        let page=0;const count=10,total=Math.ceil(data.lines.length/count);
        function paint(index){
            if(!visible()||reviewed?.data!==data||!Number.isInteger(index)||index<0||index>=total)return;
            page=index;rows.replaceChildren();const start=page*count,end=Math.min(data.lines.length,start+count);
            for(let i=start;i<end;i++){const line=el("div",null,rows);el("small","Paragraph "+(i+1),line);el("pre",literal(data.lines[i]),line);}
            label.textContent=(start+1)+"–"+end+" of "+data.lines.length;prev.disabled=page===0;next.disabled=page===total-1;
        }
        paint(0);result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading selected local table…";
        let buffer=null,data=null;
        try{
            const snap=snapshot();await confirmSession(snap);requireSame(snap);
            const v=await readHash(snap.file,true);buffer=v.bytes;requireSame(snap);
            status.textContent="Creating literal Word paragraphs and verifying every character…";
            data=await job(snap.type,buffer);requireSame(snap);
            if(!resultOK(data,snap,v.sha256))throw Error("Invalid verified Word result.");
            await verifyOutput(data,snap);await verifySource(snap,v.sha256);await confirmSession(snap);requireSame(snap);
            present(data,snap,v.sha256);data=null;status.textContent="Review the literal Word paragraphs. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No Word document downloaded; your draft is retained.";}}
        finally{wipe(buffer);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking the original source and current workspace…";
        try{
            requireSame(r.snap);await verifySource(r.snap,r.sha256);await verifyOutput(r.data,r.snap);await confirmSession(r.snap);requireSame(r.snap);
            if(reviewed!==r||!visible())return;
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}));
            const a=el("a",null,d);a.href=blobURL;a.download="text-document.docx";a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed DOCX downloaded. Original text and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No Word document downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||start).focus();return true;
}
window.openTextDocxDevice=open;
})();
