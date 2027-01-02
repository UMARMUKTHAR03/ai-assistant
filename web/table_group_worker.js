/* Private exact complete CSV/TSV group summary report. The existing pinned
   Papa Parse 5.7.2, strict lexical parser/serializer and bounded literal
   values policy are reused. No model, I/O, formulas or inferred grouping. */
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
            if(!v.every(safeCell)){error="Formula-like text is not supported for safe table transformation. Use a plain-text values copy; nothing is changed.";parser.abort();return;}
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
const AGG_HEADER=["Row count","Valid count","Missing count","Sum","Min","Max"];
function validateOperation(op){
    if(!keys(op,"keys,value")||!Array.isArray(op.keys)||op.keys.length<1||op.keys.length>2||
       ![...op.keys].every(heading)||new Set(op.keys).size!==op.keys.length||!heading(op.value)||op.keys.includes(op.value)||
       op.keys.some(x=>AGG_HEADER.includes(x)))fail("Use one or two distinct quoted group headings, different from the numeric heading. Reserved summary headings cannot be group keys.");
}
function numeric(s){
    if(!plain(s))fail("Selected nonempty numeric values must be plain signed decimals (12 whole and 6 fractional digits). Whitespace, NA, units, exponent and leading zeros are not numbers here.");
    const minus=s.startsWith("-"),value=/^[+-]/.test(s)?s.slice(1):s;
    const [whole,frac=""]=value.split(".");
    const n=BigInt(whole)*1000000n+BigInt(frac.padEnd(6,"0"));return minus?-n:n;
}
function printable(n){
    if(n===null)return null;
    const abs=n<0n?-n:n,whole=abs/1000000n,frac=(abs%1000000n).toString().padStart(6,"0").replace(/0+$/,"");
    const out=(n<0n?"-":"")+whole.toString()+(frac?"."+frac:"");
    if(!plain(out))fail("A grouped total exceeds the exact supported decimal output limit. No partial report made.");
    return out;
}
function group(header,rows,op){
    const column=name=>{const i=header.indexOf(name);if(i<0)fail("An exact requested heading was not found. Header matching is case-sensitive.");return i;};
    const cols=op.keys.map(column),value=column(op.value),groups=new Map();
    for(let i=0;i<rows.length;i++){
        const row=rows[i],key=cols.map(c=>row[c]),identity=JSON.stringify(key);
        let g=groups.get(identity);
        if(!g){g={key,records:[],valid:0,missing:0,sum:0n,min:null,max:null};groups.set(identity,g);}
        g.records.push(i+2);
        const raw=row[value];
        if(raw===""){g.missing++;continue;}
        const n=numeric(raw);g.valid++;g.sum+=n;
        if(g.min===null||n<g.min)g.min=n;
        if(g.max===null||n>g.max)g.max=n;
    }
    return Array.from(groups.values(),g=>({key:g.key,records:g.records,count:g.records.length,valid:g.valid,missing:g.missing,
        sum:g.valid?printable(g.sum):null,min:printable(g.min),max:printable(g.max)}));
}
function groupRows(groups){return groups.map(g=>[...g.key,String(g.count),String(g.valid),String(g.missing),g.sum??"",g.min??"",g.max??""]);}
async function summarize(buffer,format,operation){
    validateOperation(operation);
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>LIMIT.bytes||!["csv","tsv"].includes(format))fail("Choose one nonempty CSV or TSV up to 512 KiB.");
    const sourceSize=buffer.byteLength,sourceSha256=await sha(buffer),delimiter=format==="csv"?",":"\t";
    const input=parse(buffer,delimiter),header=input.header,sourceRows=input.rows,groups=group(header,sourceRows,operation);
    const outputHeader=[...operation.keys,...AGG_HEADER],outputRows=groupRows(groups);
    let output=null;
    try{
        output=serialize(outputHeader,outputRows,delimiter);
        const checked=parse(output,delimiter,LIMIT.output);
        if(!checked.bom||checked.lineEnding!=="CRLF"||!checked.finalNewline||!rowEqual(outputHeader,checked.header)||
            checked.rows.length!==outputRows.length||!checked.rows.every((row,i)=>rowEqual(row,outputRows[i])))fail("The canonical grouped output failed exact verification.");
        const source={size:sourceSize,sha256:sourceSha256,rows:sourceRows.length,bom:input.bom,lineEnding:input.lineEnding,finalNewline:input.finalNewline};
        const result={version:1,kind:"group-summary",verified:true,format,operation,source,header,sourceRows,sourceCells:(sourceRows.length+1)*header.length,
            groups,outputHeader,outputSize:output.byteLength,outputSha256:await sha(output),bom:true,lineEnding:"CRLF",finalNewline:true};
        if(encoder.encode(JSON.stringify(result)).byteLength>LIMIT.review)fail("Full literal group review exceeds 1 MiB. Narrow the source; no copy made.");
        result.output=output;output=null;return result;
    }finally{wipe(output);}
}
self.onmessage=async e=>{
    const v=e.data,id=v?.id;
    if(!Number.isSafeInteger(id)||id<1){wipe(v?.buffer);return;}
    if(busy){wipe(v?.buffer);self.postMessage({id,ok:false,message:"A private group summary is already running."});return;}
    busy=true;let result=null;
    try{
        if(!keys(v,"action,buffer,format,id,operation")||v.action!=="group-summary")fail("Unsupported table operation.");
        result=await summarize(v.buffer,v.format,v.operation);
        self.postMessage({id,ok:true,action:"group-summary",data:result},[result.output]);result=null;
    }catch(error){if(result)wipe(result.output);self.postMessage({id,ok:false,message:String(error?.message||"Could not review the grouped table.").slice(0,256)});}
    finally{wipe(v?.buffer);busy=false;}
};
})();
