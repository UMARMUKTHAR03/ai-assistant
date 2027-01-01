/* Pure bounded DOCX stored-record adapter for the existing exact line worker.
   Source bytes/hashes belong to the unchanged verified DOCX extraction worker;
   canonical JSON lines are a separate, typed and reversible comparison input. */
(()=>{
"use strict";
const MAX_RECORDS=1500,MAX_LINE=4096,MAX_CANONICAL=512*1024,MAX_TEXT=100000,MAX_TEXT_BYTES=262144;
const scope="Stored main-body paragraphs and simple rectangular tables in document order. Formatting, visual layout, page positions, tracked revisions, list numbering, OCR and semantic meaning are not compared.";
const scheme="One canonical JSON array per LF-terminated record: paragraph, table-start (row/column count), cell-start (one-based row/column), cell-paragraph, table-end. Exact typed record equality, no trim/case/Unicode normalization after supported XML extraction; LCS ties remove first. Table markers count as records. A removal/addition is not a semantic edit.";
const sha=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const check=(ok,msg="Invalid DOCX extraction result.")=>{if(!ok)throw Error(msg);};
const int=(v,min,max)=>Number.isSafeInteger(v)&&v>=min&&v<=max;
function prepare(v,snap){
    check(v&&v.size===snap.size&&sha(v.sha256)&&Array.isArray(v.blocks)&&v.blocks.length<=1100&&v.counts);
    const encoder=new TextEncoder(),lines=[];let paragraphs=0,tables=0,cells=0,chars=0,bytes=0,nonblank=false;
    function add(record){
        const line=JSON.stringify(record);
        check(lines.length<MAX_RECORDS&&line.length<=MAX_LINE,"DOCX comparison supports at most 1,500 records and 4,096 encoded code units per record.");
        lines.push(line);
    }
    function paragraph(kind,s){
        check(typeof s==="string"&&!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffe\uffff]/u.test(s));
        chars+=s.length;bytes+=encoder.encode(s).byteLength;nonblank||=Boolean(s.trim());
        check(++paragraphs<=1000&&chars<=MAX_TEXT&&bytes<=MAX_TEXT_BYTES,"DOCX text exceeds its review limit.");
        add([kind,s]);
    }
    for(const block of v.blocks){
        if(block?.kind==="paragraph"){paragraph("paragraph",block.text);continue;}
        check(block?.kind==="table"&&Array.isArray(block.rows)&&int(block.rows.length,1,100)&&++tables<=100);
        const columns=block.rows[0]?.length;check(int(columns,1,20));add(["table-start",block.rows.length,columns]);
        block.rows.forEach((row,i)=>{
            check(Array.isArray(row)&&row.length===columns);
            row.forEach((cell,j)=>{
                check(Array.isArray(cell)&&cell.length>0&&++cells<=2000);
                add(["cell-start",i+1,j+1]);cell.forEach(s=>paragraph("cell-paragraph",s));
            });
        });
        add(["table-end"]);
    }
    check(nonblank&&paragraphs===v.counts.paragraphs&&tables===v.counts.tables&&cells===v.counts.cells);
    const buffer=encoder.encode(lines.join("\n")+"\n").buffer;
    check(buffer.byteLength<=MAX_CANONICAL,"DOCX comparison exceeds 512 KiB of encoded records per source.");
    return {buffer,lines,meta:{size:v.size,sha256:v.sha256,paragraphs,tables,cells,recordCount:lines.length,canonicalBytes:buffer.byteLength}};
}
function combine(v,sides){
    const [left,right]=sides;
    check(v&&v.original&&v.revised&&Array.isArray(v.rows)&&v.rows.length<=2*MAX_RECORDS&&v.counts,"Invalid Word comparison.");
    function meta(canonical,side){
        check(canonical.size===side.meta.canonicalBytes&&canonical.lineCount===side.lines.length&&sha(canonical.sha256)&&canonical.bom===false&&canonical.lineEnding==="LF"&&canonical.finalNewline===true,"Invalid canonical comparison metadata.");
        return {...side.meta,canonicalSha256:canonical.sha256};
    }
    const original=meta(v.original,left),revised=meta(v.revised,right),counts={equal:0,removed:0,added:0};
    let a=0,b=0;
    const rows=v.rows.map(r=>{
        check(r&&typeof r.text==="string"&&Object.hasOwn(counts,r.kind),"Invalid Word comparison record.");
        if(r.kind==="equal"){check(r.oldLine===a+1&&r.newLine===b+1&&left.lines[a++]===r.text&&right.lines[b++]===r.text,"Stored-record replay mismatch.");}
        else if(r.kind==="removed"){check(r.oldLine===a+1&&r.newLine===null&&left.lines[a++]===r.text,"Original stored-record replay mismatch.");}
        else{check(r.oldLine===null&&r.newLine===b+1&&right.lines[b++]===r.text,"Revised stored-record replay mismatch.");}
        counts[r.kind]++;
        return {kind:r.kind,oldRecord:r.oldLine,newRecord:r.newLine,record:JSON.parse(r.text)};
    });
    check(a===left.lines.length&&b===right.lines.length&&Object.keys(counts).every(k=>counts[k]===v.counts[k]),"Incomplete Word comparison.");
    const storedEqual=!counts.removed&&!counts.added;
    check(v.byteIdentical===storedEqual&&(!storedEqual||original.canonicalSha256===revised.canonicalSha256),"Stored-record comparison mismatch.");
    const sourceDigestMatch=original.size===revised.size&&original.sha256===revised.sha256;
    check(!sourceDigestMatch||storedEqual,"Source digest and stored records disagree.");
    return {original,revised,sourceDigestMatch,storedEqual,counts,rows};
}
window.docxCompareRecords=Object.freeze({prepare,combine,scope,scheme});
})();
