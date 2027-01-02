"""Genuine editable PPTX text leaf copies; independent python-pptx and exact ZIP/XML oracle."""
import base64,hashlib,io,json,random,re,struct,subprocess,unittest,zipfile,zlib
from xml.sax.saxutils import escape
from xml.etree import ElementTree as ET
from posixpath import normpath
from pptx import Presentation
from pptx.util import Inches
from backend import pptx_device as pd
from tests.test_pptx_device import fixture,reverse_order,replace,MIME,hidden_variant
from tests.test_mithi_assets import Handler
VALUE="  English & <தமிழ்> 😀  "
EN='Replace "தமிழ்" with '+json.dumps(VALUE,ensure_ascii=False)+' in slide 3 shape 2 paragraph 1 of this PPTX'
TA='இந்த PPTX கோப்பில் ஸ்லைடு 3 வடிவம் 2 பத்தி 1 இல் "தமிழ்" என்பதை '+json.dumps(VALUE,ensure_ascii=False)+' என மாற்று'
def op(find="தமிழ்",replacement=VALUE,slide=3,shape=2,paragraph=1):
    return dict(find=find,paragraph=paragraph,replacement=replacement,shape=shape,slide=slide)
RAW=reverse_order(fixture())
def only_text():
    d=Presentation();s=d.slides.add_slide(d.slide_layouts[6]);s.shapes.add_textbox(Inches(1),Inches(1),Inches(2),Inches(1)).text="Only"
    b=io.BytesIO();d.save(b);return b.getvalue()
def slides(deck):
    result=[]
    for i,s in enumerate(deck.slides,1):
        blocks=[]
        for shape in s.shapes:
            if shape.has_text_frame:blocks.append(dict(kind="text",paragraphs=[p.text.replace("\v","\n") for p in shape.text_frame.paragraphs]))
            elif shape.has_table:blocks.append(dict(kind="table",rows=[[[p.text.replace("\v","\n") for p in c.text_frame.paragraphs] for c in r.cells] for r in shape.table.rows]))
            else:raise AssertionError("Unexpected fixture shape")
        result.append(dict(index=i,blocks=blocks))
    return result
