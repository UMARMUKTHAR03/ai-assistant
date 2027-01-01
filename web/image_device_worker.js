/* ChatTPG native device image editor. One source, one job at a time.
   No network, dynamic imports, user code, external libraries or providers. */
"use strict";
const INPUT=8*1024*1024,OUTPUT=8*1024*1024,PIXELS=8*1024*1024,SIDE=4096,OUTSIDE=2048;
const MIME={png:"image/png",jpeg:"image/jpeg",webp:"image/webp"};
function fail(code="invalid"){throw Object.assign(Error(code),{code});}
function bounds(w,h){if(!Number.isSafeInteger(w)||!Number.isSafeInteger(h)||w<1||h<1||w>SIDE||h>SIDE||w*h>PIXELS)fail("dimensions");}
const ascii=(b,s,n)=>String.fromCharCode(...b.subarray(s,s+n));
function exif(b){ // bounded TIFF IFD0 only; no thumbnail, GPS or nested IFD reads
    if(ascii(b,0,6)==="Exif\0\0")b=b.subarray(6);
    if(b.length<8)fail();
    const v=new DataView(b.buffer,b.byteOffset,b.byteLength),order=ascii(b,0,2),le=order==="II";
    if(!le&&order!=="MM"||v.getUint16(2,le)!==42)fail();
    const off=v.getUint32(4,le);if(off<8||off>b.length-2)fail();
    const count=v.getUint16(off,le);if(count>512||off+2+12*count+4>b.length)fail();
    let orientation=1,seen=false;
    for(let i=0;i<count;i++){
        const p=off+2+i*12;if(v.getUint16(p,le)!==274)continue;
        if(seen||v.getUint16(p+2,le)!==3||v.getUint32(p+4,le)!==1)fail();
        orientation=v.getUint16(p+8,le);if(orientation<1||orientation>8)fail();seen=true;
    }
    return orientation;
}
const crcTable=Uint32Array.from({length:256},(_,i)=>{let c=i;for(let j=0;j<8;j++)c=c&1?0xedb88320^(c>>>1):c>>>1;return c>>>0;});
function crc(b,first,last){let c=0xffffffff;for(let i=first;i<last;i++)c=crcTable[(c^b[i])&255]^(c>>>8);return (c^0xffffffff)>>>0;}
function png(b,v){
    if(b.length<45||!b.subarray(0,8).every((x,i)=>x===[137,80,78,71,13,10,26,10][i]))fail();
    let p=8,w=0,h=0,orientation=1,seenExif=false,idat=false,afterIdat=false,ended=false,palette=false,transparency=false,type=-1,depth=0,count=0;
    const parts=[b.subarray(0,8)];
    while(p+12<=b.length&&++count<=4096){
        const len=v.getUint32(p),s=p+8,e=s+len,k=ascii(b,p+4,4);
        if(e+4>b.length||! /^[A-Za-z]{4}$/.test(k)||crc(b,p+4,e)!==v.getUint32(e))fail();
        if(!w&&k!=="IHDR")fail();
        if(k==="acTL"||k==="fcTL"||k==="fdAT")fail("animated");
        if(idat&&k!=="IDAT")afterIdat=true;
        if(k==="IHDR"){
            if(w||len!==13)fail();w=v.getUint32(s);h=v.getUint32(s+4);bounds(w,h);depth=b[s+8];type=b[s+9];
            if(!({0:[1,2,4,8,16],2:[8,16],3:[1,2,4,8],4:[8,16],6:[8,16]}[type]||[]).includes(depth)||b[s+10]||b[s+11]||b[s+12]>1)fail();
            parts.push(b.subarray(p,e+4));
        }else if(k==="PLTE"){
            if(palette||idat||[0,4].includes(type)||len<3||len>768||len%3||type===3&&len/3>2**depth)fail();
            palette=true;parts.push(b.subarray(p,e+4));
        }else if(k==="tRNS"){
            if(transparency||idat||type===3&&(!palette||len<1||len>256)||type===0&&len!==2||type===2&&len!==6||![0,2,3].includes(type))fail();
            transparency=true;parts.push(b.subarray(p,e+4));
        }else if(k==="IDAT"){
            if(afterIdat||type===3&&!palette)fail();idat=true;parts.push(b.subarray(p,e+4));
        }else if(k==="IEND"){
            if(!idat||len||e+4!==b.length)fail();parts.push(b.subarray(p,e+4));ended=true;break;
        }else if(k==="eXIf"){
            if(seenExif)fail();seenExif=true;orientation=exif(b.subarray(s,e));
        }else if(k.charCodeAt(0)<97)fail(); // unknown critical chunks
        // Drop ancillary metadata (profiles, comments, EXIF, text), retaining
        // the actual pixel-critical chunks and palette transparency only.
        p=e+4;
    }
    if(!ended)fail();
    return {w,h,orientation,type:"png",blob:new Blob(parts,{type:MIME.png})};
}
function jpeg(b,v){
    if(b.length<4||b[0]!==255||b[1]!==216)fail();
    let p=2,w=0,h=0,orientation=1,seenExif=false,scan=false,ended=false,count=0,components=0;
    const parts=[b.subarray(0,2)];
    while(p<b.length&&++count<=4096){
        const start=p;if(b[p++]!==255)fail();while(b[p]===255&&p<b.length)p++;
        const marker=b[p++];if(marker===217){if(!scan||p!==b.length)fail();parts.push(b.subarray(start,p));ended=true;break;}
        if(![192,193,194,196,219,221,218,254].includes(marker)&&!(marker>=224&&marker<=239)||p+2>b.length)fail();
        const len=v.getUint16(p),s=p+2,e=p+len;if(len<2||e>b.length)fail();
        if([192,193,194].includes(marker)){
            if(w||len<8||b[s]!==8)fail();h=v.getUint16(s+1);w=v.getUint16(s+3);components=b[s+5];
            if(![1,3].includes(components)||len!==8+3*components)fail();bounds(w,h);
        }else if(marker>=192&&marker<=207&&![196].includes(marker))fail(); // unsupported frames/arithmetic/hierarchical/etc
        if(marker===225&&ascii(b,s,6)==="Exif\0\0"){
            if(seenExif)fail();seenExif=true;orientation=exif(b.subarray(s,e));
        }
        if(marker===226&&ascii(b,s,4)==="MPF\0")fail("animated"); // multipicture JPEG
        // Keep decoder-required tables, scans and JFIF/Adobe color markers;
        // do not retain embedded thumbnails, EXIF/IPTC/XMP/comments/profiles.
        if(marker===224&&ascii(b,s,5)==="JFIF\0"){
            // Canonical JFIF without thumbnail bytes.
            if(len<16||b[s+12]*b[s+13]*3!==len-16)fail();const head=b.slice(start,s+14);
            const offset=p-start;head[offset]=0;head[offset+1]=16;head[head.length-2]=0;head[head.length-1]=0;parts.push(head);
        }else if(marker===238&&ascii(b,s,5)==="Adobe"&&len===14)parts.push(b.subarray(start,e));
        else if(marker<224||marker>239&&marker!==254)parts.push(b.subarray(start,e));
        p=e;
        if(marker===218){
            if(!w||len<6||b[s]<1||b[s]>components||len!==6+2*b[s])fail();scan=true;
            const dataStart=p;let found=false;
            while(p<b.length){
                if(b[p++]!==255)continue;
                const markStart=p-1;while(p<b.length&&b[p]===255)p++;
                if(p>=b.length)fail();
                const q=b[p];if(q===0||q>=208&&q<=215){p++;continue;}
                parts.push(b.subarray(dataStart,markStart));p=markStart;found=true;break;
            }
            if(!found)fail();
        }
    }
    if(!ended||!w)fail();
    return {w,h,orientation,type:"jpeg",blob:new Blob(parts,{type:MIME.jpeg})};
}
function webp(b,v){
    if(b.length<20||ascii(b,0,4)!=="RIFF"||ascii(b,8,4)!=="WEBP"||v.getUint32(4,true)!==b.length-8)fail();
    let p=12,w=0,h=0,vw=0,vh=0,flags=0,extended=false,orientation=1,seenExif=false,frame="",alpha=false,count=0;
    const payload=[];
    while(p+8<=b.length&&++count<=4096){
        const k=ascii(b,p,4),n=v.getUint32(p+4,true),s=p+8,e=s+n,padded=e+(n&1);
        if(padded>b.length||n&1&&b[e]!==0)fail();
        if(k==="ANIM"||k==="ANMF")fail("animated");
        if(k==="VP8X"){
            if(p!==12||extended||n!==10)fail();extended=true;flags=b[s];if(flags&2)fail("animated");
            if(flags&193||b[s+1]||b[s+2]||b[s+3])fail();
            vw=1+b[s+4]+(b[s+5]<<8)+(b[s+6]<<16);vh=1+b[s+7]+(b[s+8]<<8)+(b[s+9]<<16);bounds(vw,vh);
        }else if(k==="VP8 "){
            if(frame||n<10||b[s]&1||b[s+3]!==157||b[s+4]!==1||b[s+5]!==42)fail();
            frame=k;w=v.getUint16(s+6,true)&16383;h=v.getUint16(s+8,true)&16383;bounds(w,h);payload.push(b.subarray(p,padded));
        }else if(k==="VP8L"){
            if(frame||alpha||n<5||b[s]!==47)fail();const bits=v.getUint32(s+1,true);if(bits>>>29)fail();
            frame=k;w=(bits&16383)+1;h=((bits>>>14)&16383)+1;bounds(w,h);payload.push(b.subarray(p,padded));
        }else if(k==="ALPH"){
            if(!extended||alpha||frame||n<1)fail();alpha=true;payload.push(b.subarray(p,padded));
        }else if(k==="EXIF"){
            if(!extended||seenExif)fail();seenExif=true;orientation=exif(b.subarray(s,e));
        }else if(k!=="ICCP"&&k!=="XMP ")fail(); // no arbitrary chunks
        else if(!extended)fail();
        p=padded;
    }
    if(p!==b.length||!frame||extended&&(vw!==w||vh!==h)||alpha&&!(flags&16))fail();
    // Strip original EXIF/ICC/XMP and rebuild a single-frame WebP container.
    // VP8X is needed only for a separate ALPH chunk; lossless carries its own alpha.
    if(alpha){const x=new Uint8Array(18);x.set([86,80,56,88,10,0,0,0,16,0,0,0]);x[12]=(w-1)&255;x[13]=((w-1)>>8)&255;x[14]=((w-1)>>16)&255;x[15]=(h-1)&255;x[16]=((h-1)>>8)&255;x[17]=((h-1)>>16)&255;payload.unshift(x);}
    const header=new Uint8Array(12);header.set([82,73,70,70,0,0,0,0,87,69,66,80]);new DataView(header.buffer).setUint32(4,4+payload.reduce((n,x)=>n+x.length,0),true);
    return {w,h,orientation,type:"webp",blob:new Blob([header,...payload],{type:MIME.webp})};
}
function inspect(buffer,type,limit=INPUT){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<12||buffer.byteLength>limit||!MIME[type])fail("size");
    const b=new Uint8Array(buffer),v=new DataView(buffer);
    const info=type==="png"?png(b,v):type==="jpeg"?jpeg(b,v):webp(b,v);
    return info;
}
let original=null,sourceType="",busy=false;
const canvas=(w,h)=>{const c=new OffscreenCanvas(w,h);const ctx=c.getContext("2d",{alpha:true});if(!ctx)fail("unavailable");return [c,ctx];};
function release(c){if(c){c.width=0;c.height=0;}}
function orient(ctx,o,w,h){
    switch(o){
    case 2:ctx.transform(-1,0,0,1,w,0);break;
    case 3:ctx.transform(-1,0,0,-1,w,h);break;
    case 4:ctx.transform(1,0,0,-1,0,h);break;
    case 5:ctx.transform(0,1,1,0,0,0);break;
    case 6:ctx.transform(0,1,-1,0,h,0);break;
    case 7:ctx.transform(0,-1,-1,0,h,w);break;
    case 8:ctx.transform(0,-1,1,0,0,w);break;
    }
}
function fit(w,h,side){const scale=Math.min(1,side/w,side/h);return [Math.max(1,Math.round(w*scale)),Math.max(1,Math.round(h*scale))];}
async function encode(c,type){
    let blob;try{blob=await c.convertToBlob({type:MIME[type],quality:.92});}catch{fail("encoder");}
    if(blob.type!==MIME[type]||blob.size>OUTPUT||blob.size<12)fail(blob.type!==MIME[type]?"encoder":"output");
    const bytes=await blob.arrayBuffer(),parsed=inspect(bytes,type,OUTPUT);
    if(parsed.w!==c.width||parsed.h!==c.height||parsed.orientation!==1||parsed.blob.size>OUTPUT)fail("output");
    return parsed.blob;
}
async function load(m){
    if(original||typeof createImageBitmap!=="function"||typeof OffscreenCanvas!=="function")fail("unavailable");
    const info=inspect(m.buffer,m.type);sourceType=info.type;
    let bitmap=null,thumb=null,normalized=null;
    try{
        // EXIF was removed from the validated encoded pixel container. Apply
        // its orientation exactly once ourselves, regardless of browser defaults.
        bitmap=await createImageBitmap(info.blob,{imageOrientation:"none"});
        if(bitmap.width!==info.w||bitmap.height!==info.h)fail();
        const swap=info.orientation>=5,w=swap?info.h:info.w,h=swap?info.w:info.h;
        const [c,ctx]=canvas(w,h);normalized=c;orient(ctx,info.orientation,info.w,info.h);ctx.drawImage(bitmap,0,0);
        bitmap.close();bitmap=null;
        const [tw,th]=fit(w,h,1024),[preview,pctx]=canvas(tw,th);thumb=preview;
        pctx.drawImage(c,0,0,tw,th);const blob=await encode(preview,"png");
        original=normalized;normalized=null;
        return {kind:"loaded",w,h,type:sourceType,blob};
    }finally{bitmap?.close();release(thumb);release(normalized);}
}
async function render(m){
    if(!original)fail("unavailable");
    const {x,y,w,h,rotate,flipX,flipY,width,height,type}=m;
    if(![x,y,w,h,width,height].every(Number.isSafeInteger)||x<0||y<0||w<1||h<1||x+w>original.width||y+h>original.height||
        ![0,90,180,270].includes(rotate)||typeof flipX!=="boolean"||typeof flipY!=="boolean"||width<1||height<1||width>OUTSIDE||height>OUTSIDE||!MIME[type])fail("settings");
    const [c,ctx]=canvas(width,height);
    try{
        if(type==="jpeg"){ctx.fillStyle="#fff";ctx.fillRect(0,0,width,height);}
        // Crop source first. Rotation and flip apply in displayed output
        // coordinates, then scale to exact reviewed dimensions.
        const swap=rotate===90||rotate===270,rw=swap?h:w,rh=swap?w:h;
        ctx.scale(width/rw,height/rh);ctx.translate(flipX?rw:0,flipY?rh:0);ctx.scale(flipX?-1:1,flipY?-1:1);
        if(rotate===90){ctx.translate(h,0);ctx.rotate(Math.PI/2);}
        else if(rotate===180){ctx.translate(w,h);ctx.rotate(Math.PI);}
        else if(rotate===270){ctx.translate(0,w);ctx.rotate(-Math.PI/2);}
        ctx.drawImage(original,x,y,w,h,0,0,w,h);
        return {kind:"rendered",w:width,h:height,type,blob:await encode(c,type)};
    }finally{release(c);}
}
self.onmessage=async e=>{
    const m=e.data;if(busy||!m||!Number.isSafeInteger(m.id))return;
    busy=true;
    try{const value=m.kind==="load"?await load(m):m.kind==="render"?await render(m):fail("settings");self.postMessage({id:m.id,ok:true,...value});}
    catch(error){if(m.kind==="load"){release(original);original=null;}self.postMessage({id:m.id,ok:false,code:typeof error?.code==="string"?error.code:"invalid"});}
    finally{busy=false;}
};
