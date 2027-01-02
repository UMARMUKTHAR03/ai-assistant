"""Actual pinned private transform worker, independent Python literal/scalar/decimal oracle."""
import base64,csv,hashlib,json,random,subprocess,tempfile,unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch
from backend import table_device as td
from tests.test_mithi_assets import Handler
from tests.test_table_dedup_device import encoded,reference

HEADER=["ID","Name","Department","Amount","Email"]
ROWS=[["001","Zoe","Sales","10.25",""],["002","Asha","Support","-2.50"," "],
      ["003","Asha","Sales","10.25","a@example.invalid"],["004","தமிழ்","Sales","0","NA"],
      ["005","😀","sales","3.000001",""],["006","Å","Sales","-0.001",""],
      ["007","A\u030a","Support","10.250000","x@y.invalid"]]
CSV=encoded(HEADER,ROWS,bom=True)
TSV=encoded(HEADER,ROWS,"tsv",ending="\n",final=False)
def filt(col,val,comp="eq"):return {"kind":"filter","column":col,"value":val,"comparison":comp}
def missing(col,comp="empty"):return {"kind":"missing","column":col,"comparison":comp}
def sort(col,mode="text",direction="asc"):return {"kind":"sort","column":col,"mode":mode,"direction":direction}
def columns(*names):return {"kind":"columns","columns":list(names)}
def rename(col,name):return {"kind":"rename","column":col,"name":name}
OPERATIONS=[filt("Department","Sales"),filt("Department","Sales","neq"),missing("Email"),missing("Email","nonempty"),
           filt("Name","Å"),filt("Name","A\u030a"),filt("Name","not found"),sort("Amount","number"),sort("Amount","number","desc"),
           sort("Name"),sort("Name","text","desc"),columns("Department","ID","Name"),rename("Amount","AED amount")]
EXPECTED_ROWS=[[2,4,5,7],[3,6,8],[2,6,7],[3,4,5,8],[7],[8],[],[3,7,5,6,2,4,8],[2,4,8,6,5,7,3],[3,4,8,2,7,5,6],[6,5,7,2,8,3,4],list(range(2,9)),list(range(2,9))]
def oracle(raw,fmt,op):
    header,rows=reference(raw,fmt);ri=list(range(len(rows)));ci=list(range(len(header)));output_header=header[:];kind=op["kind"]
    if kind=="columns":
        ci=[header.index(c) for c in op["columns"]];output_header=[header[i] for i in ci]
    elif kind=="rename":output_header[header.index(op["column"])]=op["name"]
    else:
        j=header.index(op["column"])
        if kind=="filter":ri=[i for i in ri if (rows[i][j]==op["value"])==(op["comparison"]=="eq")]
        elif kind=="missing":ri=[i for i in ri if (rows[i][j]=="")==(op["comparison"]=="empty")]
        else:ri=sorted(ri,key=lambda i:Decimal(rows[i][j]) if op["mode"]=="number" else rows[i][j],reverse=op["direction"]=="desc")
    output_rows=[[rows[i][j] for j in ci] for i in ri]
    return header,rows,[i+2 for i in ri],ci,output_header,output_rows

def verify(raw,fmt,op,value,output):
    header,rows,ri,ci,h,grid=oracle(raw,fmt,op)
    expected=encoded(h,grid,fmt,bom=True)
    assert value["kind"]=="transformed" and value["version"]==1 and value["verified"] is True and value["format"]==fmt and value["operation"]==op
    assert value["source"]["size"]==len(raw) and value["source"]["sha256"]==hashlib.sha256(raw).hexdigest() and value["source"]["rows"]==len(rows)
    assert value["source"]["bom"] == raw.startswith(b"\xef\xbb\xbf")
    assert value["header"]==header and value["sourceRows"]==rows and value["sourceCells"]==(len(rows)+1)*len(header)
    assert value["rowMap"]==ri and value["colMap"]==ci and value["outputHeader"]==h
    assert value["droppedRows"]==[i for i in range(2,len(rows)+2) if i not in ri] and value["droppedColumns"]==[i for i in range(len(header)) if i not in ci]
    assert value["emptyBefore"]==[sum(row[i]=="" for row in rows) for i in range(len(header))]
    assert value["emptyAfter"]==[sum(row[i]=="" for row in grid) for i in range(len(h))]
    assert output==expected and reference(output,fmt)==(h,grid)
    assert value["outputSize"]==len(output) and value["outputSha256"]==hashlib.sha256(output).hexdigest()
    assert value["bom"] and value["lineEnding"]=="CRLF" and value["finalNewline"]
    return ri,ci

