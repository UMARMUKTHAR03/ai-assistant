/* Private bounded literal document search. Existing pinned DOCX reader +
   SAX immediately precede this suffix. Full supported corpus is validated
   before search. Only first 50 exact citation snippets leave this worker,
   never an index, full document, model result, network or storage. */
(()=>{
"use strict";
const LIMIT={textFile:262144,docxFile:2097152,units:100000,records:1000,line:4096,tabs:16000,utf8:262144,hits:50,query:160,context:100};
const enc=new TextEncoder();
let busy=false;
const nope=m=>{throw Error(m);};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),x=>x.toString(16).padStart(2,"0")).join("");
function queryOK(s){
    if(typeof s!=="string"||s.length<1||s.length>LIMIT.query)return false;
    for(const ch of s){const n=ch.codePointAt(0);if(n<32||n>=127&&n<=159||n>=0xd800&&n<=0xdfff||n>=0xfdd0&&n<=0xfdef||(n&0xffff)>=0xfffe||n===0x2028||n===0x2029||n===34)return false;}
    return true;
}
function wellFormed(s){if(typeof s!=="string")return false;for(const ch of s){const n=ch.codePointAt(0);if(n>=0xd800&&n<=0xdfff)return false;}return true;}
function readText(buffer){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>LIMIT.textFile)nope("Choose a nonempty UTF-8 TXT or Markdown under 256 KiB.");
    const bytes=new Uint8Array(buffer),bom=bytes.length>=3&&bytes[0]===239&&bytes[1]===187&&bytes[2]===191;
    let text;try{text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes.subarray(bom?3:0));}catch{nope("Text file is not valid UTF-8.");}
    if(!/[^\s\p{Cf}]/u.test(text))nope("Choose a text file with readable content.");
    if(text.length>LIMIT.units)nope("Source exceeds 100,000 UTF-16 characters.");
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
    if(lines.length>LIMIT.records||lines.some(line=>line.length>LIMIT.line))nope("Text exceeds 1,000 paragraphs or 4,096 characters per line.");
    return {lines,bom,lineEnding,finalNewline,tabs};
}

const splitAt=(s,i)=>i>0&&i<s.length&&s.charCodeAt(i-1)>=0xd800&&s.charCodeAt(i-1)<=0xdbff&&s.charCodeAt(i)>=0xdc00&&s.charCodeAt(i)<=0xdfff;
function scanner(query){
    let total=0,records=0,units=0,bytes=0;const hits=[];
    function accept(text,location){
        if(!wellFormed(text))nope("Invalid stored Unicode text.");
        records++;units+=text.length;bytes+=enc.encode(text).byteLength;
        if(records>LIMIT.records||units>LIMIT.units||bytes>LIMIT.utf8)nope("Document exceeds the complete corpus limit.");
        // Exact case-sensitive non-overlapping substring. Never a regex or
        // normalization, never combine separate lines/paragraphs/cells.
        let at=0;for(;;){
            const start=text.indexOf(query,at);if(start<0)break;
            const end=start+query.length;at=end;total++;
            if(hits.length<LIMIT.hits){
                let a=Math.max(0,start-LIMIT.context),b=Math.min(text.length,end+LIMIT.context);
                // Stay within 100 UTF-16 units on each side without cutting
                // a surrogate pair, even at the context boundary.
                if(splitAt(text,a))a++;if(splitAt(text,b))b--;
                if(splitAt(text,start)||splitAt(text,end))nope("Unexpected literal match boundary.");
                hits.push({record:records,location,recordLength:text.length,start,end,snippetStart:a,snippetEnd:b,
                    before:text.slice(a,start),match:text.slice(start,end),after:text.slice(end,b)});
            }
        }
    }
    return {accept,finish(meta){if(!records||hits.length!==Math.min(total,LIMIT.hits))nope("Could not verify the complete document search.");
        return {corpus:{records,utf16Units:units,utf8Bytes:bytes,...meta},total,hits};}};
}
function searchText(buffer,query){
    const s=readText(buffer),scan=scanner(query);
    s.lines.forEach((text,i)=>scan.accept(text,{kind:"line",line:i+1}));
    return scan.finish({kind:"lines",bom:s.bom,lineEnding:s.lineEnding,finalNewline:s.finalNewline,lineCount:s.lines.length});
}
async function searchWord(buffer,query){
    // The existing strict whole-package reader must finish successfully
    // before any result is made. It scrubs the input archive in its finally.
    const doc=await extract(buffer),scan=scanner(query);let paragraph=0,table=0,cells=0,records=0;
    if(!Array.isArray(doc.blocks)||doc.blocks.length>1100||!doc.counts)nope("Invalid verified Word corpus.");
    for(let i=0;i<doc.blocks.length;i++){
        const b=doc.blocks[i],block=i+1;
        if(b?.kind==="paragraph"){records++;scan.accept(b.text,{kind:"paragraph",block,paragraph:++paragraph});continue;}
        if(b?.kind!=="table"||!Array.isArray(b.rows)||!b.rows.length||b.rows.length>100||++table>100)nope("Invalid verified Word table.");
        const cols=b.rows[0]?.length;if(!Number.isInteger(cols)||cols<1||cols>20)nope("Invalid verified Word table width.");
        b.rows.forEach((row,r)=>{
            if(!Array.isArray(row)||row.length!==cols)nope("Invalid verified Word rows.");
            row.forEach((cell,c)=>{
                if(!Array.isArray(cell)||!cell.length||++cells>2000)nope("Invalid verified Word cell.");
                cell.forEach((text,p)=>{records++;scan.accept(text,{kind:"table-cell",block,table,row:r+1,column:c+1,cellParagraph:p+1});});
            });
        });
    }
    if(records!==doc.counts.paragraphs||table!==doc.counts.tables||cells!==doc.counts.cells)nope("Incomplete verified Word corpus.");
    return scan.finish({kind:"word",blocks:doc.blocks.length,bodyParagraphs:paragraph,paragraphs:records,tables:table,cells});
}
self.onmessage=async e=>{
    const m=e.data,id=m?.id;
    if(!Number.isSafeInteger(id)||id<1){wipe(m?.buffer);return;}
    if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,message:"A search is already running."});return;}
    busy=true;
    try{
        if(!m||m.action!=="search"||Object.keys(m).sort().join(",")!=="action,buffer,id,query,type"||
           !(m.buffer instanceof ArrayBuffer)||!["txt","md","docx"].includes(m.type)||m.buffer.byteLength<1||m.buffer.byteLength>(m.type==="docx"?LIMIT.docxFile:LIMIT.textFile)||!queryOK(m.query))nope("Unsupported literal search operation, query or source size.");
        const sourceSize=m.buffer.byteLength,sourceSha256=await sha(m.buffer);
        const result=m.type==="docx"?await searchWord(m.buffer,m.query):searchText(m.buffer,m.query);
        const data={version:1,kind:"literal-search",verified:true,sourceType:m.type,sourceSize,sourceSha256,query:m.query,...result};
        if(enc.encode(JSON.stringify(data)).byteLength>262144)nope("Literal citation response exceeds its bounded size.");
        self.postMessage({id,ok:true,action:"search",data});
    }catch(error){self.postMessage({id,ok:false,message:String(error?.message||"Could not search the supported document.").slice(0,200)});}
    finally{wipe(m?.buffer);busy=false;}
};
})();
