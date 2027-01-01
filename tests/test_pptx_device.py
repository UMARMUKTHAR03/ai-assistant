"""Actual pinned native PowerPoint reader, typed package graph, private source."""
import base64
import hashlib
import io
import json
import re
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from pptx import Presentation
from pptx.util import Inches
from backend import pptx_device as pd
from backend.files_gen import build_document
from tests.test_mithi_assets import Handler
from tests import test_accounts

MIME="application/vnd.openxmlformats-officedocument.presentationml.presentation"
TEXT=" First  தமிழ் \tline\nend "
AFTER="<img src=x onerror=alert(1)> & literal \u202eunsafe"
SLIDES=[
    {"index":1,"blocks":[{"kind":"text","paragraphs":["Slide one"]},{"kind":"text","paragraphs":[TEXT,""]},{"kind":"table","rows":[[["A","second"],[" B "]],[["தமிழ்"],["2"]]]},{"kind":"text","paragraphs":[AFTER]}]},
    {"index":2,"blocks":[{"kind":"text","paragraphs":["Slide two"]}]},
    {"index":3,"blocks":[]},
]
COUNTS={"slides":3,"shapes":5,"paragraphs":10,"tables":1,"cells":4}


def fixture():
    d=Presentation();s=d.slides.add_slide(d.slide_layouts[1]);s.shapes.title.text="Slide one"
    tf=s.placeholders[1].text_frame;tf.clear();p=tf.paragraphs[0]
    p.add_run().text=" First  ";r=p.add_run();r.text="தமிழ் ";r.font.bold=True
    p.add_run().text="\tline";p.add_line_break();p.add_run().text="end ";tf.add_paragraph()
    t=s.shapes.add_table(2,2,Inches(1),Inches(3),Inches(5),Inches(2)).table
    t.cell(0,0).text="A";t.cell(0,0).text_frame.add_paragraph().text="second"
    t.cell(0,1).text=" B ";t.cell(1,0).text="தமிழ்";t.cell(1,1).text="2"
    s.shapes.add_textbox(Inches(1),Inches(5),Inches(6),Inches(1)).text=AFTER
    s=d.slides.add_slide(d.slide_layouts[6]);s.shapes.add_textbox(Inches(1),Inches(1),Inches(6),Inches(1)).text="Slide two"
    d.slides.add_slide(d.slide_layouts[6]);b=io.BytesIO();d.save(b);return b.getvalue()


def mutate(raw,changes=None,extra=None,remove=()):
    changes=changes or {};extra=extra or {};out=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as old,zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as new:
        for n in old.namelist():
            if n not in remove:
                value=old.read(n)
                if n in changes:value=changes[n](value)
                new.writestr(n,value)
        for n,value in extra.items():new.writestr(n,value)
    return out.getvalue()

def replace(raw,old,new,part="ppt/slides/slide1.xml"):
    def change(v):
        assert old in v,(part,old)
        return v.replace(old,new,1)
    return mutate(raw,{part:change})

def reverse_order(raw):
    def change(data):
        entries=re.findall(rb"<p:sldId\b[^>]*/>",data);assert len(entries)==3
        return data.replace(b"".join(entries),b"".join(reversed(entries)),1)
    return mutate(raw,{"ppt/presentation.xml":change})

def hidden_variant(raw):
    return replace(raw,b"<p:sld ",b"<p:sld show='0' ")

