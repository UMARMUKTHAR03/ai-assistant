/* Strict stored Word main-body text subset; no URL, external resolution, rendering,
   code, Office, macro or model. Pinned SAX 2.0.1 + native bounded raw DEFLATE.
   ZIP/XML preflight based on the independently reviewed private XLSX reader. */
"use strict";
const S="http://schemas.openxmlformats.org/wordprocessingml/2006/main",R="http://schemas.openxmlformats.org/package/2006/relationships",O="http://schemas.openxmlformats.org/officeDocument/2006/relationships",C="http://schemas.openxmlformats.org/package/2006/content-types",XMLNS="http://www.w3.org/2000/xmlns/",XML="http://www.w3.org/XML/1998/namespace",BIB="http://schemas.openxmlformats.org/officeDocument/2006/bibliography",DS="http://schemas.openxmlformats.org/officeDocument/2006/customXml",MC="http://schemas.openxmlformats.org/markup-compatibility/2006",W14="http://schemas.microsoft.com/office/word/2010/wordml",DRAW="http://schemas.openxmlformats.org/drawingml/2006/main";
const CAP=2097152,PART=2097152,TOTAL=8388608,MAX_ENTRIES=100,MAX_NODE=110000,MAX_TEXT=100000,MAX_TEXT_BYTES=262144,MAX_PARAS=1000,MAX_TABLES=100,MAX_CELLS=2000;
const fail=m=>{throw Error(m);},check=(v,m)=>{if(!v)fail(m);},bad="Unsupported or invalid DOCX document.";
const xmlSpace=s=>/^[\x20\t\n\r]*$/.test(s);
const textDecode=b=>{try{return new TextDecoder("utf-8",{fatal:true}).decode(b);}catch{fail("DOCX requires valid UTF-8 XML.");}};
const ct="application/vnd.openxmlformats-officedocument.",word=ct+"wordprocessingml.",relsMime="application/vnd.openxmlformats-package.relationships+xml";
const K={
 "[Content_Types].xml":["Types",C,""],
 "_rels/.rels":["Relationships",R,relsMime],
 "word/_rels/document.xml.rels":["Relationships",R,relsMime],
 "customXml/_rels/item1.xml.rels":["Relationships",R,relsMime],
 "word/document.xml":["document",S,word+"document.main+xml"],
 "word/styles.xml":["styles",S,word+"styles+xml"],
 "word/stylesWithEffects.xml":["styles",S,"application/vnd.ms-word.stylesWithEffects+xml"],
 "word/settings.xml":["settings",S,word+"settings+xml"],
 "word/webSettings.xml":["webSettings",S,word+"webSettings+xml"],
 "word/fontTable.xml":["fonts",S,word+"fontTable+xml"],
 "word/numbering.xml":["numbering",S,word+"numbering+xml"],
 "word/theme/theme1.xml":["theme",DRAW,ct+"theme+xml"],
 "docProps/core.xml":["coreProperties","http://schemas.openxmlformats.org/package/2006/metadata/core-properties","application/vnd.openxmlformats-package.core-properties+xml"],
 "docProps/app.xml":["Properties","http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",ct+"extended-properties+xml"],
 "docProps/thumbnail.jpeg":["","","image/jpeg"],
 "customXml/item1.xml":["Sources",BIB,"application/xml"],
 "customXml/itemProps1.xml":["datastoreItem",DS,ct+"customXmlProperties+xml"]
};
function fileKind(n){check(Object.hasOwn(K,n),"DOCX contains an unsupported, embedded or active package part.");return K[n];}
const crcTable=Uint32Array.from({length:256},(_,i)=>{let n=i;for(let j=0;j<8;j++)n=n&1?0xedb88320^(n>>>1):n>>>1;return n>>>0;});
function crc32(b){let c=0xffffffff;for(const x of b)c=crcTable[(c^x)&255]^(c>>>8);return (c^0xffffffff)>>>0;}
function archive(buffer){
 check(buffer instanceof ArrayBuffer&&buffer.byteLength>=22&&buffer.byteLength<=CAP,"Choose a DOCX document up to 2 MiB.");
 const bytes=new Uint8Array(buffer),d=new DataView(buffer),end=bytes.length-22;
 const within=(i,n)=>check(Number.isSafeInteger(i)&&Number.isSafeInteger(n)&&i>=0&&n>=0&&i+n<=bytes.length,"Malformed DOCX ZIP range.");
 const u16=i=>{within(i,2);return d.getUint16(i,true);},u32=i=>{within(i,4);return d.getUint32(i,true);};
 const name=(i,n)=>{within(i,n);check(n>=1&&n<=128,"Unsupported DOCX package name.");const s=textDecode(bytes.subarray(i,i+n));check(/^[A-Za-z0-9_./\[\]-]+$/.test(s)&&!s.startsWith("/")&&!s.includes("//")&&!s.split("/").some(x=>!x||x==="."||x===".."),"Unsupported DOCX package path.");return s;};
 function extra(i,n){within(i,n);check(n<=256,"Unsupported DOCX ZIP extras.");const limit=i+n,seen=new Set();while(i<limit){check(i+4<=limit,"Malformed DOCX ZIP extras.");const type=u16(i),size=u16(i+2);i+=4;check(i+size<=limit&&[0x5455,0x000a].includes(type)&&!seen.has(type),"Unsupported DOCX ZIP extra or ZIP64.");seen.add(type);i+=size;}}
 check(u32(end)===0x06054b50&&u16(end+4)===0&&u16(end+6)===0&&u16(end+20)===0,"Unsupported ZIP64, split, encrypted or commented DOCX package.");
 const count=u16(end+10),cdSize=u32(end+12),cdStart=u32(end+16);
 check(count===u16(end+8)&&count>=3&&count<=MAX_ENTRIES&&cdStart>0&&cdStart+cdSize===end,"Invalid DOCX central directory.");
 let at=cdStart,expanded=0;const entries=new Map(),fold=new Set(),ranges=[];
 for(let k=0;k<count;k++){
  check(at+46<=end&&u32(at)===0x02014b50,"Invalid DOCX central entry.");
  const version=u16(at+6),flags=u16(at+8),method=u16(at+10),crc=u32(at+16),packed=u32(at+20),size=u32(at+24),nl=u16(at+28),xl=u16(at+30),cl=u16(at+32),disk=u16(at+34),mode=u32(at+38)>>>16,loc=u32(at+42);
  check(version<=20&&(method===0||method===8)&&!(flags&~(method===8?0x080e:0x0808))&&disk===0&&cl===0&&[0,0x8000].includes(mode&0xf000)&&!(u32(at+38)&0x10),"Unsupported DOCX ZIP flags or method.");
  check(nl&&at+46+nl+xl<=end&&packed>0&&size>0&&size<=PART&&packed<=CAP&&size<=packed*200&&(method!==0||packed===size),"DOCX package member exceeds its size limit.");
  const path=name(at+46,nl);fileKind(path);extra(at+46+nl,xl);check(!fold.has(path.toLowerCase()),"Duplicate DOCX package member.");fold.add(path.toLowerCase());
  expanded+=size;check(expanded<=TOTAL,"DOCX expanded package exceeds 8 MiB.");
  check(loc+30<=cdStart&&u32(loc)===0x04034b50&&u16(loc+4)===version&&u16(loc+6)===flags&&u16(loc+8)===method&&u16(loc+10)===u16(at+12)&&u16(loc+12)===u16(at+14),"DOCX local ZIP header mismatch.");
  const lcrc=u32(loc+14),lpacked=u32(loc+18),lsize=u32(loc+22),ln=u16(loc+26),le=u16(loc+28);
  check(ln===nl&&loc+30+ln+le<=cdStart&&name(loc+30,ln)===path,"DOCX local ZIP name mismatch.");extra(loc+30+ln,le);
  const start=loc+30+ln+le,stop=start+packed;check(stop<=cdStart,"DOCX ZIP compressed data out of bounds.");
  let finish=stop;
  if(flags&8){
   check((lcrc===0||lcrc===crc)&&(lpacked===0||lpacked===packed)&&(lsize===0||lsize===size),"DOCX ZIP descriptor mismatch.");
   // Descriptor signature optional; use exact central checksum/lengths, no scans.
   const p=stop+4<=cdStart&&u32(stop)===0x08074b50?stop+4:stop;
   check(p+12<=cdStart&&u32(p)===crc&&u32(p+4)===packed&&u32(p+8)===size,"Invalid DOCX ZIP data descriptor.");finish=p+12;
  }else check(lcrc===crc&&lpacked===packed&&lsize===size,"DOCX local ZIP size/checksum mismatch.");
  entries.set(path,{start,stop,size,method,crc});ranges.push([loc,finish]);at+=46+nl+xl;
 }
 check(at===end,"Unexpected DOCX directory data.");ranges.sort((a,b)=>a[0]-b[0]);let previous=0;
 for(const [a,b] of ranges){check(a===previous&&b>a,"Overlapping or unaccounted DOCX ZIP records.");previous=b;}
 check(previous===cdStart,"Unexpected DOCX ZIP contents.");
 return {bytes,entries};
}
async function readPart(zip,path){
 const e=zip.entries.get(path);check(e,bad);const packed=zip.bytes.subarray(e.start,e.stop);let body;
 if(e.method===0)body=packed.slice();
 else{
  check(typeof DecompressionStream==="function","This browser cannot decompress DOCX on device.");
  let cursor=0,used=0;const out=new Uint8Array(e.size);
  let reader;
  try{
   const source=new ReadableStream({pull(controller){if(cursor===packed.length){controller.close();return;}const end=Math.min(cursor+1024,packed.length);controller.enqueue(packed.subarray(cursor,end));cursor=end;}});
   reader=source.pipeThrough(new DecompressionStream("deflate-raw")).getReader();
   for(;;){const r=await reader.read();if(r.done)break;check(r.value instanceof Uint8Array&&used+r.value.byteLength<=e.size,"DOCX expansion exceeded declared size.");out.set(r.value,used);used+=r.value.byteLength;}
   check(used===e.size,"DOCX expanded size mismatch.");body=out;
  }catch{if(reader)try{await reader.cancel();}catch{}fail("Malformed or excessive DOCX DEFLATE member.");}
 }
 check(body.byteLength===e.size&&crc32(body)===e.crc,"DOCX ZIP checksum mismatch.");
 return body;
}
// Bound parser tokens independently of the SAX library. No DTD, comments,
// CDATA or PIs beyond the exact leading XML 1.0 UTF-8 declaration. All named
// entities case-sensitive, numerical references legal XML characters only.
function preflight(raw){
 let s=textDecode(raw);raw.fill(0);s=s.replace(/\r\n?/g,"\n");
 check(s.length<=PART&&!s.includes("]]>")&&!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffe\uffff]/u.test(s),"Unsupported DOCX XML characters.");
 if(s.startsWith("<?xml")){const end=s.indexOf("?>");check(end>0&&end<=160&&/^<\?xml\s+version\s*=\s*(['"])1\.0\1(?:\s+encoding\s*=\s*(['"])(?:UTF-8|utf-8|UTF8|utf8)\2)?(?:\s+standalone\s*=\s*(['"])(?:yes|no)\3)?\s*\?>$/.test(s.slice(0,end+2)),"Unsupported DOCX XML declaration.");s=s.slice(end+2);}
 let tags=0,tagAt=-1,quote="",attrs=0;
 for(let i=0;i<s.length;i++){
  const c=s[i];
  if(c==="&"){
   const end=s.indexOf(";",i+1);
   check(end>i&&end-i<=12,"Invalid DOCX XML entity.");const ref=s.slice(i+1,end);
   if(!/^(?:amp|lt|gt|apos|quot)$/.test(ref)){
    check(/^#(?:[0-9]{1,7}|x[0-9a-fA-F]{1,6})$/.test(ref),"Unsupported DOCX XML entity.");
    const n=ref[1]==="x"?parseInt(ref.slice(2),16):Number(ref.slice(1));
    check(n===9||n===10||n===13||n>=32&&n<=0x10ffff&&!(n>=0x7f&&n<=0x9f)&&!(n>=0xd800&&n<=0xdfff)&&n!==0xfffe&&n!==0xffff,"Invalid DOCX XML character reference.");
   }
   i=end;continue;
  }
  if(tagAt>=0){
   check(i-tagAt<=4096,"DOCX XML token exceeds its limit.");
   if(quote){if(c===quote)quote="";else check(c!=="<","Malformed DOCX XML attribute.");}
   else if(c==="'"||c==='"'){check(++attrs<=64,"DOCX XML has too many attributes.");quote=c;}
   else if(c===">"){tagAt=-1;}
   else check(c!=="<","Malformed DOCX XML tag.");
  }else if(c==="<"){
   check(/[A-Za-z_/]/.test(s[i+1]||""),"Unsupported DOCX XML declaration or tag.");
   check(++tags<=2*MAX_NODE,"DOCX XML exceeds node budget.");tagAt=i;attrs=0;
  }
 }
 check(tagAt<0,"Incomplete DOCX XML tag.");
 return s;
}
const pathIs=(stack,...names)=>stack.length===names.length&&stack.every((t,i)=>t.uri===S&&t.local===names[i]);
function attr(t,name,uri=""){return t.attrs.get(uri+"\0"+name)??null;}
function xml(raw,path,budget,visit={}){
 const source=preflight(raw),[rootLocal,rootUri]=fileKind(path),stack=[];let roots=0,nodes=0,rootClosed=false;
 const p=DeviceSaxParser(true,{xmlns:true,strictEntities:true,maxTagDepth:32,maxBufferLength:4096,unparsedEntities:false,position:false});
 const unexpected=()=>fail("Unsupported DOCX XML declaration.");
 p.onerror=()=>fail("Malformed DOCX XML.");p.ondoctype=p.onsgmldeclaration=p.onprocessinginstruction=p.oncdata=p.oncomment=unexpected;
 p.onopentag=t=>{
  check(++nodes<=MAX_NODE&&++budget.nodes<=MAX_NODE&&stack.length<32,"DOCX XML complexity exceeds its limit.");
  const attrs=new Map();for(const a of Object.values(t.attributes)){
   check(typeof a.uri==="string"&&typeof a.local==="string"&&typeof a.value==="string"&&a.value.length<=4096,"Invalid DOCX XML attribute.");
   const key=a.uri+"\0"+a.local;check(key!=="http://www.w3.org/XML/1998/namespace\0base","Unsupported DOCX XML base URI.");check(!attrs.has(key),"Duplicate expanded DOCX XML attribute.");attrs.set(key,a.value);
  }
  check(attrs.size<=64&&/^[A-Za-z_][A-Za-z0-9_.-]{0,127}$/.test(t.local)&&typeof t.uri==="string","Unsupported DOCX XML tag.");
  const entry={name:t.name,local:t.local,uri:t.uri,attrs};stack.push(entry);
  if(stack.length===1){check(!rootClosed&&++roots===1&&entry.local===rootLocal&&entry.uri===rootUri,"Unsupported DOCX XML part type.");}
  visit.open?.(entry,stack);
 };
 p.ontext=value=>{if(!stack.length)check(xmlSpace(value),"Unexpected XML text outside root.");else visit.text?.(value,stack);};
 p.onclosetag=name=>{const t=stack[stack.length-1];check(t&&name===t.name,"Malformed DOCX XML closing tag.");visit.close?.(t,stack);stack.pop();if(!stack.length)rootClosed=true;};
 for(let i=0;i<source.length;){let end=Math.min(source.length,i+1024);if(end<source.length&&/[\uD800-\uDBFF]/.test(source[end-1]))end--;p.write(source.slice(i,end));i=end;}
 p.close();check(!stack.length&&roots===1&&rootClosed,"Invalid DOCX XML root.");
}
// All package relationships are exact known internal paths and full URIs.
// No general path normalization or dereference, including inert bibliography.
const rootRel={
 "word/document.xml":O+"/officeDocument",
 "docProps/core.xml":R+"/metadata/core-properties",
 "docProps/app.xml":O+"/extended-properties",
 "docProps/thumbnail.jpeg":R+"/metadata/thumbnail"
};
const documentRel={
 "styles.xml":[O+"/styles","word/styles.xml"],
 "stylesWithEffects.xml":["http://schemas.microsoft.com/office/2007/relationships/stylesWithEffects","word/stylesWithEffects.xml"],
 "settings.xml":[O+"/settings","word/settings.xml"],
 "webSettings.xml":[O+"/webSettings","word/webSettings.xml"],
 "fontTable.xml":[O+"/fontTable","word/fontTable.xml"],
 "numbering.xml":[O+"/numbering","word/numbering.xml"],
 "theme/theme1.xml":[O+"/theme","word/theme/theme1.xml"],
 "../customXml/item1.xml":[O+"/customXml","customXml/item1.xml"]
};
function attrsOnly(t,names){
 for(const key of t.attrs.keys())check(key.startsWith(XMLNS+"\0")||names.includes(key),bad);
}
function onlyPlain(t,names){attrsOnly(t,names.map(n=>"\0"+n));}
function relVisitor(zip,reached,which){
 const ids=new Set(),paths=new Set();
 return {open(t,st){
  if(st.length===1){attrsOnly(t,[]);return;}
  check(st.length===2&&t.uri===R&&t.local==="Relationship",bad);
  onlyPlain(t,["Id","Type","Target","TargetMode"]);
  const id=attr(t,"Id"),type=attr(t,"Type"),target=attr(t,"Target"),mode=attr(t,"TargetMode");
  check(typeof id==="string"&&/^[A-Za-z_][A-Za-z0-9_.-]{0,79}$/.test(id)&&!ids.has(id)&&(mode===null||mode==="Internal"),"External or malformed DOCX relationship.");
  let path=null;
  if(which==="root"&&Object.hasOwn(rootRel,target)&&rootRel[target]===type)path=target;
  else if(which==="word"&&Object.hasOwn(documentRel,target)&&documentRel[target][0]===type)path=documentRel[target][1];
  else if(which==="bib"&&target==="itemProps1.xml"&&type===O+"/customXmlProps")path="customXml/itemProps1.xml";
  check(path&&zip.entries.has(path)&&!paths.has(path)&&!reached.has(path),"Unsupported or duplicate DOCX relationship.");
  ids.add(id);paths.add(path);reached.add(path);
 },text(v){check(xmlSpace(v),bad);}};
}
function typesVisitor(zip,defaults,types){
 const defaultsAllowed={rels:relsMime,xml:"application/xml",jpeg:"image/jpeg"};
 return {open(t,st){
  if(st.length===1){attrsOnly(t,[]);return;}
  check(st.length===2&&t.uri===C,bad);
  if(t.local==="Default"){
   onlyPlain(t,["Extension","ContentType"]);
   const ext=attr(t,"Extension"),type=attr(t,"ContentType");
   check(Object.hasOwn(defaultsAllowed,ext)&&defaultsAllowed[ext]===type&&!defaults.has(ext),"Unsupported DOCX default content type.");defaults.set(ext,type);
  }else if(t.local==="Override"){
   onlyPlain(t,["PartName","ContentType"]);
   const n=attr(t,"PartName"),type=attr(t,"ContentType");
   check(typeof n==="string"&&n.startsWith("/")&&n!=="/[Content_Types].xml"&&zip.entries.has(n.slice(1))&&!types.has(n.slice(1))&&fileKind(n.slice(1))[2]===type,"Unsupported DOCX content type.");types.set(n.slice(1),type);
  }else fail(bad);
 },text(v){check(xmlSpace(v),bad);}};
}
// Empty default python-docx bibliography is inert. No arbitrary custom XML,
// data bindings or style lookup is accepted, and neither URI is ever opened.
function bibVisitor(){
 return {open(t,st){
  check(st.length===1, "Custom XML/bibliography data is unsupported.");
  onlyPlain(t,["SelectedStyle","StyleName"]);
  check(attr(t,"SelectedStyle")==="/APA.XSL"&&attr(t,"StyleName")==="APA","Only empty default bibliography metadata is supported.");
 },text(v){check(xmlSpace(v),bad);}};
}
function bibPropsVisitor(){
 let refs=0,ref=0;
 return {open(t,st){
  check(st.every(x=>x.uri===DS),"Unsupported bibliography metadata.");
  if(st.length===1){attrsOnly(t,[DS+"\0itemID"]);check(/^\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}$/.test(attr(t,"itemID",DS)||""),bad);}
  else if(st.length===2&&t.local==="schemaRefs"){attrsOnly(t,[]);check(++refs===1,bad);}
  else if(st.length===3&&st[1].local==="schemaRefs"&&t.local==="schemaRef"){attrsOnly(t,[DS+"\0uri"]);check(++ref===1&&attr(t,"uri",DS)===BIB,bad);}
  else fail(bad);
 },text(v){check(xmlSpace(v),bad);},close(t,st){if(st.length===1)check(refs===1&&ref===1,bad);}};
}
// Metadata is not interpreted as layout. Reject even unused hidden-text styles,
// track changes, protection, active/external/alternate constructs anywhere.
// Namespace declarations themselves are not dereferenced.
const forbidden=/^(?:AlternateContent|altChunk|vanish|webHidden|specVanish|trackRevisions|ins|del|delText|moveFrom|moveTo|moveFromRangeStart|moveFromRangeEnd|moveToRangeStart|moveToRangeEnd|cellIns|cellDel|cellMerge|.*PrChange|.*GridChange|documentProtection|writeProtection|permStart|permEnd|fldSimple|fldChar|instrText|delInstrText|dataBinding|sdt|customXml|smartTag|object|OLEObject|control|drawing|pict|txbxContent|headerReference|footerReference|footnoteReference|endnoteReference|commentRangeStart|commentRangeEnd|commentReference|subDoc|attachedTemplate|hyperlink|hyperlinkRef|hMerge|vMerge|gridSpan|gridBefore|gridAfter|tblpPr|tblOverlap|numPicBullet|lvlPicBulletId|embedRegular|embedBold|embedItalic|embedBoldItalic|blip|externalData|script|macro|webExtension|ruby|sym|ptab|noBreakHyphen|softHyphen)$/i;
function passive(t){
 check(!forbidden.test(t.local),"Unsupported hidden, revised, protected, linked or complex DOCX content.");
 for(const [key] of t.attrs)check(!key.startsWith(O+"\0")&&!key.startsWith("http://schemas.microsoft.com/office/2006/relationships\0"),"Unsupported DOCX resource reference.");
}
const metadataUris={
 "word/styles.xml":[S,W14], "word/stylesWithEffects.xml":[S,W14],
 "word/settings.xml":[S,W14,"http://schemas.openxmlformats.org/officeDocument/2006/math","urn:schemas-microsoft-com:office:office","urn:schemas-microsoft-com:vml"],
 "word/webSettings.xml":[S], "word/fontTable.xml":[S],"word/numbering.xml":[S],
 "word/theme/theme1.xml":[DRAW],
 "docProps/core.xml":[fileKind("docProps/core.xml")[1],"http://purl.org/dc/elements/1.1/","http://purl.org/dc/terms/"],
 "docProps/app.xml":[fileKind("docProps/app.xml")[1],"http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"]
};
function metadataVisitor(name){return {open(t){check(metadataUris[name]?.includes(t.uri),"Unsupported DOCX metadata namespace.");passive(t);}};}
// Simple formatting properties can be skipped (not rendered), but no nested
// body text or unrecognized semantic container can hide inside them.
const properties=new Set(("pPr rPr tblPr trPr tcPr sectPr tblGrid").split(" "));
const formatting=new Set(("pStyle rStyle tblStyle b bCs i iCs u strike dstrike outline shadow emboss imprint color sz szCs rFonts kern spacing position w highlight lang rtl cs eastAsianLayout caps smallCaps vertAlign fitText shd bdr em effect noProof snapToGrid jc ind tabs tab keepNext keepLines pageBreakBefore widowControl suppressLineNumbers contextualSpacing mirrorIndents textAlignment outlineLvl numPr numId ilvl pBdr top left bottom right between bar start end tblW tblLook tblLayout tblBorders insideH insideV tblInd tblCellMar tblCellSpacing tblStyleRowBandSize tblStyleColBandSize cantSplit trHeight tblHeader tcW tcBorders tcMar textDirection vAlign noWrap hideMark gridCol pgSz pgMar cols docGrid pgBorders pgNumType type titlePg formProt bidi rtlGutter paperSrc lnNumType").split(" "));
const propertyChildren={
 pPr:"pStyle keepNext keepLines pageBreakBefore widowControl suppressLineNumbers contextualSpacing mirrorIndents numPr spacing ind jc tabs pBdr shd textAlignment outlineLvl rPr bidi snapToGrid",
 rPr:"rStyle rFonts b bCs i iCs u strike dstrike outline shadow emboss imprint color sz szCs kern spacing position w highlight lang rtl cs eastAsianLayout caps smallCaps vertAlign fitText shd bdr em effect noProof snapToGrid",
 tblPr:"tblStyle tblW tblLook tblLayout tblBorders tblInd tblCellMar tblCellSpacing jc shd tblStyleRowBandSize tblStyleColBandSize",
 trPr:"cantSplit trHeight tblHeader",
 tcPr:"tcW tcBorders tcMar textDirection vAlign noWrap shd",
 sectPr:"pgSz pgMar cols docGrid pgBorders pgNumType type titlePg bidi rtlGutter paperSrc lnNumType",
 tblGrid:"gridCol",
 tabs:"tab",numPr:"numId ilvl",pBdr:"top left bottom right between bar start end",
 tblBorders:"top left bottom right insideH insideV start end",tcBorders:"top left bottom right insideH insideV start end",
 tblCellMar:"top left bottom right start end",tcMar:"top left bottom right start end",pgBorders:"top left bottom right",
 cols:"col"
};
function bodyVisitor(blocks,counts){
 let para=null,table=null,row=null,cell=null,run=false,propertyDepth=0,bodyCount=0,sectionSeen=false,grid=0,seenText=false,retained=0,textBytes=0;
 const encoder=new TextEncoder();
 function details(t,allowed=[]){
  for(const [key,val] of t.attrs){
   if(key.startsWith(XMLNS+"\0"))continue;
   if(key===MC+"\0Ignorable"&&t.local==="document"){check(/^(?:w14|wp14|w15|w16[a-z0-9]*)(?: +(?:w14|wp14|w15|w16[a-z0-9]*))*$/.test(val),"Unsupported DOCX markup compatibility.");continue;}
   if(key.startsWith(W14+"\0")&&["p","r","tr","tc"].includes(t.local)&&["paraId","textId"].includes(key.split("\0")[1])&&/^[0-9a-fA-F]{8}$/.test(val))continue;
   if(key.startsWith(S+"\0")&&/^rsid[A-Za-z]*$/.test(key.split("\0")[1])&&/^[0-9a-fA-F]{8}$/.test(val))continue;
   check(allowed.includes(key),bad);
  }
 }
 function append(v){
  check(para!==null,bad);
  retained+=v.length;textBytes+=encoder.encode(v).byteLength;
  check(retained<=MAX_TEXT&&textBytes<=MAX_TEXT_BYTES,"DOCX body exceeds its text limit.");
  check(!/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\ufffe\uffff]/u.test(v),"Unsupported DOCX text characters.");
  para+=v;
  if(v.trim())seenText=true;
 }
 function addParagraph(){
  check(++counts.paragraphs<=MAX_PARAS,"DOCX has too many paragraphs.");
  if(cell!==null)cell.push(para);else blocks.push({kind:"paragraph",text:para});
  para=null;
 }
 const is=(st,...names)=>pathIs(st,...names);
 const paragraphPath=st=>is(st,"document","body","p")||is(st,"document","body","tbl","tr","tc","p");
 function ancestor(st,offset){return st[st.length-offset]?.local;}
 return {open(t,st){
  check(t.uri===S,"Unsupported DOCX main-body namespace.");passive(t);
  if(propertyDepth){
   check((formatting.has(t.local)||properties.has(t.local)||t.local==="col")&&(propertyChildren[ancestor(st,2)]||"").split(" ").includes(t.local),"Unsupported DOCX formatting or layout.");
   // no semantic text in properties; prohibit recursive containers; metadata
   // attributes in Word namespace only, and strict no hidden/protected tags.
   check(!["formProt","hideMark"].includes(t.local),"Protected or hidden DOCX formatting.");
   for(const key of t.attrs.keys())check(key.startsWith(XMLNS+"\0")||key.startsWith(S+"\0"),bad);
   if(t.local==="gridCol"){check(ancestor(st,2)==="tblGrid"&&++grid<=20,"DOCX table exceeds 20 columns.");}
   return;
  }
  if(is(st,"document")){details(t);return;}
  if(is(st,"document","body")){details(t);check(++bodyCount===1,bad);return;}
  const parentFrame=st.at(-2);
  const seen=parentFrame.children||(parentFrame.children=new Map());
  const before=Array.from(seen.keys());seen.set(t.local,(seen.get(t.local)||0)+1);
  if(properties.has(t.local)){
   check(seen.get(t.local)===1&&(t.local==="sectPr"||before.every(x=>properties.has(x))),"Duplicate or late DOCX property.");
   if(t.local==="tblPr")check(!before.length,bad);
  }
  check(!sectionSeen,"Unsupported content after DOCX section properties.");
  if(paragraphPath(st)){
   details(t);check(para===null&&!run,bad);para="";return;
  }
  if(is(st,"document","body","tbl")){
   details(t);check(!table&&++counts.tables<=MAX_TABLES,"DOCX has too many tables.");table=[];grid=0;return;
  }
  if(is(st,"document","body","tbl","tr")){
   details(t);check(table&&!row&&table.length<100,"DOCX table exceeds 100 rows.");row=[];return;
  }
  if(is(st,"document","body","tbl","tr","tc")){
   details(t);check(row&&!cell&&row.length<20&&++counts.cells<=MAX_CELLS,"DOCX table exceeds its cell limit.");cell=[];return;
  }
  const parent=ancestor(st,2),prefix=st.slice(0,-1);
  if(t.local==="r"&&paragraphPath(prefix)){details(t);check(para!==null&&!run,bad);run=true;return;}
  if(run&&parent==="r"&&paragraphPath(st.slice(0,-2))){
   if(t.local==="t"){details(t,[XML+"\0space"]);const sp=attr(t,"space",XML);check(sp===null||sp==="preserve"||sp==="default",bad);return;}
   if(t.local==="tab"||t.local==="cr"){details(t);append(t.local==="tab"?"\t":"\n");return;}
   if(t.local==="br"){details(t,[S+"\0type"]);const type=attr(t,"type",S);check(type===null||type==="textWrapping","Page/column breaks are unsupported.");append("\n");return;}
  }
  if(properties.has(t.local)){
   const ok=t.local==="pPr"&&paragraphPath(prefix)||t.local==="rPr"&&parent==="r"&&paragraphPath(st.slice(0,-2))||
     t.local==="tblPr"&&is(prefix,"document","body","tbl")||t.local==="tblGrid"&&is(prefix,"document","body","tbl")||
     t.local==="trPr"&&is(prefix,"document","body","tbl","tr")||t.local==="tcPr"&&is(prefix,"document","body","tbl","tr","tc")||
     t.local==="sectPr"&&is(prefix,"document","body");
   check(ok,"Unsupported DOCX property location.");details(t);propertyDepth=st.length;return;
  }
  fail("Unsupported DOCX body element. Only ordinary text paragraphs and simple tables are supported.");
 },text(v,st){
  if(!propertyDepth&&st.at(-1)?.local==="t"&&run&&paragraphPath(st.slice(0,-2)))append(v);
  else check(xmlSpace(v),"Unexpected DOCX text structure.");
 },close(t,st){
  if(propertyDepth){
   if(st.length===propertyDepth){if(t.local==="sectPr")sectionSeen=true;propertyDepth=0;}return;
  }
  if(t.local==="r")run=false;
  if(paragraphPath(st))addParagraph();
  if(is(st,"document","body","tbl","tr","tc")){check(cell?.length>0,bad);row.push(cell);cell=null;}
  if(is(st,"document","body","tbl","tr")){
   check(row?.length>0&&grid>0&&row.length===grid&&(!table.length||row.length===table[0].length),"Unsupported nonrectangular DOCX table.");
   table.push(row);row=null;
  }
  if(is(st,"document","body","tbl")){check(table?.length>0,bad);blocks.push({kind:"table",rows:table});table=null;}
  if(st.length===1)check(bodyCount===1&&seenText,"No readable text in the supported DOCX main body.");
 }};
}
async function extract(buffer){
 const zip=archive(buffer),budget={nodes:0},defaults=new Map(),types=new Map(),reached=new Set(["[Content_Types].xml","_rels/.rels"]),blocks=[],counts={paragraphs:0,tables:0,cells:0};
 try{
  for(const required of ["[Content_Types].xml","_rels/.rels","word/document.xml"])check(zip.entries.has(required),bad);
  xml(await readPart(zip,"[Content_Types].xml"),"[Content_Types].xml",budget,typesVisitor(zip,defaults,types));
  xml(await readPart(zip,"_rels/.rels"),"_rels/.rels",budget,relVisitor(zip,reached,"root"));
  check(reached.has("word/document.xml"),bad);
  if(zip.entries.has("word/_rels/document.xml.rels")){
   reached.add("word/_rels/document.xml.rels");
   xml(await readPart(zip,"word/_rels/document.xml.rels"),"word/_rels/document.xml.rels",budget,relVisitor(zip,reached,"word"));
  }
  if(reached.has("customXml/item1.xml")){
   check(zip.entries.has("customXml/_rels/item1.xml.rels"),bad);reached.add("customXml/_rels/item1.xml.rels");
   xml(await readPart(zip,"customXml/_rels/item1.xml.rels"),"customXml/_rels/item1.xml.rels",budget,relVisitor(zip,reached,"bib"));
   check(reached.has("customXml/itemProps1.xml"),bad);
  }
  for(const name of zip.entries.keys()){
   check(reached.has(name),"DOCX contains an unbound package member.");
   if(name!=="[Content_Types].xml"){
    const actual=types.get(name)??defaults.get(name.split(".").at(-1));
    check(actual===fileKind(name)[2],"DOCX package content type mismatch.");
   }
   if(["[Content_Types].xml","_rels/.rels","word/_rels/document.xml.rels","customXml/_rels/item1.xml.rels"].includes(name))continue;
   const raw=await readPart(zip,name);
   if(name==="docProps/thumbnail.jpeg"){check(raw.length>=4&&raw.length<=65536&&raw[0]===255&&raw[1]===216&&(raw.at(-2)===255&&raw.at(-1)===217||raw.at(-3)===255&&raw.at(-2)===217&&raw.at(-1)===0),"Invalid DOCX thumbnail.");raw.fill(0);continue;}
   const visit=name==="word/document.xml"?bodyVisitor(blocks,counts):name==="customXml/item1.xml"?bibVisitor():name==="customXml/itemProps1.xml"?bibPropsVisitor():metadataVisitor(name);
   xml(raw,name,budget,visit);
  }
  return {size:buffer.byteLength,blocks,counts};
 }finally{zip.bytes.fill(0);}
}
self.onmessage=async e=>{
 let bytes=e.data?.buffer;
 if(!(bytes instanceof ArrayBuffer)||bytes.byteLength<22||bytes.byteLength>CAP){self.postMessage({ok:false,message:"Choose a valid DOCX up to 2 MiB."});return;}
 try{
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)),b=>b.toString(16).padStart(2,"0")).join("");
  const result=await extract(bytes);self.postMessage({ok:true,result:{...result,sha256:hash}});
 }catch(error){self.postMessage({ok:false,message:typeof error?.message==="string"?error.message.slice(0,200):bad});}
 finally{new Uint8Array(bytes).fill(0);}
};
