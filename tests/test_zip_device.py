"""Generated-only private ZIP worker and independent Python stdlib oracle."""
import base64,hashlib,io,json,random,struct,subprocess,tempfile,unittest,zipfile,zlib
from pathlib import Path
from unittest.mock import patch

from backend import zip_device as zd
from backend import table_device as td
from tests.test_mithi_assets import Handler

MiB=1048576
MAX_OUTPUT=8*MiB+8*(30+46+2*96)+22
EN="Create a ZIP from these files"
TA="இந்த கோப்புகளை ஒரே ZIP ஆக உருவாக்கு"
SOURCES=[("notes.txt","தமிழ் and English\n".encode()),("table.csv",b"Name,Amount\r\nA,001\r\n"),("image.png",b"\x00\xffPK\x03\x04\x00\x10"),("empty.md",b"")]

def verify_zip(items,data,output):
    """Independent actual archive parsing; never extract to filesystem."""
    assert data["version"]==1 and data["kind"]=="packed" and data["verified"] is True
    names=[name for name,_ in items];total=sum(len(b) for _,b in items)
    assert data["inputBytes"]==total and data["outputSize"]==len(output) and data["outputSha256"]==hashlib.sha256(output).hexdigest()
    central_offset=sum(30+len(n)+len(b) for n,b in items);central_size=sum(46+len(n) for n in names)
    assert data["centralOffset"]==central_offset and data["centralSize"]==central_size and len(output)==central_offset+central_size+22<=MAX_OUTPUT
    with zipfile.ZipFile(io.BytesIO(output),"r") as archive:
        assert archive.namelist()==names and archive.comment==b"" and archive.testzip() is None
        local=0;central=central_offset
        assert len(data["members"])==len(items)
        for info,(name,raw),m in zip(archive.infolist(),items,data["members"]):
            crc=zlib.crc32(raw)&0xffffffff;name_bytes=name.encode("ascii")
            assert info.filename==name and not info.is_dir() and info.compress_type==zipfile.ZIP_STORED and info.flag_bits==0
            assert info.file_size==info.compress_size==len(raw) and info.CRC==crc and info.header_offset==local
            assert info.create_system==0 and info.create_version==20 and info.extract_version==20 and info.date_time==(1980,1,1,0,0,0)
            assert not info.extra and not info.comment and info.external_attr==0 and info.internal_attr==0
            assert archive.read(info)==raw
            start=local+30+len(name_bytes)
            assert m=={"name":name,"size":len(raw),"crc32":f"{crc:08x}","sha256":hashlib.sha256(raw).hexdigest(),"localOffset":local,"dataOffset":start}
            assert struct.unpack_from("<IHHHHHIIIHH",output,local)==(0x04034b50,20,0,0,0,33,crc,len(raw),len(raw),len(name_bytes),0)
            assert output[local+30:start]==name_bytes and output[start:start+len(raw)]==raw
            assert struct.unpack_from("<IHHHHHHIIIHHHHHII",output,central)==(0x02014b50,20,20,0,0,0,33,crc,len(raw),len(raw),len(name_bytes),0,0,0,0,0,local)
            assert output[central+46:central+46+len(name_bytes)]==name_bytes
            local=start+len(raw);central+=46+len(name_bytes)
        assert local==central_offset and central==central_offset+central_size
        assert struct.unpack_from("<IHHHHIIH",output,central)==(0x06054b50,0,0,len(items),len(items),central_size,central_offset,0)
    return data["members"]

