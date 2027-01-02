"""Complete exact grouped table output, independent Python CSV/Decimal oracle."""
import base64,hashlib,json,random,subprocess,unittest
from decimal import Decimal
from unittest.mock import patch
from backend import table_device as td
from tests.test_mithi_assets import Handler
from tests.test_table_dedup_device import encoded,reference

HEADER=["Department","Region","Amount","Note"]
ROWS=[["Sales","North","10.25","001"],["Support","North","-2.50"," leading "],
      ["Sales","South","10.25","line\nsecond"],["Sales","North","0","quoted \"word\""],
      ["sales","North","3.000001",""],["Sales","South","-0.001","001"],
      ["Support","North","10.250000","line\r\nsecond"],["தமிழ்","😀","","no numeric"],
      ["","North","","empty key"],[" ","North","1.20","space key"],["Å","North","-1","a"],
      ["A\u030a","North","1","b"],["a,b","East","3.5",""],["x\"y","East","+2.50",""],
      ["line\r\nsecond","East","",""],["Sales","North","","missing"],["Sales","South","-0","zero"],
      *[[f"Group {i:02d}","East",str(i),"stable"] for i in range(16)]]
CSV=encoded(HEADER,ROWS,bom=True)
TSV=encoded(HEADER,ROWS,"tsv",ending="\n",final=False)
EN='Group this CSV by "Department" and summarize "Amount"'
TWO='Group this CSV by "Department", "Region" and summarize "Amount"'
TA='இந்த TSV கோப்பை "Department", "Region" அடிப்படையில் குழுவாக்கி "Amount" மதிப்பை தொகுத்து கணக்கிடு'
AGG=["Row count","Valid count","Missing count","Sum","Min","Max"]
def op(*keys,value="Amount"):return {"keys":list(keys),"value":value}
def canonical(x):
    if x is None:return None
    if x==0:return "0"
    s=format(x,"f");return s.rstrip("0").rstrip(".") if "." in s else s
def oracle(raw,fmt,operation):
    header,rows=reference(raw,fmt);ks=[header.index(k) for k in operation["keys"]];col=header.index(operation["value"]);grouped={}
    for i,row in enumerate(rows,2):
        key=tuple(row[k] for k in ks);grouped.setdefault(key,[]).append((i,row[col]))
    groups=[]
    for key,entries in grouped.items():
        values=[Decimal(s) for _,s in entries if s!=""]
        groups.append(dict(key=list(key),records=[n for n,_ in entries],count=len(entries),valid=len(values),missing=len(entries)-len(values),
            sum=canonical(sum(values,Decimal(0))) if values else None,min=canonical(min(values)) if values else None,max=canonical(max(values)) if values else None))
    grid=[[ *g["key"],str(g["count"]),str(g["valid"]),str(g["missing"]),g["sum"] or "",g["min"] or "",g["max"] or ""] for g in groups]
    return header,rows,groups,operation["keys"]+AGG,grid
def verify(raw,fmt,operation,v,output):
    header,rows,groups,h,grid=oracle(raw,fmt,operation)
    assert v["version"]==1 and v["kind"]=="group-summary" and v["verified"] is True and v["format"]==fmt and v["operation"]==operation
    assert v["source"]["size"]==len(raw) and v["source"]["sha256"]==hashlib.sha256(raw).hexdigest() and v["source"]["rows"]==len(rows)
    assert v["source"]["bom"]==raw.startswith(b"\xef\xbb\xbf") and v["header"]==header and v["sourceRows"]==rows and v["sourceCells"]==(len(rows)+1)*len(header)
    assert v["groups"]==groups and sorted(n for g in groups for n in g["records"])==list(range(2,len(rows)+2))
    assert v["outputHeader"]==h and output==encoded(h,grid,fmt,bom=True) and reference(output,fmt)==(h,grid)
    assert v["outputSize"]==len(output) and v["outputSha256"]==hashlib.sha256(output).hexdigest() and v["bom"] and v["lineEnding"]=="CRLF" and v["finalNewline"]
    return groups
