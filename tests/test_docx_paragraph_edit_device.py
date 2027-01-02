"""Actual pinned generated Word copy, independent original XML/member oracle."""
import base64,hashlib,io,json,random,re,struct,subprocess,tempfile,unittest,zipfile,zlib
from pathlib import Path
from unittest.mock import patch
from xml.sax.saxutils import escape
from docx import Document
from backend import docx_device as dd
from tests.test_docx_device import mutate,fixture as formatted_fixture,variants
from tests.test_mithi_assets import Handler

MIME="application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EN_DELETE="Delete paragraph 2 from this DOCX"
EN_REPLACE='Replace paragraph 1 in this DOCX with "  New & <literal> தமிழ் 😀 "'
EN_INSERT='Insert paragraph "insert\\tblank" before paragraph 2 in this DOCX'
EN_MOVE="Move paragraph 3 before paragraph 1 in this DOCX"
TA_DELETE="இந்த DOCX கோப்பில் பத்தி 2 ஐ நீக்கு"
TA_REPLACE='இந்த DOCX கோப்பில் பத்தி 1 ஐ "  தமிழில் புதிய பத்தி & <வணக்கம்> " என மாற்று'
TA_INSERT='இந்த DOCX கோப்பில் பத்தி 2 க்கு பின் "சேர்த்த உரை" என்ற பத்தியை சேர்'
TA_MOVE="இந்த DOCX கோப்பில் பத்தி 3 ஐ பத்தி 1 க்கு பின் நகர்த்து"
S="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R="http://schemas.openxmlformats.org/package/2006/relationships"
O="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
C="http://schemas.openxmlformats.org/package/2006/content-types"
DECL=b"<?xml version='1.0' encoding='UTF-8' standalone='yes'?>\r\n"

def plain_fixture():
    d=Document();p=d.add_paragraph();p.add_run("  First & ");p.add_run("தமிழ்")
    d.add_paragraph("")
    p=d.add_paragraph();p.add_run("Third");p.add_run("\titem")
    d.add_paragraph("Fourth <literal> 😀 ")
    b=io.BytesIO();d.save(b);return b.getvalue()

def raw_p(text):
    if text=="":return b"<w:p/>"
    seg=text.split("\t")
    return ("<w:p><w:r>"+"".join(("<w:tab/>" if i else "")+('<w:t xml:space="preserve">'+escape(v)+"</w:t>" if v else "") for i,v in enumerate(seg))+"</w:r></w:p>").encode()

def minimal(lines):
    # Genuine own fixed plain XML, inter-paragraph CRLF/tab gaps and BOM
    # prove raw byte preservation (not XML parse/serialize normalization).
    doc=b"\xef\xbb\xbf"+DECL+f'<w:document xmlns:w="{S}"><w:body>\r\n'.encode()+b"\r\n\t".join(map(raw_p,lines))+b"\r\n</w:body></w:document>\r\n"
    ct=f'<Types xmlns="{C}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'.encode()
    rel=f'<Relationships xmlns="{R}"><Relationship Id="rId1" Type="{O}/officeDocument" Target="word/document.xml"/></Relationships>'.encode()
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for n,b in (("[Content_Types].xml",ct),("_rels/.rels",rel),("word/document.xml",doc)):z.writestr(n,b)
    return out.getvalue()

def expected(raw,op):
    # The fixture-only independent byte oracle uses direct p spans in known
    # plain test documents, not the worker's SAX or lexical implementation.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:doc=z.read("word/document.xml")
    spans=list(re.finditer(rb"<w:p(?:\s*/>|>.*?</w:p>)",doc,re.S))
    texts=[p.text for p in Document(io.BytesIO(raw)).paragraphs]
    assert len(spans)==len(texts)
    i=op["index"]-1;p=spans[i];a,b=p.span();before=list(texts)
    if op["kind"]=="delete":texts.pop(i);edited=doc[:a]+doc[b:]
    elif op["kind"]=="replace":texts[i]=op["text"];edited=doc[:a]+raw_p(op["text"])+doc[b:]
    elif op["kind"]=="insert":
        pos=i+(op["position"]=="after");offset=b if pos>i else a
        texts.insert(pos,op["text"]);edited=doc[:offset]+raw_p(op["text"])+doc[offset:]
    else:
        target=op["target"]-1;q=spans[target];val=texts.pop(i)
        new=target-(target>i)+(op["position"]=="after");texts.insert(new,val)
        off=q.end() if op["position"]=="after" else q.start()
        remainder=doc[:a]+doc[b:];off-=b-a if off>=b else 0
        edited=remainder[:off]+p.group()+remainder[off:]
    return before,texts,edited

