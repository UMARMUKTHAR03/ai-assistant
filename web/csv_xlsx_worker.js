/* Generated-only local CSV/TSV → one-sheet XLSX text values.
   Pinned Papa Parse + DeviceXlsx/SAX precede this code. The only workbook
   ever opened by DeviceXlsx here is a copy of our own fixed-part output. */
(()=>{
"use strict";
const LIMIT={source:524288,out:2097152,rows:1000,cols:40,cells:20000,cell:2000,header:160};
const enc=new TextEncoder(),plain=s=>/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(s);
const S="http://schemas.openxmlformats.org/spreadsheetml/2006/main",R="http://schemas.openxmlformats.org/package/2006/relationships",O="http://schemas.openxmlformats.org/officeDocument/2006/relationships",C="http://schemas.openxmlformats.org/package/2006/content-types";
const XML='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
let busy=false;
const fail=message=>{throw Error(message);};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),x=>x.toString(16).padStart(2,"0")).join("");
const eq=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
// Strict linear lexical preflight adapted from the existing pinned private
// table parser, with the narrower conversion budgets (including headers).
function preflight(text,delimiter){
    let state=0,field=0,cols=0,records=0,width=0,recordStart=0,newline=null,terminal=0;
    const add=()=>{if(++field>LIMIT.cell)fail("A cell exceeds 2,000 characters.");};
    const cell=()=>{if(++cols>LIMIT.cols)fail("A row exceeds 40 columns.");if(records===0&&field>LIMIT.header)fail("A column heading exceeds 160 characters.");field=0;state=0;};
    const record=(i,length)=>{
        if(i===recordStart)fail("Blank physical records are ambiguous. Use explicit quoted empty fields.");
        cell();if(!records)width=cols;else if(cols!==width)fail("All data rows must match the exact header width.");
        if(++records>LIMIT.rows+1||records*width>LIMIT.cells)fail("The table exceeds the 1,000-data-row or 20,000-cell budget including headings.");
        cols=0;recordStart=i+length;terminal=length;
    };
    for(let i=0;i<text.length;i++){
        const c=text[i],code=text.charCodeAt(i);
        if((code<32&&c!=="\r"&&c!=="\n"&&c!=="\t")||(code>=127&&code<=159))fail("Unsupported control character in the table.");
        terminal=0;
        if(state===2){if(c==='"'){if(text[i+1]==='"'){add();i++;}else state=3;}else add();continue;}
        if(c===delimiter){cell();continue;}
        if(c==="\r"||c==="\n"){
            const n=c==="\r"?"\r\n":"\n";if(c==="\r"&&text[i+1]!=="\n")fail("Use LF or CRLF record endings.");
            if(newline&&newline!==n)fail("Use consistent LF or CRLF record endings.");newline=n;record(i,n.length);i+=n.length-1;continue;
        }
        if(state===3)fail("A closing quote must be followed by a delimiter or record ending.");
        if(c==='"'){if(state!==0)fail("Quote a complete cell; double quotes inside it must be escaped.");state=2;}else{state=1;add();}
    }
    if(state===2)fail("Unclosed quoted cell.");
    if(recordStart<text.length)record(text.length,0);
    if(records<2)fail("Choose a nonblank header and at least one data row.");
    return {records,width,newline:newline||"\n",lineEnding:newline===null?"none":newline==="\n"?"LF":"CRLF",terminal:terminal>0,source:terminal?text.slice(0,-terminal):text};
}
function safeCell(v){
    if(typeof v!=="string"||v.length>LIMIT.cell||/_x[0-9a-f]{4}_/iu.test(v))fail("Excel escape-like text (_xHHHH_) is unsupported; no value changed.");
    for(const ch of v){
        const n=ch.codePointAt(0);
        if(n<32&&![9,10,13].includes(n)||n>=127&&n<=159||n>=0xd800&&n<=0xdfff||n>=0xfdd0&&n<=0xfdef||(n&0xffff)>=0xfffe)fail("Unsupported XML or Unicode character; no value changed.");
    }
    if(plain(v))return;
    for(const ch of v){
        if(/[\s\p{Cf}]/u.test(ch))continue;
        if(/^[=+\-@−]/.test(ch.normalize("NFKC")))fail("Formula-like cell refused. Use a plain-text values copy; nothing is changed.");
        break;
    }
}
function parse(buffer,delimiter,cap){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>cap||![",","\t"].includes(delimiter))fail("Choose a nonempty CSV or TSV within the source limit.");
    let text;try{text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(buffer);}catch{fail("Use valid UTF-8 data.");}
    const bom=text.startsWith("\uFEFF");if(bom)text=text.slice(1);if(text.startsWith("\uFEFF"))fail("Use at most one UTF-8 BOM at the beginning.");
    const lex=preflight(text,delimiter),grid=[];let error=null;
    Papa.parse(lex.source,{delimiter,newline:lex.newline,header:false,dynamicTyping:false,download:false,worker:false,fastMode:false,skipEmptyLines:false,
        step(result,parser){
            const row=result.data;
            if(result.errors.length||!Array.isArray(row)||row.length!==lex.width||row.some(x=>typeof x!=="string"||x.length>LIMIT.cell)||grid.length>=lex.records){
                error="Malformed or unsupported CSV/TSV records.";parser.abort();return;}
            try{row.forEach(safeCell);}catch(e){error=e.message;parser.abort();return;}
            grid.push(row);
        }});
    if(error||grid.length!==lex.records)fail(error||"The table could not be parsed without changing records.");
    const header=grid[0];
    if(header.some(v=>!v.replace(/[\s\p{Cf}]/gu,"")||v.length>LIMIT.header)||new Set(header).size!==header.length)fail("Choose exact unique, nonblank column headings (up to 160 characters).");
    return {grid,bom,lineEnding:lex.lineEnding,finalNewline:lex.terminal};
}
// All data cells (including headers, explicit empty fields and signed
// canonical decimals) are inline strings. Source text is allowed only
// inside <t>, never in names, relationships, attributes or a formula.
const escape=v=>v.replace(/[&<>\r]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\r":"&#13;"})[c]);
const col=n=>n<=26?String.fromCharCode(64+n):"A"+String.fromCharCode(64+n-26);
function worksheet(grid){
    const parts=[];let size=0;
    const append=s=>{const b=enc.encode(s);if(size+b.byteLength>LIMIT.out){b.fill(0);fail("The generated XLSX exceeds the 2 MiB serialized limit.");}size+=b.byteLength;parts.push(b);};
    try{
        append(XML+'<worksheet xmlns="'+S+'"><sheetData>');
        for(let i=0;i<grid.length;i++){
            const row=i+1;append('<row r="'+row+'">');
            for(let j=0;j<grid[i].length;j++)append('<c r="'+col(j+1)+row+'" t="inlineStr"><is><t xml:space="preserve">'+escape(grid[i][j])+'</t></is></c>');
            append('</row>');
        }
        append('</sheetData></worksheet>');
        const out=new Uint8Array(size);let at=0;for(const b of parts){out.set(b,at);at+=b.byteLength;}return out;
    }finally{for(const b of parts)b.fill(0);}
}
const CRC=Uint32Array.from({length:256},(_,i)=>{let n=i;for(let j=0;j<8;j++)n=n&1?0xedb88320^(n>>>1):n>>>1;return n>>>0;});
const crc32=b=>{let c=0xffffffff;for(const x of b)c=CRC[(c^x)&255]^(c>>>8);return (c^0xffffffff)>>>0;};
function workbook(grid){
    const members=[
        ["[Content_Types].xml",enc.encode(XML+'<Types xmlns="'+C+'"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')],
        ["_rels/.rels",enc.encode(XML+'<Relationships xmlns="'+R+'"><Relationship Id="rId1" Type="'+O+'/officeDocument" Target="xl/workbook.xml"/></Relationships>')],
        ["xl/workbook.xml",enc.encode(XML+'<workbook xmlns="'+S+'" xmlns:r="'+O+'"><sheets><sheet name="Data" sheetId="1" r:id="rId1"/></sheets></workbook>')],
        ["xl/_rels/workbook.xml.rels",enc.encode(XML+'<Relationships xmlns="'+R+'"><Relationship Id="rId1" Type="'+O+'/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')],
        ["xl/worksheets/sheet1.xml",worksheet(grid)]
    ];
    let output=null;
    try{
        const entries=members.map(([name,bytes])=>({name:enc.encode(name),bytes,crc:crc32(bytes),offset:0}));
        const localSize=entries.reduce((n,e)=>n+30+e.name.byteLength+e.bytes.byteLength,0),centralSize=entries.reduce((n,e)=>n+46+e.name.byteLength,0),total=localSize+centralSize+22;
        if(total>LIMIT.out||!Number.isSafeInteger(total))fail("The generated XLSX exceeds the 2 MiB serialized limit. Narrow the source.");
        // Deterministic stored ZIP32, fixed ASCII names, no extras, descriptors,
        // encryption, comments, macros, external links, or arbitrary imports.
        output=new Uint8Array(total);const d=new DataView(output.buffer);let at=0;
        const u16=(p,n)=>d.setUint16(p,n,true),u32=(p,n)=>d.setUint32(p,n,true),put=(p,b)=>output.set(b,p);
        for(const e of entries){
            e.offset=at;u32(at,0x04034b50);u16(at+4,20);u16(at+6,0);u16(at+8,0);u16(at+10,0);u16(at+12,33);
            u32(at+14,e.crc);u32(at+18,e.bytes.byteLength);u32(at+22,e.bytes.byteLength);u16(at+26,e.name.byteLength);u16(at+28,0);
            put(at+30,e.name);put(at+30+e.name.byteLength,e.bytes);at+=30+e.name.byteLength+e.bytes.byteLength;
        }
        if(at!==localSize)fail("Generated ZIP local offsets did not match.");
        for(const e of entries){
            u32(at,0x02014b50);u16(at+4,20);u16(at+6,20);u16(at+8,0);u16(at+10,0);u16(at+12,0);u16(at+14,33);
            u32(at+16,e.crc);u32(at+20,e.bytes.byteLength);u32(at+24,e.bytes.byteLength);u16(at+28,e.name.byteLength);u16(at+30,0);u16(at+32,0);u16(at+34,0);u16(at+36,0);u32(at+38,0);u32(at+42,e.offset);
            put(at+46,e.name);at+=46+e.name.byteLength;
        }
        if(at!==localSize+centralSize||at+22!==total)fail("Generated ZIP central offsets did not match.");
        u32(at,0x06054b50);u16(at+4,0);u16(at+6,0);u16(at+8,entries.length);u16(at+10,entries.length);u32(at+12,centralSize);u32(at+16,localSize);u16(at+20,0);
        const result=output.buffer;output=null;return result;
    }finally{for(const [,bytes] of members)bytes.fill(0);if(output)output.fill(0);}
}
const preview=v=>v.length<=100?v:v.slice(0,100).replace(/[\uD800-\uDBFF]$/u,"")+"…";
async function convert(buffer,type){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>LIMIT.source||!["csv","tsv"].includes(type))fail("Choose a nonempty local CSV or TSV within 512 KiB.");
    let output=null,copy=null,book=null,roundTrip=null;
    try{
        const sourceSize=buffer.byteLength,sourceSha256=await sha(buffer),source=parse(buffer,type==="csv"?",":"\t",LIMIT.source),grid=source.grid;
        output=workbook(grid);
        // Re-read only a copy of the generated workbook using the unchanged
        // pinned DeviceXlsx reader. Its clear() wipes that copy, not our output.
        copy=output.slice(0);book=await DeviceXlsx.open(copy);
        const list=DeviceXlsx.list(book);
        if(list.hidden!==0||list.sheets.length!==1||list.sheets[0].index!==0||list.sheets[0].label!=="Data")fail("The generated workbook failed its one-sheet verification.");
        const selected=await DeviceXlsx.select(book,0,false);roundTrip=selected.buffer;
        const check=parse(roundTrip,",",LIMIT.out).grid;
        if(selected.sheet.cached!==0||selected.sheet.index!==0||selected.sheet.label!=="Data"||selected.sheet.range!=="A1:"+col(grid[0].length)+grid.length||
           check.length!==grid.length||!grid.every((row,i)=>eq(row,check[i])))fail("The generated workbook did not preserve the exact literal grid.");
        const outputSha256=await sha(output),rows=grid.length-1,columns=grid[0].length;
        const result={kind:"converted",sourceType:type,sourceSize,sourceSha256,bom:source.bom,lineEnding:source.lineEnding,finalNewline:source.finalNewline,
            header:grid[0],rows,columns,cells:grid.length*columns,first:grid.slice(1,6).map(row=>row.map(preview)),last:grid[grid.length-1].map(preview),
            sheet:"Data",range:selected.sheet.range,verified:true,output,outputSize:output.byteLength,outputSha256};
        output=null;return result;
    }finally{DeviceXlsx.clear(book);wipe(copy);wipe(roundTrip);wipe(output);}
}
self.onmessage=async event=>{
    const m=event.data,id=m?.id;
    if(!Number.isSafeInteger(id)||id<1){wipe(m?.buffer);return;}
    if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,message:"A conversion is already running."});return;}
    busy=true;let result=null;
    try{
        if(m.action!=="convert"||Object.keys(m).sort().join(",")!=="action,buffer,id,type")fail("Unsupported conversion operation.");
        result=await convert(m.buffer,m.type);self.postMessage({id,ok:true,...result},[result.output]);result=null;
    }catch(error){wipe(result?.output);self.postMessage({id,ok:false,message:String(error?.message||"Could not convert the selected table.").slice(0,200)});}
    finally{wipe(m?.buffer);busy=false;}
};
})();
