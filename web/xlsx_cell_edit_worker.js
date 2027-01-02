/* One private existing visible inline-string XLSX cell edit-copy.
   The unchanged pinned reader validates source and output; only one
   independently located text leaf is replaced. No formula engine. */
(()=>{
"use strict";
const S="http://schemas.openxmlformats.org/spreadsheetml/2006/main",XML="http://www.w3.org/XML/1998/namespace";
const CAP=2097152,REVIEW=1048576,MAX_NODE=110000,MAX_SHEETS=32,LITERAL=1024;
const E=new TextEncoder(),bad="Unsupported private XLSX cell edit.",spanBad="Could not verify the exact existing inline text cell.";
const fail=m=>{throw Error(m);},need=(v,m=bad)=>{if(!v)fail(m);},check=need;
const keys=(o,k)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).sort().join(",")===k;
const int=(v,a,b)=>Number.isSafeInteger(v)&&v>=a&&v<=b;
const wipe=b=>{try{if(b instanceof ArrayBuffer)new Uint8Array(b).fill(0);else if(b instanceof Uint8Array)b.fill(0);}catch{}};
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),v=>v.toString(16).padStart(2,"0")).join("");
const exactBytes=(a,b)=>a.byteLength===b.byteLength&&a.every((v,i)=>v===b[i]);
const literal=s=>typeof s==="string"&&s.length<=LITERAL&&!/_x[0-9a-f]{4}_/iu.test(s)&&Array.from(s).every(ch=>{const n=ch.codePointAt(0);return n>=32&&!(n>=127&&n<=159)&&!(n>=0xd800&&n<=0xdfff)&&!(n>=0xfdd0&&n<=0xfdef)&&(n&0xffff)<0xfffe;});
function safeValue(s){if(!literal(s))return false;if(/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(s))return true;for(const ch of s){if(/[\s\p{Cf}]/u.test(ch))continue;return !/^[=+\-@−]/.test(ch.normalize("NFKC"));}return true;}
function coordinate(s){const m=typeof s==="string"&&/^([A-Z]{1,2})([1-9][0-9]{0,3})$/.exec(s);if(!m)return null;let col=0;for(const c of m[1])col=col*26+c.charCodeAt(0)-64;const row=Number(m[2]);return int(col,1,40)&&int(row,2,2001)?{row,col}:null;}
const label=s=>literal(s)&&s.length>=1&&s.length<=31&&s.trim()===s&&!/[\\/:*?\[\]]/.test(s)&&!s.startsWith("'")&&!s.endsWith("'");
const operationOK=o=>keys(o,"cell,sheet,value")&&label(o.sheet)&&coordinate(o.cell)&&safeValue(o.value);
const crcTable=Uint32Array.from({length:256},(_,i)=>{let n=i;for(let j=0;j<8;j++)n=n&1?0xedb88320^(n>>>1):n>>>1;return n>>>0;});
function crc32(b){let c=0xffffffff;for(const x of b)c=crcTable[(c^x)&255]^(c>>>8);return (c^0xffffffff)>>>0;}
// Exact bounded member reader from the pinned DeviceXlsx; callable here only
// with its already validated book.zip and one of its enumerated member names.
async function readPart(zip,path){
 const e=zip.entries.get(path);check(e,bad);const packed=zip.bytes.subarray(e.start,e.stop);let body;
 if(e.method===0)body=packed.slice();
 else{
  check(typeof DecompressionStream==="function","This browser cannot decompress XLSX on device.");
  let cursor=0,used=0;const out=new Uint8Array(e.size);
  let reader;
  try{
   const source=new ReadableStream({pull(controller){if(cursor===packed.length){controller.close();return;}const end=Math.min(cursor+1024,packed.length);controller.enqueue(packed.subarray(cursor,end));cursor=end;}});
   reader=source.pipeThrough(new DecompressionStream("deflate-raw")).getReader();
   for(;;){const r=await reader.read();if(r.done)break;check(r.value instanceof Uint8Array&&used+r.value.byteLength<=e.size,"XLSX expansion exceeded declared size.");out.set(r.value,used);used+=r.value.byteLength;}
   check(used===e.size,"XLSX expanded size mismatch.");body=out;
  }catch{if(reader)try{await reader.cancel();}catch{}fail("Malformed or excessive XLSX DEFLATE member.");}
 }
 check(body.byteLength===e.size&&crc32(body)===e.crc,"XLSX ZIP checksum mismatch.");
 return body;
}
function stored(entries,total){
    const out=new Uint8Array(total),d=new DataView(out.buffer);
    const u16=(p,n)=>d.setUint16(p,n,true),u32=(p,n)=>d.setUint32(p,n,true);
    let at=0;
    try{
        for(const e of entries){
            e.offset=at;e.dataOffset=at+30+e.nameBytes.length;
            u32(at,0x04034b50);u16(at+4,20);u16(at+6,0);u16(at+8,0);u16(at+10,0);u16(at+12,33);
            u32(at+14,e.crc);u32(at+18,e.bytes.length);u32(at+22,e.bytes.length);u16(at+26,e.nameBytes.length);u16(at+28,0);
            out.set(e.nameBytes,at+30);out.set(e.bytes,e.dataOffset);at=e.dataOffset+e.bytes.length;
        }
        const central=at;
        for(const e of entries){
            u32(at,0x02014b50);u16(at+4,20);u16(at+6,20);u16(at+8,0);u16(at+10,0);u16(at+12,0);u16(at+14,33);
            u32(at+16,e.crc);u32(at+20,e.bytes.length);u32(at+24,e.bytes.length);u16(at+28,e.nameBytes.length);
            u16(at+30,0);u16(at+32,0);u16(at+34,0);u16(at+36,0);u32(at+38,0);u32(at+42,e.offset);
            out.set(e.nameBytes,at+46);at+=46+e.nameBytes.length;
        }
        need(at+22===total,"Generated XLSX ZIP offsets did not match.");
        u32(at,0x06054b50);u16(at+4,0);u16(at+6,0);u16(at+8,entries.length);u16(at+10,entries.length);
        u32(at+12,at-central);u32(at+16,central);u16(at+20,0);
        return {buffer:out.buffer,central,centralSize:at-central};
    }catch(e){wipe(out);throw e;}
}
// DeviceXlsx.open already checked the full XML package, entities and budgets.
// A second namespace-aware pass rejects formulas anywhere and binds exactly
// one physical direct inline-string leaf to the independent lexical ordinal.
function inspect(raw,op=null){
 const source=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(raw),round=E.encode(source);
 try{need(exactBytes(round,raw),spanBad);}finally{wipe(round);}
 let start=source.charCodeAt(0)===0xfeff?1:0;
 if(source.startsWith("<?xml",start)){const end=source.indexOf("?>",start+5);need(end>=0&&end-start<=160,spanBad);start=end+2;}
 const stack=[],names=[],path=(...v)=>stack.length===v.length&&stack.every((x,i)=>x.uri===S&&x.local===v[i]);
 let target=null,selected=null;
 const p=DeviceSaxParser(true,{xmlns:true,strictEntities:true,maxTagDepth:32,maxBufferLength:4096,unparsedEntities:false,position:false});
 p.onerror=()=>fail(spanBad);p.ondoctype=p.onsgmldeclaration=p.onprocessinginstruction=p.oncdata=p.oncomment=()=>fail(spanBad);
 const attr=(t,n,uri="")=>Object.values(t.attributes).find(a=>a.local===n&&a.uri===uri)?.value??null;
 const only=(t,allowed)=>Object.values(t.attributes).every(a=>allowed.includes(a.uri+"\0"+a.local));
 p.onopentag=t=>{
  need(names.length<MAX_NODE&&stack.length<32,spanBad);const ordinal=names.length;names.push(t.name);stack.push(t);
  need(!["f","formula","formula1","formula2"].includes(t.local),"Formula-bearing workbooks are unsupported. Original unchanged.");
  if(op&&path("worksheet","sheetData","row","c")&&attr(t,"r")===op.cell){
   need(!target&&t.name==="c"&&attr(t,"t")==="inlineStr"&&only(t,["\0r","\0t","\0s"])&&attr(stack[2],"r")===String(coordinate(op.cell).row),spanBad);
   target={cell:true,leaf:null};
  }else if(target?.cell&&path("worksheet","sheetData","row","c","is")){
   need(t.name==="is"&&only(t,[]),spanBad);
  }else if(target?.cell&&path("worksheet","sheetData","row","c","is","t")){
   need(!target.leaf&&t.name==="t"&&only(t,[XML+"\0space"])&&[null,"default","preserve"].includes(attr(t,"space",XML)),spanBad);
   target.leaf={ordinal,text:""};
  }
 };
 p.ontext=v=>{if(target?.cell&&path("worksheet","sheetData","row","c","is","t")){target.leaf.text+=v;need(target.leaf.text.length<=LITERAL,spanBad);}};
 p.onclosetag=name=>{
  need(stack.at(-1)?.name===name,spanBad);
  if(target?.cell&&path("worksheet","sheetData","row","c")){need(target.leaf&&!selected&&literal(target.leaf.text),spanBad);selected=target.leaf;target.cell=false;}
  stack.pop();
 };
 for(let i=start;i<source.length;){let end=Math.min(i+1024,source.length);if(end<source.length&&/[\uD800-\uDBFF]/.test(source[end-1]))end--;p.write(source.slice(i,end));i=end;}p.close();
 need(!stack.length,spanBad);if(!op)return null;
 need(selected,"Choose an existing explicit simple inline-string cell in a data row. Missing, numeric and shared-string cells are not edited.");
 // Independent exact lexical opening/closing sequence (all tags checked
 // against SAX, not a substring/attribute regex locating a cell).
 let ordinal=0,at=start,found=null;const st=[];
 while(at<source.length){
  const a=source.indexOf("<",at);if(a<0)break;let z=a+1,q="";
  for(;z<source.length&&z-a<=4096;z++){const ch=source[z];if(q){if(ch===q)q="";}else if(ch==="'"||ch==='"')q=ch;else if(ch===">")break;}
  need(z<source.length&&z-a<=4096&&!q,spanBad);
  const token=source.slice(a,z+1),m=/^<(\/?)([A-Za-z_][A-Za-z0-9_.:-]{0,127})(?=[\s/>])/.exec(token);need(m,spanBad);
  const name=m[2],single=token.endsWith("/>");
  if(m[1]){
   const e=st.pop();need(e&&e.name===name&&!single,spanBad);
   if(e.ordinal===selected.ordinal){need(!found&&name==="t",spanBad);found={start:e.start,end:z+1};}
  }else{
   need(names[ordinal]===name,spanBad);const e={name,ordinal:ordinal++,start:a};
   if(single){if(e.ordinal===selected.ordinal){need(!found&&name==="t",spanBad);found={start:a,end:z+1};}}
   else{need(st.length<32,spanBad);st.push(e);}
  }
  at=z+1;
 }
 need(!st.length&&ordinal===names.length&&found,spanBad);
 return {...found,source,text:selected.text};
}
async function grid(book,index){
 const selected=await DeviceXlsx.select(book,index,false),bytes=selected.buffer;
 try{
  const csv=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes);need(csv.endsWith("\n")&&bytes.byteLength<=CAP,spanBad);
  let width=0,badRow=false;const rows=[];
  Papa.parse(csv.slice(0,-1),{delimiter:",",newline:"\n",header:false,dynamicTyping:false,download:false,worker:false,fastMode:false,skipEmptyLines:false,
   step(r,p){const row=r.data;if(r.errors.length||!Array.isArray(row)||!int(row.length,1,40)||rows.length>=2001||row.some(v=>typeof v!=="string"||v.length>2000)){badRow=true;p.abort();return;}if(!rows.length)width=row.length;if(row.length!==width||(rows.length+1)*width>40040){badRow=true;p.abort();return;}rows.push(row);}});
  need(!badRow&&rows.length>=2&&selected.sheet.cached===0&&exactBytes(canonical(rows),new Uint8Array(bytes)),spanBad);
  return {rows,sheet:selected.sheet};
 }finally{wipe(bytes);}
}
const canonical=rows=>E.encode(rows.map(r=>r.map(v=>'"'+v.replace(/"/g,'""')+'"').join(",")).join("\n")+"\n");
const sameJSON=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
async function result(buffer,op,action){
 need(operationOK(op));const sourceSize=buffer.byteLength,sourceSha256=await sha(buffer);
 let book=null,made=null,output=null,afterBook=null,afterCopy=null,targetRaw=null,changedRaw=null,expectedGrid=null,originalGrid=null;
 const entries=[];
 try{
  book=await DeviceXlsx.open(buffer);
  const chosen=book.sheets.find(s=>s.state==="visible"&&s.label===op.sheet);need(chosen,"Choose the exact supported visible worksheet.");
  need(!book.zip.entries.has("xl/calcChain.xml"),"Formula calculation chains are unsupported. Original unchanged.");
  const before=await grid(book,chosen.index),{row,col}=coordinate(op.cell);
  need(row<=before.rows.length&&col<=before.rows[0].length,"Choose an existing data cell in the selected worksheet.");
  let loc=null,total=22;
  for(const [name,e] of book.zip.entries){
   const bytes=await readPart(book.zip,name);
   const member={name,nameBytes:E.encode(name),bytes,sourceSize:e.size,sourceSha256:null};entries.push(member);
   member.sourceSha256=await sha(bytes);
   if(/^xl\/worksheets\/sheet[1-9][0-9]{0,2}\.xml$/.test(name)){
    const match=inspect(bytes,name===chosen.path?op:null);
    if(match){need(!loc,spanBad);loc=match;targetRaw=bytes;need(loc.text===before.rows[row-1][col-1],spanBad);}
   }
   total+=76+2*member.nameBytes.length+e.size;
   need(total<=CAP,"The generated uncompressed workbook would exceed 2 MiB. Original unchanged.");
  }
  need(loc&&targetRaw&&loc.text!==op.value,"The selected cell already contains exactly that value. No copy made.");
  const escaped=op.value.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
  changedRaw=E.encode(loc.source.slice(0,loc.start)+'<t xml:space="preserve">'+escaped+'</t>'+loc.source.slice(loc.end));
  total+=changedRaw.byteLength-targetRaw.byteLength;need(total<=CAP&&changedRaw.byteLength<=CAP,"Edited workbook exceeds 2 MiB.");
  const edited=entries.find(e=>e.name===chosen.path);edited.bytes=changedRaw;
  originalGrid=canonical(before.rows);const old=before.rows[row-1][col-1];before.rows[row-1][col-1]=op.value;expectedGrid=canonical(before.rows);need(expectedGrid.byteLength<=CAP,spanBad);
  for(const e of entries){e.sha256=await sha(e.bytes);e.crc=crc32(e.bytes);}
  made=stored(entries,total);output=made.buffer;
  // Proof predicts every byte from the original; the separate edit action
  // must additionally validate/reparse the complete generated package.
  if(action==="edit"){
   afterCopy=output.slice(0);afterBook=await DeviceXlsx.open(afterCopy);
   need(sameJSON(afterBook.sheets,book.sheets)&&afterBook.zip.entries.size===entries.length,spanBad);
   for(const e of entries){const checkBytes=await readPart(afterBook.zip,e.name);try{need(exactBytes(checkBytes,e.bytes),"Generated XLSX changed an unintended package member.");}finally{wipe(checkBytes);}}
   const after=await grid(afterBook,chosen.index),actual=canonical(after.rows);
   try{need(sameJSON(after.sheet,before.sheet)&&exactBytes(expectedGrid,actual),"Generated XLSX changed unintended stored sheet values.");}finally{wipe(actual);}
   const raw=await readPart(afterBook.zip,chosen.path);try{need(inspect(raw,op).text===op.value,spanBad);}finally{wipe(raw);}
  }
  const members=entries.map(e=>({name:e.name,sourceSize:e.sourceSize,sourceSha256:e.sourceSha256,size:e.bytes.length,sha256:e.sha256,crc32:e.crc.toString(16).padStart(8,"0")}));
  const data={kind:"xlsx-cell-"+action,verified:true,sourceSize,sourceSha256,operation:op,sheet:before.sheet,part:chosen.path,before:old,after:op.value,
   originalGridSha256:await sha(originalGrid),editedGridSha256:await sha(expectedGrid),members,outputSize:output.byteLength,outputSha256:await sha(output)};
  need(E.encode(JSON.stringify(data)).byteLength<=REVIEW,"Workbook review exceeds 1 MiB.");
  if(action==="edit"){data.output=output;output=null;}return data;
 }finally{DeviceXlsx.clear(book);DeviceXlsx.clear(afterBook);wipe(afterCopy);wipe(output);wipe(targetRaw);wipe(changedRaw);wipe(originalGrid);wipe(expectedGrid);for(const e of entries)wipe(e.bytes);}
}
let busy=false;
self.onmessage=async e=>{
 const m=e.data,id=m?.id;if(!int(id,1,Number.MAX_SAFE_INTEGER)){wipe(m?.buffer);return;}
 if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,message:"A workbook edit is already running."});return;}
 busy=true;let data=null;
 try{
  need(keys(m,"action,buffer,id,operation")&&["proof","edit"].includes(m.action)&&m.buffer instanceof ArrayBuffer&&int(m.buffer.byteLength,22,CAP)&&operationOK(m.operation));
  data=await result(m.buffer,m.operation,m.action);
  if(m.action==="edit")self.postMessage({id,ok:true,...data},[data.output]);else self.postMessage({id,ok:true,...data});
  data=null;
 }catch(e){wipe(data?.output);self.postMessage({id,ok:false,message:String(e?.message||bad).slice(0,200)});}
 finally{wipe(m?.buffer);busy=false;}
};
})();
