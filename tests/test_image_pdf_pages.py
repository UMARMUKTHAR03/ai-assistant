"""Exact existing fixed image-PDF page selection; independent real PDF/JPEG oracle."""
import base64,hashlib,io,json,random,re,subprocess,unittest
from PIL import Image
from pypdf import PdfReader,PdfWriter
from backend import image_device as im
from tests.test_mithi_assets import Handler
EN="Extract pages 3, 1 from this image PDF"
TA="இந்த image PDF கோப்பில் பக்கங்கள் 3, 1 ஐ பிரித்தெடு"
REORDER="Reorder pages 3, 1, 2 in this image PDF"
TA_REORDER="இந்த image PDF கோப்பில் பக்கங்களை 3, 1, 2 வரிசையில் மாற்று"
def op(pages=(3,1),kind="extract"):return dict(kind=kind,pages=list(pages))
def jpeg(w,h,color,mode="RGB"):
    b=io.BytesIO();Image.new(mode,(w,h),color).save(b,"JPEG");return b.getvalue()
IMAGES=[jpeg(80,60,"red"),jpeg(32,64,"green"),jpeg(50,50,"blue"),jpeg(30,40,105,"L")]
def make_pdf(images=IMAGES[:3]):
    """Call the existing exact fixed writer through its prior test-only VM seam."""
    script=r'''
const fs=require("fs"),vm=require("vm"),assert=require("node:assert/strict"),crypto=require("node:crypto").webcrypto;
const ctx={TextEncoder,Uint8Array,ArrayBuffer,DataView,Blob,crypto,postMessage(){}};ctx.self=ctx;vm.createContext(ctx);
const source=fs.readFileSync("web/image_pdf_worker.js","utf8"),anchor="self.onmessage=async event=>{";assert.equal(source.split(anchor).length,2);
vm.runInContext(fs.readFileSync("web/image_device_worker.js","utf8")+"\n;\n"+source.replace(anchor,"self.testOnlyWriter=makePDF;self.testOnlyGeometry=pageGeometry;self.testOnlyComponents=componentsOfGenerated;self.testOnlyInspect=inspect;\n"+anchor),ctx);
(async()=>{const input=JSON.parse(fs.readFileSync(0,"utf8")),pages=[];for(const v of input){
 const a=Uint8Array.from(Buffer.from(v,"base64")),info=ctx.testOnlyInspect(a.buffer,"jpeg"),clean=new Uint8Array(await info.blob.arrayBuffer());assert.equal(info.orientation,1);
 pages.push({bytes:clean.buffer,w:info.w,h:info.h,color:ctx.testOnlyComponents(clean),...ctx.testOnlyGeometry(info.w,info.h)});
 }
 const v=ctx.testOnlyWriter(pages);console.log(Buffer.from(v.buffer).toString("base64"));
})().catch(e=>{console.error(e);process.exit(1)});
'''
    p=subprocess.run(["node","-e",script],input=json.dumps([base64.b64encode(v).decode() for v in images]),text=True,capture_output=True,cwd=im.ROOT,timeout=20)
    assert p.returncode==0,p.stderr
    return base64.b64decode(p.stdout)
def images(pdf):
    doc=PdfReader(io.BytesIO(pdf),strict=True);result=[]
    assert set(doc.trailer.keys())=={"/Size","/Root"} and set(doc.trailer["/Root"].keys())=={"/Type","/Pages"}
    for p in doc.pages:
        assert set(p.keys())=={"/Type","/Parent","/MediaBox","/Resources","/Contents"}
        assert set(p["/Resources"].keys())=={"/XObject"} and set(p["/Resources"]["/XObject"].keys())=={"/Im0"}
        img=p["/Resources"]["/XObject"]["/Im0"].get_object()
        assert set(img.keys())=={"/Type","/Subtype","/Width","/Height","/ColorSpace","/BitsPerComponent","/Filter"}
        assert img["/Type"]=="/XObject" and img["/Subtype"]=="/Image" and img["/Filter"]=="/DCTDecode" and img["/BitsPerComponent"]==8 and img["/ColorSpace"] in ("/DeviceRGB","/DeviceGray")
        buf=img._data
        with Image.open(io.BytesIO(buf)) as decoded:
            decoded.load();assert decoded.size==(int(img["/Width"]),int(img["/Height"]))
        result.append((buf,p.mediabox,p["/Contents"].get_object().get_data(),int(img["/Width"]),int(img["/Height"]),1 if img["/ColorSpace"]=="/DeviceGray" else 3))
    return result