def variants(raw):
    def e(old,new,part="ppt/slides/slide1.xml"):return replace(raw,old,new,part)
    pr="ppt/_rels/presentation.xml.rels";mr="ppt/slideMasters/_rels/slideMaster1.xml.rels";lr="ppt/slideLayouts/_rels/slideLayout2.xml.rels";sr="ppt/slides/_rels/slide1.xml.rels"
    yield "hidden slide",hidden_variant(raw)
    yield "hidden shape",e(b'<p:cNvPr id="2"',b'<p:cNvPr hidden="1" id="2"')
    yield "invalid show flag",e(b"<p:sld ",b"<p:sld show='maybe' ")
    yield "hidden inherited shape",e(b'<p:cNvPr id="2"',b'<p:cNvPr hidden="1" id="2"',"ppt/slideMasters/slideMaster1.xml")
    yield "malformed template shape tree",e(b"<p:spTree>",b"<p:spTree><p:sp/>","ppt/slideMasters/slideMaster1.xml")
    yield "custom inherited text",e(b"Click to edit Master title style",b"Unreviewed master text","ppt/slideMasters/slideMaster1.xml")
    yield "actual slide field",e(b"<a:r><a:t>Slide one</a:t></a:r>",b"<a:fld type='slidenum'><a:t>1</a:t></a:fld>")
    yield "merged cell",e(b"<a:tc>",b"<a:tc gridSpan='2'>")
    yield "wrong table data uri",e(b"2006/table",b"2006/chart")
    yield "nonrectangular table",e(b'<a:gridCol w=',b'<a:gridCol w="1"/><a:gridCol w=')
    yield "unknown graphic",e(b"<p:spTree>",b"<p:spTree><p:pic/>")
    yield "timing",e(b"</p:sld>",b"<p:timing/></p:sld>")
    yield "external link",e(b'Target="../slideLayouts/slideLayout2.xml"',b'Target="https://example.invalid/slide.xml" TargetMode="External"',sr)
    yield "relationship wrong full URI",e(b"http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout",b"https://example.invalid/relationships/slideLayout",sr)
    yield "noncanonical relationship",e(b"../slideLayouts/slideLayout2.xml",b"../slideLayouts/../slideLayouts/slideLayout2.xml",sr)
    yield "wrong layout back pointer",e(b"../slideMasters/slideMaster1.xml",b"../slideMasters/slideMaster9.xml",lr)
    yield "missing required template shape tree",e(b"<p:spTree>",b"<p:cSld>","ppt/slideLayouts/slideLayout2.xml")
    yield "wrong layout type",e(b"relationships/slideLayout",b"relationships/slideMaster",sr)
    yield "missing slide relationship",mutate(raw,remove=(sr,))
    yield "missing master layout list target",e(b"../slideLayouts/slideLayout1.xml",b"../slideLayouts/slideLayout2.xml",mr)
    yield "duplicate relationship id",e(b'Id="rId8"',b'Id="rId7"',pr)
    yield "duplicate slide target",e(b"slides/slide2.xml",b"slides/slide1.xml",pr)
    yield "duplicate slide list id",e(b'<p:sldId id="257"',b'<p:sldId id="256"',"ppt/presentation.xml")
    yield "wrong slide list relation",e(b'r:id="rId8"',b'r:id="rId1"',"ppt/presentation.xml")
    yield "macro manifest",e(b"presentationml.presentation.main+xml",b"presentationml.presentation.macroEnabled.main+xml","[Content_Types].xml")
    yield "bad printer metadata",mutate(raw,{"ppt/printerSettings/printerSettings1.bin":lambda b:bytes([b[0]^1])+b[1:]})
    yield "bad thumbnail metadata",mutate(raw,{"docProps/thumbnail.jpeg":lambda b:bytes([b[0]^1])+b[1:]})
    yield "unknown extension",e(b"E76CE94A-603C-4142-B9EB-6D1370010A27",b"00000000-0000-0000-0000-000000000000","ppt/presProps.xml")
    yield "external metadata base",e(b"<HyperlinkBase></HyperlinkBase>",b"<HyperlinkBase>https://example.invalid/</HyperlinkBase>","docProps/app.xml")
    yield "unbound media part",mutate(raw,extra={"ppt/media/unbound.bin":b"not used"})
    yield "unknown binary part",mutate(raw,extra={"ppt/embeddings/data.bin":b"not used"})
    yield "unbound valid slide",mutate(raw,extra={"ppt/slides/slide99.xml":b"<x/>"})
    yield "traversal",mutate(raw,extra={"ppt/slides/../slide1.xml":b"<x/>"})
    yield "DTD",e(b"<p:sld ",b"<!DOCTYPE doc [<!ENTITY x 'test'>]><p:sld ")
    yield "unknown entity",e(b"Slide one",b"&x;")
    yield "invalid XML numeric control",e(b"Slide one",b"&#x85;")
    yield "duplicate raw attribute",e(b'<p:cNvPr id="2"',b'<p:cNvPr id="2" id="3"')
    yield "duplicate expanded attribute",e(b'<p:cNvPr id="2"',b'<p:cNvPr xmlns:q="http://www.w3.org/XML/1998/namespace" xml:space="preserve" q:space="default" id="2"')
    yield "foreign namespace",e(b"<a:t>Slide one</a:t>",b"<p:t>Slide one</p:t>")
    d=Presentation(io.BytesIO(raw));d.slides[0].notes_slide.notes_text_frame.text="Synthetic speaker note";b=io.BytesIO();d.save(b);yield "real speaker notes",b.getvalue()
    yield "oversize expanded",mutate(raw,{"ppt/slides/slide1.xml":lambda _:b"x"*(2*1024*1024+1)})
    yield "expansion ratio",e(b"Slide one",b"x"*500000)
    yield "too many paragraphs",e(b"<a:p><a:r><a:t>Slide one",b"<a:p/>"*1001+b"<a:p><a:r><a:t>Slide one")
    yield "trailing ZIP data",raw+b"trailing"
    yield "over source cap",bytes(2097153)
    out=io.BytesIO()
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore",UserWarning)
        with zipfile.ZipFile(io.BytesIO(raw)) as old,zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as new:
            for n in old.namelist():new.writestr(n,old.read(n))
            new.writestr("ppt/slides/slide1.xml",old.read("ppt/slides/slide1.xml"))
    yield "duplicate member",out.getvalue()
    b=bytearray(raw);b[14]^=1;yield "local CRC mismatch",bytes(b)
    b=bytearray(raw);b[6]|=1;yield "local encrypted flag mismatch",bytes(b)
    yield "truncated",raw[:-15]
    yield "empty",b""
    yield "nonzip",b"not a PPTX"

