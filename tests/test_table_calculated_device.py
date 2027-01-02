"""Exact new calculated column: independent Decimal, CSV and UI/worker proof."""
import base64,csv,hashlib,json,random,re,subprocess,tempfile,unittest
from decimal import Decimal,localcontext
from pathlib import Path
from unittest.mock import patch

from backend import table_device as td
from tests.test_mithi_assets import Handler
from tests.test_table_dedup_device import encoded,reference

HEADER=["ID","Name","Income","Expense","Note"]
ROWS=[
    ["001","தமிழ்","10.250000","-2.250000",""],
    ["002","Å","+0.000001","0.000002","leading zero ID"],
    ["003","Å","-0","0.000000"," "],
    ["004","😀","-12.500000","+2.5",'quoted "value"'],
    ["005","A, B","999999999999.999999","0","line\nsecond"],
    ["006","Name","-999999999999.999999","0","line\r\nsecond"],
    ["007","Repeat","+5.00","-3.000000","001"],
    ["008","Repeat","+5.00","-3.000000","001"],
    ["009","Name","1.234567","1.234567","NA"],
    ["010","Name","0.000000","-0.000001",""],
    ["011","Name","+0","0.000001","<img>"],
    ["012","Name","11.0","-22",""],
]
CSV=encoded(HEADER,ROWS,bom=True)
TSV=encoded(HEADER,ROWS,"tsv",ending="\n",final=False)
EN_ADD='Add calculated column "Total" as "Income" plus "Expense" in this CSV'
EN_SUB='Add calculated column "Net" as "Income" minus "Expense" in this CSV'
TA_ADD='இந்த TSV கோப்பில் "மொத்தம்" என்ற புதிய நெடுவரிசையை "Income" கூட்டல் "Expense" என கணக்கிட்டு சேர்'
TA_SUB='இந்த TSV கோப்பில் "நிகர" என்ற புதிய நெடுவரிசையை "Income" கழித்தல் "Expense" என கணக்கிட்டு சேர்'
PLAIN=re.compile(r"[+-]?(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,6})?\Z")

def calculate(name,left="Income",right="Expense",operator="add"):
    return {"kind":"calculate","name":name,"left":left,"right":right,"operator":operator}

def oracle(raw,fmt,op):
    header,rows=reference(raw,fmt);left=header.index(op["left"]);right=header.index(op["right"])
    assert op["name"] not in header and len(header)<40 and (len(rows)+1)*(len(header)+1)<=10000
    grid=[]
    with localcontext() as ctx:
        ctx.prec=40
        for row in rows:
            a,b=row[left],row[right]
            assert PLAIN.fullmatch(a) and PLAIN.fullmatch(b)
            v=Decimal(a)+Decimal(b) if op["operator"]=="add" else Decimal(a)-Decimal(b)
            assert abs(v)<=Decimal("999999999999.999999")
            if v==0:text="0"
            else:
                text=format(v,"f")
                if "." in text:text=text.rstrip("0").rstrip(".")
            assert PLAIN.fullmatch(text)
            grid.append([*row,text])
    return header,rows,list(range(2,len(rows)+2)),list(range(len(header))),[*header,op["name"]],grid

def verify(raw,fmt,op,value,output):
    h,rows,ri,ci,oh,grid=oracle(raw,fmt,op)
    assert value["version"]==2 and value["kind"]=="transformed" and value["verified"] is True and value["format"]==fmt and value["operation"]==op
    assert value["source"]["size"]==len(raw) and value["source"]["sha256"]==hashlib.sha256(raw).hexdigest() and value["source"]["rows"]==len(rows)
    assert value["source"]["bom"]==raw.startswith(b"\xef\xbb\xbf")
    assert value["header"]==h and value["sourceRows"]==rows and value["sourceCells"]==(len(rows)+1)*len(h)
    assert value["rowMap"]==ri and value["colMap"]==ci and value["outputHeader"]==oh and not value["droppedRows"] and not value["droppedColumns"]
    assert value["derivedColumn"]=={"name":op["name"],"operator":op["operator"],"leftSourceColumn":h.index(op["left"])+1,"rightSourceColumn":h.index(op["right"])+1,"outputColumn":len(oh)}
    assert value["emptyBefore"]==[sum(row[i]=="" for row in rows) for i in range(len(h))]
    assert value["emptyAfter"]==[sum(row[i]=="" for row in grid) for i in range(len(oh))]
    expected=encoded(oh,grid,fmt,bom=True)
    assert output==expected and reference(output,fmt)==(oh,grid)
    assert value["outputSize"]==len(output) and value["outputSha256"]==hashlib.sha256(output).hexdigest()
    assert value["bom"] and value["lineEnding"]=="CRLF" and value["finalNewline"]
    return ri,ci

