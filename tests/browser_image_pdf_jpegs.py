"""Actual native canonical image-PDF embedded JPEG exports, original bytes."""
import hashlib,json,os,re,secrets,io
from PIL import Image
from pypdf import PdfWriter
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts,digest
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.image_device import PDF_URL,JPEGS_URL
from tests.browser_workspace_entry import Quiet
from tests.browser_current_clock import Adapter
from tests.test_sky_local_tool_preview import pending_task
from tests.test_image_pdf_jpegs import EN,TA,ALL,ONE,op,verify,images,make_pdf
DEVICE="Review original embedded JPEGs on this device. No model or upload."
MISSING="Choose one local supported image PDF to export JPEGs. No model needed."
REFUSE="Use one exact embedded JPEG Export command. Nothing uploaded."
MIME="application/pdf"
def file(name,raw):return {"name":name,"mimeType":MIME,"buffer":raw}
def photos():
    out=[]
    for i,(size,color) in enumerate([((80,60),"red"),((32,64),"green"),((50,50),"blue")]):
        b=io.BytesIO();Image.new("RGB",size,color).save(b,"PNG");out.append({"name":f"page-{i+1}.png","mimeType":"image/png","buffer":b.getvalue()})
    return out
class PageQuiet(Quiet):
    def send_response(self,code,message=None):
        if self.command=="GET" and self.path==JPEGS_URL:self.server.page_http.append(int(code))
        return super().send_response(code,message)
def native_observation(v):
    if (not isinstance(v,dict) or set(v)!={"id","kind","action","sourceMode","sourcePages","outputPages","read","cap"}
        or not all(type(v[k]) is int for k in ("id","sourcePages","outputPages","read","cap"))
        or v["id"]<1 or not 1<=v["sourcePages"]<=4 or not 1<=v["read"]<=v["cap"]):return False
    n,k,cap=v["sourcePages"],v["outputPages"],v["cap"]
    if v["kind"]=="compose":return v["action"]=="compose" and v["sourceMode"]=="compose" and k==0 and cap==4*n
    if v["sourceMode"]=="trailing-byte":
        return v["kind"]=="jpegs" and v["action"] in {"proof","extract"} and k==0 and cap==n
    if v["sourceMode"]!="canonical":return False
    return v["kind"]=="jpegs" and v["action"] in {"proof","extract"} and k==0 and cap==2*n

