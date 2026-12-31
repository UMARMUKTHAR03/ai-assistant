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
        if(!message||!(message.buffer instanceof ArrayBuffer)||!Number.isSafeInteger(message.start)||!Number.isSafeInteger(message.end)||
           message.start<1||message.end<message.start||message.end-message.start+1>MAX_PAGES||message.end>2000)fail('range');
        const data=new Uint8Array(message.buffer);
        if(!validContainer(data))fail('not_pdf');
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
        if(message.start>doc.numPages)fail('range');
        const last=Math.min(message.end,doc.numPages),parts=[];let tally=0,items=0,hasText=false,truncated=false,processed=message.start-1;
        for(let n=message.start;n<=last;n++){
            const page=await doc.getPage(n);
            if(!Array.isArray(page.view)||page.view.some(x=>!Number.isFinite(x)||Math.abs(x)>100000))fail('unsupported');
            const label=(parts.length?'\n\n':'')+`[Page ${n}]\n`;
            if(tally+label.length+64>MAX_CHARS){truncated=true;page.cleanup();break;}
            parts.push(label);tally+=label.length;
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
            if(!pageText&&!truncated){const msg='[No selectable text on this page.]';parts.push(msg);tally+=msg.length;}
            processed=n;
            if(truncated)break;
        }
        if(BinaryDataFactory.budgetExceeded)fail('unsupported');
        if(!hasText)fail('no_text');
        send({ok:true,text:parts.join('').trim(),total:doc.numPages,start:message.start,end:processed,truncated});
    }catch(error){
        const code=['resource','range','not_pdf','unsupported','encrypted','no_text'].includes(error?.message)?error.message:
            error?.name==='PasswordException'?'encrypted':'unsupported';
        send({ok:false,code});
    }finally{
        if(!reply)send({ok:false,code:'unsupported'});
    }
};
