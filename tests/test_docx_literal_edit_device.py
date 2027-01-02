"""Actual pinned styled Word literal edit and independent ZIP/XML/Word oracle."""
import base64,hashlib,io,json,random,re,struct,subprocess,unittest,zipfile,zlib
from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from docx.shared import RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from xml.sax.saxutils import escape
from backend import docx_device as dd
from tests.test_docx_device import mutate,fixture as formatted_fixture,variants
from tests.test_docx_paragraph_edit_device import minimal
from tests.test_mithi_assets import Handler

EN='Replace text "30 days" with "60 days & தமிழ்" in paragraph 1 of this DOCX'
CELL='Replace text "Old & <" with "New & தமிழ்" in table 1 row 2 column 1 of this DOCX'
TA='இந்த DOCX கோப்பில் பத்தி 1 இல் "30 days" என்பதை "தமிழ்" என மாற்று'
TA_CELL='இந்த DOCX கோப்பில் அட்டவணை 1 வரிசை 2 நெடுவரிசை 1 இல் "Old & <" என்பதை "தமிழ்" என மாற்று'
MIME="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
def para(index,find,replacement):return dict(kind="literal-replace",where="paragraph",index=index,find=find,replacement=replacement)
def cell(table,row,column,find,replacement):return dict(kind="literal-replace",where="cell",table=table,row=row,column=column,find=find,replacement=replacement)
def styled_fixture():
    d=Document();p=d.add_paragraph(style="Heading 2")
    p.add_run("Invoice ");p.add_run("30 days").bold=True;p.add_run(" from approval").italic=True
    d.add_paragraph("Other 30 days")
    p=d.add_paragraph();p.add_run("Alpha").bold=True;p.add_run(" cross").italic=True
    d.add_paragraph("Repeat repeat repeat")
    t=d.add_table(rows=2,cols=2);t.style="Table Grid"
    for i,row in enumerate(t.rows):
        for j,c in enumerate(row.cells):
            q=c.paragraphs[0];q.alignment=WD_ALIGN_PARAGRAPH.CENTER
            a=q.add_run("Old & <" if (i,j)==(1,0) else "Other Old & <" if (i,j)==(0,1) else f"{i},{j}")
            a.bold=True;a.italic=(i,j)==(1,0);a.font.color.rgb=RGBColor(17,34,51)
    t.cell(1,0).add_paragraph("Keep second cell paragraph")
    t.cell(1,1).add_paragraph("1,1") # duplicate inside one physical cell
    d.add_paragraph("  Preserve edge spaces  ")
    d.add_paragraph("aaa")
    t2=d.add_table(rows=1,cols=1);t2.style="Table Grid"
    t2.cell(0,0).text="Distinct second table"
    b=io.BytesIO();d.save(b);return b.getvalue()
def rows(doc):
    out=[];p=t=0
    for q in doc.element.body.iterchildren():
        if q.tag.endswith("}p"):p+=1;out.append((f"p{p}",Paragraph(q,doc)))
        elif q.tag.endswith("}tbl"):
            t+=1
            for r,row in enumerate(Table(q,doc).rows,1):
                for c,cl in enumerate(row.cells,1):
                    for i,pa in enumerate(cl.paragraphs,1):out.append((f"t{t}.r{r}.c{c}.p{i}",pa))
    return out
def styles(doc):
    def font(run):
        return (run.bold,run.italic,str(run.font.color.rgb),run.font.name,run.font.size)
    return ([(a,p.style.name,p.alignment,[font(r) for r in p.runs]) for a,p in rows(doc)],
            [(t.style.name,len(t.rows),len(t.columns)) for t in doc.tables])
def xml_of(source):
    with zipfile.ZipFile(io.BytesIO(source)) as z:return z.read("word/document.xml")
def leaf(raw):return b"<w:t>"+raw+b"</w:t>"
def exact_expected(source,known_leaf,old_raw,new):
    xml=xml_of(source)
    assert xml.count(known_leaf)==1 and known_leaf.count(old_raw)==1,(known_leaf,old_raw)
    start=xml.index(known_leaf)+known_leaf.index(old_raw)
    return xml[:start]+escape(new).encode()+xml[start+len(old_raw):]
def assert_output(source,c,result,output):
    before=Document(io.BytesIO(source));after=Document(io.BytesIO(output))
    before_rows=[(a,p.text) for a,p in rows(before)];after_rows=[(a,p.text) for a,p in rows(after)]
    assert [a for a,_ in before_rows]==[a for a,_ in after_rows]
    assert result["before"] and [(r["address"],r["text"]) for r in result["before"]]==before_rows
    assert [(r["address"],r["text"]) for r in result["after"]]==after_rows
    assert [(a,x,y) for (a,x),(_,y) in zip(before_rows,after_rows) if x!=y]==[(c["address"],c["before"],c["after"])]
    assert styles(before)==styles(after)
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

