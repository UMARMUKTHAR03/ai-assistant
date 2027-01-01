"""Actual synthetic workbooks, no Office/formula execution, and pinned assets."""
import base64
import hashlib
import io
import json
import re
import struct
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from openpyxl import Workbook
from backend import table_device as td
from tests.test_mithi_assets import Handler
from tests import test_accounts

NS="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
S="{"+NS+"}"
CREL="{http://schemas.openxmlformats.org/package/2006/relationships}"
CT="{http://schemas.openxmlformats.org/package/2006/content-types}"
O="http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
SHEET="xl/worksheets/sheet1.xml"

def workbook(*,formula=False,danger=False,hidden=True,prefix="\u200b=1+1",row_format=None,col_format=None,locked=False):
    book=Workbook()
    s=book.active;s.title="Sales"
    s.append(["பிரிவு","தொகை"])
    s.append(["தமிழ், A" if not danger else prefix,1.25])
    s.append(["தமிழ், A",-.25])
    s.append(["B","=1+1" if formula else 2.5])
    s.append(["B",None])
    other=book.create_sheet("Other");other.append(["Label","Value"]);other.append(["OTHER ONLY",777])
    if hidden:
        sh=book.create_sheet("Hidden");sh.sheet_state="hidden";sh.append(["Secret","Value"]);sh.append(["HIDDEN ONLY",999])
    if row_format:s.row_dimensions[2].number_format=row_format
    if col_format:s.column_dimensions["B"].number_format=col_format
    if locked:book.security.lockStructure=True
    b=io.BytesIO();book.save(b);return b.getvalue()

def rewrite(raw,change=None,extra=(),stored=False,descriptor=False):
    class Stream(io.BytesIO):
        def seek(self,*args):raise OSError("nonseekable")
    dest=Stream() if descriptor else io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as src,zipfile.ZipFile(dest,"w",compression=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED) as out:
        for item in src.infolist():
            body=src.read(item);out.writestr(item.filename,change(item.filename,body) if change else body)
        for name,body in extra:out.writestr(name,body)
    return dest.getvalue()

def shared_cached():
    raw=workbook(formula=True,hidden=False)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        doc=ET.fromstring(z.read(SHEET))
    strings=[]
    for c in doc.iter(S+"c"):
        if c.get("t")=="inlineStr":
            node=c.find(S+"is");v=node.find(S+"t").text or "";c.remove(node)
            idx=len(strings);strings.append(v);c.set("t","s");ET.SubElement(c,S+"v").text=str(idx)
        if c.find(S+"f") is not None:
            # Deliberately stale, not formula's computed 2.0; must retain 2.5.
            c.find(S+"v").text="2.5"
    sst=ET.Element(S+"sst",{"count":str(len(strings)),"uniqueCount":str(len(strings))})
    for v in strings:ET.SubElement(ET.SubElement(sst,S+"si"),S+"t").text=v
    def transform(name,body):
        if name==SHEET:return ET.tostring(doc,encoding="utf-8")
        if name=="xl/_rels/workbook.xml.rels":
            r=ET.fromstring(body);ET.SubElement(r,CREL+"Relationship",{"Id":"rIdFixtureStrings","Type":O+"sharedStrings","Target":"sharedStrings.xml"});return ET.tostring(r,encoding="utf-8")
        if name=="[Content_Types].xml":
            r=ET.fromstring(body);ET.SubElement(r,CT+"Override",{"PartName":"/xl/sharedStrings.xml","ContentType":"application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"});return ET.tostring(r,encoding="utf-8")
        return body
    return rewrite(raw,transform,extra=[("xl/sharedStrings.xml",ET.tostring(sst,encoding="utf-8"))])

def modify(raw,name,fn):
    def change(n,b):
        if n!=name:return b
        result=fn(b)
        if result==b:raise AssertionError("Hostile fixture did not actually change "+n)
        return result
    return rewrite(raw,change)

