/* Public pinned publisher file installer. Never receives speech, keys, or account data. */
let used=false;
async function download(meta,signal){
    const url=new URL(meta.url,self.location.origin),hf=url.origin==="https://huggingface.co";
    const r=await fetch(url,{mode:url.origin===self.location.origin?"same-origin":"cors",credentials:"omit",referrerPolicy:"no-referrer",redirect:hf?"follow":"error",cache:"no-store",signal});
    const final=new URL(r.url);
    // Git-stored HF files resolve via a same-origin immutable cache path,
    // while large Xet files redirect to the verified CDN host. Both are
    // explicitly allowlisted by the install worker's CSP. A cache redirect
    // must still represent this exact repo, revision, and file.
    const path=url.pathname,cachePath="/api/resolve-cache/"+(path.startsWith("/spaces/")?"":"models/")+path.slice(1).replace("/resolve/","/");
    const knownHF=final.origin==="https://us.aws.cdn.hf.co" ||
        final.origin===url.origin&&decodeURIComponent(final.pathname)===decodeURIComponent(cachePath);
    if(!r.ok || (!r.redirected&&final.href!==url.href) ||
      (r.redirected&&(!hf||!knownHF||final.username||final.password||final.hash)))throw Error("Publisher unavailable or redirect denied");
    return viRead(r.body,meta.bytes,meta.sha256);
}
async function imported(file,group,pack,entries){
    // A package is just bounded concatenated pinned bytes, no arbitrary archive
    // extraction or filenames. User chooses it once via a normal file picker.
    const expected=entries.reduce((n,[,m])=>n+m.bytes,0);
    if(!(file instanceof File)||file.size!==expected)throw Error("Pack byte length does not match selection");
    let p=0;
    return async(meta)=>{const slice=file.slice(p,p+meta.bytes);p+=meta.bytes;return viRead(slice.stream(),meta.bytes,meta.sha256);};
}
async function reservePublisherDownload(){
    // Small best-effort per-browser budget. No silent retries; manual imports
    // and an already valid installation do not use this public download budget.
    const c=await caches.open("chattpg-public-install-attempts-v1"),key=new URL("/voice-install/public-attempts",self.location.origin),r=await c.match(key);
    let saved=[];const now=Date.now();
    if(r){
        const rd=r.body.getReader(),b=new Uint8Array(256);let n=0;
        try{while(true){const {done,value}=await rd.read();if(done)break;if(n+value.length>b.length)throw Error("Invalid install history");b.set(value,n);n+=value.length;}}
        finally{try{await rd.cancel();}catch{}rd.releaseLock();}
        saved=JSON.parse(new TextDecoder().decode(b.subarray(0,n)));
        if(!Array.isArray(saved)||saved.length>3||saved.some(x=>!Number.isSafeInteger(x)||x>now+60_000))throw Error("Invalid install history");
    }
    saved=saved.filter(x=>x>now-15*60_000);
    if(saved.length>=3)throw Error("Publisher install limit reached. Wait 15 minutes or import a verified pack.");
    await c.put(key,new Response(JSON.stringify([...saved,now])));
}
async function reuse(active,pack,entries){
    if(!active||active.marker.pack!==pack)return false;
    try{
        for(const [path,meta] of entries){const r=await active.cache.match(viKey(path));if(!r?.ok)return false;await viRead(r.body,meta.bytes,meta.sha256);}
        return true;
    }catch{return false;}
}
// Called under the cross-tab install lock; never remove unrelated groups,
 // the active index, or the committed stage. Only exact public cache names.
