/* Local text-language identification for Mithi. Public model files only.
   Code runs in a dedicated module worker; no network speech or text request. */
import createFastText from "/voice-install/text-lid-assets/fasttext-core.mjs";
const root="/voice-install/text-lid-assets/";
const pins=Object.freeze({
    "fasttext-core.wasm":[432293,"eaaba4481d3bc9763a82de0600da4b17c527ad9e247456986c805ae9ba40eb41"],
    "lid.176.ftz":[938013,"8f3472cfe8738a7b6099e8e999c3cbfae0dcd15696aac7d7738a8039db603e83"],
    "devanagari.json":[16072, "5e07da0e3431cfc1946656c02d942fe6c47f2f26b7922cbc90cd3a52ef1af8e6"]
});
const maxText=4000,maxMemory=96*1024*1024;
let used=false;
async function read(name){
    const [size,sha]=pins[name],controller=new AbortController(),timer=setTimeout(()=>controller.abort(),10000);
    let reader;
    try{
        const response=await fetch(root+name,{method:"GET",mode:"same-origin",credentials:"omit",cache:"no-store",redirect:"error",referrerPolicy:"no-referrer",signal:controller.signal});
        if(!response.ok||response.redirected||!response.body)throw Error("Asset unavailable");
        reader=response.body.getReader();const bytes=new Uint8Array(size);let count=0;
        while(true){const {done,value}=await reader.read();if(done)break;if(!(value instanceof Uint8Array)||count+value.length>size)throw Error("Asset body too large");bytes.set(value,count);count+=value.length;}
        const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
        if(count!==size||hash!==sha)throw Error("Asset integrity mismatch");
        return bytes;
    }finally{clearTimeout(timer);if(reader){try{await reader.cancel();}catch{}reader.releaseLock();}}
}
const scripts=Object.freeze({
    en:/\p{Script=Latin}/u,hi:/\p{Script=Devanagari}/u,mr:/\p{Script=Devanagari}/u,bn:/\p{Script=Bengali}/u,
    gu:/\p{Script=Gujarati}/u,kn:/\p{Script=Kannada}/u,ml:/\p{Script=Malayalam}/u,or:/\p{Script=Oriya}/u,
    pa:/\p{Script=Gurmukhi}/u,ta:/\p{Script=Tamil}/u,te:/\p{Script=Telugu}/u
});
// Secondary shared-script guard: six unmodified frequency profiles from
// franc@6.2.0 (MIT), with the same out-of-place distance algorithm.
function devanagariAgreement(text,profiles,code){
    const clean=" "+text.replace(/[\u0021-\u0040]+/g," ").replace(/\s+/g," ").trim().toLowerCase()+" ";
    const counts=new Map();
    for(let i=0;i+3<=clean.length;i++){const s=clean.slice(i,i+3);counts.set(s,(counts.get(s)||0)+1);}
    const distances=[];
    for(const [lang,list] of Object.entries(profiles)){
        const model=new Map(list.split("|").map((s,i)=>[s,i]));
        let distance=0;
        for(const [s,n] of counts)distance+=model.has(s)?Math.abs(n-model.get(s)-1):300;
        distances.push([lang,distance]);
    }
    distances.sort((a,b)=>a[1]-b[1]);
    const [first,second]=distances,den=text.length*300-first[1];
    return first[0]===(code==="hi"?"hin":"mar")&&den>0&&(second[1]-first[1])/den>=.05;
}
function decision(text,rows,profiles){
    const [top,next]=rows,[code,p]=top||[],gap=p-(next?.[1]||0),letters=[...text].filter(c=>/\p{L}/u.test(c));
    // Confidence is not calibrated: abstain on short, mixed, unsupported,
    // low-margin or conflicting script evidence. No default English.
    if(!Object.hasOwn(scripts,code)||letters.length<2||letters.some(c=>!scripts[code].test(c)))return "";
    const short=letters.length<10||text.trim().split(/\s+/u).length<3;
    // Short utterances in a distinct script still need a matching broad
    // model prediction with strong separation. Latin, Devanagari and
    // Bengali shared scripts cannot take this shortcut.
    if(short&&!["gu","kn","ml","or","pa","ta","te"].includes(code))return "";
    if(short?(p<.85||gap<.60):(p<(code==="en"?.92:code==="bn"?.95:.90)||gap<.30))return "";
    if(code==="bn"&&/[ৰৱ]/u.test(text))return "";
    if((code==="hi"||code==="mr")&&!devanagariAgreement(text,profiles,code))return "";
    return code;
}
self.onmessage=async({data})=>{
    if(used)return;used=true;
    let ft,vec,mod;
    try{
        if(data?.type!=="classify"||typeof data.text!=="string"||!data.text.trim()||data.text.length>maxText)throw Error();
        const text=data.text.normalize("NFC").replace(/\s+/gu," ").trim();
        if(text.length>maxText)throw Error();
        const [wasm,model,rawProfiles]=await Promise.all([read("fasttext-core.wasm"),read("lid.176.ftz"),read("devanagari.json")]);
        mod=await createFastText({wasmBinary:wasm,print:()=>{},printErr:()=>{}});
        if(!mod.HEAPU8||mod.HEAPU8.buffer.byteLength>maxMemory)throw Error();
        mod.FS.writeFile("/language.ftz",model);ft=new mod.FastText();ft.loadModel("/language.ftz");mod.FS.unlink("/language.ftz");
        if(mod.HEAPU8.buffer.byteLength>maxMemory)throw Error();
        vec=ft.predict(text+"\n",4,0);
        if(vec.size()<2||vec.size()>4)throw Error();
        const rows=[];
        for(let i=0;i<vec.size();i++){
            const [p,label]=vec.get(i);
            if(typeof label!=="string"||!/^__label__[a-z]{2,3}$/.test(label)||!Number.isFinite(p)||p<0||p>1.001)throw Error();
            rows.push([label.slice(9),Math.min(1,p)]);
        }
        const profiles=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(rawProfiles));
        if(Object.keys(profiles).sort().join(",")!=="bho,hin,mag,mai,mar,npi")throw Error();
        if(mod.HEAPU8.buffer.byteLength>maxMemory)throw Error();
        self.postMessage({type:"result",language:decision(text,rows,profiles)});
    }catch{self.postMessage({type:"unavailable"});}
    finally{try{vec?.delete();ft?.delete();}catch{}self.close();}
};
