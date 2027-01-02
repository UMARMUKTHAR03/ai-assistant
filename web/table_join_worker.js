/* Private two-source unique-key exact CSV/TSV inner or left join.
   Uses the existing bounded pinned Papa Parse and literal input policy.
   No inferred keys, type coercion, network, dynamic execution or imports. */
(()=>{
"use strict";
const LIMIT={bytes:524288,output:1048576,review:1048576,rows:500,cols:40,cells:10000,cell:2000,header:160};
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
        if(++records>LIMIT.rows+1||records*width>LIMIT.cells)fail("The table exceeds the 500-data-row or 10,000-cell limit.");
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
    for(const c of v){if(c==="\t"||c==="\r"||c==="\n")return false;if(/[\s\p{Cf}]/u.test(c))continue;return !/^[=+\-@−]/.test(c.normalize("NFKC"));}
    return true;
}
function parse(buffer,delimiter,cap=LIMIT.bytes){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>cap||![",","\t"].includes(delimiter))fail("Table exceeds the allowed byte limit.");
    let text;try{text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(buffer);}catch{fail("Use valid UTF-8 data.");}
    const bom=text.startsWith("\uFEFF");if(bom)text=text.slice(1);if(text.startsWith("\uFEFF"))fail("Use at most one UTF-8 BOM at the beginning.");
    const lex=preflight(text,delimiter),rows=[];let error=null;
    Papa.parse(lex.source,{delimiter,newline:lex.newline,header:false,dynamicTyping:false,download:false,worker:false,fastMode:false,skipEmptyLines:false,
        step(result,parser){
            const v=result.data;
            if(result.errors.length||!Array.isArray(v)||v.length!==lex.width||v.some(x=>typeof x!=="string"||x.length>LIMIT.cell)||rows.length>=lex.records){error="Malformed or unsupported CSV/TSV records.";parser.abort();return;}
            if(!v.every(safeCell)){error="Formula-like text is not supported for safe table join. Use a plain-text values copy; nothing is changed.";parser.abort();return;}
            rows.push(v);
        }});
    if(error||rows.length!==lex.records)fail(error||"The table could not be parsed without changing records.");
    const header=rows.shift();
    if(header.some(v=>!v.replace(/[\s\p{Cf}]/gu,"")||v.length>LIMIT.header)||new Set(header).size!==header.length)fail("Choose exact unique, nonblank column headings (up to 160 characters).");
    return {header,rows,bom,lineEnding:lex.lineEnding,finalNewline:lex.terminal};
}
const rowEqual=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
function serialize(header,data,delimiter){
    const parts=[BOM];let size=BOM.length;
    try{
        for(const row of [header,...data]){
            const part=encoder.encode(row.map(v=>'"'+v.replace(/"/g,'""')+'"').join(delimiter)+"\r\n");
            if(size+part.length>LIMIT.output){part.fill(0);fail("The canonical output exceeds 1 MiB. No copy made.");}
            size+=part.length;parts.push(part);
        }
        const output=new Uint8Array(size);let at=0;for(const part of parts){output.set(part,at);at+=part.length;}
        return output.buffer;
    }finally{for(const part of parts.slice(1))part.fill(0);}
}

const keys=(v,k)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===k.split(",").sort().join(",");
const literal=(v,max,units=false)=>typeof v==="string"&&v.length<=(units?max:2*max)&&(units?v.length:[...v].length)<=max&&
    !/[\x00-\x1f\x7f-\x9f]/u.test(v)&&![...v].some(c=>{const n=c.codePointAt(0);return n>=0xd800&&n<=0xdfff;});
const heading=v=>literal(v,LIMIT.header,true)&&Boolean(v.replace(/[\s\p{Cf}]/gu,""))&&safeCell(v);

function operationOK(op){
    return keys(op,"kind,key")&&["inner","left"].includes(op.kind)&&heading(op.key);
}
function mapping(a,b,op){
    const ia=a.header.indexOf(op.key),ib=b.header.indexOf(op.key);
    if(ia<0||ib<0)fail("The exact key heading must exist in both files.");
    const cols=b.header.map((_,i)=>i).filter(i=>i!==ib),header=[...a.header,...cols.map(i=>b.header[i])];
    if(header.length>LIMIT.cols||new Set(header).size!==header.length)fail("Joined headings must be unique and at most 40 columns. Rename conflicting non-key headings first.");
    const index=(table,key)=>{const m=new Map();table.rows.forEach((r,i)=>{
        const v=r[key];if(!v.replace(/[\s\p{Cf}]/gu,"")||m.has(v))fail("Both files need nonblank, unique exact literal key values. Nothing was inferred or deduplicated.");
        m.set(v,i+2);
    });return m;};
    index(a,ia);const right=index(b,ib),used=new Set(),pairs=[],unmatchedLeft=[],unusedRight=[],rows=[];
    a.rows.forEach((row,i)=>{
        const leftRecord=i+2,rightRecord=right.get(row[ia])??null;
        if(rightRecord===null)unmatchedLeft.push(leftRecord);else used.add(rightRecord);
        if(rightRecord===null&&op.kind==="inner")return;
        if((rows.length+2)*header.length>LIMIT.cells)fail("Joined output exceeds 10,000 cells including headings.");
        pairs.push({leftRecord,rightRecord});
        rows.push([...row,...cols.map(c=>rightRecord===null?"":b.rows[rightRecord-2][c])]);
    });
    for(let i=0;i<b.rows.length;i++)if(!used.has(i+2))unusedRight.push(i+2);
    return {header,rows,pairs,unmatchedLeft,unusedRight,matched:used.size};
}
async function join(buffers,format,operation){
    if(!operationOK(operation)||!Array.isArray(buffers)||buffers.length!==2||!buffers.every(b=>b instanceof ArrayBuffer&&b.byteLength>=1&&b.byteLength<=LIMIT.bytes)||buffers[0]===buffers[1]||buffers.reduce((n,b)=>n+b.byteLength,0)>1048576||!["csv","tsv"].includes(format))fail("Choose two distinct same-format tables, one exact key and explicit join type.");
    const delimiter=format==="csv"?",":"\t",sources=[];
    let output=null;
    try{
        for(const buffer of buffers){const parsed=parse(buffer,delimiter);sources.push({size:buffer.byteLength,sha256:await sha(buffer),...parsed});}
        const plan=mapping(sources[0],sources[1],operation);
        output=serialize(plan.header,plan.rows,delimiter);
        const round=parse(output,delimiter,LIMIT.output);
        if(!round.bom||round.lineEnding!=="CRLF"||!round.finalNewline||!rowEqual(round.header,plan.header)||round.rows.length!==plan.rows.length||!round.rows.every((r,i)=>rowEqual(r,plan.rows[i])))fail("Generated join could not be verified exactly.");
        const data={format,operation,verified:true,sources,header:plan.header,pairs:plan.pairs,unmatchedLeft:plan.unmatchedLeft,unusedRight:plan.unusedRight,matched:plan.matched,rows:plan.rows.length,columns:plan.header.length,cells:(plan.rows.length+1)*plan.header.length,outputSize:output.byteLength,outputSha256:await sha(output),bom:true,lineEnding:"CRLF",finalNewline:true};
        if(encoder.encode(JSON.stringify(data)).byteLength>LIMIT.review)fail("The full joined table review exceeds 1 MiB. No copy made.");
        data.output=output;output=null;return data;
    }finally{wipe(output);}
}
self.onmessage=async e=>{
    const m=e.data,id=m?.id;
    if(!Number.isSafeInteger(id)||id<1){if(Array.isArray(m?.buffers))m.buffers.forEach(wipe);return;}
    if(busy){if(Array.isArray(m?.buffers))m.buffers.forEach(wipe);self.postMessage({id,ok:false,message:"A join is already running."});return;}
    busy=true;let data=null;
    try{
        if(!keys(m,"id,action,format,buffers,operation")||m.action!=="join")fail("Choose one bounded private table join.");
        data=await join(m.buffers,m.format,m.operation);
        self.postMessage({id,ok:true,action:"join",data},[data.output]);data=null;
    }catch(error){wipe(data?.output);self.postMessage({id,ok:false,message:String(error?.message||"Table join failed.").slice(0,200)});}
    finally{if(Array.isArray(m?.buffers))m.buffers.forEach(wipe);busy=false;}
};
})();
