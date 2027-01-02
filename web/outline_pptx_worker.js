/* Generated-only outline TXT/MD -> editable simple PPTX. The exact pinned
   PPTX reader and SAX notice are bundled first; only our own fixed ZIP is
   re-read. No arbitrary imported deck, template, image, link or AI. */
(()=>{
"use strict";
const LIMIT={source:32768,out:524288,slides:12,title:60,body:6,line:72};
const enc=new TextEncoder(),DECL='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
let busy=false;
const nope=m=>{throw Error(m);};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
function readOutline(buffer){
    if(!(buffer instanceof ArrayBuffer)||buffer.byteLength<1||buffer.byteLength>LIMIT.source)nope("Choose a nonempty UTF-8 outline under 32 KiB.");
    const bytes=new Uint8Array(buffer),bom=bytes.length>=3&&bytes[0]===239&&bytes[1]===187&&bytes[2]===191;
    let text;try{text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bytes.subarray(bom?3:0));}catch{nope("Outline is not valid UTF-8.");}
    const crlf=text.includes("\r\n"),withoutPairs=text.replace(/\r\n/g,"");
    if(withoutPairs.includes("\r")||crlf&&withoutPairs.includes("\n"))nope("Use consistent LF or CRLF record endings; bare CR or mixed endings are unsupported.");
    const lineEnding=crlf?"CRLF":text.includes("\n")?"LF":"none",finalNewline=text.endsWith("\n");
    for(const ch of text){
        const n=ch.codePointAt(0);
        if(n<32&&n!==10&&n!==13||n>=127&&n<=159||n>=0xd800&&n<=0xdfff||n>=0xfdd0&&n<=0xfdef||(n&0xffff)>=0xfffe||
           n===0x2028||n===0x2029||/\p{Cf}/u.test(ch)&&n!==0x200c&&n!==0x200d)nope("Outline contains unsupported control, tab or format character; no text changed.");
    }
    const lines=(crlf?text.replace(/\r\n/g,"\n"):text).split("\n"),slides=[];
    if(lines.length>LIMIT.slides*(1+LIMIT.body))nope("Outline exceeds the total slide/paragraph limit.");
    let slide=null;
    for(const line of lines){
        if(line.startsWith("# ")){
            const title=line.slice(2);
            if(!/[^\s\p{Cf}]/u.test(title)||title.length>LIMIT.title)nope("Each # title must be nonblank and at most 60 characters.");
            if(slides.length>=LIMIT.slides)nope("Outline exceeds 12 slides.");
            slide={title,body:[]};slides.push(slide);
        }else{
            // Only a single ASCII # followed by exactly one marker space
            // opens a slide. A malformed single # is not silently body text.
            if(/^#(?:$|[^# ])/u.test(line))nope("Malformed slide heading. Start each slide with # followed by a space and title.");
            if(!slide)nope("The first line must be # Title; no preamble before a slide.");
            if(slide.body.length>=LIMIT.body||line.length>LIMIT.line)nope("Each slide supports at most six body paragraphs of 72 characters each, including blank lines.");
            slide.body.push(line);
        }
    }
    if(!slides.length)nope("The first line must be # Title.");
    return {slides,bom,lineEnding,finalNewline};
}
const esc=v=>v.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;");
const NS='xmlns:p="'+P+'" xmlns:a="'+A+'" xmlns:r="'+O+'"';
const GR='<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>';
const CLR='<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>';
const MAP='<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>';
const FONT='<a:latin typeface="Arial"/><a:ea typeface="Arial"/><a:cs typeface="Arial"/>';
function rel(entries){return '<Relationships xmlns="'+R+'">'+entries.map(([i,t,d])=>'<Relationship Id="'+i+'" Type="'+O+'/'+t+'" Target="'+d+'"/>').join("")+'</Relationships>';}
function para(text,size,bold,color){
    const props='lang="en-US" sz="'+size+'" b="'+(bold?1:0)+'"',format='<a:solidFill><a:srgbClr val="'+color+'"/></a:solidFill>'+FONT;
    return '<a:p><a:pPr algn="l"><a:lnSpc><a:spcPct val="100000"/></a:lnSpc><a:spcAft><a:spcPts val="300"/></a:spcAft><a:buNone/></a:pPr>'+
        (text?'<a:r><a:rPr '+props+'>'+format+'</a:rPr><a:t xml:space="preserve">'+esc(text)+'</a:t></a:r>':"")+'<a:endParaRPr '+props+'>'+format+'</a:endParaRPr></a:p>';
}
function box(i,name,[x,y,w,h],paras,size,bold,color){
    return '<p:sp><p:nvSpPr><p:cNvPr id="'+i+'" name="'+name+'"/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr><p:spPr><a:xfrm><a:off x="'+x+'" y="'+y+'"/><a:ext cx="'+w+'" cy="'+h+'"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></p:spPr><p:txBody><a:bodyPr wrap="square" anchor="t" lIns="91440" rIns="91440" tIns="45720" bIns="45720"><a:noAutofit/></a:bodyPr><a:lstStyle/>'+
        paras.map(t=>para(t,size,bold,color)).join("")+'</p:txBody></p:sp>';
}
function theme(){
    const colors={dk1:"172139",lt1:"FFFFFF",dk2:"344054",lt2:"F1F4F8",accent1:"2365A8",accent2:"0F766E",accent3:"B45309",accent4:"7C3AED",accent5:"B42318",accent6:"526078",hlink:"2365A8",folHlink:"7C3AED"};
    const fill='<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>';
    return '<a:theme xmlns:a="'+A+'" name="Plain"><a:themeElements><a:clrScheme name="Plain">'+Object.entries(colors).map(([k,v])=>'<a:'+k+'><a:srgbClr val="'+v+'"/></a:'+k+'>').join("")+
        '</a:clrScheme><a:fontScheme name="Plain"><a:majorFont>'+FONT+'</a:majorFont><a:minorFont>'+FONT+'</a:minorFont></a:fontScheme><a:fmtScheme name="Plain"><a:fillStyleLst>'+fill.repeat(3)+'</a:fillStyleLst><a:lnStyleLst>'+
        [9525,25400,38100].map(w=>'<a:ln w="'+w+'">'+fill+'</a:ln>').join("")+'</a:lnStyleLst><a:effectStyleLst>'+'<a:effectStyle><a:effectLst/></a:effectStyle>'.repeat(3)+'</a:effectStyleLst><a:bgFillStyleLst>'+fill.repeat(3)+'</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>';
}
function makeDeck(slides){
    // Fixed minimal OPC graph, no external relations, template/master text,
    // notes, images, user attributes, metadata or active content. Dynamic
    // package identifiers are only bounded indexes; user text only in a:t.
    const members=[];let totalParts=0;
    const add=(name,xml)=>{const bytes=enc.encode(DECL+xml);totalParts+=bytes.byteLength;if(totalParts>LIMIT.out){bytes.fill(0);nope("Generated presentation exceeds 512 KiB.");}members.push([name,bytes]);};
    try{
        const indexes=slides.map((_,i)=>i+1);
        const overrides=[["ppt/presentation.xml","presentationml.presentation.main+xml"],["ppt/slideMasters/slideMaster1.xml","presentationml.slideMaster+xml"],["ppt/slideLayouts/slideLayout1.xml","presentationml.slideLayout+xml"],["ppt/theme/theme1.xml","theme+xml"],
            ...indexes.map(i=>["ppt/slides/slide"+i+".xml","presentationml.slide+xml"])];
        add("[Content_Types].xml",'<Types xmlns="'+C+'"><Default Extension="rels" ContentType="'+relsMime+'"/><Default Extension="xml" ContentType="application/xml"/>'+overrides.map(([n,t])=>'<Override PartName="/'+n+'" ContentType="'+ct+t+'"/>').join("")+'</Types>');
        add("_rels/.rels",rel([["rId1","officeDocument","ppt/presentation.xml"]]));
        add("ppt/presentation.xml",'<p:presentation '+NS+'><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst><p:sldIdLst>'+indexes.map(i=>'<p:sldId id="'+(255+i)+'" r:id="rId'+(i+1)+'"/>').join("")+'</p:sldIdLst><p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>');
        add("ppt/_rels/presentation.xml.rels",rel([["rId1","slideMaster","slideMasters/slideMaster1.xml"],...indexes.map(i=>["rId"+(i+1),"slide","slides/slide"+i+".xml"])]));
        add("ppt/slideMasters/slideMaster1.xml",'<p:sldMaster '+NS+'><p:cSld name="Plain"><p:spTree>'+GR+'</p:spTree></p:cSld>'+CLR+'<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>');
        add("ppt/slideMasters/_rels/slideMaster1.xml.rels",rel([["rId1","slideLayout","../slideLayouts/slideLayout1.xml"],["rId2","theme","../theme/theme1.xml"]]));
        add("ppt/slideLayouts/slideLayout1.xml",'<p:sldLayout '+NS+' type="blank" preserve="1"><p:cSld name="Plain"><p:spTree>'+GR+'</p:spTree></p:cSld>'+MAP+'</p:sldLayout>');
        add("ppt/slideLayouts/_rels/slideLayout1.xml.rels",rel([["rId1","slideMaster","../slideMasters/slideMaster1.xml"]]));
        add("ppt/theme/theme1.xml",theme());
        for(const i of indexes){
            const s=slides[i-1],shapes=box(2,"Title",[365760,365760,11460480,1280160],[s.title],2600,true,"172139")+
                (s.body.length?box(3,"Body",[365760,1783080,11460480,4709160],s.body,1800,false,"344054"):"");
            add("ppt/slides/slide"+i+".xml",'<p:sld '+NS+'><p:cSld><p:spTree>'+GR+shapes+'</p:spTree></p:cSld>'+MAP+'</p:sld>');
            add("ppt/slides/_rels/slide"+i+".xml.rels",rel([["rId1","slideLayout","../slideLayouts/slideLayout1.xml"]]));
        }
        return zip(members);
    }finally{for(const [,bytes] of members)bytes.fill(0);}
}
function zip(members){
    let output=null;
    try{
        // Same bounded stored-ZIP32 pattern as the existing values-as-text
        // XLSX generator; reuse the unchanged PPTX reader's exact CRC32. No
        // arbitrary archive input, extra fields, descriptors or compression.
        const entries=members.map(([name,bytes])=>({name:enc.encode(name),bytes,crc:crc32(bytes),offset:0}));
        const localSize=entries.reduce((n,e)=>n+30+e.name.byteLength+e.bytes.byteLength,0),centralSize=entries.reduce((n,e)=>n+46+e.name.byteLength,0),total=localSize+centralSize+22;
        if(!Number.isSafeInteger(total)||total>LIMIT.out)nope("The generated PPTX exceeds the 512 KiB serialized limit.");
        output=new Uint8Array(total);const d=new DataView(output.buffer);let at=0;
        const u16=(p,n)=>d.setUint16(p,n,true),u32=(p,n)=>d.setUint32(p,n,true),put=(p,b)=>output.set(b,p);
        for(const e of entries){
            e.offset=at;u32(at,0x04034b50);u16(at+4,20);u16(at+6,0);u16(at+8,0);u16(at+10,0);u16(at+12,33);
            u32(at+14,e.crc);u32(at+18,e.bytes.byteLength);u32(at+22,e.bytes.byteLength);u16(at+26,e.name.byteLength);u16(at+28,0);
            put(at+30,e.name);put(at+30+e.name.byteLength,e.bytes);at+=30+e.name.byteLength+e.bytes.byteLength;
        }
        if(at!==localSize)nope("Generated ZIP local offsets did not match.");
        for(const e of entries){
            u32(at,0x02014b50);u16(at+4,20);u16(at+6,20);u16(at+8,0);u16(at+10,0);u16(at+12,0);u16(at+14,33);
            u32(at+16,e.crc);u32(at+20,e.bytes.byteLength);u32(at+24,e.bytes.byteLength);u16(at+28,e.name.byteLength);u16(at+30,0);u16(at+32,0);u16(at+34,0);u16(at+36,0);u32(at+38,0);u32(at+42,e.offset);
            put(at+46,e.name);at+=46+e.name.byteLength;
        }
        if(at!==localSize+centralSize||at+22!==total)nope("Generated ZIP central offsets did not match.");
        u32(at,0x06054b50);u16(at+4,0);u16(at+6,0);u16(at+8,entries.length);u16(at+10,entries.length);u32(at+12,centralSize);u32(at+16,localSize);u16(at+20,0);
        const result=output.buffer;output=null;return result;
    }finally{for(const [,bytes] of members)bytes.fill(0);if(output)output.fill(0);}
}
async function convert(buffer,type){
    if(!["txt","md"].includes(type))nope("Choose a TXT or Markdown outline.");
    let output=null,copy=null;
    try{
        const sourceSize=buffer.byteLength,sourceSha256=await sha(buffer),source=readOutline(buffer),slides=source.slides;
        output=makeDeck(slides);copy=output.slice(0);
        const checked=await extract(copy);
        const shapes=slides.reduce((n,s)=>n+(s.body.length?2:1),0),paragraphs=slides.reduce((n,s)=>n+1+s.body.length,0);
        if(checked.counts.slides!==slides.length||checked.counts.shapes!==shapes||checked.counts.paragraphs!==paragraphs||checked.counts.tables!==0||checked.counts.cells!==0||
           checked.slides.length!==slides.length||!checked.slides.every((s,i)=>s.index===i+1&&s.blocks.length===(slides[i].body.length?2:1)&&s.blocks[0].kind==="text"&&s.blocks[0].paragraphs.length===1&&s.blocks[0].paragraphs[0]===slides[i].title&&
             (!slides[i].body.length||s.blocks[1].kind==="text"&&s.blocks[1].paragraphs.length===slides[i].body.length&&s.blocks[1].paragraphs.every((v,j)=>v===slides[i].body[j]))))nope("Generated presentation did not preserve exact slide and paragraph text.");
        const outputSha256=await sha(output);
        const result={kind:"converted",verified:true,sourceType:type,sourceSize,sourceSha256,bom:source.bom,lineEnding:source.lineEnding,finalNewline:source.finalNewline,slides,shapes,paragraphs,output,outputSize:output.byteLength,outputSha256};
        output=null;return result;
    }finally{wipe(copy);wipe(output);}
}
// Replace the pinned reader handler synchronously before any message can
// dispatch. The new URL only accepts this exact generated-only operation.
self.onmessage=async event=>{
    const m=event.data,id=m?.id;
    if(!Number.isSafeInteger(id)||id<1){wipe(m?.buffer);return;}
    if(busy){wipe(m?.buffer);self.postMessage({id,ok:false,message:"A conversion is already running."});return;}
    busy=true;let result=null;
    try{
        if(m.action!=="convert"||Object.keys(m).sort().join(",")!=="action,buffer,id,type"||!(m.buffer instanceof ArrayBuffer)||m.buffer.byteLength<1||m.buffer.byteLength>LIMIT.source)nope("Unsupported outline conversion operation or source size.");
        result=await convert(m.buffer,m.type);self.postMessage({id,ok:true,...result},[result.output]);result=null;
    }catch(error){wipe(result?.output);self.postMessage({id,ok:false,message:String(error?.message||"Could not convert the selected outline.").slice(0,200)});}
    finally{wipe(m?.buffer);busy=false;}
};
})();
