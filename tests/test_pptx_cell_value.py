"""Genuine existing PPTX table cell copy; independent editable deck and exact ZIP/XML/style oracle."""
import base64,hashlib,io,json,random,re,struct,subprocess,unittest,zipfile,zlib
from posixpath import normpath
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape
from pptx import Presentation
from pptx.util import Inches
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR,PP_ALIGN
from backend import pptx_device as pd
from tests.test_pptx_device import replace,reverse_order,hidden_variant,MIME
from tests.test_pptx_literal_edit import slides,sha_slides
from tests.test_mithi_assets import Handler
V="  தமிழ் & <literal> 😀  "
EN='Set cell in slide 1 shape 2 row 1 column 1 of this PPTX to '+json.dumps(V,ensure_ascii=False)
TA='இந்த PPTX கோப்பில் ஸ்லைடு 1 வடிவம் 2 வரிசை 1 நெடுவரிசை 2 இல் உள்ள கலத்தை '+json.dumps(V,ensure_ascii=False)+' என மாற்று'
CLEAR='Clear cell in slide 1 shape 2 row 2 column 1 of this PPTX'
TA_CLEAR='இந்த PPTX கோப்பில் ஸ்லைடு 1 வடிவம் 2 வரிசை 2 நெடுவரிசை 1 இல் உள்ள கலத்தை காலியாக்கு'
def op(row=1,column=1,value=V,slide=1,shape=2):return dict(column=column,row=row,shape=shape,slide=slide,value=value)
def fixture(*,other=False,ppr=False,multiple=False,split=False,br=False,merged=False):
    d=Presentation();s=d.slides.add_slide(d.slide_layouts[6]);s.shapes.add_textbox(Inches(1),Inches(1),Inches(4),Inches(1)).text="Keep readable report"
    t=s.shapes.add_table(2,2,Inches(1),Inches(3),Inches(5),Inches(2)).table
    for row in t.rows:
        for c in row.cells:
            c.fill.solid();c.fill.fore_color.rgb=RGBColor(230,240,250);c.margin_left=Inches(.1);c.vertical_anchor=MSO_ANCHOR.MIDDLE
    if ppr:t.cell(0,0).text_frame.paragraphs[0].alignment=PP_ALIGN.CENTER
    p=t.cell(0,1).text_frame.paragraphs[0];p.alignment=PP_ALIGN.CENTER
    r=p.add_run();r.text="";r.font.bold=True;r.font.italic=True;r.font.color.rgb=RGBColor(18,52,86)
    p=t.cell(1,0).text_frame.paragraphs[0];r=p.add_run();r.text="Original & value";r.font.bold=True;r.font.color.rgb=RGBColor(85,34,17)
    t.cell(1,1).text="Unchanged"
    if multiple:t.cell(0,0).text_frame.add_paragraph().text="Second"
    if split:
        p=t.cell(0,0).text_frame.paragraphs[0];p.add_run().text="First";p.add_run().text="Second"
    if br:
        p=t.cell(0,0).text_frame.paragraphs[0];p.add_run().text="First";p.add_line_break();p.add_run().text="Second"
    if merged:t.cell(0,0).merge(t.cell(0,1))
    if other:
        s=d.slides.add_slide(d.slide_layouts[6]);s.shapes.add_textbox(Inches(1),Inches(1),Inches(4),Inches(1)).text="Other slide"
        d.slides.add_slide(d.slide_layouts[6])
    b=io.BytesIO();d.save(b);return b.getvalue()
def last_cell():
    d=Presentation();s=d.slides.add_slide(d.slide_layouts[6])
    t=s.shapes.add_table(1,1,Inches(1),Inches(3),Inches(5),Inches(2)).table;t.cell(0,0).text="Only"
    b=io.BytesIO();d.save(b);return b.getvalue()
def ending_style(raw):
    a=b'<a:tc><a:txBody><a:bodyPr/><a:lstStyle/><a:p/></a:txBody>'
    b=a.replace(b'<a:p/>',b'<a:p><a:endParaRPr b="1"/></a:p>')
    return replace(raw,a,b)
