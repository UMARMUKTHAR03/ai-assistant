/* Private one-source exact literal CSV/TSV transformation (five closed operations). Papa Parse 5.7.2 is
   bundled immediately before this integrity-pinned worker. No I/O, eval,
   formula engine, dynamic typing, downloads, or subordinate workers. */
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
function validateOperation(op){
    if(!op||typeof op.kind!=="string")fail("Choose one exact supported table transformation.");
    switch(op.kind){
    case "filter":
        if(keys(op,"kind,column,value,comparison")&&heading(op.column)&&literal(op.value,320)&&["eq","neq"].includes(op.comparison))return;
        break;
    case "missing":
        if(keys(op,"kind,column,comparison")&&heading(op.column)&&["empty","nonempty"].includes(op.comparison))return;
        break;
    case "sort":
        if(keys(op,"kind,column,direction,mode")&&heading(op.column)&&["asc","desc"].includes(op.direction)&&["text","number"].includes(op.mode))return;
        break;
    case "columns":
        if(keys(op,"kind,columns")&&Array.isArray(op.columns)&&op.columns.length>=1&&op.columns.length<=LIMIT.cols&&op.columns.every(heading)&&new Set(op.columns).size===op.columns.length)return;
        break;
    case "rename":
        if(keys(op,"kind,column,name")&&heading(op.column)&&heading(op.name))return;
        break;
    }
    fail("Use one exact operation with valid, uniquely quoted headings and literal operands.");
}
// Code-point ordinal (not UTF-16 surrogate ordering or locale collation).
// Stable ties are explicitly anchored to physical logical record identity.
function scalarCompare(a,b){
    const ia=a[Symbol.iterator](),ib=b[Symbol.iterator]();
    for(;;){const x=ia.next(),y=ib.next();
        if(x.done||y.done)return x.done===y.done?0:x.done?-1:1;
        const d=x.value.codePointAt(0)-y.value.codePointAt(0);if(d)return d<0?-1:1;
    }
}
function numericKey(s){
    if(!plain(s))fail("Numeric sort requires every selected value to be an exact signed decimal (12 whole and 6 fractional digits; no blanks, NA, exponent, whitespace or leading zeros).");
    const minus=s.startsWith("-"),value=/^[+-]/.test(s)?s.slice(1):s;
    const [whole,frac=""]=value.split(".");
    const n=BigInt(whole)*1000000n+BigInt(frac.padEnd(6,"0"));
    return minus?-n:n;
}
function transformMaps(header,rows,op){
    const rowIDs=rows.map((_,i)=>i+2),colIDs=header.map((_,i)=>i);
    const column=name=>{const n=header.indexOf(name);if(n<0)fail("An exact requested heading was not found. Header matching is case-sensitive.");return n;};
    let rowMap=rowIDs,colMap=colIDs,outputHeader=header.slice();
    if(op.kind==="columns"){
        colMap=op.columns.map(column);outputHeader=colMap.map(i=>header[i]);
    }else if(op.kind==="rename"){
        const ix=column(op.column);
        if(header.some((name,i)=>i!==ix&&name===op.name))fail("The new heading already exists. Choose an exact unique heading.");
        outputHeader[ix]=op.name;
    }else{
        const ix=column(op.column);
        if(op.kind==="filter"){rowMap=rowIDs.filter(id=>(rows[id-2][ix]===op.value)===(op.comparison==="eq"));}
        else if(op.kind==="missing"){rowMap=rowIDs.filter(id=>(rows[id-2][ix]==="")===(op.comparison==="empty"));}
        else if(op.kind==="sort"){
            const values=rows.map(row=>op.mode==="number"?numericKey(row[ix]):row[ix]),direction=op.direction==="asc"?1:-1;
            rowMap=rowIDs.slice().sort((a,b)=>{
                const x=values[a-2],y=values[b-2],cmp=op.mode==="number"?(x<y?-1:x>y?1:0):scalarCompare(x,y);
                return cmp?direction*cmp:a-b;
            });
        }
    }
    const keptRows=new Set(rowMap),keptCols=new Set(colMap);
    return {rowMap,colMap,outputHeader,droppedRows:rowIDs.filter(id=>!keptRows.has(id)),droppedColumns:colIDs.filter(i=>!keptCols.has(i))};
}
function emptyCounts(header,rows){
    const counts=Array(header.length).fill(0);
    for(const row of rows)row.forEach((v,i)=>{if(v==="")counts[i]++;});
    return counts;
}
async function transform(buffer,format,operation){
    validateOperation(operation);
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>LIMIT.bytes||!["csv","tsv"].includes(format))fail("Choose one nonempty CSV or TSV up to 512 KiB.");
    const sourceSize=buffer.byteLength,sourceSha256=await sha(buffer),delimiter=format==="csv"?",":"\t";
    // Complete original parse/formula validation happens before any filter,
    // projection or rename. Dropped material is never skipped or mutated.
    const input=parse(buffer,delimiter),header=input.header,sourceRows=input.rows;
    const maps=transformMaps(header,sourceRows,operation);
    const {rowMap,colMap,outputHeader}=maps;
    const outputRows=rowMap.map(record=>colMap.map(column=>sourceRows[record-2][column]));
    let output=null;
    try{
        output=serialize(outputHeader,outputRows,delimiter);
        const checked=parse(output,delimiter,LIMIT.output);
        if(!checked.bom||checked.lineEnding!=="CRLF"||!checked.finalNewline||!rowEqual(outputHeader,checked.header)||
                checked.rows.length!==outputRows.length||!checked.rows.every((row,i)=>rowEqual(row,outputRows[i])))fail("The canonical output failed the exact mapped-value check.");
        const source={size:sourceSize,sha256:sourceSha256,rows:sourceRows.length,bom:input.bom,lineEnding:input.lineEnding,finalNewline:input.finalNewline};
        const result={version:1,kind:"transformed",verified:true,format,operation,source,header,sourceRows,sourceCells:(sourceRows.length+1)*header.length,
            ...maps,emptyBefore:emptyCounts(header,sourceRows),emptyAfter:emptyCounts(outputHeader,checked.rows),
            outputSize:output.byteLength,outputSha256:await sha(output),bom:true,lineEnding:"CRLF",finalNewline:true};
        if(encoder.encode(JSON.stringify(result)).byteLength>LIMIT.review)fail("Full literal review exceeds 1 MiB. Narrow the source; no copy made.");
        result.output=output;output=null;return result;
    }finally{wipe(output);}
}
self.onmessage=async e=>{
    const v=e.data,id=v?.id;
    if(!Number.isSafeInteger(id)||id<1){wipe(v?.buffer);return;}
    if(busy){wipe(v?.buffer);self.postMessage({id,ok:false,message:"A private transformation is already running."});return;}
    busy=true;let result=null;
    try{
        if(!keys(v,"action,buffer,format,id,operation")||v.action!=="transform")fail("Unsupported table operation.");
        result=await transform(v.buffer,v.format,v.operation);
        self.postMessage({id,ok:true,action:"transform",data:result},[result.output]);result=null;
    }catch(error){if(result)wipe(result.output);self.postMessage({id,ok:false,message:String(error?.message||"Could not review the transformed table.").slice(0,256)});}
    finally{wipe(v?.buffer);busy=false;}
};
})();
