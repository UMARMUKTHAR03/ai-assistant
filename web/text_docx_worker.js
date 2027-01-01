/* Generated-only literal TXT/MD → editable DOCX suffix. Composed with the
   exact pinned DOCX reader and SAX notice; only own generated ZIP is re-read. */
(()=>{
"use strict";
const LIMIT={source:262144,out:2097152,text:100000,paragraphs:1000,line:4096,tabs:16000};
const enc=new TextEncoder(),XML_DECL='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
let busy=false;
const nope=message=>{throw Error(message);};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),x=>x.toString(16).padStart(2,"0")).join("");
function readText(buffer){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>LIMIT.source)nope("Choose a nonempty UTF-8 TXT or Markdown under 256 KiB.");
    const bytes=new Uint8Array(buffer),bom=bytes.length>=3&&bytes[0]===239&&bytes[1]===187&&bytes[2]===191;
    let text;try{text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes.subarray(bom?3:0));}catch{nope("Text file is not valid UTF-8.");}
    if(!/[^\s\p{Cf}]/u.test(text))nope("Choose a text file with readable content.");
    if(text.length>LIMIT.text)nope("Source exceeds 100,000 UTF-16 characters.");
    const crlf=text.includes("\r\n"),withoutPairs=text.replace(/\r\n/g,"");
    if(withoutPairs.includes("\r")||crlf&&withoutPairs.includes("\n"))nope("Use consistent LF or CRLF line endings; bare CR or mixed endings are unsupported.");
    const lineEnding=crlf?"CRLF":text.includes("\n")?"LF":"none",finalNewline=text.endsWith("\n");
    let tabs=0;
    for(const ch of text){
        const n=ch.codePointAt(0);
        if(n<32&&n!==9&&n!==10&&n!==13||n>=127&&n<=159||n>=0xd800&&n<=0xdfff||n>=0xfdd0&&n<=0xfdef||(n&0xffff)>=0xfffe)nope("Source contains unsupported control or XML character; no text changed.");
        if(n===9&&++tabs>LIMIT.tabs)nope("Text exceeds the 16,000-tab budget.");
    }
    const lines=(crlf?text.replace(/\r\n/g,"\n"):text).split("\n");
    if(lines.length>LIMIT.paragraphs||lines.some(line=>line.length>LIMIT.line))nope("Text exceeds 1,000 paragraphs or 4,096 characters per line.");
    return {lines,bom,lineEnding,finalNewline,tabs};
}
// No source bytes appear in attributes, names or relationships. Every
// segment becomes literal XML text; no Markdown, HTML, URL or code meaning.
const escape=value=>value.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
function documentPart(lines){
    const chunks=[XML_DECL,'<w:document xmlns:w="'+S+'"><w:body>'];let units=chunks[0].length+chunks[1].length;
    const add=s=>{units+=s.length;if(units>LIMIT.out)nope("Generated document exceeds the serialized size limit.");chunks.push(s);};
    for(const line of lines){
        if(!line){add("<w:p/>");continue;}
        add("<w:p><w:r>");const segments=line.split("\t");
        for(let i=0;i<segments.length;i++){
            if(i)add("<w:tab/>");
            if(segments[i])add('<w:t xml:space="preserve">'+escape(segments[i])+'</w:t>');
        }
        add("</w:r></w:p>");
    }
    add("</w:body></w:document>");const bytes=enc.encode(chunks.join(""));
    if(bytes.byteLength>LIMIT.out){bytes.fill(0);nope("Generated document exceeds the serialized size limit.");}
    return bytes;
}
function createWord(lines){
    const members=[
        ["[Content_Types].xml",enc.encode(XML_DECL+'<Types xmlns="'+C+'"><Default Extension="rels" ContentType="'+relsMime+'"/><Override PartName="/word/document.xml" ContentType="'+word+'document.main+xml"/></Types>')],
        ["_rels/.rels",enc.encode(XML_DECL+'<Relationships xmlns="'+R+'"><Relationship Id="rId1" Type="'+O+'/officeDocument" Target="word/document.xml"/></Relationships>')],
        ["word/document.xml",documentPart(lines)]
    ];let output=null;
    try{
        // Same bounded stored-ZIP32 pattern as the existing values-as-text
        // XLSX generator; reuse the unchanged DOCX reader's exact CRC32. No
        // arbitrary archive input, extra fields, descriptors or compression.
        const entries=members.map(([name,bytes])=>({name:enc.encode(name),bytes,crc:crc32(bytes),offset:0}));
        const localSize=entries.reduce((n,e)=>n+30+e.name.byteLength+e.bytes.byteLength,0),centralSize=entries.reduce((n,e)=>n+46+e.name.byteLength,0),total=localSize+centralSize+22;
        if(!Number.isSafeInteger(total)||total>LIMIT.out)nope("The generated DOCX exceeds the 2 MiB serialized limit.");
        output=new Uint8Array(total);const d=new DataView(output.buffer);let at=0;
        const u16=(p,n)=>d.setUint16(p,n,true),u32=(p,n)=>d.setUint32(p,n,true),put=(p,b)=>output.set(b,p);
        for(const e of entries){
            e.offset=at;u32(at,0x04034b50);u16(at+4,20);u16(at+6,0);u16(at+8,0);u16(at+10,0);u16(at+12,33);
            u32(at+14,e.crc);u32(at+18,e.bytes.byteLength);u32(at+22,e.bytes.byteLength);u16(at+26,e.name.byteLength);u16(at+28,0);
            put(at+30,e.name);put(at+30+e.name.byteLength,e.bytes);at+=30+e.name.byteLength+e.bytes.byteLength;
        }
        if(at!==localSize)nope("Generated ZIP local offsets did not match.");
        for(const e of entries){
            u32(at,0x02014b50);u16(at+4,20);u16(at+6,20);u16(at+8,0);u16(at+10,0);u16(at+12,0);u16(at+14,33);
            u32(at+16,e.crc);u32(at+20,e.bytes.byteLength);u32(at+24,e.bytes.byteLength);u16(at+28,e.name.byteLength);u16(at+30,0);u16(at+32,0);u16(at+34,0);u16(at+36,0);u32(at+38,0);u32(at+42,e.offset);
            put(at+46,e.name);at+=46+e.name.byteLength;
        }
        if(at!==localSize+centralSize||at+22!==total)nope("Generated ZIP central offsets did not match.");
        u32(at,0x06054b50);u16(at+4,0);u16(at+6,0);u16(at+8,entries.length);u16(at+10,entries.length);u32(at+12,centralSize);u32(at+16,localSize);u16(at+20,0);
        const result=output.buffer;output=null;return result;
    }finally{for(const [,bytes] of members)bytes.fill(0);if(output)output.fill(0);}
}
async function convert(buffer,type){
    if(!["txt","md"].includes(type))nope("Choose TXT or Markdown literal text.");
    let output=null,copy=null;
    try{
        const sourceSize=buffer.byteLength,sourceSha256=await sha(buffer),source=readText(buffer),lines=source.lines;
        output=createWord(lines);
        // No user DOCX is ever given to extract(). It receives a copy of the
        // fixed package we just built; extract wipes that copy on completion.
        copy=output.slice(0);const verified=await extract(copy);
        if(verified.counts.paragraphs!==lines.length||verified.counts.tables!==0||verified.counts.cells!==0||verified.blocks.length!==lines.length||!verified.blocks.every((b,i)=>b.kind==="paragraph"&&b.text===lines[i]))nope("Generated Word document did not preserve the exact literal paragraphs.");
        const outputSha256=await sha(output);
        const result={kind:"converted",verified:true,sourceType:type,sourceSize,sourceSha256,bom:source.bom,lineEnding:source.lineEnding,finalNewline:source.finalNewline,tabs:source.tabs,
            paragraphs:lines.length,lines,output,outputSize:output.byteLength,outputSha256};output=null;return result;
    }finally{wipe(copy);wipe(output);}
}
// Original pinned reader installs an onmessage handler in its own bundle.
// Here it is synchronously replaced before any events can be dispatched;
// ONLY this exact generate operation is reachable on the new asset.
self.onmessage=async event=>{
    const m=event.data,id=m?.id;
    if(!Number.isSafeInteger(id)||id<1){wipe(m?.buffer);return;}
    if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,message:"A conversion is already running."});return;}
    busy=true;let result=null;
    try{
        if(m.action!=="convert"||Object.keys(m).sort().join(",")!=="action,buffer,id,type"||!(m.buffer instanceof ArrayBuffer)||m.buffer.byteLength<1||m.buffer.byteLength>LIMIT.source)nope("Unsupported conversion operation or source size.");
        result=await convert(m.buffer,m.type);self.postMessage({id,ok:true,...result},[result.output]);result=null;
    }catch(error){wipe(result?.output);self.postMessage({id,ok:false,message:String(error?.message||"Could not convert the selected text.").slice(0,200)});}
    finally{wipe(m?.buffer);busy=false;}
};
})();
