/* Explicit private CSV/TSV analysis. Device worker performs bounded parsing
   and exact decimal arithmetic; native Canvas produces a real reviewed PNG. */
(()=>{
"use strict";
const PREFIX="/table-device/5.7.2-690405964804-d2009fd09efa/",XLSX_WORKER="workbook-2.0.1-90b35924418f-0e27a928cb68.js",MAX_INPUT=2097152,JOB_MS=15000,SOURCE_MS=10000,MAX_REPORT=128*1024,MAX_PNG=2*1024*1024;
let activePanel=null;
const space=document.querySelector('#space-view'),chat=document.querySelector('.chat');
const csvName=name=>typeof name==="string"&&/\.(csv|tsv)$/i.test(name);
const xlsxName=name=>typeof name==="string"&&/\.xlsx$/i.test(name);
const tableName=name=>csvName(name)||xlsxName(name);
window.tableDeviceName=tableName;
const allowed=()=>Boolean(window.fileEditCopyAllowed?.())&&!workspaceSessionBlocked&&typeof Worker==="function"&&typeof BigInt==="function"&&typeof TextDecoder==="function";
const supported=f=>allowed()&&f&&tableName(f.name)&&typeof f.id==="string"&&["uploaded","generated"].includes(f.source);
window.tableDeviceAllowed=allowed;window.tableDeviceSupported=supported;
const el=(tag,text,parent)=>{const e=document.createElement(tag);if(text!==null)e.textContent=text;parent?.append(e);return e;};
const button=(text,parent,click)=>{const b=el('button',text,parent);b.type='button';b.onclick=click;return b;};
const digest=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),x=>x.toString(16).padStart(2,"0")).join("");
const validDigest=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const safeName=(name,ext)=>(name.replace(/\.(csv|tsv|xlsx)$/i,"").replace(/[\\/\x00-\x1f\x7f<>:"|?*]/g,"_").trim().slice(0,100)||"table")+" - analysis."+ext;
const decimalString=s=>typeof s==="string"&&/^-?(?:0|[1-9][0-9]{0,15})(?:\.[0-9]{1,7})?$/.test(s);
const labelOf=g=>g.kind==="other"?"Other ("+g.groups+" more groups)":g.kind==="blank"?"(Blank category)":"Category: "+g.label;
const clipped=(s,max)=>{const a=Array.from(String(s).replace(/\s+/gu," "));return a.length>max?a.slice(0,max).join("")+"…":a.join("");};
function intentType(raw){
    if(typeof raw!=="string"||raw.length>140||/[\r\n]/.test(raw))return false;
    const t=raw.trim().toLowerCase().replace(/^please +/,"").replace(/[.!]$/,"");
    if(/^(?:analy[sz]e (?:this|the|attached) (?:xlsx|xlsx file|excel file|excel workbook|workbook)|(?:create|make) (?:a )?bar chart (?:from|of) (?:this|the|attached) (?:xlsx|xlsx file|excel file|excel workbook))$/.test(t)||
        /^இந்த (?:xlsx|excel) (?:கோப்பை|அட்டவணையை) (?:பகுப்பாய்வு செய்|ஆய்வு செய்)$/.test(t))return "xlsx";
    // Generic exact table commands are now valid for a single supported
    // worksheet as well as CSV/TSV, still opening explicit review, never send.
    if(/^(?:analy[sz]e (?:this|the|attached) table|(?:create|make) (?:a )?bar chart (?:from|of) (?:this|the|attached) table)$/.test(t)||
        /^இந்த (?:அட்டவணை|அட்டவணையை) (?:பகுப்பாய்வு செய்|ஆய்வு செய்)$/.test(t)||
        /^இந்த அட்டவணை (?:கோப்பிலிருந்து )?(?:பார் சார்ட்|பட்டை வரைபடம்) உருவாக்கு$/.test(t))return "table";
    return /^(?:analy[sz]e (?:this|the|attached) (?:csv|tsv|table|csv file|tsv file)|(?:create|make) (?:a )?bar chart (?:from|of) (?:this|the|attached) (?:csv|tsv|table|csv file|tsv file))$/.test(t)||
        /^இந்த (?:csv|tsv|அட்டவணை|csv கோப்பை|tsv கோப்பை|அட்டவணையை) (?:பகுப்பாய்வு செய்|ஆய்வு செய்)$/.test(t)||
        /^இந்த (?:csv|tsv|அட்டவணை) (?:கோப்பிலிருந்து )?(?:பார் சார்ட்|பட்டை வரைபடம்) உருவாக்கு$/.test(t)?"csv":null;
}
const intent=raw=>Boolean(intentType(raw));
const matches=(raw,name)=>{const type=intentType(raw);return type==="table"?tableName(name):type==="xlsx"?xlsxName(name):type==="csv"&&csvName(name);};
window.tableDeviceIntent=intent;window.tableDeviceMatches=matches;
window.routeDeviceTableAnalysis=(raw,files)=>{
    // Even a stale/unsupported attachment selection must never turn an
    // explicit Excel device request into an ordinary model/file upload.
    if(intentType(raw)==="xlsx"&&files.length===1&&/\.(xls|xlsm)$/i.test(files[0].name)){
        showTurnStatus("Private Excel analysis supports .xlsx only, not .xls or .xlsm. Save a simple .xlsx values copy. No file sent.",true);return true;
    }
    if(!intent(raw)||!files.length||!files.some(f=>matches(raw,f.name)))return false;
    if(activeThreadId==="dot"||chat.hidden||!space.hidden||handleCallText||activeCall){
        if(files.some(f=>xlsxName(f.name)&&matches(raw,f.name))){showTurnStatus("XLSX device analysis is available in an ordinary General chat. No file sent.",true);return true;}
        return false;
    }
    if(activeThreadId==="__temp__"||files.length!==1||!matches(raw,files[0].name)||xlsxName(files[0].name)&&!currentClockScope()||activeReplyQuote||window.planForThisTurn?.()||window.studyForThisTurn?.()||!allowed()||
       !canStartWorkspaceCapture()||assistantPaused||readingFiles||composing||capture||(!chatReady&&!currentClockScope())||input.disabled||input.readOnly||activeSendingTurn()){
        showTurnStatus("Choose one CSV, TSV or XLSX in an ordinary chat, then use + → Analyze table on device. No file sent; your draft is retained.",true);return true;
    }
    open(null,files[0]);return true;
};
function appendTable(parent,headers,rows){
    const wrap=el("div",null,parent);wrap.className="table-device-scroll";
    const tab=el("table",null,wrap),head=el("tr",null,el("thead",null,tab)),body=el("tbody",null,tab);
    for(const text of headers){const cell=el("th",text,head);cell.scope="col";}
    for(const row of rows){const tr=el("tr",null,body);for(const text of row)el("td",String(text),tr);}
    return wrap;
}
function validLoad(v){
    return v&&Array.isArray(v.headers)&&v.headers.length>0&&v.headers.length<=40&&v.headers.every(s=>typeof s==="string"&&s.trim()&&s.length<=160)&&
       Number.isSafeInteger(v.rows)&&v.rows>=1&&v.rows<=2000&&v.rows*v.headers.length<=40000&&Array.isArray(v.preview)&&v.preview.length===Math.min(5,v.rows)&&
       v.preview.every(row=>Array.isArray(row)&&row.length===v.headers.length&&row.every(s=>typeof s==="string"&&s.length<=101));
}
function validResult(r,info,config){
    if(!r||r.rows!==info.rows||![r.valid,r.missing,r.invalid].every(n=>Number.isSafeInteger(n)&&n>=0&&n<=info.rows)||r.valid+r.missing+r.invalid!==r.rows)return false;
    if(r.invalid||!r.valid)return Array.isArray(r.invalidRows)&&r.invalidRows.length<=8&&r.invalidRows.every(n=>Number.isSafeInteger(n)&&n>=2&&n<=r.rows+1);
    if(r.columns!==info.headers.length||r.numericColumn?.index!==config.numeric+1||r.numericColumn?.label!==info.headers[config.numeric]||
       ![r.min,r.max,r.sum,r.mean,r.median].every(decimalString)||typeof r.meanRounded!=="boolean"||!Array.isArray(r.groups)||r.groups.length>13)return false;
    if(config.category===null)return r.categoryColumn===null&&r.groups.length===0;
    return r.categoryColumn?.index===config.category+1&&r.categoryColumn?.label===info.headers[config.category]&&r.groups.length>0&&
        r.groups.every(g=>g&&decimalString(g.sum)&&Number.isSafeInteger(g.count)&&g.count>0&&g.count<=r.valid&&
            (g.kind==="category"&&typeof g.label==="string"&&g.label.length<=2000||g.kind==="blank"&&g.label===null||g.kind==="other"&&g.label===null&&Number.isSafeInteger(g.groups)&&g.groups>0&&g.groups<=2000))&&
        r.groups.reduce((n,g)=>n+g.count,0)===r.valid;
}
function bars(result){
    if(result.categoryColumn)return result.groups.map((g,i)=>[(i+1)+". "+labelOf(g),g.sum]);
    return [["Minimum",result.min],["Maximum",result.max],["Mean"+(result.meanRounded?" (rounded)":""),result.mean],["Median",result.median]];
}
// Native bounded rendering; no image/text URL, external font or model. Exact
// values remain in data table/JSON, floating point used only for bar lengths.
function drawChart(canvas,result,sheet=null){
    const data=bars(result),W=1024,extra=sheet?48:0,H=100+Math.max(4,data.length)*47+extra;
    canvas.width=W;canvas.height=H;const c=canvas.getContext("2d");
    if(!c)throw Error("PNG chart rendering is unavailable in this browser.");
    c.fillStyle="#fff";c.fillRect(0,0,W,H);c.fillStyle="#172139";c.font="bold 22px sans-serif";
    c.fillText(clipped(result.categoryColumn?"Sum by "+result.categoryColumn.label:"Selected-column statistics",70),24,34,970);
    c.font="14px sans-serif";c.fillStyle="#46536a";c.fillText("Column "+result.numericColumn.index+": "+clipped(result.numericColumn.label,65)+" • exact values at right",24,58,970);
    if(sheet){
        c.font="14px sans-serif";c.fillStyle="#172139";
        c.fillText("XLSX worksheet: "+sheet.label+" | Range: "+sheet.range,24,80,970);
        c.fillStyle=sheet.cached?"#a33a26":"#46536a";c.font="bold 14px sans-serif";
        c.fillText("Saved formula values: "+sheet.cached+(sheet.cached?" — may be stale; not recalculated.":" — no formulas calculated."),24,101,970);
    }
    const vals=data.map(v=>Number(v[1])),lo=Math.min(0,...vals),hi=Math.max(0,...vals),span=hi-lo||1,left=295,right=827,zero=left+(0-lo)/span*(right-left);
    c.strokeStyle="#526078";c.lineWidth=2;c.beginPath();c.moveTo(zero,73+extra);c.lineTo(zero,H-18);c.stroke();
    c.fillStyle="#46536a";c.font="12px sans-serif";c.fillText("0",zero+3,78+extra);
    data.forEach(([label,value],i)=>{
        const y=94+extra+i*47,pos=left+(Number(value)-lo)/span*(right-left);
        c.font="16px sans-serif";c.fillStyle="#172139";c.textAlign="left";c.fillText(clipped(label,28),24,y+19,255);
        c.fillStyle=Number(value)<0?"#c6534c":"#2365a8";c.fillRect(Math.min(zero,pos),y,Math.abs(pos-zero),25);
        c.fillStyle="#172139";c.font="14px sans-serif";c.textAlign="right";c.fillText(value,1001,y+19,165);
    });
    c.textAlign="left";
}
function pngFrom(canvas){
    return new Promise((resolve,reject)=>{
        let settled=false;const finish=(error,blob)=>{if(settled)return;settled=true;clearTimeout(timer);error?reject(error):resolve(blob);};
        const timer=setTimeout(()=>finish(Error("PNG generation timed out.")),5000);
        try{canvas.toBlob(blob=>blob instanceof Blob&&blob.type==="image/png"&&blob.size>0&&blob.size<=MAX_PNG?finish(null,blob):finish(Error("Native PNG encoding is unavailable or exceeds the limit.")),"image/png");}
        catch{finish(Error("PNG generation is unavailable."));}
    });
}
function summaryText(r,sheet=null){
    const lines=["Device table analysis (selected numeric column "+r.numericColumn.index+": "+r.numericColumn.label+")",
       "Records: "+r.rows+"; valid numbers: "+r.valid+"; missing: "+r.missing+"; invalid: "+r.invalid+".",
       "Sum: "+r.sum+"; min: "+r.min+"; max: "+r.max+"; mean: "+r.mean+(r.meanRounded?" (rounded to 6 decimals)":"")+"; median: "+r.median+"."];
    if(sheet){lines.splice(1,0,"XLSX sheet: "+sheet.label+" ("+sheet.range+"); saved formula values: "+sheet.cached+(sheet.cached?" (may be stale, not recalculated).":"."));}
    if(r.categoryColumn){
        lines.push("Grouped sums (column "+r.categoryColumn.index+": "+r.categoryColumn.label+"), first 12 groups in file order; remainder combined:");
        for(const g of r.groups)lines.push(labelOf(g)+": "+g.sum+" ("+g.count+" numbers)");
    }
    return lines.join("\n");
}
function open(f=null,chosen=null){
    const fromSpace=Boolean(space&&!space.hidden),fromChat=Boolean(chat&&!chat.hidden&&!fromSpace);
    if(!allowed()||(!fromSpace&&!fromChat)||activeThreadId==="__temp__"||fromChat&&activeThreadId==="dot"||f&&!supported(f)||
       chosen&&(!fromChat||!selectedFiles.includes(chosen)||!tableName(chosen.name))||fromChat&&xlsxName((f||chosen)?.name)&&(!currentClockScope()||activeReplyQuote))return false;
    if(activePanel?.open)return false;
    const owner=window.account,context=workspaceSessionContext,generation=assistantGeneration,thread=activeThreadId,epoch=threadEpoch,view=workspaceViewEpoch;
    const startingDraft=input.value,startingFiles=[...selectedFiles];
    const d=el("dialog",null,document.body);d.className="ws-dialog table-device-dialog";d.setAttribute("aria-label","Analyze table on device");activePanel=d;
    const heading=el("header",null,d);el("strong","Analyze table on device",heading);const x=button("×",heading,()=>d.close());x.setAttribute("aria-label","Close");
    el("p","Select explicit columns to calculate real table statistics and a bar chart on this device. No AI, formula execution, upload or automatic send. Your original file is unchanged.",d);
    el("small","UTF-8 CSV/TSV or simple XLSX: up to 2 MiB, 2,000 records, 40 columns, 40,000 data cells, 2,000 characters per cell. Use plain decimal numbers (up to 12 whole and 6 fractional digits); missing cells counted, invalid values stop analysis. Currency symbols, leading-zero IDs and dates are not converted. XLSX: only selected simple visible sheets; no formulas calculated. Unsupported styles, rich-text cells, active or complex content refused.",d);
    const notices=el("small","CSV parser: ",d),license=el("a","Papa Parse 5.7.2 (MIT)",notices);license.href=PREFIX+"LICENSE";license.target="_blank";license.rel="noopener noreferrer";
    const saxNotice=el("small"," · XLSX XML parser: ",d),saxLicense=el("a","SAX 2.0.1 (BlueOak 1.0.0)",saxNotice);saxLicense.href=PREFIX+"sax-2.0.1-LICENSE.md";saxLicense.target="_blank";saxLicense.rel="noopener noreferrer";
    let picker=null;if(f||chosen)el("p",(f||chosen).name,d);else{const l=el("label","Choose CSV, TSV or XLSX",d);picker=el("input",null,l);picker.type="file";picker.accept=".csv,.tsv,.xlsx,text/csv,text/tab-separated-values,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";picker.setAttribute("aria-label","Choose CSV, TSV or XLSX");}
    const status=el("p","Choose Open table to inspect the columns.",d);status.setAttribute("role","status");status.setAttribute("aria-live","polite");
    const start=button("Open table",d,()=>void load());start.className="ws-primary";
    const workbookPanel=el("section",null,d);workbookPanel.hidden=true;
    const workbookDetail=el("p","",workbookPanel);
    const sheetLabel=el("label","Visible worksheet (required)",workbookPanel),sheetSelect=el("select",null,sheetLabel);sheetSelect.setAttribute("aria-label","Visible worksheet (required)");
    const cacheLabel=el("label",null,workbookPanel),cachedOpt=el("input",null,cacheLabel);cachedOpt.type="checkbox";cachedOpt.setAttribute("aria-label","Use saved formula values");
    cacheLabel.className="table-device-cache-choice";cacheLabel.append(document.createTextNode(" Use saved formula values (may be stale; never recalculate)."));
    const inspectSheet=button("Open selected worksheet",workbookPanel,()=>void loadSheet());inspectSheet.className="ws-primary";
    const editor=el("section",null,d);editor.hidden=true;
    const desc=el("p","",editor),preview=el("div",null,editor);
    const selections=el("div",null,editor);selections.className="table-device-select";
    function select(label,parent){const l=el("label",label,parent),s=el("select",null,l);s.setAttribute("aria-label",label);return s;}
    const numeric=select("Numeric column (required)",selections),category=select("Group by (optional)",selections);
    el("small","Each column has its original position, so duplicate headings are unambiguous. Grouped sums use the first 12 distinct categories with valid numbers in file order; further groups combine as Other. Missing numeric cells are excluded from statistics and counted.",editor);
    const calculate=button("Analyze selected columns",editor,()=>void runAnalysis());calculate.className="ws-primary";
    const resultPanel=el("section",null,d);resultPanel.hidden=true;el("strong","Reviewed analysis",resultPanel);
    const resultInfo=el("p","",resultPanel),resultTable=el("div",null,resultPanel);
    const canvas=el("canvas",null,resultPanel);canvas.hidden=true;canvas.setAttribute("role","img");canvas.setAttribute("aria-label","Bar chart of selected table statistics");
    const chartNotice=el("small","",resultPanel);
    const controls=el("nav",null,d);
    const downloadJson=button("Download JSON report",controls,()=>void finish("json")),downloadPng=button("Download PNG chart",controls,()=>void finish("png"));
    const downloadCsv=button("Download selected-sheet CSV copy",controls,()=>void finish("csv"));downloadCsv.hidden=true;
    const add=button(chosen?"Add summary and remove original attachment":"Add reviewed summary to chat draft",controls,()=>void finish("draft"));
    el("small",chosen?"Add summary removes only this original attachment from the draft, not your file. Download or Cancel keeps your selected attachment and message unchanged.":"Add summary changes only the draft; it does not send or save the table.",d);
    button("Cancel",controls,()=>d.close());
    let busy=false,closed=false,worker=null,pending=null,timer=0,jobId=0,source=null,sourceName="",selectedOriginal=null,book=null,info=null,reviewed=null;
    const controller=new AbortController();
    const current=()=>d.open&&!closed&&!controller.signal.aborted&&allowed()&&window.account===owner&&workspaceSessionContext===context&&assistantGeneration===generation&&activeThreadId===thread&&threadEpoch===epoch&&workspaceViewEpoch===view&&activeThreadId!=="__temp__"&&(!chosen||selectedFiles.includes(chosen))&&(!fromChat||!xlsxName(sourceName||chosen?.name)||currentClockScope()&&!activeReplyQuote)&&(fromSpace?!space.hidden:!chat.hidden&&space.hidden);
    const visible=()=>current()&&!document.hidden;
    const draftSame=()=>input.value===startingDraft&&selectedFiles.length===startingFiles.length&&selectedFiles.every((v,i)=>v===startingFiles[i]);
    const canAdd=()=>visible()&&(!book||currentClockScope()&&!activeReplyQuote)&&canStartWorkspaceCapture()&&!assistantPaused&&(chatReady||currentClockScope())&&!input.disabled&&!input.readOnly&&!readingFiles&&!composing&&!capture&&!activeCall&&!handleCallText&&!activeSendingTurn()&&(!chosen||draftSame());
    const retire=()=>{if(d.open&&!current())d.close();};
    const hide=()=>{if(document.hidden&&(busy||book||info||reviewed)&&d.open)d.close();else retire();};
    const storage=e=>{if(e.key==="chattpg-workspace-changed"&&d.open)d.close();};
    const end=()=>{if(d.open)d.close();};
    const watch=setInterval(()=>{retire();if(current()&&reviewed)add.disabled=busy||!canAdd();},200);
    window.addEventListener("threadchange",retire);window.addEventListener("workspacecontextchange",retire);window.addEventListener("storage",storage);window.addEventListener("pagehide",end);document.addEventListener("visibilitychange",hide);
    function kill(){clearTimeout(timer);timer=0;worker?.terminate();worker=null;if(pending){const reject=pending.reject;pending=null;reject(Error("Table analysis stopped."));}}
    function clearResult(){reviewed=null;resultPanel.hidden=true;canvas.hidden=true;canvas.width=1;canvas.height=1;resultTable.replaceChildren();resultInfo.textContent="";chartNotice.textContent="";}
    function clearSheet(){clearResult();info=null;editor.hidden=true;preview.replaceChildren();numeric.replaceChildren();category.replaceChildren();}
    function reset(){kill();clearSheet();source=null;sourceName="";selectedOriginal=null;book=null;workbookPanel.hidden=true;sheetSelect.replaceChildren();cachedOpt.checked=false;downloadCsv.hidden=true;}
    function cleanup(){if(closed)return;closed=true;clearInterval(watch);controller.abort();reset();if(picker)picker.value="";
        window.removeEventListener("threadchange",retire);window.removeEventListener("workspacecontextchange",retire);window.removeEventListener("storage",storage);window.removeEventListener("pagehide",end);document.removeEventListener("visibilitychange",hide);if(activePanel===d)activePanel=null;d.remove();}
    d.addEventListener("close",cleanup,{once:true});
    const sheetConfig=()=>({sheet:sheetSelect.value===""?-1:Number(sheetSelect.value),cached:cachedOpt.checked});
    const validSheet=v=>book&&Number.isSafeInteger(v.sheet)&&book.sheets.some(s=>s.index===v.sheet)&&typeof v.cached==="boolean";
    const config=()=>({numeric:numeric.value===""?-1:Number(numeric.value),category:category.value===""?null:Number(category.value),...(book?sheetConfig():{})});
    const validConfig=v=>info&&(!book||validSheet(v)&&info.sheet?.index===v.sheet&&info.cacheChoice===v.cached)&&Number.isSafeInteger(v.numeric)&&v.numeric>=0&&v.numeric<info.headers.length&&(v.category===null||Number.isSafeInteger(v.category)&&v.category>=0&&v.category<info.headers.length&&v.category!==v.numeric);
    function state(v){busy=v;start.disabled=v;if(picker)picker.disabled=v;numeric.disabled=category.disabled=v||!info;calculate.disabled=v||!validConfig(config());sheetSelect.disabled=cachedOpt.disabled=v||!book;inspectSheet.disabled=v||!validSheet(sheetConfig());
        downloadJson.disabled=v||!reviewed;downloadPng.disabled=v||!reviewed?.png;downloadCsv.disabled=v||!reviewed?.csv;add.disabled=v||!reviewed||!canAdd();}
    for(const c of [numeric,category])c.addEventListener("change",()=>{if(!busy){clearResult();status.textContent="Review the selected columns, then Analyze.";state(false);}});
    for(const sel of [sheetSelect,cachedOpt])sel.addEventListener("change",()=>{if(!busy){clearSheet();status.textContent="Review the worksheet and saved-value choice, then open it.";state(false);}});
    picker?.addEventListener("change",()=>{if(!busy){reset();status.textContent="Choose Open table to inspect the columns.";state(false);}});
    async function boundedWorkspace(path,options){
        const abort=new AbortController();let expired=false;const stop=()=>abort.abort();controller.signal.addEventListener("abort",stop,{once:true});if(controller.signal.aborted)stop();
        const t=setTimeout(()=>{expired=true;abort.abort();},SOURCE_MS);
        try{return await request(path,{...options,signal:abort.signal});}
        catch(error){if(expired){const timeout=Error("Private table source check timed out. Try again.");timeout.code="table-timeout";throw timeout;}throw error;}
        finally{clearTimeout(t);controller.signal.removeEventListener("abort",stop);}
    }
    function readLocal(file){
        return new Promise((resolve,reject)=>{
            const reader=new FileReader();let done=false,timer=0;
            const finish=(error,value)=>{if(done)return;done=true;clearTimeout(timer);controller.signal.removeEventListener("abort",stop);error?reject(error):resolve(value);};
            const stop=()=>{finish(Error("Table reading stopped."));try{reader.abort();}catch{}};
            controller.signal.addEventListener("abort",stop,{once:true});if(controller.signal.aborted){stop();return;}
            timer=setTimeout(()=>{finish(Error("Reading the local table timed out. Choose it again."));try{reader.abort();}catch{}},SOURCE_MS);
            reader.onload=()=>finish(null,reader.result);reader.onerror=()=>finish(Error("Could not read the selected table."));reader.onabort=stop;
            try{reader.readAsArrayBuffer(file);}catch(error){finish(error);}
        });
    }
    async function saved(includeBytes){
        const r=await boundedWorkspace("/api/workspace",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action:"table-device-source",id:f.id,source:f.source,includeBytes})});
        if(!visible()||!tableName(r.name)||r.name!==f.name||!Number.isSafeInteger(r.size)||r.size<1||r.size>Math.min(MAX_INPUT,ATTACHMENT_UPLOAD_BYTES)||!validDigest(r.sha256))throw Error("The saved table is unavailable or changed.");
        return r;
    }
    function checkLocalSelection(){
        if(picker&&(!selectedOriginal||picker.files[0]!==selectedOriginal))throw Error("The selected table changed. Open it again.");
    }
    async function verifySource(forDraft=false){
        if(!visible())return false;
        checkLocalSelection();
        if(f){const check=await saved(false);if(!source||check.sha256!==source.sha256||check.name!==source.name||check.size!==source.size)throw Error("The original table changed. Open it again.");}
        else if(forDraft&&owner){const data=await boundedWorkspace("/api/session",{method:"GET",cache:"no-store"});if(data?.ok!==true)throw Error("Workspace could not be confirmed.");}
        if(!visible())return false;
        checkLocalSelection();
        return !forDraft||canAdd();
    }
    function job(action,data,transfer=[]){
        return new Promise((resolve,reject)=>{
            if(!worker||pending)return reject(Error("Table processor is unavailable."));
            const id=++jobId;
            const finish=(error,value)=>{if(pending?.id!==id)return;clearTimeout(timer);timer=0;pending=null;error?reject(error):resolve(value);};
            pending={id,reject};timer=setTimeout(()=>{finish(Error("Table processing exceeded the time limit."));kill();},JOB_MS);
            worker.onerror=()=>{finish(Error("Verified table processor is unavailable."));kill();};
            worker.onmessageerror=()=>{finish(Error("Cannot read table processor response."));kill();};
            worker.onmessage=e=>{const v=e.data;if(!v||v.id!==id)return;if(v.ok!==true)return finish(Error(typeof v.message==="string"?v.message.slice(0,200):"Table processing failed."));if(v.action!==action){finish(Error("Invalid table processor response."));kill();return;}finish(null,v.data);};
            try{worker.postMessage({id,action,...data},transfer);}catch{finish(Error("Table processing failed."));kill();}
        });
    }
    function opt(select,value,label){const o=el("option",label,select);o.value=String(value);}
    async function load(){
        if(busy||!visible())return;
        const selected=chosen||picker?.files?.[0];
        if(fromChat&&xlsxName((f||selected)?.name)&&(!currentClockScope()||activeReplyQuote)){status.textContent="Open an XLSX workbook in an ordinary General chat.";return;}
        if(!f&&(!selected||!tableName(selected.name)||selected.size<1||selected.size>MAX_INPUT)){status.textContent="Choose one nonempty CSV or TSV or XLSX up to 2 MiB.";return;}
        reset();state(true);status.textContent=f?"Reading selected saved table…":"Reading selected local table…";let buffer;
        try{
            if(f){const r=await saved(true);if(!visible())return;
                if(typeof r.data!=="string"||r.data.length>Math.ceil(r.size/3)*4)throw Error("Invalid saved table response.");
                buffer=Uint8Array.from(atob(r.data),x=>x.charCodeAt(0)).buffer;
                if(buffer.byteLength!==r.size||await digest(buffer)!==r.sha256)throw Error("Saved table integrity mismatch.");
                if(!visible())return;source={name:r.name,size:r.size,sha256:r.sha256};sourceName=r.name;
            }else{selectedOriginal=selected;buffer=await readLocal(selected);sourceName=selected.name;}
            if(!visible())return;
            const xlsx=xlsxName(sourceName);
            if(xlsx&&typeof DecompressionStream!=="function")throw Error("This browser cannot decompress XLSX on device.");
            worker=new Worker(PREFIX+(xlsx?XLSX_WORKER:"worker.js"));status.textContent=xlsx?"Inspecting workbook on this device…":"Inspecting table on this device…";
            if(xlsx){
                const v=await job("open-workbook",{buffer},[buffer]);
                if(!visible()||!validBook(v))throw Error("Workbook processor returned an invalid response.");
                if(!await verifySource()||!visible())return;
                checkLocalSelection();book=v;workbookPanel.hidden=false;
                workbookDetail.textContent=v.sheets.length+" visible worksheet(s) · "+v.hidden+" hidden worksheet(s) not offered. Choose one explicit sheet.";
                opt(sheetSelect,"","Select worksheet");v.sheets.forEach(s=>opt(sheetSelect,s.index,s.label));
                status.textContent="Choose a visible worksheet; no formula calculated, upload or send.";sheetSelect.focus();return;
            }
            const v=await job("load",{buffer,delimiter:/\.tsv$/i.test(sourceName)?"\t":","},[buffer]);
            if(!visible()||!validLoad(v))throw Error("Table processor returned an invalid response.");
            if(!await verifySource()||!visible())return;
            checkLocalSelection();
            showSheet(v);
        }catch(error){if(visible()){reset();status.textContent=error.message+" No table upload attempted.";}}
        finally{if(buffer?.byteLength)try{new Uint8Array(buffer).fill(0);}catch{}if(current())state(false);else retire();}
    }
    function validBook(v){
        return v&&Array.isArray(v.sheets)&&v.sheets.length>=1&&v.sheets.length<=32&&Number.isSafeInteger(v.hidden)&&v.hidden>=0&&v.sheets.length+v.hidden<=32&&new Set(v.sheets.map(s=>s.index)).size===v.sheets.length&&
            v.sheets.every(s=>Number.isSafeInteger(s.index)&&s.index>=0&&s.index<32&&typeof s.label==="string"&&s.label.length>=1&&s.label.length<=31);
    }
    function validSheetLoad(v,cfg){
        const selected=book?.sheets.find(s=>s.index===cfg.sheet);
        return selected&&validLoad(v)&&v.sheet?.index===selected.index&&v.sheet.label===selected.label&&/^A1:[A-Z]{1,2}[0-9]{1,4}$/.test(v.sheet.range)&&
            v.sheet.range==="A1:"+(v.headers.length<=26?String.fromCharCode(64+v.headers.length):"A"+String.fromCharCode(38+v.headers.length))+(v.rows+1)&&Number.isSafeInteger(v.sheet.cached)&&v.sheet.cached>=0&&v.sheet.cached<=(v.rows+1)*v.headers.length&&(cfg.cached||!v.sheet.cached)&&
            (v.csv===null||typeof v.csv==="string"&&new TextEncoder().encode(v.csv).byteLength<=MAX_INPUT);
    }
    function showSheet(v){
        info=v;desc.textContent=(v.sheet?"Worksheet "+v.sheet.label+" ("+v.sheet.range+") · "+v.sheet.cached+" saved formula value(s)"+(v.sheet.cached?" may be stale; not recalculated. ":" — "):"")+v.rows+" data records · "+v.headers.length+" columns. First "+v.preview.length+" records (long cells shortened in this preview).";
        const headers=v.headers.map((name,i)=>(i+1)+". "+name);appendTable(preview,headers,v.preview);
        opt(numeric,"","Select numeric column");opt(category,"","No grouping");
        headers.forEach((name,i)=>{opt(numeric,i,name);opt(category,i,name);});
        downloadCsv.hidden=!v.sheet;editor.hidden=false;status.textContent="Choose the numeric column explicitly. Nothing uploaded or sent.";numeric.focus();
    }
    async function loadSheet(){
        const cfg=sheetConfig(),snapshot=book;
        if(busy||!visible()||!validSheet(cfg))return;
        clearSheet();state(true);status.textContent="Reading selected worksheet on this device…";let parsing=false;
        try{
            if(!await verifySource()||!visible()||book!==snapshot)return;
            if(JSON.stringify(cfg)!==JSON.stringify(sheetConfig()))throw Error("Selected worksheet or saved-value choice changed. Open it again.");
            parsing=true;const v=await job("load-sheet",cfg);parsing=false;
            if(!visible()||book!==snapshot||!validSheetLoad(v,cfg))throw Error("Invalid worksheet response.");
            if(!await verifySource()||!visible()||book!==snapshot)return;
            checkLocalSelection();if(JSON.stringify(cfg)!==JSON.stringify(sheetConfig()))throw Error("Selected worksheet or saved-value choice changed. Open it again.");
            showSheet({...v,cacheChoice:cfg.cached});
        }catch(error){if(visible()){if(!worker||f&&!parsing&&error.code!=="table-timeout")reset();else clearSheet();status.textContent=error.message;}}
        finally{if(current())state(false);else retire();}
    }
    async function runAnalysis(){
        if(busy||!visible()||!validConfig(config()))return;
        const cfg=config(),snapshot=info;clearResult();state(true);status.textContent="Calculating selected column statistics…";
        try{
            const r=await job("analyze",cfg);if(!visible()||snapshot!==info||!validResult(r,snapshot,cfg))throw Error("Invalid analysis response.");
            if(!await verifySource()||!visible()||info!==snapshot)return;
            checkLocalSelection();
            if(JSON.stringify(cfg)!==JSON.stringify(config())){clearResult();status.textContent="Selected columns changed. Analyze again.";return;}
            if(r.invalid||!r.valid){status.textContent=r.valid+" valid numbers, "+r.missing+" missing, "+r.invalid+" invalid"+(r.invalidRows.length?". Invalid data record numbers: "+r.invalidRows.join(", "):"")+". "+(r.invalid?"Fix nonnumeric cells or choose another numeric column.":"No numeric values to analyze.");return;}
            const report={format:"chattpg-table-analysis-v1",sourceFile:sourceName,...(snapshot.sheet?{worksheet:snapshot.sheet,formulaValues:"Saved values only; may be stale, never recalculated."}:{}),...r,notes:{numeric:"Plain decimal strings; blanks excluded; invalid values stop analysis.",mean:"Rounded half away from zero to 6 decimal places only when needed.",median:"Exact midpoint; may contain 7 decimal places.",groups:"First 12 categories with valid numeric values in source order; remaining categories combined. Group counts and sums include valid numeric rows only."}};
            const json=new Blob([JSON.stringify(report,null,2)+"\n"],{type:"application/json;charset=utf-8"});if(json.size>MAX_REPORT)throw Error("The report exceeds its output limit.");
            let png=null,chartError="";
            try{drawChart(canvas,r,snapshot.sheet);png=await pngFrom(canvas);}catch(error){chartError=error.message;canvas.width=1;canvas.height=1;}
            if(!visible()||info!==snapshot)return;
            checkLocalSelection();
            if(JSON.stringify(cfg)!==JSON.stringify(config())){clearResult();status.textContent="Selected columns changed. Analyze again.";return;}
            if(!await verifySource()||!visible()||info!==snapshot)return;
            checkLocalSelection();
            if(JSON.stringify(cfg)!==JSON.stringify(config())){clearResult();status.textContent="Selected columns changed. Analyze again.";return;}
            const csv=snapshot.sheet&&snapshot.csv!==null?new Blob([snapshot.csv],{type:"text/csv;charset=utf-8"}):null;
            reviewed={report,json,png,csv,summary:summaryText(r,snapshot.sheet),config:JSON.stringify(cfg)};
            resultInfo.textContent=r.valid+" valid numbers · "+r.missing+" missing · 0 invalid";
            appendTable(resultTable,["Statistic","Value"],[["Sum",r.sum],["Minimum",r.min],["Maximum",r.max],["Mean"+(r.meanRounded?" (rounded to 6 decimals)":""),r.mean],["Median",r.median]]);
            if(r.categoryColumn)appendTable(resultTable,["Category","Sum","Valid numbers"],r.groups.map((g,i)=>[(i+1)+". "+labelOf(g),g.sum,g.count]));
            canvas.hidden=!png;chartNotice.textContent=png?"Bars represent the reviewed statistics or grouped sums. Long labels may be shortened; exact values and full labels are in the tables and JSON.":chartError+" JSON report remains available.";
            resultPanel.hidden=false;status.textContent="Review the analysis. No data sent to a model."+(snapshot.sheet&&!csv?" CSV copy refused: unsupported formula-like text; JSON/PNG remain available.":"");
        }catch(error){if(visible()){if(!worker||f&&error.code!=="table-timeout")reset();else clearResult();status.textContent=error.message;}}
        finally{if(current())state(false);else retire();}
    }
    async function finish(kind){
        if(busy||!reviewed||!visible()||kind==="draft"&&!canAdd()||kind==="png"&&!reviewed.png||kind==="csv"&&!reviewed.csv)return;
        const snap=reviewed,before=input.value,files=[...selectedFiles];state(true);
        try{
            if(!await verifySource(kind==="draft")||!visible()||reviewed!==snap||kind==="draft"&&!canAdd())return;
            checkLocalSelection();
            if(JSON.stringify(config())!==snap.config){clearResult();status.textContent="Selected columns changed. Analyze again.";return;}
            if(kind==="draft"){
                if(input.value!==before||files.length!==selectedFiles.length||!files.every((v,i)=>v===selectedFiles[i])){status.textContent="The draft changed. Review and click again.";return;}
                const next=before+(before&&!before.endsWith("\n")?"\n\n":"")+snap.summary;
                if(next.length>input.maxLength){status.textContent="Make room in your draft before adding this full summary. Your existing message is unchanged.";return;}
                if(chosen){selectedFiles=selectedFiles.filter(v=>v!==chosen);renderAttachments();syncSendButton();}
                input.value=next;
                if(fromSpace){d.close();closeSpaceView();}
                window.notePrivateReviewedDraft?.(next,fromSpace?{owner,context,thread,epoch,generation,view}:null);
                input.dispatchEvent(new Event("input",{bubbles:true}));if(!fromSpace)d.close();input.focus();
                showTurnStatus("Reviewed summary added to your draft only. Nothing uploaded or sent.");
            }else{
                const url=URL.createObjectURL(kind==="png"?snap.png:kind==="csv"?snap.csv:snap.json),a=el("a",null,d);a.href=url;a.download=safeName(snap.report.worksheet?sourceName.replace(/\.xlsx$/i,"")+" - "+snap.report.worksheet.label:sourceName,kind);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
                status.textContent="Reviewed "+(kind==="png"?"PNG chart":kind==="csv"?"selected-sheet CSV copy":"JSON report")+" downloaded. Original unchanged; no model used.";
            }
        }catch(error){if(visible()){if(error.code!=="table-timeout")reset();status.textContent=error.message;}}
        finally{if(current())state(false);}
    }
    state(false);d.showModal();(picker||start).focus();return true;
}
window.openTableDevice=open;
})();
