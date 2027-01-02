"""Actual pinned formula-free selected XLSX sheet → exact CSV; independent workbook/CSV oracle."""
import base64,csv,hashlib,io,json,random,subprocess,unittest
from openpyxl import Workbook,load_workbook
from backend import table_device as td
from tests.test_mithi_assets import Handler
from tests.test_xlsx_device import rewrite,workbook,shared_cached
EN="Convert this XLSX to CSV"
TA="இந்த Excel கோப்பை CSV ஆக மாற்று"
TEXT=[["Name","ID","Department"],["தமிழ்","001","Sales"],["Asha","ABC","Engineering"],["Å","A\u030a","Support"],['a,"b"',"  spaced  ","line\r\nsecond"]]
MIXED=[["Label","Amount","Bool"],["A",1.25,True],["B",-.25,False],["C",None,True]]
def book_bytes(sheets,hidden=()):
    b=Workbook()
    for i,(name,rows) in enumerate(sheets):
        s=b.active if i==0 else b.create_sheet();s.title=name
        for r in rows:s.append(r)
        if name in hidden:s.sheet_state="hidden"
    f=io.BytesIO();b.save(f);return f.getvalue()
def fixture(*,danger=False,formula=False):
    if not danger and not formula:return book_bytes([("Contacts",TEXT),("Mixed",MIXED),("Extra",[["Tag","Code"],["KEEP","XYZ"]]),("Hidden",[["Secret","Text"],["HIDDEN ONLY","XYZ"]])],("Hidden",))
    b=Workbook();s=b.active;s.title="Contacts"
    s.append(["Name","ID"]);s.append(["Tamil","001"])
    if formula:s["B2"]="=1+1"
    else:s["B2"]="=literal";s["B2"].data_type="s"
    f=io.BytesIO();b.save(f);return f.getvalue()
def literal_grid(raw,name):
    b=load_workbook(io.BytesIO(raw),data_only=False);s=b[name]
    def val(x):
        if x is None:return ""
        if isinstance(x,bool):return "TRUE" if x else "FALSE"
        return str(x)
    return [[val(x) for x in r] for r in s.iter_rows(values_only=True)]
def oracle(raw,name):
    grid=literal_grid(raw,name)
    # Canonical selected reader form: all quoted, LF, no BOM; exact embedded
    # CR/LF preserved. csv.writer with quote-all handles arbitrary literals.
    f=io.StringIO(newline="");csv.writer(f,quoting=csv.QUOTE_ALL,lineterminator="\n").writerows(grid);return grid,f.getvalue().encode()