def verify(raw,op,result,output):
    before,after,word_xml=expected(raw,op)
    assert result["kind"]=="paragraph-edit" and result["verified"] is True
    assert result["sourceSha256"]==hashlib.sha256(raw).hexdigest() and result["sourceSize"]==len(raw)
    assert result["outputSha256"]==hashlib.sha256(output).hexdigest() and result["outputSize"]==len(output)<=2*1024*1024
    assert [r["text"] for r in result["before"]]==before and [r["text"] for r in result["after"]]==after
    with zipfile.ZipFile(io.BytesIO(raw)) as z,zipfile.ZipFile(io.BytesIO(output)) as o:
        assert z.namelist()==o.namelist() and o.testzip() is None and not o.comment
        assert o.read("word/document.xml")==word_xml
        offset=0;central=0
        assert len(result["members"])==len(o.namelist())
        for name,info,member in zip(o.namelist(),o.infolist(),result["members"]):
            old,new=z.read(name),o.read(name)
            if name!="word/document.xml":assert old==new
            crc=zlib.crc32(new)&0xffffffff
            assert info.compress_type==zipfile.ZIP_STORED and info.file_size==info.compress_size==len(new) and info.CRC==crc
            assert info.header_offset==offset and info.flag_bits==0 and info.date_time==(1980,1,1,0,0,0) and not info.extra and not info.comment
            assert member==dict(name=name,size=len(new),sha256=hashlib.sha256(new).hexdigest(),crc32=f"{crc:08x}",sourceSize=len(old),sourceSha256=hashlib.sha256(old).hexdigest(),offset=offset,dataOffset=offset+30+len(name.encode()))
            offset+=30+len(name.encode())+len(new);central+=46+len(name.encode())
        assert result["centralOffset"]==offset and result["centralSize"]==central and len(output)==offset+central+22
        assert struct.unpack_from("<IHHHHIIH",output,len(output)-22)==(0x06054b50,0,0,len(o.namelist()),len(o.namelist()),central,offset,0)
        for rows,xml in ((result["before"],z.read("word/document.xml")),(result["after"],word_xml)):
            hashes=[hashlib.sha256(m.group()).hexdigest() for m in re.finditer(rb"<w:p(?:\s*/>|>.*?</w:p>)",xml,re.S)]
            assert [x["xmlSha256"] for x in rows]==hashes
    assert [p.text for p in Document(io.BytesIO(output)).paragraphs]==after
    return after

