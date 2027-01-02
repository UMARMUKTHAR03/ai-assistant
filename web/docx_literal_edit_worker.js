/* Closed format-preserving literal edit of one existing DOCX w:t leaf.
   The unchanged pinned reader validates the full original and generated
   packages. Only the verified raw match is spliced; no XML editor API. */
(()=>{
"use strict";
const MAX_SOURCE=2097152,MAX_OUTPUT=2097152,PARAS=200,TABLES=20,CELLS=200,LINE=4096,TEXT=100000,LITERAL=1024,REVIEW=1048576;
const E=new TextEncoder(),badEdit="Unsupported private Word literal edit.";
const badSpan="Could not verify the exact stored Word text address and XML span.";
const oneLeaf="The requested text must occur exactly once in one existing text leaf, without crossing Word runs, tabs or paragraphs.";
let busy=false;
const reject=message=>{throw Error(message);},need=(v,message=badEdit)=>{if(!v)reject(message);};
const wipe=b=>{try{if(b instanceof ArrayBuffer)new Uint8Array(b).fill(0);else if(b instanceof Uint8Array)b.fill(0);}catch{}};
const hash=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),v=>v.toString(16).padStart(2,"0")).join("");
const hashText=async text=>{const bytes=E.encode(text);try{return await hash(bytes);}finally{wipe(bytes);}};
const hex32=v=>v.toString(16).padStart(8,"0");
const exactBytes=(a,b)=>a.byteLength===b.byteLength&&a.every((v,i)=>v===b[i]);
const keys=(o,expected)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).sort().join(",")===expected;
const indexOK=(n,max)=>Number.isSafeInteger(n)&&n>=1&&n<=max;
const literalOK=v=>typeof v==="string"&&v.length<=LITERAL&&Array.from(v).every(ch=>{
 const n=ch.codePointAt(0);return n>=32&&!(n>=127&&n<=159)&&!(n>=0xd800&&n<=0xdfff)&&!(n>=0xfdd0&&n<=0xfdef)&&(n&0xffff)<0xfffe;
});
function operationOK(op){
 if(!op||op.kind!=="literal-replace"||!literalOK(op.find)||!op.find.trim()||!literalOK(op.replacement)||op.find===op.replacement)return false;
 if(op.where==="paragraph")return keys(op,"find,index,kind,replacement,where")&&indexOK(op.index,PARAS);
 return op.where==="cell"&&keys(op,"column,find,kind,replacement,row,table,where")&&indexOK(op.table,TABLES)&&indexOK(op.row,100)&&indexOK(op.column,20);
}
const pAddr=p=>"p"+p,cellAddr=(t,r,c,p)=>"t"+t+".r"+r+".c"+c+".p"+p;
function flatten(data){
 const rows=[];let n=0,t=0,cells=0,total=0;
 const add=(address,text)=>{need(typeof text==="string"&&text.length<=LINE&&rows.length<PARAS,badSpan);total+=text.length;need(total<=TEXT,badSpan);rows.push({address,text});};
 for(const b of data.blocks){
  if(b.kind==="paragraph")add(pAddr(++n),b.text);
  else{
   need(b.kind==="table"&&++t<=TABLES,badSpan);
   b.rows.forEach((r,ri)=>{r.forEach((cell,ci)=>{need(++cells<=CELLS,badSpan);cell.forEach((text,pi)=>add(cellAddr(t,ri+1,ci+1,pi+1),text));});});
  }
 }
 need(rows.length===data.counts.paragraphs&&t===data.counts.tables&&cells===data.counts.cells&&rows.length>0,badSpan);
 return rows;
}
// The SAX reader supplies exact decoded text and expanded namespace
// locations. The independent lexical walker supplies raw UTF8 positions.
const paths=[["document","body","p"],["document","body","tbl","tr","tc","p"]];
const paraPath=st=>paths.some(p=>pathIs(st,...p));
const runPath=st=>paths.some(p=>pathIs(st,...p,"r"));
const textPath=st=>paths.some(p=>pathIs(st,...p,"r","t"));
function semantic(raw,rows){
 let top=0,t=0,r=0,c=0,pi=0,p=null,leaf=null;
 const actual=[];
 function add(text){need(p!==null,badSpan);p.text+=text;need(p.text.length<=LINE,badSpan);}
 xml(raw.slice(),"word/document.xml",{nodes:0},{
  open(tag,st){
   // The existing reader validates the expanded graph. Require the
   // canonical w-prefixed spelling for this byte-addressed subset.
   need(tag.uri===S&&tag.name==="w:"+tag.local,badSpan);
   if(pathIs(st,"document","body","tbl")){t++;r=0;return;}
   if(pathIs(st,"document","body","tbl","tr")){r++;c=0;return;}
   if(pathIs(st,"document","body","tbl","tr","tc")){c++;pi=0;return;}
   if(paraPath(st)){
    need(!p&&!leaf,badSpan);
    p={address:st.length===3?pAddr(++top):cellAddr(t,r,c,++pi),text:"",leaves:[]};return;
   }
   if(textPath(st)){
    need(p&&!leaf,badSpan);leaf={start:p.text.length,text:"",space:attr(tag,"space",XML)};return;
   }
   if(runPath(st.slice(0,-1))&&["tab","cr","br"].includes(tag.local))add(tag.local==="tab"?"\t":"\n");
  },
  text(value,st){if(textPath(st)){need(leaf,badSpan);leaf.text+=value;add(value);}},
  close(tag,st){
   if(textPath(st)){need(p&&leaf,badSpan);leaf.end=p.text.length;p.leaves.push(leaf);leaf=null;}
   if(paraPath(st)){need(p&&!leaf,badSpan);actual.push(p);p=null;}
  }
 });
 need(!p&&!leaf&&actual.length===rows.length&&actual.every((v,i)=>v.address===rows[i].address&&v.text===rows[i].text),badSpan);
 return actual;
}
const w=p=>p.map(x=>"w:"+x);
const pathEq=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
const paraLex=st=>paths.some(p=>pathEq(st,w(p)));
const textLex=st=>paths.some(p=>pathEq(st,w([...p,"r","t"])));
function lexical(raw,semanticRows){
 need(raw.byteLength<=MAX_SOURCE,badSpan);
 let source;try{source=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(raw);}catch{reject(badSpan);}
 const roundtrip=E.encode(source);try{need(exactBytes(roundtrip,raw),badSpan);}finally{wipe(roundtrip);}
 let i=source.charCodeAt(0)===0xfeff?1:0,tags=0,top=0,t=0,r=0,c=0,pi=0,p=null,leaf=null;
 if(source.startsWith("<?xml",i)){const end=source.indexOf("?>",i+5);need(end>=0&&end-i<=160,badSpan);i=end+2;}
 const st=[],rows=[];
 function finishLeaf(end){need(p&&leaf&&end>=leaf.start,badSpan);p.leaves.push({...leaf,end});leaf=null;}
 function finishP(end){need(p&&!leaf&&end>p.start&&rows.length<PARAS,badSpan);rows.push({...p,end,raw:source.slice(p.start,end)});p=null;}
 function open(name,a,z,single){
  const path=[...st,name];
  if(pathEq(path,w(["document","body","tbl"]))){t++;r=0;}
  if(pathEq(path,w(["document","body","tbl","tr"]))){r++;c=0;}
  if(pathEq(path,w(["document","body","tbl","tr","tc"]))){c++;pi=0;}
  if(paraLex(path)){need(!p&&!leaf,badSpan);p={address:path.length===3?pAddr(++top):cellAddr(t,r,c,++pi),start:a,leaves:[]};if(single)finishP(z+1);}
  if(textLex(path)){need(p&&!leaf,badSpan);leaf={start:z+1};if(single)finishLeaf(z+1);}
 }
 while(i<source.length){
  const a=source.indexOf("<",i);if(a<0)break;
  let z=a+1,q="";
  for(;z<source.length&&z-a<=4096;z++){const ch=source[z];if(q){if(ch===q)q="";}else if(ch==="'"||ch==='"')q=ch;else if(ch===">")break;}
  need(z<source.length&&z-a<=4096&&!q&&++tags<=2*MAX_NODE,badSpan);
  const token=source.slice(a,z+1),m=/^<(\/?)([A-Za-z_][A-Za-z0-9_.:-]{0,127})(?=[\s/>])/.exec(token);
  need(m,badSpan);const name=m[2],single=token.endsWith("/>");
  if(m[1]){
   need(!single&&st.at(-1)===name,badSpan);
   if(textLex(st))finishLeaf(a);
   if(paraLex(st))finishP(z+1);
   st.pop();
  }else{open(name,a,z,single);if(!single){need(st.length<32,badSpan);st.push(name);}}
  i=z+1;
 }
 need(!st.length&&!p&&!leaf&&rows.length===semanticRows.length&&rows.every((v,i)=>v.address===semanticRows[i].address&&v.leaves.length===semanticRows[i].leaves.length),badSpan);
 return {source,rows};
}
// No arbitrary entity expansion. Old pinned XML preflight already checked
// every entity. Map each codepoint boundary to its original lexical offset;
// preserve encodings of all unselected text, including numeric references.
function decodeLeaf(raw){
 let text="",i=0;const offsets=new Map([[0,0]]);
 while(i<raw.length){
  const a=i;let ch;
  if(raw[i]==="&"){
   const end=raw.indexOf(";",i+1);need(end>i&&end-i<=12,badSpan);
   const ref=raw.slice(i+1,end),named={amp:"&",lt:"<",gt:">",apos:"'",quot:'"'};
   if(Object.hasOwn(named,ref))ch=named[ref];
   else{
    need(/^#(?:[0-9]{1,7}|x[0-9a-fA-F]{1,6})$/.test(ref),badSpan);
    const n=ref[1]==="x"?parseInt(ref.slice(2),16):Number(ref.slice(1));
    need(n>=0&&n<=0x10ffff&&!(n>=0xd800&&n<=0xdfff),badSpan);ch=String.fromCodePoint(n);
   }
   i=end+1;
  }else{
   // Match the old XML newline normalization. The bytes remain
   // unchanged unless the sought literal itself selects this codepoint.
   const n=raw.codePointAt(i);need(n!==60,badSpan);
   if(n===13){i+=raw[i+1]==="\n"?2:1;ch="\n";}else{ch=String.fromCodePoint(n);i+=ch.length;}
  }
  need(i>a,badSpan);text+=ch;need(text.length<=LINE,badSpan);offsets.set(text.length,i);
 }
 return {text,offsets};
}
function selected(address,op){return op.where==="paragraph"?address===pAddr(op.index):address.startsWith("t"+op.table+".r"+op.row+".c"+op.column+".p");}
function plan(raw,original,op){
 const rows=flatten(original),sem=semantic(raw,rows),loc=lexical(raw,sem),matches=[];
 for(let i=0;i<rows.length;i++){
  if(!selected(rows[i].address,op))continue;
  const text=rows[i].text;let from=0;
  while(from<=text.length){const at=text.indexOf(op.find,from);if(at<0)break;matches.push({i,at});need(matches.length===1,oneLeaf);from=at+1;}
 }
 need(matches.length===1,oneLeaf);
 const {i,at}=matches[0],p=sem[i],end=at+op.find.length;
 const leaves=p.leaves.map((v,j)=>({v,j})).filter(({v})=>v.start<=at&&v.end>=end);
 need(leaves.length===1,oneLeaf);
 const {v,j}=leaves[0],where=loc.rows[i].leaves[j],oldRaw=loc.source.slice(where.start,where.end),decoded=decodeLeaf(oldRaw);
 need(decoded.text===v.text&&v.text.slice(at-v.start,end-v.start)===op.find&&decoded.offsets.has(at-v.start)&&decoded.offsets.has(end-v.start),badSpan);
 const afterLeaf=v.text.slice(0,at-v.start)+op.replacement+v.text.slice(end-v.start);
 const hasEdge=/^[\t\n\r ]|[\t\n\r ]$/;
 need(v.space==="preserve"||!hasEdge.test(v.text)&&!hasEdge.test(afterLeaf),"This text leaf needs explicit Word whitespace preservation. No copy made.");
 const escape=s=>s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
 const a=where.start+decoded.offsets.get(at-v.start),b=where.start+decoded.offsets.get(end-v.start);
 need(a<b&&a>=loc.rows[i].start&&b<=loc.rows[i].end,badSpan);
 const changed=loc.source.slice(0,a)+escape(op.replacement)+loc.source.slice(b);
 const before=rows.map((row,k)=>({...row,raw:loc.rows[k].raw}));
 const after=before.map(x=>({...x}));
 after[i]={...after[i],text:p.text.slice(0,at)+op.replacement+p.text.slice(end),
  raw:loc.source.slice(loc.rows[i].start,a)+escape(op.replacement)+loc.source.slice(b,loc.rows[i].end)};
 need(after.every(x=>x.text.length<=LINE)&&after.reduce((n,x)=>n+x.text.length,0)<=TEXT&&after.some(x=>x.text.trim()),"Keep readable supported Word text within its limits.");
 const xmlBytes=E.encode(changed);if(xmlBytes.byteLength>MAX_SOURCE){wipe(xmlBytes);reject("Edited Word XML exceeds 2 MiB.");}
 return {before,after,xmlBytes};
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
        need(at+22===total,"Generated DOCX ZIP offsets did not match.");
        u32(at,0x06054b50);u16(at+4,0);u16(at+6,0);u16(at+8,entries.length);u16(at+10,entries.length);
        u32(at+12,at-central);u32(at+16,central);u16(at+20,0);
        return {buffer:out.buffer,central,centralSize:at-central};
    }catch(e){wipe(out);throw e;}
}
async function rowsOf(rows,after=false){
 const out=[];
 for(let i=0;i<rows.length;i++){
  const b=rows[i],r={record:i+1,address:b.address,text:b.text,xmlSha256:await hashText(b.raw)};
  if(after)r.sourceRecord=i+1;out.push(r);
 }
 return out;
}
function sizeFor(zip,xmlBytes){
 const total=22+Array.from(zip.entries).reduce((n,[name,e])=>n+30+46+2*E.encode(name).length+(name==="word/document.xml"?xmlBytes.length:e.size),0);
 need(Number.isSafeInteger(total)&&total<=MAX_OUTPUT,"The generated uncompressed DOCX would exceed 2 MiB. Original unchanged.");return total;
}
async function edit(buffer,op){
 need(operationOK(op),badEdit);
 const sourceSize=buffer.byteLength,sourceSha256=await hash(buffer);
 let originalCopy=null,xmlRaw=null,xmlBytes=null,output=null,outputCopy=null,newRaw=null;
 const entries=[];
 try{
  originalCopy=buffer.slice(0);const original=await extract(originalCopy);
  const zip=archive(buffer);xmlRaw=await readPart(zip,"word/document.xml");const rawDocSha=await hash(xmlRaw);
  const planned=plan(xmlRaw,original,op);xmlBytes=planned.xmlBytes;
  const total=sizeFor(zip,xmlBytes);
  for(const [name,e] of zip.entries){
   const bytes=name==="word/document.xml"?xmlBytes:await readPart(zip,name);
   const next={name,nameBytes:E.encode(name),bytes,crc:crc32(bytes),sourceSize:e.size,sourceSha256:null,sha256:null};
   entries.push(next);next.sha256=await hash(bytes);next.sourceSha256=name==="word/document.xml"?rawDocSha:next.sha256;
  }
  const made=stored(entries,total);output=made.buffer;
  const generated=archive(output);need(generated.entries.size===entries.length,badEdit);
  const names=Array.from(generated.entries.keys());
  for(let i=0;i<entries.length;i++){
   const e=entries[i];need(names[i]===e.name,badEdit);
   const member=await readPart(generated,e.name);
   try{need(exactBytes(member,e.bytes),"Generated DOCX did not preserve an exact package member.");}finally{wipe(member);}
  }
  outputCopy=output.slice(0);const verified=await extract(outputCopy),verifiedRows=flatten(verified);
  need(verifiedRows.length===planned.after.length&&verifiedRows.every((b,i)=>b.address===planned.after[i].address&&b.text===planned.after[i].text),"Generated DOCX changed unintended stored text or structure.");
  newRaw=await readPart(generated,"word/document.xml");
  const verifiedSpans=lexical(newRaw,semantic(newRaw,verifiedRows)).rows;
  need(verifiedSpans.every((v,i)=>v.address===planned.after[i].address&&v.raw===planned.after[i].raw),"Generated DOCX changed unintended paragraph XML.");
  const before=await rowsOf(planned.before),after=await rowsOf(planned.after,true);
  const members=entries.map(e=>({name:e.name,size:e.bytes.length,sha256:e.sha256,crc32:hex32(e.crc),sourceSize:e.sourceSize,sourceSha256:e.sourceSha256,offset:e.offset,dataOffset:e.dataOffset}));
  const data={kind:"literal-word-edit",verified:true,sourceSize,sourceSha256,operation:op,before,after,members,outputSize:output.byteLength,outputSha256:await hash(output),centralOffset:made.central,centralSize:made.centralSize};
  need(E.encode(JSON.stringify(data)).byteLength<=REVIEW,"The complete Word review is too large. No copy made.");
  data.output=output;output=null;return data;
 }finally{wipe(originalCopy);wipe(xmlRaw);wipe(xmlBytes);wipe(output);wipe(outputCopy);wipe(newRaw);for(const e of entries)wipe(e.bytes);}
}
async function sourceProof(buffer,op){
 need(operationOK(op),badEdit);const sourceSize=buffer.byteLength,sourceSha256=await hash(buffer);
 let originalCopy=null,xmlRaw=null,xmlBytes=null;
 try{
  originalCopy=buffer.slice(0);const original=await extract(originalCopy);
  const zip=archive(buffer);xmlRaw=await readPart(zip,"word/document.xml");
  const planned=plan(xmlRaw,original,op);xmlBytes=planned.xmlBytes;sizeFor(zip,xmlBytes);
  const before=await rowsOf(planned.before),members=[];
  for(const [name,e] of zip.entries){
   const member=name==="word/document.xml"?xmlRaw:await readPart(zip,name);
   try{members.push({name,size:e.size,sha256:await hash(member)});}finally{if(member!==xmlRaw)wipe(member);}
  }
  const data={kind:"literal-word-source-proof",verified:true,sourceSize,sourceSha256,operation:op,before,members,
   editedDocumentSize:xmlBytes.length,editedDocumentSha256:await hash(xmlBytes)};
  need(E.encode(JSON.stringify(data)).byteLength<=REVIEW,"The original Word proof is too large. No copy made.");return data;
 }finally{wipe(originalCopy);wipe(xmlRaw);wipe(xmlBytes);}
}
self.onmessage=async event=>{
 const m=event.data,id=m?.id;
 if(!Number.isSafeInteger(id)||id<1){wipe(m?.buffer);return;}
 if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,message:"A Word edit is already running."});return;}
 busy=true;let data=null;
 try{
  need(keys(m,"action,buffer,id,operation")&&["edit","source-proof"].includes(m.action)&&m.buffer instanceof ArrayBuffer&&m.buffer.byteLength>=22&&m.buffer.byteLength<=MAX_SOURCE&&operationOK(m.operation),"Choose one bounded private Word literal edit.");
  if(m.action==="source-proof"){data=await sourceProof(m.buffer,m.operation);self.postMessage({id,ok:true,...data});}
  else{data=await edit(m.buffer,m.operation);self.postMessage({id,ok:true,...data},[data.output]);}
  data=null;
 }catch(e){wipe(data?.output);self.postMessage({id,ok:false,message:String(e?.message||badEdit).slice(0,200)});}
 finally{wipe(m?.buffer);busy=false;}
};
})();