class TransformTests(unittest.TestCase):
    def test_exact_asset_and_http_privacy(self):
        raw=td.TRANSFORM_WORKER.read_bytes()
        bundle=b"/*\n"+(td.VENDOR/"LICENSE").read_bytes()+b"\n*/\n"+(td.VENDOR/"papaparse.min.js").read_bytes()+b"\n;\n"+raw
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.TRANSFORM_PINS[td.TRANSFORM_WORKER])
        self.assertEqual((len(bundle),hashlib.sha256(bundle).hexdigest()),(td.TRANSFORM_BUNDLE_BYTES,td.TRANSFORM_BUNDLE_SHA))
        self.assertIn(td.TRANSFORM_URL,(td.ROOT/"web/js/table-transform-tools.js").read_text())
        h=Handler(td.TRANSFORM_URL);self.assertTrue(td.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),bundle)
        self.assertIn("connect-src 'none'",h.out["Content-Security-Policy"])
        self.assertIn("worker-src 'none'",h.out["Content-Security-Policy"])
        self.assertNotIn("unsafe-eval",h.out["Content-Security-Policy"])
        self.assertEqual(h.out["Cache-Control"],"public, max-age=31536000, immutable")
        for url in (td.URL,td.XLSX_URL,td.COMBINE_URL,td.CONVERT_URL,td.LINE_URL,td.DEDUP_URL):
            old=Handler(url);self.assertTrue(td.handle(old));self.assertEqual(old.status,200)
        for path,method,code in ((td.TRANSFORM_URL+"?data=synthetic","GET",404),(td.TRANSFORM_URL,"POST",405),(td.PREFIX+"transform-incorrect.js","GET",404)):
            h=Handler(path,method);td.handle(h);self.assertEqual(h.status,code)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"worker";p.write_bytes(b"X"+raw[1:])
            with patch.object(td,"TRANSFORM_WORKER",p),patch.object(td,"TRANSFORM_PINS",{p:td.TRANSFORM_PINS[td.ROOT/"web/table_transform_worker.js"]}):
                h=Handler(td.TRANSFORM_URL);td.handle(h);self.assertEqual(h.status,503)

    def test_worker_ui_exact_oracle_and_refusals(self):
        cases=[]
        def add(raw,fmt,op,ok=True,extra=None):
            cases.append(dict(raw=base64.b64encode(raw).decode(),fmt=fmt,op=op,ok=ok,extra=extra or {}))
        for fmt,raw in (("csv",CSV),("tsv",TSV)):
            for op in OPERATIONS:add(raw,fmt,op)
        # Code-point ordering differs deliberately from JS UTF-16 ordering,
        # composed/decomposed forms never normalized, quoted CRLF records.
        weird=encoded(["h","v"],[["😀","001"],["\ue000","01"],["A\u030a","line\r\nsecond"],["Å",'a,"b"'],["தமிழ்"," "]])
        add(weird,"csv",sort("h"));add(weird,"csv",sort("h","text","desc"));add(weird,"csv",columns("v","h"))
        add(b"h","csv",missing("h"));add(b"h\r\n\"\"\r\n","csv",filt("h",""));add(b"h,other\r\nx,","csv",columns("other"))
        add(encoded(["h","v"],[["a","0"],["b","-0"],["c","+0"],["d","1.000000"],["e","-999999999999.999999"]]),"csv",sort("v","number","desc"))
        rng=random.Random(827146)
        words=["A","a","Sales","sales","Tamil","தமிழ்","\U0001f600","\ue000","Å","A\u030a","001","0",""," ","a,b",'literal "quote"',"line\nsecond","line\r\nsecond","a\tb","NA"," <img> ","\u200djoined"]
        for i in range(560):
            fmt=("csv","tsv")[i%2];h=["Name","Amount","Group","Note"]
            rows=[]
            for _ in range(rng.randrange(0,25)):
                sign=rng.choice(["","-","+"]);num=sign+str(rng.randrange(0,10**6))+(f".{rng.randrange(10**6):06}" if rng.randrange(2) else "")
                rows.append([rng.choice(words),num,rng.choice(words),rng.choice(words)])
            kind=i%7
            if kind==0:op=filt("Group",rng.choice([v for v in words if "\n" not in v and "\r" not in v and "\t" not in v]),rng.choice(["eq","neq"]))
            elif kind==1:op=missing("Note",rng.choice(["empty","nonempty"]))
            elif kind==2:op=sort("Name","text",rng.choice(["asc","desc"]))
            elif kind==3:op=sort("Amount","number",rng.choice(["asc","desc"]))
            elif kind==4:op=columns(*rng.sample(h,rng.randrange(1,5)))
            elif kind==5:op=rename("Group","புதிய heading")
            else:op=filt("Name","no such value")
            add(encoded(h,rows,fmt,bom=bool(i%3),ending="\n" if i%3 else "\r\n",final=bool(i%4)),fmt,op)
        # Reject entire operation on any bad original, even discarded values.
        for raw in (b"",b"\xff",b"h,h\n1,2",b"\"\",h\na,b",b"h\na\r\nb\n",b"h\n\na",b"h\n\"unclosed",
                    b"h\n\"a\"x",b"h\na\x00",b"h\na,b",b"\xef\xbb\xbf\xef\xbb\xbfh\nx",b"h\na\r",b"=1\nsafe",
                    b"h\n\"\tfoo\"",b"h\n\" \nfoo\"",b"h\n\"\xe2\x80\x8b\xef\xbc\x9d1\"",b"h\n+001",b"h\n@x",
                    b"h\n"+b"x"*2001,b"x"*161,b"h\n"+b"a\n"*501,b"a"*524289):
            add(raw,"csv",missing("h"),False)
        add(encoded(["a","b"],[["keep","x"],["drop","=danger"]]),"csv",filt("a","keep"),False)
        add(encoded(["a","b"],[["keep","=danger"]]),"csv",columns("a"),False)
        add(encoded([f"h{i}" for i in range(41)],[]),"csv",columns("h1"),False)
        add(encoded([f"h{i}" for i in range(20)],[["x"]*20]*500),"csv",columns("h0"),False)
        for bad in ("","001","1e3","NA"," 2","+01","1234567890123","1.0000001"):
            add(encoded(["h"],[[bad]]),"csv",sort("h","number"),False)
        for op in (rename("Amount","Name"),rename("Amount",""),rename("Amount","=danger"),columns("Name","Name"),
                   columns("name"),filt("department","Sales"),dict(sort("Name"),url="https://example.invalid"),
                   {"kind":"formula","expression":"1+2"},{"kind":"columns","columns":["Name"]*41},
                   filt("Name","x"*321),filt("Name","line\nbreak")):
            add(CSV,"csv",op,False)
        add(CSV,"xlsx",OPERATIONS[0],False);add(CSV,"csv",OPERATIONS[0],False,{"action":"combine"});add(CSV,"csv",OPERATIONS[0],False,{"url":"https://example.invalid"})
        # Complete review cap may refuse, not truncate.
        large_rows=[["x"+"\t"*1999]]*261
        remaining=524288-len(encoded(["h"],large_rows))
        large_rows=large_rows+[["x"+"\t"*(remaining-5)]]
        large=encoded(["h"],large_rows)
        self.assertEqual(len(large),524288)
        add(large,"csv",missing("h"),False)
        script=r'''
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,Uint8Array,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext(fs.readFileSync('web/vendor/papaparse-5.7.2/papaparse.min.js','utf8')+'\n;\n'+fs.readFileSync('web/table_transform_worker.js','utf8'),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,document:{querySelector:()=>({})}};ui.window=ui;vm.createContext(ui);
vm.runInContext(fs.readFileSync('web/js/table-transform-tools.js','utf8').replace(/\}\)\(\);\s*$/,'window.__test={intent,resultOK,sourceGridMatches};})();'),ui);
const {intent,resultOK,sourceGridMatches}=ui.__test,selected=[{name:'selected.csv'}];
const accepted=[
['Keep rows where "Department" equals "Sales" in this CSV',{kind:'filter',column:'Department',value:'Sales',comparison:'eq'}],
['Keep rows where "A\\\"B" does not equal " x " in this TSV',{kind:'filter',column:'A"B',value:' x ',comparison:'neq'}],
['Keep rows where "Email" is nonempty in this TSV',{kind:'missing',column:'Email',comparison:'nonempty'}],
['Sort this CSV by "Name" descending as text',{kind:'sort',column:'Name',direction:'desc',mode:'text'}],
['Keep columns "ID", "Name" in this CSV',{kind:'columns',columns:['ID','Name']}],
['Rename column "Old" to "New" in this CSV',{kind:'rename',column:'Old',name:'New'}],
['இந்த CSV கோப்பில் "Department" என்பது "Sales" க்கு சமமில்லாத வரிசைகளை மட்டும் வை',{kind:'filter',column:'Department',value:'Sales',comparison:'neq'}],
['இந்த TSV கோப்பில் "Email" காலியாக இல்லாத வரிசைகளை மட்டும் வை',{kind:'missing',column:'Email',comparison:'nonempty'}],
['இந்த CSV கோப்பை "Amount" அடிப்படையில் எண்ணாக ஏறுவரிசையில் வரிசைப்படுத்து',{kind:'sort',column:'Amount',direction:'asc',mode:'number'}],
['இந்த CSV கோப்பில் "ID", "Name" என்ற நெடுவரிசைகளை மட்டும் வை',{kind:'columns',columns:['ID','Name']}],
['இந்த CSV கோப்பில் "Old" நெடுவரிசையின் பெயரை "New" என மாற்று',{kind:'rename',column:'Old',name:'New'}]
];
for(const [q,op] of accepted){const p=intent(' \n'+q+' \n',[]);assert.ok(p&&!p.invalid,q);assert.equal(JSON.stringify(p.operation),JSON.stringify(op),q);}
const notices=[];ui.showTurnStatus=(m,e)=>notices.push({m,e});
for(const q of [
'Keep rows where "Department" equals "Sales" in the attached CSV','Filter rows where Department=Sales','Sort by "Name"',
'Sort this CSV by "Name" descending as text and upload','Sort this CSV\nby "Name" ascending as text','Keep columns "ID", "ID" in this CSV',
'Keep rows where "Name" equals "bad\\nvalue" in this CSV','Sort this CSV by Name','Rename column "Old" to "=danger" in this CSV',
'Drop columns from this table','Remove empty rows from this CSV','Keep rows where "Name" equals "PDF"',
'Filter this spreadsheet by Department','Sort the data by Name','Keep only rows where Department equals Sales','Filter out rows where Name=A','Rename the column "Old" to "New"','Drop "Name" from this CSV','இந்த CSV கோப்பில் வரிசைகளை மட்டும் வை','இந்த "csv" கோப்பில் "Email" காலியாக உள்ள வரிசைகளை மட்டும் வை',
'Delete the column "Name" from this CSV','Rename header "Name" to "Full Name" in this CSV','Drop column "Name" from this CSV','Keep column "Name" in this CSV','Remove "Name" column from this CSV','Keep all rows where Department equals Sales in this CSV','இந்த CSV கோப்பில் "Name" நெடுவரிசையை நீக்கு','இந்த CSV கோப்பில் "Name" என்ற நெடுவரிசையை மட்டும் வை',
'Sort by date in this CSV','Sort by email in this CSV'
]){assert.equal(intent(q,selected)?.invalid,true,q);assert.equal(ui.routeDeviceTableTransform(q,selected),true,q);assert.equal(notices.pop().e,true);}
for(const q of ['How do I filter CSV rows?','What rows would you sort?','இந்த CSV கோப்பில் எத்தனை வரிசைகள் உள்ளன?','இந்த CSV கோப்பை எப்படி வரிசைப்படுத்து?','Sort my contacts','Sort by date in my email','Sort by date from my calendar','Sort by date from my contacts','Rename column in my SQL database','Sort this image','Analyze this table','Remove duplicate rows from this CSV','Combine these CSV files','Create a line chart of "Revenue" by "Month" from this CSV']){assert.equal(intent(q,selected),null,q);assert.equal(ui.routeDeviceTableTransform(q,selected),false,q);}
const cases=JSON.parse(fs.readFileSync(0,'utf8')),results=[];
function ab(buf){return buf.buffer.slice(buf.byteOffset,buf.byteOffset+buf.byteLength);}
(async()=>{
 for(let i=0;i<cases.length;i++){
   const c=cases[i],raw=Buffer.from(c.raw,'base64'),original=ab(raw),input=ab(raw);out.length=0;
   await ctx.self.onmessage({data:{id:1,action:'transform',format:c.fmt,buffer:input,operation:c.op,...c.extra}});
   assert.equal(out.length,1,i);const r=out[0];assert.equal(r.ok,c.ok,JSON.stringify({i,message:r.message,op:c.op,fmt:c.fmt}));
   if(!r.ok){results.push(null);continue;}
   assert.equal(r.action,'transform');const v=r.data,snap={type:c.fmt,size:raw.length},hash=v.source.sha256;
   assert.equal(resultOK(v,snap,hash,c.op),true,i);assert.equal(sourceGridMatches(original,v),true,i);
   if(i<26){
     const altered={...v,outputHeader:['fake']};assert.equal(resultOK(altered,snap,hash,c.op),false);
     const wrong={...v,source:{...v.source,sha256:'f'.repeat(64)}};assert.equal(resultOK(wrong,snap,hash,c.op),false);
     if(v.sourceRows.length){
       const alteredRows=v.sourceRows.map(row=>row.slice());alteredRows[0][0]+='x';
       assert.equal(sourceGridMatches(original,{...v,sourceRows:alteredRows}),false);
     }
     if(v.rowMap.length)assert.equal(resultOK({...v,rowMap:[...v.rowMap,999]},snap,hash,c.op),false);
     if(v.colMap.length)assert.equal(resultOK({...v,colMap:[...v.colMap,999]},snap,hash,c.op),false);
     const changed=v.output.slice(0);new Uint8Array(changed)[changed.byteLength-1]^=1;assert.equal(resultOK({...v,output:changed},snap,hash,c.op),false);
   }
   const meta={...v};delete meta.output;
   results.push({meta,output:Buffer.from(v.output).toString('base64')});
 }
 console.log(JSON.stringify(results));
})().catch(e=>{console.error(e);process.exit(1)});
'''
        run=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,capture_output=True,timeout=120)
        self.assertEqual(run.returncode,0,run.stderr[:5000]);results=json.loads(run.stdout);self.assertEqual(len(results),len(cases))
        successes=0
        for n,(case,result) in enumerate(zip(cases,results)):
            if not case["ok"]:self.assertIsNone(result);continue
            raw=base64.b64decode(case["raw"]);output=base64.b64decode(result["output"])
            with self.subTest(index=n,op=case["op"]):
                ri,ci=verify(raw,case["fmt"],case["op"],result["meta"],output)
                if n<26:self.assertEqual(ri,EXPECTED_ROWS[n%13])
            successes+=1
        self.assertGreaterEqual(successes,560)
        print("Exact independent transformation oracle cases:",successes,"refusals:",len(cases)-successes)
