/* Private explicit-column CSV/TSV line charts. No provider, upload, sort,
   aggregation, date inference, arbitrary code or automatic send. */
(()=>{
"use strict";
const URL_PATH="/table-device/5.7.2-690405964804-d2009fd09efa/line-01e9a905b6e9.js",CAP=262144,PNG=2097152,JSON_CAP=65536,SOURCE_MS=10000,JOB_MS=15000;
const W=1024,H=640,L=128,R=984,T=130,B=492,SCALE=1000000n;
const space=document.querySelector("#space-view"),chat=document.querySelector(".chat"),localSelections=new WeakSet();
let active=null;
const safeName=name=>typeof name==="string"&&name.length>0&&name.length<=160&&!/[\\/:\p{Cc}\p{Cf}\p{Zl}\p{Zp}]/u.test(name);
const format=name=>safeName(name)?(/\.csv$/i.test(name)?"csv":/\.tsv$/i.test(name)?"tsv":null):null;
const local=f=>f instanceof File&&Boolean(format(f.name))&&Number.isSafeInteger(f.size)&&f.size>0&&f.size<=Math.min(CAP,ATTACHMENT_UPLOAD_BYTES)&&Number.isSafeInteger(f.lastModified)&&f.lastModified>=0;
const attached=(command,files)=>Array.isArray(files)&&files.length===1&&local(files[0])&&localSelections.has(files[0])&&format(files[0].name)===command.format;
window.noteLineChartLocalFiles=files=>{for(const f of files)if(local(f))localSelections.add(f);};
const scope=()=>Boolean(window.account&&workspaceSessionContext&&window.account.sessionContext===workspaceSessionContext&&window.fileEditCopyAllowed?.())&&
    !workspaceSessionBlocked&&!window.delegatedTaskPending?.()&&activeThreadId!=="__temp__"&&currentClockScope()&&space.hidden&&!chat.hidden&&!activeReplyQuote&&!activeCall&&!handleCallText&&!capture&&!readingFiles&&!composing&&canStartWorkspaceCapture()&&!activeSendingTurn()&&!input.disabled&&!input.readOnly&&!window.providerMutationBusy?.()&&!document.hidden&&typeof FileReader==="function"&&typeof Worker==="function"&&typeof TextDecoder==="function"&&typeof HTMLCanvasElement==="function"&&typeof BigInt==="function"&&typeof TextEncoder==="function"&&Boolean(window.crypto?.subtle)&&window.isSecureContext;
const labelOK=v=>typeof v==="string"&&v.length<=64&&Boolean(v.trim())&&!/[\p{Cc}\p{Cf}\p{Zl}\p{Zp}\uFFFE\uFFFF]/u.test(v);
function intent(raw,files){
    if(typeof raw!=="string")return null;
    // Explicit chart requests with named local-table intent fail closed when
    // malformed/compound. Ordinary questions, bars and general chart queries
    // without this local-column syntax retain their old routes.
    const t=raw.trim();
    // Recognize whitespace variants only for refusal/clarification, not
    // as valid grammar. A generic quoted chart request with no local
    // CSV/TSV context is not claimed. An attached table plus an explicit
    // line-chart imperative must not fall through to a model on a typo.
    const selectedTable=Array.isArray(files)&&files.some(f=>typeof f?.name==="string"&&/\.(csv|tsv)$/i.test(f.name));
    const candidate=/^(?:please\s+)?create\s+a\s+line\s+chart\s+of(?:\s|$)/i.test(t)&&(/\bfrom\s+this\s+(?:csv|tsv)\b/i.test(t)||selectedTable)||
        /^இந்த\s+(?:csv|tsv)\s+கோப்பில்(?:\s|$)/i.test(t)&&/கோடு\s+வரைபட(?:ம்|மாக)/u.test(t);
    if(!candidate)return null;
    if(t.length>240||/[\r\n]/.test(t))return {invalid:true};
    const en=/^(?:please +)?create a line chart of "([^"]+)" by "([^"]+)" from this (csv|tsv)[.!]?$/i.exec(t);
    const ta=/^இந்த (csv|tsv) கோப்பில் "([^"]+)" மதிப்பை "([^"]+)" அடிப்படையில் கோடு வரைபடமாக உருவாக்கு[.!]?$/i.exec(t);
    const c=en?{format:en[3].toLowerCase(),numeric:en[1],label:en[2]}:ta?{format:ta[1].toLowerCase(),numeric:ta[2],label:ta[3]}:null;
    return c&&labelOK(c.numeric)&&labelOK(c.label)&&c.numeric!==c.label?c:{invalid:true};
}
window.lineChartAllowed=scope;
window.lineChartDraftRoute=(raw,files)=>{const c=intent(raw,files);if(!c||!scope()||!Array.isArray(files))return null;return c.invalid?"refuse":attached(c,files)?"chart":files.length?"refuse":"missing";};
const syntax='Use Create a line chart of "Revenue" by "Month" from this CSV (or TSV), with two distinct exact column names and one local source up to 256 KiB.';
window.routeDeviceLineChart=(raw,files)=>{
    const c=intent(raw,files);if(!c)return false;
    if(window.delegatedTaskPending?.()){showTurnStatus("Wait for the separate task or cancel it first.",true);return true;}
    if(c.invalid||!scope()||!Array.isArray(files)||files.length&&!attached(c,files)){showTurnStatus(syntax+" No file or chat sent; your draft is retained.",true);return true;}
    if(!open(files[0]||null,c))showTurnStatus("Private line chart unavailable. No file or chat sent; your draft is retained.",true);return true;
};
const el=(tag,text,parent)=>{const n=document.createElement(tag);if(text!==null)n.textContent=text;parent?.append(n);return n;};
const button=(text,parent,fn)=>{const b=el("button",text,parent);b.type="button";b.onclick=fn;return b;};
const wipe=b=>{if(b instanceof ArrayBuffer&&b.byteLength)try{new Uint8Array(b).fill(0);}catch{}};
const hex=b=>Array.from(new Uint8Array(b),v=>v.toString(16).padStart(2,"0")).join("");
const validSHA=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const literal=v=>JSON.stringify(v).replace(/[\p{Cf}\p{Zl}\p{Zp}]/gu,c=>c.split("").map(ch=>"\\u"+ch.charCodeAt(0).toString(16).padStart(4,"0")).join(""));
function scaled(raw){
    if(typeof raw!=="string")return null;
    const t=raw.replace(/^[ \t]+|[ \t]+$/g,"");
    if(!/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(t))return null;
    const [whole,fraction=""]=t.replace(/^[+-]/,"").split("."),n=BigInt(whole)*SCALE+BigInt(fraction.padEnd(6,"0"));return t.startsWith("-")?-n:n;
}
function fmt(n){const s=n<0n?"-":"",a=(n<0n?-n:n).toString().padStart(7,"0"),f=a.slice(-6).replace(/0+$/,"");return s+a.slice(0,-6)+(f?"."+f:"");}
function resultOK(v,snap,digest,c){
    const s=v?.source;
    if(v?.version!==1||s?.format!==snap.type||s.size!==snap.size||s.sha256!==digest||typeof s.bom!=="boolean"||
       !["LF","CRLF"].includes(s.lineEnding)||typeof s.finalNewline!=="boolean"||!Array.isArray(v.headers)||v.headers.length<2||v.headers.length>40||
       v.headers.some(h=>typeof h!=="string"||!h.replace(/[\s\p{Cf}]/gu,"")||h.length>160)||new Set(v.headers).size!==v.headers.length||
       !Array.isArray(v.points)||v.points.length<2||v.points.length>50||(v.points.length+1)*v.headers.length>2000)return false;
    const ni=v.headers.indexOf(c.numeric),li=v.headers.indexOf(c.label);
    if(ni<0||li<0||ni===li||v.numericColumn?.index!==ni+1||v.numericColumn?.name!==c.numeric||v.labelColumn?.index!==li+1||v.labelColumn?.name!==c.label)return false;
    const nums=[];let lo=0n,hi=0n;
    for(let i=0;i<v.points.length;i++){
        const p=v.points[i],n=scaled(p?.raw);
        if(p?.row!==i+2||!labelOK(p.label)||n===null||p.raw.length>2000||p.value!==fmt(n))return false;
        nums.push(n);if(n<lo)lo=n;if(n>hi)hi=n;
    }
    if(lo===hi){lo=-SCALE;hi=SCALE;}
    const round=(n,d)=>Number((2n*n+d)/(2n*d)),span=hi-lo,atY=n=>B-round((n-lo)*BigInt(B-T),span);
    return v.domain?.min===fmt(lo)&&v.domain?.max===fmt(hi)&&v.zeroY===atY(0n)&&
        v.points.every((p,i)=>p.x===L+round(BigInt(i*(R-L)),BigInt(nums.length-1))&&p.y===atY(nums[i]));
}
function draw(canvas,data){
    canvas.width=W;canvas.height=H;const c=canvas.getContext("2d",{alpha:false});if(!c)throw Error("Native chart rendering is unavailable.");
    c.fillStyle="#fff";c.fillRect(0,0,W,H);c.fillStyle="#172139";c.font="bold 26px sans-serif";
    c.fillText(data.numericColumn.name+" by "+data.labelColumn.name,24,39,976);
    c.font="15px sans-serif";c.fillStyle="#46536a";c.fillText("Physical data-record order · Equal record spacing · No sorting, aggregation or date inference",24,66,976);
    c.fillText("Source SHA-256 "+data.source.sha256,24,89,976);
    c.lineWidth=1;c.strokeStyle="#dce3ec";for(let i=0;i<=4;i++){const y=T+(B-T)*i/4;c.beginPath();c.moveTo(L,y);c.lineTo(R,y);c.stroke();}
    c.strokeStyle="#526078";c.lineWidth=2;c.beginPath();c.moveTo(L,T);c.lineTo(L,B);c.lineTo(R,B);c.stroke();
    c.strokeStyle="#8999aa";c.beginPath();c.moveTo(L,data.zeroY);c.lineTo(R,data.zeroY);c.stroke();
    c.font="14px sans-serif";c.fillStyle="#172139";c.textAlign="right";
    c.fillText(data.domain.max,L-8,T+5,116);c.fillText(data.domain.min,L-8,B+5,116);
    if(data.zeroY>T+20&&data.zeroY<B-20)c.fillText("0",L-8,data.zeroY+5,116);
    c.strokeStyle="#2365a8";c.lineWidth=3;c.lineJoin="round";c.beginPath();data.points.forEach((p,i)=>i?c.lineTo(p.x,p.y):c.moveTo(p.x,p.y));c.stroke();
    c.fillStyle="#2365a8";for(const p of data.points){c.beginPath();c.arc(p.x,p.y,4,0,Math.PI*2);c.fill();}
    const last=data.points.length-1,step=Math.ceil(last/5);c.fillStyle="#172139";c.font="13px sans-serif";
    for(let i=0;i<=last;i++){const p=data.points[i];if(i!==last&&(i%step!==0||last-i<step/2))continue;
        c.textAlign=i===0?"left":i===last?"right":"center";const x=Math.min(R,Math.max(L,p.x));
        c.fillText(String(i+1),x,B+24,126);c.fillText(p.label,x,B+44,126);}
    c.textAlign="left";c.font="16px sans-serif";c.fillText("Data record position (1–"+data.points.length+")",L,565,850);
    c.font="14px sans-serif";c.fillStyle="#46536a";c.fillText("Only sampled labels are drawn below the axis. Full ordered labels and exact numeric text in review / JSON.",24,610,976);
}
function pngOK(bytes){if(!(bytes instanceof ArrayBuffer)||bytes.byteLength<33||bytes.byteLength>PNG)return false;
    const v=new DataView(bytes);return v.getUint32(0)===0x89504e47&&v.getUint32(4)===0x0d0a1a0a&&v.getUint32(8)===13&&v.getUint32(12)===0x49484452&&v.getUint32(16)===W&&v.getUint32(20)===H;}
function open(fixed,c){
    if(active||!scope()||!c||c.invalid||fixed&&(!attached(c,[fixed])||selectedFiles.length!==1||selectedFiles[0]!==fixed))return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch,draft=input.value,originalDraftFiles=[...selectedFiles];
    const controller=new AbortController(),d=el("dialog",null,document.body);active=d;d.className="ws-dialog table-device-dialog line-chart-dialog";d.setAttribute("aria-label","Create line chart on device");
    let busy=false,closed=false,pending=null,worker=null,revision=0,reviewed=null,previewURL=null,downloadURL=null,revokeTimer=0;
    const heading=el("header",null,d);el("strong","Create line chart on device",heading);button("×",heading,()=>d.close()).setAttribute("aria-label","Close");
    el("p","Connect every data record in source order, using "+literal(c.numeric)+" values by "+literal(c.label)+". Equal record spacing, including repeated labels; no sorting, aggregation, missing-value drops or date inference.",d);
    el("small","One UTF-8 "+c.format.toUpperCase()+" up to 256 KiB, 2–50 data records, 40 columns, 2,000 cells including header; exact case-sensitive distinct headings, nonblank single-line selected labels up to 64 characters, plain signed decimals (12 whole / 6 fractional digits). Invalid, missing, ambiguous, formula-like or malformed inputs are refused. Private local PNG and JSON only; original and chat draft unchanged.",d);
    const source=el("div",fixed?"Selected local source: "+literal(fixed.name)+" · "+fixed.size+" bytes":null,d);
    let picker=null;
    if(!fixed){const label=el("label","Choose local "+c.format.toUpperCase(),source);picker=el("input",null,label);picker.type="file";picker.accept="."+c.format;picker.setAttribute("aria-label","Choose local table");}
    const status=el("p","Choose the source to prepare the chart.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const actions=el("nav",null,d),start=button("Create chart",actions,()=>void run());start.className="ws-primary";button("Cancel",actions,()=>d.close());
    const result=el("section",null,d);result.hidden=true;el("strong","Verified ordered line chart",result);
    const summary=el("p","",result),details=el("div",null,result),image=el("img",null,result);image.alt="Ordered line chart. Full exact points follow in the data table.";
    const preview=el("div",null,result);preview.className="table-device-scroll";preview.tabIndex=0;preview.setAttribute("aria-label","Exact ordered chart records");
    const exports=el("nav",null,result),download=button("Download PNG",exports,()=>void finish("png")),downloadJSON=button("Download JSON",exports,()=>void finish("json"));download.className="ws-primary";
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&scope()&&window.account===owner&&window.account.sessionContext===context&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&input.value===draft&&selectedFiles.length===originalDraftFiles.length&&originalDraftFiles.every((f,i)=>f===selectedFiles[i]);
    const visible=()=>current()&&!document.hidden;
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();},watch=setInterval(retire,200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function revokeDownload(){if(revokeTimer){clearTimeout(revokeTimer);revokeTimer=0;}if(downloadURL){URL.revokeObjectURL(downloadURL);downloadURL=null;}}
    function kill(){if(worker){worker.terminate();worker=null;}if(pending){const stop=pending;pending=null;stop(Error("Chart preparation stopped."));}}
    function clear(){if(reviewed){wipe(reviewed.png);wipe(reviewed.json);}reviewed=null;revokeDownload();image.removeAttribute("src");if(previewURL){URL.revokeObjectURL(previewURL);previewURL=null;}
        summary.textContent="";details.replaceChildren();preview.replaceChildren();result.hidden=true;download.disabled=true;downloadJSON.disabled=true;}
    function cleanup(){
        if(closed)return;closed=true;clearInterval(watch);controller.abort();kill();clear();if(picker)picker.value="";
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);
        if(active===d)active=null;d.remove();
    }
    d.addEventListener("close",cleanup,{once:true});
    const selected=()=>fixed||picker?.files[0]||null,matches=f=>local(f)&&format(f.name)===c.format;
    function state(v){busy=v;start.disabled=v||!matches(selected());if(picker)picker.disabled=v;download.disabled=v||!reviewed;downloadJSON.disabled=v||!reviewed;}
    picker?.addEventListener("change",()=>{revision++;clear();if(visible()){status.textContent=matches(selected())?"Selected local source. Create the chart to review.":"Choose a supported local table within 256 KiB.";if(!busy)state(false);}});
    function snapshot(){const f=selected();if(!matches(f))throw Error("Choose a supported local table within 256 KiB.");return {revision,file:f,name:f.name,size:f.size,mtime:f.lastModified,type:format(f.name)};}
    function same(snap){const f=selected();return visible()&&revision===snap.revision&&f===snap.file&&f?.name===snap.name&&f.size===snap.size&&f.lastModified===snap.mtime&&format(f.name)===snap.type;}
    function requireSame(snap){if(!same(snap))throw Error("The source selection or workspace changed. Create the chart again.");}
    async function confirmSession(snap){
        requireSame(snap);const abort=new AbortController(),stop=()=>abort.abort(),signal=controller.signal;
        signal.addEventListener("abort",stop,{once:true});if(signal.aborted)stop();const timer=setTimeout(stop,SOURCE_MS);
        try{const response=await workspaceFetch("/api/session",{method:"GET",cache:"no-store",mode:"same-origin",credentials:"same-origin",redirect:"error",signal:abort.signal});
            if(!response.ok||(await response.json())?.ok!==true)throw Error("The current workspace could not be confirmed.");requireSame(snap);
        }finally{clearTimeout(timer);signal.removeEventListener("abort",stop);}
    }
    function readHash(file,keep=false){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal,reader=new FileReader();let done=false,held=null,timer=0;
            const finish=(error,sha256)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);const bytes=!error&&keep?held:null;if(!bytes)wipe(held);held=null;error?reject(error):resolve({sha256,bytes});};
            const stop=()=>{finish(Error("Selected table read or digest stopped/timed out. Retry the selection."));try{reader.abort();}catch{}};
            signal.addEventListener("abort",stop,{once:true});if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            reader.onload=async()=>{const bytes=reader.result;if(done){wipe(bytes);return;}
                if(!(bytes instanceof ArrayBuffer)||bytes.byteLength!==file.size){wipe(bytes);finish(Error("The selected source bytes changed."));return;}held=bytes;
                try{const digest=await crypto.subtle.digest("SHA-256",bytes);if(!done)finish(null,hex(digest));}catch{finish(Error("Could not verify the selected table."));}};
            reader.onerror=()=>finish(Error("Could not read the selected table."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    function hash(bytes){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error("chart output verification stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{crypto.subtle.digest("SHA-256",bytes).then(v=>finish(null,hex(v)),()=>finish(Error("Could not verify the chart output.")));}catch{finish(Error("Could not verify the chart output."));}
        });
    }
    async function verifySource(snap,sha256){requireSame(snap);const v=await readHash(snap.file);requireSame(snap);if(v.sha256!==sha256)throw Error("The selected table changed. Create the chart again.");}
    function job(type,buffer){
        return new Promise((resolve,reject)=>{
            worker=new Worker(URL_PATH);let done=false;
            const timer=setTimeout(()=>finish(Error("Chart parsing exceeded its time limit.")),JOB_MS);
            function finish(error,data){if(done)return;done=true;clearTimeout(timer);pending=null;if(worker){worker.terminate();worker=null;}error?reject(error):resolve(data);}
            pending=error=>finish(error);worker.onerror=()=>finish(Error("Verified local chart worker unavailable."));worker.onmessageerror=()=>finish(Error("Invalid worker response."));
            worker.onmessage=e=>{const v=e.data;if(v?.id===1&&v.ok===true&&v.action==="line-chart")finish(null,v.data);else finish(Error(typeof v?.message==="string"?v.message.slice(0,200):"Chart parsing failed."));};
            try{worker.postMessage({id:1,action:"line-chart",format:type,buffer,numeric:c.numeric,label:c.label},[buffer]);}catch(error){finish(error);}
        });
    }
    function bounded(label,work){
        return new Promise((resolve,reject)=>{
            const signal=controller.signal;let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>finish(Error(label+" stopped/timed out."));signal.addEventListener("abort",stop,{once:true});
            if(signal.aborted){stop();return;}timer=setTimeout(stop,SOURCE_MS);
            try{work((v)=>finish(null,v),(e)=>finish(e));}catch(error){finish(error);}
        });
    }
    async function encode(data,snap){
        const canvas=document.createElement("canvas");
        try{draw(canvas,data);const blob=await bounded("PNG encoding",(ok,bad)=>canvas.toBlob(b=>b&&b.type==="image/png"&&b.size>0&&b.size<=PNG?ok(b):bad(Error("PNG cannot be encoded within 2 MiB.")),"image/png"));requireSame(snap);return blob;}
        finally{canvas.width=canvas.height=0;}
    }
    async function decodePreview(blob,snap){
        requireSame(snap);previewURL=URL.createObjectURL(blob);
        try{await bounded("PNG decoding",(ok,bad)=>{image.onload=()=>ok(true);image.onerror=()=>bad(Error("PNG preview could not be decoded."));image.src=previewURL;});requireSame(snap);
            if(image.naturalWidth!==W||image.naturalHeight!==H)throw Error("Invalid decoded PNG dimensions.");
        }finally{image.onload=image.onerror=null;}
    }
    function present(r){
        // Called only after encoding, actual decode, source reread and final
        // authenticated session check. No asynchronous gap before reveal.
        reviewed=r;const data=r.data;
        summary.textContent=data.points.length+" ordered data records · "+W+" × "+H+" PNG · every record preserved. Labels may repeat; row positions are equally spaced, not dates.";
        el("p","Source: "+literal(r.snap.name)+" · "+data.source.size+" bytes · SHA-256 "+data.source.sha256,details);
        el("small",(data.source.bom?"UTF-8 with BOM":"UTF-8 no BOM")+" · "+data.source.lineEnding+" · "+(data.source.finalNewline?"final record ending":"no final record ending")+" · PNG SHA-256 "+r.pngSHA+" · JSON SHA-256 "+r.jsonSHA,details);
        const table=el("table",null,preview),head=el("tr",null,el("thead",null,table)),body=el("tbody",null,table);
        for(const h of ["Data record",data.labelColumn.name,data.numericColumn.name+" (original text)","Exact decimal"])el("th",h,head).scope="col";
        for(const p of data.points){const tr=el("tr",null,body);for(const value of [String(p.row-1),literal(p.label),literal(p.raw),p.value])el("td",value,tr);}
        result.hidden=false;
    }
    async function run(){
        if(busy||!visible())return;state(true);clear();status.textContent="Verifying workspace and reading selected local table…";
        let buffer=null,png=null,json=null;
        try{
            const snap=snapshot();await confirmSession(snap);requireSame(snap);
            const v=await readHash(snap.file,true);buffer=v.bytes;requireSame(snap);
            status.textContent="Parsing exact columns and drawing every record in source order…";
            const data=await job(snap.type,buffer);requireSame(snap);
            if(!resultOK(data,snap,v.sha256,c))throw Error("Invalid line-chart worker result.");
            const blob=await encode(data,snap),built=await readHash(blob,true);png=built.bytes;requireSame(snap);
            if(!pngOK(png))throw Error("Invalid PNG signature or dimensions.");
            await decodePreview(new Blob([png],{type:"image/png"}),snap);requireSame(snap);
            const report={...data,source:{...data.source,name:snap.name},chart:{kind:"line",order:"source-data-record-order",spacing:"ordinal",aggregation:false,dateInference:false,
                width:W,height:H,pngSha256:built.sha256,plot:{left:L,right:R,top:T,bottom:B},rowNumbering:"header is logical record 1; data record index is row-1",numberEncoding:"exact decimal strings; raw numeric text also retained"}};
            json=new TextEncoder().encode(JSON.stringify(report,null,2)+"\n").buffer;if(json.byteLength>JSON_CAP)throw Error("Exact chart JSON exceeds 64 KiB.");
            const jsonSHA=await hash(json);requireSame(snap);
            await verifySource(snap,v.sha256);await confirmSession(snap);requireSame(snap);
            present({data,snap,sha256:v.sha256,png,pngSHA:built.sha256,json,jsonSHA});png=json=null;
            status.textContent="Review chart and every exact data record. Nothing uploaded or sent to a model.";
        }catch(error){kill();if(visible()){clear();status.textContent=error.message+" No chart downloaded; your draft is retained.";}}
        finally{wipe(buffer);wipe(png);wipe(json);if(current())state(false);else retire();}
    }
    async function finish(type){
        if(busy||!visible()||!reviewed||!["png","json"].includes(type))return;const r=reviewed;state(true);status.textContent="Rechecking the original source and current workspace…";
        try{
            requireSame(r.snap);await verifySource(r.snap,r.sha256);
            const bytes=type==="png"?r.png:r.json,expected=type==="png"?r.pngSHA:r.jsonSHA;
            const actual=await hash(bytes);requireSame(r.snap);if(actual!==expected)throw Error("Generated chart output integrity mismatch.");
            await confirmSession(r.snap);requireSame(r.snap);
            if(reviewed!==r||!visible())return;
            revokeDownload();downloadURL=URL.createObjectURL(new Blob([bytes],{type:type==="png"?"image/png":"application/json"}));
            const a=el("a",null,d);a.href=downloadURL;a.download="line-chart."+type;a.click();a.remove();revokeTimer=setTimeout(revokeDownload,1000);
            status.textContent="Reviewed "+type.toUpperCase()+" downloaded. Original table and your chat draft are unchanged.";
        }catch(error){if(visible()){clear();status.textContent=error.message+" No chart downloaded.";}}
        finally{if(current())state(false);else retire();}
    }
    state(false);d.showModal();(picker||start).focus();if(fixed)void run();return true;
}
})();
