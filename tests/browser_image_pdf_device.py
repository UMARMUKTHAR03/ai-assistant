"""Actual generated-only local PDFs, exact visual pages, original/scope denial."""
import base64
import hashlib
import io
import os
import re
import secrets
import struct
import zlib
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

from PIL import Image
from pypdf import PdfReader
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend import image_device,pdf_device
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.browser_image_device import variants

EN="Convert these images to PDF"
TA="இந்த படங்களை ஒரே pdf ஆக மாற்று"
ONE="Convert this image to PDF"
DEVICE="Create PDF on this device. No model or upload."
MISSING="Choose local PNG, JPEG or WebP images. No model needed."
REFUSE="Choose supported local images for private PDF creation. Nothing uploaded."
RED=(255,0,0);GREEN=(0,255,0);BLUE=(0,0,255);YELLOW=(255,255,0);WHITE=(255,255,255)
COLORS={"png":[RED,GREEN,BLUE,WHITE],"jpeg":[BLUE,RED,YELLOW,GREEN],"webp":[BLUE,RED,WHITE,GREEN],"wide":[RED]*4}
DIMS={"png":(80,60),"jpeg":(60,80),"webp":(60,80),"wide":(2048,68)}


def fixture_file(name,raw):
    ext=name.rsplit(".",1)[-1]
    return {"name":name,"mimeType":"image/"+("jpeg" if ext in ("jpg","jpeg") else ext),"buffer":raw}


def near(actual,expected,tol=22):
    assert all(abs(a-b)<=tol for a,b in zip(actual,expected)),(actual,expected)


