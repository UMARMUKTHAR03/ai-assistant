/* Private exact-case literal document search with source citations.
   No model, index/history, upload, semantic answer, Add or automatic send. */
(()=>{
"use strict";
const URL_PATH="/docx-device/2.0.1-1ee8648a570a-0e27a928cb68/literal-search-fdf641004d15.js",PDF_URL="/pdf-device/6.5.438-5fe8d736c550-cae1f57642f8/literal-search-09509b128641.mjs",TEXT_CAP=262144,WORD_CAP=2097152,PDF_CAP=5*1024*1024,SOURCE_MS=10000,JOB_MS=15000,PDF_JOB_MS=20000;
const PDF_ERRORS={resource:"The verified PDF tools are unavailable or incomplete.",not_pdf:"Choose a supported PDF with a valid header and end marker.",encrypted:"Encrypted or password-protected PDFs are not supported.",range:"Choose a supported complete PDF of at most 20 pages.",unsupported:"The PDF could not be completely extracted within the existing text/complexity limits.",no_text:"No selectable text found in the PDF. Scanned/image-only pages require OCR, which is not available here."};
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet();
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const format=name=>safeName(name)?(/\.txt$/i.test(name)?"txt":/\.md$/i.test(name)?"md":/\.docx$/i.test(name)?"docx":/\.pdf$/i.test(name)?"pdf":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=(format(f.name)==="pdf"?Math.min(PDF_CAP,ATTACHMENT_UPLOAD_BYTES):format(f.name)==="docx"?WORD_CAP:TEXT_CAP)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=files=>Array.isArray(files)&&files.length===1&&local(files[0])&&files[0].size<=ATTACHMENT_UPLOAD_BYTES&&localSelections.has(files[0]);
window.noteDocumentSearchLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof TextDecoder==="function"&&typeof TextEncoder==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;
function queryOK(s){
    if(typeof s!=="string"||s.length<1||s.length>160)return false;
    for(const ch of s){const n=ch.codePointAt(0);if(n<32||n>=127&&n<=159||n>=0xd800&&n<=0xdfff||n>=0xfdd0&&n<=0xfdef||(n&0xffff)>=0xfffe||n===0x2028||n===0x2029||n===34)return false;}
    return true;
}
function intent(raw,files){
    if(typeof raw!=="string")return null;const t=raw.trim();
    // Broad whitespace detection for refusal only. A generic query such
    // as Find hotels or Find "foo" online stays in its ordinary route.
    const selected=Array.isArray(files)&&files.some(f=>typeof f?.name==="string"&&/\.(txt|md|docx|docm|doc|pdf)$/i.test(f.name));
    const selectedPdf=Array.isArray(files)&&files.some(f=>typeof f?.name==="string"&&/\.pdf$/i.test(f.name));
    const candidate=/^(?:please\s+)?find(?:\s|$)/i.test(t)&&(/\bin\s+this\s+document\b/i.test(t)||
        selected&&/^(?:please\s+)?find\s+"[^"]*"(?:[.!]?\s*$|\s+in\s+(?:(?:this|the)\s+)?(?:attached\s+)?document\b)/i.test(t)||
        selectedPdf&&/^(?:please\s+)?find\s+"[^"]*"\s+in\s+(?:(?:this|the)\s+)?(?:attached\s+)?pdf\b/i.test(t))||
        /^இந்த\s+ஆவணத்தில்(?:\s|$)/u.test(t)&&/தேடு|என்பதை/u.test(t);
    if(!candidate)return null;
    if(t.length>260||/[\r\n]/.test(t))return {invalid:true};
    const en=/^(?:please +)?find "([^"]+)" in this document[.!]?$/i.exec(t);
    const ta=/^இந்த ஆவணத்தில் "([^"]+)" என்பதைத் தேடு[.!]?$/u.exec(t);
    const query=en?.[1]??ta?.[1];
    return queryOK(query)?{query}:{invalid:true};
}
window.documentSearchAllowed=scope;
window.documentSearchDraftRoute=(raw,files)=>{const c=intent(raw,files);if(!c||!scope()||!Array.isArray(files))return null;return c.invalid?"refuse":attached(files)?"search":files.length?"refuse":"missing";};
window.routeDeviceDocumentSearch=(raw,files)=>{
    const c=intent(raw,files);if(!c)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(c.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(files)){showTurnStatus('Use Find "cancellation fee" in this document, with one local TXT/Markdown up to 256 KiB, supported DOCX up to 2 MiB, or complete selectable-text PDF up to 5 MiB and 20 pages (existing attachment limit applies). Older and macro-enabled Word are not supported. No file or chat sent; your draft is retained.',true);return true;}
    if(!open(files[0]||null,c.query))showTurnStatus("Private literal search unavailable. No file or chat sent; your draft is retained.",true);return true;
};
const el=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==null)n.textContent=text;parent?.append(n);return n;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const keys=(v,names)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===names.split(",").sort().join(",");
const int=(n,min,max)=>Number.isSafeInteger(n)&&n>=min&&n<=max;
const wellFormed=s=>typeof s==="string"&&Array.from(s).every(ch=>{const n=ch.codePointAt(0);return n<0xd800||n>0xdfff;});
const visibleText=s=>s.replace(/\\/g,"\\\\").replace(/\t/g,"\\t").replace(/\r/g,"\\r").replace(/\n/g,"\\n")
    .replace(/[\p{Cc}\p{Cf}\p{Zs}\p{Zl}\p{Zp}]/gu,c=>c===" "||c==="\u200c"||c==="\u200d"?c:c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
const literal=s=>'"'+visibleText(s).replace(/"/g,'\\"')+'"';
function locationKey(l,r,c){
    if(c.kind==="lines")return keys(l,"kind,line")&&l.kind==="line"&&l.line===r?[l.line]:null;
    if(c.kind==="pages")return keys(l,"kind,page")&&l.kind==="page"&&l.page===r?[l.page]:null;
    if(l?.kind==="paragraph"&&keys(l,"kind,block,paragraph")&&int(l.block,1,c.blocks)&&int(l.paragraph,1,c.bodyParagraphs))return [l.block,0,0,l.paragraph];
    if(l?.kind==="table-cell"&&keys(l,"kind,block,table,row,column,cellParagraph")&&int(l.block,1,c.blocks)&&int(l.table,1,c.tables)&&int(l.row,1,100)&&int(l.column,1,20)&&int(l.cellParagraph,1,c.records))return [l.block,l.row,l.column,l.cellParagraph];
    return null;
}
function compareKey(a,b){for(let i=0;i<a.length;i++){if(a[i]!==b[i])return a[i]-b[i];}return 0;}
function resultOK(v,snap,digest,query){
    if(!keys(v,"version,kind,verified,sourceType,sourceSize,sourceSha256,query,corpus,total,hits")||v.version!==1||v.kind!=="literal-search"||v.verified!==true||
       v.sourceType!==snap.type||v.sourceSize!==snap.size||v.sourceSha256!==digest||v.query!==query||!queryOK(query))return false;
    const c=v.corpus;
    if(!c||!int(c.records,1,1000)||!int(c.utf16Units,1,100000)||!int(c.utf8Bytes,c.utf16Units,262144))return false;
    if(snap.type==="pdf"){
        if(!keys(c,"kind,records,utf16Units,utf8Bytes,searchedPages,budgetUnits,pages")||c.kind!=="pages"||!int(c.records,1,20)||
           !int(c.searchedPages,1,c.records)||!int(c.budgetUnits,1,16000)||!Array.isArray(c.pages)||c.pages.length!==c.records)return false;
        let units=0,bytes=0,searched=0,budget=0;
        for(let i=0;i<c.pages.length;i++){
            const p=c.pages[i],label=(i?2:0)+`[Page ${i+1}]\n`.length;
            if(!keys(p,"page,utf16Units,utf8Bytes,hasText")||p.page!==i+1||!int(p.utf16Units,0,16000)||!int(p.utf8Bytes,p.utf16Units,3*p.utf16Units)||
               typeof p.hasText!=="boolean"||p.hasText&&!p.utf16Units||budget+label+64>16000)return false;
            budget+=label+p.utf16Units;if(budget>=16000)return false;
            if(p.hasText){searched++;units+=p.utf16Units;bytes+=p.utf8Bytes;}
            else budget+='[No selectable text on this page.]'.length;
            if(budget>16000)return false;
        }
        if(searched!==c.searchedPages||units!==c.utf16Units||bytes!==c.utf8Bytes||budget!==c.budgetUnits)return false;
    }else if(snap.type==="docx"){
        if(!keys(c,"kind,records,utf16Units,utf8Bytes,blocks,bodyParagraphs,paragraphs,tables,cells")||c.kind!=="word"||!int(c.blocks,1,1100)||!int(c.bodyParagraphs,0,c.records)||
           c.paragraphs!==c.records||!int(c.tables,0,100)||!int(c.cells,0,2000)||c.blocks!==c.bodyParagraphs+c.tables||c.cells<c.tables||!c.tables&&c.cells!==0||c.bodyParagraphs+c.cells>c.records)return false;
    }else{
        if(!keys(c,"kind,records,utf16Units,utf8Bytes,bom,lineEnding,finalNewline,lineCount")||c.kind!=="lines"||typeof c.bom!=="boolean"||typeof c.finalNewline!=="boolean"||
           !["none","LF","CRLF"].includes(c.lineEnding)||(c.lineEnding==="none")!==(c.records===1)||c.finalNewline&&c.records<2||c.lineCount!==c.records)return false;
        const reconstructedBytes=c.utf8Bytes+(c.bom?3:0)+(c.records-1)*(c.lineEnding==="CRLF"?2:1);
        if(reconstructedBytes!==snap.size)return false;
    }
    if(!int(v.total,0,Math.floor(c.utf16Units/query.length))||!Array.isArray(v.hits)||v.hits.length!==Math.min(v.total,50))return false;
    let prev=null,prevKey=null;
    for(const h of v.hits){
        if(!keys(h,"record,location,recordLength,start,end,snippetStart,snippetEnd,before,match,after")||!int(h.record,1,c.records)||!int(h.recordLength,query.length,c.kind==="pages"?16000:c.kind==="lines"?4096:100000)||
           !int(h.start,0,h.recordLength-query.length)||h.end!==h.start+query.length||h.match!==query||!wellFormed(h.before)||!wellFormed(h.after)||
           h.before.length>100||h.after.length>100||h.snippetStart!==h.start-h.before.length||h.snippetEnd!==h.end+h.after.length||h.snippetStart<0||h.snippetEnd>h.recordLength||
           h.before.length<Math.max(0,Math.min(100,h.start)-1)||h.after.length<Math.max(0,Math.min(100,h.recordLength-h.end)-1))return false;
        const k=locationKey(h.location,h.record,c);if(!k)return false;
        if(c.kind==="pages"&&(!c.pages[h.record-1].hasText||h.recordLength!==c.pages[h.record-1].utf16Units))return false;
        if(prev&&(h.record<prev.record||h.record===prev.record&&(compareKey(k,prevKey)!==0||JSON.stringify(h.location)!==JSON.stringify(prev.location)||h.start<prev.end||h.recordLength!==prev.recordLength)||h.record>prev.record&&compareKey(k,prevKey)<=0))return false;
        if(prev&&c.kind==="word"&&h.location.block===prev.location.block&&h.record!==prev.record&&
           (h.location.kind!=="table-cell"||prev.location.kind!=="table-cell"||h.location.table!==prev.location.table))return false;
        prev=h;prevKey=k;
    }
    return new TextEncoder().encode(JSON.stringify(v)).byteLength<=262144;
}
function address(l){
    if(l.kind==="line")return "Line "+l.line;
    if(l.kind==="page")return "Physical PDF page "+l.page;
    if(l.kind==="paragraph")return "Stored Word block "+l.block+" · body paragraph "+l.paragraph;
    return "Stored Word block "+l.block+" · table "+l.table+" · row "+l.row+" · column "+l.column+" · cell paragraph "+l.cellParagraph;
}
function open(fixed,query){
    if(active||!scope()||!queryOK(query)||fixed&&(!attached([fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog document-search-dialog";d.setAttribute("aria-label","Find exact text on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null;
    const heading=el("header",null,d);el("strong","Find exact text on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Literal case-sensitive query: "+literal(query),d);
    el("small","One UTF-8 TXT/Markdown up to 256 KiB, supported DOCX up to 2 MiB, or complete selectable-text PDF up to 5 MiB (and current attachment limit), 20 pages and existing 16,000 UTF-16 extraction budget. TXT/Word: maximum 1,000 stored records and 100,000 UTF-16 text units. Exact non-overlapping matches within each stored record or physical PDF page extraction, not visual layout, OCR, regex, normalization, translation, semantic answer or cross-record/page match. First 50 matches shown with complete count and bounded context. PDF pages without selectable text are disclosed and not searched. No uploading, indexing, model or draft change.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){const label=el("label","Choose local document",source);picker=el("input",null,label);picker.type="file";picker.accept=".txt,.md,.docx,.pdf,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/pdf";picker.setAttribute("aria-label","Choose local document");}
    const status=el("p","Choose the source and Search to review exact citations.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Search document",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified literal search",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===originalDraftFiles.length&&originalDraftFiles.every((f,i)=>f===selectedFiles[i]);
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Document search stopped."));}}
    function clear(){reviewed=null;summary.textContent="";details.replaceChildren();preview.replaceChildren();result.hidden=true;}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();if(picker)picker.value="";
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    }
    d.addEventListener("close",cleanup,{once:true});
    const selected=()=>fixed||picker?.files[0]||null;
    function state(v){busy=v;start.disabled=v||!local(selected());if(picker)picker.disabled=v;}
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=local(selected())?"Selected local source. Search to review.":"Choose a supported nonempty local TXT, Markdown, DOCX or PDF within its limit.";if(!busy)state(false);}});
    function snapshot(){const f=selected();if(!local(f))throw Error("Choose a supported local document within its size limit.");return {revision,file:f,name:f.name,size:f.size,mtime:f.lastModified,type:format(f.name)};}
    function same(snap){const f=selected();return visible()&&revision===snap.revision&&f===snap.file&&f?.name===snap.name&&f.size===snap.size&&f.lastModified===snap.mtime&&format(f.name)===snap.type;}
    function requireSame(snap){if(!same(snap))throw Error("The source selection or workspace changed. Search again.");}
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
            const stop=()=>{finish(Error("Selected document read or digest stopped/timed out. Retry the selection."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected document."));}};
            reader.onerror=()=>finish(Error("Could not read the selected document."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    async function verifySource(snap,sha256){requireSame(snap);const v=await readHash(snap.file);requireSame(snap);if(v.sha256!==sha256)throw Error("The selected document changed. Search again.");}
    function job(type,buffer){
        return new Promise((resolve,reject)=>{
            worker=type==="pdf"?new Worker(PDF_URL,{type:"module"}):new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Document search exceeded its time limit.")),type==="pdf"?PDF_JOB_MS:JOB_MS);
            function finish(error,data){if(done)return;done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local document search worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.action==="search")finish(null,v.data);else finish(Error(type==="pdf"?(PDF_ERRORS[v?.code]||PDF_ERRORS.unsupported):typeof v?.message==="string"?v.message.slice(0,200):"Document search failed."));};
            try{worker.postMessage({id:1,action:"search",type,query,buffer},[buffer]);}catch(error){finish(error);}
        });
    }
    function present(data,snap){
        // Only after complete supported corpus scan, validated response,
        // original source reread/hash and final authenticated session. Zero
        // matches gets the same checks as a nonempty result, no async gap.
        reviewed=data;const c=data.corpus;
        summary.textContent=data.total+" exact literal matches across "+c.records+" verified "+(c.kind==="pages"?"physical PDF pages ("+c.searchedPages+" with selectable text searched)":c.kind==="lines"?"logical lines":"stored paragraphs")+" · showing "+data.hits.length+" of "+data.total+" in source order.";
        el("p","Source: "+literal(snap.name)+" · "+snap.size+" bytes · SHA-256 "+data.sourceSha256,details);
        if(c.kind==="pages"){
            const empty=c.pages.filter(p=>!p.hasText).map(p=>p.page);
            el("small","Complete selectable-text extraction: "+c.utf16Units+" searched UTF-16 text units, "+c.utf8Bytes+" UTF-8 text bytes. "+c.budgetUnits+" of 16000 existing extraction units reserved including synthetic labels and empty-page notices (not searched). Physical page indices, not printed page labels or visual layout. No OCR.",details);
            el("p",empty.length?"No selectable text on physical page(s) "+empty.join(", ")+" — these pages were not searched. Scanned/image-only content is not interpreted.":"All physical pages had selectable text. Image/visual content was not interpreted.",details);
        }else el("small","Complete supported corpus: "+c.utf16Units+" scanned UTF-16 text units, "+c.utf8Bytes+" UTF-8 text bytes (record separators excluded). "+(c.kind==="lines"?
            (c.bom?"Leading UTF-8 BOM excluded":"No UTF-8 BOM")+" · "+c.lineEnding+" · "+(c.finalNewline?"final newline includes terminal blank logical line":"no final newline"):
            c.blocks+" stored body blocks · "+c.bodyParagraphs+" body paragraphs · "+c.tables+" tables · "+c.cells+" cells. Not rendered page/layout."),details);
        if(!data.total)el("p",c.kind==="pages"?"No literal match in the complete verified selectable-text corpus. Pages without selectable text were not searched. This is not a visual or semantic answer.":"No literal match in the complete verified supported corpus. This is not a semantic answer.",preview);
        else{
            el("small","Each citation below names the exact source and 1-based stored address or physical PDF page index. Offsets are 0-based UTF-16 [start,end) within that record; snippets contain up to 100 context units on each side, without splitting surrogate pairs. Control characters are escaped for review; source text is literal, never a link.",preview);
            const rows=el("div",null,preview);rows.className="document-search-results";rows.setAttribute("aria-label","Exact citation matches");
            for(let i=0;i<data.hits.length;i++){
                const h=data.hits[i],row=el("article",null,rows);
                el("strong","Match "+(i+1)+" · "+address(h.location),row);
                el("small","Source "+literal(snap.name)+" · SHA-256 "+data.sourceSha256+" · record "+h.record+" · offsets ["+h.start+", "+h.end+")",row);
                const excerpt=el("pre",null,row);excerpt.setAttribute("aria-label","Literal source excerpt");
                if(h.snippetStart>0)el("span","…",excerpt);
                el("span",visibleText(h.before),excerpt);el("mark",visibleText(h.match),excerpt);el("span",visibleText(h.after),excerpt);
                if(h.snippetEnd<h.recordLength)el("span","…",excerpt);
            }
        }
        result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading selected local document…";
        let buffer=null;
        try{
            const snap=snapshot();await confirmSession(snap);requireSame(snap);
            const v=await readHash(snap.file,true);buffer=v.bytes;requireSame(snap);
            status.textContent="Verifying the entire supported corpus and scanning exact literal matches…";
            const data=await job(snap.type,buffer);requireSame(snap);
            if(!resultOK(data,snap,v.sha256,query))throw Error("Invalid verified literal search result.");
            await verifySource(snap,v.sha256);await confirmSession(snap);requireSame(snap);
            present(data,snap);status.textContent="Review exact source citations. Nothing uploaded, indexed or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No search result shown; your draft is retained.";}}
        finally{wipe(buffer);if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||start).focus();if(fixed)void run();return true;
}
})();
