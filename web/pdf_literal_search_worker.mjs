/* Device-only, text-only PDF.js controller. No viewer, rendering, actions,
   scripts, form interaction, attachments, URL input or document networking. */
import * as pdf from './pdf.min.mjs';
const MAX_INPUT=5*1024*1024,MAX_PAGES=20,MAX_CHARS=16000,MAX_ITEMS=100000;
const RESOURCE_BYTES=1373399,RESOURCE_SHA='4e046c46814139f11d7a904987ce5ce424fa40bc46cb433cf5fb3f21b7155c45';
const RESOURCE_COUNT=178;
const root=new URL('./',import.meta.url);
const fail=code=>{throw new Error(code);};
const hex=buf=>Array.from(new Uint8Array(buf),x=>x.toString(16).padStart(2,'0')).join('');
let used=false;
async function resources(){
    // Fixed public bundle, never a path or parameter derived from the PDF.
    const response=await fetch(new URL('resources.bin',root),{credentials:'omit',mode:'same-origin',redirect:'error',referrerPolicy:'no-referrer'});
    if(!response.ok||response.redirected||!response.body)fail('resource');
    const reader=response.body.getReader(),out=new Uint8Array(RESOURCE_BYTES);let used=0;
    try{
        while(true){const r=await reader.read();if(r.done)break;
            if(!(r.value instanceof Uint8Array)||used+r.value.length>out.length)fail('resource');out.set(r.value,used);used+=r.value.length;}
    }finally{try{await reader.cancel();}catch{}reader.releaseLock();}
    if(used!==out.length||hex(await crypto.subtle.digest('SHA-256',out))!==RESOURCE_SHA)fail('resource');
    const headerSize=new DataView(out.buffer).getUint32(0,false);
    if(headerSize<1||headerSize>32000||headerSize+4>=used)fail('resource');
    const index=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(out.subarray(4,4+headerSize)));
    const entries=new Map(Object.entries(index));if(entries.size!==RESOURCE_COUNT)fail('resource');
    const data=out.subarray(4+headerSize);let offset=0;
    for(const [key,pair] of entries){
        if(!/^(?:cmaps\/[A-Za-z0-9_-]+\.bcmap|standard_fonts\/[A-Za-z0-9_-]+\.pfb)$/.test(key)||
           !Array.isArray(pair)||pair.length!==2||pair[0]!==offset||!Number.isSafeInteger(pair[1])||pair[1]<1||offset+pair[1]>data.length)fail('resource');
        offset+=pair[1];
    }
    if(offset!==data.length)fail('resource');
    let reads=0,resourceBytes=0;
    return class FixedBinaryDataFactory {
        static budgetExceeded=false;
        async fetch({kind,filename}){
            if(typeof filename!=='string'||filename.length>128)fail('resource');
            const dir=kind==='cMapUrl'?'cmaps/':kind==='standardFontDataUrl'?'standard_fonts/':null;
            const pair=dir&&entries.get(dir+filename);if(!pair)fail('resource');
            if(++reads>512||(resourceBytes+=pair[1])>8*1024*1024){FixedBinaryDataFactory.budgetExceeded=true;fail('resource');}
            return data.slice(pair[0],pair[0]+pair[1]);
        }
    };
}
function validContainer(data){
    if(data.byteLength<16||data.byteLength>MAX_INPUT)return false;
    const decoder=new TextDecoder('ascii');
    return /^%PDF-\d\.\d/.test(decoder.decode(data.subarray(0,10)))&&/%%EOF[\x00\t\n\f\r ]*$/.test(decoder.decode(data.subarray(Math.max(0,data.length-1024))));
}
// Separate structured literal-page result projection. Parsing, resources,
// text item filtering and old extraction budgets below are not expanded.
const enc=new TextEncoder();
function queryOK(s){
    if(typeof s!=="string"||s.length<1||s.length>160)return false;
    for(const ch of s){const n=ch.codePointAt(0);if(n<32||n>=127&&n<=159||n>=0xd800&&n<=0xdfff||n>=0xfdd0&&n<=0xfdef||(n&0xffff)>=0xfffe||n===0x2028||n===0x2029||n===34)return false;}
    return true;
}
function wellFormed(s){for(const ch of s){const n=ch.codePointAt(0);if(n>=0xd800&&n<=0xdfff)return false;}return true;}
const splitAt=(s,i)=>i>0&&i<s.length&&s.charCodeAt(i-1)>=0xd800&&s.charCodeAt(i-1)<=0xdbff&&s.charCodeAt(i)>=0xdc00&&s.charCodeAt(i)<=0xdfff;
function scanner(query){
    let total=0,units=0,bytes=0,searchedPages=0;const pages=[],hits=[];
    function accept(n,chunks,pageText){
        const text=chunks.join('');
        if(!wellFormed(text)||Boolean(text.trim())!==pageText||n!==pages.length+1)fail('unsupported');
        const size=enc.encode(text).byteLength;pages.push({page:n,utf16Units:text.length,utf8Bytes:size,hasText:pageText});
        if(!pageText)return;
        searchedPages++;units+=text.length;bytes+=size;
        let at=0;for(;;){
            const start=text.indexOf(query,at);if(start<0)break;
            const end=start+query.length;at=end;total++;
            if(hits.length<50){
                let a=Math.max(0,start-100),b=Math.min(text.length,end+100);
                if(splitAt(text,a))a++;if(splitAt(text,b))b--;
                if(splitAt(text,start)||splitAt(text,end))fail('unsupported');
                hits.push({record:n,location:{kind:"page",page:n},recordLength:text.length,start,end,snippetStart:a,snippetEnd:b,
                    before:text.slice(a,start),match:text.slice(start,end),after:text.slice(end,b)});
            }
        }
    }
    return {accept,finish(totalPages,budgetUnits){
        if(pages.length!==totalPages||!searchedPages||hits.length!==Math.min(total,50))fail('unsupported');
        return {corpus:{kind:"pages",records:totalPages,utf16Units:units,utf8Bytes:bytes,searchedPages,budgetUnits,pages},total,hits};
    }};
}
function result(payload){self.postMessage(payload);}
self.onmessage=async({data:message})=>{
    if(used)return;used=true;
    let task,port,worker,reply=false;
    const send=value=>{
        if(reply)return;reply=true;
        // The parent may immediately terminate this controller on receipt.
        // Release the actual nested parser first, not in a later microtask.
        try{port?.terminate();}catch{}try{worker?.destroy();}catch{}
        port=null;worker=null;result(value);self.close();
    };
    try{
        if(!message||Object.keys(message).sort().join(',')!=='action,buffer,id,query,type'||message.id!==1||message.action!=='search'||message.type!=='pdf'||
           !(message.buffer instanceof ArrayBuffer)||!queryOK(message.query))fail('range');
        const data=new Uint8Array(message.buffer);
        if(!validContainer(data))fail('not_pdf');
        const sourceSize=data.byteLength,sourceSha256=hex(await crypto.subtle.digest('SHA-256',data)),scan=scanner(message.query);
        const BinaryDataFactory=await resources();
        if(pdf.version!=='6.5.438')fail('resource');
        port=new Worker(new URL('pdf.worker.min.mjs',root),{type:'module'});
        port.addEventListener('error',()=>send({ok:false,code:'unsupported'}),{once:true});
        worker=new pdf.PDFWorker({port});
        // Only the in-memory document and fixed resource map. PDF scripting,
        // renderer, wasm/image decoders, XFA and font-face loading unused/off.
        task=pdf.getDocument({data,worker,enableXfa:false,disableFontFace:true,useSystemFonts:false,useWasm:false,
            disableWorkerRendering:true,isOffscreenCanvasSupported:false,isImageDecoderSupported:false,maxImageSize:0,
            disableRange:true,disableStream:true,disableAutoFetch:true,stopAtErrors:true,useWorkerFetch:false,BinaryDataFactory,
            cMapUrl:new URL('cmaps/',root).href,standardFontDataUrl:new URL('standard_fonts/',root).href});
        task.onPassword=()=>send({ok:false,code:'encrypted'});
        const doc=await task.promise;
        if((await doc.getPermissions())!==null)fail('encrypted');
        if(doc.isPureXfa||!Number.isSafeInteger(doc.numPages)||doc.numPages<1||doc.numPages>2000)fail('unsupported');
        // Whole-document only, never a partial page range or a second parse.
        if(doc.numPages>MAX_PAGES)fail('range');
        let tally=0,items=0,hasText=false,truncated=false,processed=0;
        for(let n=1;n<=doc.numPages;n++){
            const page=await doc.getPage(n);
            if(page.pageNumber!==n||!Array.isArray(page.view)||page.view.some(x=>!Number.isFinite(x)||Math.abs(x)>100000))fail('unsupported');
            const label=(n>1?'\n\n':'')+`[Page ${n}]\n`;
            if(tally+label.length+64>MAX_CHARS){truncated=true;page.cleanup();break;}
            // Reserve the exact old synthetic label budget, but never search it.
            tally+=label.length;const parts=[];
            const stream=page.streamTextContent({includeMarkedContent:false});const reader=stream.getReader();let pageText=false;
            try{
                loop:while(true){
                    const next=await reader.read();if(BinaryDataFactory.budgetExceeded)fail('unsupported');if(next.done)break;
                    if(!Array.isArray(next.value?.items))fail('unsupported');
                    for(const item of next.value.items){
                        if(++items>MAX_ITEMS)fail('unsupported');
                        if(typeof item.str!=='string')continue;
                        // Limit before copying/normalizing large chunks.
                        const remaining=MAX_CHARS-tally;
                        if(remaining<=0){truncated=true;break loop;}
                        const raw=item.str.slice(0,remaining);
                        const text=raw.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/g,'');
                        const suffix=item.hasEOL?'\n':'';
                        const chunk=(text+suffix).slice(0,remaining);
                        if(chunk.trim())pageText=hasText=true;
                        parts.push(chunk);tally+=chunk.length;
                        if(raw.length!==item.str.length||text.length+suffix.length>remaining||tally>=MAX_CHARS){truncated=true;break loop;}
                    }
                }
            }finally{try{await reader.cancel();}catch{}reader.releaseLock();page.cleanup();}
            if(!pageText&&!truncated){const msg='[No selectable text on this page.]';tally+=msg.length;if(tally>MAX_CHARS)fail('unsupported');}
            processed=n;
            if(truncated)break;
            scan.accept(n,parts,pageText);
        }
        if(BinaryDataFactory.budgetExceeded)fail('unsupported');
        if(truncated||processed!==doc.numPages||tally>MAX_CHARS)fail('unsupported');
        if(!hasText)fail('no_text');
        const dataResult={version:1,kind:'literal-search',verified:true,sourceType:'pdf',sourceSize,sourceSha256,query:message.query,...scan.finish(doc.numPages,tally)};
        if(enc.encode(JSON.stringify(dataResult)).byteLength>262144)fail('unsupported');
        send({id:1,ok:true,action:'search',data:dataResult});
    }catch(error){
        const code=['resource','range','not_pdf','unsupported','encrypted','no_text'].includes(error?.message)?error.message:
            error?.name==='PasswordException'?'encrypted':'unsupported';
        send({ok:false,code});
    }finally{
        if(!reply)send({ok:false,code:'unsupported'});
        if(message?.buffer instanceof ArrayBuffer&&message.buffer.byteLength)try{new Uint8Array(message.buffer).fill(0);}catch{}
    }
};