def observe(p):
    p.add_init_script("window.pageNativeExpected="+json.dumps({"compose":PDF_URL,"jpegs":JPEGS_URL})+";"+r"""(()=>{
      const Real=window.Worker;window.pageWorkers={created:0,terminated:0,new:0};window.pageResult=null;window.composeResult=null;
      // Test-only browser observation of the exact generated fixture inputs.
      // The production worker still performs its own native decode and all
      // verification; no production route or permission changes.
      let nativeSerial=0,expectedCompose=[];
      const nativeActive=new Map(),nativeTrace=[],explicitURLs=new Set(),nativeReads=new Map(),knownPDFs=[];let trailingPDF=null;
      function trace(v){if(nativeTrace.length<160)nativeTrace.push(v);}
      const sameBytes=(buffer,expected)=>buffer instanceof ArrayBuffer&&buffer.byteLength===expected.length&&new Uint8Array(buffer).every((v,i)=>v===expected[i]);
      window.pageNativeComposeInputs=rows=>{
        if(!Array.isArray(rows)||rows.length<1||rows.length>4||rows.some(row=>!Array.isArray(row)||row.length<12||row.length>65536))throw Error("Fixture input shape");
        expectedCompose=rows.map(row=>Uint8Array.from(row));
      };
      window.pageNativeRememberPDF=({bytes,pages})=>{
        if(!Array.isArray(bytes)||bytes.length<22||bytes.length>262144||!Number.isInteger(pages)||pages<1||pages>4||knownPDFs.length>=2)throw Error("Fixture PDF shape");
        knownPDFs.push({bytes:Uint8Array.from(bytes),pages});
      };
      window.pageNativeRememberTrailing=bytes=>{
        if(trailingPDF||!Array.isArray(bytes)||bytes.length<23||bytes.length>262145||bytes.at(-1)!==10)throw Error("Fixture trailing byte shape");
        const source=knownPDFs.find(v=>bytes.length===v.bytes.length+1&&v.bytes.every((b,i)=>bytes[i]===b));
        if(!source)throw Error("Fixture trailing byte source");
        trailingPDF={bytes:Uint8Array.from(bytes),pages:source.pages};
      };
      function nativePlan(kind,m){
        const empty={sourceMode:"none",sourcePages:0,outputPages:0,nativeCap:0};
        if(m?.id!==1)return empty;
        if(kind==="compose"){
          if(m.action!=="compose"||Object.keys(m).sort().join(",")!=="action,buffers,id,types"||
             !Array.isArray(m.buffers)||!Array.isArray(m.types)||!expectedCompose.length||
             m.buffers.length!==expectedCompose.length||m.types.length!==expectedCompose.length||
             !m.types.every(t=>t==="png")||!m.buffers.every((buffer,i)=>sameBytes(buffer,expectedCompose[i])))return empty;
          // generatedImage: source createImageBitmap, encode() reads the
          // native JPEG Blob, generatedImage reads the sanitized Blob, then
          // re-parses it and reads verified.blob. Four native access sites
          // per exact synthetic source, not one presumed inspector GET.
          const n=expectedCompose.length;return {sourceMode:"compose",sourcePages:n,outputPages:0,nativeCap:4*n};
        }
        if(kind==="jpegs"){
          if(!["proof", "extract"].includes(m.action)||Object.keys(m).sort().join(",")!=="action,buffer,id,operation")return empty;
          const canonical=knownPDFs.find(v=>sameBytes(m.buffer,v.bytes)),trailing=!canonical&&trailingPDF&&sameBytes(m.buffer,trailingPDF.bytes);
          const source=canonical||(trailing?trailingPDF:null);if(!source)return empty;
          const op=m.operation;
          if(!op||Object.keys(op).sort().join(",")!=="pages"||
             !Array.isArray(op.pages)||op.pages.length<1||op.pages.length>4||new Set(op.pages).size!==op.pages.length||
             !op.pages.every(n=>Number.isSafeInteger(n)&&n>=1&&n<=4))return empty;
          // Exactly one predeclared trailing-LF fixture reaches only
          // sanitized Blob.arrayBuffer before exact end-of-file refusal.
          if(trailing)return {sourceMode:"trailing-byte",sourcePages:source.pages,outputPages:0,nativeCap:source.pages};
          // Both proof/extract run recognize(source,true): one sanitized
          // Blob.arrayBuffer and one createImageBitmap per original JPEG.
          // Extraction slices verified bytes; no output Blob read site.
          const n=source.pages;return {sourceMode:"canonical",sourcePages:n,outputPages:0,nativeCap:2*n};
        }
        return empty;
      }
      window.pageNativeDiagnostic=url=>({explicitPageURL:explicitURLs.has(url),
        active:[...nativeActive.values()],trace:nativeTrace.slice(-24)});
      window.pageNativeSummary=()=>nativeTrace.filter(v=>v.event==="post").map(({id,kind,action,sourceMode,sourcePages,outputPages,nativeCap})=>({id,kind,action,sourceMode,sourcePages,outputPages,nativeCap}));
      window.pageNativeAllow=url=>{
        // URL shape and same exact requesting frame/type/engine are also
        // required by the Python guard before this test-only reservation.
        if(typeof url!=="string"||!url.startsWith("blob:"+location.origin+"/")||
           !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(url.slice(("blob:"+location.origin+"/").length))||
           explicitURLs.has(url)||nativeActive.size!==1)return null;
        const v=[...nativeActive.values()][0],seen=nativeReads.get(v.id);
        if(!seen||!v.nativeCap||v.nativeCap>16||seen.size>=v.nativeCap||seen.has(url))return null;
        seen.add(url);v.nativeReads=seen.size;
        return {id:v.id,kind:v.kind,action:v.action,sourceMode:v.sourceMode,sourcePages:v.sourcePages,outputPages:v.outputPages,read:v.nativeReads,cap:v.nativeCap};
      };

      window.Worker=class extends Real{constructor(...a){super(...a);const u=String(a[0]);this.page=u.includes('/image-device/')&&(u.includes('/jpegs-')||u.includes('/compose-'));
       if(this.page){this.nativeId=++nativeSerial;
         const parsed=new URL(u,location.href);
         this.nativeKind=Object.entries(window.pageNativeExpected).find(([k,path])=>parsed.origin===location.origin&&parsed.pathname===path&&!parsed.search&&!parsed.hash)?.[0]||"unknown";
         trace({event:"worker",id:this.nativeId,kind:this.nativeKind});
         pageWorkers.created++;if(u.includes('/jpegs-'))pageWorkers.new++;this.addEventListener('message',e=>{
         const v=e.data;trace({event:"result",id:this.nativeId,worker:this.nativeKind,ok:v?.ok===true,code:typeof v?.code==="string"?v.code.slice(0,32):null});
         nativeActive.delete(this.nativeId);nativeReads.delete(this.nativeId);

         if(e.data?.ok===true&&e.data.kind==='composed')composeResult=e.data;
         if(e.data?.ok===true&&e.data.kind==='image-pdf-jpegs-proof'&&window.pageTamper==='proof'){window.pageTamper=null;e.data.sourceSha256='a'.repeat(64);}
         if(e.data?.ok===true&&e.data.kind==='image-pdf-jpegs-extract'){
           pageResult=e.data;
           if(window.pageTamper==='order'){window.pageTamper=null;pageResult.pages[0].index=2;}
           else if(window.pageTamper==='bytes'){window.pageTamper=null;new Uint8Array(pageResult.outputs[0])[30]^=1;}
         }
       });}}
       postMessage(...args){if(this.page){
         const m=args[0],v={id:this.nativeId,kind:this.nativeKind,action:["compose","proof","edit","extract"].includes(m?.action)?m.action:"other",
           images:Array.isArray(m?.buffers)?m.buffers.length:null,sourceBytes:Array.isArray(m?.buffers)?m.buffers.map(x=>x?.byteLength):m?.buffer?.byteLength??null,
           ...(this.nativePosted?{sourceMode:"none",sourcePages:0,outputPages:0,nativeCap:0}:nativePlan(this.nativeKind,m)),nativeReads:0};
         this.nativePosted=true;
         nativeActive.set(this.nativeId,v);nativeReads.set(this.nativeId,new Set());trace({event:"post",...v});
       }return super.postMessage(...args);}
       terminate(){if(this.page){trace({event:"terminate",id:this.nativeId,worker:this.nativeKind});nativeActive.delete(this.nativeId);nativeReads.delete(this.nativeId);this.page=false;pageWorkers.terminated++;}return super.terminate();}};
      const make=URL.createObjectURL,revoke=URL.revokeObjectURL,issued=new Map();window.pageBlobs=new Set();
      URL.createObjectURL=function(blob){
        const url=Reflect.apply(make,this,arguments),candidates=[];explicitURLs.add(url);
        for(const data of [composeResult,pageResult])if(data){
          if(blob instanceof Blob&&blob.type==='application/pdf'&&blob.size===(data.size??data.outputSize))candidates.push(data.sha256??data.outputSha256);
          if(blob instanceof Blob&&blob.type==='image/jpeg')for(const r of data.pages)if(blob.size===r.length)candidates.push(r.imageSha256);
        }
        if(candidates.length){
          pageBlobs.add(url);
          issued.set(url,blob.arrayBuffer().then(b=>crypto.subtle.digest('SHA-256',b)).then(h=>candidates.includes(Array.from(new Uint8Array(h),x=>x.toString(16).padStart(2,'0')).join(''))).catch(()=>false));
        }
        return url;
      };
      URL.revokeObjectURL=u=>{pageBlobs.delete(u);return revoke.call(URL,u);};
      window.pageVerifiedBlob=async url=>{if(!issued.has(url))return false;let tm;try{return await Promise.race([issued.get(url),new Promise(r=>tm=setTimeout(()=>r(false),2000))]);}finally{clearTimeout(tm);}};
    })()""")
