/* Closed direct bold/italic formatting of one stored main-body Word
   paragraph. Full old pinned reader checks source and generated package.
   Only exact verified direct run-property spans may change. */
(()=>{
"use strict";
const MAX_SOURCE=2097152,MAX_OUTPUT=2097152,PARAS=200,TABLES=20,CELLS=200,LINE=4096,TEXT=100000,RUNS=100,REVIEW=1048576;
const E=new TextEncoder(),badEdit="Unsupported private Word direct format.";
const badSpan="Could not verify the exact stored Word run address and property span.";
let busy=false;
const reject=message=>{throw Error(message);},need=(v,message=badEdit)=>{if(!v)reject(message);};
const wipe=b=>{try{if(b instanceof ArrayBuffer)new Uint8Array(b).fill(0);else if(b instanceof Uint8Array)b.fill(0);}catch{}};
const hash=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),v=>v.toString(16).padStart(2,"0")).join("");
const hashText=async text=>{const bytes=E.encode(text);try{return await hash(bytes);}finally{wipe(bytes);}};
const hex32=v=>v.toString(16).padStart(8,"0");
const exactBytes=(a,b)=>a.byteLength===b.byteLength&&a.every((v,i)=>v===b[i]);
const keys=(o,expected)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).sort().join(",")===expected;
const indexOK=(n,max)=>Number.isSafeInteger(n)&&n>=1&&n<=max;
function operationOK(op){
 return keys(op,"enabled,index,kind,property")&&op.kind==="direct-format"&&indexOK(op.index,PARAS)&&["bold","italic"].includes(op.property)&&typeof op.enabled==="boolean";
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
// Canonical direct run-property sequence used by the supported subset
// and independently checked with python-docx. Do not guess around an
// unknown, repeated or out-of-order child. Old reader's passive graph
// and hidden/revision prohibitions also remain authoritative.
const ORDER=("rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs em lang eastAsianLayout").split(" ");
const FLAG=["b","bCs","i","iCs"];
const paths=[["document","body","p"],["document","body","tbl","tr","tc","p"]];
const paraPath=st=>paths.some(p=>pathIs(st,...p));
const runPath=st=>paths.some(p=>pathIs(st,...p,"r"));
const rprPath=st=>paths.some(p=>pathIs(st,...p,"r","rPr"));
const textPath=st=>paths.some(p=>pathIs(st,...p,"r","t"));
function flagState(tag){
 need([...tag.attrs.keys()].every(k=>k===S+"\0val"),"Unsupported direct Word Boolean property.");
 const val=attr(tag,"val",S);
 need(val===null||["true","1","on","false","0","off"].includes(val),"Invalid direct Word Boolean property.");
 return val===null||["true","1","on"].includes(val);
}
function semantic(raw,rows,index){
 let top=0,t=0,r=0,c=0,pi=0,p=null,run=null;
 const actual=[],selected=pAddr(index);
 function add(text){
  need(p!==null,badSpan);p.text+=text;need(p.text.length<=LINE,badSpan);
  if(run)run.text+=text;
 }
 xml(raw.slice(),"word/document.xml",{nodes:0},{
  open(tag,st){
   need(tag.uri===S&&tag.name==="w:"+tag.local,badSpan);
   if(pathIs(st,"document","body","tbl")){t++;r=0;return;}
   if(pathIs(st,"document","body","tbl","tr")){r++;c=0;return;}
   if(pathIs(st,"document","body","tbl","tr","tc")){c++;pi=0;return;}
   if(paraPath(st)){
    need(!p&&!run,badSpan);
    p={address:st.length===3?pAddr(++top):cellAddr(t,r,c,++pi),text:"",runs:[]};return;
   }
   if(runPath(st)&&p?.address===selected){
    need(!run&&p.runs.length<RUNS,"The selected Word paragraph has too many direct runs.");
    run={index:p.runs.length+1,text:"",properties:null};return;
   }
   if(run&&rprPath(st)){
    need(run.properties===null&&tag.attrs.size===0,"Unsupported direct Word run properties.");run.properties=[];return;
   }
   if(run&&rprPath(st.slice(0,-1))){
    need(run.properties!==null,badSpan);
    const pos=ORDER.indexOf(tag.local),prev=run.properties.at(-1);
    need(pos>=0&&(!prev||ORDER.indexOf(prev.name)<pos),"Unsupported duplicate or out-of-order direct Word run property.");
    run.properties.push({name:tag.local,state:FLAG.includes(tag.local)?flagState(tag):null});
    return;
   }
   if(run&&FLAG.includes(st.at(-2)?.local)&&rprPath(st.slice(0,-2)))reject("Unsupported nested direct Word Boolean property.");
   if(runPath(st.slice(0,-1))&&["tab","cr","br"].includes(tag.local))add(tag.local==="tab"?"\t":"\n");
  },
  text(value,st){if(textPath(st))add(value);},
  close(tag,st){
   if(runPath(st)&&p?.address===selected){need(run,badSpan);p.runs.push(run);run=null;}
   if(paraPath(st)){need(p&&!run,badSpan);actual.push(p);p=null;}
  }
 });
 need(!p&&!run&&actual.length===rows.length&&actual.every((v,i)=>v.address===rows[i].address&&v.text===rows[i].text),badSpan);
 return actual;
}
const w=p=>p.map(x=>"w:"+x);
const pathEq=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
const paraLex=st=>paths.some(p=>pathEq(st,w(p)));
const runLex=st=>paths.some(p=>pathEq(st,w([...p,"r"])));
const rprLex=st=>paths.some(p=>pathEq(st,w([...p,"r","rPr"])));
function lexical(raw,semanticRows,index){
 need(raw.byteLength<=MAX_SOURCE,badSpan);
 let source;try{source=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(raw);}catch{reject(badSpan);}
 const roundtrip=E.encode(source);try{need(exactBytes(roundtrip,raw),badSpan);}finally{wipe(roundtrip);}
 let i=source.charCodeAt(0)===0xfeff?1:0,tags=0,top=0,t=0,r=0,c=0,pi=0,p=null,run=null,child=null;
 const selected=pAddr(index);
 if(source.startsWith("<?xml",i)){const end=source.indexOf("?>",i+5);need(end>=0&&end-i<=160,badSpan);i=end+2;}
 const st=[],rows=[];
 function finishChild(end){need(run?.props&&child&&end>child.start,badSpan);run.props.children.push({...child,end});child=null;}
 function finishRun(end){need(p&&run&&!child&&end>run.start,badSpan);p.runs.push({...run,end});run=null;}
 function finishP(end){need(p&&!run&&!child&&end>p.start&&rows.length<PARAS,badSpan);rows.push({...p,end,raw:source.slice(p.start,end)});p=null;}
 function open(name,a,z,single){
  const path=[...st,name];
  if(pathEq(path,w(["document","body","tbl"]))){t++;r=0;}
  if(pathEq(path,w(["document","body","tbl","tr"]))){r++;c=0;}
  if(pathEq(path,w(["document","body","tbl","tr","tc"]))){c++;pi=0;}
  if(paraLex(path)){need(!p&&!run&&!child,badSpan);p={address:path.length===3?pAddr(++top):cellAddr(t,r,c,++pi),start:a,runs:[]};if(single)finishP(z+1);}
  if(runLex(path)&&p?.address===selected){need(!run,badSpan);run={start:a,openEnd:z+1,props:null};if(single)finishRun(z+1);}
  if(run&&rprLex(path)){need(!run.props,badSpan);run.props={start:a,openEnd:z+1,single,children:[]};if(single){run.props.end=z+1;run.props.closeStart=z;}}
  if(run&&rprLex(st)){need(run.props&&!child,badSpan);child={name:name.slice(2),start:a};if(single)finishChild(z+1);}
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
   if(run&&rprLex(st.slice(0,-1)))finishChild(z+1);
   if(run&&rprLex(st)){need(run.props&&!child&&!run.props.single,badSpan);run.props.closeStart=a;run.props.end=z+1;}
   if(runLex(st)&&p?.address===selected)finishRun(z+1);
   if(paraLex(st))finishP(z+1);
   st.pop();
  }else{open(name,a,z,single);if(!single){need(st.length<32,badSpan);st.push(name);}}
  i=z+1;
 }
 need(!st.length&&!p&&!run&&!child&&rows.length===semanticRows.length&&rows.every((v,i)=>v.address===semanticRows[i].address&&v.runs.length===semanticRows[i].runs.length&&
   v.runs.every((x,j)=>{const y=semanticRows[i].runs[j];return Boolean(x.props)===Boolean(y.properties)&&(!x.props||x.props.children.length===y.properties.length&&
    x.props.children.every((h,k)=>h.name===y.properties[k].name));})),badSpan);
 return {source,rows};
}
function directRuns(row){
 return row.runs.filter(x=>x.text.length>0).map(x=>{
  const result={index:x.index,text:x.text};
  for(const k of FLAG)result[k]=x.properties?.find(p=>p.name===k)?.state??null;
  return result;
 });
}
const targetFlags=op=>op.property==="bold"?["b","bCs"]:["i","iCs"];
const fixed=(name,value)=>"<w:"+name+' w:val="'+(value?"1":"0")+'"/>';
function splice(source,edits,start,end){
 const parts=[],ordered=[...edits].sort((a,b)=>a.start-b.start||a.end-b.end||a.order-b.order);
 let pos=start;
 for(const e of ordered){
  need(e.start>=pos&&e.end>=e.start&&e.end<=end,badSpan);
  parts.push(source.slice(pos,e.start),e.text);pos=e.end;
 }
 parts.push(source.slice(pos,end));return parts.join("");
}
function plan(raw,original,op){
 const rows=flatten(original),sem=semantic(raw,rows,op.index),loc=lexical(raw,sem,op.index);
 const i=rows.findIndex(x=>x.address===pAddr(op.index));
 need(i>=0&&sem[i].text.trim(),"Choose an existing nonempty main-body paragraph, not a printed page or table cell.");
 const target=sem[i],span=loc.rows[i],beforeRuns=directRuns(target),flags=targetFlags(op);
 need(beforeRuns.length>0&&beforeRuns.length<=RUNS&&beforeRuns.map(x=>x.text).join("")===target.text,badSpan);
 const afterRuns=beforeRuns.map(x=>({...x,[flags[0]]:op.enabled,[flags[1]]:op.enabled})),edits=[];
 const push=(start,end,text)=>{need(start>=span.start&&end>=start&&end<=span.end,badSpan);edits.push({start,end,text,order:edits.length});};
 for(let j=0;j<target.runs.length;j++){
  const rr=target.runs[j],ll=span.runs[j];if(!rr.text.length)continue;
  const all=flags.map(k=>fixed(k,op.enabled)).join("");
  if(!rr.properties){push(ll.openEnd,ll.openEnd,"<w:rPr>"+all+"</w:rPr>");continue;}
  if(ll.props.single){need(rr.properties.length===0,badSpan);push(ll.props.start,ll.props.end,"<w:rPr>"+all+"</w:rPr>");continue;}
  for(const k of flags){
   const at=rr.properties.findIndex(p=>p.name===k);
   if(at>=0){if(rr.properties[at].state!==op.enabled){const child=ll.props.children[at];push(child.start,child.end,fixed(k,op.enabled));}}
   else{
    const later=rr.properties.findIndex(p=>ORDER.indexOf(p.name)>ORDER.indexOf(k));
    const where=later<0?ll.props.closeStart:ll.props.children[later].start;
    push(where,where,fixed(k,op.enabled));
   }
  }
 }
 need(edits.length>0,"All addressed nonempty runs already have these explicit direct Word properties.");
 const changed=splice(loc.source,edits,0,loc.source.length);
 const before=rows.map((row,k)=>({...row,raw:loc.rows[k].raw})),after=before.map(x=>({...x}));
 after[i].raw=splice(loc.source,edits,span.start,span.end);
 const xmlBytes=E.encode(changed);if(xmlBytes.byteLength>MAX_SOURCE){wipe(xmlBytes);reject("Edited Word XML exceeds 2 MiB.");}
 return {before,after,beforeRuns,afterRuns,xmlBytes};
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
  const verifiedSemantic=semantic(newRaw,verifiedRows,op.index),verifiedSpans=lexical(newRaw,verifiedSemantic,op.index).rows;
  const formatted=directRuns(verifiedSemantic.find(x=>x.address===pAddr(op.index)));
  need(JSON.stringify(formatted)===JSON.stringify(planned.afterRuns),"Generated DOCX changed unintended direct run properties.");
  need(verifiedSpans.every((v,i)=>v.address===planned.after[i].address&&v.raw===planned.after[i].raw),"Generated DOCX changed unintended paragraph XML.");
  const before=await rowsOf(planned.before),after=await rowsOf(planned.after,true);
  const members=entries.map(e=>({name:e.name,size:e.bytes.length,sha256:e.sha256,crc32:hex32(e.crc),sourceSize:e.sourceSize,sourceSha256:e.sourceSha256,offset:e.offset,dataOffset:e.dataOffset}));
  const data={kind:"direct-word-format",verified:true,sourceSize,sourceSha256,operation:op,before,after,beforeRuns:planned.beforeRuns,afterRuns:planned.afterRuns,members,outputSize:output.byteLength,outputSha256:await hash(output),centralOffset:made.central,centralSize:made.centralSize};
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
  const data={kind:"direct-word-format-proof",verified:true,sourceSize,sourceSha256,operation:op,before,beforeRuns:planned.beforeRuns,members,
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
  need(keys(m,"action,buffer,id,operation")&&["edit","source-proof"].includes(m.action)&&m.buffer instanceof ArrayBuffer&&m.buffer.byteLength>=22&&m.buffer.byteLength<=MAX_SOURCE&&operationOK(m.operation),"Choose one bounded private Word direct format.");
  if(m.action==="source-proof"){data=await sourceProof(m.buffer,m.operation);self.postMessage({id,ok:true,...data});}
  else{data=await edit(m.buffer,m.operation);self.postMessage({id,ok:true,...data},[data.output]);}
  data=null;
 }catch(e){wipe(data?.output);self.postMessage({id,ok:false,message:String(e?.message||badEdit).slice(0,200)});}
 finally{wipe(m?.buffer);busy=false;}
};
})();