def verify(raw,name,index,v,output):
    grid,expected=oracle(raw,name);b=load_workbook(io.BytesIO(raw),data_only=False)
    assert v["sourceSize"]==len(raw) and v["sourceSha256"]==hashlib.sha256(raw).hexdigest()
    assert v["sheets"]==[{"index":i,"label":s.title} for i,s in enumerate(b.worksheets) if s.sheet_state=="visible"]
    assert v["hidden"]==sum(s.sheet_state!="visible" for s in b.worksheets)
    c=len(grid[0]);col=chr(64+c) if c<=26 else "A"+chr(38+c)
    assert v["sheet"]==dict(index=index,label=name,range=f"A1:{col}{len(grid)}",cached=0)
    assert v["grid"]==grid and v["rows"]==len(grid)-1 and v["columns"]==c and v["cells"]==len(grid)*c
    assert v["gridSha256"]==hashlib.sha256(json.dumps(grid,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
    assert output==expected and list(csv.reader(io.StringIO(output.decode("utf-8"),newline=""),strict=True))==grid
    assert v["outputSha256"]==hashlib.sha256(expected).hexdigest() and v["outputSize"]==len(expected)
    assert v["bom"] is False and v["lineEnding"]=="LF" and v["finalNewline"] is True and v["verified"] is True
class XlsxCsvTests(unittest.TestCase):
    def test_exact_immutable_asset_and_old_routes(self):
        raw=td.XLSX_CSV_WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),td.XLSX_CSV_PINS[td.XLSX_CSV_WORKER])
        self.assertIn(td.XLSX_CSV_URL,(td.ROOT/"web/js/xlsx-csv-tools.js").read_text())
        self.assertIn("web/xlsx_csv_worker.js -text",(td.ROOT/".gitattributes").read_text().splitlines())
        h=Handler(td.XLSX_CSV_URL);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
        bundle=h.wfile.getvalue();self.assertEqual((len(bundle),hashlib.sha256(bundle).hexdigest()),(td.XLSX_CSV_BUNDLE_BYTES,td.XLSX_CSV_BUNDLE_SHA));self.assertTrue(bundle.endswith(raw))
        self.assertIn((td.SAX_VENDOR/"LICENSE.md").read_bytes(),bundle);self.assertIn((td.VENDOR/"LICENSE").read_bytes(),bundle)
        for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
        for path in (td.XLSX_URL,td.CONVERT_URL,td.URL,td.COMBINE_URL,td.JOIN_URL):
            h=Handler(path);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
        for path,method,headers,code in ((td.XLSX_CSV_URL+"?source=x","GET",{},404),(td.XLSX_CSV_URL,"POST",{},405),(td.XLSX_CSV_URL,"HEAD",{},200),(td.XLSX_CSV_URL,"GET",{"Content-Length":"1"},400),(td.XLSX_CSV_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(td.handle(h));self.assertEqual(h.status,code)
    def test_actual_worker_proof_and_literal_csv_oracle(self):
        src=fixture();cases=[]
        def add(raw,name,index,ok=True,listok=True,extra=None):
            cases.append(dict(raw=base64.b64encode(raw).decode(),name=name,index=index,ok=ok,listok=listok,extra=extra or {}))
        add(src,"Contacts",0);add(src,"Mixed",1);add(src,"Extra",2)
        add(src,"Hidden",3,False);add(src,"Wrong",0,False);add(src,"Contacts",32,False);add(src,"Contacts",1,False)
        add(fixture(danger=True),"Contacts",0,False);add(fixture(formula=True),"Contacts",0,False)
        add(shared_cached(),"Sales",0,False)
        # Duplicate headings are literal, not inferred schema, and strings
        # retain exact spaces/Unicode and date-like or numeric-looking text.
        add(book_bytes([("Dup",[["ID","ID"],["001","2027-01-02"],["x","Å"]])]),"Dup",0)
        add(book_bytes([("+Data",[["x"],["literal"]])]),"+Data",0)
        add(book_bytes([("Blank",[["Name","Code"],["A",None],[None,"XYZ"]])]),"Blank",0)
        rng=random.Random(20270102)
        for i in range(35):
            grid=[["Name","ID","Note"]]
            for j in range(rng.randrange(1,10)):
                grid.append([rng.choice(["தமிழ்","😀","Å","A\u030a","A, B",'a"b',"  spaced  "]),rng.choice(["001","abc","2027-01-02","-1.25","0"]),rng.choice([None," ","line\nsecond","line\r\nsecond","literal <&>"])])
            add(book_bytes([("Text",grid)]),"Text",0)
        for raw,name,listok in ((workbook(row_format="mm-dd-yy"),"Sales",True),(workbook(col_format="0%"),"Sales",True),(workbook(locked=True),"Sales",False),(b"not a workbook","Sheet",False),(src+b"trailing","Contacts",False),(bytes(2097153),"Sheet",False)):
            add(raw,name,0,False,listok)
        for v in ("", "\tleading","\nleading"):
            add(book_bytes([("Text",[["Name","Note"],["A",v]])]),"Text",0,False)
        # Reader-backed but stricter complete review/output cell limits:
        # bounded selected values, no clipped partial review or silent change.
        review=book_bytes([("Large",[["ID","Note"]]+[[str(i),"x"+"\t"*1899] for i in range(300)])])
        add(review,"Large",0,False)
        big_grid=[["H"+str(i) for i in range(40)]]+[[str(i)]+[None]*38+["z"] for i in range(1000)]
        add(book_bytes([("Large",big_grid)]),"Large",0,False)
        add(src,"Contacts",0,False,True,{"action":"analyze"});add(src,"Contacts",0,False,True,{"cached":True})
        script=r'''
const fs=require("fs"),vm=require("vm"),assert=require("node:assert/strict"),crypto=require("node:crypto").webcrypto;
let out;const ctx={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,Uint32Array,ReadableStream,WritableStream,TransformStream,DecompressionStream,crypto,postMessage:v=>out=v};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext('const DeviceSaxParser=(()=>{const exports={};\n'+fs.readFileSync("web/vendor/sax-2.0.1/index.min.js","utf8")+'\n;return exports.parser;})();\n'+fs.readFileSync("web/xlsx_device_worker.js","utf8")+"\n;\n"+fs.readFileSync("web/vendor/papaparse-5.7.2/papaparse.min.js","utf8")+"\n;\n"+fs.readFileSync("web/xlsx_csv_worker.js","utf8"),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,crypto,document:{querySelector:()=>({})},window:{}};vm.createContext(ui);
vm.runInContext(fs.readFileSync("web/js/xlsx-csv-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={intent,listOK,proofOK,resultOK,proofMatches};})();"),ui);const t=ui.__test;
vm.runInContext(fs.readFileSync("web/js/private-file-intent.js","utf8"),ui);
for(const q of [__EN__,__TA__])assert.equal(ui.window.privateFileMustHold(q,["book.xlsx"]),true,q);
for(const q of [__EN__,__TA__,"Convert this Excel file to CSV","Export a worksheet from this XLSX to CSV"])assert.equal(t.intent(" \n"+q+" \n"),true,q);
for(const q of ["Export this XLSX as CSV","Analyze this Excel file","Convert this CSV to XLSX","How do I convert this XLSX to CSV?","Convert this XLSX to CSV then summarize"])assert.equal(t.intent(q),false,q);
const ab=b=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);
async function call(raw,action,c,extra={}){
 const buffer=ab(raw);out=null;const m={id:1,action,buffer};if(action!=="list"){m.index=c.index;m.label=c.name;}await ctx.onmessage({data:{...m,...extra}});
 assert(new Uint8Array(buffer).every(x=>x===0));return out;
}
(async()=>{const cases=JSON.parse(fs.readFileSync(0,"utf8")),results=[];
 for(const [i,c] of cases.entries()){
  const raw=Buffer.from(c.raw,"base64"),sha=Buffer.from(await crypto.subtle.digest("SHA-256",raw)).toString("hex"),s={size:raw.length},choice={index:c.index,label:c.name};
  const list=await call(raw,"list",c);assert.equal(list.ok,c.listok,JSON.stringify({i,action:"list",message:list.message}));if(list.ok)assert.equal(t.listOK(list,s,sha),true,i);
  if(c.extra&&Object.keys(c.extra).length){const bad=await call(raw,"export",c,c.extra);assert.equal(bad.ok,false);results.push(null);continue;}
  const proof=await call(raw,"proof",c);assert.equal(proof.ok,c.ok,JSON.stringify({i,action:"proof",message:proof.message}));assert.equal(proof.output,undefined);
  const v=await call(raw,"export",c);assert.equal(v.ok,c.ok,JSON.stringify({i,action:"export",message:v.message}));if(!v.ok){results.push(null);continue;}
  assert.equal(t.proofOK(proof,s,sha,list,choice),true,i);assert.equal(t.resultOK(v,s,sha,list,choice),true,i);assert.equal(t.proofMatches(v,proof,s,sha,list,choice),true,i);
  if(i===0){
   const wrong={...v,sheet:{...v.sheet,label:"Wrong"}};assert.equal(t.proofMatches(wrong,proof,s,sha,list,choice),false);
   const grid=v.grid.map((r,j)=>j===1?r.map((x,k)=>k===0?"Wrong":x):r);assert.equal(t.resultOK({...v,grid},s,sha,list,choice),false);
   const output=v.output.slice(0);new Uint8Array(output)[0]^=1;assert.equal(t.resultOK({...v,output},s,sha,list,choice),false);
   assert.equal(t.proofMatches({...v,outputSha256:"a".repeat(64)},proof,s,sha,list,choice),false);
  }
  results.push({...v,output:Buffer.from(v.output).toString("base64")});
 }console.log(JSON.stringify(results));})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN)).replace("__TA__",json.dumps(TA))
        p=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,capture_output=True,cwd=td.ROOT,timeout=160);self.assertEqual(p.returncode,0,p.stderr[:4000]);out=json.loads(p.stdout);self.assertEqual(len(out),len(cases))
        yes=no=0
        for c,v in zip(cases,out):
            if not c["ok"]:self.assertIsNone(v);no+=1;continue
            verify(base64.b64decode(c["raw"]),c["name"],c["index"],v,base64.b64decode(v["output"]));yes+=1
        self.assertGreaterEqual(yes,40);self.assertGreaterEqual(no,15)
        print(f"Independent selected-sheet CSV oracle: {yes} actual outputs, {no} refusals")
