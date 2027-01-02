"""Genuine editable private XLSX copy; independent OpenPyXL and raw ZIP/XML oracle."""
import base64,hashlib,io,json,random,re,struct,subprocess,unittest,zipfile,zlib
from xml.sax.saxutils import escape
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,Alignment,PatternFill
from backend import table_device as td
from tests.test_xlsx_csv_device import oracle
from tests.test_mithi_assets import Handler
from tests.test_xlsx_device import rewrite as rewrite_parts
V="  தமிழ் & <literal> 😀  "
EN='Set cell B2 in worksheet "Data" of this XLSX to '+json.dumps(V,ensure_ascii=False)
TA='இந்த XLSX கோப்பில் "Data" பணித்தாளில் B2 கலத்தை '+json.dumps(V,ensure_ascii=False)+' என மாற்று'
CLEAR='Clear cell B3 in worksheet "Data" of this XLSX'
TA_CLEAR='இந்த XLSX கோப்பில் "Data" பணித்தாளில் B3 கலத்தை காலியாக்கு'
def op(cell="B2",sheet="Data",value=V):return dict(cell=cell,sheet=sheet,value=value)
def rewrite(raw,transform):
    out=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as zin,zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED) as zout:
        for name in zin.namelist():zout.writestr(name,transform(name,zin.read(name)))
    return out.getvalue()
def fixture(*,formula=False,hidden_formula=False,protected=False,merged=False,blank=True,hiddenrow=False,hidden_col=False):
    b=Workbook();s=b.active;s.title="Data";other=b.create_sheet("Other");hidden=b.create_sheet("Hidden");hidden.sheet_state="hidden"
    s.append(["ID","Name","Number"]);s.append(["001","",10]);s.append(["002","Keep me",20]);s.append(["003",None,30])
    for address in ("B2","B3"):
        s[address].font=Font(bold=True,italic=True,color="FF123456",name="Arial");s[address].alignment=Alignment(horizontal="center");s[address].fill=PatternFill("solid",fgColor="FFEEEEEE")
    other.append(["Label","Value"]);other.append(["Unchanged","தமிழ்"]);other.column_dimensions["B"].width=24
    hidden.append(["Unseen","Value"]);hidden.append(["Private synthetic","unchanged"])
    if formula:other["B2"]="=1+1"
    if hidden_formula:hidden["B2"]="=1+1"
    if protected:s.protection.sheet=True
    if merged:s.merge_cells("B2:B3")
    if hiddenrow:s.row_dimensions[2].hidden=True
    if hidden_col:s.column_dimensions["B"].hidden=True
    buf=io.BytesIO();b.save(buf);raw=buf.getvalue()
    if blank:
        def edit(name,part):
            if name!="xl/worksheets/sheet1.xml":return part
            return re.sub(rb'(<c r="B2"[^>]*t="inlineStr"[^>]*>)(?:</c>)',rb'\1<is><t></t></is></c>',part,count=1)
        raw=rewrite(raw,edit)
    return raw
def verify(raw,operation,result,output):
    before=load_workbook(io.BytesIO(raw),data_only=False);after=load_workbook(io.BytesIO(output),data_only=False)
    sheet,cell,value=operation["sheet"],operation["cell"],operation["value"];index=before.sheetnames.index(sheet)
    part=f"xl/worksheets/sheet{index+1}.xml"
    assert before.sheetnames==after.sheetnames
    old=before[sheet][cell].value or "";assert result["before"]==old and result["after"]==value
    assert (after[sheet][cell].value or "")==value and after[sheet][cell].data_type=="s"
    assert after[sheet][cell]._style==before[sheet][cell]._style
    for a,b in zip(before.worksheets,after.worksheets):
        assert a.sheet_state==b.sheet_state and a.max_row==b.max_row and a.max_column==b.max_column
        for r in a.iter_rows():
            for c in r:
                d=b[c.coordinate];assert c._style==d._style
                if a.title!=sheet or c.coordinate!=cell:assert c.value==d.value and c.data_type==d.data_type
    assert result["operation"]==operation and result["sheet"]["label"]==sheet and result["sheet"]["index"]==index and result["part"]==part
    assert result["sourceSize"]==len(raw) and result["sourceSha256"]==hashlib.sha256(raw).hexdigest()
    assert result["outputSize"]==len(output)<=2097152 and result["outputSha256"]==hashlib.sha256(output).hexdigest()
    assert result["originalGridSha256"]==hashlib.sha256(oracle(raw,sheet)[1]).hexdigest()
    assert result["editedGridSha256"]==hashlib.sha256(oracle(output,sheet)[1]).hexdigest()
    with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(io.BytesIO(output)) as made:
        assert made.namelist()==z.namelist() and made.testzip() is None and not made.comment
        off=central=0
        for n,info,m in zip(z.namelist(),made.infolist(),result["members"]):
            x,y=z.read(n),made.read(n)
            if n==part:
                # Independent known canonical fixture leaf splice.
                c=re.search(rb'<c r="'+cell.encode()+rb'"[^>]*>.*?</c>',x,re.S);assert c
                t=re.search(rb'<t(?:[\s>/])(?:[^>]*?/>|[^>]*?>[^<]*</t>)',c.group())
                # Plain opening <t> is included explicitly.
                if not t:t=re.search(rb'<t(?: [^>]*)?>[^<]*</t>|<t\s*/>',c.group())
                assert t,(c.group(),cell)
                start,end=c.start()+t.start(),c.start()+t.end()
                assert y==x[:start]+b'<t xml:space="preserve">'+escape(value).encode()+b'</t>'+x[end:]
            else:assert x==y
            crc=zlib.crc32(y)&0xffffffff
            assert info.header_offset==off and info.compress_type==zipfile.ZIP_STORED and info.CRC==crc and info.flag_bits==0 and info.date_time==(1980,1,1,0,0,0) and not info.extra and not info.comment
            assert m==dict(name=n,sourceSize=len(x),sourceSha256=hashlib.sha256(x).hexdigest(),size=len(y),sha256=hashlib.sha256(y).hexdigest(),crc32=f"{crc:08x}")
            off+=30+len(n)+len(y);central+=46+len(n)
        assert struct.unpack_from("<IHHHHIIH",output,len(output)-22)==(0x06054b50,0,0,len(made.namelist()),len(made.namelist()),central,off,0)
        assert off+central+22==len(output)
