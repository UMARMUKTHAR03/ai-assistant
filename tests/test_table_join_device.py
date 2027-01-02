"""Exact two-source private joins: actual pinned worker, independent Python CSV oracle."""
import base64,csv,hashlib,json,random,subprocess,unittest
from backend import table_device as td
from tests.test_mithi_assets import Handler
from tests.test_table_dedup_device import encoded,reference

EN='Left join these two CSV files on "ID"'
INNER='Inner join these two CSV files on "ID"'
TA='இந்த இரண்டு TSV கோப்புகளை "ID" அடிப்படையில் உள் இணைப்பு செய்'
TA_LEFT='இந்த இரண்டு CSV கோப்புகளை "ID" அடிப்படையில் இடது இணைப்பு செய்'
AH=["ID","Name","Amount"];BH=["Department","ID","Email"]
AR=[["001","தமிழ்","10"],["1","Asha","20"],["Å","Accent","30"],["A\u030a","Decomposed","40"],["missing","Pending","0"],["007","Quoted, name",'a"b'],["😀","multi\nline","-2.50"]]
BR=[["Engineering","1",""],["Sales","001","a@example.invalid"],["Support","Å","x@example.invalid"],["Finance","OnlyRight","z@example.invalid"],["Test","😀"," "],["Quoted","007","leading 007"]]
A=encoded(AH,AR,bom=True);B=encoded(BH,BR,ending="\n",final=False)
T1=encoded(AH,AR,"tsv",ending="\n",final=False);T2=encoded(BH,BR,"tsv",bom=True)
def op(kind="left",key="ID"):return {"kind":kind,"key":key}
def oracle(raws,fmt,operation):
    (ah,ar),(bh,br)=[reference(raw,fmt) for raw in raws]
    ai,bi=ah.index(operation["key"]),bh.index(operation["key"])
    ri={r[bi]:(i+2,r) for i,r in enumerate(br)};assert len(ri)==len(br) and len({r[ai] for r in ar})==len(ar)
    cols=[i for i in range(len(bh)) if i!=bi];header=ah+[bh[i] for i in cols]
    pairs=[];miss=[];used=set();out=[]
    for i,row in enumerate(ar,2):
        other=ri.get(row[ai])
        if other is None:
            miss.append(i)
            if operation["kind"]=="inner":continue
            pairs.append({"leftRecord":i,"rightRecord":None});out.append(row+[""]*len(cols))
        else:
            j,v=other;used.add(j);pairs.append({"leftRecord":i,"rightRecord":j});out.append(row+[v[k] for k in cols])
    unused=[i for i in range(2,len(br)+2) if i not in used]
    return header,out,pairs,miss,unused,len(used)
def verify(raws,fmt,operation,value,output):
    h,r,p,m,u,n=oracle(raws,fmt,operation)
    assert value["verified"] is True and value["operation"]==operation and value["format"]==fmt
    assert (value["header"],value["pairs"],value["unmatchedLeft"],value["unusedRight"],value["matched"])==(h,p,m,u,n)
    assert value["rows"]==len(r) and value["columns"]==len(h) and value["cells"]==(len(r)+1)*len(h)
    for raw,source in zip(raws,value["sources"]):
        head,grid=reference(raw,fmt);assert source["size"]==len(raw) and source["sha256"]==hashlib.sha256(raw).hexdigest()
        assert source["header"]==head and source["rows"]==grid and source["bom"]==raw.startswith(b"\xef\xbb\xbf")
    assert output==encoded(h,r,fmt,bom=True) and reference(output,fmt)==(h,r)
    assert value["outputSize"]==len(output) and value["outputSha256"]==hashlib.sha256(output).hexdigest()
    assert value["bom"] and value["lineEnding"]=="CRLF" and value["finalNewline"]
    return len(r)
