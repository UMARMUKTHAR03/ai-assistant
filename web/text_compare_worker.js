/* Bounded deterministic line comparison. No model, execution, network or storage. */
"use strict";
const MAX_BYTES=512*1024,MAX_LINES=1500,MAX_LINE=4096;
function check(ok,message){if(!ok)throw Error(message);}
function parse(buffer){
    check(buffer instanceof ArrayBuffer&&buffer.byteLength<=MAX_BYTES,"Each text file must be at most 512 KiB.");
    const bytes=new Uint8Array(buffer),bom=bytes.length>=3&&bytes[0]===239&&bytes[1]===187&&bytes[2]===191;
    let text;
    try{text=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(bom?bytes.subarray(3):bytes);}
    catch{throw Error("Choose valid UTF-8 text files.");}
    check(!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/u.test(text),"Binary or unsupported control characters in text.");
    const lines=[];let start=0,eol="none";
    for(let i=0;i<text.length;i++){
        let width=0,style="";
        if(text[i]==="\r"){check(text[i+1]==="\n","Bare CR or mixed line endings are unsupported.");width=2;style="CRLF";}
        else if(text[i]==="\n"){width=1;style="LF";}
        if(width){
            check(eol==="none"||eol===style,"Bare CR or mixed line endings are unsupported.");eol=style;
            check(i-start<=MAX_LINE&&lines.length<MAX_LINES,"Each file supports up to 1,500 lines with 4,096 characters per line.");
            lines.push(text.slice(start,i));i+=width-1;start=i+1;
        }else check(i-start<MAX_LINE,"Each file supports up to 1,500 lines with 4,096 characters per line.");
    }
    if(start<text.length){check(lines.length<MAX_LINES,"Each file supports up to 1,500 lines with 4,096 characters per line.");lines.push(text.slice(start));}
    return {lines,meta:{size:bytes.length,bom,lineEnding:eol,finalNewline:text.length>0&&start===text.length,lineCount:lines.length}};
}
async function hash(buffer){return Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",buffer)),n=>n.toString(16).padStart(2,"0")).join("");}
async function compare(original,revised){
    const a=parse(original),b=parse(revised),left=a.lines,right=b.lines,n=left.length,m=right.length,stride=m+1;
    const ai=new Uint16Array(n),bi=new Uint16Array(m),tokens=new Map();
    function intern(lines,out){for(let i=0;i<lines.length;i++){const text=lines[i];let id=tokens.get(text);if(id===undefined){id=tokens.size+1;tokens.set(text,id);}out[i]=id;}}
    intern(left,ai);intern(right,bi);
    const dp=new Uint16Array((n+1)*stride);
    for(let i=n-1;i>=0;i--)for(let j=m-1;j>=0;j--){
        const p=i*stride+j;
        dp[p]=ai[i]===bi[j]?1+dp[p+stride+1]:Math.max(dp[p+stride],dp[p+1]);
    }
    const rows=[],counts={equal:0,removed:0,added:0};let i=0,j=0;
    while(i<n||j<m){
        if(i<n&&j<m&&ai[i]===bi[j]){rows.push({kind:"equal",oldLine:i+1,newLine:j+1,text:left[i]});i++;j++;counts.equal++;}
        else if(i<n&&(j===m||dp[(i+1)*stride+j]>=dp[i*stride+j+1])){rows.push({kind:"removed",oldLine:i+1,newLine:null,text:left[i++]});counts.removed++;}
        else {rows.push({kind:"added",oldLine:null,newLine:j+1,text:right[j++]});counts.added++;}
    }
    check(rows.length<=MAX_LINES*2&&counts.equal===dp[0],"Comparison failed its replay check.");
    i=0;j=0;
    for(const r of rows){
        if(r.oldLine!==null)check(r.oldLine===i+1&&left[i++]===r.text,"Original replay mismatch.");
        if(r.newLine!==null)check(r.newLine===j+1&&right[j++]===r.text,"Revised replay mismatch.");
    }
    check(i===n&&j===m,"Incomplete comparison.");
    const x=new Uint8Array(original),y=new Uint8Array(revised);
    const byteIdentical=x.length===y.length&&x.every((v,k)=>v===y[k]);
    a.meta.sha256=await hash(original);b.meta.sha256=await hash(revised);
    return {original:a.meta,revised:b.meta,byteIdentical,counts,rows};
}
self.onmessage=async event=>{
    try{
        const d=event.data;
        check(d&&Object.keys(d).length===2&&d.original instanceof ArrayBuffer&&d.revised instanceof ArrayBuffer,"Choose two text files.");
        const v=await compare(d.original,d.revised);
        self.postMessage({ok:true,result:v});
    }catch(error){self.postMessage({ok:false,message:String(error?.message||"Comparison unavailable.").slice(0,200)});}
};
