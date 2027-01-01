/* Private deterministic local image edits. No source upload or model request. */
(()=>{
"use strict";
const URL_WORKER="/image-device/cc2de4624278/worker.js",MAX_INPUT=8*1024*1024,MAX_OUTPUT=8*1024*1024,MAX_SIDE=2048,JOB_MS=20000,SOURCE_MS=10000;
const mime={png:"image/png",jpeg:"image/jpeg",webp:"image/webp"};
const space=document.querySelector('#space-view'),chat=document.querySelector('.chat');
let activePanel=null;
const imageType=name=>({png:"png",jpg:"jpeg",jpeg:"jpeg",webp:"webp"})[String(name||'').split('.').pop().toLowerCase()]||null;
const imageName=name=>Boolean(/\.(png|jpe?g|webp)$/i.test(name||''));
const allowed=()=>Boolean(window.fileEditCopyAllowed?.())&&!workspaceSessionBlocked&&typeof Worker==="function"&&typeof OffscreenCanvas==="function"&&typeof createImageBitmap==="function";
const supported=f=>allowed()&&f&&imageName(f.name)&&(
    typeof f.id==="string"&&["uploaded","generated"].includes(f.source)||
    f.source==="message-image"&&Number.isSafeInteger(f.id)&&f.id>0&&Number.isSafeInteger(f.index)&&f.index>=0&&f.index<ATTACHMENT_LIMIT&&
    f.thread===activeThreadId&&savedRouteId(f.thread)&&!threadListData.find(c=>c.id===f.thread)?.locked&&!(routeConversationMeta?.id===f.thread&&routeConversationMeta.locked));
window.imageDeviceAllowed=allowed;window.imageDeviceSupported=supported;
const el=(tag,text,parent)=>{const e=document.createElement(tag);if(text!==null)e.textContent=text;parent?.append(e);return e;};
const button=(text,parent,click)=>{const b=el('button',text,parent);b.type='button';b.onclick=click;return b;};
const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('');
const validDigest=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const safeName=(name,type)=>(name.replace(/\.(png|jpe?g|webp)$/i,'').replace(/[\\/\x00-\x1f\x7f<>:"|?*]/g,'_').trim().slice(0,100)||'image')+' - edited.'+(type==='jpeg'?'jpg':type);
const fit=(w,h)=>{const r=Math.min(1,MAX_SIDE/w,MAX_SIDE/h);return [Math.max(1,Math.round(w*r)),Math.max(1,Math.round(h*r))];};
const message={invalid:"This image is malformed or uses an unsupported encoding.",size:"Choose a supported nonempty image up to 8 MiB.",dimensions:"Image exceeds 4096 pixels on a side or the 8-megapixel limit.",animated:"Animated or multi-picture images are not supported.",settings:"Check the crop coordinates, rotation and output dimensions.",encoder:"This browser cannot encode the requested format. Choose PNG or JPEG if available.",output:"Encoded image is outside the output limit. Choose a smaller size.",unavailable:"Native on-device image processing is unavailable in this browser."};

// Closed, whole-message grammar only. No LLM, tool inference from file bytes,
// partial instruction match, or interpretation of extra user text.
function intent(text){
    if(typeof text!=='string'||text.length>160||/[\r\n]/.test(text))return null;
    const t=text.trim().toLowerCase().replace(/^please +/,'').replace(/[.!]$/,'');
    let m;
    if((m=/^crop (?:this |the )?(?:image|photo) to (1:1|4:3|3:4|16:9|9:16|3:2|2:3)$/.exec(t)))return {aspect:m[1]};
    if((m=/^rotate (?:this |the )?(?:image|photo) (90|180|270) (?:degrees?)(?: (clockwise|counterclockwise|anticlockwise|counter-clockwise))?$/.exec(t)))return {rotate:m[2]&&m[2]!=='clockwise'?(360-Number(m[1]))%360:Number(m[1])};
    if((m=/^flip (?:this |the )?(?:image|photo) (horizontally|vertically)$/.exec(t)))return {[m[1]==='horizontally'?'flipX':'flipY']:true};
    if((m=/^resize (?:this |the )?(?:image|photo) to (\d{1,4})\s*[x×]\s*(\d{1,4})(?: pixels)?$/.exec(t)))return {width:Number(m[1]),height:Number(m[2])};
    if((m=/^convert (?:this |the )?(?:image|photo) to (png|jpg|jpeg|webp)$/.exec(t)))return {type:m[1]==='jpg'?'jpeg':m[1]};
    // Small exact Tamil equivalents, not general multilingual interpretation.
    if((m=/^இந்த (?:படத்தை|புகைப்படத்தை) (1:1|4:3|3:4|16:9|9:16|3:2|2:3) விகிதத்தில் வெட்டு$/.exec(t)))return {aspect:m[1]};
    if((m=/^இந்த (?:படத்தை|புகைப்படத்தை) (90|180|270) டிகிரி சுழற்று$/.exec(t)))return {rotate:Number(m[1])};
    if((m=/^இந்த (?:படத்தை|புகைப்படத்தை) (கிடைமட்டமாக|செங்குத்தாக) புரட்டு$/.exec(t)))return {[m[1]==='கிடைமட்டமாக'?'flipX':'flipY']:true};
    if((m=/^இந்த (?:படத்தை|புகைப்படத்தை) (\d{1,4})\s*[x×]\s*(\d{1,4}) அளவுக்கு மாற்று$/.exec(t)))return {width:Number(m[1]),height:Number(m[2])};
    if((m=/^இந்த (?:படத்தை|புகைப்படத்தை) (png|jpg|jpeg|webp) ஆக மாற்று$/.exec(t)))return {type:m[1]==='jpg'?'jpeg':m[1]};
    return null;
}
// These imperatives clearly request image manipulation but aren't the bounded
// grammar. Keep draft/files instead of silently uploading to a model/provider.
function editLike(text){
    if(/^இந்த (?:படத்தை|புகைப்படத்தை) .*(?:சுழற்று|வெட்டு|மாற்று|புரட்டு|திருத்து|நீக்கு|உருவாக்கு)(?:[.!?]?$|\s+)|^இந்த (?:படத்தின்|புகைப்படத்தின்) பின்னணியை (?:நீக்கு|மாற்று)(?:[.!?]?$|\s+)/u.test(String(text||'').trim()))return true;
    return /^(?:please\s+)?(?:(?:can|could|would) you\s+)?(?:(?:crop|resize|rotate|flip|convert|edit|retouch|enhance|restore|recolor|colourise|colorize|upscale|blur)\s+(?:(?:this|the|my|attached|an?)\s+)?(?:image|photo|picture|background|it)\b|(?:remove|replace|change)\s+(?:(?:this|the|my|attached)\s+)?(?:image|photo|picture|background|object|person)\b|(?:generate|create)\s+(?:an?\s+)?(?:image|photo|picture)\b|make\s+(?:(?:this|the|my|attached)\s+)?(?:image|photo|picture)\b|(?:remove|change|replace)\s+(?:(?:this|the|my)\s+)?background\b)/i.test(String(text||'').trim());
}
// Ordinary General keyless review is deliberately narrower than the
// pre-existing model-ready editor. Selection, recipient and actual route
// share the same pure request classification and workspace predicates.
const normalComposer=()=>activeThreadId!=="dot"&&!chat.hidden&&space.hidden&&!handleCallText&&!activeCall;
const idleComposer=()=>canStartWorkspaceCapture()&&!assistantPaused&&!readingFiles&&!composing&&!capture&&!input.disabled&&!input.readOnly&&!activeSendingTurn()&&!window.providerMutationBusy?.();
const keylessScope=()=>normalComposer()&&activeThreadId!=="__temp__"&&currentClockScope()&&!activeReplyQuote&&allowed()&&idleComposer();
const imageLike=f=>/\.(png|jpe?g|webp|gif|bmp|svg|heic|heif|avif)$/i.test(f?.name||"")||String(f?.type||"").startsWith("image/");
const deviceFile=f=>f instanceof File&&imageName(f.name)&&f.name.length<=160&&!/[\\/:\x00-\x1f\x7f-\x9f]/u.test(f.name)&&f.size>0&&f.size<=Math.min(MAX_INPUT,ATTACHMENT_UPLOAD_BYTES);
const singleDeviceFile=files=>Array.isArray(files)&&files.length===1&&deviceFile(files[0]);
window.keylessImageSelection=files=>!chatReady&&keylessScope()&&singleDeviceFile(files);
window.keylessImageSelectionIssue=files=>!chatReady&&keylessScope()&&Array.isArray(files)&&files.some(imageLike)&&!singleDeviceFile(files);
function routeDecision(raw,files){
    if(!normalComposer()||!Array.isArray(files)||typeof raw!=="string")return null;
    const plan=intent(raw);
    // Only a closed exact keyless command with no selected source may
    // request a local clarification; do not intercept ordinary ready Q&A.
    if(!files.length)return !chatReady&&plan&&keylessScope()?{kind:"missing"}:null;
    const imageFiles=files.filter(imageLike);
    if(!imageFiles.length||!plan&&!editLike(raw))return null;
    // Preserve existing explicit ordinary image-to-PDF generation.
    if(activeThreadId!=="__temp__"&&!plan&&files.length===1&&/^(?:please )?(?:convert|turn|save|export) (?:this |the )?(?:image|photo|picture) (?:to|into|as) (?:a )?pdf[.!]?$/i.test(raw.trim()))return null;
    if(activeThreadId==="__temp__"||!plan||files.length!==1||imageFiles.length!==1||!imageName(files[0].name)||activeReplyQuote||window.planForThisTurn?.()||window.studyForThisTurn?.()||!allowed())return {kind:"refuse"};
    if(!idleComposer()||!chatReady&&!keylessScope())return {kind:"blocked"};
    if(!chatReady&&!singleDeviceFile(files))return {kind:"refuse"};
    return {kind:"edit",plan};
}
window.imageDeviceDraftRoute=(raw,files)=>{
    const decision=routeDecision(raw,files);
    return decision&&decision.kind!=="blocked"&&(chatReady||keylessScope())?decision.kind:null;
};
window.routeDeviceImageEdit=(raw,files)=>{
    const decision=routeDecision(raw,files);
    if(!decision)return false;
    if(decision.kind==="missing"){
        showTurnStatus("Choose one PNG, JPEG or WebP image with Add photos & files, then send your edit request. No model or upload needed.",true);return true;
    }
    if(decision.kind==="refuse"){
        showTurnStatus("This image edit cannot be performed automatically on this device. Use + → Edit image on device for supported pixel edits. No file sent; your draft is retained.",true);return true;
    }
    if(decision.kind==="blocked"){
        showTurnStatus("Finish the current operation before editing. No file sent; your draft is retained.",true);return true;
    }
    if(!open(null,files[0],decision.plan))showTurnStatus("The image editor is unavailable. No file sent; your draft is retained.",true);
    return true;
};

function open(f=null,chosen=null,plan=null){
    const fromSpace=Boolean(space&&!space.hidden),fromChat=Boolean(chat&&!chat.hidden&&!fromSpace);
    if(!allowed()||(!fromChat&&!fromSpace)||activeThreadId==='__temp__'||f&&!supported(f)||chosen&&(!fromChat||!selectedFiles.includes(chosen)))return false;
    if(activePanel?.open)return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch;
    const startedKeyless=Boolean(chosen&&plan&&!chatReady);
    const startingDraft=input.value,startingFiles=[...selectedFiles];
    const d=el('dialog',null,document.body);d.className='ws-dialog image-device-dialog';d.setAttribute('aria-label','Edit image on device');activePanel=d;
    const header=el('header',null,d);el('strong','Edit image on device',header);const close=button('×',header,()=>d.close());close.setAttribute('aria-label','Close');
    el('p','Crop, rotate, flip, resize or convert using this device. This is not an AI or generative image editor. Your original is unchanged; no image is sent to a model.',d);
    el('small','Single-frame PNG, JPEG, WebP only. Up to 8 MiB, 4096 pixels per side and 8 megapixels. Export up to 2048 pixels per side. Original EXIF and other metadata/color profiles are removed. JPEG uses a white background for transparency.',d);
    if(f||chosen)el('p',(f||chosen).name,d);
    let picker=null;
    if(!f&&!chosen){const l=el('label','Choose image',d);picker=el('input',null,l);picker.type='file';picker.accept='.png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp';picker.setAttribute('aria-label','Choose image');}
    const status=el('p','Choose Open image to start.',d);status.setAttribute('role','status');status.setAttribute('aria-live','polite');
    const startBtn=button('Open image',d,()=>void load());startBtn.className='ws-primary';
    const editor=el('section',null,d);editor.hidden=true;editor.className='image-device-editor';
    const sizeLabel=el('strong','',editor);
    el('p','Drag on the source preview to crop, or enter exact pixel coordinates.',editor);
    const visual=el('div',null,editor);visual.className='image-device-visual';
    const sourceImage=el('img',null,visual);sourceImage.alt='Original image preview';sourceImage.draggable=false;
    const cropBox=el('div',null,visual);cropBox.className='image-device-crop';cropBox.setAttribute('aria-hidden','true');
    const cropControls=el('div',null,editor);cropControls.className='image-device-grid';
    function number(label,parent){const l=el('label',label,parent),c=el('input',null,l);c.type='number';c.step='1';c.min='0';c.setAttribute('aria-label',label);return c;}
    const x=number('Crop left',cropControls),y=number('Crop top',cropControls),cw=number('Crop width',cropControls),ch=number('Crop height',cropControls);cw.min=ch.min='1';
    function select(label,choices,parent){const l=el('label',label,parent),c=el('select',null,l);c.setAttribute('aria-label',label);for(const [value,name] of choices){const o=el('option',name,c);o.value=value;}return c;}
    const aspect=select('Crop aspect',[['custom','Custom or full'],...['1:1','4:3','3:4','16:9','9:16','3:2','2:3'].map(s=>[s,s])],editor);
    const resetCrop=button('Reset crop',editor,()=>{if(!busy&&info){aspect.value='custom';setCrop(0,0,info.w,info.h);}});
    const transform=el('div',null,editor);transform.className='image-device-grid';
    const rotation=select('Rotate clockwise',[[0,'0°'],[90,'90°'],[180,'180°'],[270,'270°']],transform);
    function checkbox(label,parent){const l=el('label',label,parent);l.className='image-device-check';const c=el('input',null,l);c.type='checkbox';c.setAttribute('aria-label',label);return c;}
    const flipX=checkbox('Flip horizontally',transform),flipY=checkbox('Flip vertically',transform);
    const output=el('div',null,editor);output.className='image-device-grid';
    const ow=number('Output width',output),oh=number('Output height',output);ow.min=oh.min='1';ow.max=oh.max=String(MAX_SIDE);
    const format=select('Export format',[['png','PNG'],['jpeg','JPEG'],['webp','WebP']],editor);
    el('small','Output dimensions are exact and may stretch the cropped image. Changing the crop or rotation resets the output size to fit the 2048-pixel limit.',editor);
    const previewBtn=button('Preview changes',editor,()=>void render());previewBtn.className='ws-primary';
    const resultPanel=el('section',null,d);resultPanel.hidden=true;resultPanel.className='image-device-result';
    const resultText=el('strong','',resultPanel),resultImage=el('img',null,resultPanel);resultImage.alt='Edited image preview';resultImage.draggable=false;
    const controls=el('nav',null,d);
    const download=button('Download edited copy',controls,()=>void finish(false));
    const add=button(chosen?'Replace selected image in draft':'Attach edited copy to draft',controls,()=>void finish(true));
    el('small',startedKeyless?'Download the reviewed copy without a model. Replace in draft requires a separate model-ready edit. The selected image and typed request stay unchanged.':chosen?'Replace changes only this selected attachment; your existing message text stays as-is. Change the edit request to your next question before sending.':'Attach adds only the reviewed new file to your draft. It does not send or upload it.',d);
    button('Cancel',controls,()=>d.close());
    const settings=[x,y,cw,ch,aspect,resetCrop,rotation,flipX,flipY,ow,oh,format,previewBtn];
    let busy=false,worker=null,pending=null,timer=0,id=0,closed=false,info=null,reviewed=null,source=null,sourceName='',sourceUrl='',resultUrl='',controller=new AbortController();
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&allowed()&&window.account===owner&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&
        activeThreadId!=='__temp__'&&(!startedKeyless||keylessScope()&&draftSame())&&(fromSpace?!space.hidden:!chat.hidden&&space.hidden);
    const visible=()=>current()&&!document.hidden;
    const draftSame=()=>input.value===startingDraft&&selectedFiles.length===startingFiles.length&&selectedFiles.every((v,i)=>v===startingFiles[i]);
    const canAdd=()=>!startedKeyless&&visible()&&canStartWorkspaceCapture()&&!assistantPaused&&chatReady&&!input.disabled&&!input.readOnly&&!readingFiles&&!composing&&!capture&&!activeCall&&!handleCallText&&!activeSendingTurn()&&(!chosen||draftSame());
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&(busy||info||reviewed)&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==='chattpg-workspace-changed'&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();};
    const watch=setInterval(()=>{retire();if(current()&&reviewed)add.disabled=busy||!canAdd()||reviewed.blob.size>ATTACHMENT_UPLOAD_BYTES;},200);
    window.addEventListener('threadchange',retire);window.addEventListener('workspacecontextchange',retire);window.addEventListener('storage',storage);window.addEventListener('pagehide',end);document.addEventListener('visibilitychange',hide);
    function kill(){clearTimeout(timer);timer=0;worker?.terminate();worker=null;if(pending){const reject=pending.reject;pending=null;reject(Error("Image processing stopped."));}}
    function clearResult(){reviewed=null;resultPanel.hidden=true;resultImage.removeAttribute('src');if(resultUrl)URL.revokeObjectURL(resultUrl);resultUrl='';}
    function reset(){kill();clearResult();info=null;source=null;sourceName='';editor.hidden=true;sourceImage.removeAttribute('src');if(sourceUrl)URL.revokeObjectURL(sourceUrl);sourceUrl='';}
    function cleanup(){if(closed)return;closed=true;clearInterval(watch);controller.abort();reset();if(picker)picker.value='';
        window.removeEventListener('threadchange',retire);window.removeEventListener('workspacecontextchange',retire);window.removeEventListener('storage',storage);window.removeEventListener('pagehide',end);document.removeEventListener('visibilitychange',hide);if(activePanel===d)activePanel=null;d.remove();}
    d.addEventListener('close',cleanup,{once:true}); // also catches Escape
    function state(v){busy=v;startBtn.disabled=v;if(picker)picker.disabled=v;for(const c of settings)c.disabled=v||!info;
        download.disabled=v||!reviewed;add.disabled=v||!reviewed||!canAdd()||reviewed.blob.size>ATTACHMENT_UPLOAD_BYTES;}
    function invalidate(){clearResult();if(!busy&&info){status.textContent='Settings changed. Preview the edited copy again.';state(false);}}
    function config(){return {x:Number(x.value),y:Number(y.value),w:Number(cw.value),h:Number(ch.value),rotate:Number(rotation.value),flipX:flipX.checked,flipY:flipY.checked,width:Number(ow.value),height:Number(oh.value),type:format.value};}
    function valid(c){return info&&[x,y,cw,ch,ow,oh].every(v=>v.value!==''&&v.validity.valid)&&[c.x,c.y,c.w,c.h,c.width,c.height].every(Number.isSafeInteger)&&c.x>=0&&c.y>=0&&c.w>=1&&c.h>=1&&c.x+c.w<=info.w&&c.y+c.h<=info.h&&c.width>=1&&c.height>=1&&c.width<=MAX_SIDE&&c.height<=MAX_SIDE&&[0,90,180,270].includes(c.rotate)&&mime[c.type];}
    function overlay(){
        if(!info)return;const c=config(),ok=[c.x,c.y,c.w,c.h].every(Number.isSafeInteger)&&c.x>=0&&c.y>=0&&c.w>0&&c.h>0&&c.x+c.w<=info.w&&c.y+c.h<=info.h;
        cropBox.hidden=!ok;if(!ok)return;
        cropBox.style.left=c.x/info.w*100+'%';cropBox.style.top=c.y/info.h*100+'%';cropBox.style.width=c.w/info.w*100+'%';cropBox.style.height=c.h/info.h*100+'%';
    }
    function sizeDefault(){const r=Number(rotation.value),w=Number(cw.value),h=Number(ch.value);if(w>=1&&h>=1&&w<=info.w&&h<=info.h){const dims=fit(r%180?h:w,r%180?w:h);ow.value=dims[0];oh.value=dims[1];}}
    function setCrop(a,b,w,h){x.value=a;y.value=b;cw.value=w;ch.value=h;sizeDefault();overlay();invalidate();}
    function applyAspect(){
        if(!info||aspect.value==='custom')return false;const [a,b]=aspect.value.split(':').map(Number),scale=Math.floor(Math.min(info.w/a,info.h/b));
        if(scale<1){aspect.value='custom';invalidate();status.textContent='The selected aspect does not fit this image. Choose another crop.';return false;}
        const w=a*scale,h=b*scale;setCrop(Math.floor((info.w-w)/2),Math.floor((info.h-h)/2),w,h);return true;
    }
    aspect.addEventListener('change',applyAspect);
    for(const c of [x,y,cw,ch])c.addEventListener('input',()=>{if(!busy){aspect.value='custom';sizeDefault();overlay();invalidate();}});
    rotation.addEventListener('change',()=>{if(!busy){sizeDefault();invalidate();}});
    for(const c of [flipX,flipY,ow,oh,format])c.addEventListener('input',()=>{if(!busy)invalidate();});
    let drag=null;
    function point(e){const r=sourceImage.getBoundingClientRect();return [Math.round(Math.max(0,Math.min(1,(e.clientX-r.left)/r.width))*info.w),Math.round(Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))*info.h)];}
    sourceImage.addEventListener('pointerdown',e=>{if(busy||!info||e.button!==0||!e.isPrimary)return;e.preventDefault();drag={id:e.pointerId,point:point(e)};sourceImage.setPointerCapture(e.pointerId);});
    sourceImage.addEventListener('pointermove',e=>{if(!drag||drag.id!==e.pointerId||busy||!info)return;const a=drag.point,b=point(e),w=Math.abs(a[0]-b[0]),h=Math.abs(a[1]-b[1]);if(w&&h){aspect.value='custom';setCrop(Math.min(a[0],b[0]),Math.min(a[1],b[1]),w,h);}});
    for(const k of ['pointerup','pointercancel','lostpointercapture'])sourceImage.addEventListener(k,e=>{if(drag?.id===e.pointerId)drag=null;});
    picker?.addEventListener('change',()=>{if(!busy){reset();status.textContent='Choose Open image to start.';state(false);}});
    async function boundedWorkspace(path,options){
        const abort=new AbortController();let expired=false;const stop=()=>abort.abort();controller.signal.addEventListener('abort',stop,{once:true});if(controller.signal.aborted)stop();
        const t=setTimeout(()=>{expired=true;abort.abort();},SOURCE_MS);
        try{return await request(path,{...options,signal:abort.signal});}
        catch(error){if(expired){const timeout=Error('Private image source check timed out. Try again.');timeout.code='image-timeout';throw timeout;}throw error;}
        finally{clearTimeout(t);controller.signal.removeEventListener('abort',stop);}
    }
    function readLocal(file){
        return new Promise((resolve,reject)=>{
            const reader=new FileReader();let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);controller.signal.removeEventListener('abort',stop);error?reject(error):resolve(value);};
            const stop=()=>{finish(Error('Image reading stopped.'));try{reader.abort();}catch{}};
            controller.signal.addEventListener('abort',stop,{once:true});
            if(controller.signal.aborted){stop();return;}
            timer=setTimeout(()=>{finish(Error('Reading the local image timed out. Choose it again.'));try{reader.abort();}catch{}},SOURCE_MS);
            reader.onload=()=>finish(null,reader.result);reader.onerror=()=>finish(Error('Could not read the selected image.'));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    async function saved(includeBytes){
        const ref={action:'image-device-source',id:f.id,source:f.source,includeBytes};
        if(f.source==='message-image')Object.assign(ref,{thread:f.thread,index:f.index,name:f.name});
        const response=await boundedWorkspace('/api/workspace',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(ref)});
        if(!visible())throw Error('Workspace changed.');
        if(!imageName(response.name)||!Number.isSafeInteger(response.size)||response.size<1||response.size>Math.min(MAX_INPUT,ATTACHMENT_UPLOAD_BYTES)||!validDigest(response.sha256))throw Error('The saved image is unavailable.');
        return response;
    }
    async function verifySource(forDraft){
        if(!visible()||!reviewed)return false;
        if(f){const c=await saved(false);if(!source||source.name!==c.name||source.size!==c.size||source.sha256!==c.sha256)throw Error('The original image changed. Open it again.');}
        else if(forDraft&&owner){const data=await boundedWorkspace('/api/session',{method:'GET',cache:'no-store'});if(data?.ok!==true)throw Error('Workspace could not be confirmed.');}
        return visible()&&reviewed&&(!forDraft||canAdd());
    }
    function job(kind,data,transfer=[]){
        return new Promise((resolve,reject)=>{
            if(pending)return reject(Error('Another image operation is running.'));
            try{if(!worker)worker=new Worker(URL_WORKER);}catch{return reject(Error(message.unavailable));}
            const jobId=++id;pending={reject};
            const finish=(error,value,fatal=false)=>{if(!pending||id!==jobId)return;clearTimeout(timer);timer=0;pending=null;if(fatal)kill();error?reject(error):resolve(value);};
            timer=setTimeout(()=>finish(Error('Image processing exceeded the time limit.'),null,true),JOB_MS);
            worker.onerror=()=>finish(Error(message.unavailable),null,true);worker.onmessageerror=()=>finish(Error(message.invalid),null,true);
            worker.onmessage=e=>{const v=e.data;if(!v||v.id!==jobId)return;
                if(v.ok!==true)return finish(Error(message[v.code]||message.invalid));
                const loading=kind==='load',expected=loading?'loaded':'rendered';
                if(v.kind!==expected||!Number.isSafeInteger(v.w)||!Number.isSafeInteger(v.h)||v.w<1||v.h<1||v.w>(loading?4096:MAX_SIDE)||v.h>(loading?4096:MAX_SIDE)||v.w*v.h>8*1024*1024||
                    !mime[v.type]||!(v.blob instanceof Blob)||v.blob.size<12||v.blob.size>MAX_OUTPUT||v.blob.type!==(loading?mime.png:mime[v.type])||
                    !loading&&(v.type!==data.type||v.w!==data.width||v.h!==data.height))return finish(Error(message.invalid),null,true);
                finish(null,v);
            };
            try{worker.postMessage({id:jobId,kind,...data},transfer);}catch{finish(Error(message.invalid),null,true);}
        });
    }
    async function load(){
        if(busy||!visible())return;
        const file=chosen||picker?.files?.[0];
        if(!f&&(!file||!imageName(file.name)||file.size<1||file.size>MAX_INPUT)){status.textContent=message.size;return;}
        reset();state(true);status.textContent=f?'Reading the selected saved image…':'Checking image header on this device…';
        let bytes;
        try{
            if(f){const data=await saved(true);if(!visible())return;
                if(typeof data.data!=='string'||data.data.length>Math.ceil(data.size/3)*4)throw Error('Invalid saved image response.');
                bytes=Uint8Array.from(atob(data.data),v=>v.charCodeAt(0)).buffer;
                if(bytes.byteLength!==data.size||await digest(bytes)!==data.sha256)throw Error('Saved image integrity mismatch.');
                if(!visible())return;source={name:data.name,size:data.size,sha256:data.sha256};sourceName=data.name;
            }else{bytes=await readLocal(file);sourceName=file.name;}
            if(!visible())return;
            const loaded=await job('load',{buffer:bytes,type:imageType(sourceName)},[bytes]);if(!visible())return;
            if(f){const check=await saved(false);if(!visible()||!source||source.name!==check.name||source.size!==check.size||source.sha256!==check.sha256)throw Error('The original image changed. Open it again.');}
            info=loaded;sourceUrl=URL.createObjectURL(loaded.blob);sourceImage.src=sourceUrl;
            editor.hidden=false;sizeLabel.textContent=loaded.w+' × '+loaded.h+' source pixels (orientation corrected)';
            x.max=String(loaded.w-1);y.max=String(loaded.h-1);cw.max=String(loaded.w);ch.max=String(loaded.h);
            rotation.value='0';flipX.checked=flipY.checked=false;format.value=loaded.type;aspect.value='custom';
            setCrop(0,0,loaded.w,loaded.h);
            status.textContent='Original checked. Set the changes and preview them.';
            if(plan){if(plan.aspect){aspect.value=plan.aspect;if(!applyAspect())return;}
                if(plan.rotate!==undefined){rotation.value=String(plan.rotate);sizeDefault();}
                if(plan.flipX)flipX.checked=true;if(plan.flipY)flipY.checked=true;
                if(plan.width!==undefined){ow.value=plan.width;oh.value=plan.height;}
                if(plan.type)format.value=plan.type;
                overlay();state(false);await render();}
        }catch(error){if(visible()){reset();status.textContent=(error.message||message.invalid)+' No image upload attempted.';}}
        finally{if(bytes?.byteLength)try{new Uint8Array(bytes).fill(0);}catch{}if(current())state(false);else retire();}
    }
    async function render(){
        if(busy||!visible()||!worker||!info)return;
        const cfg=config();if(!valid(cfg)){invalidate();status.textContent=message.settings;return;}
        clearResult();state(true);status.textContent='Rendering preview on this device…';
        try{
            const result=await job('render',cfg);if(!visible())return;
            if(JSON.stringify(config())!==JSON.stringify(cfg)){status.textContent='Settings changed. Preview again.';return;}
            reviewed={...result,config:JSON.stringify(cfg)};
            resultUrl=URL.createObjectURL(result.blob);resultImage.src=resultUrl;resultText.textContent=result.w+' × '+result.h+' · '+result.type.toUpperCase()+' · '+Math.ceil(result.blob.size/1024)+' KiB';
            resultPanel.hidden=false;status.textContent='Review the edited image. Nothing sent or saved.';
        }catch(error){if(visible()){if(!worker)reset();status.textContent=error.message+' No image upload attempted.';}}
        finally{if(current())state(false);else retire();}
    }
    async function finish(forDraft){
        if(busy||!visible()||!reviewed||forDraft&&!canAdd())return;
        const snapshot=reviewed;state(true);
        try{
            if(!await verifySource(forDraft)||!visible()||reviewed!==snapshot||forDraft&&!canAdd())return;
            if(JSON.stringify(config())!==snapshot.config){invalidate();status.textContent='Settings changed during validation. Preview again.';return;}
            const name=safeName(sourceName,snapshot.type);
            if(forDraft){
                const file=new File([snapshot.blob],name,{type:mime[snapshot.type]});
                const before=[...selectedFiles],next=chosen?before.map(v=>v===chosen?file:v):[...before,file];
                try{validateFiles(next);}catch(error){status.textContent=error.message+' Your existing draft is unchanged.';return;}
                if(!visible()||!canAdd())return;
                selectedFiles=next;renderAttachments();syncSendButton();d.close();if(fromSpace)closeSpaceView();input.focus();
                showTurnStatus('Edited copy attached to your draft only. Nothing uploaded. Review your message before sending.');
            }else{
                const link=el('a',null,d),url=URL.createObjectURL(snapshot.blob);link.href=url;link.download=name;link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
                status.textContent='Edited copy downloaded. Original unchanged; no image uploaded or sent to a model.';
            }
        }catch(error){if(visible()){if(error.code!=='image-timeout')reset();status.textContent=error.message;}}
        finally{if(current())state(false);}
    }
    state(false);d.showModal();(picker||startBtn).focus();
    if(chosen&&plan)void load();return true;
}
window.openImageDevice=open;
})();
