/* Private two-file literal comparison. Source authority stays scoped to the
   current owner and chosen files; only explicit reviewed local downloads. */
(()=>{
"use strict";
const WORKER="/text-compare-device/f155816a32d1/worker.js",WORD_WORKER="/docx-device/2.0.1-1ee8648a570a-0e27a928cb68/worker.js",CAP=512*1024,WORD_CAP=2*1024*1024,MAX_REPORT=3*1024*1024,MS=10000,WORD_MS=15000,PAGE=100;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat");
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const nameOK=name=>safeName(name)&&/\.(txt|md)$/i.test(name);
const wordName=name=>safeName(name)&&/\.docx$/i.test(name);
const wordReady=()=>typeof DecompressionStream==="function"&&Boolean(window.docxCompareRecords);
const format=name=>nameOK(name)?"text":wordName(name)?"docx":null;
const boundedFile=(f,saved)=>{
    const mode=format(f?.name),limit=mode==="docx"?WORD_CAP:CAP;
    return Boolean(mode&&Number.isSafeInteger(f.size)&&f.size>=(mode==="docx"?1:0)&&f.size<=(saved&&mode==="docx"?Math.min(limit,ATTACHMENT_UPLOAD_BYTES):limit));
};
const allowed=()=>Boolean(window.fileEditCopyAllowed?.())&&!workspaceSessionBlocked&&typeof Worker==="function"&&Boolean(window.crypto?.subtle)&&typeof TextDecoder==="function";
const scope=()=>allowed()&&activeThreadId!=="__temp__"&&currentClockScope()&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.();
const savedOK=f=>Boolean(f&&["uploaded","generated"].includes(f.source)&&typeof f.id==="string"&&f.id.length>0&&f.id.length<=64&&boundedFile(f,true));
const localOK=f=>f instanceof File&&boundedFile(f,false);
const selectionMode=files=>{
    if(!Array.isArray(files)||files.length<1||files.length>2||!files.every(localOK)||files.length===2&&files[0]===files[1])return null;
    const mode=format(files[0].name);
    return files.every(f=>format(f.name)===mode)&&(mode!=="docx"||wordReady())?mode:null;
};
const key=f=>({source:f.source,id:f.id,name:f.name});
const sameRef=(a,b)=>a.source===b.source&&a.id===b.id;
const intentMode=raw=>{
    if(typeof raw!=="string"||raw.length>160||/[\r\n]/.test(raw))return null;
    const t=raw.trim().toLowerCase().replace(/^please +/,"").replace(/[.!]$/,"");
    if(/^(?:compare these two (?:word documents|docx files)(?: on (?:this|my) device)?|show changes between these two (?:word documents|docx files)|இந்த இரண்டு (?:word|docx) கோப்புகளை ஒப்பிடு)$/.test(t))return "docx";
    if(/^(?:compare these two text files(?: on (?:this|my) device)?|இந்த இரண்டு உரை கோப்புகளை ஒப்பிடு)$/.test(t))return "text";
    return /^(?:compare these two files(?: on (?:this|my) device)?|show changes between these two files|இந்த இரண்டு கோப்புகளை ஒப்பிடு)$/.test(t)?"any":null;
};
const intent=raw=>Boolean(intentMode(raw));
const pairOK=files=>Array.isArray(files)&&files.length===2&&Boolean(selectionMode(files));
const matches=(raw,files)=>{const mode=intentMode(raw);return Boolean(mode&&pairOK(files)&&(mode==="any"||selectionMode(files)===mode));};
window.textCompareName=nameOK;window.textCompareAllowed=scope;window.textCompareIntent=intent;window.textComparePair=pairOK;
window.textCompareMatches=matches;window.textCompareSelection=files=>Boolean(selectionMode(files));
window.textCompareSupported=f=>allowed()&&activeThreadId!=="__temp__"&&savedOK(f)&&(format(f.name)!=="docx"||wordReady());
window.routeDeviceTextCompare=(raw,files)=>{
    const mode=intentMode(raw);if(!mode)return false;
    if(!scope()||chat.hidden||!space.hidden||!matches(raw,files)){
        const word=mode==="docx"||files.some(f=>/\.(?:docx|docm|doc|pdf)$/i.test(f.name));
        const message=mode==="text"&&word?"This text-file command requires TXT/MD. For two supported DOCX files, use Compare these two Word documents. No file sent; your draft is retained.":
            word?"Choose exactly two supported DOCX files up to 2 MiB each, or use the separate TXT/MD comparison. Mixed types, PDF, older DOC and DOCM are not supported. No file sent; your draft is retained.":
            "Choose exactly two UTF-8 TXT or MD files up to 512 KiB each in an ordinary General chat, then compare on device. No file sent; your draft is retained.";
        showTurnStatus(message,true);return true;
    }
    open(null,files);return true;
};
const el=(tag,text,parent)=>{const e=document.createElement(tag);if(text!==null)e.textContent=text;parent?.append(e);return e;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
// Visible escaping for direction/format controls and whitespace boundaries.
// ZWJ/ZWNJ are retained for script shaping in the review; the JSON report
// escapes every Cf and non-ASCII separator losslessly (including supplementary surrogates).
const escapeFormats=(s,keepJoiners=false)=>s.replace(/[\p{Cf}\p{Zs}\p{Zl}\p{Zp}]/gu,c=>c===" "||keepJoiners&&/[\u200c\u200d]/u.test(c)?c:c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
const quoted=(s,keepJoiners=false)=>escapeFormats(JSON.stringify(s),keepJoiners);
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
function metaOK(meta,size){
    return meta&&meta.size===size&&validSHA(meta.sha256)&&typeof meta.bom==="boolean"&&["none","LF","CRLF"].includes(meta.lineEnding)&&typeof meta.finalNewline==="boolean"&&
           Number.isSafeInteger(meta.lineCount)&&meta.lineCount>=0&&meta.lineCount<=1500&&(!meta.finalNewline||meta.lineEnding!=="none");
}
function resultOK(v,snap){
    if(!v||!metaOK(v.original,snap[0].size)||!metaOK(v.revised,snap[1].size)||typeof v.byteIdentical!=="boolean"||!Array.isArray(v.rows)||v.rows.length>3000||!v.counts)return false;
    let old=0,next=0;const counts={equal:0,removed:0,added:0};
    for(const r of v.rows){
        if(!r||typeof r.text!=="string"||r.text.length>4096||/[\r\n]/.test(r.text)||!Object.hasOwn(counts,r.kind))return false;
        if(r.kind==="equal"){if(r.oldLine!==++old||r.newLine!==++next)return false;}
        else if(r.kind==="removed"){if(r.oldLine!==++old||r.newLine!==null)return false;}
        else if(r.oldLine!==null||r.newLine!==++next)return false;
        counts[r.kind]++;
    }
    return old===v.original.lineCount&&next===v.revised.lineCount&&Object.keys(counts).every(k=>counts[k]===v.counts[k])&&
        (!v.byteIdentical||v.original.size===v.revised.size&&v.original.sha256===v.revised.sha256&&!counts.added&&!counts.removed);
}
function makeReports(v,snap){
    const report={format:"chattpg-text-comparison-v1",original:{name:snap[0].name,...v.original},revised:{name:snap[1].name,...v.revised},byteIdentical:v.byteIdentical,
        counts:v.counts,algorithm:"Exact logical-line longest common subsequence; ties remove first. Replacements are remove/add, not semantic edits.",rows:v.rows};
    const meta=(label,m)=>label+": "+quoted(m.name)+" | "+m.size+" bytes | SHA-256 "+m.sha256+" | "+m.lineCount+" lines | BOM "+(m.bom?"yes":"no")+" | line endings "+m.lineEnding+" | final newline "+(m.finalNewline?"yes":"no");
    const lines=["ChatTPG private text comparison (not an executable patch)",meta("Original",report.original),meta("Revised",report.revised),
        "Bytes identical: "+(report.byteIdentical?"yes":"no"),"Unchanged: "+v.counts.equal+"; Removed: "+v.counts.removed+"; Added: "+v.counts.added,report.algorithm,
        "Each literal line is quoted; escape sequences disclose control/format characters and whitespace. Compare source metadata separately."];
    for(const r of report.rows)lines.push((r.kind==="equal"?"UNCHANGED":r.kind==="removed"?"REMOVED":"ADDED")+" | original "+(r.oldLine??"—")+" | revised "+(r.newLine??"—")+" | "+quoted(r.text));
    const txt=new Blob([lines.join("\n")+"\n"],{type:"text/plain;charset=utf-8"}),json=new Blob([escapeFormats(JSON.stringify(report))+"\n"],{type:"application/json;charset=utf-8"});
    if(txt.size>MAX_REPORT||json.size>MAX_REPORT)throw Error("The exact report exceeds its 3 MiB output limit. Choose smaller files.");
    return {report,txt,json};
}
function wordRecord(r,joiners=false){
    const [type,a,b]=r;
    if(type==="paragraph")return "Body paragraph: "+quoted(a,joiners);
    if(type==="cell-paragraph")return "Cell paragraph: "+quoted(a,joiners);
    if(type==="table-start")return "Table start: "+a+" rows × "+b+" columns";
    if(type==="cell-start")return "Cell start: row "+a+", column "+b;
    return "Table end";
}
function wordReports(v,snap){
    const adapter=window.docxCompareRecords;
    const report={format:"chattpg-docx-stored-comparison-v1",original:{name:snap[0].name,...v.original},revised:{name:snap[1].name,...v.revised},
        sourceDigestMatch:v.sourceDigestMatch,storedEqual:v.storedEqual,scope:adapter.scope,algorithm:adapter.scheme,counts:v.counts,rows:v.rows};
    const meta=(label,m)=>label+": "+quoted(m.name)+" | "+m.size+" source bytes | SHA-256 "+m.sha256+" | "+m.paragraphs+" paragraphs | "+m.tables+" tables | "+m.cells+" cells | "+m.recordCount+" records | "+m.canonicalBytes+" canonical bytes | canonical SHA-256 "+m.canonicalSha256;
    const lines=["ChatTPG private Word stored-record comparison (not a visual redline or executable patch)",meta("Original",report.original),meta("Revised",report.revised),
        "Source size and SHA-256 match: "+(report.sourceDigestMatch?"yes":"no"),"Stored records identical: "+(v.storedEqual?"yes":"no"),
        "Unchanged records: "+v.counts.equal+"; Removed: "+v.counts.removed+"; Added: "+v.counts.added,report.scope,report.algorithm,
        "Paragraph text is quoted; added labels denote structural records. Format/direction controls are escaped; JSON preserves every stored record."];
    for(const r of report.rows)lines.push((r.kind==="equal"?"UNCHANGED":r.kind==="removed"?"REMOVED":"ADDED")+" | original record "+(r.oldRecord??"—")+" | revised record "+(r.newRecord??"—")+" | "+wordRecord(r.record));
    const txt=new Blob([lines.join("\n")+"\n"],{type:"text/plain;charset=utf-8"}),json=new Blob([escapeFormats(JSON.stringify(report))+"\n"],{type:"application/json;charset=utf-8"});
    if(txt.size>MAX_REPORT||json.size>MAX_REPORT)throw Error("The exact report exceeds its 3 MiB output limit. Choose smaller files.");
    return {report,txt,json};
}
function open(first=null,attached=null){
    const fromSpace=Boolean(space&&!space.hidden),fromChat=Boolean(chat&&!chat.hidden&&!fromSpace);
    if(active||!allowed()||(!fromSpace&&!fromChat)||activeThreadId==="__temp__"||fromChat&&!scope()||first&&(!fromSpace||!savedOK(first))||
        attached&&(!fromChat||!pairOK(attached)||selectedFiles.length!==2||!attached.every((v,i)=>v===selectedFiles[i])))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value;
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog text-compare-dialog";d.setAttribute("aria-label","Compare files on device");
    let busy=false,closed=false,worker=null,pending=null,reviewed=null,page=0;
    const heading=el("header",null,d);el("strong","Compare files on device",heading);
    button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Compare Original and Revised: two TXT/Markdown files or two supported Word DOCX documents (never mixed). No semantic AI comparison, merge, file upload or automatic send. Both originals stay unchanged.",d);
    el("small","TXT/MD: UTF-8, up to 512 KiB, 1,500 logical lines and 4,096 UTF-16 code units per line. Uniform LF or CRLF; BOM and final newline reported separately. Replacements are remove + add; repeated/moved lines may have several valid alignments.",d);
    el("small","DOCX: up to 2 MiB each. Stored main-body paragraphs and simple tables only, not visual redline, formatting, page layout or OCR. Up to 512 KiB of canonical records, 1,500 records and 4,096 encoded code units per record. Unsupported Word parts or mixed types produce no report.",d);
    if(attached)el("small","The two selected attachments are shown in their current order. Swap if needed. Closing or downloading leaves your message and attachments unchanged.",d);
    const sources=el("div",null,d);sources.className="text-compare-sources";
    const status=el("p","Choose two files in the intended order, then Compare.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const controls=el("nav",null,d),swap=button("Swap Original and Revised",controls,()=>{if(busy||!visible())return;slots.reverse();labelSlots();clear();state(false);status.textContent="Direction swapped. Choose Compare again.";});
    const start=button("Compare",controls,()=>void run());start.className="ws-primary";
    button("Cancel",controls,()=>d.close());
    const output=el("section",null,d);output.hidden=true;el("strong","Reviewed comparison",output);
    const summary=el("p","",output),metadata=el("div",null,output);metadata.className="text-compare-sources";
    const reviewHint=el("small","",output);
    const paging=el("nav",null,output),prev=button("Previous page",paging,()=>{if(!busy&&visible()&&page>0){page--;renderPage();}}),number=el("span","",paging),next=button("Next page",paging,()=>{if(!busy&&visible()&&reviewed&&page+1<pages()){page++;renderPage();}});
    number.setAttribute("aria-live","polite");
    const rows=el("div",null,output);rows.className="text-compare-rows";
    const exports=el("nav",null,output);
    const txt=button("Download comparison TXT",exports,()=>void finish("txt")),json=button("Download comparison JSON",exports,()=>void finish("json"));
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&allowed()&&window.account===owner&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&activeThreadId!=="__temp__"&&
        (!attached||(selectedFiles.length===2&&attached.every((v,i)=>v===selectedFiles[i])&&input.value===draft))&&(fromSpace?!space.hidden:!chat.hidden&&space.hidden&&scope());
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();};
    const watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const reject=pending;pending=null;reject(Error("Comparison stopped."));}}
    function clear(){reviewed=null;output.hidden=true;rows.replaceChildren();metadata.replaceChildren();summary.textContent="";number.textContent="";page=0;}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();
        for(const s of slots){if(s.picker)s.picker.value="";if(s.choice)s.choice.replaceChildren();s.options=[];}
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    }
    d.addEventListener("close",cleanup,{once:true});
    async function bounded(action,data={}){
        const abort=new AbortController(),stop=()=>abort.abort();
        controller.signal.addEventListener("abort",stop,{once:true});if(controller.signal.aborted)stop();
        const timer=setTimeout(stop,MS);
        try{return await request("/api/workspace",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action,...data}),signal:abort.signal});}
        finally{clearTimeout(timer);controller.signal.removeEventListener("abort",stop);}
    }
    function newSlot(fixed=null,isSaved=false){
        const card=el("section",null,sources),label=el("strong","",card),s={card,label,fixed,isSaved,picker:null,choice:null,load:null,options:[]};
        if(fixed){el("p",(isSaved?"Saved: ":"Selected: ")+quoted(fixed.name,true)+" · "+fixed.size+" bytes",card);}
        else{
            const l=el("label","",card);s.fileLabel=el("span","",l);s.picker=el("input",null,l);s.picker.type="file";s.picker.accept=".txt,.md,.docx,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document";
            s.picker.addEventListener("change",()=>{if(!busy){if(s.choice)s.choice.value="";selectionChanged();}});
            if(fromSpace){
                s.load=button("Choose a saved Space file",card,async()=>{
                    if(busy||!visible())return;
                    const before=slots.slice();state(true);clear();status.textContent="Loading saved file names…";
                    try{
                        const result=await bounded("list");
                        if(!visible()||before.some((v,i)=>slots[i]!==v))return;
                        s.options=(Array.isArray(result.files)?result.files:[]).filter(f=>savedOK(f)&&(format(f.name)!=="docx"||wordReady())).slice(0,200).map(f=>({...key(f),size:f.size}));
                        s.choice.replaceChildren();el("option","Choose a saved file",s.choice).value="";
                        s.options.forEach((f,i)=>{el("option",(i+1)+". "+quoted(f.name,true)+" · "+f.size+" bytes",s.choice).value=String(i);});
                        s.choice.hidden=false;status.textContent="Choose a saved file (up to 200 recent available TXT/MD/DOCX files shown), or a local file. Only the selected source will be read.";
                    }catch{if(visible())status.textContent="Saved file list unavailable. Choose a local file or try again.";}
                    finally{if(current())state(false);}
                });
                s.choice=el("select",null,card);s.choice.hidden=true;
                s.choice.addEventListener("change",()=>{if(!busy){if(s.choice.value!=="")s.picker.value="";selectionChanged();}});
            }
        }
        return s;
    }
    const slots=attached?[newSlot(attached[0]),newSlot(attached[1])]:[newSlot(first,Boolean(first)),newSlot()];
    function labelSlots(){
        slots.forEach((s,i)=>{const title=i===0?"Original":"Revised";s.label.textContent=title;
            if(s.picker){s.fileLabel.textContent="Choose "+title+" file";s.picker.setAttribute("aria-label","Choose "+title+" file");}
            if(s.choice)s.choice.setAttribute("aria-label","Choose saved "+title+" file");
            sources.append(s.card);
        });
    }
    function selectionChanged(){clear();status.textContent="Review Original and Revised, then Compare.";state(false);}
    function selected(s){
        if(s.fixed)return {slot:s,file:s.fixed,saved:s.isSaved};
        const file=s.picker.files[0],index=s.choice?.value;
        if(file&&index!==undefined&&index!=="")return null;
        if(file)return {slot:s,file,saved:false};
        if(index!==undefined&&index!==""){const f=s.options[Number(index)];if(f&&String(Number(index))===index)return {slot:s,file:f,saved:true};}
        return null;
    }
    function snapshot(){
        const pair=slots.map(selected);
        if(pair.some(v=>!v||!(v.saved?savedOK(v.file):localOK(v.file))))throw Error("Choose two UTF-8 TXT/MD files up to 512 KiB each, or two supported DOCX up to 2 MiB each.");
        const mode=format(pair[0].file.name);
        if(mode!==format(pair[1].file.name))throw Error("Choose the same comparison type: two TXT/MD or two DOCX. Mixed types are unsupported.");
        if(mode==="docx"&&!wordReady())throw Error("This browser cannot read Word on device.");
        if(pair[0].saved&&pair[1].saved&&sameRef(pair[0].file,pair[1].file))throw Error("Choose distinct saved file references.");
        return pair.map(v=>({...v,name:v.file.name,size:v.file.size,mode}));
    }
    function same(snap){
        return visible()&&snap.every((v,i)=>{const now=selected(slots[i]);return now&&now.slot===v.slot&&now.file===v.file&&now.saved===v.saved&&now.file.name===v.name&&now.file.size===v.size;});
    }
    function requireSame(snap){if(!same(snap))throw Error("The source selection or workspace changed. Compare again.");}
    function state(v){
        busy=v;start.disabled=swap.disabled=v;
        for(const s of slots){if(s.picker)s.picker.disabled=v;if(s.choice)s.choice.disabled=v;if(s.load)s.load.disabled=v;}
        txt.disabled=json.disabled=v||!reviewed;prev.disabled=v||page===0;next.disabled=v||!reviewed||page+1>=pages();
    }
    function readLocal(f){
        return new Promise((resolve,reject)=>{
            const reader=new FileReader();let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);controller.signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>{finish(Error("Reading stopped."));try{reader.abort();}catch{}};
            controller.signal.addEventListener("abort",stop,{once:true});if(controller.signal.aborted){stop();return;}
            timer=setTimeout(stop,MS);reader.onload=()=>finish(null,reader.result);reader.onerror=()=>finish(Error("Could not read a selected file."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(f);}catch(error){finish(error);}
        });
    }
    async function saved(snap,includeBytes){
        const selected=snap.filter(v=>v.saved);if(!selected.length)return [];
        const r=await bounded(snap[0].mode==="docx"?"docx-compare-sources":"text-compare-sources",{sources:selected.map(v=>key(v.file)),includeBytes});
        requireSame(snap);
        if(!Array.isArray(r.sources)||r.sources.length!==selected.length)throw Error("Incomplete saved source response.");
        return r.sources.map((s,i)=>{
            if(!s||s.name!==selected[i].name||s.size!==selected[i].size||!validSHA(s.sha256))throw Error("A saved source changed. Choose it again.");
            if(includeBytes&&(typeof s.data!=="string"||s.data.length!==Math.ceil(s.size/3)*4))throw Error("Invalid saved source bytes.");
            if(!includeBytes&&Object.hasOwn(s,"data"))throw Error("Unexpected saved source data.");
            return s;
        });
    }
    async function verify(snap,result){
        const r=await saved(snap,false);requireSame(snap);let i=0;
        for(let j=0;j<2;j++)if(snap[j].saved){const meta=j===0?result.original:result.revised;if(r[i++].sha256!==meta.sha256)throw Error("A saved original changed. Compare again.");}
    }
    function job(url,data,buffers,timeout=MS){
        return new Promise((resolve,reject)=>{
            worker=new Worker(url);let done=false;
            const timer=setTimeout(()=>finish(Error("Comparison exceeded its time limit.")),timeout);
            function finish(error,result){if(done)return;done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(result);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified comparison worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid comparison response."));
            worker.onmessage=e=>{const v=e.data;v?.ok===true?finish(null,v.result):finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Comparison failed."));};
            try{worker.postMessage(data,buffers);}catch(error){finish(error);}
        });
    }
    function pages(){return Math.max(1,Math.ceil((reviewed?.report.rows.length||0)/PAGE));}
    function renderPage(){
        if(!reviewed||!visible())return;rows.replaceChildren();
        const all=reviewed.report.rows,piece=all.slice(page*PAGE,(page+1)*PAGE),word=reviewed.snap[0].mode==="docx";
        number.textContent="Page "+(page+1)+" of "+pages()+" · "+all.length+" rows";
        for(const r of piece){
            const row=el("div",null,rows);row.className="text-compare-row "+r.kind;
            for(const [title,index] of [["Original",word?r.oldRecord:r.oldLine],["Revised",word?r.newRecord:r.newLine]]){
                const cell=el("div",null,row);cell.className="text-compare-cell";
                el("span",index===null?title+" —":title+(word?" record ":" ")+index+" · "+r.kind,cell);
                if(index!==null){const line=el("pre",word?wordRecord(r.record,true):quoted(r.text,true),cell);line.dir="auto";}
            }
        }
        if(!piece.length)el("p","Both files contain no logical lines.",rows);
        state(busy);
    }
    function present(result,snap){
        const word=snap[0].mode==="docx";
        reviewed={...(word?wordReports(result,snap):makeReports(result,snap)),snap};page=0;
        const c=result.counts;
        if(word){
            reviewHint.textContent=reviewed.report.scope+" "+reviewed.report.algorithm+" Quoted text preserves whitespace; format/direction controls are escaped in the review, with script joiners retained for readability. All exact typed records are included in downloads.";
            summary.textContent=c.equal+" unchanged records · "+c.removed+" removed · "+c.added+" added. "+(result.sourceDigestMatch?"Source sizes and SHA-256 match.":result.storedEqual?"No stored-record changes; source digests differ. Formatting and other metadata were not compared.":"Source digests differ.");
        }else{
            reviewHint.textContent="Quoted literal text preserves whitespace boundaries. Format/direction controls and non-ASCII separators are escaped; script joiners remain for readable text. JSON contains all exact lines, including invisible characters. All report rows are included in downloads.";
            summary.textContent=c.equal+" unchanged · "+c.removed+" removed · "+c.added+" added. "+
                (result.byteIdentical?"Original and Revised are byte-identical.":!c.removed&&!c.added?"No logical text edits; file bytes differ (see metadata).":"File bytes differ.");
        }
        for(const [label,m] of [["Original",reviewed.report.original],["Revised",reviewed.report.revised]]){
            const card=el("section",null,metadata);el("strong",label,card);
            el("p",quoted(m.name,true)+" · "+m.size+(word?" source bytes · "+m.recordCount+" records":" bytes · "+m.lineCount+" lines"),card);
            el("p",word?m.paragraphs+" paragraphs · "+m.tables+" tables · "+m.cells+" cells":"BOM: "+(m.bom?"yes":"no")+" · Line endings: "+m.lineEnding+" · Final newline: "+(m.finalNewline?"yes":"no"),card);
            el("small","SHA-256: "+m.sha256,card);
            if(word)el("small","Canonical SHA-256: "+m.canonicalSha256,card);
        }
        output.hidden=false;renderPage();
    }
    async function run(){
        if(busy||!visible())return;clear();let snap,buffers=[];
        try{
            snap=snapshot();state(true);status.textContent="Reading the two selected sources…";
            const remote=await saved(snap,true);requireSame(snap);let i=0;
            for(const source of snap){
                if(source.saved){const raw=Uint8Array.from(atob(remote[i++].data),c=>c.charCodeAt(0)).buffer;if(raw.byteLength!==source.size)throw Error("Saved source size mismatch.");buffers.push(raw);}
                else buffers.push(await readLocal(source.file));
                requireSame(snap);
            }
            let result;
            if(snap[0].mode==="docx"){
                // Never run both document parsers concurrently. Each completed
                // worker is terminated before the next, and before the LCS job.
                const sides=[];
                for(let j=0;j<2;j++){
                    requireSame(snap);status.textContent="Reading stored "+(j===0?"Original":"Revised")+" Word content on this device…";
                    if(!(buffers[j] instanceof ArrayBuffer)||buffers[j].byteLength!==snap[j].size)throw Error("DOCX source size changed.");
                    const extraction=await job(WORD_WORKER,{buffer:buffers[j]},[buffers[j]],WORD_MS);requireSame(snap);
                    const side=window.docxCompareRecords.prepare(extraction,snap[j]);sides.push(side);buffers.push(side.buffer);
                }
                const canonical=sides.map(v=>v.buffer),canonicalMeta=sides.map(v=>({size:v.meta.canonicalBytes}));
                status.textContent="Comparing exact stored Word records on this device…";
                const compared=await job(WORKER,{original:canonical[0],revised:canonical[1]},canonical);requireSame(snap);
                if(!resultOK(compared,canonicalMeta))throw Error("Invalid comparison result.");
                result=window.docxCompareRecords.combine(compared,sides);
            }else{
                status.textContent="Comparing exact logical lines on this device…";
                result=await job(WORKER,{original:buffers[0],revised:buffers[1]},buffers);requireSame(snap);
                if(!resultOK(result,snap))throw Error("Invalid comparison result.");
            }
            i=0;for(let j=0;j<2;j++)if(snap[j].saved&&remote[i++].sha256!==(j===0?result.original:result.revised).sha256)throw Error("Saved source integrity mismatch.");
            await verify(snap,result);requireSame(snap);
            present(result,snap);status.textContent="Review the comparison. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No file sent.";}}
        finally{for(const b of buffers)if(b?.byteLength)try{new Uint8Array(b).fill(0);}catch{}if(current())state(false);else retire();}
    }
    async function finish(kind){
        if(busy||!visible()||!reviewed)return;
        const r=reviewed;state(true);
        try{
            requireSame(r.snap);await verify(r.snap,r.report);requireSame(r.snap);
            if(reviewed!==r||!visible())return;
            const url=URL.createObjectURL(r[kind]),a=el("a",null,d);a.href=url;a.download=(r.snap[0].mode==="docx"?"word-comparison.":"text-comparison.")+kind;
            a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
            status.textContent="Reviewed "+kind.toUpperCase()+" comparison downloaded. Both originals unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No report downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    labelSlots();state(false);d.showModal();(slots[0].picker||start).focus();return true;
}
window.openTextCompareDevice=open;
})();
