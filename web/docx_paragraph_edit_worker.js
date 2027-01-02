/* Closed generated-copy paragraph editor. Suffix of exact pinned SAX/DOCX
   reader. Existing extract() validates both full packages; this stricter
   stored-body slice preserves unmodified XML spans and member payloads. */
(()=>{
"use strict";
const MAX_SOURCE=2097152,MAX_OUTPUT=2097152,PARAS=200,LINE=4096,TEXT=100000,LITERAL=1024,REVIEW=1048576;
const E=new TextEncoder(),badEdit="Unsupported private DOCX paragraph edit.";
let busy=false;
const reject=message=>{throw Error(message);},need=(v,message=badEdit)=>{if(!v)reject(message);};
const wipe=b=>{try{if(b instanceof ArrayBuffer)new Uint8Array(b).fill(0);else if(b instanceof Uint8Array)b.fill(0);}catch{}};
const hash=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),v=>v.toString(16).padStart(2,"0")).join("");
const hashText=async text=>{const bytes=E.encode(text);try{return await hash(bytes);}finally{wipe(bytes);}};
const hex32=v=>v.toString(16).padStart(8,"0");
const exactBytes=(a,b)=>a.byteLength===b.byteLength&&a.every((v,i)=>v===b[i]);
const keys=(o,expected)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).sort().join(",")===expected;
const indexOK=n=>Number.isSafeInteger(n)&&n>=1&&n<=PARAS;
function literalOK(v){
    if(typeof v!=="string"||v.length>LITERAL)return false;
    for(const ch of v){
        const n=ch.codePointAt(0);
        if(n<32&&n!==9||n>=127&&n<=159||n>=0xd800&&n<=0xdfff||n>=0xfdd0&&n<=0xfdef||(n&0xffff)>=0xfffe)return false;
    }
    return true;
}
function operationOK(op){
    if(!indexOK(op?.index))return false;
    if(op.kind==="delete")return keys(op,"index,kind");
    if(op.kind==="replace")return keys(op,"index,kind,text")&&literalOK(op.text);
    if(op.kind==="insert")return keys(op,"index,kind,position,text")&&["before","after"].includes(op.position)&&literalOK(op.text);
    if(op.kind==="move")return keys(op,"index,kind,position,target")&&["before","after"].includes(op.position)&&indexOK(op.target)&&op.index!==op.target;
    return false;
}
const plainError="Only unstyled, plain main-body Word paragraphs are supported here. Tables, direct formatting, paragraph/run IDs, and complex elements are not edited.";
// Full existing extract() validation is always required first. Tighten the
// actual names/expanded attributes of the body slice, not the preserved
// package metadata/section properties already validated by that reader.
function strictBody(raw){
    xml(raw.slice(),"word/document.xml",{nodes:0},{
        open(t,st){
            const at=st.length;
            if(at===1){need(t.name==="w:document"&&t.uri===S,plainError);return;}
            if(at===2){need(t.name==="w:body"&&t.uri===S&&t.attrs.size===0,plainError);return;}
            if(at===3&&t.name==="w:sectPr"){need(t.uri===S,plainError);return;}
            if(st[2]?.name==="w:sectPr")return; // exact old reader already vetted this passive final section
            need(t.uri===S,plainError);
            if(at===3){need(t.name==="w:p"&&t.attrs.size===0,plainError);return;}
            if(at===4){need(st[2]?.name==="w:p"&&t.name==="w:r"&&t.attrs.size===0,plainError);return;}
            need(at===5&&st[3]?.name==="w:r",plainError);
            if(t.name==="w:t"){
                need(t.attrs.size===0||t.attrs.size===1&&["preserve","default"].includes(attr(t,"space",XML)),plainError);
            }else if(t.name==="w:br"){
                need(t.attrs.size===0||t.attrs.size===1&&attr(t,"type",S)==="textWrapping",plainError);
            }else need(["w:tab","w:cr"].includes(t.name)&&t.attrs.size===0,plainError);
        }
    });
}
// After independent exact old XML/SAX validation, walk the original UTF-8
// lexical bytes with bounded quote-aware tags. Never take SAX-normalized
// positions, trim whitespace, or rewrite root declarations/other members.
// Every unmodified byte is retained, including CRLF and optional BOM.
function lexical(raw,blocks){
    need(raw.byteLength<=MAX_SOURCE,"DOCX document part is too large.");
    strictBody(raw);
    let source;try{source=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(raw);}catch{reject("Invalid DOCX UTF-8.");}
    const roundtrip=E.encode(source);try{need(exactBytes(roundtrip,raw),"Word XML byte preservation cannot be verified.");}finally{wipe(roundtrip);}
    let i=source.charCodeAt(0)===0xfeff?1:0;
    if(source.startsWith("<?xml",i)){const end=source.indexOf("?>",i+5);need(end>=0&&end-i<=160,badEdit);i=end+2;}
    const stack=[],spans=[];let pStart=null,tags=0;
    const add=(a,b)=>{need(spans.length<PARAS&&a>=0&&b>a,plainError);spans.push({start:a,end:b,raw:source.slice(a,b)});};
    while(i<source.length){
        const a=source.indexOf("<",i);if(a<0)break;
        let z=a+1,q="";
        for(;z<source.length&&z-a<=4096;z++){
            const c=source[z];if(q){if(c===q)q="";}else if(c==="'"||c==='"')q=c;else if(c===">")break;
        }
        need(z<source.length&&z-a<=4096&&!q&&++tags<=2*MAX_NODE,plainError);
        const token=source.slice(a,z+1),m=/^<(\/?)([A-Za-z_][A-Za-z0-9_.:-]{0,127})(?=[\s/>])/.exec(token);
        need(m,plainError);
        const closing=Boolean(m[1]),name=m[2],single=token.endsWith("/>");
        if(closing){
            need(!single&&stack.at(-1)===name,plainError);
            if(stack.length===3&&name==="w:p"&&stack[1]==="w:body"){
                need(pStart!==null,plainError);add(pStart,z+1);pStart=null;
            }
            stack.pop();
        }else{
            const paragraph=stack.length===2&&stack[0]==="w:document"&&stack[1]==="w:body"&&name==="w:p";
            if(paragraph){need(pStart===null,plainError);if(single)add(a,z+1);else pStart=a;}
            if(!single){need(stack.length<32,plainError);stack.push(name);}
        }
        i=z+1;
    }
    need(!stack.length&&pStart===null&&spans.length===blocks.length&&spans.length>=1&&spans.length<=PARAS,
        "Could not prove the exact stored Word paragraph spans.");
    let count=0;
    for(const b of blocks){need(b.kind==="paragraph"&&typeof b.text==="string"&&b.text.length<=LINE,plainError);count+=b.text.length;}
    need(count<=TEXT,"Stored Word text exceeds the edit limit.");
    return {source,spans};
}
function newParagraph(value){
    need(literalOK(value),"Enter one bounded literal paragraph, without CR/LF or unsupported characters.");
    if(value==="")return "<w:p/>";
    const esc=v=>v.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
    const segments=value.split("\t");
    return "<w:p><w:r>"+segments.map((v,i)=>(i?"<w:tab/>":"")+(v?'<w:t xml:space="preserve">'+esc(v)+'</w:t>':"")).join("")+"</w:r></w:p>";
}
function apply(src,spans,blocks,op){
    need(operationOK(op)&&op.index<=spans.length,"Use an existing original paragraph index, from 1 to "+spans.length+".");
    const before=blocks.map((b,i)=>({sourceRecord:i+1,text:b.text,raw:spans[i].raw})),after=before.map(r=>({...r}));
    const at=op.index-1,p=spans[at],splice=(s,a,b,v)=>s.slice(0,a)+v+s.slice(b);
    let document;
    if(op.kind==="delete"){after.splice(at,1);document=splice(src,p.start,p.end,"");}
    if(op.kind==="replace"){
        const raw=newParagraph(op.text);after[at]={sourceRecord:op.index,text:op.text,raw};
        need(raw!==p.raw&&op.text!==before[at].text,"The replacement text is already this paragraph.");
        document=splice(src,p.start,p.end,raw);
    }
    if(op.kind==="insert"){
        const raw=newParagraph(op.text),pos=op.position==="before"?at:at+1,offset=op.position==="before"?p.start:p.end;
        after.splice(pos,0,{sourceRecord:null,text:op.text,raw});document=splice(src,offset,offset,raw);
    }
    if(op.kind==="move"){
        need(op.target<=spans.length,"Move relative to an existing original paragraph.");
        const moved=after.splice(at,1)[0],target=after.findIndex(x=>x.sourceRecord===op.target);
        need(target>=0,badEdit);after.splice(target+(op.position==="after"?1:0),0,moved);
        need(after.some((x,i)=>x.sourceRecord!==before[i].sourceRecord),"The paragraph is already in that position.");
        const q=spans[op.target-1],dest=op.position==="before"?q.start:q.end;
        const rest=splice(src,p.start,p.end,""),offset=dest>=p.end?dest-(p.end-p.start):dest;
        need(dest<=p.start||dest>=p.end,badEdit);document=splice(rest,offset,offset,p.raw);
    }
    need(after.length>=1&&after.length<=PARAS&&after.reduce((n,b)=>n+b.text.length,0)<=TEXT&&after.some(b=>b.text.trim()),
        "Keep at least one readable supported paragraph and no more than 200.");
    const xmlBytes=E.encode(document);
    if(xmlBytes.byteLength>MAX_SOURCE){wipe(xmlBytes);reject("Edited Word XML exceeds 2 MiB.");}
    return {before,after,xmlBytes};
}
function stored(entries,total){
    const out=new Uint8Array(total),d=new DataView(out.buffer);
    const u16=(p,n)=>d.setUint16(p,n,true),u32=(p,n)=>d.setUint32(p,n,true);
    let at=0;
    try{
        for(const e of entries){
            e.offset=at;e.dataOffset=at+30+e.nameBytes.length;
            u32(at,0x04034b50);u16(at+4,20);u16(at+6,0);u16(at+8,0);u16(at+10,0);u16(at+12,33);
            u32(at+14,e.crc);u32(at+18,e.bytes.length);u32(at+22,e.bytes.length);u16(at+26,e.nameBytes.length);u16(at+28,0);
            out.set(e.nameBytes,at+30);out.set(e.bytes,e.dataOffset);at=e.dataOffset+e.bytes.length;
        }
        const central=at;
        for(const e of entries){
            u32(at,0x02014b50);u16(at+4,20);u16(at+6,20);u16(at+8,0);u16(at+10,0);u16(at+12,0);u16(at+14,33);
            u32(at+16,e.crc);u32(at+20,e.bytes.length);u32(at+24,e.bytes.length);u16(at+28,e.nameBytes.length);
            u16(at+30,0);u16(at+32,0);u16(at+34,0);u16(at+36,0);u32(at+38,0);u32(at+42,e.offset);
            out.set(e.nameBytes,at+46);at+=46+e.nameBytes.length;
        }
        need(at+22===total,"Generated DOCX ZIP offsets did not match.");
        u32(at,0x06054b50);u16(at+4,0);u16(at+6,0);u16(at+8,entries.length);u16(at+10,entries.length);
        u32(at+12,at-central);u32(at+16,central);u16(at+20,0);
        return {buffer:out.buffer,central,centralSize:at-central};
    }catch(e){wipe(out);throw e;}
}
async function edit(buffer,op){
    need(operationOK(op),"Use one supported original paragraph operation.");
    const sourceSize=buffer.byteLength,sourceSha256=await hash(buffer);
    let originalCopy=null,xmlRaw=null,xmlBytes=null,output=null,outputCopy=null,newRaw=null;
    const entries=[];
    try{
        originalCopy=buffer.slice(0);
        const original=await extract(originalCopy); // exact existing full package reader wipes its copy
        need(original.counts.tables===0&&original.counts.cells===0&&original.blocks.length===original.counts.paragraphs&&original.blocks.length<=PARAS,plainError);
        const zip=archive(buffer);
        xmlRaw=await readPart(zip,"word/document.xml");const rawDocSha=await hash(xmlRaw);
        const loc=lexical(xmlRaw,original.blocks),plan=apply(loc.source,loc.spans,original.blocks,op);xmlBytes=plan.xmlBytes;
        // Size bound before reading all original member payloads or writing
        // output. Preserve their central-directory order, not timestamps.
        const total=22+Array.from(zip.entries).reduce((n,[name,e])=>n+30+46+2*E.encode(name).length+(name==="word/document.xml"?xmlBytes.length:e.size),0);
        need(Number.isSafeInteger(total)&&total<=MAX_OUTPUT,"The generated uncompressed DOCX would exceed 2 MiB. Original unchanged.");
        for(const [name,e] of zip.entries){
            const bytes=name==="word/document.xml"?xmlBytes:await readPart(zip,name);
            const next={name,nameBytes:E.encode(name),bytes,crc:crc32(bytes),sourceSize:e.size,sourceSha256:null,sha256:null};
            entries.push(next);next.sha256=await hash(bytes);next.sourceSha256=name==="word/document.xml"?rawDocSha:next.sha256;
        }
        const made=stored(entries,total);output=made.buffer;
        // Only this generated archive is re-read; verify every actual member
        // payload by exact bytes, CRC, name, order and generated size.
        const generated=archive(output);need(generated.entries.size===entries.length,badEdit);
        const names=Array.from(generated.entries.keys());
        for(let i=0;i<entries.length;i++){
            const e=entries[i];need(names[i]===e.name,"Generated member order changed.");
            const member=await readPart(generated,e.name);
            try{need(exactBytes(member,e.bytes),"Generated DOCX did not preserve a verified package member.");}finally{wipe(member);}
        }
        outputCopy=output.slice(0);const verified=await extract(outputCopy);
        need(verified.counts.tables===0&&verified.counts.cells===0&&verified.counts.paragraphs===plan.after.length&&verified.blocks.length===plan.after.length&&
            verified.blocks.every((b,i)=>b.kind==="paragraph"&&b.text===plan.after[i].text),"Generated DOCX changed unintended stored paragraph text.");
        newRaw=await readPart(generated,"word/document.xml");const afterSpans=lexical(newRaw,verified.blocks).spans;
        const before=[],after=[];
        for(let i=0;i<plan.before.length;i++){
            const b=plan.before[i];before.push({record:i+1,text:b.text,xmlSha256:await hashText(b.raw)});
        }
        for(let i=0;i<plan.after.length;i++){
            const b=plan.after[i];
            need(afterSpans[i].raw===b.raw,"Edited Word package did not preserve an exact paragraph span.");
            after.push({record:i+1,sourceRecord:b.sourceRecord,text:b.text,xmlSha256:await hashText(afterSpans[i].raw)});
        }
        const members=entries.map(e=>({name:e.name,size:e.bytes.length,sha256:e.sha256,crc32:hex32(e.crc),sourceSize:e.sourceSize,sourceSha256:e.sourceSha256,offset:e.offset,dataOffset:e.dataOffset}));
        const data={kind:"paragraph-edit",verified:true,sourceSize,sourceSha256,operation:op,before,after,members,outputSize:output.byteLength,
            outputSha256:await hash(output),centralOffset:made.central,centralSize:made.centralSize};
        need(E.encode(JSON.stringify(data)).byteLength<=REVIEW,"The complete Word review is too large. No copy made.");
        data.output=output;output=null;return data;
    }finally{
        wipe(originalCopy);wipe(xmlRaw);wipe(xmlBytes);wipe(output);wipe(outputCopy);wipe(newRaw);
        for(const e of entries)wipe(e.bytes);
    }
}
// A fresh, nonmutating source-only proof independently reads the exact
// original. The edit reply cannot supply its own evidence of original text,
// removed rows, unchanged member hashes or intended full document bytes.
// This action never creates a ZIP or returns original XML/member bytes.
async function sourceProof(buffer,op){
    need(operationOK(op),"Use one supported original paragraph operation.");
    const sourceSize=buffer.byteLength,sourceSha256=await hash(buffer);
    let originalCopy=null,xmlRaw=null,xmlBytes=null;
    try{
        originalCopy=buffer.slice(0);
        const original=await extract(originalCopy);
        need(original.counts.tables===0&&original.counts.cells===0&&original.blocks.length===original.counts.paragraphs&&original.blocks.length<=PARAS,plainError);
        const zip=archive(buffer);
        xmlRaw=await readPart(zip,"word/document.xml");
        const loc=lexical(xmlRaw,original.blocks),plan=apply(loc.source,loc.spans,original.blocks,op);
        xmlBytes=plan.xmlBytes;
        const total=22+Array.from(zip.entries).reduce((n,[name,e])=>n+30+46+2*E.encode(name).length+(name==="word/document.xml"?xmlBytes.length:e.size),0);
        need(Number.isSafeInteger(total)&&total<=MAX_OUTPUT,"The generated uncompressed DOCX would exceed 2 MiB. Original unchanged.");
        const before=[],members=[];
        for(let i=0;i<original.blocks.length;i++)before.push({record:i+1,text:original.blocks[i].text,xmlSha256:await hashText(loc.spans[i].raw)});
        for(const [name,e] of zip.entries){
            const member=name==="word/document.xml"?xmlRaw:await readPart(zip,name);
            try{members.push({name,size:e.size,sha256:await hash(member)});}finally{if(member!==xmlRaw)wipe(member);}
        }
        const data={kind:"paragraph-source-proof",verified:true,sourceSize,sourceSha256,operation:op,before,members,
            editedDocumentSize:xmlBytes.length,editedDocumentSha256:await hash(xmlBytes)};
        need(E.encode(JSON.stringify(data)).byteLength<=REVIEW,"The original Word proof is too large. No copy made.");
        return data;
    }finally{wipe(originalCopy);wipe(xmlRaw);wipe(xmlBytes);}
}
// Only the one typed edit and its bounded original-source proof are
// reachable; no generic ZIP/XML/import API or raw source bytes reply.
self.onmessage=async event=>{
    const m=event.data,id=m?.id;
    if(!Number.isSafeInteger(id)||id<1){wipe(m?.buffer);return;}
    if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,message:"A Word edit is already running."});return;}
    busy=true;let data=null;
    try{
        need(keys(m,"action,buffer,id,operation")&&["edit","source-proof"].includes(m.action)&&m.buffer instanceof ArrayBuffer&&m.buffer.byteLength>=22&&m.buffer.byteLength<=MAX_SOURCE&&operationOK(m.operation),
            "Choose one bounded private DOCX paragraph edit.");
        if(m.action==="source-proof"){
            data=await sourceProof(m.buffer,m.operation);self.postMessage({id,ok:true,...data});
        }else{
            data=await edit(m.buffer,m.operation);self.postMessage({id,ok:true,...data},[data.output]);
        }
        data=null;
    }catch(e){wipe(data?.output);self.postMessage({id,ok:false,message:String(e?.message||badEdit).slice(0,200)});}
    finally{wipe(m?.buffer);busy=false;}
};
})();
