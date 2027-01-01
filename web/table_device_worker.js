/* Private bounded CSV/TSV analysis. Papa Parse is bundled immediately before
   this code by the integrity-pinned public worker endpoint. No I/O or eval. */
(()=>{
"use strict";
const LIMIT={bytes:2097152,rows:2000,cols:40,cells:40000,cell:2000,header:160};
const SCALE=1000000n,SCALE_DIGITS=6;
let table=null,workbook=null,xlsxBusy=false;
const fail=(message)=>{throw Error(message);};
// Strict linear lexical preflight before Papa's row callback. It bounds work
// even for 2 MiB of delimiters/newlines, rejects ambiguous/malformed syntax,
// and preserves quoted CR/LF. Only LF or CRLF consistently between records.
function preflight(text,delimiter){
    let state=0,field=0,cols=0,records=0,width=0,recordStart=0,newline=null,terminal=0;
    const add=()=>{if(++field>LIMIT.cell)fail("A cell exceeds 2,000 characters.");};
    const cell=()=>{if(++cols>LIMIT.cols)fail("A row exceeds 40 columns.");if(records===0&&field>LIMIT.header)fail("A column heading exceeds 160 characters.");field=0;state=0;};
    const record=(i,length)=>{
        if(i===recordStart)fail("Blank physical records are ambiguous. Remove empty lines (use explicit empty cells).");
        cell();if(!records)width=cols;else if(cols!==width)fail("All data rows must have the same number of cells as the header.");
        if(++records>LIMIT.rows+1||(records-1)*width>LIMIT.cells)fail("The table exceeds the 2,000-row or 40,000-cell limit.");
        cols=0;recordStart=i+length;terminal=length;
    };
    for(let i=0;i<text.length;i++){
        const c=text[i],code=text.charCodeAt(i);
        if((code<32&&c!=="\r"&&c!=="\n"&&c!=="\t")||(code>=127&&code<=159))fail("Unsupported control character in the table.");
        terminal=0;
        if(state===2){
            if(c==='"'){
                if(text[i+1]==='"'){add();i++;}else state=3;
            }else add();
            continue;
        }
        if(c===delimiter){cell();continue;}
        if(c==="\r"||c==="\n"){
            const n=c==="\r"?"\r\n":"\n";
            if(c==="\r"&&text[i+1]!=="\n")fail("Use LF or CRLF line endings.");
            if(newline&&newline!==n)fail("Use consistent LF or CRLF record endings.");
            newline=n;record(i,n.length);i+=n.length-1;continue;
        }
        if(state===3)fail("A closing quote must be followed by a delimiter or record ending.");
        if(c==='"'){if(state!==0)fail("Quote a complete cell; double quotes inside it must be escaped.");state=2;}
        else{state=1;add();}
    }
    if(state===2)fail("Unclosed quoted cell.");
    if(recordStart<text.length)record(text.length,0);
    if(records<2)fail("A header and at least one data row are required.");
    return {records,width,newline:newline||"\n",source:terminal?text.slice(0,-terminal):text};
}
function preview(v){return v.length>100?v.slice(0,100)+"…":v;}
function load(buffer,delimiter){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>LIMIT.bytes||![",","\t"].includes(delimiter))fail("Choose a nonempty CSV or TSV up to 2 MiB.");
    let text;
    try{text=new TextDecoder("utf-8",{fatal:true}).decode(buffer);}catch{fail("Use a valid UTF-8 CSV or TSV.");}
    new Uint8Array(buffer).fill(0);
    if(text.startsWith("\uFEFF"))fail("Use at most one UTF-8 BOM at the beginning.");
    const lex=preflight(text,delimiter),rows=[];let error=null;
    // Explicit dialect; no URL, typing, object keys, dynamic code or subordinate
    // workers. Strict preflight already bounds width, row count and field length.
    Papa.parse(lex.source,{delimiter,newline:lex.newline,header:false,dynamicTyping:false,download:false,worker:false,fastMode:false,skipEmptyLines:false,
        step(result,parser){
            const v=result.data;
            if(result.errors.length||!Array.isArray(v)||v.length!==lex.width||v.some(x=>typeof x!=="string"||x.length>LIMIT.cell)||rows.length>=lex.records){
                error="Malformed or unsupported CSV/TSV records.";parser.abort();return;
            }
            rows.push(v);
        }});
    if(error||rows.length!==lex.records)fail(error||"The table could not be parsed without changing records.");
    const headers=rows.shift();
    if(headers.some(v=>!v.trim()||v.length>LIMIT.header))fail("Each column needs a nonblank heading up to 160 characters.");
    table={headers,rows};
    return {headers,rows:rows.length,preview:rows.slice(0,5).map(row=>row.map(preview))};
}
// Exact numeric interpretation only AFTER the user selects a column. No
// currency symbols, units, IDs with leading zero, exponent or formula parsing.
function decimal(v){
    if(!v.trim())return {missing:true};
    let start=0,end=v.length;
    const space=c=>c===" "||c==="\t";
    while(start<end&&space(v[start]))start++;while(end>start&&space(v[end-1]))end--;
    const t=v.slice(start,end);
    if(!/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(t))return {invalid:true};
    const neg=t.startsWith("-"),unsigned=t.replace(/^[+-]/,""),[whole,fraction=""]=unsigned.split(".");
    const n=BigInt(whole)*SCALE+BigInt(fraction.padEnd(6,"0"));
    return {n:neg?-n:n};
}
function format(n,digits=SCALE_DIGITS){
    const sign=n<0n?"-":"",abs=(n<0n?-n:n).toString().padStart(digits+1,"0");
    const part=abs.slice(-digits).replace(/0+$/,"");
    return sign+abs.slice(0,-digits)+(part?"."+part:"");
}
function rounded(n,d){
    let q=n/d,r=n%d;
    if((r<0n?-r:r)*2n>=d)q+=n<0n?-1n:1n;
    return {value:format(q),rounded:r!==0n};
}
function analyze(numeric,category){
    if(!table||!Number.isSafeInteger(numeric)||numeric<0||numeric>=table.headers.length||
        !(category===null||Number.isSafeInteger(category)&&category>=0&&category<table.headers.length&&category!==numeric))fail("Select a numeric column and, optionally, a different grouping column.");
    let missing=0,invalid=0,sum=0n;const values=[],invalidRows=[],groups=new Map();
    for(let i=0;i<table.rows.length;i++){
        const row=table.rows[i],v=decimal(row[numeric]);
        if(v.missing){missing++;continue;}
        if(v.invalid){invalid++;if(invalidRows.length<8)invalidRows.push(i+2);continue;}
        values.push(v.n);sum+=v.n;
        if(category!==null){
            const label=row[category],key=label.trim()===""?null:label;
            const g=groups.get(key)||{sum:0n,count:0};g.sum+=v.n;g.count++;groups.set(key,g);
        }
    }
    if(invalid||!values.length)return {invalid,missing,valid:values.length,invalidRows,rows:table.rows.length};
    values.sort((a,b)=>a<b?-1:a>b?1:0);
    const count=values.length,mid=Math.floor(count/2),median=count%2?format(values[mid]):format((values[mid-1]+values[mid])*5n,7);
    const mean=rounded(sum,BigInt(count));
    const groupRows=[];let otherSum=0n,otherCount=0,otherGroups=0,groupIndex=0;
    for(const [label,g] of groups){
        if(groupIndex++<12)groupRows.push({label,kind:label===null?"blank":"category",sum:format(g.sum),count:g.count});
        else{otherSum+=g.sum;otherCount+=g.count;otherGroups++;}
    }
    if(otherGroups)groupRows.push({label:null,kind:"other",groups:otherGroups,sum:format(otherSum),count:otherCount});
    return {rows:table.rows.length,columns:table.headers.length,numericColumn:{index:numeric+1,label:table.headers[numeric]},
        categoryColumn:category===null?null:{index:category+1,label:table.headers[category]},
        valid:count,missing,invalid:0,min:format(values[0]),max:format(values[count-1]),sum:format(sum),mean:mean.value,meanRounded:mean.rounded,median,groups:groupRows};
}
async function workbookJob(v,id){
    if(xlsxBusy){self.postMessage({id,ok:false,message:"A workbook is already being inspected."});return;}
    xlsxBusy=true;table=null;
    try{
        if(typeof DeviceXlsx==="undefined")fail("This worker does not support XLSX.");
        if(v.action==="open-workbook"){
            DeviceXlsx.clear(workbook);workbook=null;workbook=await DeviceXlsx.open(v.buffer);
            self.postMessage({id,ok:true,action:v.action,data:DeviceXlsx.list(workbook)});
        }else{
            const result=await DeviceXlsx.select(workbook,v.sheet,v.cached);
            const parsed=load(result.buffer,",");
            self.postMessage({id,ok:true,action:v.action,data:{...parsed,sheet:result.sheet,csv:result.csv}});
        }
    }catch(error){table=null;if(v.action==="open-workbook"){if(workbook)DeviceXlsx.clear(workbook);workbook=null;}self.postMessage({id,ok:false,message:String(error?.message||"XLSX analysis failed.").slice(0,200)});}
    finally{xlsxBusy=false;}
}
self.onmessage=e=>{
    const v=e.data,id=v?.id;
    if(!Number.isSafeInteger(id)||id<1)return;
    if(v.action==="open-workbook"||v.action==="load-sheet"){void workbookJob(v,id);return;}
    if(xlsxBusy){self.postMessage({id,ok:false,message:"A workbook is already being inspected."});return;}
    try{
        if(v.action==="load"){if(workbook&&typeof DeviceXlsx!=="undefined"){DeviceXlsx.clear(workbook);workbook=null;}table=null;const data=load(v.buffer,v.delimiter);self.postMessage({id,ok:true,action:"load",data});}
        else if(v.action==="analyze"){const data=analyze(v.numeric,v.category);self.postMessage({id,ok:true,action:"analyze",data});}
        else fail("Unsupported analysis operation.");
    }catch(error){if(v?.action==="load")table=null;self.postMessage({id,ok:false,message:String(error?.message||"Table analysis failed.").slice(0,200)});}
};
})();