class ZipDeviceTests(unittest.TestCase):
    def test_immutable_worker_http_never_receives_files(self):
        raw=zd.WORKER.read_bytes();self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(zd.WORKER_BYTES,zd.WORKER_SHA))
        self.assertIn(zd.URL,(zd.ROOT/"web/js/zip-tools.js").read_text())
        self.assertIn("zip-tools",(zd.ROOT/"app.py").read_text())
        for path,method,headers,status in (
            (zd.URL,"GET",{},200),(zd.URL,"HEAD",{},200),(zd.URL,"POST",{},405),
            (zd.URL+"?file=synthetic","GET",{},404),(zd.PREFIX+"unknown.js","GET",{},404),
            (zd.URL,"GET",{"Content-Length":"1"},400),(zd.URL,"GET",{"Transfer-Encoding":"chunked"},400),
            (zd.URL,"GET",{"Content-Encoding":"gzip"},400),(zd.URL,"GET",{"Origin":"https://bad.invalid"},403),
            (zd.URL,"GET",{"Sec-Fetch-Site":"cross-site"},403)):
            h=Handler(path,method)
            for key,value in headers.items():h.headers[key]=value
            self.assertTrue(zd.handle(h));self.assertEqual(h.status,status,(path,method,headers))
            if status==200:
                self.assertEqual(h.wfile.getvalue(),raw if method=="GET" else b"")
                self.assertEqual(h.out["Content-Length"],str(len(raw)))
                self.assertIn("connect-src 'none'",h.out["Content-Security-Policy"]);self.assertIn("worker-src 'none'",h.out["Content-Security-Policy"])
                self.assertIn("script-src 'none'",h.out["Content-Security-Policy"]);self.assertEqual(h.out["Cache-Control"],"public, max-age=31536000, immutable")
        for url in (td.TRANSFORM_URL,td.CALCULATED_URL,td.DEDUP_URL):
            h=Handler(url);self.assertTrue(td.handle(h));self.assertEqual(h.status,200)
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"worker";p.write_bytes(b"X"+raw[1:])
            with patch.object(zd,"WORKER",p):
                h=Handler(zd.URL);zd.handle(h);self.assertEqual(h.status,503)
        self.assertFalse(zd.handle(Handler("/api/chat")))

    def test_generated_archive_and_strict_independent_layout(self):
        cases=[]
        def raw(name,data):return {"name":name,"data":base64.b64encode(data).decode()}
        def fill(name,size,value):return {"name":name,"size":size,"value":value}
        def add(files,ok=True,extra=None):cases.append({"files":files,"ok":ok,"extra":extra or {}})
        add([raw(n,b) for n,b in SOURCES])
        add([raw("README.txt",b""),raw("EMPTY.md",b"")])
        add([raw("a.txt",b"one"),raw("Z-2 a.md",b"two")])
        add([raw("a.docx",b"PK\x03\x04\x00opaque Office bytes"),raw("note.txt",b"opaque original bytes")])
        for group in (["txt","md","csv","tsv","pdf","png"],["jpg","jpeg","webp","docx","xlsx","pptx"]):
            add([raw(f"opaque-{i}.{ext}",bytes([0,255,i])) for i,ext in enumerate(group)])
        rng=random.Random(918324)
        for n in range(120):
            count=rng.randint(2,8);members=[]
            for i in range(count):
                name=f"f{n:03d}_{i}-"+rng.choice(["notes.txt","data.png","file.a.md","README.txt","with space.txt"])
                members.append(raw(name,rng.randbytes(rng.randrange(0,1024))))
            add(members)
        # Exact maximum serialized size: 8 MiB source, eight 96-byte names.
        names=[f"f{i}-"+"a"*89+".png" for i in range(8)];self.assertTrue(all(len(n)==96 for n in names))
        add([fill(n,MiB,i) for i,n in enumerate(names)])
        add([fill("one.png",4*MiB,0x55),fill("two.pdf",4*MiB,0xaa)])
        pair=[raw("a.txt",b"one"),raw("b.txt",b"two")]
        add([],False);add(pair[:1],False);add([raw(f"f{i}.txt",b"") for i in range(9)],False)
        for name in ("../evil.txt","x/evil.txt","a\\evil.txt","C:evil.txt",".hidden","..","bad.","bad "," bad","-bad","CON","con.txt","NUL .txt","COM1.log","LPT0","AUX","PRN.dat","தமிழ்.txt","😀.txt","a"*97,"x\n.txt","x\x00.txt","x|y.txt","x?y.txt","x..y.txt","nested.zip","archive.tar","program.exe","script.js","README","a.bin"):
            add([raw("a.txt",b"one"),raw(name,b"two")],False)
        add([raw("a.txt",b"a"),raw("A.TXT",b"b")],False);add([raw("a.txt",b"a"),raw("a.txt",b"b")],False)
        add([fill("one.png",4*MiB+1,1),raw("two.pdf",b"")],False)
        add([fill("one.png",4*MiB,1),fill("two.pdf",4*MiB,2),raw("extra.txt",b"+")],False)
        add([{"name":"a.txt","wrongBuffer":True},raw("b.txt",b"b")],False)
        add([dict(pair[0],extra=True),pair[1]],False)
        add(pair,False,{"action":"extract"});add(pair,False,{"url":"https://example.invalid"})
        script=r"""
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),crypto=require('node:crypto').webcrypto;
const out=[],ctx={TextEncoder,ArrayBuffer,Uint8Array,Uint32Array,DataView,crypto,postMessage:v=>out.push(v)};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext(fs.readFileSync('web/zip_pack_worker.js','utf8'),ctx);
const ui={ArrayBuffer,Uint8Array,Uint32Array,DataView,document:{querySelector:()=>({})}};ui.window=ui;vm.createContext(ui);
vm.runInContext(fs.readFileSync('web/js/zip-tools.js','utf8').replace(/\}\)\(\);\s*$/,'window.__test={intent,resultOK,nameOK};})();'),ui);
const {intent,resultOK,nameOK}=ui.__test,sel=[{name:'a.txt'},{name:'b.txt'}],notices=[];
ui.showTurnStatus=(m,e)=>notices.push({m,e});
for(const q of ['Create a ZIP from these files','Create a ZIP archive from these files','Zip these files','இந்த கோப்புகளை ஒரே ZIP ஆக உருவாக்கு','இந்த கோப்புகளை zip ஆக மாற்று'])assert.equal(intent(' \n'+q+' \n',[]),'pack',q);
for(const q of ['Create a ZIP from these files then upload','Create a password-protected ZIP from these files','Create ZIP from the attached files','Create a ZIP from these files\nthen send',
 'Extract this ZIP','Unzip this ZIP','Compress these files','Pack these files into a ZIP','Create a ZIP from these folders','இந்த கோப்புகளை zip ஆக திற',
 'Create an archive from these files','Create a TAR archive from these files','Extract this archive','Create a ZIP from this directory','இந்த கோப்புகளை காப்பகமாக உருவாக்கு',
 'Create a TAR from these files','Create a 7z from these files','Create a RAR from these files','Create a tar.gz from these files','Extract files from this TAR','Extract this 7z','Open this RAR','Create a tar.bz2 from these files','Create a "TAR" from these files','Extract this "RAR"','Compress these files into a TGZ','இந்த கோப்புகளை TAR ஆக மாற்று','இந்த RAR கோப்பிலிருந்து பிரித்தெடு',
 'Tar these files','RAR these files','Gzip these files','Untar this file','Unpack this TAR','Decompress this RAR','7z these files','Gunzip this archive','Unrar these files']){
 assert.equal(intent(q,sel),'refuse',q);assert.equal(intent(q,[]),'refuse',q);assert.equal(ui.routeDeviceZip(q,sel),true,q);assert.equal(notices.pop()?.e,true);}
for(const q of ['How do I create a ZIP from files?','What is a ZIP file?','ZIP code for Abu Dhabi','Zip my jacket','Create a ZIP from my GitHub repository','Create a report about ZIP files','Create a guide about these ZIP files','Create a ZIP archive in Python','Create a TAR archive in Python','Create a TAR archive from my GitHub repository','Create a report about these TAR files','Create a guide about "RAR" files','How do I extract this RAR?','Create a tar road from these images','Tar this road','Unpack this argument','Decompress this image','Compress this image','Compress this PDF',
 'Create a PDF from these images','Analyze this table','Add calculated column "Net" as "Income" minus "Expense" in this CSV','Remove duplicate rows from this CSV']){
 assert.equal(intent(q,sel),null,q);assert.equal(intent(q,[]),null,q);assert.equal(ui.routeDeviceZip(q,sel),false,q);}
for(const q of ['Create a ZIP archive','Compress into a ZIP','Create a TAR archive','Create a TAR','Create a 7z','Compress into a RAR','Extract an archive'])assert.equal(intent(q,sel),'refuse',q);
for(const q of ['README.txt','a.txt','A-2 space.png','sample.DOCX','file.a.md'])assert.equal(nameOK(q),true);
for(const q of ['CON.txt','NUL .txt','.hide','../bad','a.','தமிழ்.txt','a..b.txt','nested.zip','program.exe','README','a.bin'])assert.equal(nameOK(q),false);
const cases=JSON.parse(fs.readFileSync(0,'utf8')),results=[],ab=b=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);
(async()=>{
 for(let i=0;i<cases.length;i++){
   const c=cases[i],originals=c.files.map(f=>f.data!==undefined?Buffer.from(f.data,'base64'):Buffer.alloc(f.size||0,f.value||0));
   const files=c.files.map((f,j)=>{const o={name:f.name,buffer:f.wrongBuffer?'invalid':ab(originals[j])};if(f.extra)o.extra=true;return o;});
   out.length=0;await ctx.self.onmessage({data:{id:1,action:'pack',files,...c.extra}});assert.equal(out.length,1,i);
   const r=out[0];assert.equal(r.ok,c.ok,JSON.stringify({i,message:r.message,files:c.files.map(f=>f.name)}));
   if(!r.ok){assert.equal(r.data,undefined,i);results.push(null);continue;}
   assert.equal(r.action,'pack');const v=r.data,snap=c.files.map((f,j)=>({name:f.name,size:originals[j].length}));
   const hashes=await Promise.all(originals.map(async b=>Buffer.from(await crypto.subtle.digest('SHA-256',b)).toString('hex')));
   assert.equal(resultOK(v,snap,hashes),true,i);
   assert.equal(Buffer.from(await crypto.subtle.digest('SHA-256',v.output)).toString('hex'),v.outputSha256);
   for(let j=0;j<v.members.length;j++){const m=v.members[j],b=new Uint8Array(v.output,m.dataOffset,m.size);
       assert.equal(Buffer.from(await crypto.subtle.digest('SHA-256',b)).toString('hex'),hashes[j]);assert.deepEqual(Buffer.from(b),originals[j]);}
   assert.ok(files.every(f=>new Uint8Array(f.buffer).every(x=>x===0)),i);
   if(i<6){
       assert.equal(resultOK({...v,members:v.members.map((m,j)=>j?m:{...m,localOffset:1})},snap,hashes),false);
       assert.equal(resultOK({...v,members:v.members.map((m,j)=>j?m:{...m,sha256:'0'.repeat(64)})},snap,hashes),false);
       assert.equal(resultOK({...v,centralOffset:v.centralOffset+1},snap,hashes),false);
       for(const p of [0,6,8,10,12,18,26,28,30,v.centralOffset+8,v.centralOffset+38,v.outputSize-1]){
           const copy=v.output.slice(0);new Uint8Array(copy)[p]^=1;assert.equal(resultOK({...v,output:copy},snap,hashes),false,i+':'+p);}
       if(v.members[0].size){const copy=v.output.slice(0);new Uint8Array(copy)[v.members[0].dataOffset]^=1;assert.equal(resultOK({...v,output:copy},snap,hashes),false);}
   }
   const meta={...v};delete meta.output;results.push({meta,output:Buffer.from(v.output).toString('base64')});
 }
 console.log(JSON.stringify(results));
})().catch(e=>{console.error(e);process.exit(1)});
"""
        run=subprocess.run(["node","-e",script],input=json.dumps(cases),text=True,capture_output=True,timeout=120)
        self.assertEqual(run.returncode,0,run.stderr[:5000]);results=json.loads(run.stdout);self.assertEqual(len(results),len(cases))
        successes=0
        for i,(case,result) in enumerate(zip(cases,results)):
            if not case["ok"]:self.assertIsNone(result);continue
            expected=[(f["name"],base64.b64decode(f["data"]) if "data" in f else bytes([f["value"]])*f["size"]) for f in case["files"]]
            b=base64.b64decode(result["output"])
            with self.subTest(index=i):verify_zip(expected,result["meta"],b)
            if len(expected)==8 and sum(len(raw) for _,raw in expected)==8*MiB:self.assertEqual(len(b),MAX_OUTPUT)
            successes+=1
        self.assertGreaterEqual(successes,120)
        print("Independent Python zipfile exact generated archives:",successes,"refusals:",len(cases)-successes)