def sha_slides(v):return hashlib.sha256(json.dumps(v,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
def verify(raw,operation,result,output):
    before=Presentation(io.BytesIO(raw));after=Presentation(io.BytesIO(output))
    si,sh,pi=[operation[k]-1 for k in ("slide","shape","paragraph")]
    # python-pptx internally renames slide parts on access. Independent
    # original package relationship identity, not its in-memory renaming.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        rels=ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"))
        mapping={r.get("Id"):r.get("Target") for r in rels}
        presentation=ET.fromstring(z.read("ppt/presentation.xml"))
        ids=presentation.findall(".//{http://schemas.openxmlformats.org/presentationml/2006/main}sldId")
        paths=[mapping[x.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")] for x in ids]
        order=[v.lstrip("/") if v.startswith("/") else normpath("ppt/"+v) for v in paths]
    part=order[si]
    original=slides(before);edited=slides(after)
    p=before.slides[si].shapes[sh].text_frame.paragraphs[pi];q=after.slides[si].shapes[sh].text_frame.paragraphs[pi]
    old=p.text.replace("\v","\n");new=old.replace(operation["find"],operation["replacement"],1)
    assert old.count(operation["find"])==1 and new==q.text.replace("\v","\n")
    orig_sha=sha_slides(original);original[si]["blocks"][sh]["paragraphs"][pi]=new
    assert original==edited and result["before"]==old and result["after"]==new
    assert result["originalTextSha256"]==orig_sha and result["editedTextSha256"]==sha_slides(edited)
    for a,b in zip(before.slides,after.slides):
        assert a.part.partname==b.part.partname and len(a.shapes)==len(b.shapes)
        for x,y in zip(a.shapes,b.shapes):
            assert (x.left,x.top,x.width,x.height,x.shape_type)==(y.left,y.top,y.width,y.height,y.shape_type)
            if x.has_text_frame:
                assert len(x.text_frame.paragraphs)==len(y.text_frame.paragraphs)
                for k,l in zip(x.text_frame.paragraphs,y.text_frame.paragraphs):
                    assert len(k.runs)==len(l.runs)
                    for r,t in zip(k.runs,l.runs):
                        assert (r._r.rPr.xml if r._r.rPr is not None else None)==(t._r.rPr.xml if t._r.rPr is not None else None)
    differing=[(r.text,t.text) for r,t in zip(p.runs,q.runs) if r.text!=t.text]
    assert differing==[(result["beforeLeaf"],result["afterLeaf"])]
    oldleaf,newleaf=differing[0]
    assert oldleaf.replace(operation["find"],operation["replacement"],1)==newleaf
    assert result["operation"]==operation and result["part"]==part and result["order"]==order
    assert result["sourceSize"]==len(raw) and result["sourceSha256"]==hashlib.sha256(raw).hexdigest()
    assert result["outputSize"]==len(output)<=2097152 and result["outputSha256"]==hashlib.sha256(output).hexdigest()
    with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(io.BytesIO(output)) as made:
        assert made.namelist()==z.namelist() and made.testzip() is None and not made.comment
        off=central=0
        for n,info,m in zip(z.namelist(),made.infolist(),result["members"]):
            x,y=z.read(n),made.read(n)
            if n==part:
                # Independent fixture oracle: canonical original a:t leaf
                # and actual python-pptx target run must agree.
                target=rb'<a:t(?: [^>]*)?>'+re.escape(escape(oldleaf).encode())+rb'</a:t>'
                found=list(re.finditer(target,x));assert len(found)==1,(oldleaf,len(found))
                a,b=found[0].span()
                assert y==x[:a]+b'<a:t xml:space="preserve">'+escape(newleaf).encode()+b'</a:t>'+x[b:]
            else:assert x==y
            crc=zlib.crc32(y)&0xffffffff
            assert info.header_offset==off and info.compress_type==zipfile.ZIP_STORED and info.CRC==crc and info.flag_bits==0 and info.date_time==(1980,1,1,0,0,0) and not info.extra and not info.comment
            assert m==dict(name=n,sourceSize=len(x),sourceSha256=hashlib.sha256(x).hexdigest(),size=len(y),sha256=hashlib.sha256(y).hexdigest(),crc32=f"{crc:08x}")
            off+=30+len(n)+len(y);central+=46+len(n)
        assert struct.unpack_from("<IHHHHIIH",output,len(output)-22)==(0x06054b50,0,0,len(made.namelist()),len(made.namelist()),central,off,0)
        assert off+central+22==len(output)
class PptxLiteralTests(unittest.TestCase):
    def test_exact_immutable_asset(self):
        raw=pd.LITERAL_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),pd.LITERAL_PINS[pd.LITERAL_WORKER])
        self.assertIn(pd.LITERAL_URL,(pd.ROOT/"web/js/pptx-literal-edit-tools.js").read_text())
        self.assertIn("web/pptx_literal_edit_worker.js -text",(pd.ROOT/".gitattributes").read_text().splitlines())
        for path in (pd.LITERAL_URL,pd.URL,pd.OUTLINE_URL,pd.LICENSE):
            h=Handler(path);self.assertTrue(pd.handle(h));self.assertEqual(h.status,200)
            if path==pd.LITERAL_URL:
                body=h.wfile.getvalue();self.assertEqual((len(body),hashlib.sha256(body).hexdigest()),(pd.LITERAL_BUNDLE_BYTES,pd.LITERAL_BUNDLE_SHA));self.assertTrue(body.endswith(raw))
                for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
        for path,method,headers,code in ((pd.LITERAL_URL+"?source=x","GET",{},404),(pd.LITERAL_URL,"POST",{},405),(pd.LITERAL_URL,"HEAD",{},200),(pd.LITERAL_URL,"GET",{"Content-Length":"1"},400),(pd.LITERAL_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(pd.handle(h));self.assertEqual(h.status,code)
    def test_existing_outline_generator_output_remains_editable(self):
        from tests.test_outline_pptx_device import source,verify_deck
        slides=[("Original report",["A clean original paragraph","தமிழ்"]),("Another title",["Keep untouched"])]
        operation=op("Original","Revised",slide=1,shape=1)
        script=r"""
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
function boot(suffix){
 let out;const ctx={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,Uint32Array,ReadableStream,WritableStream,TransformStream,DecompressionStream,crypto,postMessage:v=>out=v};ctx.self=ctx;vm.createContext(ctx);
 vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync('web/vendor/sax-2.0.1/index.min.js','utf8')+'\n;return exports.parser;})();\n'+fs.readFileSync('web/pptx_device_worker.js','utf8')+'\n;\n'+fs.readFileSync(suffix,'utf8'),ctx);
 return async m=>{await ctx.onmessage({data:m});return out};
}
(async()=>{const c=JSON.parse(fs.readFileSync(0,'utf8')),src=Buffer.from(c.raw,'base64'),outline=boot('web/outline_pptx_worker.js'),edit=boot('web/pptx_literal_edit_worker.js');
 const input=src.buffer.slice(src.byteOffset,src.byteOffset+src.byteLength),made=await outline({id:1,action:'convert',type:'txt',buffer:input});assert(made.ok,made.message);
 const proof=await edit({id:1,action:'proof',buffer:made.output.slice(0),operation:c.op});assert(proof.ok,proof.message);
 const result=await edit({id:1,action:'edit',buffer:made.output.slice(0),operation:c.op});assert(result.ok,result.message);assert.equal(proof.outputSha256,result.outputSha256);
 console.log(JSON.stringify({original:Buffer.from(made.output).toString('base64'),result:{...result,output:Buffer.from(result.output).toString('base64')}}));
})().catch(e=>{console.error(e);process.exit(1)});
"""
        p=subprocess.run(["node","-e",script],input=json.dumps({"raw":base64.b64encode(source(slides)).decode(),"op":operation}),text=True,capture_output=True,cwd=pd.ROOT,timeout=30)
        self.assertEqual(p.returncode,0,p.stderr)
        v=json.loads(p.stdout);original=base64.b64decode(v["original"]);output=base64.b64decode(v["result"]["output"])
        verify_deck(original,slides);verify(original,operation,v["result"],output)
        verify_deck(output,[("Revised report",slides[0][1]),slides[1]])
    def test_worker_independent_actual_presentation_copy(self):
        raw=RAW;cases=[]
        def add(source,operation,ok=True,extra=None):cases.append(dict(raw=base64.b64encode(source).decode(),op=operation,ok=ok,extra=extra or {}))
        add(raw,op());add(raw,op("one","",shape=1));add(raw,op("two","second",slide=2,shape=1));add(fixture(),op(slide=1))
        rng=random.Random(20270102)
        for i in range(25):
            find,shape=rng.choice([("First",2),("தமிழ்",2),("one",1)])
            add(raw,op(find,rng.choice(["Tamil","😀","Å","Å","a,b","a\"b","  literal  ","<x>&"])+str(i),shape=shape))
        for operation in (op(slide=1),op(shape=3),op(paragraph=2),op("First  தமிழ்","x"),op("absent","x"),op(replacement="தமிழ்"),op(find=""),op(replacement="x\n"),op(replacement="a"*1025),op(slide=31),op(shape=501),op(paragraph=1001)):
            add(raw,operation,False)
        add(reverse_order(replace(fixture(),b"Slide one",b"Slide one one")),op("one","two",shape=1),False)
        add(reverse_order(hidden_variant(fixture())),op(),False)
        add(only_text(),op("Only","",slide=1,shape=1),False)
        add(raw+b"trailing",op(),False);add(b"not a PPTX",op(),False);add(raw,op(),False,{"extra":True})
        script=r'''
const fs=require("fs"),vm=require("vm"),assert=require("node:assert/strict"),crypto=require("node:crypto").webcrypto;
let out;const ctx={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,Uint32Array,ReadableStream,WritableStream,TransformStream,DecompressionStream,crypto,postMessage:v=>out=v};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js","utf8")+'\n;return exports.parser;})();\n'+fs.readFileSync("web/pptx_device_worker.js","utf8")+"\n;\n"+fs.readFileSync("web/pptx_literal_edit_worker.js","utf8"),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,crypto,document:{querySelector:()=>({})},window:{}};vm.createContext(ui);
vm.runInContext(fs.readFileSync("web/js/pptx-literal-edit-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={parse,metadataOK,proofMatches};})();"),ui);const t=ui.__test;
for(const q of [__EN__,__TA__])assert(t.parse(q)&&!t.parse(q).invalid,q);
for(const q of ["Replace title in this PPTX","Replace \"old\" with \"new\" in slide 31 shape 1 paragraph 1 of this PPTX"])assert.equal(t.parse(q).invalid,true,q);
for(const q of ["How do I replace text in PowerPoint?","Convert this outline to PowerPoint","Extract text from this PowerPoint","Replace \"a\" with \"b\" in paragraph 1 of this DOCX"])assert.equal(t.parse(q),null,q);
const ab=b=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);
async function call(raw,action,c){const buffer=ab(raw);out=null;await ctx.onmessage({data:{id:1,action,buffer,operation:c.op,...c.extra}});assert(new Uint8Array(buffer).every(x=>x===0));return out;}
(async()=>{const cases=JSON.parse(fs.readFileSync(0,"utf8")),results=[];
 for(const [i,c] of cases.entries()){
  const raw=Buffer.from(c.raw,"base64"),sha=Buffer.from(await crypto.subtle.digest("SHA-256",raw)).toString("hex"),s={size:raw.length};
  const p=await call(raw,"proof",c),v=await call(raw,"edit",c);assert.equal(p.ok,c.ok,JSON.stringify({i,action:"proof",message:p.message}));assert.equal(v.ok,c.ok,JSON.stringify({i,action:"edit",message:v.message}));assert.equal(p.output,undefined);
  if(!v.ok){results.push(null);continue;}
  assert(t.proofMatches(v,p,s,sha,c.op),i);
  if(i===0){
   assert(!t.proofMatches({...v,before:v.before+" wrong",after:v.after+" wrong"},p,s,sha,c.op));
   assert(!t.proofMatches({...v,outputSha256:"a".repeat(64)},p,s,sha,c.op));
   const members=v.members.map((m,i)=>i===0?{...m,sourceSha256:"0".repeat(64),sha256:"0".repeat(64)}:m);assert(!t.proofMatches({...v,members},p,s,sha,c.op));
  }
  results.push({...v,output:Buffer.from(v.output).toString("base64")});
 }console.log(JSON.stringify(results));})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN)).replace("__TA__",json.dumps(TA))
        p=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,capture_output=True,cwd=pd.ROOT,timeout=180)
        self.assertEqual(p.returncode,0,p.stderr[:4000]);out=json.loads(p.stdout);yes=no=0
        self.assertEqual(len(out),len(cases))
        for c,v in zip(cases,out):
            if not c["ok"]:self.assertIsNone(v);no+=1;continue
            verify(base64.b64decode(c["raw"]),c["op"],v,base64.b64decode(v["output"]));yes+=1
        print(f"Independent editable PPTX oracle: {yes} actual copies, {no} refusals")
        self.assertEqual((yes,no),(29,18))
if __name__=="__main__":unittest.main()
