"""Pinned local Word main-body reader, actual package fixtures, scoped saved bytes."""
import base64
import hashlib
import io
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from docx import Document
from backend import docx_device as dd
from backend.files_gen import build_docx_from_text
from tests.test_mithi_assets import Handler
from tests import test_accounts

MIME="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TEXT=" First  தமிழ் \tline\nend "
AFTER="<img src=x onerror=alert(1)> & literal \u202eunsafe"
BLOCKS=[
    {"kind":"paragraph","text":TEXT},
    {"kind":"paragraph","text":""},
    {"kind":"table","rows":[[["A","second"],[" B "]],[["தமிழ்"],["2"]]]},
    {"kind":"paragraph","text":AFTER},
]
COUNTS={"paragraphs":8,"tables":1,"cells":4}


def fixture():
    d=Document()
    p=d.add_paragraph(" First  ");p.add_run("தமிழ் ").bold=True;p.add_run("\tline\nend ")
    d.add_paragraph("")
    t=d.add_table(rows=2,cols=2)
    t.cell(0,0).text="A";t.cell(0,0).add_paragraph("second")
    t.cell(0,1).text=" B ";t.cell(1,0).text="தமிழ்";t.cell(1,1).text="2"
    d.add_paragraph(AFTER);b=io.BytesIO();d.save(b)
    return b.getvalue()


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


def variants(raw):
    def edit(old,new,part="word/document.xml"):
        def change(v):
            assert old in v,(part,old)
            return v.replace(old,new,1)
        return mutate(raw,{part:change})
    yield "hidden run",edit(b"<w:b/>",b"<w:b/><w:vanish/>")
    yield "hidden style",edit(b"<w:sz w:val=",b"<w:vanish/><w:sz w:val=", "word/styles.xml")
    yield "revisions",edit(b"<w:body>",b"<w:body><w:ins w:id='1'/>")
    yield "style protection",edit(b"</w:settings>",b"<w:documentProtection w:enforcement='1'/></w:settings>","word/settings.xml")
    yield "field",edit(b"<w:body>",b"<w:body><w:p><w:r><w:instrText>DATE</w:instrText></w:r></w:p>")
    yield "merged table",edit(b"<w:tcPr>",b"<w:tcPr><w:gridSpan w:val='2'/>")
    yield "nested table",edit(b"<w:tc>",b"<w:tc><w:tbl/>")
    yield "header",edit(b"<w:pgSz ",b"<w:headerReference w:type='default' r:id='rId1'/><w:pgSz ")
    yield "unknown namespace",edit(b"<w:p/>",b"<m:p/>")
    yield "duplicate raw attribute",edit(b"<w:b/>",b"<w:b w:val='1' w:val='0'/>")
    yield "duplicate expanded attribute",edit(b"<w:b/>",b"<w:b xmlns:q='http://schemas.openxmlformats.org/wordprocessingml/2006/main' w:val='1' q:val='0'/>")
    yield "DTD",edit(b"<w:document ",b"<!DOCTYPE doc [<!ENTITY x 'test'>]><w:document ")
    yield "unknown entity",edit(b" First  ",b"&test;")
    yield "unexpected bibliography data",edit(b"StyleName=\"APA\"/>",b"StyleName=\"APA\"><b:Source/></b:Sources>","customXml/item1.xml")
    yield "inert default bibliography wrong URI",edit(b"/2006/bibliography",b"/2006/other","customXml/itemProps1.xml")
    yield "relationship wrong prefix",edit(b"http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles",b"https://example.invalid/relationships/styles","word/_rels/document.xml.rels")
    yield "external link",edit(b'Target="styles.xml"',b'Target="https://example.invalid/styles.xml" TargetMode="External"',"word/_rels/document.xml.rels")
    yield "active package type",edit(b"wordprocessingml.document.main+xml",b"wordprocessingml.document.macroEnabled.main+xml","[Content_Types].xml")
    yield "embedded package",mutate(raw,extra={"word/data.bin":b"not executed"})
    yield "alternate part",mutate(raw,extra={"word/../data.bin":b"unused"})
    yield "unbound default",mutate(raw,remove=("word/_rels/document.xml.rels",))
    yield "invalid thumbnail",edit(b"\xff\xd8",b"PK","docProps/thumbnail.jpeg")
    yield "oversized expanded",mutate(raw,{"word/document.xml":lambda _:b"x"*(2*1024*1024+1)})
    yield "resource ratio",edit(b" First  ",b"x"*100000)
    yield "too many paragraphs",edit(b"<w:body>",b"<w:body>"+b"<w:p/>"*1001)
    yield "late property",edit(b"</w:r></w:p>",b"</w:r><w:pPr/></w:p>")
    yield "missing grid",edit(b"<w:tblGrid>",b"<w:tblPr>")
    yield "trailing ZIP data",raw+b"trailing"
    yield "over source cap",bytes(2097153)
    yield "raw invalid text",edit(b" First  ",b" First\xc2\x85  ")
    yield "forbidden XML sequence",edit(b" First  ",b"]]>")
    yield "numeric invalid reference",edit(b" First  ",b"&#x85;")
    # Benign duplicate archive member and flags; parsing must never proceed.
    out=io.BytesIO()
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore",UserWarning)
        with zipfile.ZipFile(io.BytesIO(raw)) as old,zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as new:
            for n in old.namelist():new.writestr(n,old.read(n))
            new.writestr("word/document.xml",old.read("word/document.xml"))
    yield "duplicate member",out.getvalue()
    b=bytearray(raw);b[6]|=1;yield "local encrypted flag mismatch",bytes(b)
    b=bytearray(raw);start=30+int.from_bytes(b[26:28],"little")+int.from_bytes(b[28:30],"little");b[start+5]^=1;yield "compressed data corruption",bytes(b)
    # Local header checksum mismatch; central stays valid (stream never invoked).
    b=bytearray(raw);b[14]^=1;yield "local CRC mismatch",bytes(b)
    yield "truncated",raw[:-15]
    yield "empty",b""
    yield "nonzip",b"not a DOCX"


