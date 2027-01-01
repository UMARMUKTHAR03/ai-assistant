/* Generated-only private image-to-PDF suffix. This code is appended to the
   exact integrity-pinned native image worker, never served as an arbitrary
   PDF parser. Only the compose message is accepted by this distinct worker.
   No user text, names, PDFs, code, URLs, script, or metadata become PDF objects. */
(()=>{
"use strict";
const PAGES=4,AGG_BYTES=8*1024*1024,AGG_PIXELS=12*1024*1024,PDF_MAX=8*1024*1024;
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
async function generatedImage(info){
    let bitmap=null,c=null,bytes=null,check=null;
    try{
        bitmap=await createImageBitmap(info.blob,{imageOrientation:"none"});
        if(bitmap.width!==info.w||bitmap.height!==info.h)fail();
        const swap=info.orientation>=5,ow=swap?info.h:info.w,oh=swap?info.w:info.h,[w,h]=fit(ow,oh,OUTSIDE);
        const pair=canvas(w,h);c=pair[0];const ctx=pair[1];
        ctx.fillStyle="#fff";ctx.fillRect(0,0,w,h);ctx.scale(w/ow,h/oh);
        orient(ctx,info.orientation,info.w,info.h);ctx.drawImage(bitmap,0,0);bitmap.close();bitmap=null;
        // Existing encoder re-parses the generated native JPEG and strips
        // metadata. Re-parse its sanitized bytes and require idempotence.
        const blob=await encode(c,"jpeg");bytes=await blob.arrayBuffer();
        const verified=inspect(bytes,"jpeg",OUTPUT);
        if(verified.w!==w||verified.h!==h||verified.orientation!==1)fail("output");
        check=await verified.blob.arrayBuffer();
        if(!eq(new Uint8Array(bytes),new Uint8Array(check)))fail("output");
        const color=componentsOfGenerated(new Uint8Array(bytes)),imageSha256=await sha(bytes);
        const result={bytes,w,h,color,imageSha256,originalW:info.w,originalH:info.h,orientation:info.orientation,...pageGeometry(w,h)};
        bytes=null;return result;
    }finally{bitmap?.close();release(c);wipe(bytes);wipe(check);}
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
async function compose(m){
    if(!Array.isArray(m.buffers)||!Array.isArray(m.types)||m.buffers.length<1||m.buffers.length>PAGES||m.buffers.length!==m.types.length||
       new Set(m.buffers).size!==m.buffers.length||m.buffers.some(b=>!(b instanceof ArrayBuffer)||b.byteLength<12||b.byteLength>INPUT)||
       m.buffers.reduce((sum,b)=>sum+b.byteLength,0)>AGG_BYTES||m.types.some(t=>!["png","jpeg","webp"].includes(t)))fail("size");
    if(typeof createImageBitmap!=="function"||typeof OffscreenCanvas!=="function"||!crypto?.subtle)fail("unavailable");
    const sources=[],images=[];let pixels=0,sanitized=0,encoded=0,pdf=null;
    try{
        // Preflight all source headers and aggregate dimensions before the
        // first native image decode; the original validated decoder is reused.
        for(let i=0;i<m.buffers.length;i++){
            const raw=m.buffers[i],info=inspect(raw,m.types[i]);pixels+=info.w*info.h;sanitized+=info.blob.size;
            if(pixels>AGG_PIXELS||sanitized>AGG_BYTES)fail("aggregate");
            sources.push({info,size:raw.byteLength,sha256:await sha(raw),type:m.types[i]});
        }
        for(const source of sources){
            const generated=await generatedImage(source.info);images.push(generated);encoded+=generated.bytes.byteLength;
            if(encoded>AGG_BYTES)fail("pdf-size");
        }
        const built=makePDF(images);pdf=built.buffer;
        const pages=[];
        for(let i=0;i<images.length;i++){
            const p=images[i],r=built.ranges[i],source=sources[i];
            const view=new Uint8Array(pdf,r.offset,r.length);
            if(await sha(view)!==p.imageSha256)fail("output");
            const {bytes,...details}=p;
            pages.push({...details,...r,sourceSize:source.size,sourceSha256:source.sha256,sourceType:source.type});
        }
        const result={kind:"composed",pages,output:pdf,size:pdf.byteLength,sha256:await sha(pdf),pixels,encoded,xref:built.xref,objects:built.objects};
        pdf=null;return result;
    }finally{for(const p of images)wipe(p.bytes);wipe(pdf);}
}
// The separate composition endpoint replaces the old editor's handler;
// load/render/other operations are refused and cannot reach its state.
self.onmessage=async event=>{
    const m=event.data,id=m?.id;
    const clear=()=>{if(Array.isArray(m?.buffers))for(const b of m.buffers)wipe(b);wipe(m?.buffer);};
    if(!Number.isSafeInteger(id)||id<1){clear();return;}
    if(busy){clear();self.postMessage({id,ok:false,code:"busy"});return;}
    busy=true;let result=null;
    try{
        if(m?.action!=="compose"||Object.keys(m).sort().join(",")!=="action,buffers,id,types")fail("settings");
        result=await compose(m);self.postMessage({id,ok:true,...result},[result.output]);result=null;
    }catch(error){wipe(result?.output);self.postMessage({id,ok:false,code:typeof error?.code==="string"?error.code:"invalid"});}
    finally{clear();busy=false;}
};
})();
