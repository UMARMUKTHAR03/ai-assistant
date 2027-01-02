"""Actual pinned simple Word table cell fill/clear; independent editable Word and ZIP/XML oracle."""
import base64,hashlib,io,json,random,re,struct,subprocess,unittest,zipfile,zlib
from docx import Document
from docx.shared import RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from xml.sax.saxutils import escape
from backend import docx_device as dd
from tests.test_docx_device import mutate,fixture as formatted_fixture,variants
from tests.test_docx_literal_edit_device import rows,xml_of,MIME
from tests.test_mithi_assets import Handler

V="  தமிழ் & <literal> 😀  "
EN='Set cell in table 1 row 1 column 1 of this DOCX to '+json.dumps(V,ensure_ascii=False)
CELL='Clear cell in table 1 row 1 column 3 of this DOCX'
TA='இந்த DOCX கோப்பில் அட்டவணை 1 வரிசை 1 நெடுவரிசை 2 இல் உள்ள கலத்தை '+json.dumps(V,ensure_ascii=False)+' என மாற்று'
TA_CELL='இந்த DOCX கோப்பில் அட்டவணை 1 வரிசை 1 நெடுவரிசை 3 இல் உள்ள கலத்தை காலியாக்கு'
def op(column,value,table=1,row=1):return dict(kind="cell-value",table=table,row=row,column=column,value=value)
def fixture():
    d=Document();d.add_heading("Synthetic editable form",2);d.add_paragraph("Keep this original")
    t=d.add_table(rows=2,cols=3);t.style="Table Grid"
    a,b,c=t.rows[0].cells
    p=b.paragraphs[0];p.alignment=WD_ALIGN_PARAGRAPH.RIGHT;r=p.add_run();r.bold=True;r.italic=True;r.font.color.rgb=RGBColor(17,34,51)
    p=c.paragraphs[0];p.alignment=WD_ALIGN_PARAGRAPH.CENTER;r=p.add_run("Original & value");r.bold=False;r.font.color.rgb=RGBColor(68,85,102)
    d2,e,f=t.rows[1].cells
    d2.paragraphs[0].alignment=WD_ALIGN_PARAGRAPH.CENTER
    r=e.paragraphs[0].add_run()
    r=f.paragraphs[0].add_run("  keep spaces and accents Å  ");r.font.name="Arial";r.italic=True
    q=d.add_table(rows=1,cols=1);q.style="Table Grid";q.cell(0,0).text="Second table"
    z=io.BytesIO();d.save(z);return z.getvalue()
def target(source,operation):
    return f't{operation["table"]}.r{operation["row"]}.c{operation["column"]}.p1'
def exact_expected(source,operation):
    original=xml_of(source)
    tables=list(re.finditer(rb"<w:tbl(?=[\s>])[^>]*>.*?</w:tbl>",original,re.S))
    t=tables[operation["table"]-1]
    row=list(re.finditer(rb"<w:tr(?=[\s>])[^>]*>.*?</w:tr>",t.group(),re.S))[operation["row"]-1]
    cell=list(re.finditer(rb"<w:tc(?=[\s>])[^>]*>.*?</w:tc>",row.group(),re.S))[operation["column"]-1]
    raw=cell.group();start=t.start()+row.start()+cell.start()
    value=b'<w:t xml:space="preserve">'+escape(operation["value"]).encode()+b'</w:t>'
    # Independent known-fixture replacement of only the unique old text
    # leaf or precise empty paragraph/run boundary.
    leaf=re.search(rb"<w:t(?=[\s/>])(?:[^>]*?/>|[^>]*?>[^<]*</w:t>)",raw)
    if leaf:
        a,b=leaf.span();new=value
    elif b"<w:r/>" in raw:
        a=raw.index(b"<w:r/>");b=a+6;new=b"<w:r>"+value+b"</w:r>"
    elif b"</w:r>" in raw:
        a=raw.index(b"</w:r>");b=a;new=value
    elif b"<w:p/>" in raw:
        a=raw.index(b"<w:p/>");b=a+6;new=b"<w:p><w:r>"+value+b"</w:r></w:p>"
    else:
        a=raw.index(b"</w:p>");b=a;new=b"<w:r>"+value+b"</w:r>"
    return original[:start+a]+new+original[start+b:]