RAW=fixture()
def verify(raw,operation,result,output):
    before=Presentation(io.BytesIO(raw));after=Presentation(io.BytesIO(output))
    si,sh,ri,ci=[operation[k]-1 for k in ("slide","shape","row","column")]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        rels=ET.fromstring(z.read("ppt/_rels/presentation.xml.rels"));mapping={r.get("Id"):r.get("Target") for r in rels}
        root=ET.fromstring(z.read("ppt/presentation.xml"));ids=root.findall(".//{http://schemas.openxmlformats.org/presentationml/2006/main}sldId")
        paths=[mapping[x.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")] for x in ids]
        order=[v.lstrip("/") if v.startswith("/") else normpath("ppt/"+v) for v in paths]
    part=order[si];original=slides(before);edited=slides(after);orig_sha=sha_slides(original)
    a=before.slides[si].shapes[sh].table.cell(ri,ci);b=after.slides[si].shapes[sh].table.cell(ri,ci)
    assert b.text==operation["value"] and result["before"]==a.text and result["after"]==b.text
    assert a._tc.tcPr.xml==b._tc.tcPr.xml
    p,q=a.text_frame.paragraphs[0],b.text_frame.paragraphs[0]
    assert len(a.text_frame.paragraphs)==len(b.text_frame.paragraphs)==1
    assert (p._p.pPr.xml if p._p.pPr is not None else None)==(q._p.pPr.xml if q._p.pPr is not None else None)
    if p.runs:
        assert len(p.runs)==len(q.runs)==1
        assert (p.runs[0]._r.rPr.xml if p.runs[0]._r.rPr is not None else None)==(q.runs[0]._r.rPr.xml if q.runs[0]._r.rPr is not None else None)
    else:assert len(q.runs)==1 and q.runs[0]._r.rPr is None
    original[si]["blocks"][sh]["rows"][ri][ci][0]=operation["value"]
    assert original==edited and result["originalTextSha256"]==orig_sha and result["editedTextSha256"]==sha_slides(edited)
    for s,t in zip(before.slides,after.slides):
        assert len(s.shapes)==len(t.shapes)
        for x,y in zip(s.shapes,t.shapes):
            assert (x.left,x.top,x.width,x.height,x.shape_type)==(y.left,y.top,y.width,y.height,y.shape_type)
            if x.has_table:
                assert [r.height for r in x.table.rows]==[r.height for r in y.table.rows]
                assert [c.width for c in x.table.columns]==[c.width for c in y.table.columns]
                for old,new in zip(x.table.iter_cells(),y.table.iter_cells()):assert old._tc.tcPr.xml==new._tc.tcPr.xml
    assert result["operation"]==operation and result["part"]==part and result["order"]==order
    assert result["sourceSize"]==len(raw) and result["sourceSha256"]==hashlib.sha256(raw).hexdigest()
    assert result["outputSize"]==len(output)<=2097152 and result["outputSha256"]==hashlib.sha256(output).hexdigest()
    with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(io.BytesIO(output)) as made:
        assert made.namelist()==z.namelist() and made.testzip() is None and not made.comment
        off=central=0
        for n,info,m in zip(z.namelist(),made.infolist(),result["members"]):
            x,y=z.read(n),made.read(n)
            if n==part:
                # Independent fixture-only raw exact physical table row/cell
                # oracle, with Python-pptx confirming geometry and values.
                table=list(re.finditer(rb'<a:tbl(?=[\s>])[^>]*>.*?</a:tbl>',x,re.S));assert len(table)==1
                t=table[0];r=list(re.finditer(rb'<a:tr(?=[\s>])[^>]*>.*?</a:tr>',t.group(),re.S))[ri]
                c=list(re.finditer(rb'<a:tc(?=[\s>])[^>]*>.*?</a:tc>',r.group(),re.S))[ci]
                start=t.start()+r.start()+c.start();body=c.group()
                leaf=b'<a:t xml:space="preserve">'+escape(operation["value"]).encode()+b'</a:t>'
                oldleaf=re.search(rb'<a:t(?:\s[^>]*)?(?:/>|>[^<]*</a:t>)',body)
                if oldleaf:
                    aa,bb=oldleaf.span();ins=leaf
                elif b'<a:p/>' in body:
                    aa=body.index(b'<a:p/>');bb=aa+len(b'<a:p/>');ins=b'<a:p><a:r>'+leaf+b'</a:r></a:p>'
                else:
                    aa=body.index(b'</a:p>');bb=aa;ins=b'<a:r>'+leaf+b'</a:r>'
                assert y==x[:start+aa]+ins+x[start+bb:]
            else:assert x==y
            crc=zlib.crc32(y)&0xffffffff
            assert info.header_offset==off and info.compress_type==zipfile.ZIP_STORED and info.CRC==crc and info.flag_bits==0 and info.date_time==(1980,1,1,0,0,0) and not info.extra and not info.comment
            assert m==dict(name=n,sourceSize=len(x),sourceSha256=hashlib.sha256(x).hexdigest(),size=len(y),sha256=hashlib.sha256(y).hexdigest(),crc32=f"{crc:08x}")
            off+=30+len(n)+len(y);central+=46+len(n)
        assert struct.unpack_from("<IHHHHIIH",output,len(output)-22)==(0x06054b50,0,0,len(made.namelist()),len(made.namelist()),central,off,0)
        assert off+central+22==len(output)
class PptxCellTests(unittest.TestCase):
    def test_exact_immutable_asset(self):
        raw=pd.CELL_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),pd.CELL_PINS[pd.CELL_WORKER])
        self.assertIn(pd.CELL_URL,(pd.ROOT/"web/js/pptx-cell-value-tools.js").read_text())
        self.assertIn("web/pptx_cell_value_worker.js -text",(pd.ROOT/".gitattributes").read_text().splitlines())
        for path in (pd.CELL_URL,pd.LITERAL_URL,pd.URL,pd.OUTLINE_URL,pd.LICENSE):
            h=Handler(path);self.assertTrue(pd.handle(h));self.assertEqual(h.status,200)
            if path==pd.CELL_URL:
                body=h.wfile.getvalue();self.assertEqual((len(body),hashlib.sha256(body).hexdigest()),(pd.CELL_BUNDLE_BYTES,pd.CELL_BUNDLE_SHA));self.assertTrue(body.endswith(raw))
                for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
        for path,method,headers,code in ((pd.CELL_URL+"?source=x","GET",{},404),(pd.CELL_URL,"POST",{},405),(pd.CELL_URL,"HEAD",{},200),(pd.CELL_URL,"GET",{"Content-Length":"1"},400),(pd.CELL_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(pd.handle(h));self.assertEqual(h.status,code)
    def test_worker_independent_editable_table_cells(self):
        raw=RAW;cases=[]
        def add(src,operation,ok=True,extra=None):cases.append(dict(raw=base64.b64encode(src).decode(),op=operation,ok=ok,extra=extra or {}))
        add(raw,op());add(raw,op(column=2));add(raw,op(row=2,value=""));add(fixture(ppr=True),op());add(reverse_order(fixture(other=True)),op(slide=3))
        add(replace(raw,b"<a:t></a:t>",b"<a:t/>"),op(column=2))
        rng=random.Random(20270102)
        for i in range(24):
            r,c=rng.choice([(1,1),(1,2),(2,1),(2,2)])
            add(raw,op(r,c,rng.choice(["001","தமிழ்","😀","Å","Å","a,b","a\"b","  literal  ","<x>&"])+str(i)))
        for operation in (op(row=3),op(column=3),op(shape=1),op(slide=2),op(row=0),op(column=21),op(value=""),op(row=2,value="Original & value"),op(value="x\n"),op(value="x"*1025)):
            add(raw,operation,False)
        for src in (fixture(multiple=True),fixture(split=True),fixture(br=True),fixture(merged=True),ending_style(raw),hidden_variant(raw)):
            add(src,op(),False)
        add(last_cell(),op(value="",shape=1),False);add(raw+b"trailing",op(),False);add(b"not a PPTX",op(),False);add(raw,op(),False,{"extra":True})
        script=r'''
const fs=require("fs"),vm=require("vm"),assert=require("node:assert/strict"),crypto=require("node:crypto").webcrypto;
let out;const ctx={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,Uint32Array,ReadableStream,WritableStream,TransformStream,DecompressionStream,crypto,postMessage:v=>out=v};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js","utf8")+'\n;return exports.parser;})();\n'+fs.readFileSync("web/pptx_device_worker.js","utf8")+"\n;\n"+fs.readFileSync("web/pptx_cell_value_worker.js","utf8"),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,crypto,document:{querySelector:()=>({})},window:{}};vm.createContext(ui);
vm.runInContext(fs.readFileSync("web/js/pptx-cell-value-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={parse,metadataOK,proofMatches};})();"),ui);const t=ui.__test;
for(const q of [__EN__,__TA__,__CLEAR__,__TA_CLEAR__])assert(t.parse(q)&&!t.parse(q).invalid,q);
for(const q of ["Clear cell in this PPTX","Set cell in slide 1 shape 2 row 0 column 1 of this PPTX to \"x\""])assert.equal(t.parse(q).invalid,true,q);
for(const q of ["How do I clear a table cell in PowerPoint?","Convert this outline to PowerPoint","Extract text from this PowerPoint","Set cell in table 1 row 1 column 1 of this DOCX to \"a\"","Replace \"a\" with \"b\" in slide 1 shape 1 paragraph 1 of this PPTX"])assert.equal(t.parse(q),null,q);
const ab=b=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);
async function call(raw,action,c){const buffer=ab(raw);out=null;await ctx.onmessage({data:{id:1,action,buffer,operation:c.op,...c.extra}});assert(new Uint8Array(buffer).every(x=>x===0));return out;}
(async()=>{const cases=JSON.parse(fs.readFileSync(0,"utf8")),results=[];
 for(const [i,c] of cases.entries()){
  const raw=Buffer.from(c.raw,"base64"),sha=Buffer.from(await crypto.subtle.digest("SHA-256",raw)).toString("hex"),s={size:raw.length};
  const p=await call(raw,"proof",c),v=await call(raw,"edit",c);assert.equal(p.ok,c.ok,JSON.stringify({i,action:"proof",message:p.message}));assert.equal(v.ok,c.ok,JSON.stringify({i,action:"edit",message:v.message}));assert.equal(p.output,undefined);
  if(!v.ok){results.push(null);continue;}
  assert(t.proofMatches(v,p,s,sha,c.op),i);
  if(i===0){
   assert(!t.proofMatches({...v,before:"wrong"},p,s,sha,c.op));
   assert(!t.proofMatches({...v,outputSha256:"a".repeat(64)},p,s,sha,c.op));
   const members=v.members.map((m,i)=>i===0?{...m,sourceSha256:"0".repeat(64),sha256:"0".repeat(64)}:m);assert(!t.proofMatches({...v,members},p,s,sha,c.op));
  }
  results.push({...v,output:Buffer.from(v.output).toString("base64")});
 }console.log(JSON.stringify(results));})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN)).replace("__TA__",json.dumps(TA)).replace("__CLEAR__",json.dumps(CLEAR)).replace("__TA_CLEAR__",json.dumps(TA_CLEAR))
        p=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,capture_output=True,cwd=pd.ROOT,timeout=180)
        self.assertEqual(p.returncode,0,p.stderr[:4000]);out=json.loads(p.stdout);yes=no=0
        self.assertEqual(len(out),len(cases))
        for c,v in zip(cases,out):
            if not c["ok"]:self.assertIsNone(v);no+=1;continue
            verify(base64.b64decode(c["raw"]),c["op"],v,base64.b64decode(v["output"]));yes+=1
        print(f"Independent editable PPTX table cell oracle: {yes} actual copies, {no} refusals")
        self.assertEqual((yes,no),(30,20))
if __name__=="__main__":unittest.main()
