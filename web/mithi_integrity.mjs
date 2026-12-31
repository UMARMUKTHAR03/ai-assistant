/* Pinned public Mithi runtime assets: no CacheStorage, remote text, arbitrary URL,
   unchecked response body or compressed payload. Applies to dedicated workers only.
   The server additionally verifies immutable byte snapshots for every request,
   including native module imports that bypass the Fetch JS wrapper. */
const assets=Object.freeze({"engine.mjs":{"bytes":20218,"sha256":"326b4010fb4bc529331050c1cdbc520541bb3dc62d34952d327c0ed007781197"},"espeak_g2p.mjs":{"bytes":1917,"sha256":"d3520c2814fcd2508cb6908ebf4e875537425f524ff490ceb3a9be229e01e76e"},"mithi_en.zip":{"bytes":1425823,"sha256":"a3d205b89d8ab5abaace1767b0c3fcd62ac2c031fe215f138e635c90c80f0cc9"},"mithi_py.zip":{"bytes":135234,"sha256":"31372ac7e714a9acc65cc2401cef6da96f0e8f8e78371bb41637c65e4479ef1b"},"onnx/decoder.onnx.gz":{"bytes":6915215,"decodedBytes":11111589,"decodedSha256":"6155694c40bf26599ef5dd645e824fc7944be6553b981864f4c0f5fdae4555fc","sha256":"79c4778baf7ba5fe7eb6e866302b7bd8ee40293e64d2816fa10ff107b3ae8d12"},"onnx/depth.bin.gz":{"bytes":615166,"decodedBytes":661124,"decodedSha256":"70376a487f170637c47d70c538079952735525269f5777e550b747cb1492e1a5","sha256":"1b0ed26b1077b841014246949f5aeae2b26cb72facf6a67f563585ca4e64b84b"},"onnx/depth.json":{"bytes":8596,"sha256":"b3bdd65a8544a6abb143df1013857df71dcaa89c0767620c591dbd8c6d22f337"},"onnx/files.json":{"bytes":233,"sha256":"9904a728352484b0331c346b7ecfc94f1d296bc596b1232868233ae61a1f60c3"},"onnx/mithi.json":{"bytes":5118,"sha256":"7d488d209a04528f19cd3e3d1dc410dcee12b87e8b9f37195415213c55836a59"},"onnx/old2new.npy.gz":{"bytes":247546,"decodedBytes":1600128,"decodedSha256":"5aafbba764e27ff63fad04dbb5a297cc00fb01cb63b29a0efcd4a532a8d3aa54","sha256":"6f4f5b925eecd742de74571f608ff9a3390c89cae0af30aa378190b04d317855"},"onnx/reader.onnx.gz":{"bytes":934318,"decodedBytes":1029260,"decodedSha256":"3470ae620ec7475d59f8a37b48b1d8504169f49ef94bcc5e2d592b76cdac595f","sha256":"bc7ecf52d343fb3a1fcc484c0124fd8de9cc4d49e44becf3c8d54c5b61680a17"},"onnx/spiece.model.gz":{"bytes":2238533,"decodedBytes":5646064,"decodedSha256":"3a1173c2b6e144a02c001e289a05b5dbefddf247c50d4dcf42633158b2968fcb","sha256":"9c56eb78e7e3e7a1a6e9158b201538adc01b8805ed8441b1abfe2943daa95081"},"onnx/voices.json":{"bytes":5373,"sha256":"5c7e1b11c6df8a28ef07040177d9213c16a2a46e2e5f4783c2175e54e7fc7090"},"onnx/word_encoder.onnx.gz":{"bytes":494120,"decodedBytes":940844,"decodedSha256":"acf63146cbfe43715a2dd871c4e8f90333dad17c9de40427b4f17f33a99f5c1a","sha256":"04ef0bb28cf4b7167e6df0d52285636ce296df4934de245b86c69bf3beb7cd64"},"onnx/writer_kv.onnx.gz":{"bytes":1168452,"decodedBytes":1289148,"decodedSha256":"a9556089134375be78b42b5b615638d12ccf389152e3310cf9cb57c54c4d303a","sha256":"df96fd864b7fb721538f5caf4d01c783e6d8e67e0ac2f120b0fc4af496b86229"},"onnx/writer_mem.onnx.gz":{"bytes":147445,"decodedBytes":159494,"decodedSha256":"0f0009d88b8dd21cbde445bd63308aa330326dcb10f29e4c8e6777bb859b0e89","sha256":"2e69eb098a6de135f2351459189183961f55d9b2e7fc6994a32972561bfc9767"},"pyodide/pyodide-lock.json":{"bytes":106335,"sha256":"cd50b49de944c579045e122fe8628b31f9ce446379f032f36c05e273d38766e0"},"pyodide/pyodide.asm.js":{"bytes":1229099,"sha256":"919560652ed3dad3707cb3a394785da1e046fb13dc0defa162058ff230cb7eed"},"pyodide/pyodide.asm.wasm":{"bytes":10088051,"sha256":"b7e66a19427a55010ac3367c1b6c64b893f9826f783412945fdf0c3337f3bc94"},"pyodide/pyodide.mjs":{"bytes":13779,"sha256":"7f24c6655a79eacf0061d3d4e6a60dc0b1938812d15c52d7ff8b37d9e0689e51"},"pyodide/python_stdlib.zip":{"bytes":2341872,"sha256":"72894522b791858b9d613ac786b951d8b5094035dcf376313ea24a466810f336"},"pyodide/regex-2024.4.16-cp312-cp312-pyodide_2024_0_wasm32.whl":{"bytes":894030,"sha256":"a7fc7d2a10de187ae4309b5280d372b24824ff64d43712dd1372a47e7113cfed"},"vendor/espeak/espeak-ng.data":{"bytes":1908951,"sha256":"ad1736596d8a9ca81bfbb3dc67b7132a284d6f86cfcef5a86c9a47463441c513"},"vendor/espeak/espeak-ng.js":{"bytes":833116,"sha256":"c5ee6ad2caa4d5b7510698a657abd8ff389ef8488ec584daded4527649f4daf6"},"vendor/ort/ort-wasm-simd-threaded.mjs":{"bytes":24618,"sha256":"745eb7c0ce6f18a6aa521971b2877babc7ffb27eecb58ab3bc6e5ef4692672e8"},"vendor/ort/ort-wasm-simd-threaded.wasm":{"bytes":11246032,"sha256":"207d02be4591c156b0a98f024f3d58005b5b04c92274d759fb390338c63559ea"},"vendor/ort/ort.wasm.min.mjs":{"bytes":48904,"sha256":"f53ed4792e758e7232f779d479eb8931b97ff3ab2e3b9a33ee00d1251ffdaad6"}});
const nativeFetch=globalThis.fetch.bind(globalThis);
const prefix=new URL("./",import.meta.url);
const hex=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),v=>v.toString(16).padStart(2,"0")).join("");
function spec(url){
    const resolved=new URL(url,location.href);
    if(resolved.origin!==prefix.origin || !resolved.pathname.startsWith(prefix.pathname) || resolved.search || resolved.hash || resolved.username || resolved.password) throw new Error("Voice asset URL not allowed");
    const key=resolved.pathname.slice(prefix.pathname.length);
    if(!Object.hasOwn(assets,key))throw new Error("Voice asset not pinned");
    return [resolved,assets[key]];
}
async function exactBytes(body,count,digest){
    if(!body || !Number.isSafeInteger(count)||count<1||count>32*1024*1024)throw new Error("Invalid voice asset bounds");
    const reader=body.getReader(),buf=new Uint8Array(count);let offset=0;
    try{
        while(true){const {done,value}=await reader.read();if(done)break;if(!(value instanceof Uint8Array)||value.length+offset>count)throw new Error("Voice asset exceeds lock size");buf.set(value,offset);offset+=value.length;}
    }finally{try{await reader.cancel()}catch{}reader.releaseLock();}
    if(offset!==count||await hex(buf)!==digest)throw new Error("Voice asset integrity mismatch");
    return buf;
}
async function readVerified(input,options={}){
    const request=input instanceof Request?input:null;
    if(String(options.method||request?.method||"GET").toUpperCase()!=="GET"||options.body||request?.body)throw new Error("Voice assets are read-only");
    const [url,item]=spec(request?.url||input);
    const response=await nativeFetch(url,{method:"GET",mode:"same-origin",credentials:"omit",cache:"no-store",redirect:"error",referrerPolicy:"no-referrer",signal:options.signal||request?.signal});
    if(!response.ok||response.redirected)throw new Error("Voice asset unavailable");
    const bytes=await exactBytes(response.body,item.bytes,item.sha256);
    const safe=new Response(bytes,{headers:{"Content-Type":response.headers.get("Content-Type")||"application/octet-stream","Content-Length":String(bytes.length),"Cache-Control":"no-store"}});
    return safe;
}
// The upstream initializer uses Promise.all for several large graphs. Serialize
// static reads within each dedicated worker, with a bounded pending queue;
// the decoder worker owns a separate queue. No retry of any speech operation.
let tail=Promise.resolve(),pending=0;
export function verifiedFetch(input,options={}){
    if(pending>=24)return Promise.reject(new Error("Voice asset queue full"));
    pending++;
    const job=tail.then(()=>readVerified(input,options));
    tail=job.catch(()=>{});
    return job.finally(()=>pending--);
}
// Wrap runtime library fetches as well (ORT WASM; Pyodide code wheel/data; eSpeak
// binary). Native ES module imports are independently checked by origin server.
globalThis.fetch=verifiedFetch;
export async function verifiedFile(url,onBytes){
    const [,item]=spec(url),response=await verifiedFetch(url);
    const body=response.body;
    const bytes=item.decodedBytes?await exactBytes(body.pipeThrough(new DecompressionStream("gzip")),item.decodedBytes,item.decodedSha256):new Uint8Array(await response.arrayBuffer());
    onBytes?.(item.bytes);
    return bytes;
}
