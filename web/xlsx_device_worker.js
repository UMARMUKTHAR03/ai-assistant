/* Small read-only OOXML subset. Classic worker; no URL, network, eval, Office or formula engine.
   Uses verified SAX 2.0.1 and browser raw DEFLATE, not a general ZIP/XML/workbook library. */
const DeviceXlsx=(()=>{
"use strict";
const S="http://schemas.openxmlformats.org/spreadsheetml/2006/main",R="http://schemas.openxmlformats.org/package/2006/relationships",O="http://schemas.openxmlformats.org/officeDocument/2006/relationships",C="http://schemas.openxmlformats.org/package/2006/content-types",XMLNS="http://www.w3.org/2000/xmlns/";
const CAP=2097152,PART=2097152,TOTAL=8388608,MAX_ENTRIES=100,MAX_NODE=110000,MAX_SHEETS=32;
const fail=m=>{throw Error(m);},check=(v,m)=>{if(!v)fail(m);},bad="Unsupported or invalid XLSX workbook.";
const uint=(s,max)=>typeof s==="string"&&/^(?:0|[1-9][0-9]{0,8})$/.test(s)&&Number(s)<=max?Number(s):fail(bad);
const clean=s=>typeof s==="string"&&s.length<=2000&&!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]|_x[0-9a-f]{4}_/iu.test(s);
const plain=s=>/^[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?$/.test(s);
const textDecode=b=>{try{return new TextDecoder("utf-8",{fatal:true}).decode(b);}catch{fail("XLSX requires valid UTF-8 XML.");}};
const ctBase="application/vnd.openxmlformats-officedocument.";
function fileKind(n){
 if(n==="[Content_Types].xml")return ["Types",C,""];
 if(n==="_rels/.rels"||n==="xl/_rels/workbook.xml.rels")return ["Relationships",R,"application/vnd.openxmlformats-package.relationships+xml"];
 const sheetTypes={
  "xl/workbook.xml":["workbook",ctBase+"spreadsheetml.sheet.main+xml"],
  "xl/styles.xml":["styleSheet",ctBase+"spreadsheetml.styles+xml"],
  "xl/sharedStrings.xml":["sst",ctBase+"spreadsheetml.sharedStrings+xml"],
  "xl/calcChain.xml":["calcChain",ctBase+"spreadsheetml.calcChain+xml"]
 };
 if(Object.hasOwn(sheetTypes,n))return [sheetTypes[n][0],S,sheetTypes[n][1]];
 if(/^xl\/worksheets\/sheet[1-9][0-9]{0,2}\.xml$/.test(n))return ["worksheet",S,ctBase+"spreadsheetml.worksheet+xml"];
 if(n==="xl/theme/theme1.xml")return ["theme","http://schemas.openxmlformats.org/drawingml/2006/main",ctBase+"theme+xml"];
 if(n==="docProps/core.xml")return ["coreProperties","http://schemas.openxmlformats.org/package/2006/metadata/core-properties","application/vnd.openxmlformats-package.core-properties+xml"];
 if(n==="docProps/app.xml")return ["Properties","http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",ctBase+"extended-properties+xml"];
 if(n==="docProps/custom.xml")return ["Properties","http://schemas.openxmlformats.org/officeDocument/2006/custom-properties",ctBase+"custom-properties+xml"];
 fail("XLSX contains an unsupported, embedded or active package part.");
}
const crcTable=Uint32Array.from({length:256},(_,i)=>{let n=i;for(let j=0;j<8;j++)n=n&1?0xedb88320^(n>>>1):n>>>1;return n>>>0;});
function crc32(b){let c=0xffffffff;for(const x of b)c=crcTable[(c^x)&255]^(c>>>8);return (c^0xffffffff)>>>0;}
function archive(buffer){
 check(buffer instanceof ArrayBuffer&&buffer.byteLength>=22&&buffer.byteLength<=CAP,"Choose an XLSX workbook up to 2 MiB.");
 const bytes=new Uint8Array(buffer),d=new DataView(buffer),end=bytes.length-22;
 const within=(i,n)=>check(Number.isSafeInteger(i)&&Number.isSafeInteger(n)&&i>=0&&n>=0&&i+n<=bytes.length,"Malformed XLSX ZIP range.");
 const u16=i=>{within(i,2);return d.getUint16(i,true);},u32=i=>{within(i,4);return d.getUint32(i,true);};
 const name=(i,n)=>{within(i,n);check(n>=1&&n<=128,"Unsupported XLSX package name.");const s=textDecode(bytes.subarray(i,i+n));check(/^[A-Za-z0-9_./\[\]-]+$/.test(s)&&!s.startsWith("/")&&!s.includes("//")&&!s.split("/").some(x=>!x||x==="."||x===".."),"Unsupported XLSX package path.");return s;};
 function extra(i,n){within(i,n);check(n<=256,"Unsupported XLSX ZIP extras.");const limit=i+n,seen=new Set();while(i<limit){check(i+4<=limit,"Malformed XLSX ZIP extras.");const type=u16(i),size=u16(i+2);i+=4;check(i+size<=limit&&[0x5455,0x000a].includes(type)&&!seen.has(type),"Unsupported XLSX ZIP extra or ZIP64.");seen.add(type);i+=size;}}
 check(u32(end)===0x06054b50&&u16(end+4)===0&&u16(end+6)===0&&u16(end+20)===0,"Unsupported ZIP64, split, encrypted or commented XLSX package.");
 const count=u16(end+10),cdSize=u32(end+12),cdStart=u32(end+16);
 check(count===u16(end+8)&&count>=4&&count<=MAX_ENTRIES&&cdStart>0&&cdStart+cdSize===end,"Invalid XLSX central directory.");
 let at=cdStart,expanded=0;const entries=new Map(),fold=new Set(),ranges=[];
 for(let k=0;k<count;k++){
  check(at+46<=end&&u32(at)===0x02014b50,"Invalid XLSX central entry.");
  const version=u16(at+6),flags=u16(at+8),method=u16(at+10),crc=u32(at+16),packed=u32(at+20),size=u32(at+24),nl=u16(at+28),xl=u16(at+30),cl=u16(at+32),disk=u16(at+34),mode=u32(at+38)>>>16,loc=u32(at+42);
  check(version<=20&&(method===0||method===8)&&!(flags&~(method===8?0x080e:0x0808))&&disk===0&&cl===0&&(mode&0xf000)!==0xa000,"Unsupported XLSX ZIP flags or method.");
  check(nl&&at+46+nl+xl<=end&&packed>0&&size>0&&size<=PART&&packed<=CAP&&(method!==0||packed===size),"XLSX package member exceeds its size limit.");
  const path=name(at+46,nl);fileKind(path);extra(at+46+nl,xl);check(!fold.has(path.toLowerCase()),"Duplicate XLSX package member.");fold.add(path.toLowerCase());
  expanded+=size;check(expanded<=TOTAL,"XLSX expanded package exceeds 8 MiB.");
  check(loc+30<=cdStart&&u32(loc)===0x04034b50&&u16(loc+4)===version&&u16(loc+6)===flags&&u16(loc+8)===method,"XLSX local ZIP header mismatch.");
  const lcrc=u32(loc+14),lpacked=u32(loc+18),lsize=u32(loc+22),ln=u16(loc+26),le=u16(loc+28);
  check(ln===nl&&loc+30+ln+le<=cdStart&&name(loc+30,ln)===path,"XLSX local ZIP name mismatch.");extra(loc+30+ln,le);
  const start=loc+30+ln+le,stop=start+packed;check(stop<=cdStart,"XLSX ZIP compressed data out of bounds.");
  let finish=stop;
  if(flags&8){
   check((lcrc===0||lcrc===crc)&&(lpacked===0||lpacked===packed)&&(lsize===0||lsize===size),"XLSX ZIP descriptor mismatch.");
   // Descriptor signature optional; use exact central checksum/lengths, no scans.
   const p=stop+4<=cdStart&&u32(stop)===0x08074b50?stop+4:stop;
   check(p+12<=cdStart&&u32(p)===crc&&u32(p+4)===packed&&u32(p+8)===size,"Invalid XLSX ZIP data descriptor.");finish=p+12;
  }else check(lcrc===crc&&lpacked===packed&&lsize===size,"XLSX local ZIP size/checksum mismatch.");
  entries.set(path,{start,stop,size,method,crc});ranges.push([loc,finish]);at+=46+nl+xl;
 }
 check(at===end,"Unexpected XLSX directory data.");ranges.sort((a,b)=>a[0]-b[0]);let previous=0;
 for(const [a,b] of ranges){check(a===previous&&b>a,"Overlapping or unaccounted XLSX ZIP records.");previous=b;}
 check(previous===cdStart,"Unexpected XLSX ZIP contents.");
 return {bytes,entries};
}
async function readPart(zip,path){
 const e=zip.entries.get(path);check(e,bad);const packed=zip.bytes.subarray(e.start,e.stop);let body;
 if(e.method===0)body=packed.slice();
 else{
  check(typeof DecompressionStream==="function","This browser cannot decompress XLSX on device.");
  let cursor=0,used=0;const out=new Uint8Array(e.size);
  let reader;
  try{
   const source=new ReadableStream({pull(controller){if(cursor===packed.length){controller.close();return;}const end=Math.min(cursor+1024,packed.length);controller.enqueue(packed.subarray(cursor,end));cursor=end;}});
   reader=source.pipeThrough(new DecompressionStream("deflate-raw")).getReader();
   for(;;){const r=await reader.read();if(r.done)break;check(r.value instanceof Uint8Array&&used+r.value.byteLength<=e.size,"XLSX expansion exceeded declared size.");out.set(r.value,used);used+=r.value.byteLength;}
   check(used===e.size,"XLSX expanded size mismatch.");body=out;
  }catch{if(reader)try{await reader.cancel();}catch{}fail("Malformed or excessive XLSX DEFLATE member.");}
 }
 check(body.byteLength===e.size&&crc32(body)===e.crc,"XLSX ZIP checksum mismatch.");
 return body;
}
// Bound parser tokens independently of the SAX library. No DTD, comments,
// CDATA or PIs beyond the exact leading XML 1.0 UTF-8 declaration. All named
// entities case-sensitive, numerical references legal XML characters only.
function preflight(raw){
 let s=textDecode(raw);raw.fill(0);
 check(s.length<=PART&&!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/u.test(s),"Unsupported XLSX XML characters.");
 if(s.startsWith("<?xml")){const end=s.indexOf("?>");check(end>0&&end<=160&&/^<\?xml\s+version\s*=\s*(['"])1\.0\1(?:\s+encoding\s*=\s*(['"])(?:UTF-8|utf-8|UTF8|utf8)\2)?(?:\s+standalone\s*=\s*(['"])(?:yes|no)\3)?\s*\?>$/.test(s.slice(0,end+2)),"Unsupported XLSX XML declaration.");s=s.slice(end+2);}
 let tags=0,tagAt=-1,quote="",attrs=0;
 for(let i=0;i<s.length;i++){
  const c=s[i];
  if(c==="&"){
   const end=s.indexOf(";",i+1);
   check(end>i&&end-i<=12,"Invalid XLSX XML entity.");const ref=s.slice(i+1,end);
   if(!/^(?:amp|lt|gt|apos|quot)$/.test(ref)){
    check(/^#(?:[0-9]{1,7}|x[0-9a-fA-F]{1,6})$/.test(ref),"Unsupported XLSX XML entity.");
    const n=ref[1]==="x"?parseInt(ref.slice(2),16):Number(ref.slice(1));
    check(n===9||n===10||n===13||n>=32&&n<=0x10ffff&&!(n>=0x7f&&n<=0x9f)&&!(n>=0xd800&&n<=0xdfff)&&n!==0xfffe&&n!==0xffff,"Invalid XLSX XML character reference.");
   }
   i=end;continue;
  }
  if(tagAt>=0){
   check(i-tagAt<=4096,"XLSX XML token exceeds its limit.");
   if(quote){if(c===quote)quote="";else check(c!=="<","Malformed XLSX XML attribute.");}
   else if(c==="'"||c==='"'){check(++attrs<=64,"XLSX XML has too many attributes.");quote=c;}
   else if(c===">"){tagAt=-1;}
   else check(c!=="<","Malformed XLSX XML tag.");
  }else if(c==="<"){
   check(/[A-Za-z_/]/.test(s[i+1]||""),"Unsupported XLSX XML declaration or tag.");
   check(++tags<=2*MAX_NODE,"XLSX XML exceeds node budget.");tagAt=i;attrs=0;
  }
 }
 check(tagAt<0,"Incomplete XLSX XML tag.");
 return s;
}
const pathIs=(stack,...names)=>stack.length===names.length&&stack.every((t,i)=>t.uri===S&&t.local===names[i]);
function attr(t,name,uri=""){return t.attrs.get(uri+"\0"+name)??null;}
function xml(raw,path,budget,visit={}){
 const source=preflight(raw),[rootLocal,rootUri]=fileKind(path),stack=[];let roots=0,nodes=0,rootClosed=false;
 const p=DeviceSaxParser(true,{xmlns:true,strictEntities:true,maxTagDepth:32,maxBufferLength:4096,unparsedEntities:false,position:false});
 const unexpected=()=>fail("Unsupported XLSX XML declaration.");
 p.onerror=()=>fail("Malformed XLSX XML.");p.ondoctype=p.onsgmldeclaration=p.onprocessinginstruction=p.oncdata=p.oncomment=unexpected;
 p.onopentag=t=>{
  check(++nodes<=MAX_NODE&&++budget.nodes<=MAX_NODE&&stack.length<32,"XLSX XML complexity exceeds its limit.");
  const attrs=new Map();for(const a of Object.values(t.attributes)){
   check(typeof a.uri==="string"&&typeof a.local==="string"&&typeof a.value==="string"&&a.value.length<=4096,"Invalid XLSX XML attribute.");
   const key=a.uri+"\0"+a.local;check(key!=="http://www.w3.org/XML/1998/namespace\0base","Unsupported XLSX XML base URI.");check(!attrs.has(key),"Duplicate expanded XLSX XML attribute.");attrs.set(key,a.value);
  }
  check(attrs.size<=64&&/^[A-Za-z_][A-Za-z0-9_.-]{0,127}$/.test(t.local)&&typeof t.uri==="string","Unsupported XLSX XML tag.");
  const entry={name:t.name,local:t.local,uri:t.uri,attrs};stack.push(entry);
  if(stack.length===1){check(!rootClosed&&++roots===1&&entry.local===rootLocal&&entry.uri===rootUri,"Unsupported XLSX XML part type.");}
  // Alternate representations, active/embedded structures and external data
  // are not interpreted, even in an otherwise valid ordinary sheet.
  check(!/^(?:AlternateContent|externalReferences|externalReference|oleObjects|oleObject|controls|control|legacyDrawing|legacyDrawingHF|drawing|pivotTableParts|tableParts|queryTable|connections|customSheetViews|extLst|definedName|hyperlinks)$/i.test(entry.local),"Unsupported active or complex XLSX content.");
  check(!stack.slice(0,-1).some(x=>x.uri===S&&x.local==="definedNames"),"Defined XLSX names are unsupported.");
  visit.open?.(entry,stack);
 };
 p.ontext=value=>{if(!stack.length)check(!value.trim(),"Unexpected XML text outside root.");else visit.text?.(value,stack);};
 p.onclosetag=name=>{const t=stack[stack.length-1];check(t&&name===t.name,"Malformed XLSX XML closing tag.");visit.close?.(t,stack);stack.pop();if(!stack.length)rootClosed=true;};
 for(let i=0;i<source.length;){let end=Math.min(source.length,i+1024);if(end<source.length&&/[\uD800-\uDBFF]/.test(source[end-1]))end--;p.write(source.slice(i,end));i=end;}
 p.close();check(!stack.length&&roots===1&&rootClosed,"Invalid XLSX XML root.");
}
function validLabel(s,max){return clean(s)&&s.length>0&&s.length<=max&&s.trim()===s&&!/[\\\/:*?\[\]\x0a\x0d]/.test(s)&&!s.startsWith("'")&&!s.endsWith("'");}
const activeFormula=s=>s.length>500||/[\[\]|!@{}]|(?:^|[^A-Za-z0-9_.])(?:WEBSERVICE|HYPERLINK|RTD|DDE|IMAGE|CUBE[A-Z]*|CALL|REGISTER(?:\.ID)?|EXEC|SQL\.REQUEST|STOCKHISTORY|FILTERXML|INDIRECT|PY|EVALUATE|RUN|SET\.NAME|SET\.VALUE)\s*\(/i.test(s);
function checkFormula(s){
 check(s.trim()&&!activeFormula(s)&&/^[A-Za-z0-9_$()., :+\-*/^%<>=]+$/.test(s),"Unsupported external, active or complex XLSX formula.");
 // No formula evaluation. Restrict even cached formulas to a small ordinary
 // syntax/function set; prefixed or unknown active functions never qualify.
 for(const m of s.matchAll(/[A-Za-z_][A-Za-z0-9_.]*/g)){
  const token=m[0],after=s.slice(m.index+token.length);
  if(/^\s*\(/.test(after))check(["SUM","AVERAGE","MIN","MAX","COUNT","COUNTA","ROUND","ABS","IF","AND","OR","NOT"].includes(token.toUpperCase()),"Unsupported XLSX formula function.");
  else check(/^[A-Za-z]{1,3}[1-9][0-9]{0,6}$/.test(token)||/^[A-Za-z]{1,3}$/.test(token)&&/^\$[1-9][0-9]{0,6}\b/.test(after)||["TRUE","FALSE"].includes(token.toUpperCase()),"Unsupported XLSX formula reference.");
 }
}
// Exact relationship identifiers/targets only. No URI decoding, path guessing
// or remote fetch. All recognized parts must be reachable from root/workbook.
function relPath(target,base){check(typeof target==="string"&&/^[A-Za-z0-9_./-]{1,128}$/.test(target)&&!target.includes("//")&&!target.split("/").some(x=>x===".."||x==="."),"Unsupported XLSX relationship target.");return target.startsWith("/")?target.slice(1):base+target;}
function relVisitor(map,base,zip){
 return {open(t,stack){
  if(stack.length===1)return;
  check(stack.length===2&&t.uri===R&&t.local==="Relationship","Invalid XLSX relationship.");
  const id=attr(t,"Id"),type=attr(t,"Type"),target=attr(t,"Target"),mode=attr(t,"TargetMode");
  check(typeof id==="string"&&/^[A-Za-z_][A-Za-z0-9_.-]{0,79}$/.test(id)&&!map.has(id)&&(mode===null||mode==="Internal"),"Invalid or external XLSX relationship.");
  const p=relPath(target,base);check(zip.entries.has(p)&&![...map.values()].some(v=>v.path===p),"Invalid or duplicate XLSX relationship target.");
  const root=base==="",kind=type?.startsWith(O+"/")?type.slice(O.length+1):null;
  const ok=root?(kind==="officeDocument"&&p==="xl/workbook.xml"||kind==="extended-properties"&&p==="docProps/app.xml"||kind==="custom-properties"&&p==="docProps/custom.xml"||type===R+"/metadata/core-properties"&&p==="docProps/core.xml"):
   (kind==="worksheet"&&/^xl\/worksheets\/sheet[1-9][0-9]{0,2}\.xml$/.test(p)||kind==="styles"&&p==="xl/styles.xml"||kind==="sharedStrings"&&p==="xl/sharedStrings.xml"||kind==="theme"&&p==="xl/theme/theme1.xml"||kind==="calcChain"&&p==="xl/calcChain.xml");
  check(ok,"Unsupported active or external XLSX relationship.");map.set(id,{path:p,kind});
 },text(v){check(!v.trim(),bad);}};
}
function typesVisitor(types,defaults,zip){
 return {open(t,stack){
  if(stack.length===1)return;check(stack.length===2&&t.uri===C,bad);
  if(t.local==="Default"){const ext=attr(t,"Extension"),type=attr(t,"ContentType");check((ext==="rels"&&type==="application/vnd.openxmlformats-package.relationships+xml"||ext==="xml"&&type==="application/xml")&&!defaults.has(ext),"Unsupported XLSX default content type.");defaults.set(ext,type);}
  else if(t.local==="Override"){const name=attr(t,"PartName"),type=attr(t,"ContentType");check(typeof name==="string"&&name.startsWith("/")&&name!=="/[Content_Types].xml"&&zip.entries.has(name.slice(1))&&!types.has(name.slice(1))&&fileKind(name.slice(1))[2]===type,"Unsupported XLSX content type.");types.set(name.slice(1),type);}
  else fail(bad);
 },text(v){check(!v.trim(),bad);}};
}
const emptyVisitor=()=>({});
// A selected sheet must have one simple A1-based grid. Other sheets' data is
// validated structurally but never surfaced or used for analysis.
function sheetScan(){
 let formula=null;
 return {open(t,st){if(t.uri===S&&t.local==="f"){check(pathIs(st,"worksheet","sheetData","row","c","f")&&formula===null,"Unsupported XLSX formula location.");formula="";}
   else check(formula===null,"Invalid nested formula.");},
   text(v){if(formula!==null){formula+=v;check(formula.length<=500,"XLSX formula exceeds its limit.");}},
   close(t){if(t.uri===S&&t.local==="f"){check(formula!==null,bad);checkFormula(formula);formula=null;}}};
}
function stringsVisitor(strings){
 let current=null,seenText=false;
 return {open(t,st){
  check(t.uri===S,"Unsupported shared string namespace.");
  if(st.length===1)return;
  if(pathIs(st,"sst","si")){check(current===null&&strings.length<40001,"XLSX shared strings exceed limit.");current="";seenText=false;return;}
  check(pathIs(st,"sst","si","t")&&current!==null&&!seenText,"Unsupported rich or malformed XLSX shared string.");seenText=true;
 },text(v,st){
  if(pathIs(st,"sst","si","t")){current+=v;check(clean(current),"Unsupported or oversized XLSX shared string.");}
  else check(!v.trim(),"Unexpected XLSX shared string text.");
 },close(t,st){if(pathIs(st,"sst","si")){check(seenText&&clean(current),bad);strings.push(current);current=null;}}};
}
async function open(buffer){
 const zip=archive(buffer),budget={nodes:0},root=new Map(),rels=new Map(),types=new Map(),defaults=new Map(),sheets=[],strings=[],styles=[],bases=[];let sheetLists=0,styleLists=0,baseLists=0,styleCount=null,baseCount=null,protectionCount=0;
 for(const required of ["[Content_Types].xml","_rels/.rels","xl/workbook.xml","xl/_rels/workbook.xml.rels"])check(zip.entries.has(required),bad);
 try{
  xml(await readPart(zip,"[Content_Types].xml"),"[Content_Types].xml",budget,typesVisitor(types,defaults,zip));
  xml(await readPart(zip,"_rels/.rels"),"_rels/.rels",budget,relVisitor(root,"",zip));
  xml(await readPart(zip,"xl/_rels/workbook.xml.rels"),"xl/_rels/workbook.xml.rels",budget,relVisitor(rels,"xl/",zip));
  check([...root.values()].filter(x=>x.kind==="officeDocument").length===1,bad);
  const reached=new Set(["[Content_Types].xml","_rels/.rels","xl/_rels/workbook.xml.rels",...[...root.values(),...rels.values()].map(x=>x.path)]);
  for(const name of zip.entries.keys()){
   check(reached.has(name),"XLSX contains an unbound package member.");
   if(name!=="[Content_Types].xml"){const expected=fileKind(name)[2],actual=types.get(name)||defaults.get(name.endsWith(".rels")?"rels":"xml");check(expected===actual,"XLSX package content type mismatch.");}
   if(["[Content_Types].xml","_rels/.rels","xl/_rels/workbook.xml.rels"].includes(name))continue;
   let visitor=emptyVisitor();
   if(name==="xl/workbook.xml"){
    const ids=new Set(),labels=new Set(),sheetIds=new Set();
    visitor={open(t,st){
     if(t.local==="sheets"){check(pathIs(st,"workbook","sheets")&&++sheetLists===1,"Invalid XLSX sheets container.");}
     if(t.local==="workbookProtection"){
      check(pathIs(st,"workbook","workbookProtection")&&++protectionCount===1,"Invalid XLSX workbook protection.");
      // Empty protection record is normal OpenXML. Active lock/password/hash
      // attributes are unsupported; do not silently present protected content.
      for(const [key,value] of t.attrs)check(key.startsWith(XMLNS+"\0")||
          ["\0lockStructure","\0lockWindows","\0lockRevision"].includes(key)&&["0","false"].includes(value),"Protected XLSX workbooks are unsupported.");
     }else check(!st.slice(0,-1).some(x=>x.uri===S&&x.local==="workbookProtection"),"Protected or malformed XLSX workbook.");
     if(t.local==="sheet"){
      check(pathIs(st,"workbook","sheets","sheet")&&sheets.length<MAX_SHEETS,bad);
      const id=attr(t,"id",O),rid=attr(t,"sheetId"),label=attr(t,"name"),state=attr(t,"state")??"visible",rel=rels.get(id);
      check(typeof id==="string"&&rel?.kind==="worksheet"&&!ids.has(id)&&uint(rid,999999)>0&&!sheetIds.has(rid)&&validLabel(label,31)&&!labels.has(label.toLowerCase())&&["visible","hidden","veryHidden"].includes(state),"Invalid or duplicate XLSX sheet.");
      ids.add(id);sheetIds.add(rid);labels.add(label.toLowerCase());sheets.push({index:sheets.length,label,path:rel.path,state});
     }
    },text(v,st){if(pathIs(st,"workbook","workbookProtection"))check(!v.trim(),"Protected or malformed XLSX workbook.");}};
   }else if(name==="xl/sharedStrings.xml")visitor=stringsVisitor(strings);
   else if(name==="xl/styles.xml")visitor={open(t,st){
    if(t.uri===S&&t.local==="numFmt")check(pathIs(st,"styleSheet","numFmts","numFmt")&&uint(attr(t,"numFmtId"),65535)>=164,"Unsupported XLSX format ID override.");
    if(pathIs(st,"styleSheet","cellStyleXfs")){check(++baseLists===1,bad);baseCount=attr(t,"count");}
    if(pathIs(st,"styleSheet","cellXfs")){check(++styleLists===1,bad);styleCount=attr(t,"count");}
    if(pathIs(st,"styleSheet","cellStyleXfs","xf")){check(bases.length<500,"XLSX styles exceed limit.");bases.push(uint(attr(t,"numFmtId"),65535));}
    if(pathIs(st,"styleSheet","cellXfs","xf")){check(styles.length<500,"XLSX styles exceed limit.");styles.push({num:uint(attr(t,"numFmtId"),65535),base:uint(attr(t,"xfId")??"0",499)});}
   }};
   else if(fileKind(name)[0]==="worksheet")visitor=sheetScan();
   xml(await readPart(zip,name),name,budget,visitor);
  }
  check(sheetLists===1&&sheets.length>0&&sheets.length===[...rels.values()].filter(x=>x.kind==="worksheet").length&&sheets.some(s=>s.state==="visible"),"No available visible worksheet.");
  if(zip.entries.has("xl/styles.xml")){
   check(styleLists===1&&baseLists===1&&styles.length>0&&bases.length>0&&
      (styleCount===null||uint(styleCount,500)===styles.length)&&(baseCount===null||uint(baseCount,500)===bases.length),"Invalid XLSX styles.");
   for(let i=0;i<styles.length;i++){const v=styles[i];check(v.base<bases.length,bad);styles[i]=[0,1,2,3,4].includes(bases[v.base])?v.num:-1;}
  }else styles.push(0);
  return {zip,sheets,strings,styles};
 }catch(error){zip.bytes.fill(0);throw error;}
}
function list(book){return {sheets:book.sheets.filter(s=>s.state==="visible").map(s=>({index:s.index,label:s.label})),hidden:book.sheets.filter(s=>s.state!=="visible").length};}
function colNumber(ref,row){const m=/^([A-Z]{1,2})([1-9][0-9]{0,3})$/.exec(ref||"");check(m&&Number(m[2])===row,"Invalid or excessive XLSX cell coordinate.");let col=0;for(const c of m[1])col=col*26+c.charCodeAt(0)-64;check(col<=40,"XLSX sheet exceeds 40 columns.");return col;}
function colLabel(n){return n<=26?String.fromCharCode(64+n):"A"+String.fromCharCode(64+n-26);}
function csvSafe(v){
 if(plain(v))return true;
 // Iterate Unicode code points (including supplementary format marks).
 // Normalize only the first significant code point to identify compatibility
 // formula markers; the actual exported field is never changed.
 for(const c of v){if(/[\s\p{Cf}]/u.test(c))continue;return !/^[=+\-@]/.test(c.normalize("NFKC"));}
 return true;
}
const csvCell=v=>'"'+v.replace(/"/g,'""')+'"';
async function select(book,index,allowCached){
 check(book&&Number.isSafeInteger(index)&&typeof allowCached==="boolean","Choose a visible worksheet.");
 const sheet=book.sheets.find(s=>s.index===index&&s.state==="visible");check(sheet,"Choose a visible worksheet.");
 const rows=[];let currentRow=null,lastRow=0,lastCol=0,maxCol=0,cell=null,textAt="",seenData=0,cached=0,retained=0;
 function finishCell(){
  let value="",type=cell.type;
  check(!cell.formulaSeen||allowCached,"This sheet contains formulas. Opt in to using saved (possibly stale) values; formulas are never calculated.");
  if(cell.formulaSeen){checkFormula(cell.formula);check(cell.valueSeen&&cell.value.trim(),"Formula has no usable saved value. Recalculate externally and save, or choose another sheet.");cached++;}
  if(type==="s"){check(cell.valueSeen&&!cell.formulaSeen,"Invalid shared string cell.");const i=uint(cell.value,book.strings.length-1);value=book.strings[i];check(typeof value==="string",bad);}
  else if(type==="inlineStr"){check(cell.inlineSeen&&cell.inlineTextSeen&&!cell.valueSeen&&!cell.formulaSeen,"Invalid inline string cell.");value=cell.inline;}
  else if(type==="str"){check(cell.formulaSeen&&cell.valueSeen,"Unsupported formula string cache.");value=cell.value;}
  else if(type==="b"){check(!cell.formulaSeen&&cell.valueSeen&&["0","1"].includes(cell.value),"Invalid boolean cell.");value=cell.value==="1"?"TRUE":"FALSE";}
  else if(type==="n"){
   check(!cell.inlineSeen,"Invalid numeric cell.");
   if(cell.valueSeen&&cell.value!==""){
    check([0,1,2,3,4].includes(book.styles[cell.style]),"Unsupported numeric formatting (dates, currency, percentages or custom formats).");
    // Retain exact source decimal string, not binary Number or coercion.
    check(plain(cell.value),"Unsupported XLSX numeric precision or format. Use plain decimals.");value=cell.value;
   }
  }else fail("Unsupported XLSX cell type or error value.");
  check(clean(value)&&currentRow&&lastRow>=1,"Invalid or oversized XLSX cell.");
  retained+=value.length;check(retained<=CAP,"XLSX selected sheet exceeds 2 MiB text budget.");
  currentRow[cell.col-1]=value;cell=null;
 }
 function basicStyle(t){
  const col=t.local==="col";
  // OOXML column styles use style, row/cell styles use s. Never allow
  // an unrelated or duplicate style attribute to mask the real default.
  check(attr(t,col?"s":"style")===null,"Malformed XLSX row or column style attribute.");
  const index=attr(t,col?"style":"s");
  if(index!==null){const id=uint(index,book.styles.length-1);check([0,1,2,3,4].includes(book.styles[id]),"Unsupported row or column numeric formatting (dates, currency, percentages or custom formats).");}
 }
 const visitor={
  open(t,st){
   check(!(t.uri===S&&["mergeCells","mergeCell","autoFilter","sortState","tableParts","sheetProtection","protectedRanges"].includes(t.local)),"Unsupported merged, filtered or protected XLSX sheet.");
   if(t.uri===S&&t.local==="col"){basicStyle(t);check((attr(t,"hidden")===null||["0","false"].includes(attr(t,"hidden")))&&(attr(t,"collapsed")===null||["0","false"].includes(attr(t,"collapsed")))&&!(attr(t,"width")!==null&&Number(attr(t,"width"))===0),"Hidden XLSX columns are unsupported.");}
   if(t.uri===S&&t.local==="sheetFormatPr")check(attr(t,"zeroHeight")===null||["0","false"].includes(attr(t,"zeroHeight")),"Hidden XLSX rows are unsupported.");
   if(pathIs(st,"worksheet","sheetData")){check(++seenData===1,bad);return;}
   if(st.some(x=>x.uri===S&&x.local==="sheetData")){
    check(!textAt,"Nested XLSX cell values are unsupported.");
    if(pathIs(st,"worksheet","sheetData","row")){
     basicStyle(t);
     check(!currentRow&&!cell&&(attr(t,"hidden")===null||["0","false"].includes(attr(t,"hidden")))&&
     (attr(t,"collapsed")===null||["0","false"].includes(attr(t,"collapsed")))&&!(attr(t,"ht")!==null&&Number(attr(t,"ht"))===0),"Hidden or malformed XLSX row.");
     const n=uint(attr(t,"r"),2001);check(n>lastRow&&(lastRow>0||n===1),"XLSX sheet needs an A1 header and ordered rows.");
     lastRow=n;lastCol=0;currentRow=[];return;
    }
    if(pathIs(st,"worksheet","sheetData","row","c")){
     check(currentRow&&!cell,bad);const col=colNumber(attr(t,"r"),lastRow);check(col>lastCol,"Duplicate or unordered XLSX cells.");
     lastCol=col;maxCol=Math.max(maxCol,col);check((lastRow-1)*maxCol<=40000,"XLSX selected sheet exceeds 40,000 data cells.");
     check(attr(t,"style")===null,"Malformed XLSX cell style attribute.");const style=uint(attr(t,"s")??"0",book.styles.length-1);
     cell={col,style,type:attr(t,"t")??"n",value:"",inline:"",formula:"",valueSeen:false,inlineSeen:false,inlineTextSeen:false,formulaSeen:false};return;
    }
    check(cell,"Invalid XLSX sheet data.");
    if(pathIs(st,"worksheet","sheetData","row","c","f")){
     check(!cell.formulaSeen&&!cell.valueSeen&&(attr(t,"t")===null||attr(t,"t")==="normal")&&[...t.attrs.keys()].every(k=>k.startsWith(XMLNS+"\0")||k==="\0t"),"Unsupported shared/array XLSX formula.");cell.formulaSeen=true;textAt="formula";return;
    }
    if(pathIs(st,"worksheet","sheetData","row","c","v")){
     check(!cell.valueSeen&&!cell.inlineSeen,bad);cell.valueSeen=true;textAt="value";return;
    }
    if(pathIs(st,"worksheet","sheetData","row","c","is")){check(!cell.inlineSeen&&!cell.valueSeen&&!cell.formulaSeen,bad);cell.inlineSeen=true;return;}
    if(pathIs(st,"worksheet","sheetData","row","c","is","t")){check(!cell.inlineTextSeen&&!cell.valueSeen,bad);cell.inlineTextSeen=true;textAt="inline";return;}
    fail("Unsupported rich or malformed XLSX cell structure.");
   }
   // The data structure cannot be disguised by an unexpected namespace.
   if(["sheetData","row","c","v","f","is"].includes(t.local))fail("Unexpected XLSX cell namespace or location.");
  },
  text(v,st){
   if(textAt&&cell){cell[textAt]+=v;check(cell[textAt].length<=(textAt==="formula"?500:2000),"XLSX cell exceeds text limit.");}
   else if(st.some(x=>x.uri===S&&x.local==="sheetData"))check(!v.trim(),bad);
  },
  close(t,st){
   if(textAt&&(t.local==="v"||t.local==="f"||t.local==="t"))textAt="";
   if(pathIs(st,"worksheet","sheetData","row","c"))finishCell();
   if(pathIs(st,"worksheet","sheetData","row")){check(currentRow&&!cell,bad);rows[lastRow-1]=currentRow;currentRow=null;}
  }
 };
 xml(await readPart(book.zip,sheet.path),sheet.path,{nodes:0},visitor);
 check(seenData===1&&lastRow>=2&&maxCol>=1&&maxCol*(lastRow-1)<=40000,"Choose a simple sheet with A1 headers and data rows.");
 const grid=[];for(let i=0;i<lastRow;i++)grid.push(Array.from({length:maxCol},(_,j)=>rows[i]?.[j]??""));
 check(grid[0].every(v=>v.trim()&&v.length<=160),"Each XLSX column needs a nonblank heading up to 160 characters in row 1.");
 // Every field quoted, including blank one-column records; line/quote
 // preservation uses the exact existing table parser. CSV export separate.
 const csv=grid.map(row=>row.map(csvCell).join(",")).join("\n")+"\n",buf=new TextEncoder().encode(csv);
 check(buf.byteLength<=CAP,"XLSX selected sheet exceeds the private table byte limit.");
 return {buffer:buf.buffer,sheet:{index:sheet.index,label:sheet.label,range:"A1:"+colLabel(maxCol)+lastRow,cached},csv:grid.every(row=>row.every(csvSafe))?csv:null};
}
function clear(book){if(book){book.zip.bytes.fill(0);book.strings.length=0;book.styles.length=0;book.sheets.length=0;}}
return {open,list,select,clear};
})();