def oracle_case(source,operation):
    address=target(source,operation)
    before=dict((a,p.text) for a,p in rows(Document(io.BytesIO(source))))[address]
    return dict(address=address,before=before,after=operation["value"],xml=base64.b64encode(exact_expected(source,operation)).decode())

def assert_output(source,c,result,output):
    before=Document(io.BytesIO(source));after=Document(io.BytesIO(output))
    before_rows=[(a,p.text) for a,p in rows(before)];after_rows=[(a,p.text) for a,p in rows(after)]
    assert [a for a,_ in before_rows]==[a for a,_ in after_rows]
    assert result["before"] and [(r["address"],r["text"]) for r in result["before"]]==before_rows
    assert [(r["address"],r["text"]) for r in result["after"]]==after_rows
    assert [(a,x,y) for (a,x),(_,y) in zip(before_rows,after_rows) if x!=y]==[(c["address"],c["before"],c["after"])]
    # All pre-existing run props remain exactly unchanged; a formerly
    # runless cell may gain one plain run. Existing cell/table/paragraph
    # styling is independent of editable text values.
    assert [(t.style.name,len(t.rows),len(t.columns)) for t in before.tables]==[(t.style.name,len(t.rows),len(t.columns)) for t in after.tables]
    for (a,p),(b,q) in zip(rows(before),rows(after)):
        assert a==b and p.style.name==q.style.name and p.alignment==q.alignment
        assert [r._r.rPr.xml if r._r.rPr is not None else None for r in p.runs]==[r._r.rPr.xml if r._r.rPr is not None else None for r in q.runs[:len(p.runs)]]
        assert len(p.runs)==len(q.runs) or a==c["address"] and not p.runs and len(q.runs)==1 and q.runs[0]._r.rPr is None
    expected=base64.b64decode(c["xml"])
    assert xml_of(output)==expected
    assert result["sourceSha256"]==hashlib.sha256(source).hexdigest() and result["sourceSize"]==len(source)
    assert result["outputSha256"]==hashlib.sha256(output).hexdigest() and result["outputSize"]==len(output)<=2097152
    proof=result["sourceProof"];assert proof["before"]==result["before"] and proof["editedDocumentSha256"]==hashlib.sha256(expected).hexdigest() and proof["editedDocumentSize"]==len(expected)
    # Independent Python fixture-only paragraph span oracle: all source
    # fixtures use canonical w:p tags, and no nested paragraph tags.
    for metadata,xml in ((result["before"],xml_of(source)),(result["after"],expected)):
        # Strict known fixture with Word XML attributes; use balanced
        # actual paragraph opening/end pattern, avoiding pPr/pStyle.
        spans=re.findall(rb"<w:p(?=[\s/>])(?:[^>]*?/>|[^>]*?>.*?</w:p>)",xml,re.S)
        assert len(spans)==len(metadata),(len(spans),len(metadata))
        assert [hashlib.sha256(x).hexdigest() for x in spans]==[r["xmlSha256"] for r in metadata]
    with zipfile.ZipFile(io.BytesIO(source)) as z,zipfile.ZipFile(io.BytesIO(output)) as generated:
        assert generated.namelist()==z.namelist() and generated.testzip() is None and not generated.comment
        assert proof["members"]==[dict(name=n,size=len(z.read(n)),sha256=hashlib.sha256(z.read(n)).hexdigest()) for n in z.namelist()]
        off=0;central=0
        for name,info,m in zip(generated.namelist(),generated.infolist(),result["members"]):
            old,new=z.read(name),generated.read(name)
            if name!="word/document.xml":assert old==new
            crc=zlib.crc32(new)&0xffffffff
            assert info.compress_type==zipfile.ZIP_STORED and info.file_size==info.compress_size==len(new) and info.CRC==crc
            assert info.header_offset==off and info.flag_bits==0 and info.date_time==(1980,1,1,0,0,0) and not info.extra and not info.comment
            assert m==dict(name=name,size=len(new),sha256=hashlib.sha256(new).hexdigest(),crc32=f"{crc:08x}",sourceSize=len(old),sourceSha256=hashlib.sha256(old).hexdigest(),offset=off,dataOffset=off+30+len(name.encode()))
            off+=30+len(name.encode())+len(new);central+=46+len(name.encode())
        assert result["centralOffset"]==off and result["centralSize"]==central and len(output)==off+central+22
        assert struct.unpack_from("<IHHHHIIH",output,len(output)-22)==(0x06054b50,0,0,len(generated.namelist()),len(generated.namelist()),central,off,0)

