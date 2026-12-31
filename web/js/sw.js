// Keep the existing offline navigation fallback. Never cache a navigation,
// workspace/auth response, chat, transcript or recording.
// TinyASR can retain exactly its public pinned worker bootstrap only when the
// user opts into keeping one model pack; digest and CSP checked on every reuse.
const ASR_WORKER="/tinyasr/worker.js",
      ASR_REV="c2e03f26442ab2e4b9e14c3919a85eede2f86d84",
      ASR_DIGEST="ca750cde7ceb6385a6c392335422cd6197585ca2186689be1eb9647464662d8b",
      ASR_CACHE="chattpg-tinyasr-worker-"+ASR_DIGEST;
const workerKey=()=>new Request(new URL(ASR_WORKER,self.location.origin),{credentials:"omit",referrerPolicy:"no-referrer"});
function workerResponse(bytes){
    return new Response(bytes,{headers:{
        "Content-Type":"text/javascript; charset=utf-8",
        "Content-Security-Policy":"default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'; script-src 'wasm-unsafe-eval'; worker-src 'none'; connect-src "+self.location.origin+"/tinyasr/assets/"+ASR_REV+"/",
        "Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Cross-Origin-Resource-Policy":"same-origin","Referrer-Policy":"no-referrer","Permissions-Policy":"microphone=(), camera=()"
    }});
}
async function verifiedWorker(response){
    if(!response?.ok||response.redirected||!response.body)throw Error("Worker unavailable");
    const reader=response.body.getReader(),buf=new Uint8Array(65536);let n=0;
    try{
        while(true){const r=await reader.read();if(r.done)break;if(!r.value?.length||n+r.value.length>buf.length)throw Error("Worker too large");buf.set(r.value,n);n+=r.value.length;}
    }finally{try{await reader.cancel();}catch{}reader.releaseLock();}
    const bytes=buf.slice(0,n),digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
    if(digest!==ASR_DIGEST)throw Error("Worker integrity mismatch");
    return workerResponse(bytes);
}
async function networkWorker(timeout){
    const ctrl=new AbortController(),tm=setTimeout(()=>ctrl.abort(),timeout);
    try{return await fetch(workerKey(),{method:"GET",mode:"same-origin",credentials:"omit",redirect:"error",referrerPolicy:"no-referrer",cache:"no-store",signal:ctrl.signal});}
    finally{clearTimeout(tm);}
}
// Retain and forget messages arrive in order from this controlled page. A
// forget immediately invalidates pending writes, then clears under the same
// lock the model cache uses. A stale retaining request may not recreate it.
let retentionRevision=0;
self.addEventListener("message",event=>{
    if(!event.source?.url||new URL(event.source.url).origin!==self.location.origin)return;
    if(event.data?.type==="chattpg:forget-asr-worker"){
        retentionRevision++;
        if(navigator.locks)event.waitUntil(navigator.locks.request("chattpg-tinyasr-pack",()=>caches.delete(ASR_CACHE)).catch(()=>{}));
        else event.waitUntil(caches.delete(ASR_CACHE).catch(()=>{}));
        return;
    }
    if(event.data?.type!=="chattpg:retain-asr-worker"||!event.ports?.[0])return;
    const port=event.ports[0],revision=retentionRevision;
    event.waitUntil((async()=>{
        try{
            if(!navigator.locks)throw Error("Safe cache lock unavailable");
            const ok=await navigator.locks.request("chattpg-tinyasr-pack",async()=>{
                if(revision!==retentionRevision)return false;
                const cache=await caches.open(ASR_CACHE),existing=await cache.match(workerKey());
                if(existing){try{await verifiedWorker(existing);return revision===retentionRevision;}catch{await cache.delete(workerKey());}}
                const response=await verifiedWorker(await networkWorker(5000));
                if(revision!==retentionRevision)return false;
                await cache.put(workerKey(),response);
                return revision===retentionRevision;
            });
            port.postMessage({ok});
        }catch{port.postMessage({ok:false});}finally{port.close();}
    })());
});
self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", event => {
    if(typeof handleInstalledVoice==="function"&&handleInstalledVoice(event))return;
    const url=new URL(event.request.url);
    if(event.request.method==="GET"&&event.request.destination==="worker"&&url.origin===self.location.origin&&url.pathname===ASR_WORKER&&!url.search){
        event.respondWith((async()=>{
            // Respect an explicit server failure/disable when online (no cached
            // bypass of a 403/404/429). Offline fallback only on network error.
            let online;
            try{online=await networkWorker(8000);}catch{}
            if(online){
                if(!online.ok)return online;
                try{return await verifiedWorker(online);}catch{return new Response("Worker integrity mismatch.",{status:503});}
            }
            try{
                const cache=await caches.open(ASR_CACHE),saved=await cache.match(workerKey());
                if(saved)return await verifiedWorker(saved);
            }catch{}
            return new Response("On-device speech worker unavailable.",{status:503});
        })());return;
    }
    if (event.request.mode !== "navigate" || url.pathname !== "/") return;
    event.respondWith(fetch(event.request).catch(() => new Response(
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>ChatTPG offline</title>' +
        '<style>body{color-scheme:light dark;background:Canvas;color:CanvasText;font:1rem system-ui;margin:12vh auto;padding:2rem;max-width:32rem}</style>' +
        "<h1>ChatTPG is offline</h1><p>Connect to the internet to open your workspace.</p><a href='/'>Try again</a>",
        {status:503, headers:{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store"}})));
});