async function pruneGroup(group,keep){
    const name=viName(group),pattern=new RegExp("^chattpg-public-voice-v1-[0-9a-f]{64}-"+group+"(?:-[0-9a-f-]{36})?$");
    for(const old of await caches.keys())if(pattern.test(old)&&old!==name&&old!==keep)try{await caches.delete(old);}catch{}
}
let waitingPermit=null;
function askPermit(stage,signal){
    if(signal.aborted)throw Error("Installation stopped");
    if(waitingPermit)throw Error("Unexpected installation authorization");
    return new Promise((resolve,reject)=>{
        let done=false,timer;
        const cleanup=()=>{if(done)return false;done=true;clearTimeout(timer);signal.removeEventListener("abort",abort);waitingPermit=null;return true;};
        const abort=()=>{if(cleanup())reject(Error("Installation authorization cancelled"));};
        signal.addEventListener("abort",abort,{once:true});timer=setTimeout(abort,8000);
        waitingPermit={stage,release:()=>{if(cleanup())resolve();}};
        postMessage({type:"authorize",stage});
    });
}
async function install(m){
    if(used)throw Error("One explicit installation only");used=true;
    const group=m.group,pack=group==="mithi"||group==="lid"||group==="textLid"?"all":VOICE_MANIFEST.languageToPack[m.lang];
    if(!viId(m.id)||(!["asr","mithi","lid","textLid"].includes(group))||(group==="asr"&&!viValidPack(pack))||!navigator.locks||!self.caches)throw Error("Device pack installation unavailable");
    const entries=viPaths(group,pack);
    if(!entries.length||entries.length>50||entries.reduce((n,[,x])=>n+x.bytes,0)>50*1024*1024)throw Error("Pack exceeds bounded size");
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),210000);
    try{await navigator.locks.request(viLock,{signal:controller.signal},async()=>{
        const previous=await viActive(group);
        if(!m.file&&await reuse(previous,pack,entries)){await pruneGroup(group,viStage(group,previous.marker.id));return;}
        if(!m.file)await reservePublisherDownload();
        // Drop only orphaned attempts. The prior committed pack remains
        // untouched until the new pointer atomically replaces it.
        const name=viStage(group,m.id);
        for(const old of await caches.keys()){
            if(old.startsWith(viName(group)+"-")&&old!== (previous&&viStage(group,previous.marker.id)))await caches.delete(old);
        }
        const cache=await caches.open(name);let committed=false;
        try{
            const fetchBytes=m.file?await imported(m.file,group,pack,entries):meta=>download(meta,controller.signal);
            for(let i=0;i<entries.length;i++){
                if(controller.signal.aborted)throw Error("Installation cancelled");
                await askPermit(i,controller.signal);
                if(controller.signal.aborted)throw Error("Installation cancelled");
                const [path,meta]=entries[i],bytes=await fetchBytes(meta);
                await cache.put(viKey(path),new Response(bytes,{headers:{"Content-Type":"application/octet-stream","Cache-Control":"no-store"}}));
                postMessage({type:"progress",done:i+1,total:entries.length});
            }
            await askPermit("commit",controller.signal);
            if(controller.signal.aborted)throw Error("Installation cancelled");
            const marker=JSON.stringify({version:viGroupVersion(group),pack,id:m.id});
            await cache.put(viMarker(group),new Response(marker));
            const index=await caches.open(viName(group));
            await index.put(viMarker(group),new Response(marker));committed=true;
        }catch(e){if(!committed)await caches.delete(name);throw e;}
        // Pointer is already complete; cleanup failure can only leave public
        // orphan bytes, not break the active pack. Next install/purge removes them.
        if(previous&&previous.marker.id!==m.id)try{await caches.delete(viStage(group,previous.marker.id));}catch{}
        // A successful new version can reclaim its previous version's public
        // model caches. Never delete a competing same-version active pointer.
        await pruneGroup(group,name);
    });}finally{clearTimeout(timeout);}
    postMessage({type:"installed",group,pack});close();
}
onmessage=({data})=>{
    if(data?.type==="permit"){if(waitingPermit?.stage===data.stage)waitingPermit.release();return;}
    if(data?.type!=="install"||used)return;
    install(data).catch(e=>{const limited=e?.message==="Publisher install limit reached. Wait 15 minutes or import a verified pack.";postMessage({type:"failed",message:limited?e.message:"Model installation failed or was cancelled. No speech service was used. Retry only by choosing Install, or use an exact verified model pack."});close();});
};