class DocxParagraphEditTests(unittest.TestCase):
    def test_exact_pins_csp_and_old_routes_unchanged(self):
        self.assertEqual((dd.EDIT_WORKER.stat().st_size,hashlib.sha256(dd.EDIT_WORKER.read_bytes()).hexdigest()),dd.EDIT_PINS[dd.EDIT_WORKER])
        self.assertIn(dd.EDIT_URL,(dd.ROOT/"web/js/docx-paragraph-edit-tools.js").read_text())
        self.assertIn("web/docx_paragraph_edit_worker.js -text",(dd.ROOT/".gitattributes").read_text())
        for route in (dd.EDIT_URL,dd.URL,dd.TEXT_URL,dd.SEARCH_URL,dd.LICENSE):
            h=Handler(route,"GET");self.assertTrue(dd.handle(h));self.assertEqual(h.status,200)
            if route==dd.EDIT_URL:
                body=h.wfile.getvalue();self.assertEqual((len(body),hashlib.sha256(body).hexdigest()),(dd.EDIT_BUNDLE_BYTES,dd.EDIT_BUNDLE_SHA))
                self.assertIn((dd.SAX_VENDOR/"LICENSE.md").read_bytes(),body);self.assertTrue(body.endswith(dd.EDIT_WORKER.read_bytes()))
                for v in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(v,h.out["Content-Security-Policy"])
        for path,method,headers,status in ((dd.EDIT_URL,"HEAD",{},200),(dd.EDIT_URL,"POST",{},405),(dd.EDIT_URL+"?source=x","GET",{},404),(dd.EDIT_URL,"GET",{"Content-Length":"1"},400),(dd.EDIT_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(dd.handle(h));self.assertEqual(h.status,status)
            if method=="HEAD":self.assertEqual(h.wfile.getvalue(),b"")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"tamper.js";raw=dd.EDIT_WORKER.read_bytes();p.write_bytes(b"X"+raw[1:])
            expected_pin=dd.EDIT_PINS[dd.EDIT_WORKER]
            with patch.object(dd,"EDIT_WORKER",p),patch.object(dd,"EDIT_PINS",{p:expected_pin}):
                h=Handler(dd.EDIT_URL);self.assertTrue(dd.handle(h));self.assertEqual(h.status,503)

    def test_actual_worker_independent_copy_and_refusal(self):
        raw=plain_fixture();cases=[]
        def add(source,op,ok=True,action="edit"):cases.append(dict(source=base64.b64encode(source).decode(),op=op,ok=ok,action=action))
        for op in (
            {"kind":"delete","index":2},{"kind":"replace","index":1,"text":"  New & <literal> தமிழ் 😀 "},
            {"kind":"insert","index":2,"position":"before","text":"insert\tblank"},{"kind":"insert","index":4,"position":"after","text":""},
            {"kind":"move","index":3,"target":1,"position":"before"},{"kind":"move","index":1,"target":4,"position":"after"},
        ):add(raw,op)
        rng=random.Random(61026)
        for i in range(64):
            lines=["  A & <tag> தமிழ் ", "", "B\tZ","😀 four","Tail"][:rng.randrange(3,6)]
            source=minimal(lines);n=len(lines);kind=("delete","replace","insert","move")[i%4]
            at=rng.randint(1,n)
            if kind=="move":
                at,target=(n,1) if i%2 else (1,n)
                op={"kind":kind,"index":at,"target":target,"position":"before" if at==n else "after"}
            elif kind=="delete":op={"kind":kind,"index":at}
            elif kind=="replace":op={"kind":kind,"index":at,"text":"  Edited & 😀 "+str(i)+"\tதமிழ் "}
            else:op={"kind":kind,"index":at,"position":"before" if i%2 else "after","text":"" if i%3==0 else "New & <empty> தமிழ்"}
            add(source,op)
        base={"kind":"delete","index":2}
        for source in (formatted_fixture(),minimal(["single"]),raw+b"trailing",b"PK\\x03\\x04bad",bytes(2097153),
                       mutate(raw,{"word/document.xml":lambda b:b.replace(b"<w:r>",b"<w:r><w:rPr><w:b/></w:rPr>",1)}),
                       mutate(raw,{"word/document.xml":lambda b:b.replace(b"<w:p>",b'<w:p w:rsidR="12345678">',1)}),
                       mutate(raw,{"word/document.xml":lambda b:b.replace(b"<w:p>",b'<w:p xmlns:q="urn:synthetic">',1)}),
                       mutate(raw,{"word/document.xml":lambda b:b.replace(b"<w:t>",b"<w:t><w:p/>",1)}),
                       minimal(["x"]*201),minimal(["x"*4097,"end"]),
                       mutate(raw,extra={"word/embedding.bin":b"synthetic inert bytes"})):
            add(source,base,False)
        # Existing reader's synthetic package/refusal fixtures remain refused.
        for name,source in list(variants(formatted_fixture()))[:18]:add(source,base,False)
        for op in ({"kind":"delete","index":99},{"kind":"delete","index":0},{"kind":"delete","index":1,"extra":True},
                   {"kind":"move","index":1,"target":2,"position":"before"},{"kind":"move","index":1,"target":1,"position":"after"},
                   {"kind":"replace","index":1,"text":"  First & தமிழ்"},{"kind":"replace","index":1,"text":"a\nb"},
                   {"kind":"replace","index":1,"text":"\ud800"},{"kind":"replace","index":1,"text":"x"*1025},
                   {"kind":"insert","index":2,"text":"unexpected","position":"sideways"},{"kind":"delete","index":1.5}):
            add(raw,op,False)
        add(raw,base,False,"extract")
        add(minimal(["first",""]),{"kind":"delete","index":1},False)
        js=r'''
const fs=require("fs"),vm=require("vm"),assert=require("assert"),crypto=require("crypto").webcrypto;
let out;const ctx={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,ReadableStream,WritableStream,TransformStream,DecompressionStream,self:{postMessage:v=>{out=v}}};
vm.createContext(ctx);vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js","utf8")+'\n;return exports.parser;})();\n'+fs.readFileSync("web/docx_device_worker.js","utf8")+'\n;\n'+fs.readFileSync("web/docx_paragraph_edit_worker.js","utf8"),ctx);
const ui={crypto,Uint8Array,Uint32Array,ArrayBuffer,DataView,TextDecoder,TextEncoder,document:{querySelector:()=>({})},window:{}};
vm.createContext(ui);
const source=fs.readFileSync("web/js/docx-paragraph-edit-tools.js","utf8");
vm.runInContext(source.replace(/\}\)\(\);\s*$/,"globalThis.__test={intent,operationOK,resultOK,proofOK,proofMatches,storedMembers,outputSpans};})();"),ui);
const t=ui.__test,hex=b=>Buffer.from(b).toString("hex");
const commands=[
["Delete paragraph 2 from this DOCX","delete"],['Replace paragraph 1 in this DOCX with "  தமிழ் & 😀 "',"replace"],
['Insert paragraph "new\\tvalue" before paragraph 2 in this DOCX',"insert"],["Move paragraph 3 after paragraph 1 in this DOCX","move"],
["இந்த DOCX கோப்பில் பத்தி 2 ஐ நீக்கு","delete"],['இந்த DOCX கோப்பில் பத்தி 1 ஐ "தமிழ்" என மாற்று',"replace"],
['இந்த DOCX கோப்பில் பத்தி 2 க்கு முன் "புதிய உரை" என்ற பத்தியை சேர்',"insert"],["இந்த DOCX கோப்பில் பத்தி 3 ஐ பத்தி 1 க்கு பின் நகர்த்து","move"]];
for(const [q,k] of commands){assert.equal(t.intent(q).kind,k,q);assert.equal(t.intent(" \n"+q+" \n").kind,k,q);}
for(const q of ["Delete page 2 from this PDF","How do I delete paragraph 2 from this DOCX?","Summarize this Word document","Delete paragraph 2 from this DOCX then upload it","Delete paragraph 2 from this DOCX\nSend it"])assert.equal(t.intent(q),null,q);
(async()=>{const cases=JSON.parse(fs.readFileSync(0,"utf8"));const answers=[];
for(const [i,c] of cases.entries()){
 let proof=null;
 if(c.action==="edit"){
  ctx.buf=Uint8Array.from(Buffer.from(c.source,"base64")).buffer;ctx.op=c.op;ctx.action="source-proof";
  out=null;await vm.runInContext('self.onmessage({data:{id:1,action,buffer:buf,operation:op}})',ctx);
  assert.equal(out?.ok,c.ok,i+":source proof:"+out?.message);
  assert.equal(out.output,undefined);assert.ok(new Uint8Array(ctx.buf).every(x=>x===0),i+":proof source wipe");
  if(c.ok){proof=out;assert.equal(t.proofOK(proof,{size:proof.sourceSize},proof.sourceSha256,c.op),true,i);}
 }
 ctx.buf=Uint8Array.from(Buffer.from(c.source,"base64")).buffer;ctx.op=c.op;ctx.action=c.action;
 out=null;await vm.runInContext('self.onmessage({data:{id:1,action,buffer:buf,operation:op}})',ctx);
 assert.equal(out?.ok,c.ok,i+":"+JSON.stringify(c.op)+":"+out?.message);
 assert.ok(new Uint8Array(ctx.buf).every(x=>x===0),i+":source wipe");
 if(!out.ok){assert.equal(out.output,undefined);answers.push(null);continue;}
 const snap={size:out.sourceSize};assert.equal(t.resultOK(out,snap,out.sourceSha256,c.op),true,i);
 assert.equal(t.proofMatches(out,proof,snap,out.sourceSha256,c.op),true,i);
 if(i===0){
  const removed={...out,before:out.before.map((m,j)=>j===c.op.index-1?{...m,text:"forged removed row"}:m)};
  const retained={...out,before:out.before.map((m,j)=>j===0?{...m,text:"forged retained row"}:m),after:out.after.map(m=>m.sourceRecord===1?{...m,text:"forged retained row"}:m)};
  for(const forged of [removed,retained]){
   assert.equal(t.resultOK(forged,snap,out.sourceSha256,c.op),true);
   assert.equal(t.proofMatches(forged,proof,snap,out.sourceSha256,c.op),false);
  }
  const forgedMember={...out,members:out.members.map(m=>m.name==="word/document.xml"?{...m,sourceSha256:"a".repeat(64)}:m)};
  assert.equal(t.resultOK(forgedMember,snap,out.sourceSha256,c.op),true);
  assert.equal(t.proofMatches(forgedMember,proof,snap,out.sourceSha256,c.op),false);
  assert.equal(t.proofMatches(out,{...proof,editedDocumentSha256:"b".repeat(64)},snap,out.sourceSha256,c.op),false);
 }
 const ms=t.storedMembers(out),doc=ms.find(x=>x.meta.name==="word/document.xml");
 for(const m of ms)assert.equal(hex(await crypto.subtle.digest("SHA-256",m.body)),m.meta.sha256);
 const spans=t.outputSpans(doc.body);assert.equal(spans.length,out.after.length);
 for(let j=0;j<spans.length;j++)assert.equal(hex(await crypto.subtle.digest("SHA-256",spans[j])),out.after[j].xmlSha256);
 if(i<6){
  assert.equal(t.resultOK({...out,after:out.after.map((m,j)=>j?m:{...m,text:"forged"})},{size:out.sourceSize},out.sourceSha256,c.op),false);
  assert.equal(t.resultOK({...out,members:out.members.map((m,j)=>j?m:{...m,sourceSha256:"0".repeat(64)})},{size:out.sourceSize},out.sourceSha256,c.op),false);
  const copy=out.output.slice(0);new Uint8Array(copy)[doc.meta.dataOffset]^=1;
  assert.throws(()=>t.storedMembers({...out,output:copy}));
 }
 answers.push({...out,output:Buffer.from(out.output).toString("base64"),sourceProof:proof});
}console.log(JSON.stringify(answers))})().catch(e=>{console.error(e);process.exit(1)});
'''
        p=subprocess.run(["node","-e",js],input=json.dumps(cases),text=True,capture_output=True,cwd=dd.ROOT,timeout=150)
        self.assertEqual(p.returncode,0,p.stderr[:5000]);results=json.loads(p.stdout)
        self.assertEqual(len(results),len(cases))
        yes=no=0
        for c,r in zip(cases,results):
            if not c["ok"]:self.assertIsNone(r);no+=1;continue
            source=base64.b64decode(c["source"]);output=base64.b64decode(r["output"]);verify(source,c["op"],r,output)
            proof=r["sourceProof"];before,_,expected_xml=expected(source,c["op"])
            self.assertEqual(proof["sourceSha256"],hashlib.sha256(source).hexdigest())
            self.assertEqual([v["text"] for v in proof["before"]],before)
            self.assertEqual(proof["before"],r["before"])
            self.assertEqual(proof["editedDocumentSha256"],hashlib.sha256(expected_xml).hexdigest())
            self.assertEqual(proof["editedDocumentSize"],len(expected_xml))
            with zipfile.ZipFile(io.BytesIO(source)) as original:
                self.assertEqual(proof["members"],[dict(name=n,size=len(original.read(n)),sha256=hashlib.sha256(original.read(n)).hexdigest()) for n in original.namelist()])
            yes+=1
        self.assertGreaterEqual(yes,70);self.assertGreaterEqual(no,35)
        print(f"Independent actual Word copy and original source-proof byte/XML/paragraph oracle: {yes} outputs, {no} refusals")
