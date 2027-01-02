/* Closed direct selected-workbook-sheet CSV export. Unchanged pinned
   DeviceXlsx/SAX validates the original. No formula/cached computation,
   numeric analysis, workbook writing, provider, network or import. */
(()=>{
"use strict";
const CAP=2097152,REVIEW=1048576,ROWS=2000,COLS=40,CELLS=40000,FIELD=2000,HEADER=160;
const E=new TextEncoder(),fail=m=>{throw Error(m);},need=(v,m="Unsupported private XLSX sheet export.")=>{if(!v)fail(m);};
const keys=(o,k)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).sort().join(",")===k;
const int=(v,a,b)=>Number.isSafeInteger(v)&&v>=a&&v<=b;
const wipe=b=>{try{if(b instanceof ArrayBuffer)new Uint8Array(b).fill(0);else if(b instanceof Uint8Array)b.fill(0);}catch{}};
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),x=>x.toString(16).padStart(2,"0")).join("");
const plain=s=>/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(s);
const safe=v=>{
 if(typeof v!=="string"||v.length>FIELD)return false;
 for(const ch of v){const n=ch.codePointAt(0);if(n<32&&ch!=="\t"&&ch!=="\r"&&ch!=="\n"||n>=127&&n<=159||n>=0xd800&&n<=0xdfff)return false;}
 if(plain(v))return true;
 for(const ch of v){if(ch==="\t"||ch==="\r"||ch==="\n")return false;if(/[\s\p{Cf}]/u.test(ch))continue;return !/^[=+\-@−]/.test(ch.normalize("NFKC"));}
 return true;
};
const col=n=>n<=26?String.fromCharCode(64+n):"A"+String.fromCharCode(38+n);
const same=(a,b)=>a.byteLength===b.byteLength&&a.every((v,i)=>v===b[i]);
let busy=false;
function visibleList(book){
 const v=DeviceXlsx.list(book);
 need(keys(v,"hidden,sheets")&&Array.isArray(v.sheets)&&int(v.sheets.length,1,32)&&int(v.hidden,0,32)&&v.hidden+v.sheets.length<=32&&
 new Set(v.sheets.map(x=>x.index)).size===v.sheets.length&&new Set(v.sheets.map(x=>x.label)).size===v.sheets.length&&v.sheets.every(x=>keys(x,"index,label")&&int(x.index,0,31)&&typeof x.label==="string"&&x.label.length>=1&&x.label.length<=31),"No supported visible worksheet.");
 return v;
}
async function result(buffer,action,index,label){
 const sourceSize=buffer.byteLength,sourceSha256=await sha(buffer);
 let book=null,output=null,canonical=null,gridBytes=null;
 try{
  book=await DeviceXlsx.open(buffer);const list=visibleList(book);
  if(action==="list")return {kind:"xlsx-csv-list",sourceSize,sourceSha256,...list};
  need(list.sheets.some(s=>s.index===index&&s.label===label),"Choose the exact visible worksheet.");
  // Existing reader's formula-free flag. It never computes formula values.
  const selected=await DeviceXlsx.select(book,index,false);output=selected.buffer;
  need(selected.csv!==null,"This worksheet contains values unsafe for CSV export. Original unchanged.");
  need(typeof selected.csv==="string"&&selected.csv.endsWith("\n")&&output instanceof ArrayBuffer&&int(output.byteLength,1,CAP),"The selected worksheet exceeds the CSV limit.");
  const grid=[];let width=0,bad=false;
  // Parse only the reader's own bounded canonical output, no file/dynamic
  // typing/inferred delimiter; quoted multiline text stays one logical cell.
  Papa.parse(selected.csv.slice(0,-1),{delimiter:",",newline:"\n",header:false,dynamicTyping:false,download:false,worker:false,fastMode:false,skipEmptyLines:false,
   step(r,parser){
    const row=r.data;
    if(r.errors.length||!Array.isArray(row)||!int(row.length,1,COLS)||!row.every(safe)||grid.length>=ROWS+1){bad=true;parser.abort();return;}
    if(!grid.length)width=row.length;
    if(row.length!==width||(grid.length+1)*width>CELLS){bad=true;parser.abort();return;}
    grid.push(row);
   }});
  need(!bad&&grid.length>=2&&grid[0].every(v=>v.trim()&&v.length<=HEADER),"The complete worksheet grid is unsupported or exceeds its limits. No copy made.");
  const sheet=selected.sheet;
  need(keys(sheet,"cached,index,label,range")&&sheet.cached===0&&sheet.index===index&&sheet.label===label&&sheet.range==="A1:"+col(width)+grid.length,"Selected worksheet identity mismatch.");
  canonical=E.encode(grid.map(row=>row.map(v=>'"'+v.replace(/"/g,'""')+'"').join(",")).join("\n")+"\n");
  need(canonical.byteLength<=CAP&&same(canonical,new Uint8Array(output))&&new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(output)===selected.csv,"Generated CSV did not match exact selected stored values.");
  gridBytes=E.encode(JSON.stringify(grid));need(gridBytes.byteLength<=REVIEW,"The complete worksheet review exceeds 1 MiB. No copy made.");
  const data={kind:action==="proof"?"xlsx-csv-proof":"xlsx-csv-export",sourceSize,sourceSha256,...list,sheet,rows:grid.length-1,columns:width,cells:grid.length*width,gridSha256:await sha(gridBytes),outputSize:output.byteLength,outputSha256:await sha(output),bom:false,lineEnding:"LF",finalNewline:true,verified:true};
  if(action==="proof")return data;
  data.grid=grid;need(E.encode(JSON.stringify(data)).byteLength<=REVIEW,"The complete worksheet review exceeds 1 MiB. No copy made.");
  data.output=output;output=null;return data;
 }finally{DeviceXlsx.clear(book);wipe(output);wipe(canonical);wipe(gridBytes);}
}
self.onmessage=async e=>{
 const m=e.data,id=m?.id;if(!int(id,1,Number.MAX_SAFE_INTEGER)){wipe(m?.buffer);return;}
 if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,message:"A worksheet export is already running."});return;}
 busy=true;let data=null;
 try{
  need(m?.buffer instanceof ArrayBuffer&&int(m.buffer.byteLength,22,CAP));
  if(m.action==="list")need(keys(m,"action,buffer,id"));
  else need(["proof","export"].includes(m.action)&&keys(m,"action,buffer,id,index,label")&&int(m.index,0,31)&&typeof m.label==="string"&&int(m.label.length,1,31));
  data=await result(m.buffer,m.action,m.index,m.label);
  if(m.action==="export")self.postMessage({id,ok:true,...data},[data.output]);
  else self.postMessage({id,ok:true,...data});
  data=null;
 }catch(e){wipe(data?.output);self.postMessage({id,ok:false,message:String(e?.message||"Worksheet export failed.").slice(0,200)});}
 finally{wipe(m?.buffer);busy=false;}
};
})();
