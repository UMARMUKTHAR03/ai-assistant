/* Exact private local DOCX paragraph edit-copy. No upload, model, original
   overwrite, saved-file mutation, general XML editor or automatic Send. */
(()=>{
"use strict";
const URL_PATH="/docx-device/2.0.1-1ee8648a570a-0e27a928cb68/paragraph-edit-427a210ac440.js",CAP=2097152,OUTPUT=2097152,MAX_PARAS=200,MAX_LINE=4096,MAX_TEXT=100000,MAX_LITERAL=1024,REVIEW=1048576,SOURCE_MS=10000,JOB_MS=20000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet(),enc=new TextEncoder();
let active=null;
const safeName=n=>typeof n==="string"&&n.length>0&&n.length<=160&&/\.docx$/i.test(n)&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(n);
const local=f=>f instanceof File&&safeName(f.name)&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=files=>Array.isArray(files)&&files.length===1&&local(files[0])&&localSelections.has(files[0]);
window.noteDocxParagraphEditLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&currentWorkspaceRoute()[0]==="chat"&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof Worker==="function"&&typeof FileReader==="function"&&typeof DecompressionStream==="function"&&typeof TextDecoder==="function"&&typeof TextEncoder==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;
const keys=(v,expected)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===expected;
const num=(n,min,max)=>Number.isSafeInteger(n)&&n>=min&&n<=max;
const shaOK=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
function textOK(v,max,one=false){
    if(typeof v!=="string"||v.length>max)return false;
    for(const ch of v){const n=ch.codePointAt(0);if(n<32&&n!==9&&(one||n!==10&&n!==13)||n>=127&&n<=159||n>=0xd800&&n<=0xdfff||n>=0xfdd0&&n<=0xfdef||(n&0xffff)>=0xfffe)return false;}
    return true;
}
function operationOK(o){
    if(!num(o?.index,1,MAX_PARAS))return false;
    if(o.kind==="delete")return keys(o,"index,kind");
    if(o.kind==="replace")return keys(o,"index,kind,text")&&textOK(o.text,MAX_LITERAL,true);
    if(o.kind==="insert")return keys(o,"index,kind,position,text")&&["before","after"].includes(o.position)&&textOK(o.text,MAX_LITERAL,true);
    if(o.kind==="move")return keys(o,"index,kind,position,target")&&["before","after"].includes(o.position)&&num(o.target,1,MAX_PARAS)&&o.index!==o.target;
    return false;
}
const sameOp=(a,b)=>operationOK(a)&&operationOK(b)&&a.kind===b.kind&&a.index===b.index&&a.text===b.text&&a.position===b.position&&a.target===b.target;
const Q=/"(?:[^"\\\x00-\x1f]|\\["\\/bfnrt]|\\u[0-9a-fA-F]{4})*"/.source,I="([0-9]{1,3})",DOC="(?:DOCX(?: file)?|Word document)";
const forms=[
    [new RegExp("^Delete paragraph "+I+" from this "+DOC+"[.!]?$","i"),m=>({kind:"delete",index:Number(m[1])})],
    [new RegExp("^Replace paragraph "+I+" in this "+DOC+" with ("+Q+")[.!]?$","i"),m=>({kind:"replace",index:Number(m[1]),text:JSON.parse(m[2])})],
    [new RegExp("^Insert paragraph ("+Q+") (before|after) paragraph "+I+" in this "+DOC+"[.!]?$","i"),m=>({kind:"insert",index:Number(m[3]),text:JSON.parse(m[1]),position:m[2].toLowerCase()})],
    [new RegExp("^Move paragraph "+I+" (before|after) paragraph "+I+" in this "+DOC+"[.!]?$","i"),m=>({kind:"move",index:Number(m[1]),position:m[2].toLowerCase(),target:Number(m[3])})],
    [new RegExp("^இந்த DOCX கோப்பில் பத்தி "+I+" ஐ நீக்கு[.!]?$","iu"),m=>({kind:"delete",index:Number(m[1])})],
    [new RegExp("^இந்த DOCX கோப்பில் பத்தி "+I+" ஐ ("+Q+") என மாற்று[.!]?$","iu"),m=>({kind:"replace",index:Number(m[1]),text:JSON.parse(m[2])})],
    [new RegExp("^இந்த DOCX கோப்பில் பத்தி "+I+" க்கு (முன்|பின்) ("+Q+") என்ற பத்தியை சேர்[.!]?$","iu"),m=>({kind:"insert",index:Number(m[1]),position:m[2]==="முன்"?"before":"after",text:JSON.parse(m[3])})],
    [new RegExp("^இந்த DOCX கோப்பில் பத்தி "+I+" ஐ பத்தி "+I+" க்கு (முன்|பின்) நகர்த்து[.!]?$","iu"),m=>({kind:"move",index:Number(m[1]),target:Number(m[2]),position:m[3]==="முன்"?"before":"after"})],
];
function intent(raw){
    if(typeof raw!=="string")return null;let t=raw.trim();
    if(t.length>4096||/[\r\n]/.test(t))return null;
    t=t.replace(/^please +/i,"");
    for(const [re,read] of forms){
        const m=re.exec(t);if(!m)continue;
        try{const op=read(m);return operationOK(op)?op:{invalid:true};}catch{return {invalid:true};}
    }
    // No independent broad synonym matcher: the existing final shared
    // private-file refusal layer handles clearly unsupported local actions.
    return null;
}
window.docxParagraphEditAllowed=scope;
window.docxParagraphEditDraftRoute=(raw,files)=>{
    const op=intent(raw);if(!op||!scope()||!Array.isArray(files))return null;
    return op.invalid?"refuse":attached(files)?"edit":files.length?"refuse":"missing";
};
window.routeDeviceDocxParagraphEdit=(raw,files)=>{
    const op=intent(raw);if(!op)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(op.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(files)){
        showTurnStatus('Use one exact DOCX paragraph command, one genuine local DOCX up to 2 MiB and an ordinary signed-in General chat. No file or chat sent; your draft is retained.',true);return true;
    }
    if(!open(files[0]||null,op))showTurnStatus("The private Word paragraph editor is unavailable. No file or chat sent.",true);
    return true;
};
const el=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==null)n.textContent=text;parent?.append(n);return n;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{try{if(b instanceof ArrayBuffer&&b.byteLength)new Uint8Array(b).fill(0);else if(b instanceof Uint8Array)b.fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const literal=s=>JSON.stringify(s).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,v=>v==="\u200c"||v==="\u200d"?v:v.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
const newXml=text=>{
    if(text==="")return "<w:p/>";
    const esc=v=>v.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
    return "<w:p><w:r>"+text.split("\t").map((v,i)=>(i?"<w:tab/>":"")+(v?'<w:t xml:space="preserve">'+esc(v)+'</w:t>':"")).join("")+"</w:r></w:p>";
};
const desc=op=>op.kind==="delete"?"Delete original paragraph "+op.index:op.kind==="replace"?"Replace original paragraph "+op.index+" with "+literal(op.text):op.kind==="insert"?"Insert "+literal(op.text)+" "+op.position+" original paragraph "+op.index:"Move original paragraph "+op.index+" "+op.position+" original paragraph "+op.target;
const PARTS=new Set(["[Content_Types].xml","_rels/.rels","word/document.xml","word/_rels/document.xml.rels","word/styles.xml","word/stylesWithEffects.xml","word/settings.xml","word/webSettings.xml","word/fontTable.xml","word/numbering.xml","word/theme/theme1.xml","docProps/core.xml","docProps/app.xml","docProps/thumbnail.jpeg","customXml/_rels/item1.xml.rels","customXml/item1.xml","customXml/itemProps1.xml"]);
function expectedRows(before,op){
    if(!num(op.index,1,before.length))return null;
    const rows=before.map(b=>({sourceRecord:b.record,text:b.text,xmlSha256:b.xmlSha256}));
    const at=op.index-1;
    if(op.kind==="delete")rows.splice(at,1);
    else if(op.kind==="replace"){if(before[at].text===op.text)return null;rows[at]={sourceRecord:op.index,text:op.text,xmlSha256:null};}
    else if(op.kind==="insert")rows.splice(at+(op.position==="after"?1:0),0,{sourceRecord:null,text:op.text,xmlSha256:null});
    else{
        if(!num(op.target,1,before.length))return null;
        const moved=rows.splice(at,1)[0],i=rows.findIndex(r=>r.sourceRecord===op.target);
        if(i<0)return null;
        rows.splice(i+(op.position==="after"?1:0),0,moved);
        if(rows.every((r,i)=>r.sourceRecord===before[i].record))return null;
    }
    return rows;
}
function resultOK(v,snap,sha,op){
    if(!keys(v,"after,before,centralOffset,centralSize,id,kind,members,ok,operation,output,outputSha256,outputSize,sourceSha256,sourceSize,verified")||
        v.kind!=="paragraph-edit"||v.id!==1||v.ok!==true||v.verified!==true||v.sourceSize!==snap.size||v.sourceSha256!==sha||!shaOK(sha)||
        !sameOp(v.operation,op)||!(v.output instanceof ArrayBuffer)||!num(v.outputSize,22,OUTPUT)||v.output.byteLength!==v.outputSize||!shaOK(v.outputSha256)||
        !Array.isArray(v.before)||!Array.isArray(v.after)||!num(v.before.length,1,MAX_PARAS)||!num(v.after.length,1,MAX_PARAS))return false;
    if(!v.before.every((r,i)=>keys(r,"record,text,xmlSha256")&&r.record===i+1&&textOK(r.text,MAX_LINE)&&shaOK(r.xmlSha256)))return false;
    if(v.before.reduce((n,r)=>n+r.text.length,0)>MAX_TEXT)return false;
    const rows=expectedRows(v.before,op);if(!rows||rows.length!==v.after.length||!rows.some(r=>r.text.trim())||rows.reduce((n,r)=>n+r.text.length,0)>MAX_TEXT)return false;
    if(!v.after.every((r,i)=>keys(r,"record,sourceRecord,text,xmlSha256")&&r.record===i+1&&r.sourceRecord===rows[i].sourceRecord&&r.text===rows[i].text&&
        shaOK(r.xmlSha256)&&(rows[i].xmlSha256===null||r.xmlSha256===rows[i].xmlSha256)))return false;
    if(!Array.isArray(v.members)||!num(v.members.length,3,100)||!num(v.centralOffset,1,OUTPUT)||!num(v.centralSize,1,OUTPUT)||v.centralOffset+v.centralSize+22!==v.outputSize)return false;
    const names=new Set();
    for(const m of v.members){
        if(!keys(m,"crc32,dataOffset,name,offset,sha256,size,sourceSha256,sourceSize")||!PARTS.has(m.name)||names.has(m.name)||!num(m.size,1,OUTPUT)||!num(m.sourceSize,1,CAP)||
            !shaOK(m.sha256)||!shaOK(m.sourceSha256)||!/^[a-f0-9]{8}$/.test(m.crc32)||!num(m.offset,0,OUTPUT)||!num(m.dataOffset,1,OUTPUT))return false;
        if(m.name==="word/document.xml"?m.sourceSha256===m.sha256:m.sourceSize!==m.size||m.sourceSha256!==m.sha256)return false;
        names.add(m.name);
    }
    if(!["[Content_Types].xml","_rels/.rels","word/document.xml"].every(n=>names.has(n)))return false;
    const meta={...v};delete meta.output;return enc.encode(JSON.stringify(meta)).byteLength<=REVIEW;
}
// Separate source-only reply from a fresh worker, not metadata supplied by
// the edit result. Match every original label, span, member and full edited
// document XML digest before independently verifying the generated ZIP.
function proofOK(p,snap,sha,op){
    if(!keys(p,"before,editedDocumentSha256,editedDocumentSize,id,kind,members,ok,operation,sourceSha256,sourceSize,verified")||
        p.kind!=="paragraph-source-proof"||p.id!==1||p.ok!==true||p.verified!==true||p.sourceSize!==snap.size||p.sourceSha256!==sha||!shaOK(sha)||
        !sameOp(p.operation,op)||!shaOK(p.editedDocumentSha256)||!num(p.editedDocumentSize,1,CAP)||
        !Array.isArray(p.before)||!num(p.before.length,1,MAX_PARAS)||!Array.isArray(p.members)||!num(p.members.length,3,100))return false;
    if(!p.before.every((r,i)=>keys(r,"record,text,xmlSha256")&&r.record===i+1&&textOK(r.text,MAX_LINE)&&shaOK(r.xmlSha256))||
        p.before.reduce((n,r)=>n+r.text.length,0)>MAX_TEXT)return false;
    const rows=expectedRows(p.before,op);if(!rows||!num(rows.length,1,MAX_PARAS)||!rows.some(r=>r.text.trim())||rows.reduce((n,r)=>n+r.text.length,0)>MAX_TEXT)return false;
    const names=new Set();
    for(const m of p.members){
        if(!keys(m,"name,sha256,size")||!PARTS.has(m.name)||names.has(m.name)||!shaOK(m.sha256)||!num(m.size,1,CAP))return false;
        if(m.name==="word/document.xml"&&m.sha256===p.editedDocumentSha256)return false;
        names.add(m.name);
    }
    return ["[Content_Types].xml","_rels/.rels","word/document.xml"].every(n=>names.has(n))&&enc.encode(JSON.stringify(p)).byteLength<=REVIEW;
}
function proofMatches(data,p,snap,sha,op){
    if(!proofOK(p,snap,sha,op)||!resultOK(data,snap,sha,op)||data.before.length!==p.before.length||data.members.length!==p.members.length)return false;
    if(!p.before.every((b,i)=>b.record===data.before[i].record&&b.text===data.before[i].text&&b.xmlSha256===data.before[i].xmlSha256))return false;
    if(!p.members.every((m,i)=>m.name===data.members[i].name&&m.size===data.members[i].sourceSize&&m.sha256===data.members[i].sourceSha256))return false;
    const doc=data.members.find(m=>m.name==="word/document.xml");
    return doc.size===p.editedDocumentSize&&doc.sha256===p.editedDocumentSha256;
}
const crcTable=Uint32Array.from({length:256},(_,i)=>{let n=i;for(let j=0;j<8;j++)n=n&1?0xedb88320^(n>>>1):n>>>1;return n>>>0;});
const crc=b=>{let c=0xffffffff;for(const x of b)c=crcTable[(c^x)&255]^(c>>>8);return (c^0xffffffff)>>>0;};
function exactName(bytes,at,name){
    const b=enc.encode(name);return at>=0&&at+b.length<=bytes.length&&b.every((x,i)=>bytes[at+i]===x);
}
// Independently check the generated STORED archive's exact records and
// offsets. This is not arbitrary ZIP import; no decompression or extraction.
function storedMembers(data){
    const bytes=new Uint8Array(data.output),d=new DataView(data.output),n=bytes.length,end=n-22,members=[],bad=()=>{throw Error("Generated Word ZIP layout or member integrity mismatch.");};
    const u16=i=>{if(i<0||i+2>n)bad();return d.getUint16(i,true);},u32=i=>{if(i<0||i+4>n)bad();return d.getUint32(i,true);};
    let at=0;
    for(const m of data.members){
        const nl=enc.encode(m.name).length,offset=at+30+nl,stop=offset+m.size,c=parseInt(m.crc32,16);
        if(m.offset!==at||m.dataOffset!==offset||stop>data.centralOffset||u32(at)!==0x04034b50||u16(at+4)!==20||u16(at+6)!==0||u16(at+8)!==0||
            u16(at+10)!==0||u16(at+12)!==33||u32(at+14)!==c||u32(at+18)!==m.size||u32(at+22)!==m.size||u16(at+26)!==nl||u16(at+28)!==0||!exactName(bytes,at+30,m.name))bad();
        const body=bytes.subarray(offset,stop);if(crc(body)!==c)bad();members.push({meta:m,body});at=stop;
    }
    if(at!==data.centralOffset)bad();
    for(const m of data.members){
        const nl=enc.encode(m.name).length,c=parseInt(m.crc32,16);
        if(at+46+nl>end||u32(at)!==0x02014b50||u16(at+4)!==20||u16(at+6)!==20||u16(at+8)!==0||u16(at+10)!==0||u16(at+12)!==0||
            u16(at+14)!==33||u32(at+16)!==c||u32(at+20)!==m.size||u32(at+24)!==m.size||u16(at+28)!==nl||u16(at+30)!==0||
            u16(at+32)!==0||u16(at+34)!==0||u16(at+36)!==0||u32(at+38)!==0||u32(at+42)!==m.offset||!exactName(bytes,at+46,m.name))bad();
        at+=46+nl;
    }
    const count=data.members.length;
    if(at!==end||u32(end)!==0x06054b50||u16(end+4)!==0||u16(end+6)!==0||u16(end+8)!==count||u16(end+10)!==count||
        u32(end+12)!==data.centralSize||u32(end+16)!==data.centralOffset||u16(end+20)!==0)bad();
    return members;
}
// Independent byte-span check of the generated, bounded document member.
// Never uses DOMParser, content interpretation, entities or source XML.
function outputSpans(body){
    const bad=()=>{throw Error("Generated Word paragraph span integrity mismatch.");};
    let i=body[0]===239&&body[1]===187&&body[2]===191?3:0,tags=0,start=null;
    const stack=[],spans=[],decoder=new TextDecoder("utf-8",{fatal:true});
    if(body[i]===60&&body[i+1]===63){let j=i+2;while(j+1<body.length&&j-i<=160&&!(body[j]===63&&body[j+1]===62))j++;if(j+1>=body.length||j-i>160)bad();i=j+2;}
    const add=(a,b)=>{if(a===null||b<=a||spans.length>=MAX_PARAS)bad();spans.push(body.subarray(a,b));};
    while(i<body.length){
        const a=body.indexOf(60,i);if(a<0)break;
        let q=0,j=a+1;
        for(;j<body.length&&j-a<=4096;j++){const c=body[j];if(q){if(c===q)q=0;}else if(c===34||c===39)q=c;else if(c===62)break;}
        if(j>=body.length||j-a>4096||q||++tags>220000)bad();
        const tag=decoder.decode(body.subarray(a,j+1)),m=/^<(\/?)([A-Za-z_][A-Za-z0-9_.:-]{0,127})(?=[\s/>])/.exec(tag);
        if(!m)bad();
        const name=m[2],single=tag.endsWith("/>");
        if(m[1]){
            if(single||stack.at(-1)!==name)bad();
            if(stack.length===3&&stack[1]==="w:body"&&name==="w:p"){add(start,j+1);start=null;}
            stack.pop();
        }else{
            if(stack.length===2&&stack[0]==="w:document"&&stack[1]==="w:body"&&name==="w:p"){
                if(start!==null)bad();if(single)add(a,j+1);else start=a;
            }
            if(!single){if(stack.length>=32)bad();stack.push(name);}
        }
        i=j+1;
    }
    if(stack.length||start!==null||!spans.length)bad();
    return spans;
}
function open(fixed,op){
    if(active?.open||!scope()||!operationOK(op)||fixed&&!attached([fixed]))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalFiles=[...selectedFiles];
    const d=el("dialog",null,document.body);d.className="ws-dialog text-docx-dialog docx-paragraph-edit-dialog";d.setAttribute("aria-label","Edit Word paragraph on device");active=d;
    const header=el("header",null,d);el("strong","Edit Word paragraph on device",header);button("×",header,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Review an editable DOCX copy with exactly one change to stored main-body paragraph order or literal text. Original stays untouched. No upload, model, page rendering, rich formatting or automatic Send.",d);
    el("p",desc(op),d);
    el("small","Only supported plain paragraphs (including blanks, multiple plain runs, literal tabs) and vetted final section properties. Direct paragraph or run formatting, tables, active content, unsupported parts and older DOC are refused. Both original index references are 1-based stored paragraphs, not printed pages. Source and generated ZIP up to 2 MiB, 200 paragraphs, 4,096 characters each. New text is plain and single-paragraph. Unchanged XML spans and other package member payload bytes are preserved, including original metadata and possibly stale thumbnail; ZIP container is rewritten uncompressed.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){const l=el("label","Choose local DOCX",source);picker=el("input",null,l);picker.type="file";picker.accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document";picker.setAttribute("aria-label","Choose local DOCX");}
    const status=el("p","Choose the source and Prepare edited copy to review the change.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Prepare edited copy",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified Word paragraph edit copy",result);
    const summary=el("p","",result),detail=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download DOCX copy",exports,()=>void finish());download.className="ws-primary";
    const controller=new AbortController();
    let busy=false,closed=false,revision=0,reviewed=null,worker=null,pending=null,blobURL=null,revokeTimer=null;
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===originalFiles.length&&originalFiles.every((f,i)=>f===selectedFiles[i]);
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function revoke(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=null;}if(blobURL){URL.revokeObjectURL(blobURL);blobURL=null;}}
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Word edit stopped."));}}
    function clear(){if(reviewed)wipe(reviewed.data.output);reviewed=null;revoke();summary.textContent="";detail.replaceChildren();preview.replaceChildren();result.hidden=true;download.disabled=true;}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();if(picker)picker.value="";
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    }
    d.addEventListener("close",cleanup,{once:true});
    const selected=()=>fixed||picker?.files[0]||null;
    function state(v){busy=v;start.disabled=v||!local(selected());if(picker)picker.disabled=v;download.disabled=v||!reviewed;}
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=local(selected())?"Review the selected local DOCX; then Prepare edited copy.":"Choose one supported local DOCX up to 2 MiB.";if(!busy)state(false);}});
    function snapshot(){const f=selected();if(!local(f))throw Error("Choose one supported local DOCX up to 2 MiB.");return {revision,file:f,name:f.name,size:f.size,mtime:f.lastModified};}
    function same(s){const f=selected();return visible()&&revision===s.revision&&f===s.file&&f?.name===s.name&&f.size===s.size&&f.lastModified===s.mtime&&local(f);}
    function requireSame(s){if(!same(s))throw Error("The source selection or workspace changed. Prepare again.");}
    async function confirmSession(s){
        requireSame(s);const abort=new AbortController(),stop=()=>abort.abort(),signal=controller.signal;
        signal.addEventListener("abort",stop,{once:true});if(signal.aborted)stop();const timer=setTimeout(stop,SOURCE_MS);
        try{const response=await workspaceFetch("/api/session",{method:"GET",cache:"no-store",mode:"same-origin",credentials:"same-origin",redirect:"error",signal:abort.signal});
            if(!response.ok||(await response.json())?.ok!==true)throw Error("The current workspace could not be confirmed.");requireSame(s);
        }finally{clearTimeout(timer);signal.removeEventListener("abort",stop);}
    }
    function readHash(file,keep=false){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal,reader=new FileReader();let done=false,held=null,timer=0;
            const finish=(error,sha256)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);const bytes=!error&&keep?held:null;if(!bytes)wipe(held);held=null;error?reject(error):resolve({sha256,bytes});};
            const stop=()=>{finish(Error("Selected Word read or digest stopped/timed out."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected Word file."));}};
            reader.onerror=()=>finish(Error("Could not read the selected Word file."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function hash(bytes,ms=SOURCE_MS){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error("Word copy verification stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted||ms<=0){stop();return;}timer=setTimeout(stop,ms);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the Word copy.")));}catch{finish(Error("Could not verify the Word copy."));}
        });
    }
    async function verifySource(s,sha){requireSame(s);const v=await readHash(s.file);requireSame(s);if(v.sha256!==sha)throw Error("The selected Word file changed. Prepare again.");}
    async function verifyOutput(data,s){
        requireSame(s);const deadline=performance.now()+SOURCE_MS;
        const digest=async bytes=>{requireSame(s);const h=await hash(bytes,deadline-performance.now());requireSame(s);return h;};
        if(await digest(data.output)!==data.outputSha256)throw Error("Generated Word copy integrity mismatch.");
        const members=storedMembers(data),word=members.find(x=>x.meta.name==="word/document.xml");
        for(const m of members)if(await digest(m.body)!==m.meta.sha256)throw Error("Generated Word member hash mismatch.");
        const spans=outputSpans(word.body);
        if(spans.length!==data.after.length)throw Error("Generated Word paragraph count mismatch.");
        for(let i=0;i<spans.length;i++)if(await digest(spans[i])!==data.after[i].xmlSha256)throw Error("Generated Word paragraph span hash mismatch.");
        const rows=expectedRows(data.before,op);
        for(let i=0;i<rows.length;i++)if(rows[i].xmlSha256===null){
            const expected=enc.encode(newXml(rows[i].text));
            try{if(await digest(expected)!==data.after[i].xmlSha256)throw Error("Generated Word literal insertion did not match your request.");}finally{wipe(expected);}
        }
    }
    function job(buffer,action,deadline){
        return new Promise((resolve,reject)=>{
            const ms=deadline-performance.now();
            if(ms<=0||worker||!visible()){reject(Error("Word edit exceeded its time limit or scope changed."));return;}
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Word edit exceeded its time limit.")),ms);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local Word paragraph worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            const kind=action==="source-proof"?"paragraph-source-proof":"paragraph-edit";
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind===kind)finish(null,v);else{wipe(v?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Word edit failed."));}};
            try{worker.postMessage({id:1,action,operation:op,buffer},[buffer]);}catch(error){finish(error);}
        });
    }
    function present(data,s,sha,proof){
        // No await after the final authenticated scope check.
        reviewed={data,snap:s,sha,proof};
        summary.textContent=desc(op)+". "+data.before.length+" original → "+data.after.length+" edited paragraphs; "+(data.members.length-1)+" untouched package member payloads byte-verified; "+data.outputSize+" bytes.";
        el("p","Source: "+literal(s.name)+" · "+data.sourceSize+" bytes · SHA-256 "+data.sourceSha256,detail);
        el("p","Edited copy SHA-256: "+data.outputSha256,detail);
        const memberDetails=el("details",null,detail);el("summary","Verified member payload hashes",memberDetails);
        for(const m of data.members){
            el("p",m.name+" · "+(m.name==="word/document.xml"?"edited main-body XML":"unchanged payload")+" · before "+m.sourceSize+" bytes "+m.sourceSha256+" · after "+m.size+" bytes "+m.sha256,memberDetails);
        }
        el("small","Review every stored paragraph. Quotes disclose blanks and whitespace; stored text, not visual Word layout or printed pages.",preview);
        const controls=el("nav",null,preview),prev=button("Previous paragraphs",controls,()=>paint(page-1)),label=el("span","",controls),next=button("Next paragraphs",controls,()=>paint(page+1));
        const group=el("div",null,preview);group.className="text-docx-preview";group.tabIndex=0;group.setAttribute("aria-label","Original and edited paragraphs");
        let page=0;const size=10,pages=Math.ceil(Math.max(data.before.length,data.after.length)/size);
        function paint(p){
            if(!visible()||reviewed?.data!==data||!num(p,0,pages-1))return;page=p;group.replaceChildren();
            for(const [heading,rows,after] of [["Original stored paragraphs",data.before,false],["Edited stored paragraphs",data.after,true]]){
                el("strong",heading,group);for(const row of rows.slice(page*size,(page+1)*size)){
                    const r=el("div",null,group);el("small","Paragraph "+row.record+(after?row.sourceRecord===null?" · new literal":" · original paragraph "+row.sourceRecord:""),r);el("pre",literal(row.text),r);
                }
            }
            label.textContent="Review page "+(page+1)+" of "+pages;prev.disabled=page===0;next.disabled=page===pages-1;
        }
        paint(0);result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading the selected local DOCX…";
        let buffer=null,proofBuffer=null,data=null;
        try{const s=snapshot();await confirmSession(s);requireSame(s);
            const v=await readHash(s.file,true);buffer=v.bytes;requireSame(s);
            status.textContent="Checking plain Word paragraphs, preparing and independently verifying the copy…";
            const deadline=performance.now()+JOB_MS;
            proofBuffer=buffer.slice(0);
            const original=await job(proofBuffer,"source-proof",deadline);requireSame(s);
            if(!proofOK(original,s,v.sha256,op))throw Error("Invalid original Word source proof.");
            // Keep a private bounded snapshot, separate from worker/DOM
            // observers and the subsequent edit reply.
            const proof=JSON.parse(JSON.stringify(original));
            data=await job(buffer,"edit",deadline);requireSame(s);
            if(!resultOK(data,s,v.sha256,op))throw Error("Invalid verified Word paragraph edit result.");
            if(!proofMatches(data,proof,s,v.sha256,op))throw Error("Original Word paragraph or member proof mismatch.");
            await verifyOutput(data,s);await verifySource(s,v.sha256);await confirmSession(s);requireSame(s);
            if(!proofMatches(data,proof,s,v.sha256,op))throw Error("Original Word paragraph or member proof mismatch.");
            present(data,s,v.sha256,proof);data=null;status.textContent="Review the full paragraph change. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No copy downloaded; your draft is retained.";}}
        finally{wipe(buffer);wipe(proofBuffer);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking original source, verified copy and current workspace…";
        try{requireSame(r.snap);if(!resultOK(r.data,r.snap,r.sha,op))throw Error("Invalid verified Word paragraph edit result.");
            await verifySource(r.snap,r.sha);
            if(!proofMatches(r.data,r.proof,r.snap,r.sha,op))throw Error("Original Word paragraph or member proof mismatch.");
            await verifyOutput(r.data,r.snap);await confirmSession(r.snap);requireSame(r.snap);
            if(!proofMatches(r.data,r.proof,r.snap,r.sha,op))throw Error("Original Word paragraph or member proof mismatch.");
            if(reviewed!==r||!visible())return;
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}));
            const a=el("a",null,d);a.href=blobURL;a.download="document-edited-copy.docx";a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed Word copy downloaded. Original and chat draft unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No copy downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||start).focus();return true;
}
})();