class GroupTests(unittest.TestCase):
    def test_exact_asset_and_http_scope(self):
        raw=td.GROUP_WORKER.read_bytes()
        bundle=b"/*\n"+(td.VENDOR/"LICENSE").read_bytes()+b"\n*/\n"+(td.VENDOR/"papaparse.min.js").read_bytes()+b"\n;\n"+raw
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.GROUP_PINS[td.GROUP_WORKER])
        self.assertEqual((len(bundle),hashlib.sha256(bundle).hexdigest()),(td.GROUP_BUNDLE_BYTES,td.GROUP_BUNDLE_SHA))
        self.assertIn(td.GROUP_URL,(td.ROOT/"web/js/table-group-tools.js").read_text())
        self.assertIn("web/table_group_worker.js -text",(td.ROOT/".gitattributes").read_text().splitlines())
        h=Handler(td.GROUP_URL);self.assertTrue(td.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),bundle)
        for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
        self.assertEqual(h.out["Cache-Control"],"public, max-age=31536000, immutable")
        for url in (td.URL,td.XLSX_URL,td.COMBINE_URL,td.CONVERT_URL,td.LINE_URL,td.DEDUP_URL,td.TRANSFORM_URL,td.CALCULATED_URL,td.JOIN_URL,td.XLSX_CSV_URL,td.XLSX_CELL_URL):
            old=Handler(url);self.assertTrue(td.handle(old));self.assertEqual(old.status,200)
        for path,method,headers,code in ((td.GROUP_URL+"?source=fixture","GET",{},404),(td.GROUP_URL,"POST",{},405),(td.GROUP_URL,"HEAD",{},200),(td.GROUP_URL,"GET",{"Content-Length":"1"},400),(td.GROUP_URL,"GET",{"Origin":"https://unrelated.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(td.handle(h));self.assertEqual(h.status,code)
        with patch.object(td,"GROUP_BUNDLE_SHA","0"*64):
            h=Handler(td.GROUP_URL);self.assertTrue(td.handle(h));self.assertEqual(h.status,503)
            old=Handler(td.TRANSFORM_URL);self.assertTrue(td.handle(old));self.assertEqual(old.status,200)
    def test_complete_exact_groups_and_refusals(self):
        cases=[]
        def add(raw,fmt,operation,ok=True,extra=None):cases.append(dict(raw=base64.b64encode(raw).decode(),fmt=fmt,op=operation,ok=ok,extra=extra or {}))
        for fmt,raw in (("csv",CSV),("tsv",TSV)):
            for operation in (op("Department"),op("Department","Region"),op("Region","Department")):add(raw,fmt,operation)
        add(encoded(HEADER,[]),"csv",op("Department"))
        add(encoded(HEADER,[["A","M","",""],["A","M","",""]]),"csv",op("Department","Region"))
        add(encoded(HEADER,[[str(i),"M","-0",""] for i in range(500)]),"csv",op("Department"))
        add(encoded(HEADER,[["A","M","999999999999.999999",""],["A","M","-999999999999.999999",""]]),"csv",op("Department"))
        rng=random.Random(70102)
        words=["A","a","Sales","sales","தமிழ்","😀","Å","A\u030a","001",""," ","a,b",'literal "quote"',"line\nsecond","line\r\nsecond","a\tb","NA"," <img> ","\u200djoined"]
        for i in range(520):
            fmt=("csv","tsv")[i%2];rows=[]
            for _ in range(rng.randrange(0,35)):
                num=rng.choice(["","-","+"])+str(rng.randrange(0,10**7))+(f".{rng.randrange(10**6):06}" if rng.randrange(2) else "")
                if rng.randrange(5)==0:num=""
                rows.append([rng.choice(words),rng.choice(words),num,rng.choice(words)])
            operation=rng.choice([op("Department"),op("Department","Region"),op("Region","Department"),op("Note")])
            add(encoded(HEADER,rows,fmt,bom=bool(i%3),ending="\n" if i%3 else "\r\n",final=bool(i%4)),fmt,operation)
        for raw in (b"",b"\xff",b"h,h\n1,2",b"\"\"",b"h\na\r\nb\n",b"h\n\na",b"h\n\"unclosed",b"h\n\"a\"x",b"h\na\x00",b"h\na,b",b"\xef\xbb\xbf\xef\xbb\xbfh\nx",b"h\na\r",b"=1\nsafe",b"h\n\"\tfoo\"",b"h\n\" \nfoo\"",b"h\n+001",b"h\n@x",b"h\n"+b"x"*2001,b"x"*161,b"h\n"+b"a\n"*501,b"a"*524289):
            add(raw,"csv",op("Department"),False)
        for invalid in ("001","1e3","NA"," 2","+01","1234567890123","1.0000001"," ","$3","2 "):
            add(encoded(HEADER,[["A","M",invalid,""]]),"csv",op("Department"),False)
        add(encoded(HEADER,[["A","M","1","=formula-like"]]),"csv",op("Department"),False)
        add(encoded(HEADER,[["A","M","999999999999.999999",""],["A","M","1",""]]),"csv",op("Department"),False)
        add(encoded(HEADER,[["A","M","-999999999999.999999",""],["A","M","-1",""]]),"csv",op("Department"),False)
        for operation in (op("department"),op("Department","Department"),op("Amount"),op("Row count"),op(),op("Department","Region","Note"),dict(op("Department"),extra=True)):
            add(CSV,"csv",operation,False)
        add(CSV,"xlsx",op("Department"),False);add(CSV,"csv",op("Department"),False,{"action":"transform"});add(CSV,"csv",op("Department"),False,{"extra":True})
        add(encoded([f"h{i}" for i in range(41)],[]),"csv",op("h0",value="h1"),False)
        add(encoded([f"h{i}" for i in range(20)],[["1"]*20]*500),"csv",op("h0",value="h1"),False)
        script=r'''
const fs=require("fs"),vm=require("vm"),assert=require("node:assert/strict"),crypto=require("node:crypto").webcrypto;
let out=[];const ctx={TextEncoder,TextDecoder,Uint8Array,ArrayBuffer,DataView,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/vendor/papaparse-5.7.2/papaparse.min.js","utf8")+"\n;\n"+fs.readFileSync("web/table_group_worker.js","utf8"),ctx);
const ui={TextEncoder,TextDecoder,Uint8Array,ArrayBuffer,DataView,crypto,document:{querySelector:()=>({})},window:{}};vm.createContext(ui);
vm.runInContext(fs.readFileSync("web/js/table-group-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={intent,resultOK,sourceGridMatches};})();"),ui);
const {intent,resultOK,sourceGridMatches}=ui.__test,selected=[{name:"source.csv"}];
const fallback={window:{}};vm.createContext(fallback);vm.runInContext(fs.readFileSync("web/js/private-file-intent.js","utf8"),fallback);
for(const q of [__EN__,__TWO__,__TA__]){
 for(const names of [["source.csv"],["wrong.pdf"],["source.tsv"]]){assert.equal(fallback.window.privateFileGroupSummaryRequest(q,names),true,q);assert.equal(fallback.window.privateFileMustHold(q,names),true,q);}
 assert.equal(fallback.window.privateFileGroupSummaryRequest(q,[]),false,q);
}
for(const q of ['How do I group CSV rows?','Summarize this CSV','Group my contacts by city','Analyze this table'])assert.equal(fallback.window.privateFileGroupSummaryRequest(q,["source.csv"]),false,q);

for(const [q,keys] of [[__EN__,["Department"]],[__TWO__,["Department","Region"]],[__TA__,["Department","Region"]]]){const v=intent(" \n"+q+" \n",selected);assert(v&&!v.invalid,q);assert.equal(JSON.stringify(v.operation),JSON.stringify({keys,value:"Amount"}));}
for(const q of ['Group this CSV by Department and summarize Amount','Group this CSV by "Department", "Department" and summarize "Amount"','Group this CSV by "Amount" and summarize "Amount"','Group this CSV by "Department" and summarize "Amount", then create a chart','Group rows by Department','Summarize this CSV by Department','இந்த CSV கோப்பை குழுவாக்கி தொகுத்து கணக்கிடு'])assert.equal(intent(q,selected)?.invalid,true,q);
for(const q of ['How do I group CSV rows?','Summarize this CSV','Analyze this table','Group my contacts by city','Sort this CSV by "Department" ascending as text','Remove duplicate rows from this CSV','Create a line chart of "Amount" by "Department" from this CSV'])assert.equal(intent(q,selected),null,q);
const ab=b=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),cases=JSON.parse(fs.readFileSync(0,"utf8")),results=[];
(async()=>{for(let i=0;i<cases.length;i++){const c=cases[i],raw=Buffer.from(c.raw,"base64"),original=ab(raw),input=ab(raw);out=[];
 await ctx.onmessage({data:{id:1,action:"group-summary",format:c.fmt,buffer:input,operation:c.op,...c.extra}});
 assert(new Uint8Array(input).every(x=>x===0));assert.equal(out.length,1,i);const r=out[0];assert.equal(r.ok,c.ok,JSON.stringify({i,message:r.message,op:c.op}));
 if(!r.ok){results.push(null);continue;}
 const v=r.data,s={type:c.fmt,size:raw.length},hash=Buffer.from(await crypto.subtle.digest("SHA-256",raw)).toString("hex");
 assert(resultOK(v,s,hash,c.op),i);assert(sourceGridMatches(original,v),i);
 if(i<6){const alter=JSON.parse(JSON.stringify({...v,output:undefined}));alter.output=v.output;
  alter.groups[0].sum="999";assert(!resultOK(alter,s,hash,c.op));alter.groups[0].sum=v.groups[0].sum;alter.groups[0].records[0]=999;assert(!resultOK(alter,s,hash,c.op));delete alter.groups[0].records[0];assert(!resultOK(alter,s,hash,c.op));
  const wrong=JSON.parse(JSON.stringify({...v,output:undefined}));wrong.sourceRows[0][3]="changed";assert(!sourceGridMatches(original,wrong));
 }
 const meta={...v};delete meta.output;results.push({meta,output:Buffer.from(v.output).toString("base64")});}
 console.log(JSON.stringify(results));})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN)).replace("__TWO__",json.dumps(TWO)).replace("__TA__",json.dumps(TA))
        run=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,capture_output=True,cwd=td.ROOT,timeout=180)
        self.assertEqual(run.returncode,0,run.stderr[:4000]);results=json.loads(run.stdout);self.assertEqual(len(results),len(cases));yes=no=0
        for c,r in zip(cases,results):
            if not c["ok"]:self.assertIsNone(r);no+=1;continue
            verify(base64.b64decode(c["raw"]),c["fmt"],c["op"],r["meta"],base64.b64decode(r["output"]));yes+=1
        self.assertEqual(yes,530);self.assertEqual(no,46)
        print(f"Independent exact grouped CSV/TSV oracle: {yes} complete reports, {no} refusals")
if __name__=="__main__":unittest.main()
