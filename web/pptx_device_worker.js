/* Strict, bounded direct slide-owned text and simple table subset.
   No Office, rendering, network, external resolution, field evaluation or model.
   ZIP/XML preflight from independently reviewed private Word reader. */
"use strict";
const P="http://schemas.openxmlformats.org/presentationml/2006/main",A="http://schemas.openxmlformats.org/drawingml/2006/main",R="http://schemas.openxmlformats.org/package/2006/relationships",O="http://schemas.openxmlformats.org/officeDocument/2006/relationships",C="http://schemas.openxmlformats.org/package/2006/content-types",XMLNS="http://www.w3.org/2000/xmlns/",XML="http://www.w3.org/XML/1998/namespace",P14="http://schemas.microsoft.com/office/powerpoint/2010/main",CORE="http://schemas.openxmlformats.org/package/2006/metadata/core-properties",APP="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",VT="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes";
const CAP=2097152,PART=2097152,TOTAL=8388608,MAX_ENTRIES=100,MAX_NODE=110000,MAX_PART_NODES=8000,MAX_SLIDES=30,MAX_SHAPES=500,MAX_PARAS=1000,MAX_CELLS=2000,MAX_TEXT=100000,MAX_TEXT_BYTES=262144;
const fail=m=>{throw Error(m);},check=(v,m)=>{if(!v)fail(m);},bad="Unsupported or invalid PPTX presentation.";
const xmlSpace=s=>/^[\x20\t\n\r]*$/.test(s);
const textDecode=b=>{try{return new TextDecoder("utf-8",{fatal:true}).decode(b);}catch{fail("PPTX requires valid UTF-8 XML.");}};
const ct="application/vnd.openxmlformats-officedocument.",ppt=ct+"presentationml.",relsMime="application/vnd.openxmlformats-package.relationships+xml";
const K={
 "[Content_Types].xml":["Types",C,"","types"],
 "_rels/.rels":["Relationships",R,relsMime,"rels"],
 "ppt/_rels/presentation.xml.rels":["Relationships",R,relsMime,"rels"],
 "ppt/presentation.xml":["presentation",P,ppt+"presentation.main+xml","presentation"],
 "ppt/presProps.xml":["presentationPr",P,ppt+"presProps+xml","presProps"],
 "ppt/viewProps.xml":["viewPr",P,ppt+"viewProps+xml","viewProps"],
 "ppt/tableStyles.xml":["tblStyleLst",A,ppt+"tableStyles+xml","tableStyles"],
 "ppt/printerSettings/printerSettings1.bin":["","",ppt+"printerSettings","printerSettings"],
 "docProps/core.xml":["coreProperties",CORE,"application/vnd.openxmlformats-package.core-properties+xml","core"],
 "docProps/app.xml":["Properties",APP,ct+"extended-properties+xml","app"],
 "docProps/thumbnail.jpeg":["","","image/jpeg","thumbnail"]
};
const numbered=[
 [/^ppt\/slides\/slide[1-9][0-9]{0,2}\.xml$/,["sld",P,ppt+"slide+xml","slide"]],
 [/^ppt\/slideMasters\/slideMaster[1-9][0-9]{0,2}\.xml$/,["sldMaster",P,ppt+"slideMaster+xml","slideMaster"]],
 [/^ppt\/slideLayouts\/slideLayout[1-9][0-9]{0,2}\.xml$/,["sldLayout",P,ppt+"slideLayout+xml","slideLayout"]],
 [/^ppt\/theme\/theme[1-9][0-9]{0,2}\.xml$/,["theme",A,ct+"theme+xml","theme"]],
 [/^ppt\/(?:slides\/_rels\/slide|slideMasters\/_rels\/slideMaster|slideLayouts\/_rels\/slideLayout)[1-9][0-9]{0,2}\.xml\.rels$/,["Relationships",R,relsMime,"rels"]]
];
function fileKind(n){if(Object.hasOwn(K,n))return K[n];for(const [re,v] of numbered)if(re.test(n))return v;fail("PPTX contains an unsupported, embedded or active package part.");}
const crcTable=Uint32Array.from({length:256},(_,i)=>{let n=i;for(let j=0;j<8;j++)n=n&1?0xedb88320^(n>>>1):n>>>1;return n>>>0;});
function crc32(b){let c=0xffffffff;for(const x of b)c=crcTable[(c^x)&255]^(c>>>8);return (c^0xffffffff)>>>0;}
function archive(buffer){
 check(buffer instanceof ArrayBuffer&&buffer.byteLength>=22&&buffer.byteLength<=CAP,"Choose a PPTX presentation up to 2 MiB.");
 const bytes=new Uint8Array(buffer),d=new DataView(buffer),end=bytes.length-22;
 const within=(i,n)=>check(Number.isSafeInteger(i)&&Number.isSafeInteger(n)&&i>=0&&n>=0&&i+n<=bytes.length,"Malformed PPTX ZIP range.");
 const u16=i=>{within(i,2);return d.getUint16(i,true);},u32=i=>{within(i,4);return d.getUint32(i,true);};
 const name=(i,n)=>{within(i,n);check(n>=1&&n<=128,"Unsupported PPTX package name.");const s=textDecode(bytes.subarray(i,i+n));check(/^[A-Za-z0-9_./\[\]-]+$/.test(s)&&!s.startsWith("/")&&!s.includes("//")&&!s.split("/").some(x=>!x||x==="."||x===".."),"Unsupported PPTX package path.");return s;};
 function extra(i,n){within(i,n);check(n<=256,"Unsupported PPTX ZIP extras.");const limit=i+n,seen=new Set();while(i<limit){check(i+4<=limit,"Malformed PPTX ZIP extras.");const type=u16(i),size=u16(i+2);i+=4;check(i+size<=limit&&[0x5455,0x000a].includes(type)&&!seen.has(type),"Unsupported PPTX ZIP extra or ZIP64.");seen.add(type);i+=size;}}
 check(u32(end)===0x06054b50&&u16(end+4)===0&&u16(end+6)===0&&u16(end+20)===0,"Unsupported ZIP64, split, encrypted or commented PPTX package.");
 const count=u16(end+10),cdSize=u32(end+12),cdStart=u32(end+16);
 check(count===u16(end+8)&&count>=3&&count<=MAX_ENTRIES&&cdStart>0&&cdStart+cdSize===end,"Invalid PPTX central directory.");
 let at=cdStart,expanded=0;const entries=new Map(),fold=new Set(),ranges=[];
 for(let k=0;k<count;k++){
  check(at+46<=end&&u32(at)===0x02014b50,"Invalid PPTX central entry.");
  const version=u16(at+6),flags=u16(at+8),method=u16(at+10),crc=u32(at+16),packed=u32(at+20),size=u32(at+24),nl=u16(at+28),xl=u16(at+30),cl=u16(at+32),disk=u16(at+34),mode=u32(at+38)>>>16,loc=u32(at+42);
  check(version<=20&&(method===0||method===8)&&!(flags&~(method===8?0x080e:0x0808))&&disk===0&&cl===0&&[0,0x8000].includes(mode&0xf000)&&!(u32(at+38)&0x10),"Unsupported PPTX ZIP flags or method.");
  check(nl&&at+46+nl+xl<=end&&packed>0&&size>0&&size<=PART&&packed<=CAP&&size<=packed*200&&(method!==0||packed===size),"PPTX package member exceeds its size limit.");
  const path=name(at+46,nl);fileKind(path);extra(at+46+nl,xl);check(!fold.has(path.toLowerCase()),"Duplicate PPTX package member.");fold.add(path.toLowerCase());
  expanded+=size;check(expanded<=TOTAL,"PPTX expanded package exceeds 8 MiB.");
  check(loc+30<=cdStart&&u32(loc)===0x04034b50&&u16(loc+4)===version&&u16(loc+6)===flags&&u16(loc+8)===method&&u16(loc+10)===u16(at+12)&&u16(loc+12)===u16(at+14),"PPTX local ZIP header mismatch.");
  const lcrc=u32(loc+14),lpacked=u32(loc+18),lsize=u32(loc+22),ln=u16(loc+26),le=u16(loc+28);
  check(ln===nl&&loc+30+ln+le<=cdStart&&name(loc+30,ln)===path,"PPTX local ZIP name mismatch.");extra(loc+30+ln,le);
  const start=loc+30+ln+le,stop=start+packed;check(stop<=cdStart,"PPTX ZIP compressed data out of bounds.");
  let finish=stop;
  if(flags&8){
   check((lcrc===0||lcrc===crc)&&(lpacked===0||lpacked===packed)&&(lsize===0||lsize===size),"PPTX ZIP descriptor mismatch.");
   // Descriptor signature optional; use exact central checksum/lengths, no scans.
   const p=stop+4<=cdStart&&u32(stop)===0x08074b50?stop+4:stop;
   check(p+12<=cdStart&&u32(p)===crc&&u32(p+4)===packed&&u32(p+8)===size,"Invalid PPTX ZIP data descriptor.");finish=p+12;
  }else check(lcrc===crc&&lpacked===packed&&lsize===size,"PPTX local ZIP size/checksum mismatch.");
  entries.set(path,{start,stop,size,method,crc});ranges.push([loc,finish]);at+=46+nl+xl;
 }
 check(at===end,"Unexpected PPTX directory data.");ranges.sort((a,b)=>a[0]-b[0]);let previous=0;
 for(const [a,b] of ranges){check(a===previous&&b>a,"Overlapping or unaccounted PPTX ZIP records.");previous=b;}
 check(previous===cdStart,"Unexpected PPTX ZIP contents.");
 return {bytes,entries};
}
async function readPart(zip,path){
 const e=zip.entries.get(path);check(e,bad);const packed=zip.bytes.subarray(e.start,e.stop);let body;
 if(e.method===0)body=packed.slice();
 else{
  check(typeof DecompressionStream==="function","This browser cannot decompress PPTX on device.");
  let cursor=0,used=0;const out=new Uint8Array(e.size);
  let reader;
  try{
   const source=new ReadableStream({pull(controller){if(cursor===packed.length){controller.close();return;}const end=Math.min(cursor+1024,packed.length);controller.enqueue(packed.subarray(cursor,end));cursor=end;}});
   reader=source.pipeThrough(new DecompressionStream("deflate-raw")).getReader();
   for(;;){const r=await reader.read();if(r.done)break;check(r.value instanceof Uint8Array&&used+r.value.byteLength<=e.size,"PPTX expansion exceeded declared size.");out.set(r.value,used);used+=r.value.byteLength;}
   check(used===e.size,"PPTX expanded size mismatch.");body=out;
  }catch{if(reader)try{await reader.cancel();}catch{}fail("Malformed or excessive PPTX DEFLATE member.");}
 }
 check(body.byteLength===e.size&&crc32(body)===e.crc,"PPTX ZIP checksum mismatch.");
 return body;
}
// Bound parser tokens independently of the SAX library. No DTD, comments,
// CDATA or PIs beyond the exact leading XML 1.0 UTF-8 declaration. All named
// entities case-sensitive, numerical references legal XML characters only.
function preflight(raw){
 let s=textDecode(raw);raw.fill(0);s=s.replace(/\r\n?/g,"\n");
 check(s.length<=PART&&!s.includes("]]>")&&!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffe\uffff]/u.test(s),"Unsupported PPTX XML characters.");
 if(s.startsWith("<?xml")){const end=s.indexOf("?>");check(end>0&&end<=160&&/^<\?xml\s+version\s*=\s*(['"])1\.0\1(?:\s+encoding\s*=\s*(['"])(?:UTF-8|utf-8|UTF8|utf8)\2)?(?:\s+standalone\s*=\s*(['"])(?:yes|no)\3)?\s*\?>$/.test(s.slice(0,end+2)),"Unsupported PPTX XML declaration.");s=s.slice(end+2);}
 let tags=0,tagAt=-1,quote="",attrs=0;
 for(let i=0;i<s.length;i++){
  const c=s[i];
  if(c==="&"){
   const end=s.indexOf(";",i+1);
   check(end>i&&end-i<=12,"Invalid PPTX XML entity.");const ref=s.slice(i+1,end);
   if(!/^(?:amp|lt|gt|apos|quot)$/.test(ref)){
    check(/^#(?:[0-9]{1,7}|x[0-9a-fA-F]{1,6})$/.test(ref),"Unsupported PPTX XML entity.");
    const n=ref[1]==="x"?parseInt(ref.slice(2),16):Number(ref.slice(1));
    check(n===9||n===10||n===13||n>=32&&n<=0x10ffff&&!(n>=0x7f&&n<=0x9f)&&!(n>=0xd800&&n<=0xdfff)&&n!==0xfffe&&n!==0xffff,"Invalid PPTX XML character reference.");
   }
   i=end;continue;
  }
  if(tagAt>=0){
   check(i-tagAt<=4096,"PPTX XML token exceeds its limit.");
   if(quote){if(c===quote)quote="";else check(c!=="<","Malformed PPTX XML attribute.");}
   else if(c==="'"||c==='"'){check(++attrs<=64,"PPTX XML has too many attributes.");quote=c;}
   else if(c===">"){tagAt=-1;}
   else check(c!=="<","Malformed PPTX XML tag.");
  }else if(c==="<"){
   check(/[A-Za-z_/]/.test(s[i+1]||""),"Unsupported PPTX XML declaration or tag.");
   check(++tags<=2*MAX_NODE,"PPTX XML exceeds node budget.");tagAt=i;attrs=0;
  }
 }
 check(tagAt<0,"Incomplete PPTX XML tag.");
 return s;
}
function attr(t,name,uri=""){return t.attrs.get(uri+"\0"+name)??null;}
function xml(raw,path,budget,visit={}){
 const source=preflight(raw),[rootLocal,rootUri]=fileKind(path),stack=[];let roots=0,nodes=0,rootClosed=false;
 const p=DeviceSaxParser(true,{xmlns:true,strictEntities:true,maxTagDepth:32,maxBufferLength:4096,unparsedEntities:false,position:false});
 const unexpected=()=>fail("Unsupported PPTX XML declaration.");
 p.onerror=()=>fail("Malformed PPTX XML.");p.ondoctype=p.onsgmldeclaration=p.onprocessinginstruction=p.oncdata=p.oncomment=unexpected;
 p.onopentag=t=>{
  check(++nodes<=MAX_PART_NODES&&++budget.nodes<=MAX_NODE&&stack.length<32,"PPTX XML complexity exceeds its limit.");
  const attrs=new Map();for(const a of Object.values(t.attributes)){
   check(typeof a.uri==="string"&&typeof a.local==="string"&&typeof a.value==="string"&&a.value.length<=4096,"Invalid PPTX XML attribute.");
   const key=a.uri+"\0"+a.local;check(key!=="http://www.w3.org/XML/1998/namespace\0base","Unsupported PPTX XML base URI.");check(!attrs.has(key),"Duplicate expanded PPTX XML attribute.");attrs.set(key,a.value);
  }
  check(attrs.size<=64&&/^[A-Za-z_][A-Za-z0-9_.-]{0,127}$/.test(t.local)&&typeof t.uri==="string","Unsupported PPTX XML tag.");
  const entry={name:t.name,local:t.local,uri:t.uri,attrs};stack.push(entry);
  if(stack.length===1){check(!rootClosed&&++roots===1&&entry.local===rootLocal&&entry.uri===rootUri,"Unsupported PPTX XML part type.");}
  visit.open?.(entry,stack);
 };
 p.ontext=value=>{if(!stack.length)check(xmlSpace(value),"Unexpected XML text outside root.");else visit.text?.(value,stack);};
 p.onclosetag=name=>{const t=stack[stack.length-1];check(t&&name===t.name,"Malformed PPTX XML closing tag.");visit.close?.(t,stack);stack.pop();if(!stack.length)rootClosed=true;};
 for(let i=0;i<source.length;){let end=Math.min(source.length,i+1024);if(end<source.length&&/[\uD800-\uDBFF]/.test(source[end-1]))end--;p.write(source.slice(i,end));i=end;}
 p.close();check(!stack.length&&roots===1&&rootClosed,"Invalid PPTX XML root.");
}
// Per-part compact bounded tree. Only one XML part materialized at a time.
// Never use DOM or general URI resolution.
function tree(raw,name,budget){
 let root=null;
 xml(raw,name,budget,{open(n,st){n.children=[];n.text="";if(st.length===1)root=n;else st.at(-2).children.push(n);},
 text(v,st){const t=st.at(-1);t.text+=v;check(t.text.length<=PART,bad);}});
 return root;
}
const q=(n,uri,local)=>n&&n.uri===uri&&n.local===local;
const plain=(n,k)=>attr(n,k);
function keys(n,list=[],extra=[]){
 const allowed=new Set([...list.map(x=>"\0"+x),...extra]);
 for(const k of n.attrs.keys())check(k.startsWith(XMLNS+"\0")||allowed.has(k),bad);
}
function nontext(n){check(xmlSpace(n.text),bad);}
function leaf(n){check(!n.children.length,bad);nontext(n);}
function one(n,uri,name,required=true){
 const a=n.children.filter(x=>q(x,uri,name));check(a.length<2&&(!required||a.length===1),bad);return a[0]||null;
}
function sequence(n,entries){
 nontext(n);let previous=-1;const counts=new Array(entries.length).fill(0);
 for(const child of n.children){
  const j=entries.findIndex(([uri,name])=>q(child,uri,name));
  check(j>=0&&j>=previous&&++counts[j]<=entries[j][3],bad);previous=j;
 }
 for(let i=0;i<entries.length;i++)check(counts[i]>=entries[i][2],bad);
}
const row=(uri,name,min=1,max=1)=>[uri,name,min,max];
const id=s=>typeof s==="string"&&/^[A-Za-z_][A-Za-z0-9_.-]{0,79}$/.test(s);
const guid=s=>typeof s==="string"&&/^\{[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\}$/i.test(s);
function uint(s,max=4294967295){check(typeof s==="string"&&/^(?:0|[1-9][0-9]{0,9})$/.test(s)&&Number(s)<=max,bad);return Number(s);}
function bool(n,k,want){const v=plain(n,k);check(v===null||(want?["1","true"]:["0","false"]).includes(v),"Hidden or malformed PPTX content is unsupported.");}
const sha=async b=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",b)),x=>x.toString(16).padStart(2,"0")).join("");
function relSource(name){
 if(name==="_rels/.rels")return "";
 const m=/^(.*)\/_rels\/([^/]+)\.rels$/.exec(name);check(m,bad);
 return m[1]+"/"+m[2];
}
function relPath(src){
 if(src==="")return "_rels/.rels";
 const i=src.lastIndexOf("/");return src.slice(0,i)+"/_rels/"+src.slice(i+1)+".rels";
}
function resolveTarget(src,type,target){
 // Explicit relative path prefixes, not generic path normalization. Absolute
 // canonical internal part names are allowed only after typed destination checks.
 check(typeof target==="string"&&target.length>0&&target.length<=128&&!target.includes("//"),bad);
 const kind=src?fileKind(src)[3]:"root";
 let path=null;
 if(target.startsWith("/"))path=target.slice(1);
 else if(kind==="root"&&!target.includes(".."))path=target;
 else if(kind==="presentation"&&!target.includes(".."))path="ppt/"+target;
 else if(["slideMaster","slideLayout","slide"].includes(kind)&&/^\.\.\/(?:slideLayouts\/slideLayout|slideMasters\/slideMaster|theme\/theme)[1-9][0-9]{0,2}\.xml$/.test(target))path="ppt/"+target.slice(3);
 check(path&&!path.split("/").some(x=>!x||x==="."||x===".."),"Unsupported PPTX relationship target.");
 const dest=fileKind(path)[3];
 const allowed={
  root:{presentation:O+"/officeDocument",thumbnail:R+"/metadata/thumbnail",core:R+"/metadata/core-properties",app:O+"/extended-properties"},
  presentation:{slide:O+"/slide",slideMaster:O+"/slideMaster",theme:O+"/theme",presProps:O+"/presProps",viewProps:O+"/viewProps",tableStyles:O+"/tableStyles",printerSettings:O+"/printerSettings"},
  slideMaster:{slideLayout:O+"/slideLayout",theme:O+"/theme"},
  slideLayout:{slideMaster:O+"/slideMaster"},
  slide:{slideLayout:O+"/slideLayout"}
 };
 check(Object.hasOwn(allowed,kind)&&Object.hasOwn(allowed[kind],dest)&&allowed[kind][dest]===type,"Unsupported active, external or mismatched PPTX relationship.");
 return {kind:dest,path};
}
function rels(root,src,zip){
 keys(root);nontext(root);
 const map=new Map(),targets=new Set();
 for(const n of root.children){
  check(q(n,R,"Relationship"),bad);keys(n,["Id","Type","Target","TargetMode"]);leaf(n);
  const key=plain(n,"Id"),mode=plain(n,"TargetMode");
  check(id(key)&&!map.has(key)&&(mode===null||mode==="Internal"),"Duplicate or external PPTX relationship.");
  const v=resolveTarget(src,plain(n,"Type"),plain(n,"Target"));
  check(zip.entries.has(v.path)&&!targets.has(v.path),"Missing or duplicate PPTX relationship target.");
  targets.add(v.path);map.set(key,v);
 }
 return map;
}
function types(root,zip){
 keys(root);nontext(root);const defaults=new Map(),overrides=new Map(),allowed={xml:"application/xml",rels:relsMime,jpeg:"image/jpeg",bin:ppt+"printerSettings"};
 for(const n of root.children){
  leaf(n);
  if(q(n,C,"Default")){
   keys(n,["Extension","ContentType"]);const e=plain(n,"Extension"),t=plain(n,"ContentType");
   check(Object.hasOwn(allowed,e)&&allowed[e]===t&&!defaults.has(e),"Unsupported PPTX default content type.");defaults.set(e,t);
  }else if(q(n,C,"Override")){
   keys(n,["PartName","ContentType"]);const path=plain(n,"PartName"),t=plain(n,"ContentType");
   check(typeof path==="string"&&path.startsWith("/")&&path!=="/[Content_Types].xml"&&zip.entries.has(path.slice(1))&&!overrides.has(path.slice(1))&&fileKind(path.slice(1))[2]===t,"Unsupported PPTX content type.");
   overrides.set(path.slice(1),t);
  }else fail(bad);
 }
 for(const path of zip.entries.keys())if(path!=="[Content_Types].xml")
  check((overrides.get(path)??defaults.get(path.split(".").at(-1)))===fileKind(path)[2],"PPTX package content type mismatch.");
}
const linked=(m,kind)=>[...(m?.values()||[])].filter(x=>x.kind===kind).map(x=>x.path);
function exactly(m,kind){const v=linked(m,kind);check(v.length===1,bad);return v[0];}
function refs(n,entry,kind,map,min,max){
 keys(n);nontext(n);const values=[],ids=new Set(),keysSeen=new Set(),paths=new Set();
 for(const child of n.children){
  check(q(child,P,entry),bad);keys(child,["id"],[O+"\0id"]);leaf(child);
  const num=uint(plain(child,"id")),rid=attr(child,"id",O),v=map?.get(rid);
  check(num>0&&id(rid)&&v?.kind===kind&&!ids.has(num)&&!keysSeen.has(rid)&&!paths.has(v.path),"Invalid or duplicate PPTX list reference.");
  if(kind==="slide")check(num>=256&&num<=2147483647,bad);
  else check(num>=2147483648,bad);
  ids.add(num);keysSeen.add(rid);paths.add(v.path);values.push(v.path);
 }
 check(values.length>=min&&values.length<=max&&values.length===linked(map,kind).length,"PPTX list or relationship count mismatch.");
 return values;
}
// Small inert formatting vocabulary. No relationship attributes, hyperlinks,
// media, arbitrary extensions or fields in slide-owned content. Namespace
// and exact allowed property nodes checked even when values aren't interpreted.
const fmtA=new Set(("bodyPr lstStyle pPr rPr endParaRPr defPPr defRPr lvl1pPr lvl2pPr lvl3pPr lvl4pPr lvl5pPr lvl6pPr lvl7pPr lvl8pPr lvl9pPr solidFill noFill schemeClr srgbClr sysClr tint shade alpha satMod latin ea cs sym buChar buFont buNone buAutoNum buSzPct buSzPts buClr spcBef spcAft lnSpc spcPct spcPts tabLst tab normAutofit noAutofit spAutoFit prstGeom avLst gd xfrm off ext chOff chExt ln prstDash round miter bevel headEnd tailEnd spLocks graphicFrameLocks graphicFrameLocks noGrp fillRef lnRef effectRef fontRef masterClrMapping overrideClrMapping tcPr lnL lnR lnT lnB lnTlToBr lnBlToTr tableStyleId").split(" "));
const fmtP=new Set(("spPr grpSpPr xfrm style clrMapOvr bg bgPr bgRef").split(" "));
const fmtAttrs=new Set(("algn anchor anchorCtr b bIns baseline cap char cx cy defTabSz eaLnBrk hangingPunct id indent kern lIns lang latinLnBrk lvl marL marR noGrp noRot noMove noResize noSelect noChangeAspect noTextEdit noEditPoints noAdjustHandles noChangeArrowheads noChangeShapeType noChangeType prst rIns rtl rtlCol smtClean sz tIns type typeface val vert x y name rot flipH flipV wrap numCol spcCol upright fromWordArt compatLnSpc fontScale lnSpcReduction u strike i dirty err smtId bmk color firstRow lastRow firstCol lastCol bandRow bandCol anchor horzOverflow vertOverflow marT marB marL marR w h algn cmpd cap pos idx ang endPos stPos len prst bx by tx1 tx2 bg1 bg2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink").split(" "));
function format(n,allowGuid=false){
 check(n.uri===A&&fmtA.has(n.local)||n.uri===P&&fmtP.has(n.local),"Unsupported PPTX formatting.");
 for(const k of n.attrs.keys())check(k.startsWith(XMLNS+"\0")||k.startsWith("\0")&&fmtAttrs.has(k.slice(1)),bad);
 if(allowGuid&&q(n,A,"tableStyleId")){check(!n.children.length&&guid(n.text),bad);return;}
 nontext(n);for(const c of n.children)format(c,allowGuid);
}
const masterP=new Set("bg bgRef bodyStyle cNvGrpSpPr cNvPr cNvSpPr cSld clrMap clrMapOvr ext extLst grpSpPr nvGrpSpPr nvPr nvSpPr otherStyle ph sldLayout sldLayoutId sldLayoutIdLst sldMaster sp spPr spTree titleStyle txBody txStyles".split(" "));
const masterA=new Set([...fmtA,..."p r t fld".split(" ")]);
const masterAttrs=new Set([...fmtAttrs,..."accent1 accent2 accent3 accent4 accent5 accent6 bg1 bg2 folHlink hlink id idx name orient preserve sz tx1 tx2 type uri matchingName showMasterSp showMasterPhAnim".split(" ")]);
const masterText=new Set(["Click to edit Master title style","Click to edit Master subtitle style","Click to edit Master text styles","Second level","Third level","Fourth level","Fifth level","1/27/13","‹#›"]);
const themeA=new Set("accent1 accent2 accent3 accent4 accent5 accent6 alpha bevelT bgFillStyleLst bodyPr camera clrScheme cs dk1 dk2 ea effectLst effectRef effectStyle effectStyleLst extraClrSchemeLst fillRef fillStyleLst fillToRect fmtScheme folHlink font fontRef fontScheme gradFill gs gsLst hlink latin lightRig lin ln lnDef lnRef lnStyleLst lstStyle lt1 lt2 majorFont minorFont objectDefaults outerShdw path prstDash rot satMod scene3d schemeClr shade solidFill sp3d spDef spPr srgbClr style sysClr theme themeElements tint".split(" "));
const themeAttrs=new Set("algn ang b blurRad cap cmpd dir dist h idx l lastClr lat lon name path pos prst r rev rig rotWithShape scaled script t typeface val w".split(" "));
function inertAttrs(n,names,extra=[]){
 for(const k of n.attrs.keys())check(k.startsWith(XMLNS+"\0")||k.startsWith("\0")&&names.has(k.slice(1))||extra.includes(k),bad);
}
function extensions(n,source){
 check(q(n,P,"extLst"),bad);keys(n);nontext(n);
 const expected=source==="presProps"?new Map([["{E76CE94A-603C-4142-B9EB-6D1370010A27}","discardImageEditData"],["{D31A062A-798A-4329-ABDD-BBA856620510}","defaultImageDpi"]]):new Map([["{BB962C8B-B14F-4D97-AF65-F5344CB8AC3E}","creationId"]]);
 const done=new Set();check(n.children.length>0&&n.children.length<=expected.size,bad);
 for(const e of n.children){
  check(q(e,P,"ext"),bad);keys(e,["uri"]);nontext(e);
  const u=plain(e,"uri"),name=expected.get(u);check(name&&!done.has(u)&&e.children.length===1&&q(e.children[0],P14,name),bad);done.add(u);
  const c=e.children[0];keys(c,["val"]);leaf(c);
  if(name==="creationId")uint(plain(c,"val"));else check(plain(c,"val")==="0","Unsupported PPTX extended metadata.");
 }
}
function templateTree(n,source,map){
 // Only known inert standard placeholder template content is tolerated.
 // Actual custom inherited text is refused rather than silently omitted.
 let layouts=null,shapeIds=new Set();
 if(source==="slideMaster")sequence(n,[row(P,"cSld"),row(P,"clrMap"),row(P,"sldLayoutIdLst"),row(P,"txStyles",0)]);
 else sequence(n,[row(P,"cSld"),row(P,"clrMapOvr",0)]);
 const common=one(n,P,"cSld");sequence(common,[row(P,"bg",0),row(P,"spTree"),row(P,"extLst",0)]);
 const shapes=one(common,P,"spTree");
 sequence(shapes,[row(P,"nvGrpSpPr"),row(P,"grpSpPr"),row(P,"sp",0,200)]);
 function walk(t,anc,placeholder=null,field=null){
  check(t.uri===P&&masterP.has(t.local)||t.uri===A&&masterA.has(t.local),"Unsupported PPTX master/layout metadata.");
  if(q(t,P,"extLst")){check(anc.length===2&&q(anc.at(-1),P,"cSld"),bad);extensions(t,source);return;}
  if(q(t,P,"ext"))fail(bad);
  if(q(t,P,"sldLayoutIdLst")){
   check(source==="slideMaster"&&anc.length===1&&!layouts,bad);layouts=refs(t,"sldLayoutId","slideLayout",map,1,32);return;
  }
  if(q(t,P,"sldLayoutId"))fail(bad);
  if(q(t,P,"cNvPr")){bool(t,"hidden",false);inertAttrs(t,new Set([...masterAttrs,"hidden"]));}
  else inertAttrs(t,masterAttrs,q(t,A,"t")?[XML+"\0space"]:[]);
  if(plain(t,"showMasterSp")!==null)bool(t,"showMasterSp",true);
  if(plain(t,"showMasterPhAnim")!==null)bool(t,"showMasterPhAnim",true);
  if(q(t,P,"cNvPr")){
   check(q(anc.at(-1),P,"nvSpPr")||q(anc.at(-1),P,"nvGrpSpPr"),bad);leaf(t);
   const i=uint(plain(t,"id"));check(i>0&&!shapeIds.has(i),bad);shapeIds.add(i);
  }
  if(q(t,P,"sp")){
   check(anc.at(-1)===shapes,bad);sequence(t,[row(P,"nvSpPr"),row(P,"spPr"),row(P,"txBody")]);
   const nv=one(t,P,"nvSpPr"),np=one(nv,P,"nvPr"),ph=one(np,P,"ph",false);
   sequence(nv,[row(P,"cNvPr"),row(P,"cNvSpPr"),row(P,"nvPr")]);sequence(np,[row(P,"ph")]);leaf(ph);
   check(ph,"Custom PPTX template shapes are unsupported.");placeholder=plain(ph,"type")??"body";
  }
  if(q(t,P,"txBody")){check(placeholder&&q(anc.at(-1),P,"sp"),bad);sequence(t,[row(A,"bodyPr"),row(A,"lstStyle"),row(A,"p",1,30)]);}
  if(q(t,A,"p")){check(q(anc.at(-1),P,"txBody"),bad);sequence(t,[row(A,"pPr",0),row(A,"r",0,20),row(A,"fld",0),row(A,"endParaRPr",0)]);}
  if(q(t,A,"r")){check(q(anc.at(-1),A,"p"),bad);sequence(t,[row(A,"rPr",0),row(A,"t")]);}
  if(q(t,A,"fld")){
   check(placeholder&&q(anc.at(-1),A,"p")&&guid(plain(t,"id"))&&((placeholder==="dt"&&plain(t,"type")==="datetimeFigureOut")||(placeholder==="sldNum"&&plain(t,"type")==="slidenum")),bad);field=plain(t,"type");sequence(t,[row(A,"rPr",0),row(A,"t")]);
  }
  if(q(t,A,"t")){
   check(placeholder&&!t.children.length&&(q(anc.at(-1),A,"r")||q(anc.at(-1),A,"fld"))&&q(anc.at(-2),A,"p")&&anc.some(v=>q(v,P,"txBody"))&&(xmlSpace(t.text)||masterText.has(t.text)),"Custom inherited PPTX template text is unsupported.");
   if(field)check(field==="datetimeFigureOut"?t.text==="1/27/13":t.text==="‹#›",bad);
   return;
  }
  nontext(t);for(const c of t.children)walk(c,[...anc,t],placeholder,field);
 }
 walk(n,[]);
 if(source==="slideMaster")check(layouts&&layouts.length,bad);
 return layouts;
}
function theme(n){check(n.uri===A&&themeA.has(n.local),bad);inertAttrs(n,themeAttrs);nontext(n);for(const c of n.children)theme(c);}
const propNodes=new Set("cSldViewPr cViewPr gridSpacing guide guideLst normalViewPr notesTextViewPr origin presentationPr restoredLeft restoredTop scale slideViewPr viewPr".split(" "));
const propAttrs=new Set("cx cy lastView orient pos snapToGrid snapToObjects sz varScale x y d n".split(" "));
function properties(n,source){
 if(source==="presProps"){
  keys(n);nontext(n);check(n.children.length<=1,bad);if(n.children.length)extensions(n.children[0],source);return;
 }
 check(n.uri===P&&propNodes.has(n.local)||n.uri===A&&["sx","sy"].includes(n.local),bad);inertAttrs(n,propAttrs);nontext(n);for(const c of n.children)properties(c,source);
}
const coreNodes=new Set("coreProperties category contentStatus created creator description identifier keywords language lastModifiedBy lastPrinted modified revision subject title version".split(" "));
const appNodes=new Set("Properties Application AppVersion Company Manager Template TotalTime Words Paragraphs Slides Notes HiddenSlides MMClips ScaleCrop HeadingPairs TitlesOfParts LinksUpToDate SharedDoc HyperlinksChanged HyperlinkBase PresentationFormat Characters CharactersWithSpaces".split(" "));
function officeProps(n,kind){
 const dc="http://purl.org/dc/elements/1.1/",terms="http://purl.org/dc/terms/";
 const allowed=kind==="core"?[CORE,dc,terms].includes(n.uri)&&coreNodes.has(n.local):n.uri===APP&&appNodes.has(n.local)||n.uri===VT&&["vector","variant","lpstr","i4","lpwstr"].includes(n.local);
 check(allowed,bad);
 const xsi="http://www.w3.org/2001/XMLSchema-instance";
 keys(n,n.uri===VT&&n.local==="vector"?["size","baseType"]:[],kind==="core"?[xsi+"\0type"]:[]);
 if(n.children.length)nontext(n);else check(n.text.length<=4096,bad);
 if(kind==="app"&&n.uri===APP&&n.local==="HyperlinkBase")check(!n.children.length&&xmlSpace(n.text),"External PPTX metadata is unsupported.");
 if(kind==="app"&&n.uri===APP&&["Notes","HiddenSlides","MMClips"].includes(n.local))check(!n.children.length&&n.text==="0","PPTX notes, hidden slides or media are unsupported.");
 for(const c of n.children)officeProps(c,kind);
}
function presentation(n,map){
 keys(n,["saveSubsetFonts","autoCompressPictures"]);sequence(n,[row(P,"sldMasterIdLst"),row(P,"sldIdLst"),row(P,"sldSz",0),row(P,"notesSz",0),row(P,"defaultTextStyle",0)]);
 const masters=refs(one(n,P,"sldMasterIdLst"),"sldMasterId","slideMaster",map,1,1);
 const slides=refs(one(n,P,"sldIdLst"),"sldId","slide",map,1,MAX_SLIDES);
 for(const c of n.children.slice(2)){
  if(q(c,P,"defaultTextStyle")){keys(c);nontext(c);for(const t of c.children)format(t);}
  else{keys(c,["cx","cy","type"]);leaf(c);check(uint(plain(c,"cx"))>0&&uint(plain(c,"cy"))>0,bad);}
 }
 return {master:masters[0],slides};
}
function state(){
 const counts={slides:0,shapes:0,paragraphs:0,tables:0,cells:0};let chars=0,bytes=0,has=false;
 const enc=new TextEncoder();
 return {counts,get has(){return has;},retain(v){
  check(typeof v==="string"&&!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffe\uffff]/u.test(v),bad);
  chars+=v.length;bytes+=enc.encode(v).byteLength;check(chars<=MAX_TEXT&&bytes<=MAX_TEXT_BYTES,"PPTX text exceeds its limit.");
  has||=Boolean(v.trim());return v;
 }};
}
function textBody(n,ns,s){
 check(q(n,ns,"txBody"),bad);keys(n);sequence(n,[row(A,"bodyPr"),row(A,"lstStyle"),row(A,"p",1,MAX_PARAS)]);
 format(n.children[0]);format(n.children[1]);const out=[];
 for(const para of n.children.slice(2)){
  keys(para);nontext(para);let text="",started=false,ended=false;
  for(const part of para.children){
   if(q(part,A,"pPr")){check(!started&&!ended,bad);started=true;format(part);}
   else if(q(part,A,"endParaRPr")){check(!ended,bad);ended=true;format(part);}
   else{
    check(!ended&&(q(part,A,"r")||q(part,A,"br")),"Unsupported PPTX paragraph field or text structure.");started=true;keys(part);nontext(part);
    if(q(part,A,"br")){sequence(part,[row(A,"rPr",0)]);if(part.children.length)format(part.children[0]);text+="\n";}
    else{
     sequence(part,[row(A,"rPr",0),row(A,"t")]);
     if(part.children.length===2)format(part.children[0]);
     const t=part.children.at(-1);keys(t,[],[XML+"\0space"]);check(!t.children.length&&(attr(t,"space",XML)===null||["preserve","default"].includes(attr(t,"space",XML))),bad);text+=t.text;
    }
    check(text.length<=MAX_TEXT,"PPTX paragraph exceeds its limit.");
   }
  }
  check(++s.counts.paragraphs<=MAX_PARAS,"PPTX contains too many paragraphs.");out.push(s.retain(text));
 }
 return out;
}
function nonvisual(n,kind,ids){
 const child=kind==="shape"?"cNvSpPr":kind==="table"?"cNvGraphicFramePr":"cNvGrpSpPr";
 keys(n);sequence(n,[row(P,"cNvPr"),row(P,child),row(P,"nvPr")]);
 const a=n.children[0];keys(a,["id","name","hidden","descr","title"]);leaf(a);bool(a,"hidden",false);
 const i=uint(plain(a,"id"));check(i>0&&!ids.has(i),bad);ids.add(i);
 const b=n.children[1];keys(b,kind==="shape"?["txBox"]:[]);nontext(b);check(b.children.length<=1,bad);
 for(const c of b.children){check(q(c,A,kind==="table"?"graphicFrameLocks":"spLocks"),bad);format(c);}
 const nv=n.children[2];keys(nv);nontext(nv);
 if(kind!=="shape")check(!nv.children.length,bad);
 else{
  check(nv.children.length<=1,bad);for(const c of nv.children){check(q(c,P,"ph"),bad);keys(c,["type","idx","sz","orient","hasCustomPrompt"]);leaf(c);if(plain(c,"idx")!==null)uint(plain(c,"idx"));if(plain(c,"hasCustomPrompt")!==null)bool(c,"hasCustomPrompt",false);}
 }
}
function tableFrame(n,s,ids){
 keys(n);sequence(n,[row(P,"nvGraphicFramePr"),row(P,"xfrm"),row(A,"graphic")]);
 nonvisual(n.children[0],"table",ids);format(n.children[1]);
 const g=n.children[2];keys(g);sequence(g,[row(A,"graphicData")]);
 const d=g.children[0];keys(d,["uri"]);check(plain(d,"uri")==="http://schemas.openxmlformats.org/drawingml/2006/table","Only simple PPTX tables are supported.");sequence(d,[row(A,"tbl")]);
 const t=d.children[0];keys(t);sequence(t,[row(A,"tblPr",0),row(A,"tblGrid"),row(A,"tr",1,100)]);
 const properties=one(t,A,"tblPr",false);if(properties){keys(properties,["firstRow","lastRow","firstCol","lastCol","bandRow","bandCol"]);nontext(properties);for(const c of properties.children)format(c,true);}
 const grid=one(t,A,"tblGrid");keys(grid);sequence(grid,[row(A,"gridCol",1,20)]);
 for(const c of grid.children){keys(c,["w"]);leaf(c);check(uint(plain(c,"w"))>0,bad);}
 const rows=[];
 for(const r of t.children.filter(v=>q(v,A,"tr"))){
  keys(r,["h"]);check(uint(plain(r,"h"))>0,bad);sequence(r,[row(A,"tc",grid.children.length,grid.children.length)]);
  const cells=[];for(const c of r.children){
   // Span/merge attributes are intentionally unsupported, even when no
   // geometry reconstruction would be required. Exact rectangular cells only.
   keys(c);sequence(c,[row(A,"txBody"),row(A,"tcPr",0)]);
   check(++s.counts.cells<=MAX_CELLS,"PPTX table cell limit exceeded.");cells.push(textBody(c.children[0],A,s));if(c.children[1])format(c.children[1]);
  }rows.push(cells);
 }
 check(++s.counts.tables<=100,"PPTX table limit exceeded.");return {kind:"table",rows};
}
function slide(n,index,s){
 keys(n,["show","showMasterSp","showMasterPhAnim"]);bool(n,"show",true);
 for(const k of ["showMasterSp","showMasterPhAnim"]){const v=plain(n,k);check(v===null||["0","1","false","true"].includes(v),bad);}
 sequence(n,[row(P,"cSld"),row(P,"clrMapOvr",0)]);if(n.children[1])format(n.children[1]);
 const cs=n.children[0];keys(cs,["name"]);sequence(cs,[row(P,"bg",0),row(P,"spTree")]);
 const bg=one(cs,P,"bg",false);if(bg)format(bg);
 const st=one(cs,P,"spTree");keys(st);nontext(st);
 check(st.children.length>=2&&q(st.children[0],P,"nvGrpSpPr")&&q(st.children[1],P,"grpSpPr"),bad);
 const ids=new Set(),blocks=[];nonvisual(st.children[0],"group",ids);format(st.children[1]);
 for(const shape of st.children.slice(2)){
  check(++s.counts.shapes<=MAX_SHAPES,"PPTX shape limit exceeded.");
  if(q(shape,P,"graphicFrame"))blocks.push(tableFrame(shape,s,ids));
  else{
   check(q(shape,P,"sp"),"Unsupported PPTX slide shape, image, group or active content.");
   keys(shape);sequence(shape,[row(P,"nvSpPr"),row(P,"spPr"),row(P,"style",0),row(P,"txBody")]);
   nonvisual(shape.children[0],"shape",ids);format(shape.children[1]);const styling=one(shape,P,"style",false);if(styling)format(styling);
   blocks.push({kind:"text",paragraphs:textBody(one(shape,P,"txBody"),P,s)});
  }
 }
 s.counts.slides++;return {index,blocks};
}
async function extract(buffer){
 const zip=archive(buffer),budget={nodes:0},maps=new Map(),reached=new Set(["[Content_Types].xml"]),s=state();
 try{
  for(const name of ["[Content_Types].xml","_rels/.rels","ppt/presentation.xml","ppt/_rels/presentation.xml.rels"])check(zip.entries.has(name),bad);
  types(tree(await readPart(zip,"[Content_Types].xml"),"[Content_Types].xml",budget),zip);
  for(const name of zip.entries.keys())if(fileKind(name)[3]==="rels"){
   const src=relSource(name);check(src===""||zip.entries.has(src)&&["presentation","slide","slideMaster","slideLayout"].includes(fileKind(src)[3]),"Orphan PPTX relationship part.");
   check(!maps.has(src),bad);maps.set(src,rels(tree(await readPart(zip,name),name,budget),src,zip));
  }
  check(exactly(maps.get(""),"presentation")==="ppt/presentation.xml",bad);
  // A finite typed graph: master/layout back-links and shared layout/theme
  // targets are legitimate. Per-source unique targets, no global duplicate ban.
  const pending=[""];while(pending.length){
   const src=pending.pop(),rp=relPath(src);
   if(reached.has(rp))continue;
   const map=maps.get(src);if(!map)continue;
   reached.add(rp);for(const v of map.values()){reached.add(v.path);pending.push(v.path);}
  }
  for(const path of zip.entries.keys())check(reached.has(path),"Unbound PPTX package part.");
  const p="ppt/presentation.xml",deck=presentation(tree(await readPart(zip,p),p,budget),maps.get(p));
  const master=deck.master,masterMap=maps.get(master);exactly(masterMap,"theme");check(linked(maps.get(p),"theme").length<=1,bad);
  const layouts=templateTree(tree(await readPart(zip,master),master,budget),"slideMaster",masterMap);
  for(const path of layouts){
   const map=maps.get(path);check(exactly(map,"slideMaster")===master,"PPTX layout back-pointer mismatch.");
   templateTree(tree(await readPart(zip,path),path,budget),"slideLayout",map);
  }
  const slides=[];
  for(let i=0;i<deck.slides.length;i++){
   const path=deck.slides[i],layout=exactly(maps.get(path),"slideLayout");check(layouts.includes(layout),bad);
   slides.push(slide(tree(await readPart(zip,path),path,budget),i+1,s));
  }
  for(const path of zip.entries.keys()){
   const kind=fileKind(path)[3];if(["types","rels","presentation","slideMaster","slideLayout","slide"].includes(kind))continue;
   const raw=await readPart(zip,path);
   if(kind==="printerSettings"){
    // Exact known inert default generator bytes only; never invoke a printer
    // or expose this opaque part. Accept no additional binary variant.
    const ok=raw.length===9395&&await sha(raw)==="d7768f87e07d29634782e448ece1cddd05a52b9499254222b1190bc8f6dc579e";raw.fill(0);check(ok,"Unsupported PPTX printer metadata.");continue;
   }
   if(kind==="thumbnail"){
    const ok=raw.length===4067&&await sha(raw)==="116f9aa8ea038e39ef47ee99a23592ab569cf77feafecd0a30e222369e931d25";raw.fill(0);check(ok,"Unsupported PPTX thumbnail metadata.");continue;
   }
   const n=tree(raw,path,budget);
   if(kind==="theme")theme(n);
   else if(kind==="core"||kind==="app")officeProps(n,kind);
   else if(kind==="tableStyles"){keys(n,["def"]);leaf(n);check(guid(plain(n,"def")),bad);}
   else properties(n,kind);
  }
  check(s.has,"No readable text in the supported PPTX slides.");
  return {size:buffer.byteLength,slides,counts:s.counts};
 }finally{zip.bytes.fill(0);}
}
self.onmessage=async e=>{
 const bytes=e.data?.buffer;
 if(!(bytes instanceof ArrayBuffer)||bytes.byteLength<22||bytes.byteLength>CAP){self.postMessage({ok:false,message:"Choose a valid PPTX up to 2 MiB."});return;}
 try{const hash=await sha(bytes),result=await extract(bytes);self.postMessage({ok:true,result:{...result,sha256:hash}});}
 catch(error){self.postMessage({ok:false,message:typeof error?.message==="string"?error.message.slice(0,200):bad});}
 finally{new Uint8Array(bytes).fill(0);}
};