def hostile_cases():
    raw=workbook(hidden=False)
    def cell_style(b):
        return b.replace(b'<c r="B2" t="n">',b'<c r="B2" s="0" t="d">',1)
    def duplicate_attr(b):
        return b.replace(b'<worksheet xmlns=',b'<worksheet xmlns:a="urn:test" xmlns:b="urn:test" a:q="1" b:q="2" xmlns=',1)
    def oversize(b):
        return b.replace(b'</worksheet>', b'<pageMargins x="'+b'A'*(2*1024*1024)+b'"/></worksheet>')
    def bad_relationship(b):
        return b.replace(b'Target="/xl/worksheets/sheet1.xml"',b'Target="https://outside.invalid/x" TargetMode="External"',1)
    # Deliberately corrupt CRC for the first compressed member only.
    damaged=bytearray(raw);damaged[14]^=1
    # Forge declared expanded size in both local and directory header for a real
    # compressed member; actual decoder output must still stop at declared cap.
    crafted=bytearray(raw);cd=struct.unpack_from("<I",crafted,len(crafted)-22+16)[0]
    struct.pack_into("<I",crafted,22,1);struct.pack_into("<I",crafted,cd+24,1)
    return {
        "truncated":raw[:-1],
        "crc":bytes(damaged),
        "actual_expansion":bytes(crafted),
        "duplicate":rewrite(raw,extra=[("XL/WORKBOOK.XML",b"<x/>")]),
        "traversal":rewrite(raw,extra=[("../x.xml",b"<x/>")]),
        "macro":rewrite(raw,extra=[("xl/vbaProject.bin",b"fixture")]),
        "embed":rewrite(raw,extra=[("xl/embeddings/other.xlsx",b"PK\x03\x04")]),
        "external":modify(raw,"xl/_rels/workbook.xml.rels",bad_relationship),
        "bare_relationship":modify(raw,"xl/_rels/workbook.xml.rels",lambda b:b.replace((O+"worksheet").encode(),b"worksheet",1)),
        "bare_root_relationship":modify(raw,"_rels/.rels",lambda b:b.replace((O+"officeDocument").encode(),b"officeDocument",1)),
        "empty_state":modify(raw,"xl/workbook.xml",lambda b:b.replace(b'state="visible"',b'state=""',1)),
        "empty_type":modify(raw,SHEET,lambda b:b.replace(b'<c r="B2" t="n">',b'<c r="B2" t="">',1)),
        "empty_style":modify(raw,SHEET,lambda b:b.replace(b'<c r="B2" t="n">',b'<c r="B2" s="" t="n">',1)),
        "empty_style_base":modify(raw,"xl/styles.xml",lambda b:b.replace(b'xfId="0"',b'xfId=""',1)),
        "doctype":modify(raw,SHEET,lambda b:b'<!DOCTYPE worksheet [<!ENTITY x "fixture">]>'+b),
        "expanded_attribute":modify(raw,SHEET,duplicate_attr),
        "pi":modify(raw,SHEET,lambda b:b'<?xml-stylesheet href="https://outside.invalid/style"?>'+b),
        "entity":modify(raw,SHEET,lambda b:b.replace(b"<is><t>",b"<is><t>&AMP;",1)),
        "xml_base":modify(raw,SHEET,lambda b:b.replace(b'<worksheet xmlns=',b'<worksheet xml:base="https://outside.invalid/x/" xmlns=',1)),
        "oversize":modify(raw,SHEET,oversize),
        "hidden_row":modify(raw,SHEET,lambda b:b.replace(b'<row r="2">',b'<row r="2" hidden="1">',1)),
        "merged":modify(raw,SHEET,lambda b:b.replace(b'</sheetData>',b'</sheetData><mergeCells count="1"><mergeCell ref="A2:B2"/></mergeCells>',1)),
        "date_type":modify(raw,SHEET,cell_style),
        "duplicate_cell":modify(raw,SHEET,lambda b:b.replace(b'r="B2"',b'r="A2"',1)),
        "sparse_row":modify(raw,SHEET,lambda b:b.replace(b'<row r="2">',b'<row r="9999">',1)),
        "rich":modify(raw,SHEET,lambda b:b.replace(b'<is><t>',b'<is><r><t>',1).replace(b'</t></is>',b'</t></r></is>',1)),
        "uncached":workbook(formula=True,hidden=False),
        "row_date":workbook(row_format="mm-dd-yy"),
        "col_percent":workbook(col_format="0%"),
        "col_dual_style":modify(workbook(col_format="0%"),SHEET,lambda b:b.replace(b'<col ',b'<col s="0" ',1)),
        "row_wrong_style":modify(raw,SHEET,lambda b:b.replace(b'<row r="2">',b'<row r="2" style="0">',1)),
        "cell_wrong_style":modify(raw,SHEET,lambda b:b.replace(b'<c r="B2" t="n">',b'<c r="B2" style="0" t="n">',1)),
        "protected":workbook(locked=True),
        "row_unknown_style":modify(raw,SHEET,lambda b:b.replace(b'<row r="2">',b'<row r="2" s="999" customFormat="1">',1)),
        "col_unknown_style":modify(raw,SHEET,lambda b:b.replace(b'<sheetData>',b'<cols><col min="1" max="1" style="999"/></cols><sheetData>',1)),
        "active_prefixed_formula":modify(shared_cached(),SHEET,lambda b:b.replace(b">1+1</",b">_xlfn.STOCKHISTORY(1)</",1)),
        "unknown_formula":modify(shared_cached(),SHEET,lambda b:b.replace(b">1+1</",b">MYFUNC(1)</",1)),
        "duplicate_names":rewrite(raw,extra=[("xl/workbook.xml",b"<x/>")]),
    }

