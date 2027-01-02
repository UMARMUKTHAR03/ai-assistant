/* Private physical-row-order CSV/TSV line chart data.
   Pinned Papa Parse 5.7.2 is bundled before this code. Only one closed
   in-memory operation; no network, dynamic typing, formula engine or eval. */
(()=>{
"use strict";
const LIMIT={bytes:262144,rows:50,cols:40,cells:2000,cell:2000,header:160};
const SCALE=1000000n,plain=s=>/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(s);
const fail=message=>{throw Error(message);};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),v=>v.toString(16).padStart(2,"0")).join("");
const numericText=v=>v.replace(/^[ \t]+|[ \t]+$/g,"");
// Adapt the existing strict bounded lexical preflight, leaving the original
// bar/XLSX worker and immutable response untouched.
function preflight(text,delimiter){
    let state=0,field=0,cols=0,records=0,width=0,recordStart=0,newline=null,terminal=0;
    const add=()=>{if(++field>LIMIT.cell)fail("A cell exceeds 2,000 characters.");};
    const cell=()=>{if(++cols>LIMIT.cols)fail("A row exceeds 40 columns.");if(records===0&&field>LIMIT.header)fail("A column heading exceeds 160 characters.");field=0;state=0;};
    const record=(i,length)=>{
        if(i===recordStart)fail("Blank physical records are ambiguous. Use explicit quoted empty fields.");
        cell();if(!records)width=cols;else if(cols!==width)fail("All data rows must match the exact header width.");
        if(++records>LIMIT.rows+1||records*width>LIMIT.cells)fail("The table exceeds the 50-row or 2,000-cell limit.");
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
    if(records<3)fail("A header and at least two data rows are required.");
    return {records,width,newline:newline||"\n",lineEnding:newline===null?"none":newline==="\n"?"LF":"CRLF",terminal:terminal>0,source:terminal?text.slice(0,-terminal):text};
}
// No spreadsheet formula-like fields, including unselected columns. NFKC
// checks only the first significant character; it never changes stored text.
function safeCell(v){
    if(plain(numericText(v)))return true;
    for(const c of v){if(/[\s\p{Cf}]/u.test(c))continue;return !/^[=+\-@−]/.test(c.normalize("NFKC"));}
    return true;
}
function parse(buffer,delimiter){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>LIMIT.bytes||![",","\t"].includes(delimiter))fail("Choose a nonempty CSV or TSV within 256 KiB.");
    let text;try{text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(buffer);}catch{fail("Use valid UTF-8 data.");}
    const bom=text.startsWith("\uFEFF");if(bom)text=text.slice(1);if(text.startsWith("\uFEFF"))fail("Use at most one UTF-8 BOM at the beginning.");
    const lex=preflight(text,delimiter),rows=[];let error=null;
    Papa.parse(lex.source,{delimiter,newline:lex.newline,header:false,dynamicTyping:false,download:false,worker:false,fastMode:false,skipEmptyLines:false,
        step(result,parser){
            const v=result.data;
            if(result.errors.length||!Array.isArray(v)||v.length!==lex.width||v.some(x=>typeof x!=="string"||x.length>LIMIT.cell)||rows.length>=lex.records){error="Malformed or unsupported CSV/TSV records.";parser.abort();return;}
            if(!v.every(safeCell)){error="Formula-like text is not supported for private line charts. Use a plain-text values copy; nothing is changed.";parser.abort();return;}
            rows.push(v);
        }});
    if(error||rows.length!==lex.records)fail(error||"The table could not be parsed without changing records.");
    const header=rows.shift();
    if(header.some(v=>!v.replace(/[\s\p{Cf}]/gu,"")||v.length>LIMIT.header)||new Set(header).size!==header.length)fail("Choose exact unique, nonblank column headings (up to 160 characters).");
    return {header,rows,bom,lineEnding:lex.lineEnding,finalNewline:lex.terminal};
}
const labelOK=v=>typeof v==="string"&&v.length<=64&&Boolean(v.trim())&&!/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\uFFFE\uFFFF]/u.test(v);
function decimal(v){
    const t=numericText(v);
    if(!plain(t))fail("Every selected numeric value must be a plain decimal (up to 12 whole and 6 fractional digits).");
    const neg=t.startsWith("-"),[whole,fraction=""]=t.replace(/^[+-]/,"").split(".");
    const n=BigInt(whole)*SCALE+BigInt(fraction.padEnd(6,"0"));
    return neg?-n:n;
}
function fmt(n){
    const sign=n<0n?"-":"",abs=(n<0n?-n:n).toString().padStart(7,"0"),f=abs.slice(-6).replace(/0+$/,"");
    return sign+abs.slice(0,-6)+(f?"."+f:"");
}
// Fixed integer pixel coordinates derived from the exact scaled decimals,
// never Number(value) or an inferred time axis. Include zero; all-zero uses
// an explicit [-1,1] range. The exact values stay in the table and JSON.
function chart(parsed,numeric,label){
    if(!labelOK(numeric)||!labelOK(label)||numeric===label)fail("Choose two different explicit column headings (up to 64 characters).");
    const ni=parsed.header.indexOf(numeric),li=parsed.header.indexOf(label);
    if(ni<0||li<0)fail("The exact case-sensitive column headings were not found.");
    const values=parsed.rows.map(row=>decimal(row[ni]));
    if(parsed.rows.some(row=>!labelOK(row[li])))fail("Every selected label must be nonblank, single-line and up to 64 characters.");
    let lo=0n,hi=0n;for(const n of values){if(n<lo)lo=n;if(n>hi)hi=n;}
    if(lo===hi){lo=-SCALE;hi=SCALE;}
    const round=(n,d)=>Number((2n*n+d)/(2n*d));
    const left=128,right=984,top=130,bottom=492,span=hi-lo,count=BigInt(values.length-1);
    const points=values.map((n,i)=>({row:i+2,label:parsed.rows[i][li],raw:parsed.rows[i][ni],value:fmt(n),
        x:left+round(BigInt(i*(right-left)),count),y:bottom-round((n-lo)*BigInt(bottom-top),span)}));
    return {headers:parsed.header,labelColumn:{index:li+1,name:label},numericColumn:{index:ni+1,name:numeric},
        domain:{min:fmt(lo),max:fmt(hi)},zeroY:bottom-round((-lo)*BigInt(bottom-top),span),points};
}
let busy=false;
self.onmessage=async e=>{
    const v=e.data,id=v?.id;
    if(!Number.isSafeInteger(id)||id<1){wipe(v?.buffer);return;}
    if(busy){wipe(v?.buffer);self.postMessage({id,ok:false,message:"A chart is already being prepared."});return;}
    busy=true;
    try{
        if(!v||v.action!=="line-chart"||Object.keys(v).sort().join(",")!=="action,buffer,format,id,label,numeric"||
           !(v.buffer instanceof ArrayBuffer)||v.buffer.byteLength<1||v.buffer.byteLength>LIMIT.bytes||!["csv","tsv"].includes(v.format))fail("Unsupported line-chart operation or source size.");
        const size=v.buffer.byteLength,sha256=await sha(v.buffer);
        const parsed=parse(v.buffer,v.format==="csv"?",":"\t");
        const data={version:1,source:{format:v.format,size,sha256,bom:parsed.bom,lineEnding:parsed.lineEnding,finalNewline:parsed.finalNewline},...chart(parsed,v.numeric,v.label)};
        self.postMessage({id,ok:true,action:v.action,data});
    }catch(error){self.postMessage({id,ok:false,message:String(error?.message||"Could not prepare the line chart.").slice(0,200)});}
    finally{wipe(v?.buffer);busy=false;}
};
})();