def exercise(browser,server,origin,w,ready):
    touch=w<=390
    c=browser.new_context(viewport={"width":w,"height":844 if touch else 936},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];downloads=[];ordinary=[];nativeRejects=[];nativeAllowed=[];allow=[False];held=[];delay=[False];asset_start=len(server.page_http);assets=[]
    def guard(route):
        req=route.request;url=req.url
        if req.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",url):
            try:valid=not req.is_navigation_request() and req.frame.evaluate("url=>window.pageVerifiedBlob?.(url)",url) is True
            except Exception:valid=False
            if valid:return route.continue_()
            # Actual modern WebKit diagnostic proves native createImageBitmap
            # uses a same-page same-origin UUID blob xhr before the exact
            # pinned worker can finish. Only the byte-matched synthetic
            # worker job's bounded native reads may continue. This is not
            # an HTTP/network exception or a weakened page-output digest.
            if browser.browser_type.name=="webkit" and req.resource_type=="xhr" and not req.is_navigation_request():
                try:
                    native=req.frame.evaluate("url=>window.pageNativeAllow?.(url)",url) if req.frame==p.main_frame else None
                except Exception:native=None
                if native_observation(native):
                    nativeAllowed.append(native);return route.continue_()
            # Unknown local blobs still abort. Record classification only,
            # never raw URL, source content, cookie or account identity.
            diagnostic={"scheme":"blob","sameOriginUuid":True,"method":req.method,"resourceType":req.resource_type,"navigation":req.is_navigation_request(),"verifiedPageDigest":False}
            try:diagnostic["frameIsPage"]=req.frame==p.main_frame
            except Exception:diagnostic["frameIsPage"]=None
            try:diagnostic["native"]=p.evaluate("url=>window.pageNativeDiagnostic?.(url)",url)
            except Exception:diagnostic["native"]=None
            if len(nativeRejects)<32:nativeRejects.append(diagnostic)
            outside.append("unverified local blob");return route.abort()
        if not url.startswith(origin+"/"):outside.append("outside");return route.abort()
        if req.method=="POST":
            if url.endswith("/api/workspace") and req.post_data_json.get("action") in {"list","favorite-state"}:pass
            elif ready and allow[0] and url.endswith("/api/attachments"):
                allow[0]=False;ordinary.append("ordinary attachment initiation");return route.fulfill(status=403,content_type="application/json",body=json.dumps({"error":"Synthetic ordinary attachment blocked before transmission."}))
            else:sent.append(url.removeprefix(origin));return route.abort()
        if req.method=="GET" and url.endswith(JPEGS_URL):assets.append(url)
        if req.method=="GET" and url.endswith("/api/session") and delay[0]:delay[0]=False;held.append(route);return
        return route.continue_()
    c.route("**/*",guard)
    prior={o for o,_ in server.accounts.workspaces_snapshot()}
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic canonical image PDF fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("download",lambda d:downloads.append(d.suggested_filename));observe(p)
    p.goto(origin,wait_until="domcontentloaded");p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&typeof imagePdfJpegsDraftRoute==='function'&&imagePdfAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    [(owner,workspace)]=[(o,x) for o,x in server.accounts.workspaces_snapshot() if o not in prior]
    field=p.locator("#message");attach=p.locator("#attachments");send=p.get_by_role("button",name="Send message",exact=True)
    hint=p.locator("#pdf-recipient-description");fallback=p.locator("#private-file-refusal-description")
    modal=p.get_by_role("dialog",name="Export embedded JPEGs on device",exact=True)
    chooser=modal.get_by_label("Choose local image PDF",exact=True);start=modal.get_by_role("button",name="Prepare embedded JPEGs",exact=True)
    download=modal.get_by_role("button",name=re.compile(r"^Download page [1-4] JPEG$"),include_hidden=True)
    verified=modal.get_by_text("Verified embedded JPEGs",exact=True);status=modal.get_by_role("status")
    tap=lambda loc:loc.tap() if touch else loc.click()
    def native_visible(locator,timeout,phase):
        try:expect(locator).to_be_visible(timeout=timeout)
        except AssertionError as exc:
            try:trace=p.evaluate("()=>window.pageNativeDiagnostic?.(null)")
            except Exception:trace=None
            raise AssertionError("Actual native image result did not become visible: "+json.dumps(
                {"phase":phase,"rejectedLocal":nativeRejects,"admittedNative":nativeAllowed[-24:],"worker":trace,"outsideCount":len(outside),"sentCount":len(sent),"pageErrorCount":len(errors)},
                ensure_ascii=True)) from exc
    def fits():assert modal.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    def clear():p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}")
    def close():
        tap(modal.get_by_role("button",name="Cancel",exact=True));expect(modal).to_have_count(0,timeout=10000);p.wait_for_function("()=>pageWorkers.created===pageWorkers.terminated&&pageBlobs.size===0",timeout=10000)
    # Generate the source using the actual existing normal image-PDF UI and
    # actual native encoder, not a mocked page object or hand-built input.
    def make_source(count):
        field.fill("Convert this image to PDF" if count==1 else "Convert these images to PDF");expect(send).to_be_enabled();tap(send)
        compose=p.get_by_role("dialog",name="Create PDF from images on device",exact=True);expect(compose).to_be_visible()
        chosen_photos=photos()[:count]
        p.evaluate("rows=>window.pageNativeComposeInputs(rows)",[list(row["buffer"]) for row in chosen_photos])
        compose.get_by_label("Choose local images",exact=True).set_input_files(chosen_photos)
        tap(compose.get_by_role("button",name="Create PDF",exact=True));native_visible(compose.get_by_text("Verified image-only PDF",exact=True),45000,"existing-source-compose")
        with p.expect_download(timeout=25000) as got:tap(compose.get_by_role("button",name="Download PDF",exact=True))
        assert got.value.suggested_filename=="images.pdf";raw=got.value.path().read_bytes();source_images=images(raw)
        assert len(source_images)==count and [(v[3],v[4]) for v in source_images]==[(80,60),(32,64),(50,50)][:count]
        p.evaluate("v=>window.pageNativeRememberPDF(v)",{"bytes":list(raw),"pages":len(source_images)})
        tap(compose.get_by_role("button",name="Cancel",exact=True));expect(compose).to_have_count(0);p.wait_for_function("()=>pageWorkers.created===pageWorkers.terminated&&pageBlobs.size===0",timeout=10000);clear()
        return raw
    RAW=make_source(3)
    def begin(q,source=None):
        field.fill(q)
        if source is not None:attach.set_input_files(file("source.pdf",source))
        expect(hint).to_have_text(MISSING if source is None else DEVICE);expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","pdf-recipient-description")
        expect(fallback).to_be_hidden();tap(send);expect(modal).to_be_visible();expect(field).to_have_value(q);fits()
    def run(count):
        n=len(downloads);tap(start);native_visible(verified,30000,"jpegs-verified-output");expect(download).to_have_count(count);fits()
        assert all(b.is_enabled() for b in download.all()) and len(downloads)==n
        assert modal.locator(".image-pdf-page img").count()==count
        assert modal.evaluate("d=>[...d.querySelectorAll('.image-pdf-page img')].every(i=>i.complete&&i.naturalWidth>0&&i.naturalHeight>0)")
    def actual(raw,operation):
        v=p.evaluate("()=>({...pageResult,outputs:undefined})")
        assert v["operation"]==operation and [r["index"] for r in v["pages"]]==operation["pages"]
        assert v["sourceSha256"] in modal.inner_text() and all(pg["imageSha256"] in modal.inner_text() for pg in v["pages"])
        assert not modal.locator("iframe,object,embed,script").count()
        assert [b.inner_text() for b in download.all()]==[f"Download page {n} JPEG" for n in operation["pages"]]
        copies=[]
        for n in operation["pages"]:
            b=modal.get_by_role("button",name=f"Download page {n} JPEG",exact=True)
            expect(b).to_be_enabled();count=len(downloads)
            with p.expect_download(timeout=25000) as got:tap(b)
            d=got.value;assert d.suggested_filename==f"image-pdf-page-{n}.jpg";copies.append(d.path().read_bytes())
            expect(status).to_contain_text("Original and chat draft unchanged");assert len(downloads)==count+1
        verify(raw,operation,v,copies)
    def original(raw=RAW):
        if p.evaluate("()=>selectedFiles.length"):
            assert p.evaluate("async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('')")==hashlib.sha256(raw).hexdigest()
    if ready:p.evaluate("()=>{storeSharedMode({account:modeAccount(),revision:modeRevision()});syncSharedDemoNotice();syncSendButton()}")
    q=TA if touch else EN;begin(q,RAW);run(2);actual(RAW,op());original();expect(field).to_have_value(q);close();clear()
    if ready:p.evaluate("()=>{storeSharedMode(null);syncSharedDemoNotice();syncSendButton()}")
    begin(ALL);chooser.set_input_files(file("source.pdf",RAW));run(3);actual(RAW,op((3,1,2)));close();assert p.evaluate("()=>selectedFiles.length")==0;clear()
    if w==390:
        for path in ("paste","drop"):
            p.evaluate("""([path,raw])=>{const dt=new DataTransfer();dt.items.add(new File([new Uint8Array(raw)],'source.pdf',{type:'application/pdf'}));const e=new Event(path,{bubbles:true,cancelable:true});Object.defineProperty(e,path==='drop'?'dataTransfer':'clipboardData',{value:dt});(path==='drop'?chatRootEl:input).dispatchEvent(e);}""",[path,list(RAW)])
            field.fill(EN);expect(hint).to_have_text(DEVICE);tap(send);expect(modal).to_be_visible();run(2);actual(RAW,op());original();close();clear()
    single=make_source(1);begin(ONE,single);run(1);actual(single,op((1,)));original(single);close();clear()
    expected_downloads=12 if w==390 else 8 # includes two original actual native creations
    assert len(downloads)==expected_downloads and all(code==200 for code in server.page_http[asset_start:]) and server.page_http[asset_start:]
    ordinary_pdf=io.BytesIO();writer=PdfWriter();writer.add_blank_page(width=612,height=792);writer.write(ordinary_pdf)
    p.evaluate("bytes=>pageNativeRememberTrailing(bytes)",list(RAW+b"\n"))
    for raw in (ordinary_pdf.getvalue(),RAW+b"\n",RAW.replace(b"/Count 3",b"/Count 2",1)):
        begin(EN);chooser.set_input_files(file("different.pdf",raw));tap(start);expect(status).to_contain_text("does not match the exact supported",timeout=25000);expect(verified).to_be_hidden();expect(download).to_have_count(0);close();clear()
    for q in ("Export JPEGs from pages 4, 1 of this image PDF","Export JPEG from page 4 of this image PDF"):
        begin(q,RAW);tap(start);expect(status).to_contain_text("Choose unique existing physical page numbers",timeout=25000);expect(verified).to_be_hidden();expect(download).to_have_count(0);original();close();clear()
    attach.set_input_files(file("source.pdf",RAW))
    p.evaluate("""()=>{window.pageReads=0;window.pageRestore=[];for(const [obj,keys] of [[FileReader.prototype,['readAsArrayBuffer','readAsText','readAsDataURL']],[Blob.prototype,['arrayBuffer','text','stream']]])for(const k of keys){const old=obj[k];if(typeof old!=='function')continue;pageRestore.push(()=>obj[k]=old);obj[k]=function(...args){if(this instanceof File||args[0] instanceof File)pageReads++;return old.apply(this,args);};}}""")
    created=p.evaluate("()=>pageWorkers.created")
    for q in ("Export JPEGs from pages 1, 1 of this image PDF","Export JPEGs from pages 9 of this image PDF"):
        field.fill(q);expect(hint).to_have_text(REFUSE);tap(send);expect(p.locator("#turn-status")).to_contain_text("No file or chat sent");expect(modal).to_have_count(0);expect(field).to_have_value(q)
    assert p.evaluate("()=>pageWorkers.created")==created and p.evaluate("()=>pageReads")==0 and not sent
    p.evaluate("()=>pageRestore.forEach(fn=>fn())");original()
    q="What is in this PDF?";field.fill(q);expect(hint).to_be_hidden();expect(fallback).to_be_hidden()
    if ready:
        allow[0]=True;tap(send);expect(p.locator("#turn-status")).to_contain_text("Synthetic ordinary attachment blocked");p.wait_for_function("()=>!readingFiles&&!input.readOnly");assert len(ordinary)==1 and not allow[0];original()
    else:expect(send).to_be_disabled()
    clear()
    p.evaluate("()=>{selectedFiles=[new File(['fixture'],'saved.pdf')];renderAttachments();syncSendButton()}")
    field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
    if ready:
        attach.set_input_files(file("wrong.csv",b"H\n1"));field.fill(EN);expect(hint).to_have_text(REFUSE);tap(send);expect(modal).to_have_count(0);clear()
        for bad in ("proof","order","bytes"):
            begin(EN);chooser.set_input_files(file("source.pdf",RAW));p.evaluate("x=>window.pageTamper=x",bad);tap(start)
            expect(status).to_contain_text({"proof":"Invalid original PDF proof","order":"proof mismatch","bytes":"integrity mismatch"}[bad],timeout=30000);expect(verified).to_be_hidden();expect(download).to_have_count(0);close();clear()
        begin(EN);chooser.set_input_files(file("changed.pdf",RAW));run(2)
        p.evaluate("""()=>{window.pageNative=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(f){return pageNative.call(this,f.name==='changed.pdf'?new Blob([new Uint8Array(f.size)]):f);}}""")
        tap(download.first);expect(status).to_contain_text("selected PDF changed");expect(verified).to_be_hidden();p.evaluate("()=>FileReader.prototype.readAsArrayBuffer=pageNative");close();clear()
    assert len(downloads)==expected_downloads
    # Hold the third source read after actual preview image decoding;
    # there must be no visible review and all URLs are revoked on Cancel.
    begin(EN);chooser.set_input_files(file("held.pdf",RAW))
    p.evaluate("""()=>{window.pageNative=FileReader.prototype.readAsArrayBuffer;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='held.pdf'&&++n===3){window.pageHeld={reader:this,file:f};return;}return pageNative.call(this,f);};}""")
    tap(start);p.wait_for_function("()=>!!window.pageHeld");expect(verified).to_be_hidden();assert p.evaluate("()=>pageBlobs.size")>=2;close()
    p.evaluate("()=>{FileReader.prototype.readAsArrayBuffer=pageNative;try{pageNative.call(pageHeld.reader,pageHeld.file)}catch{}delete window.pageHeld}")
    assert len(downloads)==expected_downloads;clear()
    p.evaluate("()=>switchThread('__temp__')");p.wait_for_function("()=>activeThreadId==='__temp__'")
    p.evaluate("q=>{input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}))}",EN);expect(modal).to_have_count(0)
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled");clear()
    token=next(x["value"] for x in c.cookies() if x["name"]=="bot_session");task=pending_task(workspace,owner,digest(token))
    p.evaluate("id=>switchThread(id)",task["threadId"]);p.wait_for_function("()=>delegatedTaskPending()")
    created=p.evaluate("()=>pageWorkers.created");p.evaluate("q=>{input.disabled=false;input.value=q;form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));syncLockState()}",EN)
    expect(p.locator("#turn-status")).to_contain_text("Wait for the separate task");expect(modal).to_have_count(0);assert p.evaluate("()=>pageWorkers.created")==created
    p.evaluate("()=>switchThread('__draft__')");p.wait_for_function("()=>imagePdfAllowed()");clear()
    begin(EN);chooser.set_input_files(file("account.pdf",RAW))
    p.evaluate("""()=>{const row=[...document.querySelectorAll('.image-pdf-jpegs-dialog > section')].find(x=>x.querySelector('strong')?.textContent==='Verified embedded JPEGs'),hidden=Object.getOwnPropertyDescriptor(HTMLElement.prototype,'hidden');window.pageReveals=0;
      Object.defineProperty(row,'hidden',{get(){return hidden.get.call(this)},set(v){if(v===false)pageReveals++;return hidden.set.call(this,v)}});
      const read=FileReader.prototype.readAsArrayBuffer;window.pageNative=read;let n=0;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='account.pdf'&&++n===3){window.pageHeld={reader:this,file:f};return;}return read.call(this,f);};}""")
    tap(start);p.wait_for_function("()=>!!window.pageHeld");expect(verified).to_be_hidden();assert p.evaluate("()=>pageBlobs.size")>=2;delay[0]=True;p.evaluate("()=>pageNative.call(pageHeld.reader,pageHeld.file)")
    until=monotonic()+10
    while not held and monotonic()<until:p.wait_for_timeout(20)
    assert len(held)==1
    other=browser.new_context()
    try:
        r=other.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)});assert r.ok
        c.add_cookies(other.cookies());held.pop().continue_();expect(modal).to_have_count(0,timeout=20000);assert p.evaluate("()=>pageReveals===0")
    finally:other.close()
    p.wait_for_function("()=>pageWorkers.created===pageWorkers.terminated&&pageBlobs.size===0",timeout=10000)
    assert workspace.delegated_tasks.status(task["threadId"])["state"]=="queued"
    assert not outside and not sent and not errors and len(downloads)==expected_downloads and len(ordinary)==int(ready),(outside,sent,errors,downloads,ordinary)
    assert all(code==200 for code in server.page_http[asset_start:])
    # Chromium observed no native blob requests; modern WebKit's exact
    # Compose diagnostic did. Each admitted event is already constrained by
    # the per-job exact worker Blob-access-site count; the actual output/refusal assertions above
    # remain authoritative for both engines.
    if browser.browser_type.name=="webkit":
        assert any(v["kind"]=="compose" for v in nativeAllowed),nativeAllowed
    else:assert not nativeAllowed,nativeAllowed
    posts=p.evaluate("()=>window.pageNativeSummary()")
    assert any(v["kind"]=="compose" and v["action"]=="compose" and v["nativeCap"]==4*v["sourcePages"] and 1<=v["sourcePages"]<=4 for v in posts),posts
    assert all(any(v["kind"]=="jpegs" and v["action"]==a and v["nativeCap"]>0 and native_observation({**{k:v[k] for k in ("id","kind","action","sourceMode","sourcePages","outputPages")},"read":1,"cap":v["nativeCap"]}) for v in posts) for a in ("proof","extract")),posts
    assert any(v["kind"]=="jpegs" and v["nativeCap"]==0 for v in posts),posts
    assert any(v["kind"]=="jpegs" and v["sourceMode"]=="trailing-byte" and v["sourcePages"]==3 and v["outputPages"]==0 and v["nativeCap"]==3 for v in posts),posts
    by_job={}
    for v in nativeAllowed:
        assert native_observation(v)
        assert [post for post in posts if post["id"]==v["id"]]==[{"id":v["id"],"kind":v["kind"],"action":v["action"],"sourceMode":v["sourceMode"],"sourcePages":v["sourcePages"],"outputPages":v["outputPages"],"nativeCap":v["cap"]}],(posts,v)
        seen=by_job.setdefault(v["id"],[])
        assert v["read"]==len(seen)+1 and (not seen or v["cap"]==seen[0]["cap"])
        seen.append(v)
    accounting=[{"kind":events[0]["kind"],"action":events[0]["action"],"sourceMode":events[0]["sourceMode"],"sourcePages":events[0]["sourcePages"],
                 "outputPages":events[0]["outputPages"],"observed":len(events),"callSiteCap":events[0]["cap"]} for events in by_job.values()]
    print(f"Native local observer {browser.browser_type.name}: {len(nativeAllowed)} browser-local xhr GETs across {len(by_job)} exact synthetic jobs: {json.dumps(accounting)}",flush=True)
    c.close();print(f"PASS {browser.browser_type.name} {w} ready={ready}: real existing native image-PDF creation → native canonical recognition → exact selected embedded original JPEGs, review/source/account/Cancel/pending/refusal, no provider/upload",flush=True)
def main():
    widths={int(x) for x in os.getenv("IMAGE_PDF_JPEGS_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        for engine in os.getenv("IMAGE_PDF_JPEGS_ENGINE","chromium,webkit").split(","):
            args={"headless":True};custom=os.getenv("OXYGEN_TEST_"+engine.upper())
            if custom:args["executable_path"]=custom
            if engine=="chromium":args["args"]=["--disable-background-networking"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for ready in (False,True):
                    if ready and 390 not in widths:continue
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(PageQuiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.accounts=Accounts(Path(tmp)/(engine+("-ready" if ready else "-keyless")),lambda path:Chat(path,Adapter(ready)));srv.local_personal_keys=False;srv.page_http=[]
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w in ([390] if ready else [1363,390,320]):
                            if w in widths:exercise(browser,srv,origin,w,ready)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()
if __name__=="__main__":main()