class XlsxCellTests(unittest.TestCase):
    def test_exact_immutable_asset(self):
        raw=td.XLSX_CELL_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.XLSX_CELL_PINS[td.XLSX_CELL_WORKER])
        self.assertIn(td.XLSX_CELL_URL,(td.ROOT/"web/js/xlsx-cell-edit-tools.js").read_text())
        self.assertIn("web/xlsx_cell_edit_worker.js -text",(td.ROOT/".gitattributes").read_text().splitlines())
        for path in (td.XLSX_CELL_URL,td.XLSX_CSV_URL,td.XLSX_URL,td.CONVERT_URL,td.JOIN_URL):
            h=Handler(path);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
            if path==td.XLSX_CELL_URL:
                body=h.wfile.getvalue();self.assertEqual((len(body),hashlib.sha256(body).hexdigest()),(td.XLSX_CELL_BUNDLE_BYTES,td.XLSX_CELL_BUNDLE_SHA));self.assertTrue(body.endswith(raw))
                for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
        for path,method,headers,code in ((td.XLSX_CELL_URL+"?source=x","GET",{},404),(td.XLSX_CELL_URL,"POST",{},405),(td.XLSX_CELL_URL,"HEAD",{},200),(td.XLSX_CELL_URL,"GET",{"Content-Length":"1"},400),(td.XLSX_CELL_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(td.handle(h));self.assertEqual(h.status,code)
    def test_worker_actual_copy_and_independent_values_styles_bytes(self):
        raw=fixture();cases=[]
        def add(source,operation,ok=True,extra=None):cases.append(dict(raw=base64.b64encode(source).decode(),op=operation,ok=ok,extra=extra or {}))
        add(raw,op());add(raw,op("B3",value=""));add(raw,op("B2","Other","Different"))
        rng=random.Random(20270102)
        for i in range(32):add(raw,op(rng.choice(["B2","B3"]),value=rng.choice(["001","தமிழ்","😀","Å","Å","a,b","a\"b","  literal  ","<x>&","-1.25"])+str(i)))
        for cel,sh,val in [("B2","Hidden","new"),("B2","Wrong","new"),("A1","Data","new"),("C2","Data","new"),("B4","Data","new"),("B3","Data","Keep me"),("B2","Data",""),("B2","Data","=1+1"),("B2","Data","text\nline"),("B2","Data","_x000D_"),("B2","Data","a"*1025),("B2002","Data","new"),("AO2","Data","new")]:add(raw,op(cel,sh,val),False)
        for kw in (dict(formula=True),dict(hidden_formula=True),dict(protected=True),dict(merged=True,blank=False),dict(blank=False),dict(hiddenrow=True),dict(hidden_col=True)):add(fixture(**kw),op(),False)
        # Valid formula-free shared string in B3; genuinely editable B2
        # and the exact sharedStrings part must be preserved unchanged.
        def shared_part(n,x):
            if n=="xl/worksheets/sheet1.xml":return x.replace(b'r="B3" s="1" t="inlineStr"><is><t>Keep me</t></is>',b'r="B3" s="1" t="s"><v>0</v>')
            if n=="[Content_Types].xml":return x.replace(b'</Types>',b'<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
            if n=="xl/_rels/workbook.xml.rels":return x.replace(b'</Relationships>',b'<Relationship Id="rIdFixtureStrings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
            return x
        shared=rewrite_parts(raw,shared_part,extra=[("xl/sharedStrings.xml",b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="1" uniqueCount="1"><si><t>Keep me</t></si></sst>')])
        self.assertEqual(load_workbook(io.BytesIO(shared))["Data"]["B3"].value,"Keep me")
        with zipfile.ZipFile(io.BytesIO(shared)) as z:self.assertIn(b'r="B3" s="1" t="s"',z.read("xl/worksheets/sheet1.xml"))
        add(shared,op());add(shared,op("B3",value="new"),False)
        add(raw+b"end",op(),False);add(b"not workbook",op(),False);add(raw,op(),False,{"extra":True})
        script=r'''
const fs=require("fs"),vm=require("vm"),assert=require("node:assert/strict"),crypto=require("node:crypto").webcrypto;
let out;const ctx={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,Uint32Array,ReadableStream,WritableStream,TransformStream,DecompressionStream,crypto,postMessage:v=>out=v};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js","utf8")+'\n;return exports.parser;})();\n'+fs.readFileSync("web/xlsx_device_worker.js","utf8")+"\n;\n"+fs.readFileSync("web/vendor/papaparse-5.7.2/papaparse.min.js","utf8")+"\n;\n"+fs.readFileSync("web/xlsx_cell_edit_worker.js","utf8"),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,crypto,document:{querySelector:()=>({})},window:{}};vm.createContext(ui);
vm.runInContext(fs.readFileSync("web/js/xlsx-cell-edit-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={parse,metadataOK,proofMatches};})();"),ui);const t=ui.__test;
for(const q of [__EN__,__TA__,__CLEAR__,__TA_CLEAR__])assert(t.parse(q)&&!t.parse(q).invalid,q);
for(const q of ["Set cell A1 in worksheet \"Data\" of this XLSX to \"x\"","Clear cell B2 of this XLSX","Set cell B2 in worksheet \"Data\" of this XLSX to \"x\" then save"])assert.equal(t.parse(q).invalid,true,q);
for(const q of ["How do I edit a cell in Excel?","Convert this XLSX to CSV","Set cell in table 1 row 1 column 1 of this DOCX to \"a\""])assert.equal(t.parse(q),null,q);
const ab=b=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);
async function call(raw,action,c){const buffer=ab(raw);out=null;await ctx.onmessage({data:{id:1,action,buffer,operation:c.op,...c.extra}});assert(new Uint8Array(buffer).every(x=>x===0));return out;}
(async()=>{const cases=JSON.parse(fs.readFileSync(0,"utf8")),results=[];
 for(const [i,c] of cases.entries()){
  const raw=Buffer.from(c.raw,"base64"),sha=Buffer.from(await crypto.subtle.digest("SHA-256",raw)).toString("hex"),s={size:raw.length};
  const p=await call(raw,"proof",c),v=await call(raw,"edit",c);assert.equal(p.ok,c.ok,JSON.stringify({i,action:"proof",message:p.message}));assert.equal(v.ok,c.ok,JSON.stringify({i,action:"edit",message:v.message}));assert.equal(p.output,undefined);
  if(!v.ok){results.push(null);continue;}
  assert(t.proofMatches(v,p,s,sha,c.op),i);
  if(i===0){
   assert(!t.proofMatches({...v,before:"Wrong"},p,s,sha,c.op));assert(!t.proofMatches({...v,outputSha256:"a".repeat(64)},p,s,sha,c.op));
   const changed=v.members.map((m,i)=>i===0?{...m,sourceSha256:"0".repeat(64),sha256:"0".repeat(64)}:m);
   assert(!t.proofMatches({...v,members:changed},p,s,sha,c.op));
  }
  results.push({...v,output:Buffer.from(v.output).toString("base64")});
 }console.log(JSON.stringify(results));})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN)).replace("__TA__",json.dumps(TA)).replace("__CLEAR__",json.dumps(CLEAR)).replace("__TA_CLEAR__",json.dumps(TA_CLEAR))
        p=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,capture_output=True,cwd=td.ROOT,timeout=160)
        self.assertEqual(p.returncode,0,p.stderr[:4000]);out=json.loads(p.stdout);yes=no=0
        self.assertEqual(len(out),len(cases))
        for c,v in zip(cases,out):
            if not c["ok"]:self.assertIsNone(v);no+=1;continue
            verify(base64.b64decode(c["raw"]),c["op"],v,base64.b64decode(v["output"]));yes+=1
        print(f"Independent editable XLSX oracle: {yes} actual copies, {no} refusals")
        self.assertGreaterEqual(yes,35);self.assertGreaterEqual(no,24)
if __name__=="__main__":unittest.main()