class DocxCellValueTests(unittest.TestCase):
    def test_immutable_asset_and_old_pins(self):
        raw=dd.CELL_VALUE_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),dd.CELL_VALUE_PINS[dd.CELL_VALUE_WORKER])
        self.assertIn(dd.CELL_VALUE_URL,(dd.ROOT/"web/js/docx-paragraph-edit-tools.js").read_text())
        self.assertIn("web/docx_cell_value_worker.js -text",(dd.ROOT/".gitattributes").read_text().splitlines())
        for route in (dd.CELL_VALUE_URL,dd.DIRECT_FORMAT_URL,dd.LITERAL_EDIT_URL,dd.EDIT_URL,dd.URL,dd.TEXT_URL,dd.SEARCH_URL,dd.LICENSE):
            h=Handler(route,"GET");self.assertTrue(dd.handle(h));self.assertEqual(h.status,200)
            if route==dd.CELL_VALUE_URL:
                bundle=h.wfile.getvalue()
                self.assertEqual((len(bundle),hashlib.sha256(bundle).hexdigest()),(dd.CELL_VALUE_BUNDLE_BYTES,dd.CELL_VALUE_BUNDLE_SHA))
                self.assertIn((dd.SAX_VENDOR/"LICENSE.md").read_bytes(),bundle);self.assertTrue(bundle.endswith(raw))
                for v in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(v,h.out["Content-Security-Policy"])
            if route==dd.EDIT_URL:self.assertEqual(hashlib.sha256(h.wfile.getvalue()).hexdigest(),dd.EDIT_BUNDLE_SHA)
        for path,method,headers,status in ((dd.CELL_VALUE_URL,"HEAD",{},200),(dd.CELL_VALUE_URL,"POST",{},405),(dd.CELL_VALUE_URL+"?source=x","GET",{},404),(dd.CELL_VALUE_URL,"GET",{"Content-Length":"1"},400),(dd.CELL_VALUE_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(dd.handle(h));self.assertEqual(h.status,status)
    def test_actual_worker_cell_value_oracle(self):
        src=fixture();cases=[]
        def yes(source,operation):
            c=oracle_case(source,operation);cases.append(dict(source=base64.b64encode(source).decode(),op=operation,action="edit",ok=True,**c))
        def no(source,operation,action="edit"):
            cases.append(dict(source=base64.b64encode(source).decode(),op=operation,action=action,ok=False))
        for col in (1,2,3):
            for v in (V,"Filled","0123","a & b < c > d","Å Å","  spaced  ","مرحبا","😀"):yes(src,op(col,v))
        for col in (1,2,3):yes(src,op(col,"This works",row=2))
        yes(src,op(3,""));yes(src,op(3,"",row=2));yes(src,op(1,"New second",table=2))
        yes(src,op(1,"é"*1024));yes(src,op(2,"😀"*512))
        # Self-closing or explicitly empty leaf, including existing run formatting.
        raw=xml_of(src)
        for value in (b"<w:t/>",b'<w:t xml:space="preserve"></w:t>',b'<w:t xml:space="default"/>'):
            source=mutate(src,{"word/document.xml":lambda raw:raw.replace(b"<w:r/>",b"<w:r>"+value+b"</w:r>",1)})
            yes(source,op(2,V,row=2))
        for operation in (op(1,""),op(2,""),op(3,"Original & value"),op(4,"x"),op(1,"x",row=3),op(1,"x",table=2,row=2),op(0,"x"),op(1,"x"*1025),op(1,"bad\tcell"),op(1,"bad\ncell"),op(1,"bad\x00"),op(1,"bad\x85"),op(1,"\ud800"),op(1,"\uffff"),{**op(1,"x"),"extra":True}):no(src,operation)
        for change in (
            b"<w:p><w:r><w:t>A</w:t></w:r><w:r><w:t>B</w:t></w:r></w:p>",
            b"<w:p/><w:p><w:r><w:t>A</w:t></w:r></w:p>",
            b"<w:p><w:r><w:t>A</w:t><w:t>B</w:t></w:r></w:p>",
            b"<w:p><w:r><w:t>A</w:t><w:tab/></w:r></w:p>",
            b"<w:p><w:r><w:t>A</w:t><w:br/></w:r></w:p>",
            b'<w:p><w:r><w:t w:rsidR="12345678">A</w:t></w:r></w:p>',
            b"<w:p><w:r><w:t>"+b"a"*1025+b"</w:t></w:r></w:p>",
        ):
            source=mutate(src,{"word/document.xml":lambda raw:raw.replace(b"<w:p/>",change,1)});no(source,op(1,"x"))
        no(src,op(1,"x"),"extract")
        no(src+b"trailing",op(1,"x"));no(bytes(2097153),op(1,"x"))
        for label,raw in list(variants(formatted_fixture()))[:25]:no(raw,op(1,"x"))
        js=r'''
const fs=require("fs"),vm=require("vm"),assert=require("assert"),crypto=require("crypto").webcrypto;
let out;const ctx={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,ReadableStream,WritableStream,TransformStream,DecompressionStream,self:{postMessage:v=>{out=v}}};
vm.createContext(ctx);vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js","utf8")+'\n;return exports.parser;})();\n'+fs.readFileSync("web/docx_device_worker.js","utf8")+'\n;\n'+fs.readFileSync("web/docx_cell_value_worker.js","utf8"),ctx);
const ui={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,document:{querySelector:()=>({})},window:{}};
vm.createContext(ui);vm.runInContext(fs.readFileSync("web/js/docx-paragraph-edit-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={intent,intentForFiles,operationOK,resultOK,proofOK,proofMatches,storedMembers,outputSpans};})();"),ui);
const t=ui.__test,hex=b=>Buffer.from(b).toString("hex");
for(const q of [__EN__,__CELL__,__TA__,__TA_CELL__]){assert.equal(t.intent(q).kind,"cell-value");assert.equal(t.intent(" \n"+q+" \n").kind,"cell-value");}
for(const q of ['How do I fill a Word table cell?','Set cell in table 1 row 2 column 1 of my website to "blue"','Clear cell in table 1 row 2 column 1 from Google Drive'])assert.equal(t.intentForFiles(q,[{name:"source.docx"}]),null,q);
for(const q of ['Fill cell in table 1 row 2 column 1 of this DOCX with "Blue"','Clear cell in table 1 row 2 column 1','Set cell in table 1, row 2, column 1 to "Blue"'])assert.equal(t.intentForFiles(q,[{name:"source.docx"}])?.invalid,true,q);
assert.equal(t.intent('Set cell in table 0 row 1 column 1 of this DOCX to "value"')?.invalid,true);
assert.equal(t.intent("Delete paragraph 2 from this DOCX").kind,"delete");
assert.equal(t.intent('Replace text "old" with "new" in table 1 row 1 column 1 of this DOCX').kind,"literal-replace");
assert.equal(t.intent('Set bold on for paragraph 1 in this DOCX').kind,"direct-format");
(async()=>{const cases=JSON.parse(fs.readFileSync(0,"utf8")),answers=[];
for(const [i,c] of cases.entries()){
 let proof=null;
 if(c.action==="edit"){
  ctx.buf=Uint8Array.from(Buffer.from(c.source,"base64")).buffer;ctx.op=c.op;ctx.action="source-proof";
  out=null;await vm.runInContext('self.onmessage({data:{id:1,action,buffer:buf,operation:op}})',ctx);
  assert.equal(out?.ok,c.ok,i+":proof:"+out?.message);assert.equal(out.output,undefined);assert.ok(new Uint8Array(ctx.buf).every(x=>x===0));
  if(c.ok){proof=out;assert.equal(t.proofOK(proof,{size:proof.sourceSize},proof.sourceSha256,c.op),true,i);}
 }
 ctx.buf=Uint8Array.from(Buffer.from(c.source,"base64")).buffer;ctx.op=c.op;ctx.action=c.action;out=null;
 await vm.runInContext('self.onmessage({data:{id:1,action,buffer:buf,operation:op}})',ctx);
 assert.equal(out?.ok,c.ok,i+":"+JSON.stringify(c.op)+":"+out?.message);assert.ok(new Uint8Array(ctx.buf).every(x=>x===0));
 if(!out.ok){assert.equal(out.output,undefined);answers.push(null);continue;}
 const snap={size:out.sourceSize};assert.equal(t.resultOK(out,snap,out.sourceSha256,c.op),true,i);assert.equal(t.proofMatches(out,proof,snap,out.sourceSha256,c.op),true,i);
 const members=t.storedMembers(out),doc=members.find(m=>m.meta.name==="word/document.xml");
 for(const m of members)assert.equal(hex(await crypto.subtle.digest("SHA-256",m.body)),m.meta.sha256);
 const spans=t.outputSpans(doc.body,true);assert.equal(spans.length,out.after.length);
 for(let j=0;j<spans.length;j++){assert.equal(spans[j].address,out.after[j].address);assert.equal(hex(await crypto.subtle.digest("SHA-256",spans[j].bytes)),out.after[j].xmlSha256);}
 if(i===0){
  const forged={...out,before:out.before.map((m,j)=>j===1?{...m,text:"forged unrelated text"}:m),after:out.after.map((m,j)=>j===1?{...m,text:"forged unrelated text"}:m)};
  assert.equal(t.resultOK(forged,snap,out.sourceSha256,c.op),true);assert.equal(t.proofMatches(forged,proof,snap,out.sourceSha256,c.op),false);
  const wrongAddress={...out,before:out.before.map((m,j)=>j===1?{...m,address:"p99"}:m),after:out.after.map((m,j)=>j===1?{...m,address:"p99"}:m)};
  assert.equal(t.resultOK(wrongAddress,snap,out.sourceSha256,c.op),true);assert.equal(t.proofMatches(wrongAddress,proof,snap,out.sourceSha256,c.op),false);
  const falseMember={...out,members:out.members.map(m=>m.name==="word/document.xml"?{...m,sha256:"a".repeat(64)}:m)};
  assert.equal(t.proofMatches(falseMember,proof,snap,out.sourceSha256,c.op),false);
  const damaged=out.output.slice(0);new Uint8Array(damaged)[doc.meta.dataOffset]^=1;assert.throws(()=>t.storedMembers({...out,output:damaged}));
 }
 answers.push({...out,output:Buffer.from(out.output).toString("base64"),sourceProof:proof});
}console.log(JSON.stringify(answers))})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN)).replace("__CELL__",json.dumps(CELL)).replace("__TA__",json.dumps(TA)).replace("__TA_CELL__",json.dumps(TA_CELL))
        proc=subprocess.run(["node","-e",js],input=json.dumps(cases),text=True,capture_output=True,cwd=dd.ROOT,timeout=160)
        self.assertEqual(proc.returncode,0,proc.stderr[:4000]);results=json.loads(proc.stdout)
        yes_count=no_count=0
        for case,result in zip(cases,results):
            if not case["ok"]:self.assertIsNone(result);no_count+=1;continue
            assert_output(base64.b64decode(case["source"]),case,result,base64.b64decode(result["output"]));yes_count+=1
        self.assertEqual(len(results),len(cases));self.assertGreaterEqual(yes_count,35);self.assertGreaterEqual(no_count,45)
        print(f"Exact independent Word cell value ZIP/XML/style oracle: {yes_count} outputs, {no_count} refusals")