def verify_pdf(raw,order):
    assert raw.startswith(b'%PDF-1.4\n') and raw.endswith(b'%%EOF\n') and len(raw)<=8*1024*1024
    xref=int(re.search(rb'startxref\n(\d+)\n%%EOF\n$',raw).group(1))
    lines=raw[xref:].splitlines()
    assert lines[0]==b'xref' and lines[1]==b'0 '+str(3+3*len(order)).encode()
    assert lines[2]==b'0000000000 65535 f '
    offsets=[]
    for i,line in enumerate(lines[3:3+2+3*len(order)],start=1):
        assert re.fullmatch(rb'\d{10} 00000 n ',line),line
        offset=int(line[:10]);assert raw[offset:].startswith(f'{i} 0 obj\n'.encode())
        offsets.append(offset)
    assert offsets==sorted(set(offsets)) and offsets[-1]<xref
    # Independently parse the actual produced PDF, not the generator's summary.
    r=PdfReader(io.BytesIO(raw),strict=True)
    assert len(r.pages)==len(order) and not r.is_encrypted
    assert r.trailer.get('/Info') is None and set(r.trailer['/Root'])=={'/Type','/Pages'}
    assert r.trailer['/Root']['/Pages']['/Count']==len(order)
    for page,kind in zip(r.pages,order):
        w,h=DIMS[kind];assert set(page)=={'/Type','/Parent','/MediaBox','/Resources','/Contents'},list(page)
        assert page.extract_text()=='';assert not page.get('/Annots')
        pw,ph=(841.89,595.28) if w>h else (595.28,841.89)
        assert abs(float(page.mediabox.width)-pw)<.002 and abs(float(page.mediabox.height)-ph)<.002
        resources=page['/Resources'];assert set(resources)=={'/XObject'}
        assert set(resources['/XObject'])=={'/Im0'}
        image=resources['/XObject']['/Im0']
        assert set(image)=={'/Type','/Subtype','/Width','/Height','/ColorSpace','/BitsPerComponent','/Filter'}
        assert image['/Subtype']=='/Image' and image['/Filter']=='/DCTDecode' and image['/ColorSpace'] in ('/DeviceRGB','/DeviceGray')
        assert (image['/Width'],image['/Height'])==(w,h) and image['/BitsPerComponent']==8
        embedded=image.get_data()
        assert b'private-fixture' not in embedded
        with Image.open(io.BytesIO(embedded)) as img:
            assert img.format=='JPEG' and img.size==(w,h) and not img.getexif()
            assert 'private-fixture' not in img.info
            pixels=img.convert('RGB')
            for (x,y),expected in zip([(w//4,h//4),(3*w//4,h//4),(w//4,3*h//4),(3*w//4,3*h//4)],COLORS[kind]):near(pixels.getpixel((x,y)),expected)
        scale=min((pw-36)/w,(ph-36)/h)
        dw,dh=round(w*scale,3),round(h*scale,3)
        content=page['/Contents'].get_data().decode('ascii')
        m=re.fullmatch(r'q\n([\d.]+) 0 0 ([\d.]+) ([\d.]+) ([\d.]+) cm\n/Im0 Do\nQ\n',content)
        assert m,content
        actual=[float(x) for x in m.groups()]
        assert all(abs(a-b)<.002 for a,b in zip(actual,[dw,dh,(pw-dw)/2,(ph-dh)/2])),actual
    return r


def pdfjs_render(page,raw):
    """Pinned current application PDF.js, actual synthetic generated JPEG page."""
    assert pdf_device.available(),"standard CI prepares the pinned PDF.js assets"
    data=base64.b64encode(raw).decode()
    result=page.evaluate("""async({prefix,data})=>{
        const lib=await import(prefix+'pdf.min.mjs');lib.GlobalWorkerOptions.workerSrc=prefix+'pdf.worker.min.mjs';
        const bytes=Uint8Array.from(atob(data),x=>x.charCodeAt(0));
        const task=lib.getDocument({data:bytes,isEvalSupported:false,useWasm:false,disableFontFace:true,useSystemFonts:false,disableRange:true,disableStream:true,disableAutoFetch:true,isImageDecoderSupported:false,stopAtErrors:true});
        try{
            const pdf=await task.promise, p=await pdf.getPage(1),vp=p.getViewport({scale:.5});
            const c=document.createElement('canvas');c.width=Math.ceil(vp.width);c.height=Math.ceil(vp.height);
            const ctx=c.getContext('2d',{willReadFrequently:true});
            await p.render({canvas:c,canvasContext:ctx,viewport:vp}).promise;
            const color=(x,y)=>Array.from(ctx.getImageData(x,y,1,1).data);
            return {pages:pdf.numPages,w:c.width,h:c.height,margin:color(1,1),quads:[color(Math.floor(c.width/4),Math.floor(c.height/4)),color(Math.floor(c.width*3/4),Math.floor(c.height/4)),color(Math.floor(c.width/4),Math.floor(c.height*3/4)),color(Math.floor(c.width*3/4),Math.floor(c.height*3/4))]};
        }finally{await task.destroy();}
    }""",{"prefix":pdf_device.PREFIX,"data":data})
    assert result['pages']==3 and result['w']>result['h'],result
    near(result['margin'][:3],WHITE)
    for a,b in zip(result['quads'],COLORS['png']):near(a[:3],b)


def exercise(browser,origin,w,h,touch,engine,ready,fixtures):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];dialogs=[];downloads=[];held=[];delay=[False]
    def guard(route):
        u=route.request.url
        if route.request.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):return route.continue_()
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(u.endswith(x) for x in ("/api/chat","/api/attachments","/api/provider","/api/transcribe","/api/tts","/api/image","/api/current-clock","/api/math-solve")):
            sent.append(u);return route.abort()
        if route.request.method=="POST" and u.endswith("/api/workspace") and route.request.post_data_json.get("action") not in {"list","favorite-state"}:
            sent.append("workspace "+route.request.post_data_json.get("action",""));return route.abort()
        if route.request.method=="GET" and u.endswith("/api/session") and delay[0]:
            delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic PDF fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialogs.append(d.message),d.dismiss()));p.on("download",lambda d:downloads.append(d.suggested_filename))
    p.add_init_script(r"""(()=>{const Real=window.Worker;window.pdfComposeWorkers={created:0,terminated:0};window.pdfComposeBlobs=new Set();
        window.Worker=class extends Real{constructor(...a){super(...a);this.compose=String(a[0]).includes('/image-device/')&&String(a[0]).includes('/compose-');if(this.compose)pdfComposeWorkers.created++;}terminate(){if(this.compose){this.compose=false;pdfComposeWorkers.terminated++;}return super.terminate();}};
        const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);URL.createObjectURL=v=>{const u=create(v);if(v instanceof Blob&&(v.type==='image/jpeg'||v.type==='application/pdf'))pdfComposeBlobs.add(u);return u;};URL.revokeObjectURL=u=>{pdfComposeBlobs.delete(u);return revoke(u);};})();""")
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&imagePdfAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    d=p.get_by_role("dialog",name="Create PDF from images on device",exact=True);field=p.locator("#message");picker=p.locator("#attachments")
    send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#image-pdf-recipient-description")
    choose=d.get_by_label("Choose local images",exact=True);status=d.get_by_role("status");download=d.get_by_role("button",name="Download PDF",exact=True)
    def close(action=None):
        (action or (lambda:tap(d.get_by_role("button",name="Cancel",exact=True))))()
        expect(p.locator(".image-pdf-dialog")).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>pdfComposeWorkers.created===pdfComposeWorkers.terminated&&pdfComposeBlobs.size===0",timeout=10000)
    def fits():
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}"),d.evaluate("d=>({w:d.clientWidth,scroll:d.scrollWidth,viewport:innerWidth})")
    def begin(command,desc):
        field.fill(command);expect(hint).to_have_text(desc);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","image-pdf-recipient-description")
        tap(send);expect(d).to_be_visible();assert field.input_value()==command;fits()
    def run(count):
        tap(d.get_by_role("button",name="Create PDF",exact=True));expect(d.get_by_text("Verified image-only PDF",exact=True)).to_be_visible(timeout=45000)
        expect(download).to_be_enabled();assert d.locator(".image-pdf-page img").count()==count
        assert d.evaluate("d=>Array.from(d.querySelectorAll('.image-pdf-page img')).every(i=>i.complete&&i.naturalWidth>0&&i.naturalHeight>0)");fits()
    def verify(order,inputs):
        for raw in inputs:assert hashlib.sha256(raw).hexdigest() in d.inner_text()
        with p.expect_download(timeout=30000) as event:tap(download)
        dl=event.value;assert dl.suggested_filename=="images.pdf",dl.suggested_filename
        raw=Path(dl.path()).read_bytes();assert hashlib.sha256(raw).hexdigest() in d.inner_text()
        verify_pdf(raw,order);expect(status).to_contain_text("Original images and your chat draft are unchanged.")
        return raw
    def clear():
        p.evaluate("()=>clearAttachments()");field.fill("")
    def draft_hashes(inputs):
        actual=p.evaluate("""async()=>Promise.all(selectedFiles.map(async f=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await f.arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('')))""")
        assert actual==[hashlib.sha256(x).hexdigest() for x in inputs]
    def choose_three():
        choose.set_input_files([fixture_file("first.png",fixtures["png"]),fixture_file("second.jpg",fixtures["jpeg"]),fixture_file("third.webp",fixtures["webp"])])
    # Exact old single-image wording now opens the local private tool for
    # explicitly selected local files. Ordinary server conversion remains.
    picker.set_input_files(fixture_file("source.png",fixtures["png"]));begin(" \n"+ONE+" \n",DEVICE);run(1);verify(["png"],[fixtures["png"]]);draft_hashes([fixtures["png"]]);close();clear()
    # Real mixed supported encodings, explicit actual order, EXIF, alpha.
    inputs=[fixtures[x] for x in ("png","jpeg","webp")]
    if w==390:
        field.fill(EN);expect(hint).to_have_text(MISSING)
    picker.set_input_files([fixture_file("alpha.png",inputs[0]),fixture_file("rotated.jpg",inputs[1]),fixture_file("தமிழ்.webp",inputs[2])])
    begin(EN,DEVICE);run(3);raw=verify(["png","jpeg","webp"],inputs);draft_hashes(inputs)
    if w==1363 and not ready:pdfjs_render(p,raw)
    tap(d.get_by_role("button",name="Move page 3 up",exact=True));expect(d.get_by_text("Verified image-only PDF",exact=True)).to_be_hidden()
    run(3);verify(["png","webp","jpeg"],inputs);draft_hashes(inputs);close();clear()
    begin(TA,MISSING);choose_three();run(3);verify(["png","jpeg","webp"],inputs);close();clear()
    # Unsupported source cannot leak into ordinary provider upload path.
    p.evaluate("""()=>{selectedFiles=[new File(['not an image'],'saved.png',{type:'image/png'})];renderAttachments();syncSendButton();}""")
    field.fill(ONE);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file sent");expect(d).to_have_count(0);clear()
    field.fill("Explain how an image PDF works");expect(hint).to_be_hidden()
    if not ready:expect(send).to_be_disabled()
    clear();begin(ONE,MISSING);choose.set_input_files(fixture_file("animated.png",fixtures["apng"]))
    tap(d.get_by_role("button",name="Create PDF",exact=True));expect(status).to_contain_text("Animated or multi-picture images")
    expect(d.get_by_text("Verified image-only PDF",exact=True)).to_be_hidden();close();clear()
    if w==1363:
        # Current private composer suffix must not expose old worker load or
        # render operations, including prototype-like input-type values.
        result=p.evaluate("""async url=>{const worker=new Worker(url);try{const send=(m)=>new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('worker timeout')),10000);worker.onmessage=e=>{clearTimeout(timer);resolve(e.data)};worker.postMessage(m);});
          return [await send({id:1,kind:'load',buffer:new ArrayBuffer(50),type:'png'}),await send({id:2,kind:'render'}),await send({id:3,action:'compose',buffers:[new ArrayBuffer(50)],types:['toString']})];
        }finally{worker.terminate();}}""",image_device.PDF_URL)
        assert [r["code"] for r in result]==["settings","settings","size"] and all(r["ok"] is False for r in result),result
        begin(ONE,MISSING);choose.set_input_files(fixture_file("wide.png",fixtures["wide"]));run(1);verify(["wide"],[fixtures["wide"]]);close();clear()
        begin(EN,MISSING)
        choose.set_input_files([fixture_file("alpha.png",fixtures["png"]),fixture_file("photo.jpg",fixtures["jpeg"]),fixture_file("page.webp",fixtures["webp"]),fixture_file("wide.png",fixtures["wide"])])
        run(4);verify(["png","jpeg","webp","wide"],inputs+[fixtures["wide"]]);close();clear()
        # Genuine same physical source selected twice is distinct File
        # objects but indistinguishable provenance, so refuses before decode.
        begin(EN,MISSING)
        with TemporaryDirectory() as tmp:
            duplicate=Path(tmp)/"same.png";duplicate.write_bytes(fixtures["png"])
            choose.set_input_files(str(duplicate));choose.set_input_files(str(duplicate))
            tap(d.get_by_role("button",name="Create PDF",exact=True));expect(status).to_contain_text("These selections identify the same image.")
        expect(d.get_by_text("Verified image-only PDF",exact=True)).to_be_hidden();close();clear()
        if ready:
            picker.set_input_files([fixture_file("page"+str(i)+".png",fixtures["png"]) for i in range(5)])
            field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file sent");expect(d).to_have_count(0);clear()
            picker.set_input_files([fixture_file("picture.png",fixtures["png"]),{"name":"file.pdf","mimeType":"application/pdf","buffer":b"%PDF-1.4"}])
            field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file sent");expect(d).to_have_count(0);clear()

        begin(EN,MISSING);choose.set_input_files([fixture_file("too-wide.png",fixtures["oversize"]),fixture_file("okay.png",fixtures["png"])])
        tap(d.get_by_role("button",name="Create PDF",exact=True));expect(status).to_contain_text("4096-side")
        expect(d.get_by_text("Verified image-only PDF",exact=True)).to_be_hidden();close();clear()
        begin(EN,MISSING);choose.set_input_files([fixture_file("aggregate1.png",fixtures["aggregate"]),fixture_file("aggregate2.png",fixtures["aggregate"])])
        tap(d.get_by_role("button",name="Create PDF",exact=True));expect(status).to_contain_text("aggregate input or decoded pixel limits")
        expect(d.get_by_text("Verified image-only PDF",exact=True)).to_be_hidden();close();clear()
        # Byte mutation after reviewing, then actual current owner replacement.
        begin(EN,MISSING);choose_three();run(3);before=len(downloads)
        p.evaluate("""()=>{window.realPdfRead=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){return realPdfRead.call(this,f.name==='first.png'?new Blob([new Uint8Array(f.size)]):f);};}""")
        tap(download);expect(status).to_contain_text("A selected image changed.");assert len(downloads)==before
        p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=realPdfRead;delete window.realPdfRead;}")
        run(3);close();clear()
    begin(EN,MISSING);choose_three();run(3);before=len(downloads);delay[0]=True;tap(download)
    p.wait_for_function("()=>document.querySelector('.image-pdf-dialog [role=status]').textContent.includes('Rechecking')")
    until=monotonic()+8
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    close(lambda:p.evaluate("()=>switchThread('__temp__')"))
    try:held.pop().continue_()
    except Exception:pass
    p.wait_for_timeout(300);assert len(downloads)==before and p.evaluate("()=>!imagePdfAllowed()")
    if w==390:
        # Actual synthetic owner change while the final embedded JPEG preview
        # has begun but its native image load is held. The previously verified
        # cookie is now stale; reviewed/visible must never transition.
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>imagePdfAllowed()")
        clear();begin(ONE,MISSING);choose.set_input_files(fixture_file("preview.png",fixtures["png"]));before=len(downloads)
        p.evaluate("""()=>{const d=document.querySelector('.image-pdf-dialog'),result=d.querySelector(':scope>section');
            const hp=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.pdfRaceVisible=0;
            Object.defineProperty(result,'hidden',{configurable:true,get(){return hp.get.call(this)},set(v){if(v===false)pdfRaceVisible++;return hp.set.call(this,v)}});
            const proto=HTMLImageElement.prototype,native=Object.getOwnPropertyDescriptor(proto,'src');window.pdfPreviewNativeSrc=native;
            Object.defineProperty(proto,'src',{...native,set(v){if(this.alt.startsWith('Embedded JPEG preview')&&!window.heldPdfPreview){window.heldPdfPreview={img:this,url:v};return;}return native.set.call(this,v);}});
        }""")
        tap(d.get_by_role("button",name="Create PDF",exact=True));p.wait_for_function("()=>Boolean(window.heldPdfPreview)")
        expect(d.get_by_text("Verified image-only PDF",exact=True)).to_be_hidden();assert p.evaluate("()=>pdfRaceVisible===0")
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Preview race synthetic other account","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies())
            p.evaluate("()=>pdfPreviewNativeSrc.set.call(heldPdfPreview.img,heldPdfPreview.url)")
            expect(p.locator(".image-pdf-dialog")).to_have_count(0,timeout=20000)
            assert p.evaluate("()=>pdfRaceVisible===0") and len(downloads)==before
            p.wait_for_function("()=>pdfComposeWorkers.created===pdfComposeWorkers.terminated&&pdfComposeBlobs.size===0",timeout=10000)
        finally:
            p.evaluate("()=>Object.defineProperty(HTMLImageElement.prototype,'src',pdfPreviewNativeSrc)")
            other.close()
    if w==1363:
        p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>imagePdfAllowed()")
        clear();begin(EN,MISSING);choose_three();run(3);before=len(downloads)
        other=browser.new_context()
        try:
            r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Other synthetic account","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
            assert r.ok,r.text();c.add_cookies(other.cookies());tap(download)
            expect(p.locator(".image-pdf-dialog")).to_have_count(0,timeout=20000);assert len(downloads)==before
        finally:other.close()
    assert not outside and not sent and not errors and not dialogs,(outside,sent,errors,dialogs)
    assert p.evaluate("()=>pdfComposeWorkers.created===pdfComposeWorkers.terminated&&pdfComposeBlobs.size===0")
    c.close();print(f"PASS {engine} {'ready' if ready else 'keyless'} {w}: actual PDF page/embedded pixels/metadata/xref, local EN/Tamil/reorder, alpha/EXIF, cancellation and owner/source refusal, zero upload/provider/external.",flush=True)


def main():
    fixtures=variants()
    buf=io.BytesIO();Image.new("RGB",(3000,100),RED).save(buf,"PNG");fixtures["wide"]=buf.getvalue()
    ihdr=bytearray(fixtures["png"][12:29]);ihdr[4:8]=struct.pack(">I",4096);ihdr[8:12]=struct.pack(">I",2048)
    fixtures["aggregate"]=fixtures["png"][:12]+ihdr+struct.pack(">I",zlib.crc32(ihdr)&0xffffffff)+fixtures["png"][33:]
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        widths={int(x) for x in os.getenv("IMAGE_PDF_WIDTHS","1363,390,320").split(",")}
        for engine in os.getenv("IMAGE_PDF_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and (engine!="chromium" or 1363 not in widths):continue
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.accounts=Accounts(Path(tmp)/(engine+("-ready" if ready else "-keyless")),lambda path:Chat(path,Adapter(ready)));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(1363,936,False)] if ready else [(1363,936,False),(390,844,True),(320,640,True)]):
                            if w in widths:exercise(browser,origin,w,h,touch,engine,ready,fixtures)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()

if __name__=="__main__":main()