class DocxLiteralEditTests(unittest.TestCase):
    def test_immutable_asset_and_old_pins(self):
        raw=dd.LITERAL_EDIT_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),dd.LITERAL_EDIT_PINS[dd.LITERAL_EDIT_WORKER])
        self.assertIn(dd.LITERAL_EDIT_URL,(dd.ROOT/"web/js/docx-paragraph-edit-tools.js").read_text())
        self.assertIn("web/docx_literal_edit_worker.js -text",(dd.ROOT/".gitattributes").read_text().splitlines())
        for route in (dd.LITERAL_EDIT_URL,dd.EDIT_URL,dd.URL,dd.TEXT_URL,dd.SEARCH_URL,dd.LICENSE):
            h=Handler(route,"GET");self.assertTrue(dd.handle(h));self.assertEqual(h.status,200)
            if route==dd.LITERAL_EDIT_URL:
                bundle=h.wfile.getvalue()
                self.assertEqual((len(bundle),hashlib.sha256(bundle).hexdigest()),(dd.LITERAL_EDIT_BUNDLE_BYTES,dd.LITERAL_EDIT_BUNDLE_SHA))
                self.assertIn((dd.SAX_VENDOR/"LICENSE.md").read_bytes(),bundle);self.assertTrue(bundle.endswith(raw))
                for v in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(v,h.out["Content-Security-Policy"])
            if route==dd.EDIT_URL:self.assertEqual(hashlib.sha256(h.wfile.getvalue()).hexdigest(),dd.EDIT_BUNDLE_SHA)
        for path,method,headers,status in ((dd.LITERAL_EDIT_URL,"HEAD",{},200),(dd.LITERAL_EDIT_URL,"POST",{},405),(dd.LITERAL_EDIT_URL+"?source=x","GET",{},404),(dd.LITERAL_EDIT_URL,"GET",{"Content-Length":"1"},400),(dd.LITERAL_EDIT_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(dd.handle(h));self.assertEqual(h.status,status)
    def test_actual_worker_literal_replacement_oracle(self):
        src=styled_fixture();cases=[]
        def yes(source,op,known,raw,address):
            before=dict((a,p.text) for a,p in rows(Document(io.BytesIO(source))))[address]
            assert before.count(op["find"])==1
            cases.append(dict(source=base64.b64encode(source).decode(),op=op,ok=True,action="edit",address=address,before=before,after=before.replace(op["find"],op["replacement"],1),
                xml=base64.b64encode(exact_expected(source,known,raw,op["replacement"])).decode()))
        def no(source,op,action="edit"):cases.append(dict(source=base64.b64encode(source).decode(),op=op,ok=False,action=action))
        yes(src,para(1,"30 days","60 days & தமிழ்"),leaf(b"30 days"),b"30 days","p1")
        yes(src,cell(1,2,1,"Old & <","New & தமிழ்"),leaf(b"Old &amp; &lt;"),b"Old &amp; &lt;","t1.r2.c1.p1")
        yes(src,cell(1,2,1,"second","updated"),leaf(b"Keep second cell paragraph"),b"second","t1.r2.c1.p2")
        yes(src,cell(2,1,1,"second","next"),leaf(b"Distinct second table"),b"second","t2.r1.c1.p1")
        yes(src,para(1,"30 days",""),leaf(b"30 days"),b"30 days","p1")
        yes(src,para(5,"Preserve","  New & "),b'<w:t xml:space="preserve">  Preserve edge spaces  </w:t>',b"Preserve","p5")
        entity=minimal(["Placeholder","Tail"])
        entity=mutate(entity,{"word/document.xml":lambda b:b.replace(b"Placeholder",b"prefix &amp; &#x53;ource &#49; &quot;tail&quot;")})
        yes(entity,para(1,"Source 1","தமிழ் 😀 & <"),b'<w:t xml:space="preserve">prefix &amp; &#x53;ource &#49; &quot;tail&quot;</w:t>',b"&#x53;ource &#49;","p1")
        emoji=mutate(minimal(["Placeholder","Tail"]),{"word/document.xml":lambda b:b.replace(b"Placeholder",b"&#x1F600; wide &apos; text")})
        yes(emoji,para(1,"😀","தமிழ்"),b'<w:t xml:space="preserve">&#x1F600; wide &apos; text</w:t>',b"&#x1F600;","p1")
        rng=random.Random(702)
        for i in range(32):
            old=f"Token{i}";prefix="முன் & ";suffix=" 😀 tail";text=prefix+old+suffix
            source=minimal([text,"Other "+old,"Last"]);new=rng.choice(["தமிழ்"," A & < > ","","😀","long 123"])
            known=('<w:t xml:space="preserve">'+escape(text)+'</w:t>').encode()
            yes(source,para(1,old,new),known,old.encode(),"p1")
        for op in (para(1,"Invoice 30","no"),para(3,"Alpha cross","no"),para(4,"repeat","no"),para(6,"aa","no"),
                   para(1,"days","days"),para(1,"absent","no"),para(90,"30 days","no"),para(1,"30 days"," leading"),
                   para(1,"30 days","trailing "),para(1,"30 days","bad\ttext"),para(1,"30 days","bad\ntext"),
                   para(1,"30 days","\ud800"),para(1,"30 days","x"*1025),cell(1,2,2,"1,1","no"),cell(1,2,1,"<Keep","no"),
                   cell(3,1,1,"Distinct","no"),cell(1,9,1,"Old","no"),cell(1,2,9,"Old","no"),
                   {**para(1,"30 days","no"),"unexpected":True}):no(src,op)
        no(minimal(["one"]),para(1,"one",""))
        no(minimal(["x"]*201),para(1,"x","y"))
        no(minimal(["a"*4097,"tail"]),para(1,"a","z"))
        no(src,para(1,"30 days","new"),"extract")
        no(src+b"trailing",para(1,"30 days","new"))
        no(bytes(2097153),para(1,"30 days","new"))
        for label,raw in list(variants(formatted_fixture()))[:25]:no(raw,para(1,"தமிழ்","new"))
        js=r'''
const fs=require("fs"),vm=require("vm"),assert=require("assert"),crypto=require("crypto").webcrypto;
let out;const ctx={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,ReadableStream,WritableStream,TransformStream,DecompressionStream,self:{postMessage:v=>{out=v}}};
vm.createContext(ctx);vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js","utf8")+'\n;return exports.parser;})();\n'+fs.readFileSync("web/docx_device_worker.js","utf8")+'\n;\n'+fs.readFileSync("web/docx_literal_edit_worker.js","utf8"),ctx);
const ui={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,document:{querySelector:()=>({})},window:{}};
vm.createContext(ui);vm.runInContext(fs.readFileSync("web/js/docx-paragraph-edit-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={intent,intentForFiles,operationOK,resultOK,proofOK,proofMatches,storedMembers,outputSpans};})();"),ui);
const t=ui.__test,hex=b=>Buffer.from(b).toString("hex");
for(const q of [__EN__,__CELL__,__TA__,__TA_CELL__]){assert.equal(t.intent(q).kind,"literal-replace");assert.equal(t.intent(" \n"+q+" \n").kind,"literal-replace");}
for(const q of ["How do I replace text in this Word document?","Replace text \"old\" with \"new\" in paragraph 2 of this DOCX and upload it","Replace text \"old\" with \"new\" in this PDF","Summarize this Word document"])assert.equal(t.intent(q),null,q);
const aliases=['Replace text "Old & <" with "New" in table 1 row 2 column 1','Replace text "Old & <" with "New" in table 1 row 2 column 1 then upload it',
 'அட்டவணை 1 வரிசை 2 நெடுவரிசை 1 இல் "Old" என்பதை "New" என மாற்று','Replace text "a then upload it" with "x" in table 1 row 2 column 1; save it',
 'Replace "Old" with "New" in table 1 row 2 column 1','Replace the text "Old" with "New" in table 1 row 2 column 1',
 'Replace text "Old" with "New" in table 1, row 2, column 1',
 'Replace text "Old" with "New" in table 1 row 2 column 1 and upload it','Replace text "Old" with "New" in table 1 row 2 column 1 and save it',
 'அட்டவணை 1 வரிசை 2 நெடுவரிசை 1 இல் "Old" என்பதை "New" என மாற்று பிறகு அனுப்பு',
 'அட்டவணை 1 வரிசை 2 நெடுவரிசை 1 இல் "Old" என்பதை "New" என மாற்று மற்றும் அனுப்பு'];
for(const q of aliases){assert.equal(t.intent(q),null,q);assert.equal(t.intentForFiles(q,[{name:"source.docx"}])?.invalid,true,q);assert.equal(t.intentForFiles(q,[]),null,q);}
for(const q of ['How do I replace text in table 1 row 2 column 1?','Replace text "Old" with "New" in table 1 row 2 column 1 of my website','Replace text "Old" with "New" in table 1 row 2 column 1, from Google Drive'])
 assert.equal(t.intentForFiles(q,[{name:"source.docx"}]),null,q);
assert.equal(t.intent("Delete paragraph 2 from this DOCX").kind,"delete");
assert.equal(t.intent('Replace paragraph 2 in this DOCX with "new"').kind,"replace");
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
        self.assertEqual(len(results),len(cases));self.assertGreaterEqual(yes_count,40);self.assertGreaterEqual(no_count,45)
        print(f"Exact independent styled Word literal ZIP/XML/style oracle: {yes_count} outputs, {no_count} refusals")
