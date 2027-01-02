/* Closed rational polynomial sampling. No arbitrary expressions, network or
   provider. The worker uses Horner; the review recomputes original terms. */
(()=>{
"use strict";
const MAX_QUERY=180,MAX_TERMS=16,MAX_BITS=128,INTERMEDIATE=256,STEPS=100,JSON_CAP=131072;
const W=1024,H=640,L=142,R=984,T=132,B=490;
const fail=()=>{throw Error("Unsupported bounded polynomial plot.");};
const abs=n=>n<0n?-n:n,bits=n=>abs(n).toString(2).length;
function limited(n){if(typeof n!=="bigint"||bits(n)>INTERMEDIATE)fail();return n;}
function gcd(a,b){a=abs(a);b=abs(b);while(b){const r=a%b;a=b;b=r;}return a||1n;}
function f(n,d=1n){
    n=limited(n);d=limited(d);if(!d)fail();
    if(d<0n){n=-n;d=-d;}
    const g=gcd(n,d);n/=g;d/=g;
    if(bits(n)>MAX_BITS||bits(d)>MAX_BITS)fail();
    return [n,d];
}
const ZERO=f(0n),ONE=f(1n);
const neg=a=>f(-a[0],a[1]);
const add=(a,b)=>f(limited(limited(a[0]*b[1])+limited(b[0]*a[1])),limited(a[1]*b[1]));
const sub=(a,b)=>add(a,neg(b));
const mul=(a,b)=>f(limited(a[0]*b[0]),limited(a[1]*b[1]));
const div=(a,b)=>f(limited(a[0]*b[1]),limited(a[1]*b[0]));
const cmp=(a,b)=>{const x=limited(a[0]*b[1]),y=limited(b[0]*a[1]);return x<y?-1:x>y?1:0;};
const fmt=a=>a[1]===1n?String(a[0]):String(a[0])+"/"+String(a[1]);
const pow=(a,n)=>{if(!Number.isInteger(n)||n<0||n>8)fail();let r=ONE;for(let i=0;i<n;i++)r=mul(r,a);return r;};
const canonical=s=>{
    if(typeof s!=="string"||! /^-?(?:0|[1-9][0-9]{0,38})(?:\/[1-9][0-9]{0,38})?$/.test(s))fail();
    const p=s.split("/"),a=f(BigInt(p[0]),p.length===2?BigInt(p[1]):1n);if(fmt(a)!==s)fail();return a;
};
const NUM="(?:[0-9]{1,12}(?:\\.[0-9]{1,12})?|\\.[0-9]{1,12})";
const VARIABLE="x(?: *(?:\\^|\\*\\*) *(?<power>[0-8]))?";
const patterns=[
    new RegExp("^\\( *(?<num>"+NUM+") */ *(?<den>"+NUM+") *\\) *\\*? *"+VARIABLE+"$"),
    new RegExp("^(?<num>"+NUM+") */ *(?<den>"+NUM+") *\\* *"+VARIABLE+"$"),
    new RegExp("^(?<num>"+NUM+") *\\*? *"+VARIABLE+"$"),
    new RegExp("^"+VARIABLE+"(?: */ *(?<den>"+NUM+"))?$"),
    new RegExp("^(?<num>"+NUM+")(?: */ *(?<den>"+NUM+"))?$")
];
const endpoint="(?:[+\\-]?"+NUM+"(?: */ *"+NUM+")?)";
const endpointRE=new RegExp("^(?<sign>[+\\-]?)(?<num>"+NUM+")(?: */ *(?<den>"+NUM+"))?$");
const english=new RegExp("^plot +y *= *(.+?) +from +x *= *("+endpoint+") +to +("+endpoint+")$","i");
const tamil=new RegExp("^வரைபடம் வரையவும்: *y *= *(.+?) *; *x *= *("+endpoint+") +முதல் +("+endpoint+") +வரை$","u");
const isExplicit=text=>/^plot +y(?: *=|$)/i.test(text)||text.startsWith("வரைபடம் வரையவும்:");
function intent(raw){
    if(typeof raw!=="string")return false;
    const prefix=[...raw.trimStart()].slice(0,MAX_QUERY+1).join("").trim().replace(/\s+/gu," ");
    return [""," "].some(s=>isExplicit(prefix.replace(/\p{C}/gu,s).trim()));
}
const symbols=text=>text.replace(/[−×÷⁰¹²³⁴⁵⁶⁷⁸]/gu,c=>({"−":"-","×":"*","÷":"/","⁰":"^0","¹":"^1","²":"^2","³":"^3","⁴":"^4","⁵":"^5","⁶":"^6","⁷":"^7","⁸":"^8"}[c]));
function number(raw){
    const digits=raw.replace(".","");if(digits.length<1||digits.length>12||! /^[0-9]+$/.test(digits))fail();
    const decimal=raw.includes(".")?raw.split(".")[1].length:0;
    return f(BigInt(digits),10n**BigInt(decimal));
}
function endValue(raw){
    const m=endpointRE.exec(raw.trim());if(!m)fail();
    let v=number(m.groups.num);if(m.groups.den)v=div(v,number(m.groups.den));if(m.groups.sign==="-")v=neg(v);return v;
}
function parseTerm(raw,sign){
    for(const pattern of patterns){
        const m=pattern.exec(raw.trim());if(!m)continue;
        const fields=m.groups;let coefficient=fields.num?number(fields.num):ONE;
        if(fields.den)coefficient=div(coefficient,number(fields.den));
        const degree=raw.includes("x")?Number(fields.power??1):0;
        return {coefficient:sign<0?neg(coefficient):coefficient,degree};
    }
    fail();
}
function terms(expression){
    if(!expression||! /^[0-9x +\-*/^().]+$/.test(expression))fail();
    let pieces=expression.trim().split(/([+-])/),sign=1;
    if(!pieces[0].trim()){if(pieces.length<3)fail();sign=pieces[1]==="-"?-1:1;pieces=pieces.slice(2);}
    if((pieces.length+1)/2>MAX_TERMS)fail();
    const result=[];
    for(let i=0;i<pieces.length;i+=2){
        if(!pieces[i].trim())fail();result.push(parseTerm(pieces[i],sign));
        if(i+1<pieces.length)sign=pieces[i+1]==="-"?-1:1;
    }
    return result;
}
function parse(raw){
    if(typeof raw!=="string"||[...raw].length<1||[...raw].length>MAX_QUERY||/\p{C}/u.test(raw))fail();
    const text=symbols(raw.trim().replace(/\s+/gu," "));
    const en=english.exec(text),ta=tamil.exec(text),m=en||ta;if(!m)fail();
    const expression=m[1].trim(),lo=endValue(m[2]),hi=endValue(m[3]);
    if(cmp(lo,f(-100n))<0||cmp(hi,f(100n))>0||cmp(lo,hi)>=0)fail();
    const source=terms(expression),coeff=Array.from({length:9},()=>ZERO);
    for(const item of source)coeff[item.degree]=add(coeff[item.degree],item.coefficient);
    return {tamil:Boolean(ta),expression,lo,hi,source,coeff};
}
function horner(coeff,x){let y=ZERO;for(let i=8;i>=0;i--)y=add(mul(y,x),coeff[i]);return y;}
function direct(source,x){let y=ZERO;for(const item of source)y=add(y,mul(item.coefficient,pow(x,item.degree)));return y;}
function calculate(raw,method){
    const q=parse(raw),step=div(sub(q.hi,q.lo),f(BigInt(STEPS))),points=[];
    for(let i=0;i<=STEPS;i++){
        const x=add(q.lo,mul(step,f(BigInt(i))));
        if(i===0&&cmp(x,q.lo)!==0||i===STEPS&&cmp(x,q.hi)!==0)fail();
        const y=method==="worker"?horner(q.coeff,x):direct(q.source,x);
        points.push({index:i,x:fmt(x),y:fmt(y)});
    }
    const result={version:1,expression:q.expression,tamil:q.tamil,domain:{min:fmt(q.lo),max:fmt(q.hi)},coefficients:q.coeff.map(fmt),points};
    if(new TextEncoder().encode(JSON.stringify(result)).length>JSON_CAP)fail();return result;
}
function verify(raw,data){
    try{
        const keys=(v,w)=>v&&typeof v==="object"&&!Array.isArray(v)&&Object.keys(v).sort().join(",")===w;
        const rationalText=v=>typeof v==="string"&&v.length<=80;
        if(!keys(data,"coefficients,domain,expression,points,tamil,version")||data.version!==1||typeof data.tamil!=="boolean"||
           typeof data.expression!=="string"||data.expression.length>MAX_QUERY*2||!keys(data.domain,"max,min")||
           !rationalText(data.domain.min)||!rationalText(data.domain.max)||!Array.isArray(data.coefficients)||data.coefficients.length!==9||
           !data.coefficients.every(rationalText)||!Array.isArray(data.points)||data.points.length!==STEPS+1||
           !data.points.every((p,i)=>keys(p,"index,x,y")&&p.index===i&&rationalText(p.x)&&rationalText(p.y)))return false;
        // Compare an independently evaluated per-original-term result, not
        // only returned coefficients, point count or worker-supplied digest.
        return JSON.stringify(data)===JSON.stringify(calculate(raw,"review"));
    }catch{return false;}
}
function offset(value,lo,hi,pixels){
    const ratio=div(sub(value,lo),sub(hi,lo));
    if(cmp(ratio,ZERO)<0||cmp(ratio,ONE)>0)fail();
    const num=limited(ratio[0]*BigInt(pixels)),den=ratio[1];
    const rounded=limited(limited(2n*num)+den)/limited(2n*den);
    if(rounded<0n||rounded>BigInt(pixels))fail();return Number(rounded);
}
function geometry(data){
    const lo=canonical(data.domain.min),hi=canonical(data.domain.max);
    if(cmp(lo,hi)>=0)fail();let ymin=ZERO,ymax=ZERO;
    const points=data.points.map(p=>({index:p.index,x:canonical(p.x),y:canonical(p.y)}));
    for(const p of points){if(cmp(p.y,ymin)<0)ymin=p.y;if(cmp(p.y,ymax)>0)ymax=p.y;}
    if(cmp(ymin,ymax)===0){ymin=f(-1n);ymax=ONE;}
    const x=v=>L+offset(v,lo,hi,R-L),y=v=>B-offset(v,ymin,ymax,B-T);
    return {width:W,height:H,left:L,right:R,top:T,bottom:B,ymin:fmt(ymin),ymax:fmt(ymax),
        zeroX:cmp(lo,ZERO)<=0&&cmp(hi,ZERO)>=0?x(ZERO):null,zeroY:y(ZERO),
        points:points.map(p=>({index:p.index,px:x(p.x),py:y(p.y)}))};
}
Object.defineProperty(globalThis,"PlotMath",{value:Object.freeze({intent,parse,compute:raw=>calculate(raw,"worker"),verify,geometry,steps:STEPS,jsonCap:JSON_CAP}),writable:false,configurable:false});
})();
