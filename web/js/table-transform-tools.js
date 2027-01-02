/* Private exact CSV/TSV transformations, one calculated column and complete review.
   No upload, model, formula evaluation, saved source, or automatic send. */
(()=>{
"use strict";
const URL_PATH="/table-device/5.7.2-690405964804-d2009fd09efa/transform-c7ed050f3511.js",CALC_URL="/table-device/5.7.2-690405964804-d2009fd09efa/transform-calculated-b9378fad1855.js",CAP=524288,OUTPUT=1048576,REVIEW=1048576,SOURCE_MS=10000,JOB_MS=15000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet();
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(name);
const format=name=>safeName(name)?(/\.csv$/i.test(name)?"csv":/\.tsv$/i.test(name)?"tsv":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=(requested,files)=>Array.isArray(files)&&files.length===1&&local(files[0])&&localSelections.has(files[0])&&format(files[0].name)===requested;
window.noteTableTransformLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.()&&window.tableDeviceAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof TextDecoder==="function"&&typeof TextEncoder==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;

// Closed literal command language. Parse only individual JSON-string tokens;
// the wrapper is matched against a finite grammar and never evaluated.
function intent(raw,files){
    if(typeof raw!=="string")return null;
    const t=raw.trim(),lower=t.toLowerCase(),selected=Array.isArray(files)&&files.some(f=>typeof f?.name==="string"&&/\.(csv|tsv)$/i.test(f.name));
    const lead=/^(?:please\s+)?(?:keep\s+(?:(?:only|all|the)\s+)?rows?|filter(?:\s+(?:out\s+)?rows?)?|sort|(?:keep|select|reorder|drop)\s+(?:(?:only|the)\s+)?columns?|(?:drop|remove|delete)(?=\s+")|(?:remove|delete)\s+(?:(?:the|only)\s+)?(?:empty\s+rows?|rows?|columns?)|rename\s+(?:the\s+)?(?:columns?|headings?|headers?))(?=$|[\s,;.!?:])/i.test(t);
    const contextText=t.replace(/"(?:[^"\\]|\\.)*"/g,'""');
    const localRef=/\b(?:this|the|my|selected|attached)\s+(?:(?:attached|selected)\s+)?["“]?(?:csv|tsv|table|file|spreadsheet|sheet|dataset|data)\b/i.test(t);
    const explicit=/\bthis\s+["“]?(?:csv|tsv)\b/i.test(t);
    const other=!/\b(?:csv|tsv|table|spreadsheet|dataset)\b/i.test(contextText)&&
        /^(?:please\s+)?(?:sort|filter)\s+(?:(?:my|this|the|these)\s+)?(?:contacts|calendar|email|image|pdf|word document)\b|\b(?:in|from|for|of)\s+(?:(?:my|this|the|selected|attached)\s+)?(?:sql\s+database|database|contacts|calendar|email|image|pdf|word document)\b/i.test(contextText);
    const tableLead=/^(?:please\s+)?(?:(?:keep\s+(?:(?:only|all|the)\s+)?|filter\s+(?:out\s+)?)rows?|(?:keep|select|reorder|drop|remove|delete)\s+(?:(?:only|the)\s+)?columns?|(?:remove|delete)\s+(?:empty\s+rows?|rows?)|rename\s+(?:the\s+)?(?:columns?|headings?|headers?)|drop\s*"|(?:remove|delete)\s*"(?:[^"\\]|\\.)*"\s+columns?|(?:sort|filter)(?:\s+(?:by|rows?|columns?|table|ascending|descending)|\s*"))(?:$|[\s,;.!?:"\p{L}])/iu.test(t)||/^(?:please\s+)?(?:sort|filter)[.!?]?$/i.test(t);
    const tamilSource=/^இந்த\s+["“]?(?:csv|tsv)["”]?\s+கோப்ப(?:ில்|ை)(?:\s|$)/u.test(lower)||
        selected&&/^இந்த\s+(?:கோப்ப(?:ில்|ை)|அட்டவணை(?:யில்|யை))(?:\s|$)/u.test(lower);
    // Distinguish explicit Tamil operations from ordinary questions about
    // rows/columns. Refusal-only near forms never become executable grammar.
    const tamilAction=/(?:வரிசை(?:களை|யை)\s+(?:மட்டும்\s+)?(?:வை|நீக்கு)|நெடுவரிசை(?:களை|யை)\s+(?:மட்டும்\s+)?(?:வை|நீக்கு)|வரிசைப்படுத்து|நெடுவரிசையின்\s+பெயரை[\s\S]{0,320}மாற்று)/u.test(lower);
    const tamil=tamilSource&&tamilAction&&!/எப்படி|எத்தனை/u.test(contextText);
    // Explicit derived-column near forms are refusal-only. A typed
    // supported calculation is the only new executable grammar; ordinary
    // how-to, stats and unrelated application/database actions unchanged.
    const calcLead=/^(?:please\s+)?(?:add|append|create|generate|insert|make|calculate|compute|replace|update|set)\s+(?:(?:a|the|one|new|calculated|computed|derived|formula|calculation|existing)\s+){0,3}columns?\b/i.test(t)||
        /^(?:please\s+)?(?:add|append|create|generate|insert|calculate|compute)\s*"(?:[^"\\]|\\.)*"\s+columns?\b/i.test(t)||
        /^(?:please\s+)?(?:add|append|create|generate|insert|make|calculate|compute)\s+(?:(?:a|the|new)\s+){0,2}(?:calculated|computed|derived|formula)\s+fields?\b/i.test(t);
    // A family-level refusal recognizes explicit local calculated-column
    // imperatives even if adjectives/operand order are not the executable
    // grammar. Inspect only unquoted words; a quoted format name is retained
    // solely for a clear source qualifier. Ordinary objects win unless the
    // request itself specifically references a local file/table format.
    const calcReference=t.replace(/"(?:[^"\\]|\\.)*"/g,token=>/^"(?:csv|tsv|xlsx|excel|table|spreadsheet|dataset)"$/i.test(token)?token:'""');
    const calcExplicit=/\b(?:this|my|selected|attached|the\s+attached)\s+(?:(?:attached|selected)\s+)?["“]?(?:csv|tsv|xlsx|excel|table|spreadsheet|dataset)\b/i.test(calcReference);
    const calcFile=/\b(?:this|my|selected|attached|the\s+attached)\s+(?:(?:attached|selected)\s+)?["“]?(?:csv|tsv|xlsx|excel|spreadsheet|dataset)\b/i.test(calcReference);
    const calcOther=!calcFile&&(other||
        /\b(?:to|into|in|on|from|of|for)\s+(?:(?:a|an|my|this|the|selected|attached)\s+)?(?:sql\s+database|database|website|web\s*page|powerpoint|presentation|slide(?:\s+deck)?|word document|contacts|calendar|email)\b/i.test(contextText));
    const calcPrimaryArtifact=/^(?:please\s+)?(?:add|create|generate|make)\s+(?:(?:a|the|new)\s+)?(?:(?:line|bar|pie|scatter)\s+)?(?:chart|graph|plot|report|summary)\b/i.test(contextText);
    const calcFamily=calcExplicit&&!calcPrimaryArtifact&&
        /^(?:please\s+)?(?:add|append|create|generate|insert|make|calculate|compute|derive|replace|update|set)\b/i.test(contextText)&&
        /\b(?:columns?|fields?)\b/i.test(contextText)&&/\b(?:new|calculated|computed|derived|formula|calculation|total|sum|difference|net|plus|minus|addition|subtraction)\b/i.test(contextText);
    const tamilCalcSource=tamilSource||/^இந்த\s+["“]?(?:xlsx|excel)["”]?\s+கோப்ப(?:ில்|ை)(?:\s|$)/u.test(lower);
    const tamilCalcFamily=/நெடுவரிசை/u.test(contextText)&&/(?:புதிய|கணக்கிடப்பட்ட|கூட்டி|கூட்டல்|கழித்து|கழித்தல்|மொத்தம்|வித்தியாசம்|வேறுபாடு|கணக்கிடு|கணக்கிட்டு)/u.test(contextText)&&
        /(?:சேர்|உருவாக்கு|கணக்கிடு|கணக்கிட்டு)/u.test(contextText);
    const tamilCalc=tamilCalcSource&&(/(?:புதிய\s+(?:கணக்கிடப்பட்ட\s+)?|கணக்கிடப்பட்ட\s+)நெடுவரிசை(?:யை)?[\s\S]{0,1024}(?:சேர்|உருவாக்கு|கணக்கிடு)/u.test(lower)||tamilCalcFamily)&&!/எப்படி|எத்தனை/u.test(contextText);
    const candidate=lead&&!other&&(explicit||selected&&(localRef||tableLead))||tamil||(calcLead&&(calcExplicit||selected)||calcFamily)&&!calcOther||tamilCalc;
    if(!candidate)return null;
    if(t.length>2048||[...t].length>1024||new TextEncoder().encode(t).byteLength>4096||/[\x00-\x1f\x7f-\x9f]/u.test(t))return {invalid:true};
    const vals=[];let wrapper;
    try{wrapper=t.replace(/"(?:[^"\\\x00-\x1f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/g,token=>{
        const value=JSON.parse(token);if(!commandLiteral(value,320))throw Error("Invalid literal");
        vals.push(value);return "\x01";
    }).toLowerCase();}catch{return {invalid:true};}
    let m,op,type;
    if((m=/^keep rows where \x01 (equals|does not equal) \x01 in this (csv|tsv)$/.exec(wrapper))){
        type=m[2];op={kind:"filter",column:vals[0],value:vals[1],comparison:m[1]==="equals"?"eq":"neq"};
    }else if((m=/^keep rows where \x01 is (empty|nonempty) in this (csv|tsv)$/.exec(wrapper))){
        type=m[2];op={kind:"missing",column:vals[0],comparison:m[1]};
    }else if((m=/^sort this (csv|tsv) by \x01 (ascending|descending) as (text|number)$/.exec(wrapper))){
        type=m[1];op={kind:"sort",column:vals[0],direction:m[2]==="ascending"?"asc":"desc",mode:m[3]};
    }else if((m=/^keep columns \x01(?:, \x01)* in this (csv|tsv)$/.exec(wrapper))){
        type=m[1];op={kind:"columns",columns:vals};
    }else if((m=/^rename column \x01 to \x01 in this (csv|tsv)$/.exec(wrapper))){
        type=m[1];op={kind:"rename",column:vals[0],name:vals[1]};
    }else if((m=/^add calculated column \x01 as \x01 (plus|minus) \x01 in this (csv|tsv)$/.exec(wrapper))){
        type=m[2];op={kind:"calculate",name:vals[0],left:vals[1],right:vals[2],operator:m[1]==="plus"?"add":"subtract"};
    }else if((m=/^இந்த (csv|tsv) கோப்பில் \x01 என்ற புதிய நெடுவரிசையை \x01 (கூட்டல்|கழித்தல்) \x01 என கணக்கிட்டு சேர்$/u.exec(wrapper))){
        type=m[1];op={kind:"calculate",name:vals[0],left:vals[1],right:vals[2],operator:m[2]==="கூட்டல்"?"add":"subtract"};
    }else if((m=/^இந்த (csv|tsv) கோப்பில் \x01 என்பது \x01 க்கு (சமமான|சமமில்லாத) வரிசைகளை மட்டும் வை$/u.exec(wrapper))){
        type=m[1];op={kind:"filter",column:vals[0],value:vals[1],comparison:m[2]==="சமமான"?"eq":"neq"};
    }else if((m=/^இந்த (csv|tsv) கோப்பில் \x01 (காலியாக உள்ள|காலியாக இல்லாத) வரிசைகளை மட்டும் வை$/u.exec(wrapper))){
        type=m[1];op={kind:"missing",column:vals[0],comparison:m[2]==="காலியாக உள்ள"?"empty":"nonempty"};
    }else if((m=/^இந்த (csv|tsv) கோப்பை \x01 அடிப்படையில் (உரையாக|எண்ணாக) (ஏறுவரிசையில்|இறங்குவரிசையில்) வரிசைப்படுத்து$/u.exec(wrapper))){
        type=m[1];op={kind:"sort",column:vals[0],direction:m[3]==="ஏறுவரிசையில்"?"asc":"desc",mode:m[2]==="உரையாக"?"text":"number"};
    }else if((m=/^இந்த (csv|tsv) கோப்பில் \x01(?:, \x01)* என்ற நெடுவரிசைகளை மட்டும் வை$/u.exec(wrapper))){
        type=m[1];op={kind:"columns",columns:vals};
    }else if((m=/^இந்த (csv|tsv) கோப்பில் \x01 நெடுவரிசையின் பெயரை \x01 என மாற்று$/u.exec(wrapper))){
        type=m[1];op={kind:"rename",column:vals[0],name:vals[1]};
    }
    if(!op||!operationOK(op))return {invalid:true};
    return {type,operation:op};
}
window.tableTransformAllowed=scope;
window.tableTransformDraftRoute=(raw,files)=>{const c=intent(raw,files);if(!c||!scope()||!Array.isArray(files))return null;return c.invalid?"refuse":attached(c.type,files)?"transform":files.length?"refuse":"missing";};
window.routeDeviceTableTransform=(raw,files)=>{
    const c=intent(raw,files);if(!c)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(c.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(c.type,files)){showTurnStatus('Use one exact private table transformation with one local CSV or TSV up to 512 KiB, e.g. Keep rows where "Department" equals "Sales" in this CSV. No file or chat sent; your draft is retained.',true);return true;}
    if(!open(files[0]||null,c.type,c.operation))showTurnStatus("Private transformation review unavailable. No file or chat sent; your draft is retained.",true);return true;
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
const eq=(a,b)=>Array.isArray(a)&&Array.isArray(b)&&a.length===b.length&&a.every((v,i)=>v===b[i]);

function commandLiteral(v,max,units=false){
    return typeof v==="string"&&v.length<=(units?max:2*max)&&(units?v.length:[...v].length)<=max&&!/[\x00-\x1f\x7f-\x9f]/u.test(v)&&
        ![...v].some(c=>{const n=c.codePointAt(0);return n>=0xd800&&n<=0xdfff;});
}
const commandHeading=v=>commandLiteral(v,160,true)&&safeCell(v,160)&&Boolean(v.replace(/[\s\p{Cf}]/gu,""));
function operationOK(op){
    if(!op||typeof op.kind!=="string")return false;
    if(op.kind==="filter")return keys(op,"kind,column,value,comparison")&&commandHeading(op.column)&&commandLiteral(op.value,320)&&["eq","neq"].includes(op.comparison);
    if(op.kind==="missing")return keys(op,"kind,column,comparison")&&commandHeading(op.column)&&["empty","nonempty"].includes(op.comparison);
    if(op.kind==="sort")return keys(op,"kind,column,direction,mode")&&commandHeading(op.column)&&["asc","desc"].includes(op.direction)&&["text","number"].includes(op.mode);
    if(op.kind==="columns")return keys(op,"kind,columns")&&Array.isArray(op.columns)&&int(op.columns.length,1,40)&&new Set(op.columns).size===op.columns.length&&op.columns.every(commandHeading);
    if(op.kind==="calculate")return keys(op,"kind,name,left,right,operator")&&commandHeading(op.name)&&commandHeading(op.left)&&commandHeading(op.right)&&["add","subtract"].includes(op.operator);
    return op.kind==="rename"&&keys(op,"kind,column,name")&&commandHeading(op.column)&&commandHeading(op.name);
}
function sameOperation(a,b){
    return operationOK(a)&&operationOK(b)&&a.kind===b.kind&&
        (a.kind==="columns"?eq(a.columns,b.columns):Object.keys(a).every(k=>a[k]===b[k]));
}
function operationLabel(op){
    if(op.kind==="filter")return "Keep rows where "+literal(op.column)+(op.comparison==="eq"?" equals ":" does not equal ")+literal(op.value);
    if(op.kind==="missing")return "Keep rows where "+literal(op.column)+(op.comparison==="empty"?" is exactly empty":" is not empty");
    if(op.kind==="sort")return "Stable "+op.direction.toUpperCase()+" sort by "+literal(op.column)+" as "+op.mode;
    if(op.kind==="columns")return "Keep columns in this order: "+op.columns.map(literal).join(", ");
    if(op.kind==="calculate")return "Append calculated column "+literal(op.name)+" = "+literal(op.left)+(op.operator==="add"?" plus ":" minus ")+literal(op.right);
    return "Rename "+literal(op.column)+" to "+literal(op.name);
}
// Independent main-thread oracle: direct Unicode scalar offsets (not the
// worker iterator), and signed integer micro-units; stable explicit ties.
function compareText(a,b){
    let i=0,j=0;
    while(i<a.length&&j<b.length){const x=a.codePointAt(i),y=b.codePointAt(j);if(x!==y)return x-y;
        i+=x>0xffff?2:1;j+=y>0xffff?2:1;}
    return i===a.length?(j===b.length?0:-1):1;
}
function fixedDecimal(v){
    if(!plain(v))throw Error("Not an exact decimal.");
    const m=/^([+-]?)(\d+)(?:\.(\d+))?$/.exec(v);
    const n=BigInt(m[2]+(m[3]||"").padEnd(6,"0"));
    return m[1]==="-"?-n:n;
}
function checkMaps(v,op){
    const sourceRows=v.sourceRows,header=v.header,n=sourceRows.length,
        allRows=Array.from({length:n},(_,i)=>i+2),allCols=Array.from({length:header.length},(_,i)=>i);
    let rows=allRows.slice(),cols=allCols.slice(),resultHeader=header.slice();
    const index=name=>{const i=header.indexOf(name);if(i===-1)throw Error("Unknown heading.");return i;};
    if(op.kind==="calculate"){
        if(header.includes(op.name)||header.length>=40||(n+1)*(header.length+1)>10000)return false;
        const left=index(op.left),right=index(op.right),derived=v.derivedColumn;
        if(!keys(derived,"name,operator,leftSourceColumn,rightSourceColumn,outputColumn")||derived.name!==op.name||
           derived.operator!==op.operator||derived.leftSourceColumn!==left+1||derived.rightSourceColumn!==right+1||
           derived.outputColumn!==header.length+1)return false;
        resultHeader.push(op.name);
    }else if(op.kind==="columns"){cols=op.columns.map(index);resultHeader=cols.map(i=>header[i]);}
    else if(op.kind==="rename"){const c=index(op.column);if(header.some((h,i)=>i!==c&&h===op.name))throw Error("Rename collision.");resultHeader[c]=op.name;}
    else{
        const c=index(op.column);
        if(op.kind==="filter"||op.kind==="missing"){
            const target=op.kind==="filter"?op.value:"",keepEqual=op.comparison==="eq"||op.comparison==="empty";
            rows=[];for(let i=0;i<n;i++)if((sourceRows[i][c]===target)===keepEqual)rows.push(i+2);
        }else{
            const values=sourceRows.map(r=>op.mode==="number"?fixedDecimal(r[c]):r[c]);
            rows.sort((i,j)=>{const a=values[i-2],b=values[j-2],order=op.mode==="number"?(a===b?0:a<b?-1:1):compareText(a,b);
                return order?(op.direction==="asc"?order:-order):i-j;});
        }
    }
    // Exact maps and exact complete complements, not just counts.
    const keepRows=new Set(rows),keepCols=new Set(cols);
    return eq(v.rowMap,rows)&&eq(v.colMap,cols)&&eq(v.outputHeader,resultHeader)&&
        eq(v.droppedRows,allRows.filter(i=>!keepRows.has(i)))&&eq(v.droppedColumns,allCols.filter(i=>!keepCols.has(i)));
}
// Independent signed micro-unit canonical formatter: integer digit-string
// split, rather than worker division/remainder. No rounding or overflow.
function calculatedNumber(a,b,operator){
    const x=fixedDecimal(a),y=fixedDecimal(b),n=operator==="add"?x+y:x-y;
    if(n===0n)return "0";
    const digits=(n<0n?-n:n).toString().padStart(7,"0"),whole=digits.slice(0,-6),frac=digits.slice(-6).replace(/0+$/,"");
    if(whole.length>12)throw Error("Calculated result exceeds the exact decimal limit.");
    return (n<0n?"-":"")+whole+(frac?"."+frac:"");
}
function outputRows(v){
    const rows=v.rowMap.map(i=>v.colMap.map(c=>v.sourceRows[i-2][c]));
    if(v.operation.kind==="calculate"){
        const left=v.header.indexOf(v.operation.left),right=v.header.indexOf(v.operation.right);
        if(left<0||right<0)throw Error("Unknown calculated source heading.");
        rows.forEach((row,i)=>{const src=v.sourceRows[v.rowMap[i]-2];row.push(calculatedNumber(src[left],src[right],v.operation.operator));});
    }
    return rows;
}
function emptyCounts(cols,rows){return Array.from({length:cols},(_,i)=>rows.reduce((n,row)=>n+(row[i]===""?1:0),0));}
function resultOK(v,snap,hash,op){
    const calculated=op?.kind==="calculate";
    if(!keys(v,"version,kind,verified,format,operation,source,header,sourceRows,sourceCells,rowMap,colMap,outputHeader,droppedRows,droppedColumns,emptyBefore,emptyAfter,outputSize,outputSha256,bom,lineEnding,finalNewline,output"+(calculated?",derivedColumn":""))||
        v.version!==(calculated?2:1)||v.kind!=="transformed"||v.verified!==true||v.format!==snap.type||!sameOperation(v.operation,op)||
        !validSHA(v.outputSha256)||v.bom!==true||v.lineEnding!=="CRLF"||v.finalNewline!==true||!(v.output instanceof ArrayBuffer)||!int(v.outputSize,1,OUTPUT)||v.output.byteLength!==v.outputSize)return false;
    const source=v.source;
    if(!keys(source,"size,sha256,rows,bom,lineEnding,finalNewline")||source.size!==snap.size||source.sha256!==hash||!int(source.rows,0,500)||
        typeof source.bom!=="boolean"||typeof source.finalNewline!=="boolean"||!["LF","CRLF","none"].includes(source.lineEnding)||source.lineEnding==="none"&&(source.rows!==0||source.finalNewline))return false;
    if(!Array.isArray(v.header)||!int(v.header.length,1,40)||!v.header.every(s=>safeCell(s,160)&&s.replace(/[\s\p{Cf}]/gu,""))||
        new Set(v.header).size!==v.header.length||v.sourceCells!==(source.rows+1)*v.header.length||v.sourceCells>10000||
        !Array.isArray(v.sourceRows)||v.sourceRows.length!==source.rows)return false;
    let chars=v.header.reduce((n,s)=>n+s.length,0);
    for(const row of v.sourceRows){if(!Array.isArray(row)||row.length!==v.header.length)return false;
        for(const val of row){if(!safeCell(val,2000)||(chars+=val.length)>CAP)return false;}}
    try{
        if(!checkMaps(v,op))return false;
        const rows=outputRows(v);
        if(!eq(v.emptyBefore,emptyCounts(v.header.length,v.sourceRows))||!eq(v.emptyAfter,emptyCounts(v.outputHeader.length,rows)))return false;
        const meta={...v};delete meta.output;if(new TextEncoder().encode(JSON.stringify(meta)).byteLength>REVIEW)return false;
        // Independently rebuild canonical bytes from exact verified mapping;
        // worker independently reparses output before returning it.
        const delimiter=v.format==="csv"?",":"\t",expected="\uFEFF"+[v.outputHeader,...rows].map(r=>r.map(s=>'"'+s.replace(/"/g,'""')+'"').join(delimiter)+"\r\n").join("");
        return new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(v.output)===expected&&new TextEncoder().encode(expected).byteLength===v.outputSize;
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
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog table-dedup-dialog table-transform-dialog";d.setAttribute("aria-label","Transform table on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,blobURL=null,revokeTimer=0;
    const heading=el("header",null,d);el("strong","Transform table on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p",operationLabel(operation)+". Exact supported operation only: no trim, case folding, coercion, normalization, locale/date inference, spreadsheet formula evaluation, or automatic save/send. Original and draft remain unchanged.",d);
    el("small","UTF-8 CSV/TSV only, 512 KiB input, up to 500 data rows (header-only allowed), 40 columns, 10,000 cells including header, 2,000 UTF-16 units per field (160 per header). Formula-like text even in dropped rows/columns, leading control whitespace, malformed/mixed record endings and blank physical records refused. Output and complete literal review each up to 1 MiB. Canonical UTF-8 BOM, all cells quoted, CRLF records and final newline. Spreadsheet import may auto-format literal text; choose Text columns if needed.",d);
    if(operation.kind==="calculate")el("small","Only one appended calculated value column: exact plus or minus of two named columns, 12 whole / 6 fractional decimal digits. Every operand must be a valid decimal; overflow or an existing new heading refuses the entire copy. Canonical new values omit redundant trailing decimal zeros; existing values and order remain literal. No spreadsheet formulas or rounding.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){
        const label=el("label","Choose local CSV or TSV",source);picker=el("input",null,label);picker.type="file";picker.accept=requested==="csv"?".csv,text/csv":requested==="tsv"?".tsv,text/tab-separated-values":".csv,.tsv,text/csv,text/tab-separated-values";picker.setAttribute("aria-label","Choose local CSV or TSV");
    }
    const status=el("p","Choose the source and Review transformation to inspect the exact copy.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Review transformation",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified table transformation",result);
    const summary=el("p","",result),details=el("div",null,result),preview=el("div",null,result);
    const exports=el("nav",null,result),download=button("Download reviewed table",exports,()=>void finish());download.className="ws-primary";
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
    const matches=f=>local(f)&&format(f.name)===requested;
    function state(value){busy=value;start.disabled=value||!matches(selected());if(picker)picker.disabled=value;download.disabled=value||!reviewed;}
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=matches(selected())?"Selected local source. Review transformation to continue.":"Choose a supported nonempty CSV or TSV within 512 KiB.";if(!busy)state(false);}});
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
            worker=new Worker(operation.kind==="calculate"?CALC_URL:URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Table transformation exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done){if(data)wipe(data.output);return;}done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local transformation worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.action==="transform")finish(null,v.data);else{wipe(v?.data?.output);finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Table transformation failed."));}};
            try{worker.postMessage({id:1,action:"transform",format:type,buffer,operation},[buffer]);}catch(error){finish(error);}
        });
    }
    function present(data,snap,sha256){
        // All source/output integrity and real session checks already
        // completed. No await before showing the complete inert review.
        const r={data,snap,sha256};reviewed=r;
        const destinations=new Map(data.rowMap.map((record,i)=>[record,i+2]));
        summary.textContent=operationLabel(operation)+". "+data.source.rows+" original rows × "+data.header.length+" columns → "+
            data.rowMap.length+" output rows × "+data.outputHeader.length+" columns. "+data.droppedRows.length+" rows and "+data.droppedColumns.length+
            " columns omitted; "+data.outputSize+" bytes. Exact mapped values and order verified."+
            (operation.kind==="calculate"?" One new calculated column; all original values and order retained.":"");
        el("p","Source: "+literal(snap.name)+" · "+data.source.size+" bytes · SHA-256 "+data.source.sha256,details);
        el("small",(data.source.bom?"BOM":"no BOM")+" · "+data.source.lineEnding+" · "+(data.source.finalNewline?"final newline":"no final newline"),details);
        el("p","Output SHA-256: "+data.outputSha256+" · UTF-8 BOM · CRLF · all cells quoted · final newline",details);
        el("strong","Complete column mapping (columns numbered from 1)",preview);
        const colToOutput=new Map(data.colMap.map((c,i)=>[c,i]));
        const columnRows=data.header.map((h,i)=>{
            const target=colToOutput.get(i);return [String(i+1),h,target===undefined?"Omitted":String(target+1),target===undefined?"":data.outputHeader[target]];
        });
        if(operation.kind==="calculate"){
            const dc=data.derivedColumn;
            columnRows.push(["Calculated (new)",literal(operation.left)+(operation.operator==="add"?" plus ":" minus ")+literal(operation.right),String(dc.outputColumn),dc.name]);
            el("p","New calculated output column "+dc.outputColumn+" from exact source columns "+dc.leftSourceColumn+" and "+dc.rightSourceColumn+". No original column replaced.",preview);
        }
        appendTable(preview,["Source column","Source heading","Output column","Output heading"],columnRows);
        el("strong","Exact empty-string counts before (source headings)",preview);
        appendTable(preview,data.header,[data.emptyBefore.map(String)]);
        el("strong","Exact empty-string counts after (output headings)",preview);
        appendTable(preview,data.outputHeader,[data.emptyAfter.map(String)]);
        el("small","All original values including omitted rows/columns and actual output order are available below, up to ten logical records per page. Header is record 1. Quoted multiline fields are one logical record, not physical lines. Literal whitespace, case and repeated labels are preserved.",preview);
        function paginated(label,headers,rows){
            el("strong",label,preview);const pageStatus=el("p",null,preview);pageStatus.setAttribute("aria-live","polite");
            const controls=el("nav",null,preview),prev=button("Previous 10 "+label.toLowerCase(),controls,()=>move(-1)),next=button("Next 10 "+label.toLowerCase(),controls,()=>move(1));
            const pageBody=el("div",null,preview);let page=0;function show(){const offset=page*10,end=Math.min(rows.length,offset+10);pageBody.replaceChildren();
                pageStatus.textContent=rows.length?label+" "+(offset+1)+"–"+end+" of "+rows.length+" (page "+(page+1)+" of "+Math.ceil(rows.length/10)+").":"Header-only table; no data records.";
                appendTable(pageBody,headers,rows.slice(offset,end));prev.disabled=page===0;next.disabled=end>=rows.length;}
            function move(step){if(busy||!visible()||reviewed!==r)return;page=Math.max(0,Math.min(Math.max(0,Math.ceil(rows.length/10)-1),page+step));show();}show();
        }
        paginated("Source records",["Source record","Disposition",...data.header],data.sourceRows.map((row,i)=>[
            String(i+2),destinations.has(i+2)?"Keep → output record "+destinations.get(i+2):"Omitted",...row]));
        paginated("Output records",["Output record","From source record",...data.outputHeader],outputRows(data).map((row,i)=>[String(i+2),String(data.rowMap[i]),...row]));
        result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading selected local table…";
        let buffer=null,data=null;
        try{
            const snap=snapshot();await confirmSession(snap);requireSame(snap);
            const v=await readHash(snap.file,true);buffer=v.bytes;requireSame(snap);
            status.textContent="Applying the exact operation and verifying complete literal review…";
            data=await job(snap.type,buffer);requireSame(snap);
            if(!resultOK(data,snap,v.sha256,operation))throw Error("Invalid verified transformation result.");
            await verifyOutput(data,snap);await verifySource(snap,v.sha256,data);await confirmSession(snap);requireSame(snap);
            present(data,snap,v.sha256);data=null;status.textContent="Review the complete original/output mapping and verified copy. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No copy downloaded; your draft is retained.";}}
        finally{wipe(buffer);if(data)wipe(data.output);if(current())state(false);else retire();}
    }
    async function finish(){
        if(busy||!visible()||!reviewed)return;const r=reviewed;state(true);status.textContent="Rechecking the original source and current workspace…";
        try{
            requireSame(r.snap);await verifySource(r.snap,r.sha256,r.data);await verifyOutput(r.data,r.snap);await confirmSession(r.snap);requireSame(r.snap);
            if(reviewed!==r||!visible())return;
            revoke();blobURL=URL.createObjectURL(new Blob([r.data.output],{type:r.data.format==="csv"?"text/csv;charset=utf-8":"text/tab-separated-values;charset=utf-8"}));
            const a=el("a",null,d);a.href=blobURL;a.download="transformed-table."+r.data.format;a.click();a.remove();revokeTimer=setTimeout(revoke,1000);
            status.textContent="Reviewed transformed table downloaded. Original table and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No copy downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||start).focus();if(fixed)void run();return true;
}

})();
