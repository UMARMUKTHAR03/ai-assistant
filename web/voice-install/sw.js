/* Installed public models only. Cached bytes are never trusted before exact hash. */
const viPolicy="default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'";
function viResponse(path,bytes){
    const ext=path.split(".").at(-1),type=ext==="js"||ext==="mjs"?"text/javascript; charset=utf-8":ext==="wasm"?"application/wasm":ext==="json"?"application/json":"application/octet-stream";
    let csp=viPolicy;
    if(path==="/voice-install/lid-worker.js")csp+="; script-src 'wasm-unsafe-eval'; worker-src 'none'; connect-src "+self.location.origin+"/voice-install/lid-assets/";
    if(path==="/voice-install/text-lid-worker.mjs"){const src=self.location.origin+"/voice-install/text-lid-assets/",core=src+"fasttext-core.mjs";csp+="; script-src "+core+" 'wasm-unsafe-eval'; worker-src "+core+"; connect-src "+src+"fasttext-core.wasm "+src+"lid.176.ftz "+src+"devanagari.json";}
    if(path==="/tinyasr/worker.js")csp+="; script-src 'wasm-unsafe-eval'; worker-src 'none'; connect-src "+self.location.origin+"/tinyasr/assets/"+VOICE_MANIFEST.revision+"/";
    if(path==="/mithi/worker.mjs"||path==="/mithi/decoder_worker.mjs"){const src=self.location.origin+"/mithi/";csp+="; script-src "+src+" 'wasm-unsafe-eval'; worker-src "+src+"; connect-src "+src;}
    return new Response(bytes,{headers:{"Content-Type":type,"Content-Length":String(bytes.length),"Cache-Control":"no-store","Content-Security-Policy":csp,"X-Content-Type-Options":"nosniff","Cross-Origin-Resource-Policy":"same-origin","Permissions-Policy":"microphone=(), camera=()","Referrer-Policy":"no-referrer"}});
}
// When connected, honor a deliberate operator disable before using retained
// public bytes. Only a genuinely offline browser can keep its open local
// page's installed model. Signed-in speech has its own stricter account checks.
async function viEnabledNow(){
    if(self.navigator.onLine===false)return true;
    const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),1500);
    try{
        const u=new URL("/voice-install/status",self.location.origin);
        const r=await fetch(u,{method:"GET",mode:"same-origin",credentials:"omit",cache:"no-store",redirect:"error",referrerPolicy:"no-referrer",signal:controller.signal});
        if(!r.ok||r.redirected||!r.body)return false;
        const reader=r.body.getReader(),buf=new Uint8Array(64);let n=0;
        try{while(true){const {done,value}=await reader.read();if(done)break;if(n+value.length>buf.length)return false;buf.set(value,n);n+=value.length;}}
        finally{try{await reader.cancel();}catch{}reader.releaseLock();}
        return n===64&&new TextDecoder().decode(buf)===VOICE_VERSION;
    }catch{return self.navigator.onLine===false;}
    finally{clearTimeout(timer);}
}
function handleInstalledVoice(event){
    const url=new URL(event.request.url),path=url.pathname,meta=VOICE_MANIFEST.assets[path];
    if(event.request.method!=="GET"||url.origin!==self.location.origin||url.search||!meta||path==="/tinyasr/catalog.json")return false;
    event.respondWith((async()=>{
        try{
            if(!await viEnabledNow())return new Response("Device voice disabled or unavailable.",{status:503});
            const active=await viActive(meta.group),cache=active?.cache,mark=active?.marker;
            if(!mark || (meta.group==="asr"&&path.endsWith(".tzf.gz")&&!path.endsWith("/"+mark.pack)))return new Response("Install the selected device voice pack first.",{status:404});
            const r=await cache.match(viKey(path));if(!r?.ok)throw Error();
            return viResponse(path,await viRead(r.body,meta.bytes,meta.sha256));
        }catch{return new Response("Device voice asset unavailable or integrity check failed.",{status:503});}
    })());
    return true;
}
self.addEventListener("message",event=>{
    if(event.data?.type!=="chattpg:publisher-status"||!event.ports?.[0]||!event.source?.url||new URL(event.source.url).origin!==self.location.origin)return;
    const port=event.ports[0];event.waitUntil((async()=>{
        const state={version:VOICE_VERSION,enabled:false,asr:null,mithi:null,lid:null,textLid:null};
        try{if(!await viEnabledNow())return;state.enabled=true;for(const group of ["asr","mithi","lid","textLid"]){const active=await viActive(group);state[group]=active?.marker.pack||null;}}
        catch{}finally{port.postMessage(state);port.close();}
    })());
});
