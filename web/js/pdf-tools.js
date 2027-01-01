/* Explicit private PDF text extraction. The workspace never receives a local
   source PDF, and an extracted result is never automatically sent or saved. */
(()=>{
"use strict";
const PREFIX="/pdf-device/6.5.438-5fe8d736c550-cae1f57642f8/",MAX_INPUT=5*1024*1024,MAX_TEXT=16000,MAX_PAGES=20,WORKER_MS=20000,SOURCE_MS=10000;
let activePanel=null;
const space=document.querySelector('#space-view'),chat=document.querySelector('.chat');
const allowed=()=>Boolean(window.fileEditCopyAllowed?.())&&!workspaceSessionBlocked;
const supported=f=>allowed()&&f&&typeof f.name==="string"&&/\.pdf$/i.test(f.name)&&typeof f.id==="string"&&["uploaded","generated"].includes(f.source);
window.pdfDeviceAllowed=allowed;window.pdfDeviceSupported=supported;
const el=(tag,text,parent)=>{const e=document.createElement(tag);if(text!==null)e.textContent=text;parent?.append(e);return e;};
const button=(text,parent,click)=>{const b=el('button',text,parent);b.type='button';b.onclick=click;return b;};
const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('');
const validDigest=s=>typeof s==='string'&&/^[a-f0-9]{64}$/.test(s);
const messages={resource:'The verified PDF tools are unavailable or incomplete. Try again when they are available.',not_pdf:'Choose a supported PDF with a valid header and end marker.',encrypted:'Encrypted or password-protected PDFs are not supported.',unsupported:'This PDF uses unsupported, malformed or excessively complex content. No text was returned.',no_text:'No selectable text found in this page range. Image-only/scanned PDFs need OCR, which is not available here.',range:'Choose a valid page range of up to 20 pages.'};
function safeName(name,ext){return (name.replace(/\.pdf$/i,'').replace(/[\\/\x00-\x1f\x7f<>:"|?*]/g,'_').trim().slice(0,100)||'document')+' - extracted text.'+ext;}
function markdown(text){return '# Extracted PDF text\n\n'+text.split(/\r?\n/).map(line=>'    '+line).join('\n')+'\n';}
function open(f=null){
    const fromSpace=Boolean(space&&!space.hidden),fromChat=Boolean(chat&&!chat.hidden&&!fromSpace);
    if(!allowed()||(!fromChat&&!fromSpace)||fromChat&&activeThreadId==='__temp__'||f&&!supported(f))return;
    if(activePanel?.open)return;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch;
    const d=el('dialog',null,document.body);d.className='ws-dialog file-edit-copy pdf-device-dialog';d.setAttribute('aria-label','Read PDF on device');activePanel=d;
    const heading=el('header',null,d);el('strong','Read PDF on device',heading);const x=button('×',heading,()=>d.close());x.setAttribute('aria-label','Close');
    el('p',f?'Extract text from the selected saved PDF on this device. The original will be read only after you choose Extract text.':'Choose a local PDF. Its bytes stay on this device. The first use loads the verified public PDF reading tools from ChatTPG.',d);
    el('small','Up to 5 MiB and 20 selected pages (16,000 text characters). Scanned/image-only pages require OCR; encrypted files are not supported. Formatting and reading order may differ from the PDF.',d);
    const notices=el('small','Open-source notices: ',d);
    for(const [name,path] of [['PDF.js','LICENSE'],['CMaps','cmaps/LICENSE'],['fonts','standard_fonts/LICENSE_FOXIT']]){
        const link=el('a',name,notices);link.href=PREFIX+path;link.target='_blank';link.rel='noopener noreferrer';notices.append(document.createTextNode(' '));
    }

    let picker=null;
    if(f)el('p',f.name,d);else{const l=el('label','Choose PDF',d);picker=el('input',null,l);picker.type='file';picker.accept='.pdf,application/pdf';picker.setAttribute('aria-label','Choose PDF');}
    const range=el('section',null,d);range.className='pdf-device-range';
    const rangeInput=(label,val)=>{const l=el('label',label,range),a=el('input',null,l);a.type='number';a.min=1;a.max=2000;a.step=1;a.value=val;a.setAttribute('aria-label',label);return a;};
    const start=rangeInput('From page',1),end=rangeInput('To page',20);
    const status=el('p','Nothing read yet.',d);status.setAttribute('role','status');status.setAttribute('aria-live','polite');
    const reviewLabel=el('label','Review extracted text (editable)',d);reviewLabel.hidden=true;
    const review=el('textarea',null,reviewLabel);review.setAttribute('aria-label','Review extracted text');review.maxLength=MAX_TEXT;review.rows=7;
    const controls=el('nav',null,d);
    let busy=false,ready=false,source=null,sourceName='',worker=null,workerReject=null,timer=0,controller=new AbortController(),closed=false;
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&allowed()&&window.account===owner&&workspaceSessionContext===context&&
        assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&
        (fromSpace?!space.hidden:!chat.hidden&&space.hidden&&activeThreadId!=='__temp__');
    const visible=()=>current()&&!document.hidden;
    const canAdd=()=>visible()&&activeThreadId!=='__temp__'&&canStartWorkspaceCapture()&&!assistantPaused&&chatReady&&!input.disabled&&!input.readOnly&&!readingFiles&&!composing&&!capture&&!activeCall&&!activeSendingTurn();
    const retire=()=>{if(d.open&&!current())d.close();};
    const retireVisibility=()=>{if(document.hidden&&(busy||ready)&&d.open)d.close();else retire();};
    const retireStorage=e=>{if(e.key==='chattpg-workspace-changed'&&d.open)d.close();};
    const retirePage=()=>{if(d.open)d.close();};
    const watch=setInterval(()=>{retire();if(ready&&current())add.disabled=busy||!canAdd()||!review.value.trim();},200);
    window.addEventListener('threadchange',retire);window.addEventListener('workspacecontextchange',retire);window.addEventListener('storage',retireStorage);window.addEventListener('pagehide',retirePage);document.addEventListener('visibilitychange',retireVisibility);
    const kill=()=>{clearTimeout(timer);timer=0;worker?.terminate();worker=null;if(workerReject){const reject=workerReject;workerReject=null;reject(Error('Extraction stopped.'));}};
    const reset=()=>{ready=false;source=null;sourceName='';review.value='';reviewLabel.hidden=true;};
    const cleanup=()=>{if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();reset();if(picker)picker.value='';
        window.removeEventListener('threadchange',retire);window.removeEventListener('workspacecontextchange',retire);window.removeEventListener('storage',retireStorage);window.removeEventListener('pagehide',retirePage);document.removeEventListener('visibilitychange',retireVisibility);if(activePanel===d)activePanel=null;d.remove();};
    d.addEventListener('close',cleanup,{once:true});
    const setBusy=value=>{busy=value;review.readOnly=value;extract.disabled=start.disabled=end.disabled=value;if(picker)picker.disabled=value;
        downloadTxt.disabled=downloadMd.disabled=value||!ready||!review.value.trim();add.disabled=value||!ready||!review.value.trim()||!canAdd();};
    const resetChoice=()=>{if(!busy){reset();status.textContent='Nothing read yet.';setBusy(false);}};
    for(const control of [start,end,picker].filter(Boolean))control.addEventListener('change',resetChoice);
    review.addEventListener('input',()=>{if(ready&&!busy)setBusy(false);});
    async function boundedWorkspace(path,options){
        const abort=new AbortController();let expired=false;
        const stop=()=>abort.abort();
        controller.signal.addEventListener('abort',stop,{once:true});if(controller.signal.aborted)stop();
        const t=setTimeout(()=>{expired=true;abort.abort();},SOURCE_MS);
        try{return await request(path,{...options,signal:abort.signal});}
        catch(error){if(expired){const timeout=Error('Private PDF source check timed out. Try again.');timeout.code='pdf-timeout';throw timeout;}throw error;}
        finally{clearTimeout(t);controller.signal.removeEventListener('abort',stop);}
    }
    async function saved(includeBytes){
        const response=await boundedWorkspace('/api/workspace',{method:'POST',headers:{'Content-Type':'application/json'},
            body:JSON.stringify({action:'pdf-device-source',id:f.id,source:f.source,includeBytes})});
        if(!visible())throw Error('Workspace changed.');
        const cap=Math.min(MAX_INPUT,ATTACHMENT_UPLOAD_BYTES);
        if(typeof response.name!=='string'||!/\.pdf$/i.test(response.name)||!Number.isSafeInteger(response.size)||response.size<1||response.size>cap||!validDigest(response.sha256))throw Error('The saved PDF is unavailable.');
        return response;
    }
    async function verifySource(forDraft=false){
        if(!visible()||!ready)return false;
        if(f){const check=await saved(false);if(!source||source.name!==check.name||source.size!==check.size||source.sha256!==check.sha256)throw Error('The original PDF changed. Extract again.');}
        else if(forDraft&&owner){const data=await boundedWorkspace('/api/session',{method:'GET',cache:'no-store'});if(data?.ok!==true)throw Error('Workspace could not be confirmed.');}
        return visible()&&ready&&(!forDraft||canAdd());
    }
    function extractWorker(buffer,first,last){
        return new Promise((resolve,reject)=>{
            const finish=(error,value)=>{if(!workerReject)return;clearTimeout(timer);timer=0;workerReject=null;worker?.terminate();worker=null;error?reject(error):resolve(value);};
            try{worker=new Worker(PREFIX+'extract-worker.mjs',{type:'module'});}catch{return reject(Error(messages.resource));}
            workerReject=reject;timer=setTimeout(()=>finish(Error('PDF extraction exceeded the time limit. Choose fewer pages or try again.')),WORKER_MS);
            worker.onerror=()=>finish(Error(messages.resource));worker.onmessageerror=()=>finish(Error(messages.unsupported));
            worker.onmessage=e=>{const v=e.data;if(!v||v.ok!==true)return finish(Error(messages[v?.code]||messages.unsupported));
                if(typeof v.text!=='string'||!v.text.trim()||v.text.length>MAX_TEXT||v.start!==first||!Number.isSafeInteger(v.end)||v.end<first||v.end>last||!Number.isSafeInteger(v.total)||v.total<v.end||v.total>2000||typeof v.truncated!=='boolean')return finish(Error(messages.unsupported));finish(null,v);};
            try{worker.postMessage({buffer,start:first,end:last},[buffer]);}catch{finish(Error(messages.unsupported));}
        });
    }
    const extract=button('Extract text',controls,async()=>{
        if(busy||!visible())return;
        const a=Number(start.value),b=Number(end.value),selected=picker?.files?.[0];
        if(!Number.isSafeInteger(a)||!Number.isSafeInteger(b)||a<1||b<a||b-a+1>MAX_PAGES||b>2000){status.textContent=messages.range;return;}
        if(!f&&(!selected||!/\.pdf$/i.test(selected.name)||selected.size<1||selected.size>MAX_INPUT)){status.textContent='Choose a nonempty PDF up to 5 MiB.';return;}
        reset();setBusy(true);status.textContent=f?'Reading selected private PDF…':'Preparing local PDF…';
        let buffer;
        try{
            if(f){const data=await saved(true);if(!visible())return;
                if(typeof data.data!=='string'||data.data.length>Math.ceil(data.size/3)*4)throw Error('Invalid saved PDF response.');
                buffer=Uint8Array.from(atob(data.data),x=>x.charCodeAt(0)).buffer;
                if(buffer.byteLength!==data.size||await digest(buffer)!==data.sha256)throw Error('Saved PDF integrity mismatch.');
                if(!visible())return;source={name:data.name,size:data.size,sha256:data.sha256};sourceName=data.name;
            }else{buffer=await selected.arrayBuffer();sourceName=selected.name;}
            if(!visible())return;
            status.textContent='Reading text on this device…';
            const result=await extractWorker(buffer,a,b);if(!visible())return;
            // Revalidate saved source even after worker completion, before showing it.
            if(f){const data=await saved(false);if(!visible()||!source||data.sha256!==source.sha256||data.name!==source.name||data.size!==source.size)throw Error('The original PDF changed. Extract again.');}
            review.value=result.text;reviewLabel.hidden=false;ready=true;status.textContent=`Pages ${result.start}–${result.end} of ${result.total}. ${result.truncated?'Text limit reached. Choose a shorter range if needed. ':''}Review the text. Nothing sent or saved.`;review.focus();
        }catch(error){if(visible()){reset();status.textContent=(error?.message||messages.unsupported)+' No server PDF extraction attempted.';}}
        finally{if(buffer?.byteLength)try{new Uint8Array(buffer).fill(0);}catch{}if(current())setBusy(false);else retire();}
    });extract.classList.add('ws-primary');
    function exportFile(ext){return async()=>{
        if(busy||!ready||!visible()||!review.value.trim())return;
        const reviewed=review.value;setBusy(true);try{
            const verified=await verifySource();
            if(!verified||!visible()||!ready)return;
            if(review.value!==reviewed){status.textContent='Review changed during validation. Review and click again.';return;}
            const text=ext==='md'?markdown(reviewed):reviewed;
            const url=URL.createObjectURL(new Blob([text],{type:ext==='md'?'text/markdown;charset=utf-8':'text/plain;charset=utf-8'}));
            const a=el('a',null,d);a.href=url;a.download=safeName(sourceName,ext);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
            status.textContent='Reviewed text downloaded. Original unchanged; nothing sent to a model.';
        }catch(error){if(visible()){if(error.code!=='pdf-timeout')reset();status.textContent=error.message;}}finally{if(current())setBusy(false);}
    };}
    const downloadTxt=button('Download TXT',controls,exportFile('txt')),downloadMd=button('Download Markdown',controls,exportFile('md'));
    const add=button('Add reviewed text to chat draft',controls,async()=>{
        if(busy||!ready||!review.value.trim()||!canAdd())return;
        const reviewed=review.value;setBusy(true);try{
            const verified=await verifySource(true);
            if(!verified||!visible()||!ready||!canAdd())return;
            if(review.value!==reviewed){status.textContent='Review changed during validation. Review and click again.';return;}
            const before=input.value,text=reviewed.trim(),next=before+(before&&!before.endsWith('\n')?'\n':'')+text;
            if(next.length>input.maxLength){status.textContent='Make room in the draft first. Your existing draft is unchanged.';return;}
            // Explicit user action only. Same captured thread and owner, no send.
            input.value=next;input.dispatchEvent(new Event('input',{bubbles:true}));d.close();if(fromSpace)closeSpaceView();input.focus();
        }catch(error){if(visible()){if(error.code!=='pdf-timeout')reset();status.textContent=error.message;}}finally{if(current())setBusy(false);}
    });
    button('Cancel',controls,()=>d.close());
    downloadTxt.disabled=downloadMd.disabled=add.disabled=true;add.hidden=thread==='__temp__';
    d.showModal();(picker||start).focus();
}
window.openPdfDevice=open;
})();