class JoinTests(unittest.TestCase):
    def test_exact_asset_and_http_privacy(self):
        raw=td.JOIN_WORKER.read_bytes()
        bundle=b"/*\n"+(td.VENDOR/"LICENSE").read_bytes()+b"\n*/\n"+(td.VENDOR/"papaparse.min.js").read_bytes()+b"\n;\n"+raw
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.JOIN_PINS[td.JOIN_WORKER])
        self.assertEqual((len(bundle),hashlib.sha256(bundle).hexdigest()),(td.JOIN_BUNDLE_BYTES,td.JOIN_BUNDLE_SHA))
        self.assertIn(td.JOIN_URL,(td.ROOT/"web/js/table-join-tools.js").read_text())
        self.assertIn("web/table_join_worker.js -text",(td.ROOT/".gitattributes").read_text().splitlines())
        h=Handler(td.JOIN_URL);self.assertTrue(td.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),bundle)
        for policy in ("connect-src 'none'","worker-src 'none'","script-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
        self.assertNotIn("unsafe-eval",h.out["Content-Security-Policy"])
        for url in (td.URL,td.XLSX_URL,td.COMBINE_URL,td.CONVERT_URL,td.LINE_URL,td.DEDUP_URL,td.TRANSFORM_URL,td.CALCULATED_URL):
            h=Handler(url);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
        for path,method,headers,code in ((td.JOIN_URL+"?data=x","GET",{},404),(td.JOIN_URL,"POST",{},405),(td.JOIN_URL,"HEAD",{},200),(td.JOIN_URL,"GET",{"Content-Length":"1"},400),(td.JOIN_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(td.handle(h));self.assertEqual(h.status,code)
    def test_actual_worker_and_independent_ui_oracle(self):
        cases=[]
        def add(raws,fmt,operation,ok=True,extra=None):
            cases.append(dict(raws=[base64.b64encode(x).decode() for x in raws],fmt=fmt,op=operation,ok=ok,extra=extra or {}))
        for fmt,pair in (("csv",[A,B]),("tsv",[T1,T2])):
            for kind in ("left","inner"):add(pair,fmt,op(kind));add(pair[::-1],fmt,op(kind))
        # Full literal key equality, physical order, arbitrary valid Unicode,
        # mixed source endings and canonical output in independent Python.
        rng=random.Random(20270102)
        values=["001","1","Å","A\u030a","தமிழ்","😀"," X ","x","X","a,b",'a"b',"line\nkey","空","مرحبا","0","-1","__proto__","constructor","field\tvalue"]
        for i in range(265):
            fmt="csv" if i%2==0 else "tsv";l=rng.sample(values,rng.randrange(len(values)+1));r=rng.sample(values,rng.randrange(len(values)+1))
            a=encoded(AH,[[k,rng.choice(["","Tamil","001","a\r\nb",'a"b']),str(j)] for j,k in enumerate(l)],fmt,bom=i%3==0,ending="\n" if i%4 else "\r\n",final=i%5!=0)
            b=encoded(BH,[[rng.choice([""," ","உரை","😀"]),k,str(j)] for j,k in enumerate(r)],fmt,bom=i%2==0,ending="\r\n" if i%3 else "\n",final=i%7!=0)
            for kind in ("left","inner"):add([a,b],fmt,op(kind))
        for kind in ("left","inner"):
            add([encoded(AH,[]),B],"csv",op(kind));add([A,encoded(BH,[])],"csv",op(kind));add([encoded(AH,[]),encoded(BH,[])],"csv",op(kind))
        for left,right in (
            (encoded(AH,[["x","a","1"],["x","b","2"]]),B),
            (A,encoded(BH,[["x","1",""],["y","1",""]])),
            (encoded(AH,[["","a","1"]]),B),(A,encoded(BH,[["x"," ",""]])),
            (A,encoded(["Department","id"],[["x","1"]])),
            (A,encoded(["Name","ID"],[["x","1"]])),
            (A,encoded(["ID","ID"],[["1","2"]])),
            (A,encoded(BH,[["=formula","unmatched",""]])),
            (encoded(AH,[["unmatched","@formula","0"]]),B),
            (A,b"ID,Email\n1,a\n2"),(b"ID,Name\n\"1,x",B),
            (A,b"ID,Email\n1,\xff"),(A,b"ID,Email\n\n1,a"),(A,b"ID,Email\r\n1,a\n2,b"),
            (A,encoded(BH,[["x","1","x"*2001]])),(A,b"x"*524289),
            (encoded(["ID"]+[f"A{i}" for i in range(20)],[]),encoded(["ID"]+[f"B{i}" for i in range(20)],[])),
            (encoded(["ID","A"],[[str(i),""] for i in range(501)]),B),
        ):add([left,right],"csv",op(),False)
        # 499*20 + header exactly 10,000 output cells, then out-of-bound.
        lhs=["ID"]+[f"A{i}" for i in range(9)];rhs=["ID"]+[f"B{i}" for i in range(10)]
        for n,ok in ((499,True),(500,False)):
            add([encoded(lhs,[[str(i)]+["x"]*9 for i in range(n)]),encoded(rhs,[])],"csv",op(),ok)
        # Sources individually within 512 KiB, but canonical quote growth
        # would exceed the output cap. A separate fully valid multiline/text
        # case is within the output cap yet complete JSON review is too large.
        wideL=["ID"]+[f"L{i}" for i in range(9)];wideR=["ID"]+[f"R{i}" for i in range(9)]
        huge=[encoded(h,[[str(i)]+["x"*115]*9 for i in range(499)],ending="\n",quoting=csv.QUOTE_MINIMAL) for h in (wideL,wideR)]
        self.assertTrue(all(len(x)<=524288 for x in huge))
        self.assertGreater(len(encoded(wideL+wideR[1:],[[str(i)]+["x"*115]*18 for i in range(499)],bom=True)),1048576)
        add(huge,"csv",op(),False)
        review=[encoded(h,[[str(i),"x"+"\t"*1899] for i in range(240)]) for h in (["ID","L"],["ID","R"])]
        self.assertTrue(all(len(x)<=524288 for x in review));self.assertLess(len(encoded(["ID","L","R"],[[str(i)]+["x"+"\t"*1899]*2 for i in range(240)],bom=True)),1048576)
        add(review,"csv",op(),False)
        for operation in (op("outer"),op("left",""),op("left","id"),op("left","ID\n"),op("left","x"*161),{**op(),"extra":True}):
            add([A,B],"csv",operation,False)
        add([A,B],"xlsx",op(),False);add([A],"csv",op(),False);add([A,B,A],"csv",op(),False);add([A,B],"csv",op(),False,{"action":"combine"})
        script=r'''
const fs=require("fs"),vm=require("vm"),assert=require("node:assert/strict"),crypto=require("node:crypto").webcrypto;
const out=[],ctx={TextEncoder,TextDecoder,ArrayBuffer,Uint8Array,crypto,postMessage:v=>out.push(v)};
ctx.self=ctx;vm.createContext(ctx);vm.runInContext(fs.readFileSync("web/vendor/papaparse-5.7.2/papaparse.min.js","utf8")+"\n;\n"+fs.readFileSync("web/table_join_worker.js","utf8"),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,Uint8Array,crypto,document:{querySelector:()=>({})},window:{}};vm.createContext(ui);
vm.runInContext(fs.readFileSync("web/js/table-join-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={intent,resultOK,sourceGridMatches,buildJoin};})();"),ui);
vm.runInContext(fs.readFileSync("web/js/private-file-intent.js","utf8"),ui);
for(const q of [__EN__,__INNER__,__TA__,__TA_LEFT__])assert.equal(ui.window.privateFileMustHold(q,["first.csv","second.csv"]),true,q);
assert.equal(ui.window.privateFileMustHold("How do I join two CSV files?",["first.csv","second.csv"]),false);
for(const q of ["Join these two CSV files by ID","Join these two CSV files on ID","Join these two tables"])assert.equal(ui.window.privateFileMustHold(q,["first.csv","second.csv"]),true,q);
const t=ui.__test,selected=[{name:"first.csv"},{name:"second.csv"}];
for(const [q,kind,key] of [[__EN__,"left","ID"],[__INNER__,"inner","ID"],[__TA__,"inner","ID"],[__TA_LEFT__,"left","ID"],['Left join these two CSV files on "A B"',"left","A B"]]){
 const v=t.intent(" \n"+q+" \n",[]);assert.equal(v.operation.kind,kind,q);assert.equal(v.operation.key,key,q);
}
for(const q of ['Left join these two CSV files on ID','Right join these two CSV files on "ID"','Left join these two CSV files on ""','Inner join these two CSV files on "bad\\nkey"','Left join these two tables','Left join these two CSV files on "ID" using fuzzy matching'])assert.equal(t.intent(q,selected)?.invalid,true,q);
for(const q of ['How do I join two CSV files?','What is a left join?','Combine these two CSV files','Join these two tables in SQL','Join these two CSV files from Google Drive','Join these two CSV files by ID','Join these two CSV files on ID','Join these two tables'])assert.equal(t.intent(q,selected),null,q);
function ab(b){return b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);}
(async()=>{const cases=JSON.parse(fs.readFileSync(0,"utf8")),results=[];
 for(const [i,c] of cases.entries()){
  const raw=c.raws.map(x=>Buffer.from(x,"base64")),input=raw.map(ab);out.length=0;
  await ctx.self.onmessage({data:{id:1,action:"join",format:c.fmt,buffers:input,operation:c.op,...c.extra}});
  assert.equal(out.length,1,i);const reply=out[0];assert.equal(reply.ok,c.ok,JSON.stringify({i,why:reply.message,op:c.op}));
  assert(input.every(b=>new Uint8Array(b).every(x=>x===0)));
  if(!reply.ok){results.push(null);continue;}
  const v=reply.data,snap=raw.map(b=>({format:c.fmt,size:b.length})),hashes=await Promise.all(raw.map(b=>crypto.subtle.digest("SHA-256",b).then(x=>Buffer.from(x).toString("hex"))));
  assert.equal(t.resultOK(v,snap,hashes,c.op),true,i);
  for(let j=0;j<2;j++)assert.equal(t.sourceGridMatches(ab(raw[j]),v.sources[j],c.fmt),true,i);
  if(i<8){
   assert.equal(t.resultOK({...v,matched:v.matched+1},snap,hashes,c.op),false);
   const pairs=v.pairs.map((p,j)=>j===0?{...p,leftRecord:99}:p);assert.equal(t.resultOK({...v,pairs},snap,hashes,c.op),false);
   const s=JSON.parse(JSON.stringify(v.sources[0]));s.rows[0][1]="altered label";assert.equal(t.sourceGridMatches(ab(raw[0]),s,c.fmt),false);
   const changed=v.output.slice(0);new Uint8Array(changed)[0]^=1;assert.equal(t.resultOK({...v,output:changed},snap,hashes,c.op),false);
  }
  results.push({...v,output:Buffer.from(v.output).toString("base64")});
 }console.log(JSON.stringify(results));})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN)).replace("__INNER__",json.dumps(INNER)).replace("__TA__",json.dumps(TA)).replace("__TA_LEFT__",json.dumps(TA_LEFT))
        proc=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,capture_output=True,cwd=td.ROOT,timeout=120)
        self.assertEqual(proc.returncode,0,proc.stderr[:4000]);out=json.loads(proc.stdout);self.assertEqual(len(out),len(cases))
        yes=no=0
        for c,v in zip(cases,out):
            if not c["ok"]:self.assertIsNone(v);no+=1;continue
            verify([base64.b64decode(x) for x in c["raws"]],c["fmt"],c["op"],v,base64.b64decode(v["output"]));yes+=1
        self.assertGreaterEqual(yes,540);self.assertGreaterEqual(no,25)
        print(f"Exact independent two-source join oracle: {yes} outputs, {no} refusals")
