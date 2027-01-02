"""Pinned direct Word format copy and independent ZIP/XML/python-docx oracle."""
import base64,hashlib,io,json,re,random,struct,subprocess,unittest,zipfile,zlib
from docx import Document
from docx.shared import RGBColor,Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH
from backend import docx_device as dd
from tests.test_docx_device import mutate,fixture as formatted_fixture,variants
from tests.test_docx_paragraph_edit_device import minimal
from tests.test_docx_literal_edit_device import rows
from tests.test_mithi_assets import Handler

MIME="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EN_BOLD_ON="Set bold on for paragraph 1 in this DOCX"
EN_ITALIC_OFF="Set italic off for paragraph 1 in this DOCX"
TA_BOLD_ON="இந்த DOCX கோப்பில் பத்தி 1 க்கு தடித்த எழுத்தை இயக்கு"
TA_ITALIC_OFF="இந்த DOCX கோப்பில் பத்தி 1 க்கு சாய்வு எழுத்தை முடக்கு"
P=re.compile(rb"<w:p(?=[\s/>])(?:[^>]*?/>|[^>]*?>.*?</w:p>)",re.S)
R=re.compile(rb"<w:r(?=[\s/>])(?:[^>]*?/>|[^>]*?>.*?</w:r>)",re.S)
RPR=re.compile(rb"<w:rPr(?=[\s/>])(?:[^>]*?/>|[^>]*?>.*?</w:rPr>)",re.S)
def op(prop,enabled,index=1):return dict(kind="direct-format",property=prop,enabled=enabled,index=index)
def styled_fixture():
    d=Document();p=d.add_paragraph(style="Heading 2")
    a=p.add_run("English தமிழ் العربية ");a.font.name="Arial";a.font.color.rgb=RGBColor(0x12,0x34,0x56);a.font.size=Pt(14)
    b=p.add_run("Bold? & <");b.font.bold=False;b.font.cs_bold=True;b.font.italic=True;b.font.cs_italic=False
    c=p.add_run(" Plain 😀 ");c.underline=True
    p.add_run("No props")
    empty=p.add_run();empty.bold=True
    tab=p.add_run();tab.add_tab()
    p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    later=d.add_paragraph("Unrelated paragraph");later.runs[0].italic=True
    t=d.add_table(rows=1,cols=2);t.style="Table Grid";t.cell(0,0).text="Untouched table";t.cell(0,1).text="தமிழ்"
    t.cell(0,0).paragraphs[0].runs[0].font.bold=True
    b=io.BytesIO();d.save(b);return b.getvalue()
