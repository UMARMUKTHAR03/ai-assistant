'use strict';
const pins={
 'tinyasr.wasm':[885977,885977,'feaf674f85b66ff80243397f3c10f103d5eef92ffae277490601ea45af2eb0e7'],
 'tinylid.bin.gz':[3878012,4443098,'3c5a84e8ef21c8245f07a9fe1f3ea2c0bf1366b2a2db7ecc26668d491ecf8e79'],
 'silero_vad.onnx.gz':[1936861,2204103,'4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13']
};
async function read(body,exact){
 if(!body)throw Error('missing body');
 const out=new Uint8Array(exact),r=body.getReader();let n=0;
 try{while(true){const x=await r.read();if(x.done)break;if(n+x.value.length>exact)throw Error('size exceeded');out.set(x.value,n);n+=x.value.length}}
 finally{await r.cancel().catch(()=>{});r.releaseLock()}
 if(n!==exact)throw Error('size mismatch');
 return out;
}
async function asset(name){
 const [n,raw,sha]=pins[name],r=await fetch('/voice-install/lid-assets/'+name,{credentials:'omit',redirect:'error',cache:'no-store',referrerPolicy:'no-referrer'});
 if(!r.ok||r.redirected)throw Error('asset unavailable');
 const b=await read(r.body,n),h=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('');
 if(h!==sha)throw Error('integrity failure');
 return name.endsWith('.gz')?read(new Blob([b]).stream().pipeThrough(new DecompressionStream('gzip')),raw):b;
}
let e,h,n,langs,peak=0,initialized=false,running=false,predictions=0;
const check=()=>{peak=Math.max(peak,e.memory.buffer.byteLength);if(peak>64*1024*1024)throw Error('memory cap')};
function copy(buf){const a=e.tinylid_alloc(buf.length);if(!a)throw Error('allocation unavailable');new Uint8Array(e.memory.buffer,a,buf.length).set(buf);check();return a;}
async function init(){
 const t=performance.now();let [wasm,lid,vad]=await Promise.all(Object.keys(pins).map(asset));
 e=(await WebAssembly.instantiate(wasm,{env:{now:()=>performance.now()/1000}})).instance.exports;
 let m=copy(lid),v=copy(vad);
 try{h=e.tinylid_load(m,lid.length);if(!h||e.tinylid_set_vad(h,v,vad.length)!==0)throw Error('could not load');}
 finally{e.tinylid_dealloc(m,lid.length);e.tinylid_dealloc(v,vad.length);}
 n=e.tinylid_num_languages(h);langs=[];
 if(n!==79)throw Error('class count');
 for(let i=0;i<n;i++){const p=e.tinylid_language(h,i),b=new Uint8Array(e.memory.buffer,p,64),zero=b.indexOf(0);if(zero<1)throw Error('bad class');langs.push(new TextDecoder().decode(b.slice(0,zero)))}
 check();return {classes:langs.length,ms:performance.now()-t,memory:peak};
}
function voiced(x){
 if(!(x instanceof Float32Array)||x.length>12*16000||x.some(v=>!Number.isFinite(v)||Math.abs(v)>1.01))throw Error('bad input');
 let a=e.tinylid_alloc(x.length*4),b=e.tinylid_alloc(x.length*4);
 try{new Float32Array(e.memory.buffer,a,x.length).set(x);const r=Number(e.tinylid_speech(h,a,x.length,b));if(r<0||r>x.length)throw Error('invalid VAD');check();return new Float32Array(e.memory.buffer,b,r).slice();}
 finally{e.tinylid_dealloc(a,x.length*4);e.tinylid_dealloc(b,x.length*4);}
}
function detect(x){
 if(x.length<0.25*16000)return null;
 const p=e.tinylid_alloc(x.length*4),o=e.tinylid_alloc(n*4),t=performance.now();
 try{new Float32Array(e.memory.buffer,p,x.length).set(x);if(e.tinylid_predict(h,p,x.length,16000,0,o)!==0)throw Error('prediction failed');const probs=new Float32Array(e.memory.buffer,o,n).slice();if(probs.some(q=>!Number.isFinite(q)||q<0||q>1))throw Error('bad score');check();return {sec:x.length/16000,ms:Math.round(performance.now()-t),top:[...probs].map((p,i)=>[langs[i],+p.toFixed(3)]).sort((a,b)=>b[1]-a[1]).slice(0,3)}}
 finally{e.tinylid_dealloc(p,x.length*4);e.tinylid_dealloc(o,n*4);}
}
onmessage=async ({data})=>{
 try{
  if(data?.op==='init'&&!initialized&&!running){running=true;const result=await init();initialized=true;running=false;postMessage({id:data.id,result});return}
  if(!initialized||!h||running||data?.op!=='predict'||++predictions>8||!Number.isSafeInteger(data.id))throw Error('bad operation');running=true;
  const a=voiced(data.pcm);
  const result=detect(a);
  running=false;
  postMessage({id:data.id,result:{voiced:a.length/16000,final:result,memory:peak}});
 }catch(e){postMessage({id:data?.id,error:'Private language detection unavailable.'});close()}
};
