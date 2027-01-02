/* Private typed literal-polynomial chart. No upload, model, evaluation of
   arbitrary code or automatic send. All sample points are exact rationals. */
(()=>{
"use strict";
const URL_PATH="/plot-device/worker-f9202018548f.js",PNG_CAP=2097152,JSON_CAP=131072,SOURCE_MS=10000,JOB_MS=15000;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat");
let active=null;
function fallbackIntent(raw){
    if(typeof raw!=="string")return false;
    const prefix=[...raw.trimStart()].slice(0,181).join("").trim().replace(/\s+/gu," ");
    return [""," "].some(s=>{const t=prefix.replace(/\p{C}/gu,s).trim();return /^plot +y(?: *=|$)/i.test(t)||t.startsWith("வரைபடம் வரையவும்:");});
}
const coreReady=()=>Boolean(window.PlotMath&&typeof PlotMath.intent==="function"&&typeof PlotMath.parse==="function"&&typeof PlotMath.verify==="function"&&typeof PlotMath.geometry==="function");
function intent(raw){try{return coreReady()?PlotMath.intent(raw)===true:fallbackIntent(raw);}catch{return fallbackIntent(raw);}}
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&derivativeScope()&&space.hidden&&!chat.hidden&&
    selectedFiles.length===0&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&
    typeof Worker==="function"&&typeof HTMLCanvasElement==="function"&&typeof BigInt==="function"&&typeof TextEncoder==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;
const syntax="Use Plot y = 2x^2 - 3x + 1 from x = -5 to 5, or the supported Tamil form. One bounded literal polynomial and exact rational interval; no attachments, quotes or functions.";
window.polynomialPlotDraftRoute=(raw,files)=>{
    if(!intent(raw))return null;
    if(!coreReady())return "unavailable";
    try{PlotMath.parse(raw);return scope()&&Array.isArray(files)&&files.length===0?"plot":"refuse";}catch{return "refuse";}
};
window.routePolynomialPlot=(raw,files)=>{
    const route=window.polynomialPlotDraftRoute(raw,files);
    if(!route)return false;
    if(route==="unavailable"){showTurnStatus("Private polynomial plot unavailable. Reload before using it. No file or chat sent; your draft is retained.",true);return true;}
    if(route!=="plot"){showTurnStatus(syntax+" Nothing uploaded or sent to a model; your draft is retained.",true);return true;}
    if(!open(raw))showTurnStatus("Private polynomial plot unavailable. No file or chat sent; your draft is retained.",true);
    return true;
};
const el=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==null)n.textContent=text;parent?.append(n);return n;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
function pngOK(bytes,w,h){
    if(!(bytes instanceof ArrayBuffer)||bytes.byteLength<33||bytes.byteLength>PNG_CAP)return false;
    const v=new DataView(bytes);return v.getUint32(0)===0x89504e47&&v.getUint32(4)===0x0d0a1a0a&&v.getUint32(8)===13&&v.getUint32(12)===0x49484452&&v.getUint32(16)===w&&v.getUint32(20)===h;
}
function draw(canvas,data,g){
    const {width:W,height:H,left:L,right:R,top:T,bottom:B}=g;
    canvas.width=W;canvas.height=H;const c=canvas.getContext("2d",{alpha:false});if(!c)throw Error("Native plot rendering is unavailable.");
    c.fillStyle="#fff";c.fillRect(0,0,W,H);
    c.fillStyle="#172139";c.font="bold 26px sans-serif";c.fillText("y = "+data.expression,24,39,976);
    c.font="15px sans-serif";c.fillStyle="#46536a";c.fillText("Sampled polynomial polyline · 101 exact rational points · Approximate between samples",24,66,976);
    c.fillText("x from "+data.domain.min+" to "+data.domain.max+" · Exact values in table and JSON",24,91,976);
    c.strokeStyle="#dce3ec";c.lineWidth=1;
    for(let i=0;i<=4;i++){const y=T+(B-T)*i/4,x=L+(R-L)*i/4;c.beginPath();c.moveTo(L,y);c.lineTo(R,y);c.stroke();c.beginPath();c.moveTo(x,T);c.lineTo(x,B);c.stroke();}
    c.strokeStyle="#526078";c.lineWidth=2;c.strokeRect(L,T,R-L,B-T);
    c.strokeStyle="#8999aa";
    c.beginPath();c.moveTo(L,g.zeroY);c.lineTo(R,g.zeroY);c.stroke();
    if(g.zeroX!==null){c.beginPath();c.moveTo(g.zeroX,T);c.lineTo(g.zeroX,B);c.stroke();}
    c.font="14px sans-serif";c.fillStyle="#172139";c.textAlign="right";
    c.fillText(g.ymax,L-8,T+5,L-18);c.fillText(g.ymin,L-8,B+5,L-18);
    if(g.zeroY>T+20&&g.zeroY<B-20)c.fillText("0",L-8,g.zeroY+5,L-18);
    c.strokeStyle="#2365a8";c.lineWidth=3;c.lineJoin="round";c.beginPath();
    g.points.forEach((p,i)=>i?c.lineTo(p.px,p.py):c.moveTo(p.px,p.py));c.stroke();
    c.fillStyle="#2365a8";for(const p of g.points){c.beginPath();c.arc(p.px,p.py,2,0,Math.PI*2);c.fill();}
    c.fillStyle="#172139";c.font="14px sans-serif";
    for(const i of [0,25,50,75,100]){
        c.textAlign=i===0?"left":i===100?"right":"center";c.fillText(data.points[i].x,g.points[i].px,B+25,148);
    }
    c.textAlign="left";c.font="16px sans-serif";c.fillText("x (numeric coordinate)",L,550,850);
    c.font="14px sans-serif";c.fillStyle="#46536a";c.fillText("Sampled connecting segments approximate the continuous curve; exact values are only the checked 101 points.",24,610,976);
}
function open(raw){
    if(active||!scope()||!coreReady())return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value;
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;
    d.className="ws-dialog table-device-dialog line-chart-dialog polynomial-plot-dialog";d.setAttribute("aria-label","Review polynomial plot on device");
    let busy=false,closed=false,pending=null,worker=null,reviewed=null,previewURL=null,downloadURL=null,revokeTimer=0;
    const header=el("header",null,d);el("strong","Review polynomial plot on device",header);button("×",header,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Sample exactly 101 equally spaced rational x values, including both specified endpoints. The PNG is a sampled approximation between these exact checked points, not a continuous-curve, root or extrema proof.",d);
    el("small","One literal degree 0–8 polynomial in lowercase x; explicit rational −100 ≤ lower < upper ≤ 100; no arbitrary function, expressions, selected files or model. Your typed draft remains unchanged. Explicit PNG and exact JSON downloads only.",d);
    el("p",raw,d);
    const status=el("p","Preparing exact sample points…",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Prepare plot",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified 101 exact plot points",result);
    const summary=el("p","",result),image=el("img",null,result);image.alt="Sampled polynomial plot. All exact rational points follow in the table.";
    const preview=el("div",null,result);preview.className="table-device-scroll";preview.tabIndex=0;preview.setAttribute("aria-label","Exact rational plot points");
    const exports=el("nav",null,result),download=button("Download PNG",exports,()=>void finish("png")),downloadJSON=button("Download JSON",exports,()=>void finish("json"));download.className="ws-primary";
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&composerCommand()===raw;
    const requireCurrent=()=>{if(!current())throw Error("The draft or workspace changed. Prepare the plot again.");};
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function revokeDownload(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=0;}if(downloadURL){URL.revokeObjectURL(downloadURL);downloadURL=null;}}
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Plot preparation stopped."));}}
    function clear(){if(reviewed){wipe(reviewed.png);wipe(reviewed.json);}reviewed=null;revokeDownload();image.removeAttribute("src");if(previewURL){URL.revokeObjectURL(previewURL);previewURL=null;}
        summary.textContent="";preview.replaceChildren();result.hidden=true;download.disabled=true;downloadJSON.disabled=true;}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    }
    d.addEventListener("close",cleanup,{once:true});
    function state(v){busy=v;start.disabled=v;download.disabled=v||!reviewed;downloadJSON.disabled=v||!reviewed;}
    function bounded(label,work){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done){wipe(value);return;}done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error(label+" stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{work(v=>finish(null,v),e=>finish(e));}catch(error){finish(error);}
        });
    }
    async function hash(bytes){return bounded("Plot verification",(ok,bad)=>crypto.subtle.digest("SHA-256",bytes).then(v=>ok(hex(v)),()=>bad(Error("Could not verify local plot."))));}
    async function confirmSession(){
        requireCurrent();const abort=new AbortController(),stop=()=>abort.abort(),signal=controller.signal;
        signal.addEventListener("abort",stop,{once:true});if(signal.aborted)stop();const timer=setTimeout(stop,SOURCE_MS);
        try{const response=await workspaceFetch("/api/session",{method:"GET",cache:"no-store",mode:"same-origin",credentials:"same-origin",redirect:"error",signal:abort.signal});
            if(!response.ok||(await response.json())?.ok!==true)throw Error("The current workspace could not be confirmed.");requireCurrent();}
        finally{clearTimeout(timer);signal.removeEventListener("abort",stop);}
    }
    function job(){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Plot preparation exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done)return;done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local plot worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid plot worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.kind==="polynomial-plot"&&Object.keys(v).sort().join(",")==="data,id,kind,ok")finish(null,v.data);else finish(Error("Unsupported polynomial or arithmetic bound."));};
            try{worker.postMessage({id:1,action:"plot",message:raw});}catch(error){finish(error);}
        });
    }
    async function encode(data,g){
        const canvas=document.createElement("canvas");
        try{draw(canvas,data,g);const blob=await bounded("PNG encoding",(ok,bad)=>canvas.toBlob(b=>b&&b.type==="image/png"&&b.size>0&&b.size<=PNG_CAP?ok(b):bad(Error("PNG cannot be encoded within 2 MiB.")),"image/png"));
            requireCurrent();return blob;
        }finally{canvas.width=canvas.height=0;}
    }
    async function decodePreview(blob,g){
        requireCurrent();previewURL=URL.createObjectURL(blob);
        try{await bounded("PNG decoding",(ok,bad)=>{image.onload=()=>ok(true);image.onerror=()=>bad(Error("Plot preview could not be decoded."));image.src=previewURL;});requireCurrent();
            if(image.naturalWidth!==g.width||image.naturalHeight!==g.height)throw Error("Invalid decoded plot dimensions.");}
        finally{image.onload=image.onerror=null;}
    }
    function present(data,g,digest,pngHash){
        summary.textContent="101 exact rational sample points · sampled PNG approximation between points · "+g.width+" × "+g.height+" · SHA-256 "+pngHash+" · typed source SHA-256 "+digest+". No file or chat sent.";
        const table=el("table",null,preview),head=el("thead",null,table),h=el("tr",null,head);
        for(const text of ["Sample","Exact x","Exact y"])el("th",text,h).scope="col";
        const body=el("tbody",null,table);
        for(const p of data.points){const row=el("tr",null,body);el("td",String(p.index),row);el("td",p.x,row);el("td",p.y,row);}
    }
    async function run(){
        if(busy||!current())return;
        clear();state(true);status.textContent="Preparing exact sample points…";
        let png=null,json=null;
        try{
            const digest=await hash(new TextEncoder().encode(raw));requireCurrent();
            const data=await job();requireCurrent();
            if(!PlotMath.verify(raw,data))throw Error("Polynomial point verification mismatch.");
            const g=PlotMath.geometry(data),blob=await encode(data,g);requireCurrent();
            png=await bounded("PNG bytes",(ok,bad)=>blob.arrayBuffer().then(ok,bad));requireCurrent();
            if(!pngOK(png,g.width,g.height))throw Error("Invalid generated PNG.");
            const pngHash=await hash(png);requireCurrent();
            await decodePreview(blob,g);requireCurrent();
            const report={version:1,command:raw,commandSha256:digest,exact:data,geometry:g,sampled:true,
                note:"PNG connects the 101 exact sampled points; the continuous curve between samples is approximated, not certified.",
                png:{width:g.width,height:g.height,bytes:png.byteLength,sha256:pngHash}};
            json=new TextEncoder().encode(JSON.stringify(report)).buffer;
            if(!json.byteLength||json.byteLength>JSON_CAP)throw Error("Exact point report exceeds its limit.");
            const jsonHash=await hash(json);requireCurrent();
            // Actual image decoding happened while still hidden; fresh
            // authenticated session and synchronous exact scope before reveal.
            await confirmSession();requireCurrent();
            reviewed={data,g,png,json,pngHash,jsonHash,digest};png=json=null;
            present(data,g,digest,pngHash);result.hidden=false;status.textContent="Review exact points and the sampled PNG. Original chat draft unchanged.";
        }catch(error){if(current()){clear();status.textContent=error?.message||"Could not prepare the bounded local plot.";}}
        finally{wipe(png);wipe(json);if(current())state(false);else retire();}
    }
    async function finish(kind){
        if(busy||!reviewed||!current()||!["png","json"].includes(kind))return;
        const r=reviewed;state(true);
        try{
            requireCurrent();
            if(!PlotMath.verify(raw,r.data)||JSON.stringify(PlotMath.geometry(r.data))!==JSON.stringify(r.g)||!pngOK(r.png,r.g.width,r.g.height))throw Error("Plot review integrity mismatch.");
            const digest=await hash(new TextEncoder().encode(raw));requireCurrent();
            const pngHash=await hash(r.png);requireCurrent();const jsonHash=await hash(r.json);requireCurrent();
            if(digest!==r.digest||pngHash!==r.pngHash||jsonHash!==r.jsonHash)throw Error("Plot output integrity mismatch.");
            await confirmSession();requireCurrent();if(reviewed!==r)throw Error("Plot review changed.");
            revokeDownload();
            const blob=new Blob([kind==="png"?r.png:r.json],{type:kind==="png"?"image/png":"application/json"});
            downloadURL=URL.createObjectURL(blob);const a=el("a",null,d);a.href=downloadURL;a.download=kind==="png"?"polynomial-plot.png":"polynomial-plot.json";a.click();a.remove();
            revokeTimer=setTimeout(revokeDownload,1000);status.textContent="Downloaded the reviewed "+kind.toUpperCase()+". Original chat draft unchanged.";
        }catch(error){if(current()){clear();status.textContent=error?.message||"Could not download the verified local plot.";}}
        finally{if(current())state(false);else retire();}
    }
    d.showModal();state(false);void run();return true;
}
})();
