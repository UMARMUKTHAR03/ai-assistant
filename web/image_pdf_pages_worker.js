/* Closed exact supported image-PDF subset, page extraction/reordering.
   This is a canonical fixed-format recognizer, not a general PDF parser.
   Reuse existing native image validation and the exact generated-only writer.
   No viewer, arbitrary object graph, imported metadata/actions or model. */
(()=>{
"use strict";
const CAP=5*1024*1024,PAGES=4,AGG_PIXELS=12*1024*1024,PDF_MAX=8*1024*1024;
const enc=new TextEncoder(),sha=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const eq=(a,b)=>a.length===b.length&&a.every((x,i)=>x===b[i]);
const number=n=>{if(!Number.isFinite(n)||n<0||n>10000)fail("output");return n.toFixed(3);};
const rounded=n=>Math.round(n*1000)/1000;
function pageGeometry(w,h){
    const pageW=w>h?841.89:595.28,pageH=w>h?595.28:841.89,margin=18;
    // Preserve aspect within a fixed A4 printable rectangle; no crop or
    // user-defined PDF geometry. Rounding is below 0.001 PDF point.
    const scale=Math.min((pageW-2*margin)/w,(pageH-2*margin)/h);
    const drawW=rounded(w*scale),drawH=rounded(h*scale);
    return {pageW,pageH,drawW,drawH,x:rounded((pageW-drawW)/2),y:rounded((pageH-drawH)/2)};
}
function componentsOfGenerated(b){
    // The original JPEG parser has already validated the complete file.
    // Confirm the SOF component count for the fixed PDF color declaration.
    let p=2;
    while(p+4<b.length){
        if(b[p++]!==255)fail("output");while(b[p]===255&&p<b.length)p++;
        const marker=b[p++];if(p+2>b.length)fail("output");
        const len=b[p]*256+b[p+1],s=p+2;
        if(len<2||p+len>b.length)fail("output");
        if([192,193,194].includes(marker)){
            const n=b[s+5];if(n!==1&&n!==3)fail("output");return n;
        }
        if(marker===218||marker===217)fail("output");
        p+=len;
    }
    fail("output");
}
function makePDF(images){
    const parts=[],offsets=[0],ranges=[];let size=0;
    const add=value=>{
        const b=typeof value==="string"?enc.encode(value):value;
        if(!(b instanceof Uint8Array)||size+b.byteLength>PDF_MAX)fail("pdf-size");
        parts.push(b);size+=b.byteLength;
    };
    const obj=(n,body)=>{if(n!==offsets.length)fail("output");offsets.push(size);add(n+" 0 obj\n");body();add("\nendobj\n");};
    // Fixed ASCII object dictionaries and a binary marker. No source filename,
    // metadata dictionary, embedded files, link, form, annotation or action.
    add("%PDF-1.4\n");add(Uint8Array.of(37,226,227,207,211,10));
    obj(1,()=>add("<< /Type /Catalog /Pages 2 0 R >>"));
    obj(2,()=>add("<< /Type /Pages /Count "+images.length+" /Kids ["+images.map((_,i)=>(3+i*3)+" 0 R").join(" ")+"] >>"));
    images.forEach((p,i)=>{
        const page=3+i*3,img=page+1,content=page+2;
        obj(page,()=>add("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 "+number(p.pageW)+" "+number(p.pageH)+"] /Resources << /XObject << /Im0 "+img+" 0 R >> >> /Contents "+content+" 0 R >>"));
        obj(img,()=>{
            const b=new Uint8Array(p.bytes),dict="<< /Type /XObject /Subtype /Image /Width "+p.w+" /Height "+p.h+" /ColorSpace /"+(p.color===1?"DeviceGray":"DeviceRGB")+" /BitsPerComponent 8 /Filter /DCTDecode /Length "+b.byteLength+" >>\nstream\n";
            add(dict);const start=size;add(b);ranges.push({offset:start,length:b.byteLength});add("\nendstream");
        });
        const commands=enc.encode("q\n"+number(p.drawW)+" 0 0 "+number(p.drawH)+" "+number(p.x)+" "+number(p.y)+" cm\n/Im0 Do\nQ\n");
        obj(content,()=>{add("<< /Length "+commands.byteLength+" >>\nstream\n");add(commands);add("endstream");});
    });
    const xref=size;
    if(offsets.length!==3+images.length*3||xref>PDF_MAX)fail("output");
    add("xref\n0 "+offsets.length+"\n0000000000 65535 f \n");
    for(let i=1;i<offsets.length;i++){
        if(!Number.isSafeInteger(offsets[i])||offsets[i]<=offsets[i-1]||offsets[i]>=xref)fail("output");
        add(String(offsets[i]).padStart(10,"0")+" 00000 n \n");
    }
    add("trailer\n<< /Size "+offsets.length+" /Root 1 0 R >>\nstartxref\n"+xref+"\n%%EOF\n");
    const pdf=new Uint8Array(size);let at=0;
    for(const b of parts){pdf.set(b,at);at+=b.byteLength;}
    // Self-check exact xref positions and every image stream byte range.
    // This is an invariant of our writer, not a parser for arbitrary PDFs.
    let okay=at===size&&eq(pdf.subarray(xref,xref+5),enc.encode("xref\n"));
    for(let i=1;i<offsets.length;i++){const tag=enc.encode(i+" 0 obj\n");okay=okay&&eq(pdf.subarray(offsets[i],offsets[i]+tag.length),tag);}
    for(let i=0;i<ranges.length;i++){const r=ranges[i];okay=okay&&r.offset>0&&r.offset+r.length<xref&&eq(pdf.subarray(r.offset,r.offset+r.length),new Uint8Array(images[i].bytes));}
    if(!okay){pdf.fill(0);fail("output");}
    return {buffer:pdf.buffer,ranges,xref,objects:offsets.length-1};
}
const keys=(o,k)=>o&&typeof o==="object"&&!Array.isArray(o)&&Object.keys(o).sort().join(",")===k;
const int=(v,a,b)=>Number.isSafeInteger(v)&&v>=a&&v<=b;
const need=(v,code="unsupported")=>{if(!v)fail(code);};
function operationOK(op){return keys(op,"kind,pages")&&["extract","reorder"].includes(op.kind)&&Array.isArray(op.pages)&&int(op.pages.length,1,PAGES)&&new Set(op.pages).size===op.pages.length&&op.pages.every(n=>int(n,1,PAGES));}
function exactSelection(op,total){
 need(operationOK(op)&&op.pages.every(n=>n<=total),"selection");
 need(op.kind==="extract"?op.pages.length<total:op.pages.length===total&&op.pages.some((n,i)=>n!==i+1),"selection");
}
async function recognize(buffer,decode){
 need(buffer instanceof ArrayBuffer&&int(buffer.byteLength,22,CAP),"size");
 const raw=new Uint8Array(buffer),offsets=[0],images=[];let at=0,pixels=0,encoded=0,rebuilt=null;
 function take(n){need(int(n,0,CAP)&&at+n<=raw.length);const b=raw.subarray(at,at+n);at+=n;return b;}
 function expect(s){const bytes=typeof s==="string"?enc.encode(s):s;need(eq(take(bytes.length),bytes));}
 function line(max){
  // Read only bounded printable ASCII dictionary lines. Never scan image
  // data for object markers or delimiters; its declared range is exact.
  const start=at;while(at<raw.length&&at-start<=max&&raw[at]!==10){need(raw[at]>=32&&raw[at]<=126);at++;}
  need(at<raw.length&&at-start<=max&&raw[at]===10);
  const value=String.fromCharCode(...raw.subarray(start,at));at++;return value;
 }
 function object(n){need(offsets.length===n);offsets.push(at);expect(n+" 0 obj\n");}
 try{
  expect("%PDF-1.4\n");expect(Uint8Array.of(37,226,227,207,211,10));
  object(1);expect("<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");
  object(2);expect("<< /Type /Pages /Count ");const count=take(1)[0]-48;need(int(count,1,PAGES));
  expect(" /Kids ["+Array.from({length:count},(_,i)=>(3+i*3)+" 0 R").join(" ")+"] >>\nendobj\n");
  for(let i=0;i<count;i++){
   const page=3+i*3,img=page+1,content=page+2;
   object(page);const dictionary=line(256);expect("endobj\n");
   object(img);const d=line(256),m=/^<< \/Type \/XObject \/Subtype \/Image \/Width ([1-9][0-9]{0,3}) \/Height ([1-9][0-9]{0,3}) \/ColorSpace \/(DeviceGray|DeviceRGB) \/BitsPerComponent 8 \/Filter \/DCTDecode \/Length ([1-9][0-9]{0,6}) >>$/.exec(d);need(m);
   const w=Number(m[1]),h=Number(m[2]),color=m[3]==="DeviceGray"?1:3,length=Number(m[4]);
   need(int(w,1,OUTSIDE)&&int(h,1,OUTSIDE)&&int(length,12,CAP),"dimensions");
   pixels+=w*h;encoded+=length;need(pixels<=AGG_PIXELS&&encoded<=CAP,"aggregate");
   expect("stream\n");const bytes=take(length).slice().buffer;
   const p={bytes,index:i+1,w,h,color,length,...pageGeometry(w,h)};images.push(p);
   expect("\nendstream\nendobj\n");
   const info=inspect(bytes,"jpeg",CAP);need(info.w===w&&info.h===h&&info.orientation===1&&componentsOfGenerated(new Uint8Array(bytes))===color);
   const clean=await info.blob.arrayBuffer();
   try{need(eq(new Uint8Array(clean),new Uint8Array(bytes)),"unsupported");}finally{wipe(clean);}
   p.blob=info.blob;p.imageSha256=await sha(bytes);
   const wanted="<< /Type /Page /Parent 2 0 R /MediaBox [0 0 "+number(p.pageW)+" "+number(p.pageH)+"] /Resources << /XObject << /Im0 "+img+" 0 R >> >> /Contents "+content+" 0 R >>";
   need(dictionary===wanted);
   const commands=enc.encode("q\n"+number(p.drawW)+" 0 0 "+number(p.drawH)+" "+number(p.x)+" "+number(p.y)+" cm\n/Im0 Do\nQ\n");
   object(content);expect("<< /Length "+commands.byteLength+" >>\nstream\n");expect(commands);expect("endstream\nendobj\n");
  }
  const xref=at;expect("xref\n0 "+offsets.length+"\n0000000000 65535 f \n");
  for(let i=1;i<offsets.length;i++)expect(String(offsets[i]).padStart(10,"0")+" 00000 n \n");
  expect("trailer\n<< /Size "+offsets.length+" /Root 1 0 R >>\nstartxref\n"+xref+"\n%%EOF\n");need(at===raw.length);
  // Whole-file canonical reserialization is mandatory, even for pages that
  // will be removed; no extra bytes, object types, metadata or references.
  rebuilt=makePDF(images).buffer;need(eq(new Uint8Array(rebuilt),raw));wipe(rebuilt);rebuilt=null;
  // Only images from the fully recognized structure enter the existing
  // native image decode path. Decode every source image sequentially, never
  // render/import a PDF. Preserve validated JPEG bytes without re-encoding.
  if(decode){
   need(typeof createImageBitmap==="function","unavailable");
   for(const p of images){let decoded=null;try{decoded=await createImageBitmap(p.blob,{imageOrientation:"none"});need(decoded.width===p.w&&decoded.height===p.h,"dimensions");}finally{decoded?.close();}}
  }
  for(const p of images)delete p.blob;
  return {images,xref,objects:offsets.length-1,pixels,encoded};
 }catch(e){for(const p of images)wipe(p.bytes);throw e;}
 finally{wipe(rebuilt);}
}
function metadata(p){return {index:p.index,w:p.w,h:p.h,color:p.color,length:p.length,pageW:p.pageW,pageH:p.pageH,drawW:p.drawW,drawH:p.drawH,x:p.x,y:p.y,imageSha256:p.imageSha256};}
async function result(buffer,op,action){
 need(operationOK(op),"selection");let source=null,checked=null,output=null;
 try{
  const sourceSize=buffer.byteLength,sourceSha256=await sha(buffer);
  source=await recognize(buffer,true);exactSelection(op,source.images.length);
  const chosen=op.pages.map(n=>source.images[n-1]),built=makePDF(chosen);output=built.buffer;need(output.byteLength<=CAP,"size");
  const sourcePages=source.images.map(metadata),pages=chosen.map((p,i)=>({...metadata(p),offset:built.ranges[i].offset}));
  if(action==="edit"){
   checked=await recognize(output,false);need(checked.images.length===chosen.length&&checked.xref===built.xref&&checked.objects===built.objects);
   for(let i=0;i<chosen.length;i++){
    const a=chosen[i],b=checked.images[i];need(a.w===b.w&&a.h===b.h&&a.color===b.color&&a.imageSha256===b.imageSha256&&eq(new Uint8Array(a.bytes),new Uint8Array(b.bytes))&&
     eq(new Uint8Array(output,pages[i].offset,pages[i].length),new Uint8Array(a.bytes)),"output");
   }
  }
  const data={kind:"image-pdf-pages-"+action,verified:true,operation:op,sourceSize,sourceSha256,sourcePages,pages,sourcePixels:source.pixels,sourceEncoded:source.encoded,
   outputSize:output.byteLength,outputSha256:await sha(output),xref:built.xref,objects:built.objects};
  if(action==="edit"){data.output=output;output=null;}return data;
 }finally{wipe(output);for(const s of [source,checked])if(s)for(const p of s.images)wipe(p.bytes);}
}
self.onmessage=async e=>{
 const m=e.data,id=m?.id;if(!int(id,1,Number.MAX_SAFE_INTEGER)){wipe(m?.buffer);return;}
 if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,code:"busy"});return;}
 busy=true;let data=null;
 try{
  need(keys(m,"action,buffer,id,operation")&&["proof","edit"].includes(m.action)&&m.buffer instanceof ArrayBuffer&&int(m.buffer.byteLength,22,CAP)&&operationOK(m.operation),"selection");
  data=await result(m.buffer,m.operation,m.action);
  if(m.action==="edit")self.postMessage({id,ok:true,...data},[data.output]);else self.postMessage({id,ok:true,...data});data=null;
 }catch(e){wipe(data?.output);self.postMessage({id,ok:false,code:typeof e?.code==="string"?e.code:"unsupported"});}
 finally{wipe(m?.buffer);busy=false;}
};
})();
