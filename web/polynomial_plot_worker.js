/* Immutable closed worker: original exact typed source only. */
(()=>{
"use strict";
let busy=false;
self.onmessage=e=>{
    const m=e.data,id=m?.id;
    if(id!==1)return;
    if(busy){self.postMessage({id,ok:false,code:"busy"});return;}
    busy=true;
    try{
        if(!m||Object.keys(m).sort().join(",")!=="action,id,message"||m.action!=="plot"||typeof m.message!=="string")throw Error("Unsupported plot.");
        const data=PlotMath.compute(m.message);
        self.postMessage({id,ok:true,kind:"polynomial-plot",data});
    }catch{self.postMessage({id,ok:false,code:"unsupported"});}
    finally{busy=false;}
};
})();