class XlsxAssetTests(unittest.TestCase):
    def test_exact_bundle_license_and_no_network_policy(self):
        for path,(size,digest) in td.XLSX_PINS.items():
            raw=path.read_bytes();self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(size,digest))
            self.assertIn(path.relative_to(td.ROOT).as_posix()+" -text",(td.ROOT/".gitattributes").read_text().splitlines())
        h=Handler(td.XLSX_URL);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
        b=h.wfile.getvalue()
        self.assertIn((td.SAX_VENDOR/"LICENSE.md").read_bytes(),b)
        self.assertIn((td.SAX_VENDOR/"index.min.js").read_bytes(),b)
        self.assertIn(td.XLSX_WORKER.read_bytes(),b)
        self.assertIn(td.WORKER.read_bytes(),b)
        for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
        self.assertEqual(h.out["Cache-Control"],"public, max-age=31536000, immutable")
        h=Handler(td.SAX_LICENSE);td.handle(h);self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),(td.SAX_VENDOR/"LICENSE.md").read_bytes())
        for method,path,headers,status in [("POST",td.XLSX_URL,{},405),("GET",td.XLSX_URL+"?x=1",{},404),("GET",td.XLSX_URL,{"Origin":"https://outside.invalid"},403),("GET",td.XLSX_URL,{"Content-Length":"2"},400)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            td.handle(h);self.assertEqual(h.status,status)
        for target in td.XLSX_PINS:
            with tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);vend=root/"vendor";vend.mkdir();w=root/"worker.js"
                mapped={td.XLSX_WORKER:w,td.SAX_VENDOR/"index.min.js":vend/"index.min.js",td.SAX_VENDOR/"LICENSE.md":vend/"LICENSE.md"}
                for origin,dest in mapped.items():
                    raw=origin.read_bytes();dest.write_bytes(bytes([raw[0]^1])+raw[1:] if origin==target else raw)
                with patch.multiple(td,XLSX_WORKER=w,SAX_VENDOR=vend,XLSX_PINS={mapped[k]:v for k,v in td.XLSX_PINS.items()}):
                    h=Handler(td.XLSX_URL);td.handle(h);self.assertEqual(h.status,503)

    def test_exact_worker_benign_and_hostile_matrix(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);h=Handler(td.XLSX_URL);td.handle(h);self.assertEqual(h.status,200);(d/"bundle.js").write_bytes(h.wfile.getvalue())
            bodies={"normal":workbook(),"basic_styles":workbook(row_format="0.00",col_format="0"),"shared":shared_cached(),"stored":rewrite(workbook(),stored=True),"descriptor":rewrite(workbook(),descriptor=True),"danger":workbook(danger=True),"supplementary":workbook(danger=True,prefix="\U000E0001=7"),"compatibility":workbook(danger=True,prefix="＝7"),"sum_formula":modify(shared_cached(),SHEET,lambda b:b.replace(b">1+1</",b">SUM(A2:A3)</",1)),**hostile_cases()}
            (d/"fixture.json").write_text(json.dumps({k:base64.b64encode(v).decode("ascii") for k,v in bodies.items()}))
            script=r"""
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict');
const root=process.argv[1],fixture=JSON.parse(fs.readFileSync(root+'/fixture.json','utf8')),messages=[];
const c={ArrayBuffer,Uint8Array,Uint32Array,DataView,TextDecoder,TextEncoder,ReadableStream,WritableStream,DecompressionStream,postMessage:v=>messages.push(JSON.parse(JSON.stringify(v)))};c.self=c;
vm.createContext(c);vm.runInContext(fs.readFileSync(root+'/bundle.js','utf8'),c);
let id=0;
async function send(v){c.onmessage({data:{id:++id,...v}});for(let n=0;n<1000;n++){if(messages.length){const r=messages.shift();assert.equal(r.id,id);return r;}await new Promise(r=>setTimeout(r,5));}throw Error('worker timeout');}
const open=k=>{const v=Buffer.from(fixture[k],'base64');return send({action:'open-workbook',buffer:v.buffer.slice(v.byteOffset,v.byteOffset+v.length)});};
const select=(sheet=0,cached=false)=>send({action:'load-sheet',sheet,cached});
const analyze=()=>send({action:'analyze',numeric:1,category:0});
(async()=>{
for(const k of ['normal','stored','descriptor','basic_styles']){
 let r=await open(k);assert.equal(r.ok,true,JSON.stringify(r));assert.deepEqual(r.data,{sheets:[{index:0,label:'Sales'},{index:1,label:'Other'}],hidden:1});
 r=await select(2);assert.equal(r.ok,false);assert.equal((await analyze()).ok,false);
 r=await select();assert.equal(r.ok,true,JSON.stringify(r));assert.deepEqual(r.data.sheet,{index:0,label:'Sales',range:'A1:B5',cached:0});assert.match(r.data.csv,/தமிழ், A/);assert(!r.data.csv.includes('OTHER ONLY'));assert(!r.data.csv.includes('HIDDEN ONLY'));
 r=await analyze();assert.deepEqual([r.data.sum,r.data.mean,r.data.median,r.data.valid,r.data.missing],['3.5','1.166667','1.25',3,1]);
 r=await select(1);assert.equal(r.ok,true);assert.equal((await analyze()).data.sum,'777');
}
let r=await open('shared');assert.equal(r.ok,true,JSON.stringify(r));r=await select();assert.equal(r.ok,false);assert.match(r.message,/Opt in/);assert.equal((await analyze()).ok,false);
r=await select(0,true);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.data.sheet.cached,1);assert.match(r.data.csv,/"B","2.5"/);assert.equal((await analyze()).data.sum,'3.5');
for(const k of ['danger','supplementary','compatibility']){r=await open(k);assert.equal(r.ok,true,JSON.stringify(r));r=await select();assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.data.csv,null,k);assert.equal((await analyze()).data.sum,'3.5');}
r=await open('sum_formula');assert.equal(r.ok,true,JSON.stringify(r));r=await select(0,true);assert.equal(r.ok,true,JSON.stringify(r));assert.equal(r.data.sheet.cached,1);assert.equal((await analyze()).data.sum,'3.5');
for(const k of Object.keys(fixture).filter(k=>!['normal','stored','descriptor','basic_styles','shared','danger','supplementary','compatibility','sum_formula'].includes(k))){
 r=await open(k);if(r.ok)r=await select(0,true);
 assert.equal(r.ok,false,k+': '+JSON.stringify(r));assert.equal((await analyze()).ok,false,k);console.log('REFUSED',k,r.message);
}
console.log('Exact workbook worker matrix PASS');
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
            result=subprocess.run(["node","-e",script,str(d)],cwd=td.ROOT,capture_output=True,text=True,timeout=40)
            self.assertEqual(result.returncode,0,result.stdout+result.stderr)

class XlsxOwnerTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def action(self,c,action,**kw):return c.post("/api/workspace",json={"action":action,**kw})
    def test_owned_saved_xlsx_read_preserves_original(self):
        self.signup(self.a,"WorkbookOwner");self.signup(self.b,"WorkbookOther");raw=workbook()
        result=self.action(self.a,"upload",name="sales.xlsx",data=base64.b64encode(raw).decode());self.assertEqual(result.status_code,200,result.text)
        key={"id":result.json()["id"],"source":"generated"}
        result=self.action(self.a,"table-device-source",includeBytes=True,**key);self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(base64.b64decode(result.json()["data"]),raw)
        self.assertEqual(self.action(self.a,"table-device-source",includeBytes=False,**key).json(),{"name":"sales.xlsx","size":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
        self.assertEqual(self.action(self.b,"table-device-source",includeBytes=True,**key).status_code,400)
        self.assertEqual(len(self.action(self.a,"list").json()["files"]),1)
        self.assertEqual(self.action(self.a,"delete",**key).status_code,200)
        self.assertEqual(self.action(self.a,"table-device-source",includeBytes=True,**key).status_code,400)


    def test_pending_and_locked_chat_origin(self):
        self.signup(self.a,"WorkbookLocked")
        raw=workbook(hidden=False)
        sent=self.a.post("/api/attachments",headers={"X-File-Name":"bound.xlsx","X-Chat-Upload":"1"},content=raw)
        self.assertEqual(sent.status_code,200,sent.text);attach=sent.json();key={"id":attach["blobId"],"source":"uploaded"}
        self.assertEqual(self.action(self.a,"table-device-source",includeBytes=True,**key).status_code,400)
        sent=self.a.post("/api/chat",json={"threadId":"__draft__","message":"Inspect synthetic workbook fixture","attachments":[attach]})
        self.assertEqual(sent.status_code,200,sent.text);cid=sent.json()["threadId"]
        self.assertEqual(self.action(self.a,"table-device-source",includeBytes=False,**key).status_code,200)
        self.assertEqual(self.a.post("/api/conversations",json={"action":"lock","id":cid,"locked":True}).status_code,200)
        self.assertEqual(self.action(self.a,"table-device-source",includeBytes=True,**key).status_code,400)