def verify(raw,operation,v,output):
    src,dst=images(raw),images(output)
    want=[src[n-1] for n in operation["pages"]];assert dst==want
    assert v["sourceSize"]==len(raw) and v["sourceSha256"]==hashlib.sha256(raw).hexdigest()
    assert v["outputSize"]==len(output) and v["outputSha256"]==hashlib.sha256(output).hexdigest()
    assert v["operation"]==operation and v["objects"]==2+3*len(dst) and v["xref"]==output.index(b"xref\n")
    assert v["sourcePixels"]==sum(w*h for _,_,_,w,h,_ in src) and v["sourceEncoded"]==sum(len(b) for b,*_ in src)
    for i,(b,box,draw,w,h,color) in enumerate(src):
        p=v["sourcePages"][i];assert p["index"]==i+1 and p["w"]==w and p["h"]==h and p["color"]==color and p["length"]==len(b) and p["imageSha256"]==hashlib.sha256(b).hexdigest()
        assert (p["pageW"],p["pageH"])==(float(box.width),float(box.height))
        assert re.fullmatch(rb"q\n[0-9.]+ 0 0 [0-9.]+ [0-9.]+ [0-9.]+ cm\n/Im0 Do\nQ\n",draw)
    for i,(p,(b,*_)) in enumerate(zip(v["pages"],want)):
        m=dict(p);offset=m.pop("offset");assert m==v["sourcePages"][operation["pages"][i]-1];assert output[offset:offset+p["length"]]==b
