/* Shared only by isolated installer and same-origin service worker. */
const viGroupVersion=group=>VOICE_GROUP_VERSIONS[group];
const viName=group=>"chattpg-public-voice-v1-"+viGroupVersion(group)+"-"+group;
const viStage=(group,id)=>viName(group)+"-"+id;
const viId=id=>typeof id==="string"&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(id);
const viMarker=group=>new URL("/voice-install/marker/"+group,self.location.origin);
const viKey=path=>new Request(new URL(path,self.location.origin),{credentials:"omit",referrerPolicy:"no-referrer"});
const viLock="chattpg-public-voice-install-v1";
const viPaths=(group,pack)=>Object.entries(VOICE_MANIFEST.assets).filter(([path,data])=>
    data.group===group&&(group==="mithi"||!path.endsWith(".tzf.gz")||path.endsWith("/"+pack)));
const viValidPack=pack=>Object.values(VOICE_MANIFEST.languageToPack).includes(pack);
async function viRead(body,n,sha){
    if(!body||!Number.isSafeInteger(n)||n<1||n>50*1024*1024)throw Error("Voice asset size invalid");
    const out=new Uint8Array(n),r=body.getReader();let got=0;
    try{for(;;){const {done,value}=await r.read();if(done)break;if(!(value instanceof Uint8Array)||got+value.length>n)throw Error("Voice asset too large");out.set(value,got);got+=value.length;}}
    finally{try{await r.cancel();}catch{}r.releaseLock();}
    const digest=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",out)),b=>b.toString(16).padStart(2,"0")).join("");
    if(got!==n||digest!==sha)throw Error("Voice asset integrity mismatch");
    return out;
}
async function viMarkerValue(cache,group){
    const r=await cache.match(viMarker(group));if(!r||!r.ok||!r.body)return null;
    const reader=r.body.getReader(),out=new Uint8Array(512);let offset=0;
    try{while(true){const {done,value}=await reader.read();if(done)break;if(offset+value.length>out.length)return null;out.set(value,offset);offset+=value.length;}}
    finally{try{await reader.cancel();}catch{}reader.releaseLock();}
    let m;try{m=JSON.parse(new TextDecoder().decode(out.subarray(0,offset)));}catch{return null;}
    return m?.version===viGroupVersion(group)&&viId(m.id)&&(group==="asr"?viValidPack(m.pack):m.pack==="all")?m:null;
}

// A small active pointer is committed only after all bytes are verified and
// the originating UI grants a fresh session permit. The per-attempt cache
// cannot replace another tab's pack before that single commit.
async function viActive(group){
    const keys=await caches.keys();
    if(!keys.includes(viName(group)))return null;
    const index=await caches.open(viName(group)),marker=await viMarkerValue(index,group);
    if(!marker||!keys.includes(viStage(group,marker.id)))return null;
    const cache=await caches.open(viStage(group,marker.id)),inner=await viMarkerValue(cache,group);
    if(!inner||inner.id!==marker.id||inner.pack!==marker.pack)return null;
    return {cache,marker};
}
