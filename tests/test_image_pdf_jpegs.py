"""Independent exact embedded JPEG export oracle from the supported canonical source."""
import base64,hashlib,io,json,random,subprocess,unittest
from PIL import Image
from pypdf import PdfWriter
from backend import image_device as im
from tests.test_mithi_assets import Handler
from tests.test_image_pdf_pages import images,make_pdf,IMAGES
EN="Export JPEGs from pages 3, 1 of this image PDF"
TA="இந்த image PDF கோப்பில் பக்கங்கள் 3, 1 இன் JPEG கோப்புகளை ஏற்றுமதி செய்"
ALL="Export JPEGs from pages 3, 1, 2 of this image PDF"
ONE="Export JPEG from page 1 of this image PDF"
def op(pages=(3,1)):return dict(pages=list(pages))
def verify(raw,operation,v,outputs):
    src=images(raw);want=[src[n-1] for n in operation["pages"]]
    assert len(outputs)==len(want)
    assert v["sourceSize"]==len(raw) and v["sourceSha256"]==hashlib.sha256(raw).hexdigest()
    assert v["operation"]==operation
    assert v["sourcePixels"]==sum(w*h for _,_,_,w,h,_ in src) and v["sourceEncoded"]==sum(len(b) for b,*_ in src)
    for i,(b,box,draw,w,h,color) in enumerate(src):
        p=v["sourcePages"][i];assert p["index"]==i+1 and p["w"]==w and p["h"]==h and p["color"]==color and p["length"]==len(b) and p["imageSha256"]==hashlib.sha256(b).hexdigest()
        assert (p["pageW"],p["pageH"])==(float(box.width),float(box.height))
    for i,(p,(b,_,_,w,h,color),copy) in enumerate(zip(v["pages"],want,outputs)):
        assert p==v["sourcePages"][operation["pages"][i]-1] and copy==b
        assert hashlib.sha256(copy).hexdigest()==p["imageSha256"]
        with Image.open(io.BytesIO(copy)) as image:image.load();assert image.format=="JPEG" and image.size==(w,h) and image.mode==("L" if color==1 else "RGB")