class ImagePdfPagesTests(unittest.TestCase):
    def test_exact_immutable_asset(self):
        raw=im.PAGES_SUFFIX.read_bytes();base=im.WORKER.read_bytes()
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(im.PAGES_SUFFIX_BYTES,im.PAGES_SUFFIX_SHA))
        self.assertIn(im.PAGES_URL,(im.ROOT/"web/js/image-pdf-pages-tools.js").read_text())
        self.assertIn("web/image_pdf_pages_worker.js -text",(im.ROOT/".gitattributes").read_text().splitlines())
        for path,w in ((im.URL,base),(im.PDF_URL,base+b"\n;\n"+im.PDF_SUFFIX.read_bytes()),(im.PAGES_URL,base+b"\n;\n"+raw)):
            h=Handler(path);self.assertTrue(im.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),w)
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
            if path==im.PAGES_URL:self.assertEqual((len(w),hashlib.sha256(w).hexdigest()),(im.PAGES_BUNDLE_BYTES,im.PAGES_BUNDLE_SHA))
        for path,method,headers,code in ((im.PAGES_URL+"?source=x","GET",{},404),(im.PAGES_URL,"POST",{},405),(im.PAGES_URL,"HEAD",{},200),(im.PAGES_URL,"GET",{"Content-Length":"1"},400),(im.PAGES_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(im.handle(h));self.assertEqual(h.status,code)
    def test_closed_recognizer_exact_output_and_unsupported_formats(self):
        raw=make_pdf();four=make_pdf(IMAGES);one=make_pdf(IMAGES[:1]);cases=[]
        def add(src,operation,ok=True,extra=None):cases.append(dict(raw=base64.b64encode(src).decode(),op=operation,ok=ok,extra=extra or {}))
        add(raw,op());add(raw,op((3,1,2),"reorder"));add(raw,op((2,)));add(four,op((4,1,3)));add(four,op((4,3,2,1),"reorder"))
        rng=random.Random(20270102)
        for i in range(24):
            p=list(range(1,5));rng.shuffle(p)
            if i%2:add(four,op(p[:rng.randrange(1,4)]))
            else:
                if p==[1,2,3,4]:p.reverse()
                add(four,op(p,"reorder"))
        for source,operation in ((one,op((1,))),(raw,op((1,2,3))),(raw,op((1,2,3),"reorder")),(raw,op((3,1),"reorder")),(raw,op((4,))),(raw,op((1,1))),(raw,op(())),(raw,op((0,))),(raw,op((1,),"merge"))):
            add(source,operation,False)
        ordinary=io.BytesIO();writer=PdfWriter();writer.add_blank_page(width=612,height=792);writer.write(ordinary)
        add(ordinary.getvalue(),op((1,)),False)
        # Ordinary incompatible file structure/representation, no renderer
        # or arbitrary object parsing and never source output on refusal.
        for src in (raw+b"\n",raw[:-1],raw.replace(b"%PDF-1.4",b"%PDF-1.5",1),raw.replace(b"/Count 3",b"/Count 2",1),
                    raw.replace(b"/MediaBox [0 0 841.890",b"/MediaBox [0 0 840.890",1),raw.replace(b"/Width 80",b"/Width 79",1),
                    raw.replace(b"/DeviceRGB",b"/DeviceCMYK",1),raw.replace(b"/Type /Catalog",b"/Type /Catalog ",1),
                    raw.replace(b"0000000000 65535 f",b"0000000001 65535 f",1),raw.replace(b"%%EOF",b"%%EOX",1),
                    b"not a PDF",bytes(5*1024*1024+1)):
            add(src,op(),False)
        add(raw,op(),False,{"extra":True})
        # Only a named decode double in this Node test: it checks genuine
        # fixture JPEG bytes and returns independently Pillow-known sizes.
        # Real native createImageBitmap decode is mandatory in browser test.
        known={}
        for source in (raw,four,one):
            for b,_,_,w,h,_ in images(source):known[hashlib.sha256(b).hexdigest()]=[w,h]
        script=r'''
const fs=require("fs"),vm=require("vm"),assert=require("node:assert/strict"),crypto=require("node:crypto").webcrypto;
const c=JSON.parse(fs.readFileSync(0,"utf8"));let out,decoded=0,closed=0;
const ctx={TextEncoder,TextDecoder,Uint8Array,ArrayBuffer,DataView,Blob,crypto,postMessage:v=>out=v,
 createImageBitmap:async blob=>{const digest=Buffer.from(await crypto.subtle.digest("SHA-256",await blob.arrayBuffer())).toString("hex");assert(c.known[digest],"unknown fixture JPEG");const [width,height]=c.known[digest];decoded++;return {width,height,close(){closed++;}};}};ctx.self=ctx;vm.createContext(ctx);
vm.runInContext(fs.readFileSync("web/image_device_worker.js","utf8")+"\n;\n"+fs.readFileSync("web/image_pdf_pages_worker.js","utf8"),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,crypto,document:{querySelector:()=>({})},window:{}};vm.createContext(ui);
vm.runInContext(fs.readFileSync("web/js/image-pdf-pages-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={parse,metadataOK,proofMatches};})();"),ui);const t=ui.__test;
for(const q of [__EN__,__TA__,__REORDER__,__TA_REORDER__])assert(t.parse(q)&&!t.parse(q).invalid,q);
for(const q of ["Extract pages 1, 1 from this image PDF","Reorder pages 5, 2 in this image PDF"])assert.equal(t.parse(q).invalid,true,q);
for(const q of ["How do I reorder PDF pages?","Extract text from this PDF","Create a PDF from these images","Delete page 1 from this PDF"])assert.equal(t.parse(q),null,q);
const ab=b=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);
async function call(raw,action,m){const buffer=ab(raw);out=null;await ctx.onmessage({data:{id:1,action,buffer,operation:m.op,...m.extra}});assert(new Uint8Array(buffer).every(x=>x===0));return out;}
(async()=>{const results=[];
 for(const [i,m] of c.cases.entries()){
  const raw=Buffer.from(m.raw,"base64"),sha=Buffer.from(await crypto.subtle.digest("SHA-256",raw)).toString("hex"),s={size:raw.length},base=decoded;
  const p=await call(raw,"proof",m),v=await call(raw,"edit",m);assert.equal(p.ok,m.ok,JSON.stringify({i,action:"proof",code:p.code}));assert.equal(v.ok,m.ok,JSON.stringify({i,action:"edit",code:v.code}));assert.equal(p.output,undefined);
  if(!v.ok){results.push(null);continue;}
  assert.equal(decoded-base,2*v.sourcePages.length);assert.equal(closed,decoded);assert(t.proofMatches(v,p,s,sha,m.op),i);
  if(i===0){assert(!t.proofMatches({...v,outputSha256:"a".repeat(64)},p,s,sha,m.op));const pages=v.pages.map((x,i)=>i===0?{...x,index:2}:x);assert(!t.proofMatches({...v,pages},p,s,sha,m.op));}
  results.push({...v,output:Buffer.from(v.output).toString("base64")});
 }console.log(JSON.stringify(results));})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN)).replace("__TA__",json.dumps(TA)).replace("__REORDER__",json.dumps(REORDER)).replace("__TA_REORDER__",json.dumps(TA_REORDER))
        p=subprocess.run(["node","-e",script],input=json.dumps(dict(cases=cases,known=known)),text=True,capture_output=True,cwd=im.ROOT,timeout=180)
        self.assertEqual(p.returncode,0,p.stderr[:4000]);out=json.loads(p.stdout);yes=no=0;self.assertEqual(len(out),len(cases))
        for c,v in zip(cases,out):
            if not c["ok"]:self.assertIsNone(v);no+=1;continue
            verify(base64.b64decode(c["raw"]),c["op"],v,base64.b64decode(v["output"]));yes+=1
        print(f"Independent generated-only image PDF page oracle (named decode double): {yes} actual PDF outputs, {no} refusals")
        self.assertEqual((yes,no),(29,23))
if __name__=="__main__":unittest.main()