class CalculatedTests(unittest.TestCase):
    def test_both_immutable_assets_and_privacy(self):
        v1=td.TRANSFORM_WORKER.read_bytes();raw=td.CALCULATED_WORKER.read_bytes()
        # The exact deployed v1 bytes remain available. Its strict common
        # lexical parser, safety checks, serializer and literal validators
        # are reused byte-for-byte, except the first explanatory comment.
        self.assertEqual(hashlib.sha256(v1).hexdigest(),"532a2204f108b2a73213e4274f63f85ccc495542759f197173d7632b9b30309a")
        self.assertEqual(v1[v1.index(b'(()=>{'):v1.index(b'function validateOperation(op)')],raw[raw.index(b'(()=>{'):raw.index(b'function validateOperation(op)')])
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.CALCULATED_PINS[td.CALCULATED_WORKER])
        prefix=b"/*\n"+(td.VENDOR/"LICENSE").read_bytes()+b"\n*/\n"+(td.VENDOR/"papaparse.min.js").read_bytes()+b"\n;\n"
        bundle=prefix+raw
        self.assertEqual((len(bundle),hashlib.sha256(bundle).hexdigest()),(td.CALCULATED_BUNDLE_BYTES,td.CALCULATED_BUNDLE_SHA))
        self.assertIn(td.CALCULATED_URL,(td.ROOT/"web/js/table-transform-tools.js").read_text())
        old=Handler(td.TRANSFORM_URL);self.assertTrue(td.handle(old));self.assertEqual(old.status,200);self.assertEqual(old.wfile.getvalue(),prefix+v1)
        for path,method,code in ((td.CALCULATED_URL,"GET",200),(td.CALCULATED_URL,"HEAD",200),(td.CALCULATED_URL,"POST",405),
                (td.CALCULATED_URL+"?source=synthetic","GET",404),(td.PREFIX+"transform-calculated-invalid.js","GET",404)):
            h=Handler(path,method);self.assertTrue(td.handle(h));self.assertEqual(h.status,code)
            if method=="GET" and code==200:
                self.assertEqual(h.wfile.getvalue(),bundle)
                self.assertIn("connect-src 'none'",h.out["Content-Security-Policy"]);self.assertIn("worker-src 'none'",h.out["Content-Security-Policy"])
                self.assertNotIn("unsafe-eval",h.out["Content-Security-Policy"]);self.assertEqual(h.out["Cache-Control"],"public, max-age=31536000, immutable")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"worker";p.write_bytes(b"X"+raw[1:])
            with patch.object(td,"CALCULATED_WORKER",p),patch.object(td,"CALCULATED_PINS",{p:td.CALCULATED_PINS[td.ROOT/"web/table_calculated_worker.js"]}):
                h=Handler(td.CALCULATED_URL);td.handle(h);self.assertEqual(h.status,503)

    def test_exact_independent_decimal_worker_and_main(self):
        cases=[]
        def add(raw,fmt,op,ok=True,extra=None):cases.append({"raw":base64.b64encode(raw).decode(),"fmt":fmt,"op":op,"ok":ok,"extra":extra or {}})
        for fmt,raw in (("csv",CSV),("tsv",TSV)):
            for operator in ("add","subtract"):add(raw,fmt,calculate("新しい நிகர",operator=operator))
            add(raw,fmt,calculate("Zero","Income","Income","subtract"))
            add(encoded(HEADER,[],fmt),fmt,calculate("Header only"))
        add(encoded(["a","b"],[["1","2"],["-1","-2"],["+0","-0"]]),"csv",calculate("c","a","b","add"))
        # Exact output size ceiling (39 original columns + one,250 total records).
        h=["a","b",*[f"h{i}" for i in range(37)]]
        add(encoded(h,[["1","2",*["001"]*37]]*249),"csv",calculate("c","a","b"))
        rng=random.Random(1160956)
        words=["தமிழ்","😀","Å","A\u030a","001"," ","NA","",'<img>','a,"b"', "line\nsecond","line\r\nsecond","a\tb"]
        for i in range(560):
            fmt=("csv","tsv")[i%2]
            rows=[]
            for j in range(rng.randrange(0,25)):
                def num():
                    sign=rng.choice(["","-","+"]);integer=str(rng.randrange(0,10**10))
                    return sign+integer+(f".{rng.randrange(10**6):06}"[:1+rng.randrange(1,7)] if rng.randrange(2) else "")
                rows.append([f"{j:03d}",rng.choice(words),num(),num(),rng.choice(words)])
            op=calculate("கணக்கு" if i%3 else "Result",operator=("add","subtract")[i%2])
            if i%17==0:op=calculate("Zero","Income","Income","subtract")
            add(encoded(HEADER,rows,fmt,bom=bool(i%3),ending="\r\n" if i%4 else "\n",final=bool(i%5)),fmt,op)
        def pair(a,b):return encoded(["a","b","keep"],[[a,b,"001"]])
        for bad in ("","NA","001","1e3"," 2","2 ","1,000","1.0000001","1234567890123","12.","-.5","+01","௧","=2","@x","1\n","1\r\n","1\u2028"):
            for a,b in ((bad,"1"),("1",bad)):add(pair(a,b),"csv",calculate("c","a","b"),False)
        for a,b,operator in (("999999999999.999999","0.000001","add"),("-999999999999.999999","-0.000001","add"),
                ("999999999999.999999","-0.000001","subtract"),("-999999999999.999999","0.000001","subtract")):
            add(pair(a,b),"csv",calculate("c","a","b",operator),False)
        for op in (calculate("a","a","b"),calculate("c","A","b"),calculate("c","a","missing"),calculate("=bad","a","b"),
                   calculate(" ","a","b"),calculate("new\nheading","a","b"),calculate("c","a","b","multiply"),dict(calculate("c","a","b"),formula="a*b"),{"kind":"sort","column":"a","direction":"asc","mode":"number"}):
            add(pair("1","1"),"csv",op,False)
        for raw in (b"",b"\xff",b"a,b\na",b"a,b\n1,2\n\n",b"a,a\n1,2",b'a,b\n"1,2',b"a,b\n1,2\r\n3,4\n"):
            add(raw,"csv",calculate("c","a","b"),False)
        add(encoded(["a","b","unused"],[["1","2","=danger"]]),"csv",calculate("c","a","b"),False)
        add(encoded(["a","b","unused"],[["1","2","\tdata"]]),"csv",calculate("c","a","b"),False)
        add(encoded(["a","b",*[f"h{i}" for i in range(38)]],[]),"csv",calculate("c","a","b"),False)
        add(encoded(h,[["1","2",*["001"]*37]]*250),"csv",calculate("c","a","b"),False)
        add(pair("1","2"),"xlsx",calculate("c","a","b"),False)
        add(pair("1","2"),"csv",calculate("c","a","b"),False,{"action":"calculate"})
        add(pair("1","2"),"csv",calculate("c","a","b"),False,{"url":"https://example.invalid"})
        # Complete review size cap, original under 512 KiB. High literal
        # control escaping increases JSON review size; do not clip.
        big=[]
        pack=lambda rows:encoded(["a","b","note"],rows,ending="\n",quoting=csv.QUOTE_MINIMAL)
        while len(pack(big))+2005<=524288:big.append(["1","2","x"+"\t"*1999])
        remaining=524288-len(pack(big))
        if remaining>=6:big.append(["1","2","x"+"\t"*(remaining-6)])
        large=pack(big);self.assertEqual(len(large),524288)
        # This exact complete review exceeds the cap even before metadata.
        self.assertGreater(len(json.dumps(big,ensure_ascii=False,separators=(",",":")).encode()),1048576)
        add(large,"csv",calculate("c","a","b"),False)
        script=r"""
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,Uint8Array,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext(fs.readFileSync('web/vendor/papaparse-5.7.2/papaparse.min.js','utf8')+'\n;\n'+fs.readFileSync('web/table_calculated_worker.js','utf8'),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,document:{querySelector:()=>({})}};ui.window=ui;vm.createContext(ui);
vm.runInContext(fs.readFileSync('web/js/table-transform-tools.js','utf8').replace(/\}\)\(\);\s*$/,'window.__test={intent,resultOK,sourceGridMatches};})();'),ui);
const {intent,resultOK,sourceGridMatches}=ui.__test,sel=[{name:'selected.csv'}];
const accepted=[
['Add calculated column "Total" as "Income" plus "Expense" in this CSV','csv','Total','add'],
['Add calculated column "Net" as "Income" minus "Expense" in this TSV','tsv','Net','subtract'],
['இந்த TSV கோப்பில் "மொத்தம்" என்ற புதிய நெடுவரிசையை "Income" கூட்டல் "Expense" என கணக்கிட்டு சேர்','tsv','மொத்தம்','add'],
['இந்த CSV கோப்பில் "நிகர" என்ற புதிய நெடுவரிசையை "Income" கழித்தல் "Expense" என கணக்கிட்டு சேர்','csv','நிகர','subtract']];
for(const [q,type,name,operator] of accepted){const p=intent(' \n'+q+' \n',[]);assert.equal(p?.invalid,undefined,q);assert.equal(p?.type,type,q);assert.deepEqual(JSON.parse(JSON.stringify(p?.operation)),{kind:'calculate',name,left:'Income',right:'Expense',operator});}
const notices=[];ui.showTurnStatus=(m,e)=>notices.push({m,e});
for(const q of [
'Add calculated column "Net" as "Income" times "Expense" in this CSV','Add calculated column "Net" as "Income" plus 3 in this CSV',
'Add calculated column "Net" as "Income" plus "Expense" in the attached CSV','Add calculated column "Net" as "Income" minus "Expense" in this CSV then send',
'Add new column "Net" in this CSV','Add "Net" column to this CSV','Set existing column "Income" in this CSV','Create formula column in this spreadsheet',
'Add calculated column "Net" as "Income" plus "Expense" in this XLSX','Add calculated column "Net" as "Income" plus "Expense" in this CSV\nthen upload',
'இந்த CSV கோப்பில் "நிகர" என்ற புதிய நெடுவரிசையை "Income" பெருக்கல் "Expense" என கணக்கிட்டு சேர்',
'இந்த XLSX கோப்பில் "நிகர" என்ற புதிய நெடுவரிசையை "Income" கழித்தல் "Expense" என கணக்கிட்டு சேர்',
'Add calculated column "Net" as "Income" plus "Expense" in this CSV and my database',
'Append calculated column "Net" as "Income" minus "Expense" in this CSV','Add a calculated field "Net" in this CSV','Generate calculated column "Net" from this CSV',
'இந்த CSV கோப்பில் கணக்கிடப்பட்ட நெடுவரிசையை சேர்',
'Add a total column "Total" in this CSV','Calculate the sum of "A" and "B" in a new column in this CSV','Add a sum column in this CSV',
'Add a difference column in this CSV','Compute a total column in this CSV',
'இந்த CSV கோப்பில் "A" மற்றும் "B" கூட்டி "Total" என்ற நெடுவரிசையை சேர்',
'Add a total column in this CSV then add columns to the website table']){

 assert.equal(intent(q,sel)?.invalid,true,q);assert.equal(ui.routeDeviceTableTransform(q,sel),true,q);assert.equal(notices.pop()?.e,true);}
for(const q of ['How do I add a calculated column in CSV?','Add a column to my SQL database','Create a column in my website','Add a column to my presentation','Add a field to my form','Add a calculated field to my SQL database','Generate a calculated field in my website','Add a column to a PowerPoint slide','Add columns to the website table','Create a chart of total column from this CSV','Add a field named "this CSV" to my website',
'Analyze this table','Remove duplicate rows from this CSV','Create a line chart of "Revenue" by "Month" from this CSV','Create a bar chart from this table',
'How to calculate the difference?','இந்த CSV கோப்பில் புதிய நெடுவரிசையை எப்படி சேர்ப்பது?']){
 assert.equal(intent(q,sel),null,q);assert.equal(ui.routeDeviceTableTransform(q,sel),false,q);}
assert.equal(intent('Sort this CSV by "Income" ascending as number',sel)?.operation.kind,'sort');
const cases=JSON.parse(fs.readFileSync(0,'utf8')),results=[];
const ab=b=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);
(async()=>{
 for(let i=0;i<cases.length;i++){
   const c=cases[i],raw=Buffer.from(c.raw,'base64'),original=ab(raw),input=ab(raw);out.length=0;
   await ctx.self.onmessage({data:{id:1,action:'transform',format:c.fmt,buffer:input,operation:c.op,...c.extra}});
   assert.equal(out.length,1,i);const r=out[0];assert.equal(r.ok,c.ok,JSON.stringify({i,message:r.message,op:c.op,fmt:c.fmt}));
   if(!r.ok){results.push(null);continue;}
   assert.equal(r.action,'transform');const v=r.data,snap={type:c.fmt,size:raw.length},hash=v.source.sha256;
   assert.equal(resultOK(v,snap,hash,c.op),true,i);assert.equal(sourceGridMatches(original,v),true,i);
   if(i<10){
     assert.equal(resultOK({...v,version:1},snap,hash,c.op),false);
     assert.equal(resultOK({...v,derivedColumn:{...v.derivedColumn,outputColumn:1}},snap,hash,c.op),false);
     assert.equal(resultOK({...v,derivedColumn:{...v.derivedColumn,leftSourceColumn:999}},snap,hash,c.op),false);
     assert.equal(resultOK({...v,outputHeader:['fake']},snap,hash,c.op),false);
     assert.equal(resultOK({...v,colMap:[...v.colMap,0]},snap,hash,c.op),false);
     if(v.sourceRows.length){
       const changed=v.sourceRows.map(row=>row.slice());changed[0][0]+='x';
       assert.equal(sourceGridMatches(original,{...v,sourceRows:changed}),false);
       const t=new TextDecoder('utf-8',{ignoreBOM:true}).decode(v.output),z=t.lastIndexOf('"');
       const fake=new TextEncoder().encode(t.slice(0,z-1)+(t[z-1]==='8'?'7':'8')+t.slice(z));
       if(fake.byteLength===v.outputSize)assert.equal(resultOK({...v,output:fake.buffer},snap,hash,c.op),false);
     }
   }
   const meta={...v};delete meta.output;results.push({meta,output:Buffer.from(v.output).toString('base64')});
 }
 console.log(JSON.stringify(results));
})().catch(e=>{console.error(e);process.exit(1)});
"""
        run=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,capture_output=True,timeout=120)
        self.assertEqual(run.returncode,0,run.stderr[:5000]);results=json.loads(run.stdout);self.assertEqual(len(results),len(cases))
        successes=0
        for n,(case,result) in enumerate(zip(cases,results)):
            if not case["ok"]:self.assertIsNone(result);continue
            with self.subTest(index=n,op=case["op"]):
                verify(base64.b64decode(case["raw"]),case["fmt"],case["op"],result["meta"],base64.b64decode(result["output"]))
            successes+=1
        self.assertGreaterEqual(successes,560)
        print("Independent calculated-column decimal oracle cases:",successes,"refusals:",len(cases)-successes)
