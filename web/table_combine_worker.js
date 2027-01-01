/* Private two-source literal CSV/TSV combination. Papa Parse 5.7.2 is
   bundled immediately before this integrity-pinned worker. No I/O, eval,
   formula engine, dynamic typing, downloads, or subordinate workers. */
(()=>{
"use strict";
const LIMIT={bytes:2097152,rows:2000,cols:40,cells:40000,cell:2000,header:160};
const encoder=new TextEncoder(),BOM=Uint8Array.of(239,187,191),plain=s=>/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(s);
let busy=false;
const fail=message=>{throw Error(message);};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),v=>v.toString(16).padStart(2,"0")).join("");
// Adapt the proven linear table-device lexical preflight, without changing
// that pinned analysis/XLSX worker. Permit header-only input, but not ambiguous
// blank physical records; an explicit quoted empty field remains a record.
function preflight(text,delimiter){
    let state=0,field=0,cols=0,records=0,width=0,recordStart=0,newline=null,terminal=0;
    const add=()=>{if(++field>LIMIT.cell)fail("A cell exceeds 2,000 characters.");};
    const cell=()=>{if(++cols>LIMIT.cols)fail("A row exceeds 40 columns.");if(records===0&&field>LIMIT.header)fail("A column heading exceeds 160 characters.");field=0;state=0;};
    const record=(i,length)=>{
        if(i===recordStart)fail("Blank physical records are ambiguous. Use explicit quoted empty fields.");
        cell();if(!records)width=cols;else if(cols!==width)fail("All data rows must match the exact header width.");
        if(++records>LIMIT.rows+1||records*width>LIMIT.cells)fail("The table exceeds the 2,000-row or 40,000-cell limit.");
        cols=0;recordStart=i+length;terminal=length;
    };
    for(let i=0;i<text.length;i++){
        const c=text[i],code=text.charCodeAt(i);
        if((code<32&&c!=="\r"&&c!=="\n"&&c!=="\t")||(code>=127&&code<=159))fail("Unsupported control character in the table.");
        terminal=0;
        if(state===2){if(c==='"'){if(text[i+1]==='"'){add();i++;}else state=3;}else add();continue;}
        if(c===delimiter){cell();continue;}
        if(c==="\r"||c==="\n"){
            const n=c==="\r"?"\r\n":"\n";
            if(c==="\r"&&text[i+1]!=="\n")fail("Use LF or CRLF record endings.");
            if(newline&&newline!==n)fail("Use consistent LF or CRLF record endings within each file.");
            newline=n;record(i,n.length);i+=n.length-1;continue;
        }
        if(state===3)fail("A closing quote must be followed by a delimiter or record ending.");
        if(c==='"'){if(state!==0)fail("Quote a complete cell; double quotes inside it must be escaped.");state=2;}
        else{state=1;add();}
    }
    if(state===2)fail("Unclosed quoted cell.");
    if(recordStart<text.length)record(text.length,0);
    if(records<1)fail("A nonblank header is required.");
    return {records,width,newline:newline||"\n",lineEnding:newline===null?"none":newline==="\n"?"LF":"CRLF",terminal:terminal>0,source:terminal?text.slice(0,-terminal):text};
}
// Refuse formula-like cells, do not modify them. Same conservative numeric
// exception as the existing private workbook export. NFKC only inspects the
// first significant code point; the literal field is never normalized.
function safeCell(v){
    if(plain(v))return true;
    for(const c of v){if(/[\s\p{Cf}]/u.test(c))continue;return !/^[=+\-@−]/.test(c.normalize("NFKC"));}
    return true;
}
function parse(buffer,delimiter){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>LIMIT.bytes||![",","\t"].includes(delimiter))fail("Choose a nonempty CSV or TSV within 2 MiB.");
    let text;try{text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(buffer);}catch{fail("Use valid UTF-8 data.");}
    const bom=text.startsWith("\uFEFF");if(bom)text=text.slice(1);if(text.startsWith("\uFEFF"))fail("Use at most one UTF-8 BOM at the beginning.");
    const lex=preflight(text,delimiter),rows=[];let error=null;
    Papa.parse(lex.source,{delimiter,newline:lex.newline,header:false,dynamicTyping:false,download:false,worker:false,fastMode:false,skipEmptyLines:false,
        step(result,parser){
            const v=result.data;
            if(result.errors.length||!Array.isArray(v)||v.length!==lex.width||v.some(x=>typeof x!=="string"||x.length>LIMIT.cell)||rows.length>=lex.records){error="Malformed or unsupported CSV/TSV records.";parser.abort();return;}
            if(!v.every(safeCell)){error="Formula-like text is not supported for safe table combination. Use a plain-text values copy; nothing is changed.";parser.abort();return;}
            rows.push(v);
        }});
    if(error||rows.length!==lex.records)fail(error||"The table could not be parsed without changing records.");
    const header=rows.shift();
    if(header.some(v=>!v.replace(/[\s\p{Cf}]/gu,"")||v.length>LIMIT.header)||new Set(header).size!==header.length)fail("Choose exact unique, nonblank column headings (up to 160 characters).");
    return {header,rows,bom,lineEnding:lex.lineEnding,finalNewline:lex.terminal};
}
const rowEqual=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
const preview=v=>{if(v.length<=100)return v;const part=v.slice(0,100);return part.replace(/[\uD800-\uDBFF]$/u,"")+"…";};
function previewRows(rows){return {first:rows.slice(0,5).map(row=>row.map(preview)),last:rows.length?rows[rows.length-1].map(preview):null};}
function serialize(header,data,delimiter){
    const parts=[BOM];let size=BOM.length;
    try{
        for(const row of [header,...data]){
            const part=encoder.encode(row.map(v=>'"'+v.replace(/"/g,'""')+'"').join(delimiter)+"\r\n");
            if(size+part.length>LIMIT.bytes){part.fill(0);fail("The canonical combined copy exceeds 2 MiB. Narrow the two inputs.");}
            size+=part.length;parts.push(part);
        }
        const output=new Uint8Array(size);let at=0;for(const part of parts){output.set(part,at);at+=part.length;}
        return output.buffer;
    }finally{for(const part of parts.slice(1))part.fill(0);}
}
async function combine(buffers,format){
    if(!Array.isArray(buffers)||buffers.length!==2||buffers[0]===buffers[1]||buffers.some(b=>!(b instanceof ArrayBuffer)||b.byteLength<1||b.byteLength>LIMIT.bytes)||
       buffers[0].byteLength+buffers[1].byteLength>LIMIT.bytes||!["csv","tsv"].includes(format))fail("Choose two same-format files totaling at most 2 MiB.");
    const delimiter=format==="csv"?",":"\t",sizes=buffers.map(b=>b.byteLength),hashes=await Promise.all(buffers.map(sha));
    const inputs=buffers.map(b=>parse(b,delimiter));
    const [first,second]=inputs,header=first.header;
    if(!rowEqual(header,second.header))fail("Column headings must match exactly, in the same order. No copy made.");
    const count=first.rows.length+second.rows.length;
    if(count>LIMIT.rows||(count+2)*header.length>LIMIT.cells)fail("Combined files exceed the aggregate 2,000-row or 40,000-cell budget (including both headers).");
    const ordered=[...first.rows,...second.rows];
    let output=null;
    try{
        output=serialize(header,ordered,delimiter);
        const checked=parse(output,delimiter);
        if(!checked.bom||checked.lineEnding!=="CRLF"||!checked.finalNewline||!rowEqual(header,checked.header)||checked.rows.length!==ordered.length||!checked.rows.every((row,i)=>rowEqual(row,ordered[i])))fail("Combined copy did not preserve the exact ordered cell values.");
        const outputSha256=await sha(output);
        const result={format,header,rows:count,columns:header.length,cells:(count+1)*header.length,sourceCells:(count+2)*header.length,
            sources:inputs.map((v,i)=>({size:sizes[i],sha256:hashes[i],rows:v.rows.length,bom:v.bom,lineEnding:v.lineEnding,finalNewline:v.finalNewline,...previewRows(v.rows)})),
            output,outputSha256,size:output.byteLength,bom:true,lineEnding:"CRLF",finalNewline:true,verified:true};
        output=null;return result;
    }finally{wipe(output);}
}
self.onmessage=async e=>{
    const v=e.data,id=v?.id;
    if(!Number.isSafeInteger(id)||id<1){if(Array.isArray(v?.buffers))for(const b of v.buffers)wipe(b);return;}
    if(busy){if(Array.isArray(v?.buffers))for(const b of v.buffers)wipe(b);self.postMessage({id,ok:false,message:"A table combination is already running."});return;}
    busy=true;let result=null;
    try{
        if(!v||v.action!=="combine"||Object.keys(v).sort().join(",")!=="action,buffers,format,id")fail("Unsupported table operation.");
        result=await combine(v.buffers,v.format);
        self.postMessage({id,ok:true,action:"combine",data:result},[result.output]);result=null;
    }catch(error){if(result)wipe(result.output);self.postMessage({id,ok:false,message:String(error?.message||"Could not combine the selected tables.").slice(0,200)});}
    finally{if(Array.isArray(v?.buffers))for(const b of v.buffers)wipe(b);busy=false;}
};
})();