class ImagePdfJpegsTests(unittest.TestCase):
    def test_exact_immutable_asset(self):
        raw=im.JPEGS_SUFFIX.read_bytes();base=im.WORKER.read_bytes()
        old=im.PAGES_SUFFIX.read_bytes();anchor=b"async function result(buffer,op,action){"
        self.assertEqual(raw.split(b"const jpegOperationOK=",1)[0],old.split(anchor,1)[0])
        self.assertEqual((len(raw),hashlib.sha256(raw).hexdigest()),(im.JPEGS_SUFFIX_BYTES,im.JPEGS_SUFFIX_SHA))
        self.assertIn(im.JPEGS_URL,(im.ROOT/"web/js/image-pdf-jpegs-tools.js").read_text())
        self.assertIn("web/image_pdf_jpegs_worker.js -text",(im.ROOT/".gitattributes").read_text().splitlines())
        for path,w in ((im.URL,base),(im.PDF_URL,base+b"\n;\n"+im.PDF_SUFFIX.read_bytes()),(im.PAGES_URL,base+b"\n;\n"+old),(im.JPEGS_URL,base+b"\n;\n"+raw)):
            h=Handler(path);self.assertTrue(im.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),w)
            for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):self.assertIn(policy,h.out["Content-Security-Policy"])
            if path==im.JPEGS_URL:self.assertEqual((len(w),hashlib.sha256(w).hexdigest()),(im.JPEGS_BUNDLE_BYTES,im.JPEGS_BUNDLE_SHA))
        for path,method,headers,code in ((im.JPEGS_URL+"?source=x","GET",{},404),(im.JPEGS_URL,"POST",{},405),(im.JPEGS_URL,"HEAD",{},200),(im.JPEGS_URL,"GET",{"Content-Length":"1"},400),(im.JPEGS_URL,"GET",{"Origin":"https://bad.invalid"},403)):
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(im.handle(h));self.assertEqual(h.status,code)
    def test_closed_recognizer_exact_output_and_unsupported_formats(self):
        raw=make_pdf();four=make_pdf(IMAGES);one=make_pdf(IMAGES[:1]);cases=[]
        def add(src,operation,ok=True,extra=None):cases.append(dict(raw=base64.b64encode(src).decode(),op=operation,ok=ok,extra=extra or {}))
        add(raw,op());add(raw,op((3,1,2)));add(raw,op((2,)));add(four,op((4,1,3)));add(four,op((4,3,2,1)));add(one,op((1,)));add(raw,op((1,2,3)))
        rng=random.Random(20270102)
        for i in range(24):
            order=list(range(1,5));rng.shuffle(order);add(four,op(order[:rng.randrange(1,5)]))
        for source,operation in ((one,op((2,))),(raw,op((4,))),(raw,op((1,1))),(raw,op(())),(raw,op((0,))),(raw,{"pages":[1],"kind":"extract"})):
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
vm.runInContext(fs.readFileSync("web/image_device_worker.js","utf8")+"\n;\n"+fs.readFileSync("web/image_pdf_jpegs_worker.js","utf8"),ctx);
const ui={TextEncoder,TextDecoder,ArrayBuffer,DataView,Uint8Array,crypto,document:{querySelector:()=>({})},window:{}};vm.createContext(ui);
vm.runInContext(fs.readFileSync("web/js/image-pdf-jpegs-tools.js","utf8").replace(/\}\)\(\);\s*$/,"globalThis.__test={parse,metadataOK,proofMatches};})();"),ui);const t=ui.__test;
for(const q of [__EN__,__TA__,__ALL__,__ONE__])assert(t.parse(q)&&!t.parse(q).invalid,q);
for(const q of ["Export JPEGs from pages 1, 1 of this image PDF","Export JPEGs from pages 5, 2 of this image PDF"])assert.equal(t.parse(q).invalid,true,q);
for(const q of ["How do I export JPEGs from PDF pages?","Extract text from this PDF","Create a PDF from these images","Extract pages 3, 1 from this image PDF","Reorder pages 3, 1, 2 in this image PDF"])assert.equal(t.parse(q),null,q);
const ab=b=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength);
async function call(raw,action,m){const buffer=ab(raw);out=null;await ctx.onmessage({data:{id:1,action,buffer,operation:m.op,...m.extra}});assert(new Uint8Array(buffer).every(x=>x===0));return out;}
(async()=>{const results=[];
 for(const [i,m] of c.cases.entries()){
  const raw=Buffer.from(m.raw,"base64"),sha=Buffer.from(await crypto.subtle.digest("SHA-256",raw)).toString("hex"),s={size:raw.length},base=decoded;
  const p=await call(raw,"proof",m),v=await call(raw,"extract",m);assert.equal(p.ok,m.ok,JSON.stringify({i,action:"proof",code:p.code}));assert.equal(v.ok,m.ok,JSON.stringify({i,action:"extract",code:v.code}));assert.equal(p.outputs,undefined);
  if(!v.ok){results.push(null);continue;}
  assert.equal(decoded-base,2*v.sourcePages.length);assert.equal(closed,decoded);assert(t.proofMatches(v,p,s,sha,m.op),i);
  if(i===0){assert(!t.proofMatches({...v,sourceSha256:"a".repeat(64)},p,s,sha,m.op));const pages=v.pages.map((x,i)=>i===0?{...x,index:2}:x);assert(!t.proofMatches({...v,pages},p,s,sha,m.op));}
  results.push({...v,outputs:v.outputs.map(x=>Buffer.from(x).toString("base64"))});
 }console.log(JSON.stringify(results));})().catch(e=>{console.error(e);process.exit(1)});
'''.replace("__EN__",json.dumps(EN)).replace("__TA__",json.dumps(TA)).replace("__ALL__",json.dumps(ALL)).replace("__ONE__",json.dumps(ONE))
        p=subprocess.run(["node","-e",script],input=json.dumps(dict(cases=cases,known=known)),text=True,capture_output=True,cwd=im.ROOT,timeout=180)
        self.assertEqual(p.returncode,0,p.stderr[:4000]);out=json.loads(p.stdout);yes=no=0;self.assertEqual(len(out),len(cases))
        for c,v in zip(cases,out):
            if not c["ok"]:self.assertIsNone(v);no+=1;continue
            verify(base64.b64decode(c["raw"]),c["op"],v,[base64.b64decode(x) for x in v["outputs"]]);yes+=1
        print(f"Independent exact embedded JPEG oracle (named decode double): {yes} actual selected JPEG groups, {no} refusals")
        self.assertEqual((yes,no),(31,20))
if __name__=="__main__":unittest.main()
