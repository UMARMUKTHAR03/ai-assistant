/* Exact private local DOCX paragraph edit-copy. No upload, model, original
   overwrite, saved-file mutation, general XML editor or automatic Send. */
(()=>{
"use strict";
const LITERAL_URL="/docx-device/2.0.1-1ee8648a570a-0e27a928cb68/literal-edit-79c20dd1ff7b.js";
const CELL_URL="/docx-device/2.0.1-1ee8648a570a-0e27a928cb68/cell-value-9088ef165347.js";
const DIRECT_URL="/docx-device/2.0.1-1ee8648a570a-0e27a928cb68/direct-format-b1ae85e7b972.js";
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
function literalOperationOK(o){
    if(!o||o.kind!=="literal-replace"||!textOK(o.find,MAX_LITERAL,true)||!o.find.trim()||!textOK(o.replacement,MAX_LITERAL,true)||
        /[\t\r\n]/.test(o.find)||/[\t\r\n]/.test(o.replacement)||o.find===o.replacement)return false;
    if(o.where==="paragraph")return keys(o,"find,index,kind,replacement,where")&&num(o.index,1,MAX_PARAS);
    return o.where==="cell"&&keys(o,"column,find,kind,replacement,row,table,where")&&num(o.table,1,20)&&num(o.row,1,100)&&num(o.column,1,20);
}
function directOperationOK(o){return keys(o,"enabled,index,kind,property")&&o.kind==="direct-format"&&num(o.index,1,MAX_PARAS)&&["bold","italic"].includes(o.property)&&typeof o.enabled==="boolean";}
function cellValueOperationOK(o){return keys(o,"column,kind,row,table,value")&&o.kind==="cell-value"&&num(o.table,1,20)&&num(o.row,1,100)&&num(o.column,1,20)&&textOK(o.value,MAX_LITERAL,true)&&!/[\t\r\n]/.test(o.value);}
function operationOK(o){
    if(o?.kind==="cell-value")return cellValueOperationOK(o);
    if(o?.kind==="direct-format")return directOperationOK(o);
    if(o?.kind==="literal-replace")return literalOperationOK(o);
    if(!num(o?.index,1,MAX_PARAS))return false;
    if(o.kind==="delete")return keys(o,"index,kind");
    if(o.kind==="replace")return keys(o,"index,kind,text")&&textOK(o.text,MAX_LITERAL,true);
    if(o.kind==="insert")return keys(o,"index,kind,position,text")&&["before","after"].includes(o.position)&&textOK(o.text,MAX_LITERAL,true);
    if(o.kind==="move")return keys(o,"index,kind,position,target")&&["before","after"].includes(o.position)&&num(o.target,1,MAX_PARAS)&&o.index!==o.target;
    return false;
}
const sameOp=(a,b)=>operationOK(a)&&operationOK(b)&&a.kind===b.kind&&(a.kind==="cell-value"?a.table===b.table&&a.row===b.row&&a.column===b.column&&a.value===b.value:a.kind==="direct-format"?a.index===b.index&&a.property===b.property&&a.enabled===b.enabled:a.kind==="literal-replace"?
    a.where===b.where&&a.index===b.index&&a.table===b.table&&a.row===b.row&&a.column===b.column&&a.find===b.find&&a.replacement===b.replacement:
    a.index===b.index&&a.text===b.text&&a.position===b.position&&a.target===b.target);
const Q=/"(?:[^"\\\x00-\x1f]|\\["\\/bfnrt]|\\u[0-9a-fA-F]{4})*"/.source,I="([0-9]{1,3})",DOC="(?:DOCX(?: file)?|Word document)";
const forms=[
    [new RegExp("^Set cell in table "+I+" row "+I+" column "+I+" of this "+DOC+" to ("+Q+")[.!]?$","i"),m=>({kind:"cell-value",table:Number(m[1]),row:Number(m[2]),column:Number(m[3]),value:JSON.parse(m[4])}),"cell-value"],
    [new RegExp("^Clear cell in table "+I+" row "+I+" column "+I+" of this "+DOC+"[.!]?$","i"),m=>({kind:"cell-value",table:Number(m[1]),row:Number(m[2]),column:Number(m[3]),value:""}),"cell-value"],
    [new RegExp("^இந்த DOCX கோப்பில் அட்டவணை "+I+" வரிசை "+I+" நெடுவரிசை "+I+" இல் உள்ள கலத்தை ("+Q+") என மாற்று[.!]?$","iu"),m=>({kind:"cell-value",table:Number(m[1]),row:Number(m[2]),column:Number(m[3]),value:JSON.parse(m[4])}),"cell-value"],
    [new RegExp("^இந்த DOCX கோப்பில் அட்டவணை "+I+" வரிசை "+I+" நெடுவரிசை "+I+" இல் உள்ள கலத்தை காலியாக்கு[.!]?$","iu"),m=>({kind:"cell-value",table:Number(m[1]),row:Number(m[2]),column:Number(m[3]),value:""}),"cell-value"],
    [new RegExp("^Set (bold|italic) (on|off) for paragraph "+I+" in this "+DOC+"[.!]?$","i"),m=>({kind:"direct-format",property:m[1].toLowerCase(),enabled:m[2].toLowerCase()==="on",index:Number(m[3])}),"direct-format"],
    [new RegExp("^இந்த DOCX கோப்பில் பத்தி "+I+" க்கு (தடித்த எழுத்தை|சாய்வு எழுத்தை) (இயக்கு|முடக்கு)[.!]?$","iu"),m=>({kind:"direct-format",index:Number(m[1]),property:m[2]==="தடித்த எழுத்தை"?"bold":"italic",enabled:m[3]==="இயக்கு"}),"direct-format"],
    [new RegExp("^Replace text ("+Q+") with ("+Q+") in paragraph "+I+" of this "+DOC+"[.!]?$","i"),m=>({kind:"literal-replace",where:"paragraph",index:Number(m[3]),find:JSON.parse(m[1]),replacement:JSON.parse(m[2])}),true],
    [new RegExp("^Replace text ("+Q+") with ("+Q+") in table "+I+" row "+I+" column "+I+" of this "+DOC+"[.!]?$","i"),m=>({kind:"literal-replace",where:"cell",table:Number(m[3]),row:Number(m[4]),column:Number(m[5]),find:JSON.parse(m[1]),replacement:JSON.parse(m[2])}),true],
    [new RegExp("^இந்த DOCX கோப்பில் பத்தி "+I+" இல் ("+Q+") என்பதை ("+Q+") என மாற்று[.!]?$","iu"),m=>({kind:"literal-replace",where:"paragraph",index:Number(m[1]),find:JSON.parse(m[2]),replacement:JSON.parse(m[3])}),true],
    [new RegExp("^இந்த DOCX கோப்பில் அட்டவணை "+I+" வரிசை "+I+" நெடுவரிசை "+I+" இல் ("+Q+") என்பதை ("+Q+") என மாற்று[.!]?$","iu"),m=>({kind:"literal-replace",where:"cell",table:Number(m[1]),row:Number(m[2]),column:Number(m[3]),find:JSON.parse(m[4]),replacement:JSON.parse(m[5])}),true],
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
    for(const [re,read,mode] of forms){
        const m=re.exec(t);if(!m)continue;
        const invalid=mode?{kind:mode==="cell-value"?"cell-value":mode==="direct-format"?"direct-format":"literal-replace",invalid:true}:{invalid:true};
        try{const op=read(m);return operationOK(op)?op:invalid;}catch{return invalid;}
    }
    // No independent broad synonym matcher: the existing final shared
    // private-file refusal layer handles clearly unsupported local actions.
    return null;
}
// The shared fallback's selected-document roles cover paragraphs, but
// not bare table coordinates. Treat this narrow, physically addressed
// literal imperative with a selected DOCX as refusal-only if the exact
// source-qualified grammar did not match. Consume entire quoted operands;
// their contents cannot supply a compound action or location.
const ADDRESS_SEP="(?:\\s*,\\s*|\\s+)";
const unqualifiedTable=[
    new RegExp("^Replace (?:(?:the )?text )?("+Q+") with ("+Q+") in table "+I+ADDRESS_SEP+"row "+I+ADDRESS_SEP+"column "+I+"(?=$|[\\s.,!?;&])","i"),
    new RegExp("^அட்டவணை "+I+ADDRESS_SEP+"வரிசை "+I+ADDRESS_SEP+"நெடுவரிசை "+I+" இல் ("+Q+") என்பதை ("+Q+") என மாற்று(?=$|[\\s.,!?;&])","iu")
];
const laterWordAction=/^(?:[ \t]+(?:and then|then|and)\s+|[ \t]*[;,.!?&\r\n]\s*(?:then\s+)?)(?:please\s+)?(?:upload|send|share|save|export|download|publish|post|replace|edit|delete|remove|format|insert|add|move|summari[sz]e|create|show|open|write)\b/i;
const laterTamilAction=/^(?:[ \t]+(?:பிறகு|மற்றும்)\s+|[ \t]*[;,.!?&\r\n]\s*(?:(?:பிறகு|மற்றும்)\s+)?)(?:பதிவேற்று|அனுப்பு|சேமி|பகிர்|மாற்று|திருத்து|நீக்கு|சேர்)(?:\s|$|[.!?])/u;
// Refusal only for an explicitly local, addressed paragraph direct
// formatting request that is not one of the complete supported commands.
// Ordinary questions, code, remote-source and unrelated formatting remain
// outside this narrow path. No inferred operation or permission.
// Common finite ordinal and source wording is clarification-only;
// the executable operation still requires an explicit numeric index.
const DIRECT_ADDRESS="(?:(?:the )?paragraph (?:number )?[0-9]{1,3}|(?:the )?(?:first|second|third|fourth|fifth|last|[0-9]{1,3}(?:st|nd|rd|th)) paragraph)";
const directNearEN=new RegExp("^(?:set (?:direct )?(?:bold|italic) (?:on|off) (?:for|in|on) "+DIRECT_ADDRESS+"|(?:make|set) "+DIRECT_ADDRESS+" (?:(?:to|as) )?(?:not )?(?:bold|italic)|(?:bold|unbold|italicize|italicise) "+DIRECT_ADDRESS+"|(?:remove|clear|apply) (?:direct )?(?:bold|italic)(?: formatting)? (?:from|to|in|on) "+DIRECT_ADDRESS+"|format "+DIRECT_ADDRESS+" (?:as|in) (?:bold|italic))(?=$|[\\s.,!?;&])","i");
const directNearSource=new RegExp("^[ \t]+(?:in|of|from) (?:this(?: attached| selected)?|my|our|the(?: attached| selected| local)?|attached|selected|local) (?:DOCX(?: file| document)?|Word (?:document|file))(?=$|[\\s.,!?;&])","i");
const TA_DIRECT_SOURCE="(?:இந்த|இணைத்த|தேர்ந்தெடுத்த) DOCX கோப்பில் ";
const directNearTA=new RegExp("^(?:"+TA_DIRECT_SOURCE+")?(?:பத்தி "+I+" க்கு|(?:முதல்|இரண்டாவது|மூன்றாவது|கடைசி) பத்திக்கு) (?:தடித்த எழுத்தை|சாய்வு எழுத்தை) (?:இயக்கு|முடக்கு|மாற்று)(?=$|[\\s.,!?;&])","iu");
function directFormatRefusal(raw,files){
    if(typeof raw!=="string"||!Array.isArray(files))return false;
    const text=raw.trim().replace(/^please +/i,""),bounded=text.slice(0,4096);
    const selected=files.some(f=>safeName(f?.name));
    const en=directNearEN.exec(bounded),ta=directNearTA.exec(bounded);
    if(!en&&!ta)return false;
    const match=en||ta;let rest=bounded.slice(match[0].length),explicit=Boolean(ta&&new RegExp("^"+TA_DIRECT_SOURCE,"iu").test(match[0]));
    if(en){const local=directNearSource.exec(rest);if(local){explicit=true;rest=rest.slice(local[0].length);}}
    const tail=rest.trim();
    return (selected||explicit)&&(text.length===bounded.length&&(!tail||/^[.!?]$/.test(tail))||laterWordAction.test(rest)||laterTamilAction.test(rest));
}
const cellNearEN=new RegExp("^(?:set|fill|clear) (?:the )?cell (?:in )?table "+I+ADDRESS_SEP+"row "+I+ADDRESS_SEP+"column "+I+"(?=$|[\\s.,!?;&])","i");
const cellNearTA=new RegExp("^(?:இந்த DOCX கோப்பில் )?அட்டவணை "+I+ADDRESS_SEP+"வரிசை "+I+ADDRESS_SEP+"நெடுவரிசை "+I+" இல் உள்ள கலத்தை(?=$|[\\s.,!?;&])","iu");
function cellValueRefusal(raw,files){
    if(typeof raw!=="string"||!Array.isArray(files))return false;
    const text=raw.trim().replace(/^please +/i,""),bounded=text.slice(0,4096),m=cellNearEN.exec(bounded),ta=cellNearTA.exec(bounded);
    if(!m&&!ta)return false;
    let rest=bounded.slice((m||ta)[0].length),explicit=Boolean(ta&&ta[0].startsWith("இந்த DOCX கோப்பில் "));
    if(m){const local=directNearSource.exec(rest);if(local){explicit=true;rest=rest.slice(local[0].length);}}
    if(!explicit&&!files.some(f=>safeName(f?.name)))return false;
    const operand=new RegExp("^ +(?:to|with) ("+Q+")(?=$|[\\s.,!?;&])","i").exec(rest)||
        new RegExp("^ +("+Q+") என மாற்று(?=$|[\\s.,!?;&])","u").exec(rest);
    if(operand)rest=rest.slice(operand[0].length);
    const tail=rest.trim();
    return explicit||text.length===bounded.length&&(!tail||/^[.!?]$/.test(tail)||tail==="காலியாக்கு")||laterWordAction.test(rest)||laterTamilAction.test(rest);
}
function intentForFiles(raw,files){
    const exact=intent(raw);if(exact)return exact;
    if(cellValueRefusal(raw,files))return {kind:"cell-value",invalid:true};
    if(directFormatRefusal(raw,files))return {kind:"direct-format",invalid:true};
    // Filename context here never authorizes a read or operation; actual
    // execution still requires the original genuine File WeakSet and scope.
    if(typeof raw!=="string"||!Array.isArray(files)||!files.some(f=>safeName(f?.name)))return null;
    const text=raw.trim().replace(/^please +/i,""),bounded=text.slice(0,4096);
    for(const re of unqualifiedTable){
        const m=re.exec(bounded);if(!m)continue;
        const rest=bounded.slice(m[0].length),tail=rest.trim();
        if(text.length===bounded.length&&(!tail||/^[.!?]$/.test(tail))||laterWordAction.test(rest)||laterTamilAction.test(rest))
            return {kind:"literal-replace",invalid:true};
    }
    return null;
}
window.docxParagraphEditAllowed=scope;
window.docxParagraphEditDraftRoute=(raw,files)=>{
    const op=intentForFiles(raw,files);if(!op||!scope()||!Array.isArray(files))return null;
    const action=op.invalid?"refuse":attached(files)?"edit":files.length?"refuse":"missing";
    return op.kind==="cell-value"?"cell-"+action:op.kind==="direct-format"?"direct-"+action:op.kind==="literal-replace"?"literal-"+action:action;
};
window.routeDeviceDocxParagraphEdit=(raw,files)=>{
    const op=intentForFiles(raw,files);if(!op)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(op.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(files)){
        showTurnStatus(op.kind==="cell-value"?'Use one exact Word Set cell or Clear cell command, one genuine local DOCX up to 2 MiB and an ordinary signed-in General chat. No file or chat sent; your draft is retained.':op.kind==="direct-format"?'Use one exact Set bold/italic on/off for paragraph command, one genuine local DOCX up to 2 MiB and an ordinary signed-in General chat. No file or chat sent; your draft is retained.':op.kind==="literal-replace"?'Use one exact DOCX literal text replacement, one genuine local DOCX up to 2 MiB and an ordinary signed-in General chat. No file or chat sent; your draft is retained.':'Use one exact DOCX paragraph command, one genuine local DOCX up to 2 MiB and an ordinary signed-in General chat. No file or chat sent; your draft is retained.',true);return true;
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
const desc=op=>op.kind==="cell-value"?(op.value===""?"Clear":"Set to "+literal(op.value))+" · original table "+op.table+" row "+op.row+" column "+op.column:op.kind==="direct-format"?"Set direct "+op.property+" "+(op.enabled?"on":"off")+" for original body paragraph "+op.index+" (normal and complex-script text runs)":op.kind==="literal-replace"?"Replace "+literal(op.find)+" with "+literal(op.replacement)+" at original "+(op.where==="paragraph"?"body paragraph "+op.index:"table "+op.table+", row "+op.row+", column "+op.column):op.kind==="delete"?"Delete original paragraph "+op.index:op.kind==="replace"?"Replace original paragraph "+op.index+" with "+literal(op.text):op.kind==="insert"?"Insert "+literal(op.text)+" "+op.position+" original paragraph "+op.index:"Move original paragraph "+op.index+" "+op.position+" original paragraph "+op.target;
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
function rowAddress(a){
    if(typeof a!=="string")return false;
    const p=/^p([1-9][0-9]{0,2})$/.exec(a),c=/^t([1-9][0-9]?)\.r([1-9][0-9]{0,2})\.c([1-9][0-9]?)\.p([1-9][0-9]{0,2})$/.exec(a);
    return Boolean(p&&num(Number(p[1]),1,MAX_PARAS)||c&&num(Number(c[1]),1,20)&&num(Number(c[2]),1,100)&&num(Number(c[3]),1,20)&&num(Number(c[4]),1,MAX_PARAS));
}
function literalRows(before,op){
    if(!literalOperationOK(op)||!Array.isArray(before)||!num(before.length,1,MAX_PARAS)||
        !before.every((r,i)=>keys(r,"address,record,text,xmlSha256")&&r.record===i+1&&rowAddress(r.address)&&textOK(r.text,MAX_LINE)&&shaOK(r.xmlSha256))||
        new Set(before.map(r=>r.address)).size!==before.length||before.reduce((n,r)=>n+r.text.length,0)>MAX_TEXT)return null;
    let found=null;
    for(let i=0;i<before.length;i++){
        const r=before[i],selected=op.where==="paragraph"?r.address==="p"+op.index:r.address.startsWith("t"+op.table+".r"+op.row+".c"+op.column+".p");
        if(!selected)continue;
        const at=r.text.indexOf(op.find);
        if(at<0)continue;
        if(found||r.text.indexOf(op.find,at+1)>=0)return null;
        found={i,at};
    }
    if(!found)return null;
    const out=before.map(r=>({record:r.record,sourceRecord:r.record,address:r.address,text:r.text,xmlSha256:r.xmlSha256}));
    const row=out[found.i];row.text=row.text.slice(0,found.at)+op.replacement+row.text.slice(found.at+op.find.length);row.xmlSha256=null;
    if(!out.every(r=>r.text.length<=MAX_LINE)||out.reduce((n,r)=>n+r.text.length,0)>MAX_TEXT||!out.some(r=>r.text.trim()))return null;
    return out;
}
function cellValueRows(before,op){
    if(!cellValueOperationOK(op)||!Array.isArray(before)||!num(before.length,1,MAX_PARAS)||
        !before.every((r,i)=>keys(r,"address,record,text,xmlSha256")&&r.record===i+1&&rowAddress(r.address)&&textOK(r.text,MAX_LINE)&&shaOK(r.xmlSha256))||
        new Set(before.map(r=>r.address)).size!==before.length||before.reduce((n,r)=>n+r.text.length,0)>MAX_TEXT)return null;
    const prefix="t"+op.table+".r"+op.row+".c"+op.column+".p",chosen=before.filter(r=>r.address.startsWith(prefix));
    if(chosen.length!==1||chosen[0].address!==prefix+"1"||!textOK(chosen[0].text,MAX_LITERAL,true)||/[\t\r\n]/.test(chosen[0].text)||chosen[0].text===op.value)return null;
    const out=before.map(r=>({record:r.record,sourceRecord:r.record,address:r.address,text:r===chosen[0]?op.value:r.text,xmlSha256:r===chosen[0]?null:r.xmlSha256}));
    if(!out.every(r=>r.text.length<=MAX_LINE)||out.reduce((n,r)=>n+r.text.length,0)>MAX_TEXT||!out.some(r=>r.text.trim()))return null;
    return out;
}
const addressedTextRows=(before,op)=>op.kind==="cell-value"?cellValueRows(before,op):literalRows(before,op);
function literalResultOK(v,snap,sha,op){
    if(!keys(v,"after,before,centralOffset,centralSize,id,kind,members,ok,operation,output,outputSha256,outputSize,sourceSha256,sourceSize,verified")||
        v.kind!==(op.kind==="cell-value"?"cell-value-word-edit":"literal-word-edit")||v.id!==1||v.ok!==true||v.verified!==true||v.sourceSize!==snap.size||v.sourceSha256!==sha||!shaOK(sha)||
        !sameOp(v.operation,op)||!(v.output instanceof ArrayBuffer)||!num(v.outputSize,22,OUTPUT)||v.output.byteLength!==v.outputSize||!shaOK(v.outputSha256))return false;
    const rows=addressedTextRows(v.before,op);
    if(!rows||!Array.isArray(v.after)||v.after.length!==rows.length||!v.after.every((r,i)=>keys(r,"address,record,sourceRecord,text,xmlSha256")&&
        r.record===i+1&&r.sourceRecord===i+1&&r.address===rows[i].address&&r.text===rows[i].text&&shaOK(r.xmlSha256)&&
        (rows[i].xmlSha256===null?r.xmlSha256!==v.before[i].xmlSha256:r.xmlSha256===rows[i].xmlSha256)))return false;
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
function literalProofOK(p,snap,sha,op){
    if(!keys(p,"before,editedDocumentSha256,editedDocumentSize,id,kind,members,ok,operation,sourceSha256,sourceSize,verified")||
        p.kind!==(op.kind==="cell-value"?"cell-value-word-source-proof":"literal-word-source-proof")||p.id!==1||p.ok!==true||p.verified!==true||p.sourceSize!==snap.size||p.sourceSha256!==sha||!shaOK(sha)||
        !sameOp(p.operation,op)||!shaOK(p.editedDocumentSha256)||!num(p.editedDocumentSize,1,CAP)||!addressedTextRows(p.before,op)||
        !Array.isArray(p.members)||!num(p.members.length,3,100))return false;
    const names=new Set();
    for(const m of p.members){
        if(!keys(m,"name,sha256,size")||!PARTS.has(m.name)||names.has(m.name)||!shaOK(m.sha256)||!num(m.size,1,CAP))return false;
        if(m.name==="word/document.xml"&&m.sha256===p.editedDocumentSha256)return false;
        names.add(m.name);
    }
    return ["[Content_Types].xml","_rels/.rels","word/document.xml"].every(n=>names.has(n))&&enc.encode(JSON.stringify(p)).byteLength<=REVIEW;
}
const RUN_FLAGS=["b","bCs","i","iCs"];
const boolState=v=>v===null||typeof v==="boolean";
function directRows(before,runs,op){
    if(!directOperationOK(op)||!Array.isArray(before)||!num(before.length,1,MAX_PARAS)||
        !before.every((r,i)=>keys(r,"address,record,text,xmlSha256")&&r.record===i+1&&rowAddress(r.address)&&textOK(r.text,MAX_LINE)&&shaOK(r.xmlSha256))||
        new Set(before.map(r=>r.address)).size!==before.length||before.reduce((n,r)=>n+r.text.length,0)>MAX_TEXT)return null;
    const address="p"+op.index,target=before.find(r=>r.address===address);
    if(!target?.text.trim()||!Array.isArray(runs)||!num(runs.length,1,100)||!runs.every((r,i)=>keys(r,"b,bCs,i,iCs,index,text")&&num(r.index,1,100)&&
        (!i||runs[i-1].index<r.index)&&textOK(r.text,MAX_LINE)&&r.text.length>0&&RUN_FLAGS.every(k=>boolState(r[k])))||runs.map(r=>r.text).join("")!==target.text)return null;
    const flags=op.property==="bold"?["b","bCs"]:["i","iCs"];
    if(runs.every(r=>flags.every(k=>r[k]===op.enabled)))return null;
    const afterRuns=runs.map(r=>({...r,[flags[0]]:op.enabled,[flags[1]]:op.enabled}));
    return {address,afterRuns};
}
function sameRuns(a,b){
    return Array.isArray(a)&&Array.isArray(b)&&a.length===b.length&&a.every((r,i)=>keys(b[i],"b,bCs,i,iCs,index,text")&&
        r.index===b[i].index&&r.text===b[i].text&&RUN_FLAGS.every(k=>r[k]===b[i][k]));
}
function directResultOK(v,snap,sha,op){
    if(!keys(v,"after,afterRuns,before,beforeRuns,centralOffset,centralSize,id,kind,members,ok,operation,output,outputSha256,outputSize,sourceSha256,sourceSize,verified")||
        v.kind!=="direct-word-format"||v.id!==1||v.ok!==true||v.verified!==true||v.sourceSize!==snap.size||v.sourceSha256!==sha||!shaOK(sha)||
        !sameOp(v.operation,op)||!(v.output instanceof ArrayBuffer)||!num(v.outputSize,22,OUTPUT)||v.output.byteLength!==v.outputSize||!shaOK(v.outputSha256))return false;
    const expected=directRows(v.before,v.beforeRuns,op);
    if(!expected||!sameRuns(expected.afterRuns,v.afterRuns)||!Array.isArray(v.after)||v.after.length!==v.before.length||
        !v.after.every((r,i)=>keys(r,"address,record,sourceRecord,text,xmlSha256")&&r.record===i+1&&r.sourceRecord===i+1&&
        r.address===v.before[i].address&&r.text===v.before[i].text&&shaOK(r.xmlSha256)&&
        (r.address===expected.address?r.xmlSha256!==v.before[i].xmlSha256:r.xmlSha256===v.before[i].xmlSha256)))return false;
    if(!Array.isArray(v.members)||!num(v.members.length,3,100)||!num(v.centralOffset,1,OUTPUT)||!num(v.centralSize,1,OUTPUT)||v.centralOffset+v.centralSize+22!==v.outputSize)return false;
    const names=new Set();
    for(const m of v.members){
        if(!keys(m,"crc32,dataOffset,name,offset,sha256,size,sourceSha256,sourceSize")||!PARTS.has(m.name)||names.has(m.name)||!num(m.size,1,OUTPUT)||!num(m.sourceSize,1,CAP)||
            !shaOK(m.sha256)||!shaOK(m.sourceSha256)||!/^[a-f0-9]{8}$/.test(m.crc32)||!num(m.offset,0,OUTPUT)||!num(m.dataOffset,1,OUTPUT))return false;
        if(m.name==="word/document.xml"?m.sourceSha256===m.sha256:m.sourceSize!==m.size||m.sourceSha256!==m.sha256)return false;names.add(m.name);
    }
    if(!["[Content_Types].xml","_rels/.rels","word/document.xml"].every(n=>names.has(n)))return false;
    const meta={...v};delete meta.output;return enc.encode(JSON.stringify(meta)).byteLength<=REVIEW;
}
function directProofOK(p,snap,sha,op){
    if(!keys(p,"before,beforeRuns,editedDocumentSha256,editedDocumentSize,id,kind,members,ok,operation,sourceSha256,sourceSize,verified")||
        p.kind!=="direct-word-format-proof"||p.id!==1||p.ok!==true||p.verified!==true||p.sourceSize!==snap.size||p.sourceSha256!==sha||!shaOK(sha)||
        !sameOp(p.operation,op)||!shaOK(p.editedDocumentSha256)||!num(p.editedDocumentSize,1,CAP)||!directRows(p.before,p.beforeRuns,op)||
        !Array.isArray(p.members)||!num(p.members.length,3,100))return false;
    const names=new Set();
    for(const m of p.members){
        if(!keys(m,"name,sha256,size")||!PARTS.has(m.name)||names.has(m.name)||!shaOK(m.sha256)||!num(m.size,1,CAP))return false;
        if(m.name==="word/document.xml"&&m.sha256===p.editedDocumentSha256)return false;names.add(m.name);
    }
    return ["[Content_Types].xml","_rels/.rels","word/document.xml"].every(n=>names.has(n))&&enc.encode(JSON.stringify(p)).byteLength<=REVIEW;
}
function resultOK(v,snap,sha,op){
    if(op?.kind==="direct-format")return directResultOK(v,snap,sha,op);
    if(op?.kind==="literal-replace"||op?.kind==="cell-value")return literalResultOK(v,snap,sha,op);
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
    if(op?.kind==="direct-format")return directProofOK(p,snap,sha,op);
    if(op?.kind==="literal-replace"||op?.kind==="cell-value")return literalProofOK(p,snap,sha,op);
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
    if(!p.before.every((b,i)=>b.record===data.before[i].record&&b.text===data.before[i].text&&b.xmlSha256===data.before[i].xmlSha256&&(!["literal-replace","direct-format","cell-value"].includes(op.kind)||b.address===data.before[i].address)))return false;
    if(op.kind==="direct-format"&&!sameRuns(p.beforeRuns,data.beforeRuns))return false;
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
function outputSpans(body,addressed=false){
    const bad=()=>{throw Error("Generated Word paragraph span integrity mismatch.");};
    let i=body[0]===239&&body[1]===187&&body[2]===191?3:0,tags=0,start=null,address=null,top=0,table=0,row=0,column=0,paragraph=0;
    const stack=[],spans=[],decoder=new TextDecoder("utf-8",{fatal:true});
    const path=(...names)=>stack.length===names.length&&stack.every((v,i)=>v===names[i]);
    const topP=()=>path("w:document","w:body","w:p");
    const cellP=()=>addressed&&path("w:document","w:body","w:tbl","w:tr","w:tc","w:p");
    if(body[i]===60&&body[i+1]===63){let j=i+2;while(j+1<body.length&&j-i<=160&&!(body[j]===63&&body[j+1]===62))j++;if(j+1>=body.length||j-i>160)bad();i=j+2;}
    const add=(a,b)=>{if(a===null||b<=a||spans.length>=MAX_PARAS||addressed&&!rowAddress(address))bad();
        const bytes=body.subarray(a,b);spans.push(addressed?{address,bytes}:bytes);address=null;};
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
            if(addressed?(topP()||cellP()):(stack.length===3&&stack[1]==="w:body"&&name==="w:p")){add(start,j+1);start=null;}
            stack.pop();
        }else{
            const topBody=path("w:document","w:body");
            const cellBody=addressed&&path("w:document","w:body","w:tbl","w:tr","w:tc");
            if(addressed){
                if(topBody&&name==="w:tbl"){table++;row=0;}
                if(path("w:document","w:body","w:tbl")&&name==="w:tr"){row++;column=0;}
                if(path("w:document","w:body","w:tbl","w:tr")&&name==="w:tc"){column++;paragraph=0;}
            }
            if((topBody||cellBody)&&name==="w:p"){
                if(start!==null)bad();
                if(addressed)address=topBody?"p"+(++top):"t"+table+".r"+row+".c"+column+".p"+(++paragraph);
                if(single)add(a,j+1);else start=a;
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
    const isLiteral=op.kind==="literal-replace",isDirect=op.kind==="direct-format",isCell=op.kind==="cell-value",addressed=isLiteral||isDirect||isCell;
    const title=isCell?"Edit Word table cell on device":isDirect?"Set direct Word formatting on device":isLiteral?"Edit Word literal text on device":"Edit Word paragraph on device";
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalFiles=[...selectedFiles];
    const d=el("dialog",null,document.body);d.className="ws-dialog text-docx-dialog docx-paragraph-edit-dialog";d.setAttribute("aria-label",title);active=d;
    const header=el("header",null,d);el("strong",title,header);button("×",header,()=>d.close()).setAttribute("aria-label","Close");
    el("p",isCell?"Review an editable DOCX copy changing only one stored simple table cell value. Original and existing cell, table, paragraph and run formatting stay untouched. No upload, model, rendered page or automatic Send.":isDirect?"Review an editable DOCX copy that sets explicit direct bold or italic on/off for normal and complex-script text runs in one original paragraph. All stored text and other formatting stay unchanged. No upload, model, rendered page or automatic Send.":isLiteral?"Review an editable DOCX copy with one exact literal text replacement inside an existing body paragraph or simple table cell. Existing formatting XML and original stay untouched. No upload, model, page rendering or automatic Send.":"Review an editable DOCX copy with exactly one change to stored main-body paragraph order or literal text. Original stays untouched. No upload, model, page rendering, rich formatting or automatic Send.",d);
    el("p",desc(op),d);
    el("small",isCell?"One physically addressed simple rectangular cell with exactly one paragraph and at most one direct text run and leaf. No tabs, line breaks, merged cells or unsupported structures. Original and replacement values up to 1,024 UTF-16 code units; source and copy up to 2 MiB, 200 stored paragraphs, 20 tables and 200 cells. Clearing retains the paragraph and existing run properties. Filling an empty cell adds only the necessary text leaf or plain run. Other XML and member payload bytes stay unchanged; ZIP is rewritten uncompressed. No visual layout guarantee.":isDirect?"Only one nonempty stored main-body paragraph, up to 100 direct runs in an otherwise supported DOCX. Applies the explicit requested property to its nonempty text-bearing runs, not the paragraph mark, numbering, table, unrelated formatting or printed page. Absence means inherited; off means a stored explicit false. Existing duplicate, unknown, late or incorrectly ordered run properties and unsupported content are refused. Source and copy up to 2 MiB; other XML/member payload bytes and text stay unchanged; ZIP is rewritten uncompressed. No visual Word rendering guarantee.":isLiteral?"Find one case-sensitive literal occurrence wholly inside one existing Word text leaf. Main-body paragraphs, tables, rows and columns are independent 1-based stored indexes, not pages. Duplicate or cross-run matches, merged/nested tables and unsupported content are refused. Source and copy up to 2 MiB, 200 stored paragraphs, 20 simple tables and 200 cells. Only the exact matched text bytes change; other XML and package member payload bytes, including formatting and possibly stale thumbnail, remain unchanged. ZIP is rewritten uncompressed. No visual Word fidelity or new style claim.":"Only supported plain paragraphs (including blanks, multiple plain runs, literal tabs) and vetted final section properties. Direct paragraph or run formatting, tables, active content, unsupported parts and older DOC are refused. Both original index references are 1-based stored paragraphs, not printed pages. Source and generated ZIP up to 2 MiB, 200 paragraphs, 4,096 characters each. New text is plain and single-paragraph. Unchanged XML spans and other package member payload bytes are preserved, including original metadata and possibly stale thumbnail; ZIP container is rewritten uncompressed.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){const l=el("label","Choose local DOCX",source);picker=el("input",null,l);picker.type="file";picker.accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document";picker.setAttribute("aria-label","Choose local DOCX");}
    const status=el("p","Choose the source and Prepare edited copy to review the change.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Prepare edited copy",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong",isCell?"Verified Word cell value copy":isDirect?"Verified Word direct format copy":isLiteral?"Verified Word literal edit copy":"Verified Word paragraph edit copy",result);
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
        const spans=outputSpans(word.body,addressed);
        if(spans.length!==data.after.length)throw Error("Generated Word paragraph count mismatch.");
        for(let i=0;i<spans.length;i++){
            const span=spans[i];
            if(addressed&&span.address!==data.after[i].address||await digest(addressed?span.bytes:span)!==data.after[i].xmlSha256)throw Error("Generated Word paragraph span hash mismatch.");
        }
        if(addressed)return; // Complete actual doc/member digests must already match the independent source proof.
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
            worker=new Worker(isCell?CELL_URL:isDirect?DIRECT_URL:isLiteral?LITERAL_URL:URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Word edit exceeded its time limit.")),ms);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local Word paragraph worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            const kind=isCell?(action==="source-proof"?"cell-value-word-source-proof":"cell-value-word-edit"):isDirect?(action==="source-proof"?"direct-word-format-proof":"direct-word-format"):isLiteral?(action==="source-proof"?"literal-word-source-proof":"literal-word-edit"):(action==="source-proof"?"paragraph-source-proof":"paragraph-edit");
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind===kind)finish(null,v);else{wipe(v?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Word edit failed."));}};
            try{worker.postMessage({id:1,action,operation:op,buffer},[buffer]);}catch(error){finish(error);}
        });
    }
    function present(data,s,sha,proof){
        // No await after the final authenticated scope check.
        reviewed={data,snap:s,sha,proof};
        summary.textContent=desc(op)+". "+data.before.length+" original → "+data.after.length+" edited paragraphs; "+(isDirect?"all stored text unchanged; ":"")+(data.members.length-1)+" untouched package member payloads byte-verified; "+data.outputSize+" bytes.";
        if(isDirect){
            const runDetails=el("details",null,detail);runDetails.open=true;el("summary","Direct run properties before and after",runDetails);
            const val=x=>x===null?"inherited":x?"explicit on":"explicit off";
            const flags=x=>"normal bold "+val(x.b)+" · complex-script bold "+val(x.bCs)+" · normal italic "+val(x.i)+" · complex-script italic "+val(x.iCs);
            for(let i=0;i<data.beforeRuns.length;i++){
                const b=data.beforeRuns[i],a=data.afterRuns[i];
                el("p","Run "+b.index+" · "+literal(b.text),runDetails);
                el("p","Before: "+flags(b),runDetails);el("p","After: "+flags(a),runDetails);
            }
        }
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
                    const r=el("div",null,group);
                    const addressLabel=a=>{const m=/^t(\d+)\.r(\d+)\.c(\d+)\.p(\d+)$/.exec(a);return m?"Table "+m[1]+" · row "+m[2]+" · column "+m[3]+" · paragraph "+m[4]:"Body paragraph "+a.slice(1);};
                    el("small",addressed?addressLabel(row.address)+(after&&(isDirect?row.xmlSha256!==data.before[row.record-1].xmlSha256:row.text!==data.before[row.record-1].text)?isDirect?" · edited direct format":isCell?" · edited cell value":" · edited literal":""):"Paragraph "+row.record+(after?row.sourceRecord===null?" · new literal":" · original paragraph "+row.sourceRecord:""),r);
                    el("pre",literal(row.text),r);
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
            status.textContent=isCell?"Checking exact simple Word cell and independently verifying the copy…":isDirect?"Checking exact direct Word run properties and independently verifying the copy…":isLiteral?"Checking exact addressed Word text, preparing and independently verifying the copy…":"Checking plain Word paragraphs, preparing and independently verifying the copy…";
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