def get_xml(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:return z.read("word/document.xml")
def dump(d):b=io.BytesIO();d.save(b);return b.getvalue()
def run_states(p):
    return [dict(index=i+1,text=r.text,b=r.font.bold,bCs=r.font.cs_bold,i=r.font.italic,iCs=r.font.cs_italic) for i,r in enumerate(p.runs) if r.text]
def strip_target(run,flags,original_rpr):
    # Independent fixture-only raw byte comparison: remove only the two
    # requested direct flag spans. Absent or self-closing original rPr
    # can be represented by a new minimal rPr, which is the only allowed
    # container creation; otherwise exact unselected property bytes remain.
    prop=RPR.search(run)
    if not prop:return run
    inner=prop.group()
    for name in flags:
        tag=rb"<w:"+name.encode()+rb"(?=[\s/>])(?:[^>]*?/>|[^>]*?>.*?</w:"+name.encode()+rb">)"
        inner=re.sub(tag,b"",inner,flags=re.S)
    if not original_rpr or original_rpr.rstrip().endswith(b"/>"):
        assert inner in (b"<w:rPr/>",b"<w:rPr></w:rPr>"),inner
        inner=b""
    return run[:prop.start()]+inner+run[prop.end():]
def verify(raw,operation,data,output):
    original=Document(io.BytesIO(raw));generated=Document(io.BytesIO(output));i=operation["index"]-1
    orig_rows=[(a,p.text) for a,p in rows(original)];new_rows=[(a,p.text) for a,p in rows(generated)]
    assert orig_rows==new_rows
    assert [(r["address"],r["text"]) for r in data["before"]]==orig_rows
    assert [(r["address"],r["text"]) for r in data["after"]]==new_rows
    orig_p=original.paragraphs[i];new_p=generated.paragraphs[i]
    assert orig_p.text==new_p.text and orig_p.style.name==new_p.style.name and orig_p.alignment==new_p.alignment
    old_runs=run_states(orig_p);new_runs=run_states(new_p);flags=("b","bCs") if operation["property"]=="bold" else ("i","iCs")
    assert old_runs==data["beforeRuns"] and new_runs==data["afterRuns"]
    expected=[dict(r,**{k:operation["enabled"] for k in flags}) for r in old_runs]
    assert new_runs==expected
    oldxml=get_xml(raw);newxml=get_xml(output)
    # Test fixtures place all selected body paragraphs before any tables.
    # Independent exact byte scope: one paragraph may differ; only direct
    # flag spans and a possibly new minimal rPr wrapper can differ within it.
    oldps=list(P.finditer(oldxml));newps=list(P.finditer(newxml));target=i
    assert len(oldps)==len(newps)==len(orig_rows)
    oldm,newm=oldps[target],newps[target]
    assert oldxml[:oldm.start()]==newxml[:newm.start()] and oldxml[oldm.end():]==newxml[newm.end():]
    oldspan,newspan=oldm.group(),newm.group()
    oldrun=list(R.finditer(oldspan));newrun=list(R.finditer(newspan));assert len(oldrun)==len(newrun)==len(orig_p.runs)
    o_parts=[];n_parts=[];oa=na=0
    for k,(oldr,newr) in enumerate(zip(oldrun,newrun)):
        o_parts.append(oldspan[oa:oldr.start()]);n_parts.append(newspan[na:newr.start()])
        if orig_p.runs[k].text:
            oldprop=RPR.search(oldr.group());original_rpr=oldprop.group() if oldprop else None
            o_parts.append(strip_target(oldr.group(),flags,original_rpr))
            n_parts.append(strip_target(newr.group(),flags,original_rpr))
        else:o_parts.append(oldr.group());n_parts.append(newr.group())
        oa=oldr.end();na=newr.end()
    o_parts.append(oldspan[oa:]);n_parts.append(newspan[na:])
    assert b"".join(o_parts)==b"".join(n_parts),"Unrelated raw run/paragraph XML changed"
    assert data["before"][i]["xmlSha256"]!=data["after"][i]["xmlSha256"]
    for metadata,xml in ((data["before"],oldxml),(data["after"],newxml)):
        assert [r["xmlSha256"] for r in metadata]==[hashlib.sha256(p.group()).hexdigest() for p in P.finditer(xml)]
    assert data["sourceSha256"]==hashlib.sha256(raw).hexdigest() and data["sourceSize"]==len(raw)
    assert data["outputSha256"]==hashlib.sha256(output).hexdigest() and data["outputSize"]==len(output)<=2097152
    proof=data["sourceProof"];assert proof["before"]==data["before"] and proof["beforeRuns"]==data["beforeRuns"]
    assert proof["editedDocumentSha256"]==hashlib.sha256(newxml).hexdigest() and proof["editedDocumentSize"]==len(newxml)
    with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(io.BytesIO(output)) as o:
        assert z.namelist()==o.namelist() and o.testzip() is None and not o.comment
        assert proof["members"]==[dict(name=n,size=len(z.read(n)),sha256=hashlib.sha256(z.read(n)).hexdigest()) for n in z.namelist()]
        off=0;central=0
        for name,info,m in zip(o.namelist(),o.infolist(),data["members"]):
            old,new=z.read(name),o.read(name)
            if name!="word/document.xml":assert old==new
            crc=zlib.crc32(new)&0xffffffff
            assert info.compress_type==zipfile.ZIP_STORED and info.file_size==info.compress_size==len(new) and info.CRC==crc and info.header_offset==off
            assert m==dict(name=name,size=len(new),sha256=hashlib.sha256(new).hexdigest(),crc32=f"{crc:08x}",sourceSize=len(old),sourceSha256=hashlib.sha256(old).hexdigest(),offset=off,dataOffset=off+30+len(name.encode()))
            off+=30+len(name.encode())+len(new);central+=46+len(name.encode())
        assert data["centralOffset"]==off and data["centralSize"]==central and len(output)==off+central+22

class DirectWordFormatTests(unittest.TestCase):
    def test_immutable_worker_and_old_routes(self):
        raw=dd.DIRECT_FORMAT_WORKER.read_bytes();self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),dd.DIRECT_FORMAT_PINS[dd.DIRECT_FORMAT_WORKER])
        self.assertIn(dd.DIRECT_FORMAT_URL,(dd.ROOT/"web/js/docx-paragraph-edit-tools.js").read_text())
        self.assertIn("web/docx_direct_format_worker.js -text",(dd.ROOT/".gitattributes").read_text().splitlines())
        for route in (dd.DIRECT_FORMAT_URL,dd.LITERAL_EDIT_URL,dd.EDIT_URL,dd.URL,dd.LICENSE,dd.SEARCH_URL,dd.TEXT_URL):
            h=Handler(route,"GET");self.assertTrue(dd.handle(h));self.assertEqual(h.status,200)
            body=h.wfile.getvalue()
            if route in (dd.DIRECT_FORMAT_URL,dd.LITERAL_EDIT_URL,dd.EDIT_URL):
                expected={dd.DIRECT_FORMAT_URL:dd.DIRECT_FORMAT_BUNDLE_SHA,dd.LITERAL_EDIT_URL:dd.LITERAL_EDIT_BUNDLE_SHA,dd.EDIT_URL:dd.EDIT_BUNDLE_SHA}[route]
                self.assertEqual(hashlib.sha256(body).hexdigest(),expected)
            if route==dd.DIRECT_FORMAT_URL:
                self.assertEqual(len(body),dd.DIRECT_FORMAT_BUNDLE_BYTES)
                self.assertIn((dd.SAX_VENDOR/"LICENSE.md").read_bytes(),body);self.assertTrue(body.endswith(raw))
                for v in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(v,h.out["Content-Security-Policy"])
        for path,method,headers,status in ((dd.DIRECT_FORMAT_URL,"HEAD",{},200),(dd.DIRECT_FORMAT_URL,"POST",{},405),(dd.DIRECT_FORMAT_URL+"?source=x","GET",{},404),(dd.DIRECT_FORMAT_URL,"GET",{"Content-Length":"1"},400),(dd.DIRECT_FORMAT_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(dd.handle(h));self.assertEqual(h.status,status)
    def test_actual_worker_direct_boolean_and_raw_preservation(self):
        raw=styled_fixture();cases=[]
        def add(source,operation,ok=True,action="edit"):cases.append(dict(source=base64.b64encode(source).decode(),op=operation,ok=ok,action=action))
        for prop in ("bold","italic"):
            for enabled in (True,False):add(raw,op(prop,enabled))
        add(raw,op("italic",False,2))
        # Genuine existing explicit/absent flags and self-closing rPr.
        empty_rpr=mutate(minimal(["A","Tail"]),{"word/document.xml":lambda x:x.replace(b"<w:r>",b"<w:r><w:rPr/>",1)})
        add(empty_rpr,op("bold",True))
        paired=mutate(minimal(["A","Tail"]),{"word/document.xml":lambda x:x.replace(b"<w:r>",b"<w:r><w:rPr><w:b w:val='off'></w:b><w:i w:val='on'/></w:rPr>",1)})
        add(paired,op("bold",True));add(paired,op("italic",False))
        rng=random.Random(321)
        for i in range(24):
            d=Document();p=d.add_paragraph(style="Heading 2")
            for text in (f"English {i} ","தமிழ் 😀 العربية"," & tail"):
                r=p.add_run(text)
                r.font.bold=rng.choice([None,True,False]);r.font.cs_bold=rng.choice([None,True,False])
                r.font.italic=rng.choice([None,True,False]);r.font.cs_italic=rng.choice([None,True,False]);r.font.color.rgb=RGBColor(17,34,51)
            d.add_paragraph("Other")
            prop=("bold","italic")[i%2];enabled=bool(i%3)
            fs=("bold","cs_bold") if prop=="bold" else ("italic","cs_italic")
            if all(getattr(r.font,k) is enabled for r in p.runs for k in fs):p.runs[0].font.bold=None if prop=="bold" else p.runs[0].font.bold;p.runs[0].font.italic=None if prop=="italic" else p.runs[0].font.italic
            add(dump(d),op(prop,enabled))
        d=Document();r=d.add_paragraph("Already exact").runs[0];r.font.bold=True;r.font.cs_bold=True
        add(dump(d),op("bold",True),False)
        d=Document();p=d.add_paragraph();[p.add_run("a") for _ in range(101)]
        add(dump(d),op("bold",True),False)
        add(minimal(["  ","Tail"]),op("italic",False),False)
        add(minimal(["A","Tail"]),op("bold",True,99),False)
        add(raw,op("shade",True),False);add(raw,op("bold",1),False);add(raw,{**op("bold",True),"raw":"<w:rPr/>"},False)
        add(raw,op("bold",True),False,"extract")
        for bad in ("<w:b/><w:b/>","<w:color w:val='000000'/><w:b/>","<w:b w:val='maybe'/>",
                    "<w:b w:other='1'/>","<w:b><w:i/></w:b>","<w:vanish/>","<w:unknown/>"):
            source=mutate(minimal(["A","Tail"]),{"word/document.xml":lambda x,bad=bad:x.replace(b"<w:r>",("<w:r><w:rPr>"+bad+"</w:rPr>").encode(),1)})
            add(source,op("bold",True),False)
        for name,source in list(variants(formatted_fixture()))[:25]:add(source,op("bold",True),False)
        add(raw+b"trailing",op("bold",True),False);add(bytes(2097153),op("bold",True),False)
        js=r'''
const fs=require("fs"),vm=require("vm"),assert=require("assert"),crypto=require("crypto").webcrypto;
let out;const ctx={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,ReadableStream,WritableStream,TransformStream,DecompressionStream,self:{postMessage:v=>{out=v}}};
vm.createContext(ctx);vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js","utf8")+'\n;return exports.parser;})();\n'+fs.readFileSync("web/docx_device_worker.js","utf8")+'\n;\n'+fs.readFileSync("web/docx_direct_format_worker.js","utf8"),ctx);
const ui={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,document:{querySelector:()=>({})},window:{}};
vm.createContext(ui);vm.runInContext(fs.readFileSync("web/js/docx-paragraph-edit-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={intent,intentForFiles,operationOK,resultOK,proofOK,proofMatches,storedMembers,outputSpans};})();"),ui);
const t=ui.__test,hex=b=>Buffer.from(b).toString("hex");
for(const q of [__EN__,__OFF__,__TA__,__TAOFF__])assert.equal(t.intent(q).kind,"direct-format");
for(const q of ["Bold paragraph 2 in this DOCX","Make paragraph 2 italic in this Word document","Set bold on for paragraph 1 in this DOCX then upload it","Make paragraph 2 bold",
 "Make paragraph 1 bold in attached DOCX","Bold the first paragraph in this DOCX","Set paragraph 1 to bold in this DOCX","Make the first paragraph italic in this DOCX",
 "முதல் பத்திக்கு தடித்த எழுத்தை இயக்கு","இணைத்த DOCX கோப்பில் முதல் பத்திக்கு தடித்த எழுத்தை இயக்கு"]){
 assert.equal(t.intent(q),null,q);assert.equal(t.intentForFiles(q,[{name:"source.docx"}])?.invalid,true,q);
}
assert.equal(t.intentForFiles("Make paragraph 2 bold",[]),null);
assert.equal(t.intentForFiles("Bold the first paragraph",[]),null);
assert.equal(t.intentForFiles("முதல் பத்திக்கு தடித்த எழுத்தை இயக்கு",[]),null);
for(const q of ["How do I make paragraph 2 bold in Word?", "Make paragraph 2 bold on my website","Make the first paragraph italic on my website","Bold paragraph 2 from Google Drive"])assert.equal(t.intentForFiles(q,[{name:"source.docx"}]),null,q);
assert.equal(t.intent("Delete paragraph 2 from this DOCX").kind,"delete");
assert.equal(t.intent('Replace text "old" with "new" in paragraph 1 of this DOCX').kind,"literal-replace");
(async()=>{const cases=JSON.parse(fs.readFileSync(0,"utf8")),answers=[];
for(const [i,c] of cases.entries()){
 let proof=null;
 if(c.action==="edit"){
  ctx.buf=Uint8Array.from(Buffer.from(c.source,"base64")).buffer;ctx.op=c.op;ctx.action="source-proof";
  out=null;await vm.runInContext('self.onmessage({data:{id:1,action,buffer:buf,operation:op}})',ctx);
  assert.equal(out?.ok,c.ok,i+":proof:"+out?.message);assert.equal(out.output,undefined);assert.ok(new Uint8Array(ctx.buf).every(x=>x===0));
  if(c.ok){proof=out;assert.equal(t.proofOK(proof,{size:proof.sourceSize},proof.sourceSha256,c.op),true,i);}
 }
 ctx.buf=Uint8Array.from(Buffer.from(c.source,"base64")).buffer;ctx.op=c.op;ctx.action=c.action;out=null;await vm.runInContext('self.onmessage({data:{id:1,action,buffer:buf,operation:op}})',ctx);
 assert.equal(out?.ok,c.ok,i+":"+JSON.stringify(c.op)+":"+out?.message);assert.ok(new Uint8Array(ctx.buf).every(x=>x===0));
 if(!out.ok){assert.equal(out.output,undefined);answers.push(null);continue;}
 const snap={size:out.sourceSize};assert.equal(t.resultOK(out,snap,out.sourceSha256,c.op),true,i);assert.equal(t.proofMatches(out,proof,snap,out.sourceSha256,c.op),true,i);
 const members=t.storedMembers(out),doc=members.find(m=>m.meta.name==="word/document.xml");
 for(const m of members)assert.equal(hex(await crypto.subtle.digest("SHA-256",m.body)),m.meta.sha256);
 const spans=t.outputSpans(doc.body,true);assert.equal(spans.length,out.after.length);
 for(let j=0;j<spans.length;j++){assert.equal(spans[j].address,out.after[j].address);assert.equal(hex(await crypto.subtle.digest("SHA-256",spans[j].bytes)),out.after[j].xmlSha256);}
 if(i===0){
  const fake={...out,beforeRuns:out.beforeRuns.map((r,j)=>j?r:{...r,i:true}),afterRuns:out.afterRuns.map((r,j)=>j?r:{...r,i:true})};
  assert.equal(t.resultOK(fake,snap,out.sourceSha256,c.op),true);assert.equal(t.proofMatches(fake,proof,snap,out.sourceSha256,c.op),false);
  const label={...out,before:out.before.map((r,j)=>j===1?{...r,text:"forged independent row"}:r),after:out.after.map((r,j)=>j===1?{...r,text:"forged independent row"}:r)};
  assert.equal(t.resultOK(label,snap,out.sourceSha256,c.op),true);assert.equal(t.proofMatches(label,proof,snap,out.sourceSha256,c.op),false);
  const bad={...out,afterRuns:out.afterRuns.map((r,j)=>j?r:{...r,b:false})};assert.equal(t.resultOK(bad,snap,out.sourceSha256,c.op),false);
  const damaged=out.output.slice(0);new Uint8Array(damaged)[doc.meta.dataOffset]^=1;assert.throws(()=>t.storedMembers({...out,output:damaged}));
 }
 answers.push({...out,output:Buffer.from(out.output).toString("base64"),sourceProof:proof});
}console.log(JSON.stringify(answers))})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN_BOLD_ON)).replace("__OFF__",json.dumps(EN_ITALIC_OFF)).replace("__TA__",json.dumps(TA_BOLD_ON)).replace("__TAOFF__",json.dumps(TA_ITALIC_OFF))
        p=subprocess.run(["node","-e",js],input=json.dumps(cases),text=True,capture_output=True,cwd=dd.ROOT,timeout=160)
        self.assertEqual(p.returncode,0,p.stderr[:5000]);results=json.loads(p.stdout)
        yes=no=0
        for c,r in zip(cases,results):
            if not c["ok"]:self.assertIsNone(r);no+=1;continue
            verify(base64.b64decode(c["source"]),c["op"],r,base64.b64decode(r["output"]));yes+=1
        self.assertEqual(len(results),len(cases));self.assertGreaterEqual(yes,32);self.assertGreaterEqual(no,40)
        print(f"Independent Word direct-run normal/complex property and exact XML/ZIP oracle: {yes} outputs, {no} refusals")