class PptxAssets(unittest.TestCase):
    def test_pin_and_policy(self):
        raw=pd.WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(pd.WORKER_BYTES,pd.WORKER_SHA))
        self.assertIn(pd.PREFIX,(pd.ROOT/"web/js/pptx-tools.js").read_text())
        self.assertIn("web/pptx_device_worker.js -text",(pd.ROOT/".gitattributes").read_text().splitlines())
        license=pd.SAX_VENDOR.joinpath("LICENSE.md").read_bytes()
        for method,path in (("GET",pd.URL),("HEAD",pd.URL),("GET",pd.LICENSE)):
            h=Handler(path,method);self.assertTrue(pd.handle(h));self.assertEqual(h.status,200)
            body=h.wfile.getvalue()
            if path==pd.LICENSE:self.assertEqual(body,license)
            elif method=="GET":
                self.assertTrue(body.endswith(raw));self.assertIn(license,body);self.assertIn(pd.SAX_VENDOR.joinpath("index.min.js").read_bytes(),body)
            else:self.assertEqual(body,b"")
            for v in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(v,h.out["Content-Security-Policy"])
            self.assertEqual(h.out["Cache-Control"],"public, max-age=31536000, immutable")
    def test_asset_denials_tamper(self):
        for method,path,headers,status in [
            ("POST",pd.URL,{},405),("GET",pd.URL+"?x=1",{},404),("GET",pd.PREFIX+"extra",{},404),
            ("GET",pd.URL,{"Content-Length":"1"},400),("GET",pd.URL,{"Transfer-Encoding":"chunked"},400),
            ("GET",pd.URL,{"Content-Encoding":"gzip"},400),("GET",pd.URL,{"Origin":"https://untrusted.invalid"},403),
            ("GET",pd.URL,{"Sec-Fetch-Site":"cross-site"},403)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(pd.handle(h));self.assertEqual(h.status,status,(path,headers))
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"worker.js";raw=pd.WORKER.read_bytes();p.write_bytes(bytes([raw[0]^1])+raw[1:])
            with patch.object(pd,"WORKER",p):
                h=Handler(pd.URL);pd.handle(h);self.assertEqual(h.status,503)


class PptxWorker(unittest.TestCase):
    def test_real_deck_generator_graph_order_and_refusals(self):
        raw=fixture()
        _,_,own=build_document("synthetic.pptx","# First heading\nEnglish and தமிழ்\n\n# Second heading\nMore text")
        reverse=reverse_order(raw)
        absolute=replace(raw,b'Target="../slideLayouts/slideLayout2.xml"',b'Target="/ppt/slideLayouts/slideLayout2.xml"',"ppt/slides/_rels/slide1.xml.rels")
        d=Presentation()
        for i in range(30):
            slide=d.slides.add_slide(d.slide_layouts[1]);slide.shapes.title.text="Slide "+str(i+1)
        b=io.BytesIO();d.save(b);max_slides=b.getvalue()
        d.slides.add_slide(d.slide_layouts[1]);b=io.BytesIO();d.save(b);over_slides=b.getvalue()
        cases=[("real deck",raw),("own generator",own),("reversed deck order",reverse),("canonical absolute relationship",absolute),("30 slides",max_slides),("over slide limit",over_slides),*variants(raw)]
        script=r'''
const fs=require("fs"),vm=require("vm"),crypto=require("crypto").webcrypto;
let out;const ctx={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,ReadableStream,WritableStream,TransformStream,DecompressionStream,self:{postMessage:v=>{out=JSON.parse(JSON.stringify(v))}}};
vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js",'utf8')+'\n;return exports.parser;})();\n'+fs.readFileSync("web/pptx_device_worker.js",'utf8'),ctx);
(async()=>{const cases=JSON.parse(fs.readFileSync(0,'utf8'));const results=[];
 for(const [name,b64] of cases){out=null;ctx.buf=Uint8Array.from(Buffer.from(b64,'base64')).buffer;await vm.runInContext('self.onmessage({data:{buffer:buf}})',ctx);results.push([name,out]);}
 console.log(JSON.stringify(results));
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        response=subprocess.run(["node","-e",script],cwd=pd.ROOT,input=json.dumps([(n,base64.b64encode(b).decode()) for n,b in cases]),text=True,capture_output=True,timeout=90)
        self.assertEqual(response.returncode,0,response.stderr)
        results=dict(json.loads(response.stdout))
        for name,data in cases[:5]:
            self.assertTrue(results[name]["ok"],(name,results[name]))
            self.assertEqual(results[name]["result"]["sha256"],hashlib.sha256(data).hexdigest())
        actual=results["real deck"]["result"]
        self.assertEqual(actual["slides"],SLIDES);self.assertEqual(actual["counts"],COUNTS)
        self.assertEqual(results["canonical absolute relationship"]["result"]["slides"],SLIDES)
        self.assertEqual(results["reversed deck order"]["result"]["slides"],[{**x,"index":i+1} for i,x in enumerate(reversed(SLIDES))])
        self.assertEqual([s.shapes.title.text if s.shapes.title else None for s in Presentation(io.BytesIO(reverse)).slides],[None,None,"Slide one"])
        self.assertEqual(results["30 slides"]["result"]["counts"]["slides"],30)
        self.assertEqual(results["own generator"]["result"]["slides"][0]["blocks"][1]["paragraphs"],["English and தமிழ்"])
        for name,_ in cases[5:]:
            self.assertFalse(results[name]["ok"],(name,results[name]))
            self.assertNotIn("result",results[name])


class PptxSources(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def action(self,c,action,**kw):return c.post("/api/workspace",json={"action":action,**kw})
    def upload(self,c,name,raw):
        r=self.action(c,"upload",name=name,data=base64.b64encode(raw).decode());self.assertEqual(r.status_code,200,r.text)
        return {"id":r.json()["id"],"source":"generated","name":name}
    def read(self,c,ref,include=True,**kw):return self.action(c,"pptx-device-source",**ref,includeBytes=include,**kw)
    def test_owner_name_immutable_trash(self):
        raw=fixture();self.signup(self.a,"DeckOwner");self.signup(self.b,"DeckOther")
        a=self.upload(self.a,"notes.pptx",raw);foreign=self.upload(self.b,"notes.pptx",raw)
        result=self.read(self.a,a);self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(base64.b64decode(result.json()["data"]),raw)
        meta=self.read(self.a,a,False);self.assertEqual(meta.status_code,200);self.assertEqual(meta.json(),{"name":"notes.pptx","size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
        for c,ref,include,kw in ((self.b,a,True,{}),(self.a,foreign,True,{}),(self.a,{**a,"name":"renamed.pptx"},True,{}),(self.a,{**a,"source":"uploaded"},True,{}),(self.a,a,"yes",{}),(self.a,a,True,{"extra":"value"})):
            r=self.read(c,ref,include,**kw);self.assertEqual(r.status_code,400,r.text);self.assertNotIn("data",r.json())
        self.assertEqual(len(self.action(self.a,"list").json()["files"]),1)
        self.assertEqual(self.action(self.a,"rename",id=a["id"],source=a["source"],name="changed.pptx").status_code,200)
        self.assertEqual(self.read(self.a,a,False).status_code,400)
        changed={**a,"name":"changed.pptx"};self.assertEqual(self.read(self.a,changed,False).status_code,200)
        self.assertEqual(self.action(self.a,"delete",**changed).status_code,200)
        self.assertEqual(self.read(self.a,changed).status_code,400)
    def test_pending_bound_locked_and_unknown(self):
        _,_,raw=build_document("pending.pptx","Pending slide\nTamil தமிழ் ordinary text");self.signup(self.a,"DeckOrigin")
        reply=self.a.post("/api/attachments",headers={"X-File-Name":"pending.pptx","X-Chat-Upload":"1"},content=raw)
        self.assertEqual(reply.status_code,200,reply.text);attach=reply.json();ref={"id":attach["blobId"],"source":"uploaded","name":"pending.pptx"}
        self.assertEqual(self.read(self.a,ref).status_code,400)
        sent=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Inspect synthetic notes","attachments":[attach]});self.assertEqual(sent.status_code,200,sent.text)
        cid=sent.json()["threadId"];self.assertEqual(self.read(self.a,ref,False).status_code,200)
        project=self.a.post("/api/conversations",json={"action":"project-create","name":"Independent"}).json()["projects"][0]["id"]
        self.assertEqual(self.action(self.a,"project-file-add",projectId=project,source="uploaded",id=ref["id"]).status_code,200)
        self.assertEqual(self.a.post("/api/conversations",json={"action":"lock","id":cid,"locked":True}).status_code,200)
        self.assertEqual(self.action(self.a,"project-file-download",projectId=project,source="uploaded",id=ref["id"]).status_code,200)
        self.assertEqual(self.read(self.a,ref,False).status_code,400)
        self.assertEqual(self.read(self.a,self.upload(self.a,"not-deck.txt",b"text")).status_code,400)
