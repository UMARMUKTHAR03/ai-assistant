/* Private one-source exact calculated CSV/TSV column (one closed operation). Papa Parse 5.7.2 is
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
    if(!keys(op,"kind,name,left,right,operator")||op.kind!=="calculate"||
       !heading(op.name)||!heading(op.left)||!heading(op.right)||!["add","subtract"].includes(op.operator))
        fail("Choose one new heading and exactly two named numeric source columns, using plus or minus.");
}
// Input is the same strict 12 whole / 6 fractional decimal format accepted
// by exact numeric sorting. No floats, formula engine, expression parsing,
// implicit zero, locale/currency interpretation or arbitrary precision.
function numericKey(s){
    if(!plain(s))fail("Calculated columns require every selected operand to be an exact signed decimal (12 whole and 6 fractional digits; no blanks, NA, exponent, whitespace or leading zeros).");
    const minus=s.startsWith("-"),value=/^[+-]/.test(s)?s.slice(1):s;
    const [whole,frac=""]=value.split(".");
    const n=BigInt(whole)*1000000n+BigInt(frac.padEnd(6,"0"));
    return minus?-n:n;
}
function canonicalNumber(n){
    if(n===0n)return "0";
    const abs=n<0n?-n:n;
    if(abs>999999999999999999n)fail("A calculated result exceeds the supported 12 whole / 6 fractional decimal digits. No copy made.");
    const whole=(abs/1000000n).toString(),frac=(abs%1000000n).toString().padStart(6,"0").replace(/0+$/,"");
    return (n<0n?"-":"")+whole+(frac?"."+frac:"");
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
    // Complete original validation before calculation. The new output is
    // appended only; all original strings, row and column order stay exact.
    const input=parse(buffer,delimiter),header=input.header,sourceRows=input.rows;
    if(header.includes(operation.name))fail("The new calculated heading already exists. Original columns cannot be overwritten.");
    const left=header.indexOf(operation.left),right=header.indexOf(operation.right);
    if(left<0||right<0)fail("An exact requested numeric heading was not found. Heading matching is case-sensitive.");
    const outputHeader=[...header,operation.name];
    if(outputHeader.length>LIMIT.cols||(sourceRows.length+1)*outputHeader.length>LIMIT.cells)fail("The added column would exceed the 40-column or 10,000-cell output limit.");
    const rowMap=sourceRows.map((_,i)=>i+2),colMap=header.map((_,i)=>i),droppedRows=[],droppedColumns=[];
    const derivedColumn={name:operation.name,operator:operation.operator,leftSourceColumn:left+1,rightSourceColumn:right+1,outputColumn:outputHeader.length};
    const outputRows=sourceRows.map(row=>{
        const a=numericKey(row[left]),b=numericKey(row[right]),v=canonicalNumber(operation.operator==="add"?a+b:a-b);
        return [...row,v];
    });
    let output=null;
    try{
        output=serialize(outputHeader,outputRows,delimiter);
        const checked=parse(output,delimiter,LIMIT.output);
        if(!checked.bom||checked.lineEnding!=="CRLF"||!checked.finalNewline||!rowEqual(outputHeader,checked.header)||
                checked.rows.length!==outputRows.length||!checked.rows.every((row,i)=>rowEqual(row,outputRows[i])))fail("The canonical output failed the exact calculated-value check.");
        const source={size:sourceSize,sha256:sourceSha256,rows:sourceRows.length,bom:input.bom,lineEnding:input.lineEnding,finalNewline:input.finalNewline};
        const result={version:2,kind:"transformed",verified:true,format,operation,source,header,sourceRows,sourceCells:(sourceRows.length+1)*header.length,
            rowMap,colMap,outputHeader,droppedRows,droppedColumns,derivedColumn,emptyBefore:emptyCounts(header,sourceRows),emptyAfter:emptyCounts(outputHeader,checked.rows),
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
