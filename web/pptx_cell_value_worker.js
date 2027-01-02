/* Closed exact private PPTX simple table cell fill/clear copy.
   Reuse the immutable validated PPTX reader and one existing simple table cell text paragraph.
   No layout rendering, Office engine, user XML input, network or model. */
(()=>{
"use strict";
const E=new TextEncoder(),REVIEW=1048576,LITERAL=1024,PARA=4096;
const badEdit="Unsupported private PowerPoint table cell edit.",spanBad="Could not verify the exact addressed PowerPoint table cell text.";
const need=(v,m=badEdit)=>{if(!v)throw Error(m);};
const keyset=(o,k)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).sort().join(",")===k;
const int=(v,a,b)=>Number.isSafeInteger(v)&&v>=a&&v<=b;
const wipe=b=>{try{if(b instanceof ArrayBuffer)new Uint8Array(b).fill(0);else if(b instanceof Uint8Array)b.fill(0);}catch{}};
const exactBytes=(a,b)=>a.byteLength===b.byteLength&&a.every((v,i)=>v===b[i]);
const sameJSON=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function valueOK(s,max=LITERAL){return typeof s==="string"&&s.length<=max&&Array.from(s).every(c=>{const n=c.codePointAt(0);return n>=32&&!(n>=127&&n<=159)&&!(n>=0xd800&&n<=0xdfff)&&!(n>=0xfdd0&&n<=0xfdef)&&(n&0xffff)<0xfffe;});}
function operationOK(o){return keyset(o,"column,row,shape,slide,value")&&int(o.slide,1,30)&&int(o.shape,1,500)&&int(o.row,1,100)&&int(o.column,1,20)&&valueOK(o.value);}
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
        need(at+22===total,"Generated PPTX ZIP offsets did not match.");
        u32(at,0x06054b50);u16(at+4,0);u16(at+6,0);u16(at+8,entries.length);u16(at+10,entries.length);
        u32(at+12,at-central);u32(at+16,central);u16(at+20,0);
        return {buffer:out.buffer,central,centralSize:at-central};
    }catch(e){wipe(out);throw e;}
}
// Existing extract() has already checked every member, slide, relationship,
// namespace, shape and stored paragraph. Resolve the same exact deck order
// from the verified package. The SAX/lexical location is independent of the
// returned flattened paragraph, whose full literal text must also agree.
async function slideList(zip){
 const p="ppt/presentation.xml",r="ppt/_rels/presentation.xml.rels",budget={nodes:0};
 return presentation(tree(await readPart(zip,p),p,budget),rels(tree(await readPart(zip,r),r,budget),p,zip)).slides;
}
const path=(st,...names)=>st.length===names.length&&st.every((t,i)=>t.uri===names[i][0]&&t.local===names[i][1]);
const prefix=[[P,"sld"],[P,"cSld"],[P,"spTree"]],tbl=[...prefix,[P,"graphicFrame"],[A,"graphic"],[A,"graphicData"],[A,"tbl"]],rowPath=[...tbl,[A,"tr"]],cellPath=[...rowPath,[A,"tc"]],paraPath=[...cellPath,[A,"txBody"],[A,"p"]],runPath=[...paraPath,[A,"r"]],leafPath=[...runPath,[A,"t"]];
const simple="Choose an existing simple table cell with exactly one paragraph and zero or one direct text run. No mixed runs, breaks or inferred formatting. Original unchanged.";
function located(raw,name,op,before){
 let shape=0,row=0,col=0,inside=false,cell=null,para=null,leaf=null,chosen=null;const names=[];
 xml(raw.slice(),name,{nodes:0},{
  open(t,st){
   const ordinal=names.length;names.push(t.name);
   if(path(st,...prefix,[P,"sp"])||path(st,...prefix,[P,"graphicFrame"])){shape++;row=0;col=0;return;}
   if(shape!==op.shape)return;
   if(path(st,...rowPath)){row++;col=0;return;}
   if(path(st,...cellPath)){
    col++;if(row===op.row&&col===op.column){need(!inside&&!chosen,spanBad);inside=true;cell={paragraphs:[]};}return;
   }
   if(!inside)return;
   if(path(st,...paraPath)){
    need(!para&&t.name==="a:p",simple);para={ordinal,text:"",runs:0,end:false,breaks:0,leaf:null};return;
   }
   if(path(st,...runPath)){need(para&&!leaf,simple);para.runs++;return;}
   if(path(st,...paraPath,[A,"endParaRPr"])){need(para,simple);para.end=true;return;}
   if(path(st,...paraPath,[A,"br"])){need(para,simple);para.breaks++;para.text+="\n";return;}
   if(path(st,...leafPath)){
    need(para&&!leaf&&!para.leaf,simple);leaf={ordinal,text:"",canonical:t.name==="a:t"&&Array.from(t.attrs.keys()).every(k=>k===XML+"\0space")};return;
   }
  },
  text(v,st){if(inside&&path(st,...leafPath)){need(leaf&&para,spanBad);leaf.text+=v;para.text+=v;need(para.text.length<=LITERAL,simple);}},
  close(t,st){
   if(inside&&path(st,...leafPath)){need(para&&leaf,spanBad);para.leaf=leaf;leaf=null;}
   if(inside&&path(st,...paraPath)){need(para&&!leaf,spanBad);cell.paragraphs.push(para);para=null;}
   if(inside&&path(st,...cellPath)){need(cell&&!para&&!leaf,spanBad);inside=false;chosen=cell;cell=null;}
  }
 });
 need(!inside&&!leaf&&!para&&chosen&&chosen.paragraphs.length===1,simple);
 const selected=chosen.paragraphs[0],target=selected.leaf;
 need(selected.text===before&&valueOK(before)&&selected.breaks===0&&selected.runs<=1&&
  (target?selected.runs===1&&target.canonical&&target.text===before:selected.runs===0&&!selected.end&&before===""),simple);
 need(before!==op.value,"The selected table cell already contains exactly that value. No copy made.");
 const source=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(raw),round=E.encode(source);
 try{need(exactBytes(round,raw),spanBad);}finally{wipe(round);}
 let at=source.charCodeAt(0)===0xfeff?1:0,ordinal=0,found=null;const st=[];
 const want=target?target.ordinal:selected.ordinal,wantName=target?"a:t":"a:p";
 if(source.startsWith("<?xml",at)){const z=source.indexOf("?>",at+5);need(z>=0&&z-at<=160,spanBad);at=z+2;}
 while(at<source.length){
  const a=source.indexOf("<",at);if(a<0)break;let z=a+1,q="";
  for(;z<source.length&&z-a<=4096;z++){const ch=source[z];if(q){if(ch===q)q="";}else if(ch==="'"||ch==='"')q=ch;else if(ch===">")break;}
  need(z<source.length&&z-a<=4096&&!q,spanBad);
  const token=source.slice(a,z+1),m=/^<(\/?)([A-Za-z_][A-Za-z0-9_.:-]{0,127})(?=[\s/>])/.exec(token);need(m,spanBad);
  const tag=m[2],single=token.endsWith("/>");
  if(m[1]){
   const e=st.pop();need(e&&e.tag===tag&&!single,spanBad);
   if(e.ordinal===want){need(!found&&tag===wantName,spanBad);found={start:e.start,end:z+1,closeStart:a,openEnd:e.openEnd,single:false};}
  }else{
   need(names[ordinal]===tag,spanBad);const e={tag,ordinal:ordinal++,start:a,openEnd:z+1};
   if(single){if(e.ordinal===want){need(!found&&tag===wantName,spanBad);found={...e,end:z+1,closeStart:z+1,single:true};}}
   else{need(st.length<32,spanBad);st.push(e);}
  }
  at=z+1;
 }
 need(!st.length&&ordinal===names.length&&found,spanBad);
 const escaped=op.value.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;"),textLeaf='<a:t xml:space="preserve">'+escaped+'</a:t>';
 let a,b,insert;
 if(target){a=found.start;b=found.end;insert=textLeaf;}
 else if(found.single){need(source.slice(found.openEnd-2,found.openEnd)==="/>",spanBad);a=found.openEnd-2;b=found.openEnd;insert="><a:r>"+textLeaf+"</a:r></a:p>";}
 else{a=found.closeStart;b=a;insert="<a:r>"+textLeaf+"</a:r>";}
 need(a>=found.start&&b>=a&&b<=found.end,spanBad);
 const bytes=E.encode(source.slice(0,a)+insert+source.slice(b));
 need(bytes.byteLength<=PART,"Edited slide XML exceeds 2 MiB.");
 return {bytes,before,after:op.value};
}
function cellAt(deck,op){
 const b=deck.slides[op.slide-1]?.blocks[op.shape-1],p=b?.kind==="table"?b.rows[op.row-1]?.[op.column-1]:null;
 need(Array.isArray(p)&&p.length===1&&typeof p[0]==="string"&&valueOK(p[0]),simple);return p[0];
}
async function reportHash(slides){
 // Predict the existing reader's complete text/byte and nonblank bounds
 // before generating a copy, including deleting its last readable phrase.
 const textState=state();
 for(const slide of slides)for(const b of slide.blocks){
  if(b.kind==="text")for(const p of b.paragraphs)textState.retain(p);
  else for(const row of b.rows)for(const cell of row)for(const p of cell)textState.retain(p);
 }
 need(textState.has,"Keep readable text in the supported presentation. Original unchanged.");
 const bytes=E.encode(JSON.stringify(slides));try{need(bytes.byteLength<=REVIEW,"Presentation review exceeds its bound.");return await sha(bytes);}finally{wipe(bytes);}
}
async function result(buffer,op,action){
 need(operationOK(op));const sourceSize=buffer.byteLength,sourceSha256=await sha(buffer);
 let originalCopy=null,targetRaw=null,changed=null,output=null,outputCopy=null;const entries=[];
 try{
  originalCopy=buffer.slice(0);const original=await extract(originalCopy),before=cellAt(original,op);
  const zip=archive(buffer),order=await slideList(zip),part=order[op.slide-1];need(order.length===original.slides.length&&part,spanBad);
  targetRaw=await readPart(zip,part);const edit=located(targetRaw,part,op,before);changed=edit.bytes;
  let total=22;for(const [name,e] of zip.entries){
   const bytes=name===part?changed:await readPart(zip,name);entries.push({name,nameBytes:E.encode(name),bytes,sourceSize:e.size,sourceSha256:await sha(name===part?targetRaw:bytes),sha256:await sha(bytes),crc:crc32(bytes)});
   total+=76+2*E.encode(name).length+bytes.byteLength;need(total<=CAP,"The generated uncompressed presentation would exceed 2 MiB. Original unchanged.");
  }
  const originalTextSha256=await reportHash(original.slides);original.slides[op.slide-1].blocks[op.shape-1].rows[op.row-1][op.column-1][0]=edit.after;
  const editedTextSha256=await reportHash(original.slides),made=stored(entries,total);output=made.buffer;
  if(action==="edit"){
   outputCopy=output.slice(0);const actual=await extract(outputCopy);
   need(sameJSON(actual.slides,original.slides)&&sameJSON(actual.counts,original.counts),"Generated PPTX changed unintended stored content or structure.");
   const generated=archive(output);need(sameJSON(await slideList(generated),order)&&generated.entries.size===entries.length,spanBad);
   for(const e of entries){const bytes=await readPart(generated,e.name);try{need(exactBytes(bytes,e.bytes),"Generated PPTX changed an unintended member.");}finally{wipe(bytes);}}
  }
  const members=entries.map(e=>({name:e.name,sourceSize:e.sourceSize,sourceSha256:e.sourceSha256,size:e.bytes.length,sha256:e.sha256,crc32:e.crc.toString(16).padStart(8,"0")}));
  const data={kind:"pptx-cell-"+action,verified:true,sourceSize,sourceSha256,operation:op,part,order,counts:original.counts,before:edit.before,after:edit.after,
   originalTextSha256,editedTextSha256,members,outputSize:output.byteLength,outputSha256:await sha(output)};
  need(E.encode(JSON.stringify(data)).byteLength<=REVIEW,"Presentation edit review exceeds 1 MiB.");
  if(action==="edit"){data.output=output;output=null;}return data;
 }finally{wipe(originalCopy);wipe(targetRaw);wipe(changed);wipe(outputCopy);wipe(output);for(const e of entries)wipe(e.bytes);}
}
let busy=false;
self.onmessage=async e=>{
 const m=e.data,id=m?.id;if(!int(id,1,Number.MAX_SAFE_INTEGER)){wipe(m?.buffer);return;}
 if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,message:"A presentation table edit is already running."});return;}
 busy=true;let data=null;
 try{
  need(keyset(m,"action,buffer,id,operation")&&["proof","edit"].includes(m.action)&&m.buffer instanceof ArrayBuffer&&int(m.buffer.byteLength,22,CAP)&&operationOK(m.operation));
  data=await result(m.buffer,m.operation,m.action);
  if(m.action==="edit")self.postMessage({id,ok:true,...data},[data.output]);else self.postMessage({id,ok:true,...data});data=null;
 }catch(e){wipe(data?.output);self.postMessage({id,ok:false,message:String(e?.message||badEdit).slice(0,200)});}
 finally{wipe(m?.buffer);busy=false;}
};
})();
