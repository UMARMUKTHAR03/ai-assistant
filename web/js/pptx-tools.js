/* User-selected PPTX slide text review. The local original stays on device;
   only explicit reviewed exports or Add to chat draft, never a provider upload. */
(()=>{
"use strict";
const PREFIX="/pptx-device/2.0.1-86f69f710ab6-0e27a928cb68/",CAP=2097152,MAX_TEXT=100000,MAX_BYTES=262144,MAX_REPORT=1048576,MS=10000,JOB_MS=15000;
const chat=document.querySelector(".chat"),space=document.querySelector("#space-view");let active=null;
const nameOK=name=>typeof name==="string"&&name.length>0&&name.length<=160&&/\.pptx$/i.test(name)&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const localOK=f=>f instanceof File&&nameOK(f.name)&&f.size>0&&f.size<=CAP;
const savedOK=f=>Boolean(f&&["uploaded","generated"].includes(f.source)&&typeof f.id==="string"&&f.id.length>0&&f.id.length<=64&&nameOK(f.name)&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES));
const allowed=()=>Boolean(window.fileEditCopyAllowed?.())&&!workspaceSessionBlocked&&typeof Worker==="function"&&Boolean(window.crypto?.subtle)&&typeof TextDecoder==="function"&&typeof DecompressionStream==="function";
const scope=()=>allowed()&&activeThreadId!=="__temp__"&&currentClockScope()&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.();
const intent=raw=>{
    if(typeof raw!=="string"||raw.length>160||/[\r\n]/.test(raw))return false;
    const t=raw.trim().toLowerCase().replace(/^please +/,"").replace(/[.!]$/,"");
    return /^(?:extract text from this (?:powerpoint(?: presentation)?|pptx(?: file)?)|read this (?:powerpoint(?: presentation)?|pptx(?: file)?) on (?:this|my) device|இந்த (?:powerpoint|pptx) கோப்பிலிருந்து உரையை எடு)$/.test(t);
};
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
window.pptxDeviceName=nameOK;window.pptxDeviceAllowed=scope;window.pptxDeviceIntent=intent;window.pptxDeviceLocal=localOK;
window.pptxDeviceSupported=f=>allowed()&&activeThreadId!=="__temp__"&&savedOK(f);
window.routeDevicePptx=(raw,files)=>{
    if(!intent(raw))return false;
    if(!scope()||chat.hidden||!space.hidden||files.length!==1||!localOK(files[0])){
        showTurnStatus("Choose exactly one supported PPTX up to 2 MiB in an ordinary General chat. Older PPT, macro-enabled PPTM and other formats are not supported. No file sent; your draft is retained.",true);return true;
    }
    open(null,files[0]);return true;
};
const el=(tag,text,parent)=>{const e=document.createElement(tag);if(text!==null)e.textContent=text;parent?.append(e);return e;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
// Use literal text, never document-provided markup/links. Direction/format
// controls are disclosed in TXT/review; joiners retain normal script shaping.
// JSON contains all exact stored strings with lossless escaped controls.
const escaped=(s,joiners=false)=>s.replace(/\r/g,"\\r").replace(/[\p{Cf}\p{Zs}\p{Zl}\p{Zp}]/gu,c=>c===" "||joiners&&/[\u200c\u200d]/u.test(c)?c:c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
const safeName=(name,ext)=>(name.replace(/\.pptx$/i,"").replace(/[\\/\x00-\x1f\x7f<>:"|?*\p{Cf}]/gu,"_").trim().slice(0,100)||"presentation")+"-slide-text."+ext;
const LIMITS="Direct stored PowerPoint slide text and simple rectangular tables only, in slide list and shape-tree order. Not visual reading order, rendered layout, master-derived text, notes, OCR, animation or numbering. Hidden, linked, embedded, media, fields, custom template text and complex presentations are refused.";
function reports(v,snap){
    if(!v||v.size!==snap.size||!validSHA(v.sha256)||!Array.isArray(v.slides)||v.slides.length<1||v.slides.length>30||!v.counts)throw Error("Invalid PPTX response.");
    let paragraphs=0,tables=0,cells=0,shapes=0,chars=0,bytes=0,nonblank=false;
    const encoder=new TextEncoder(),lines=[];
    function valid(s){
        if(typeof s!=="string"||/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffe\uffff]/u.test(s))throw Error("Invalid PPTX text.");
        chars+=s.length;bytes+=encoder.encode(s).byteLength;nonblank||=Boolean(s.trim());
        if(++paragraphs>1000||chars>MAX_TEXT||bytes>MAX_BYTES)throw Error("PPTX text exceeds its text limit.");
        return escaped(s,true);
    }
    v.slides.forEach((slide,i)=>{
        if(!slide||slide.index!==i+1||!Array.isArray(slide.blocks)||slide.blocks.length>500)throw Error("Invalid PPTX slide response.");
        lines.push("[Slide "+slide.index+"]");if(!slide.blocks.length)lines.push("[No direct stored text shapes]");
        slide.blocks.forEach((b,j)=>{
            if(++shapes>500)throw Error("PPTX shape limit exceeded.");
            if(b?.kind==="text"){
                if(!Array.isArray(b.paragraphs)||!b.paragraphs.length||b.paragraphs.length>1000)throw Error("Invalid PPTX text response.");
                lines.push("[Text shape "+(j+1)+"]\n"+b.paragraphs.map(valid).join("\n\n"));return;
            }
            if(b?.kind!=="table"||!Array.isArray(b.rows)||!b.rows.length||b.rows.length>100||++tables>100)throw Error("Invalid PPTX table response.");
            const cols=b.rows[0]?.length;
            if(!Number.isInteger(cols)||cols<1||cols>20)throw Error("Invalid PPTX table response.");
            lines.push("[Table "+tables+" · shape "+(j+1)+" · "+b.rows.length+" rows × "+cols+" columns]");
            b.rows.forEach((row,r)=>{
                if(!Array.isArray(row)||row.length!==cols)throw Error("Invalid PPTX table response.");
                row.forEach((cell,c)=>{
                    if(!Array.isArray(cell)||!cell.length||cell.length>1000||++cells>2000)throw Error("Invalid PPTX cell response.");
                    lines.push("[Row "+(r+1)+", column "+(c+1)+"]\n"+cell.map(valid).join("\n"));
                });
            });
            lines.push("[End table "+tables+"]");
        });
    });
    if(!nonblank||v.counts.paragraphs!==paragraphs||v.counts.tables!==tables||v.counts.cells!==cells||v.counts.slides!==v.slides.length||v.counts.shapes!==shapes)throw Error("Invalid or empty PPTX slide text.");
    const report={format:"chattpg-pptx-slide-text-v1",source:{name:snap.name,size:snap.size,sha256:v.sha256},scope:LIMITS,
        counts:{slides:v.slides.length,shapes,paragraphs,tables,cells},slides:v.slides};
    const header="ChatTPG private PPTX slide text (stored order, not rendered layout)\nSource: "+escaped(snap.name,true)+" · "+snap.size+" bytes\nSHA-256: "+v.sha256+"\n"+LIMITS+"\nSlides: "+v.slides.length+" · Shapes: "+shapes+" · Paragraphs: "+paragraphs+" · Tables: "+tables+" · Cells: "+cells+"\nSlide, shape and table labels and paragraph separators are added for review. Direction/format controls are disclosed; JSON retains exact stored strings.\n\n";
    const text=header+lines.join("\n\n")+"\n";
    const txt=new Blob([text],{type:"text/plain;charset=utf-8"}),json=new Blob([escaped(JSON.stringify(report))+"\n"],{type:"application/json;charset=utf-8"});
    if(txt.size>MAX_REPORT||json.size>MAX_REPORT)throw Error("PPTX review/export exceeds 1 MiB. Choose a smaller file.");
    return {report,text,txt,json,snap};
}
function open(f=null,chosen=null){
    const fromSpace=Boolean(space&&!space.hidden),fromChat=Boolean(chat&&!chat.hidden&&!fromSpace);
    if(active||!allowed()||(!fromSpace&&!fromChat)||activeThreadId==="__temp__"||fromChat&&!scope()||
       f&&(!fromSpace||!savedOK(f))||chosen&&(!fromChat||selectedFiles.length!==1||selectedFiles[0]!==chosen||!localOK(chosen)))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch;
    const draft=input.value,files=[...selectedFiles],controller=new AbortController(),d=el("dialog",null,document.body);
    active=d;d.className="ws-dialog pptx-device-dialog";d.setAttribute("aria-label","Read PowerPoint on device");
    let busy=false,closed=false,worker=null,pending=null,reviewed=null;
    const heading=el("header",null,d);el("strong","Read PowerPoint on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p",f?"Read the explicit saved PowerPoint file on this device. The original is never changed.":"Choose one PPTX. Its original bytes stay on this device; first use loads verified public reading code from ChatTPG.",d);
    el("small",LIMITS+" Up to 2 MiB, 30 slides, 500 shapes, 1,000 paragraphs, 2,000 table cells, 100,000 text code units and 256 KiB text. Unsupported files return no partial result.",d);
    const notices=el("small","XML reader: ",d),license=el("a","SAX 2.0.1 (BlueOak 1.0.0)",notices);license.href=PREFIX+"LICENSE.md";license.target="_blank";license.rel="noopener noreferrer";
    const savedRef=f?{source:f.source,id:f.id,name:f.name,size:f.size}:null;
    let picker=null;
    if(f||chosen)el("p",escaped((f||chosen).name,true),d);
    else{const l=el("label","Choose PPTX",d);picker=el("input",null,l);picker.type="file";picker.accept=".pptx,application/vnd.openxmlformats-officedocument.presentationml.presentation";picker.setAttribute("aria-label","Choose PPTX");}
    const status=el("p","Choose Extract slide text.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const start=button("Extract slide text",d,()=>void run());start.className="ws-primary";
    const panel=el("section",null,d);panel.hidden=true;el("strong","Reviewed slide text",panel);
    const reviewLabel=el("label","Review extracted text (read only)",panel),review=el("textarea",null,reviewLabel);review.readOnly=true;review.rows=10;review.setAttribute("aria-label","Review extracted text");review.dir="auto";
    const counts=el("p","",panel);
    const controls=el("nav",null,d);
    const txt=button("Download TXT",controls,()=>void finish("txt")),json=button("Download JSON",controls,()=>void finish("json"));
    const add=button(chosen?"Add reviewed text and remove original attachment":"Add reviewed text to chat draft",controls,()=>void finish("draft"));
    el("small",chosen?"Only Add to draft removes this original attachment from the draft, not the source file. Existing typed text remains. Download/Cancel leaves both unchanged.":"Add to draft changes only the current chat draft. Nothing is automatically uploaded, saved or sent.",d);
    button("Cancel",controls,()=>d.close());
    const draftSame=()=>input.value===draft&&selectedFiles.length===files.length&&selectedFiles.every((v,i)=>v===files[i]);
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&allowed()&&window.account===owner&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&activeThreadId!=="__temp__"&&
        (!chosen||draftSame())&&(fromSpace?!space.hidden:!chat.hidden&&space.hidden&&scope());
    const visible=()=>current()&&!document.hidden;
    const canAdd=()=>visible()&&draftSame()&&scope()&&(chatReady||currentClockScope());
    const retire=()=>{if(d.open&&!current())d.close();};
    const end=()=>{if(d.open)d.close();};const hide=()=>{if(document.hidden)end();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed")end();};
    const watch=setInterval(()=>{retire();if(current())add.disabled=busy||!reviewed||!canAdd();},200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function kill(){if(pending){const stop=pending;pending=null;stop(Error("PPTX reading stopped."));}if(worker){worker.terminate();worker=null;}}
    function clear(){reviewed=null;panel.hidden=true;review.value="";counts.textContent="";}
    d.addEventListener("close",()=>{
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();if(picker)picker.value="";
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    },{once:true});
    function state(v){busy=v;start.disabled=v;if(picker)picker.disabled=v;txt.disabled=json.disabled=v||!reviewed;add.disabled=v||!reviewed||!canAdd();}
    picker?.addEventListener("change",()=>{if(!busy){clear();status.textContent="Choose Extract slide text.";state(false);}});
    function snapshot(){
        const source=savedRef||chosen||picker?.files?.[0];
        if(!(savedRef?savedOK(source):localOK(source)))throw Error("Choose one nonempty PPTX up to 2 MiB.");
        return {source,name:source.name,size:source.size,saved:Boolean(savedRef)};
    }
    function same(snap){return visible()&&snap.source===(savedRef||chosen||picker?.files?.[0])&&snap.name===snap.source.name&&snap.size===snap.source.size;}
    function requireSame(snap){if(!same(snap))throw Error("The selected file or workspace changed. Extract again.");}
    async function bounded(path,options){
        const abort=new AbortController(),stop=()=>abort.abort();controller.signal.addEventListener("abort",stop,{once:true});if(controller.signal.aborted)stop();
        const t=setTimeout(stop,MS);try{return await request(path,{...options,signal:abort.signal});}finally{clearTimeout(t);controller.signal.removeEventListener("abort",stop);}
    }
    async function saved(snap,includeBytes){
        const meta=await bounded("/api/workspace",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"pptx-device-source",id:savedRef.id,source:savedRef.source,name:snap.name,includeBytes})});
        requireSame(snap);
        if(!meta||meta.name!==snap.name||meta.size!==snap.size||!validSHA(meta.sha256)||
           (includeBytes?(typeof meta.data!=="string"||meta.data.length!==Math.ceil(meta.size/3)*4):Object.hasOwn(meta,"data")))throw Error("The saved PPTX is unavailable or changed.");
        return meta;
    }
    async function verify(snap,sha,forDraft=false){
        requireSame(snap);
        if(snap.saved){const meta=await saved(snap,false);if(meta.sha256!==sha)throw Error("The saved PPTX changed. Extract again.");}
        else if(forDraft&&owner){const session=await bounded("/api/session",{method:"GET",cache:"no-store"});if(session?.ok!==true)throw Error("Workspace could not be confirmed.");}
        requireSame(snap);if(forDraft&&!canAdd())throw Error("The chat draft changed. Nothing added.");
    }
    function readLocal(file){
        return new Promise((resolve,reject)=>{
            const reader=new FileReader();let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);controller.signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>{finish(Error("PPTX reading stopped."));try{reader.abort();}catch{}};
            controller.signal.addEventListener("abort",stop,{once:true});if(controller.signal.aborted){stop();return;}
            timer=setTimeout(stop,MS);reader.onload=()=>finish(null,reader.result);reader.onerror=()=>finish(Error("Could not read selected PPTX."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function job(buffer){
        return new Promise((resolve,reject)=>{
            worker=new Worker(PREFIX+"worker.js");let done=false;
            const timer=setTimeout(()=>finish(Error("PPTX extraction exceeded its time limit.")),JOB_MS);
            function finish(error,result){if(done)return;done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(result);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified PPTX worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid PPTX worker response."));
            worker.onmessage=e=>{const v=e.data;v?.ok===true?finish(null,v.result):finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"PPTX extraction failed."));};
            try{worker.postMessage({buffer},[buffer]);}catch(error){finish(error);}
        });
    }
    async function run(){
        if(busy||!visible())return;clear();let buffer=null;
        try{
            const snap=snapshot();state(true);status.textContent="Reading the selected PPTX…";
            const remote=snap.saved?await saved(snap,true):null;
            buffer=remote?Uint8Array.from(atob(remote.data),x=>x.charCodeAt(0)).buffer:await readLocal(snap.source);
            requireSame(snap);
            if(!(buffer instanceof ArrayBuffer)||buffer.byteLength!==snap.size)throw Error("PPTX source size changed.");
            status.textContent="Extracting stored slide text on this device…";
            const result=await job(buffer);requireSame(snap);
            if(remote&&result?.sha256!==remote.sha256)throw Error("Saved source integrity mismatch.");
            const r=reports(result,snap);await verify(snap,r.report.source.sha256);requireSame(snap);
            reviewed=r;review.value=r.text;counts.textContent=r.report.counts.slides+" slides · "+r.report.counts.shapes+" shapes · "+r.report.counts.paragraphs+" paragraphs · "+r.report.counts.tables+" tables · "+r.report.counts.cells+" cells";
            panel.hidden=false;status.textContent="Review the stored slide text. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No text returned or file sent.";}}
        finally{if(buffer?.byteLength)try{new Uint8Array(buffer).fill(0);}catch{}if(current())state(false);else retire();}
    }
    async function finish(kind){
        if(busy||!visible()||!reviewed||kind==="draft"&&!canAdd())return;
        const r=reviewed;state(true);
        try{
            await verify(r.snap,r.report.source.sha256,kind==="draft");requireSame(r.snap);
            if(reviewed!==r||review.value!==r.text)throw Error("The reviewed text changed. Extract again.");
            if(kind==="draft"){
                if(!canAdd())throw Error("The chat draft changed. Nothing added.");
                const next=draft+(draft&&!draft.endsWith("\n")?"\n":"")+r.text;
                if(next.length>input.maxLength){status.textContent="Make room in the draft, or download TXT/JSON instead. Nothing added.";return;}
                // Exact selected local original removed from draft only on this click.
                if(chosen){selectedFiles=selectedFiles.filter(v=>v!==chosen);renderAttachments();}
                input.value=next;
                if(fromSpace){d.close();closeSpaceView();}
                window.notePrivateReviewedDraft?.(next,fromSpace?{owner,context,thread,epoch,generation,view}:null);
                input.dispatchEvent(new Event("input",{bubbles:true}));resizeComposer();syncSendButton();
                if(!fromSpace)d.close();input.focus();return;
            }
            const url=URL.createObjectURL(r[kind]),a=el("a",null,d);a.href=url;a.download=safeName(r.snap.name,kind);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
            status.textContent="Reviewed "+kind.toUpperCase()+" downloaded. Original unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No output action completed.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();state(false);(picker||start).focus();return true;
}
window.openPptxDevice=open;
})();