class DocxAssets(unittest.TestCase):
    def test_pin_and_policy(self):
        raw=dd.WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(dd.WORKER_BYTES,dd.WORKER_SHA))
        self.assertIn(dd.PREFIX,(dd.ROOT/"web/js/docx-tools.js").read_text())
        self.assertIn("web/docx_device_worker.js -text",(dd.ROOT/".gitattributes").read_text().splitlines())
        license=dd.SAX_VENDOR.joinpath("LICENSE.md").read_bytes()
        for method,path in (("GET",dd.URL),("HEAD",dd.URL),("GET",dd.LICENSE)):
            h=Handler(path,method);self.assertTrue(dd.handle(h));self.assertEqual(h.status,200)
            body=h.wfile.getvalue()
            if path==dd.LICENSE:self.assertEqual(body,license)
            elif method=="GET":
                self.assertTrue(body.endswith(raw));self.assertIn(license,body);self.assertIn(dd.SAX_VENDOR.joinpath("index.min.js").read_bytes(),body)
            else:self.assertEqual(body,b"")
            for v in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(v,h.out["Content-Security-Policy"])
            self.assertEqual(h.out["Cache-Control"],"public, max-age=31536000, immutable")
    def test_asset_denials_tamper(self):
        for method,path,headers,status in [
            ("POST",dd.URL,{},405),("GET",dd.URL+"?x=1",{},404),("GET",dd.PREFIX+"extra",{},404),
            ("GET",dd.URL,{"Content-Length":"1"},400),("GET",dd.URL,{"Transfer-Encoding":"chunked"},400),
            ("GET",dd.URL,{"Content-Encoding":"gzip"},400),("GET",dd.URL,{"Origin":"https://untrusted.invalid"},403),
            ("GET",dd.URL,{"Sec-Fetch-Site":"cross-site"},403)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(dd.handle(h));self.assertEqual(h.status,status,(path,headers))
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"worker.js";raw=dd.WORKER.read_bytes();p.write_bytes(bytes([raw[0]^1])+raw[1:])
            with patch.object(dd,"WORKER",p):
                h=Handler(dd.URL);dd.handle(h);self.assertEqual(h.status,503)


class DocxWorker(unittest.TestCase):
    def test_genuine_docx_own_generator_bounds_and_unsupported(self):
        raw=fixture()
        _,_,generated=build_docx_from_text("Synthetic title","Heading English\n\nதமிழ் **bold**")
        cr=mutate(raw,{"word/document.xml":lambda b:b.replace(b" First  ",b" First&#13;  ",1)})
        cases=[("real Word",raw),("own generator",generated),("literal CR",cr),*variants(raw)]
        script=r'''
const fs=require("fs"),vm=require("vm"),crypto=require("crypto").webcrypto;
let out;const ctx={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,ReadableStream,WritableStream,TransformStream,DecompressionStream,self:{postMessage:v=>{out=JSON.parse(JSON.stringify(v))}}};
vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js",'utf8')+'\n;return exports.parser;})();\n'+fs.readFileSync("web/docx_device_worker.js",'utf8'),ctx);
(async()=>{const cases=JSON.parse(fs.readFileSync(0,'utf8'));const results=[];
 for(const [name,b64] of cases){out=null;ctx.buf=Uint8Array.from(Buffer.from(b64,'base64')).buffer;await vm.runInContext('self.onmessage({data:{buffer:buf}})',ctx);results.push([name,out]);}
 console.log(JSON.stringify(results));
})().catch(e=>{console.error(e);process.exitCode=1});
'''
        response=subprocess.run(["node","-e",script],cwd=dd.ROOT,input=json.dumps([(n,base64.b64encode(b).decode()) for n,b in cases]),text=True,capture_output=True,timeout=90)
        self.assertEqual(response.returncode,0,response.stderr)
        results=dict(json.loads(response.stdout))
        for name,data in cases[:3]:
            self.assertTrue(results[name]["ok"],(name,results[name]))
            self.assertEqual(results[name]["result"]["sha256"],hashlib.sha256(data).hexdigest())
        actual=results["real Word"]["result"]
        self.assertEqual(actual["blocks"],BLOCKS);self.assertEqual(actual["counts"],COUNTS)
        own=results["own generator"]["result"]["blocks"]
        self.assertIn("தமிழ் bold",[b["text"] for b in own if b["kind"]=="paragraph"])
        self.assertEqual(results["literal CR"]["result"]["blocks"][0]["text"],TEXT.replace(" First  "," First\r  "))
        for name,_ in cases[3:]:
            self.assertFalse(results[name]["ok"],(name,results[name]))
            self.assertNotIn("result",results[name])


class DocxSources(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def action(self,c,action,**kw):return c.post("/api/workspace",json={"action":action,**kw})
    def upload(self,c,name,raw):
        r=self.action(c,"upload",name=name,data=base64.b64encode(raw).decode());self.assertEqual(r.status_code,200,r.text)
        return {"id":r.json()["id"],"source":"generated","name":name}
    def read(self,c,ref,include=True,**kw):return self.action(c,"docx-device-source",**ref,includeBytes=include,**kw)
    def test_owner_name_immutable_trash(self):
        raw=fixture();self.signup(self.a,"WordOwner");self.signup(self.b,"WordOther")
        a=self.upload(self.a,"notes.docx",raw);foreign=self.upload(self.b,"notes.docx",raw)
        result=self.read(self.a,a);self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(base64.b64decode(result.json()["data"]),raw)
        meta=self.read(self.a,a,False);self.assertEqual(meta.status_code,200);self.assertEqual(meta.json(),{"name":"notes.docx","size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
        for c,ref,include,kw in ((self.b,a,True,{}),(self.a,foreign,True,{}),(self.a,{**a,"name":"renamed.docx"},True,{}),(self.a,{**a,"source":"uploaded"},True,{}),(self.a,a,"yes",{}),(self.a,a,True,{"extra":"value"})):
            r=self.read(c,ref,include,**kw);self.assertEqual(r.status_code,400,r.text);self.assertNotIn("data",r.json())
        self.assertEqual(len(self.action(self.a,"list").json()["files"]),1)
        self.assertEqual(self.action(self.a,"rename",id=a["id"],source=a["source"],name="changed.docx").status_code,200)
        self.assertEqual(self.read(self.a,a,False).status_code,400)
        changed={**a,"name":"changed.docx"};self.assertEqual(self.read(self.a,changed,False).status_code,200)
        self.assertEqual(self.action(self.a,"delete",**changed).status_code,200)
        self.assertEqual(self.read(self.a,changed).status_code,400)
    def test_pending_bound_locked_and_unknown(self):
        raw=fixture();self.signup(self.a,"WordOrigin")
        reply=self.a.post("/api/attachments",headers={"X-File-Name":"pending.docx","X-Chat-Upload":"1"},content=raw)
        self.assertEqual(reply.status_code,200,reply.text);attach=reply.json();ref={"id":attach["blobId"],"source":"uploaded","name":"pending.docx"}
        self.assertEqual(self.read(self.a,ref).status_code,400)
        sent=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Inspect synthetic notes","attachments":[attach]});self.assertEqual(sent.status_code,200,sent.text)
        cid=sent.json()["threadId"];self.assertEqual(self.read(self.a,ref,False).status_code,200)
        project=self.a.post("/api/conversations",json={"action":"project-create","name":"Independent"}).json()["projects"][0]["id"]
        self.assertEqual(self.action(self.a,"project-file-add",projectId=project,source="uploaded",id=ref["id"]).status_code,200)
        self.assertEqual(self.a.post("/api/conversations",json={"action":"lock","id":cid,"locked":True}).status_code,200)
        self.assertEqual(self.action(self.a,"project-file-download",projectId=project,source="uploaded",id=ref["id"]).status_code,200)
        self.assertEqual(self.read(self.a,ref,False).status_code,400)
        self.assertEqual(self.read(self.a,self.upload(self.a,"not-word.txt",b"text")).status_code,400)
