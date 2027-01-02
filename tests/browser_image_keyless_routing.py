"""Actual keyless local image routing, recipient, exact pixels and scope."""
import hashlib
import os
import re
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter
from tests.browser_current_clock import Adapter
from tests.browser_image_device import RecordedQuiet,variants,decoded,COLORS

EN="rotate this image 90 degrees clockwise"
TA="இந்த படத்தை 90 டிகிரி சுழற்று"
DEVICE="On-device image edit. No model or upload."
MISSING="Choose one PNG, JPEG or WebP image. No model needed."
REFUSAL="This edit needs a supported on-device image operation. Nothing uploaded."
PICKER="For on-device image edits, choose exactly one nonempty PNG, JPEG or WebP within the 8 MiB and current attachment limit. Your draft is retained."
NO_SOURCE="Choose one PNG, JPEG or WebP image with Add photos & files, then send your edit request. No model or upload needed."


def file(raw,name="source.png",mime="image/png"):
    return {"name":name,"mimeType":mime,"buffer":raw}


def exercise(browser,origin,w,h,touch,local,engine,srv,raw,*,ready=False):
    c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",accept_downloads=True)
    outside=[];sent=[];errors=[];dialog_events=[]
    def guard(route):
        u=route.request.url
        if route.request.method=="GET" and re.fullmatch(re.escape("blob:"+origin+"/")+r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}",u):return route.continue_()
        if not u.startswith(origin+"/"):outside.append(u);return route.abort()
        if route.request.method=="POST" and any(u.endswith(x) for x in ("/api/chat","/api/attachments","/api/image","/api/provider","/api/transcribe","/api/tts","/api/current-clock","/api/math-solve")):
            sent.append(u);return route.abort()
        if route.request.method=="POST" and u.endswith("/api/workspace") and route.request.post_data_json.get("action") not in {"list","favorite-state"}:
            sent.append("unexpected workspace action "+route.request.post_data_json.get("action",""));return route.abort()
        return route.continue_()
    c.route("**/*",guard)
    if not local:
        r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Synthetic keyless routing","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
        assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda e:errors.append(str(e)));p.on("dialog",lambda d:(dialog_events.append(d.message),d.dismiss()))
    from tests.browser_document_search_device import install_observer
    install_observer(p)
    p.add_init_script("""(()=>{const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL);window.imagePreviewBlobs=new Map();
    URL.createObjectURL=v=>{const u=create(v);if(v instanceof Blob&&v.type.startsWith('image/'))imagePreviewBlobs.set(u,v);return u;};
    URL.revokeObjectURL=u=>{imagePreviewBlobs.delete(u);return revoke(u);};
    const Real=window.Worker;window.imageRouteWorkers={created:0,terminated:0};window.Worker=class extends Real{constructor(...a){super(...a);this.img=String(a[0]).includes('/image-device/');if(this.img)imageRouteWorkers.created++;}terminate(){if(this.img){this.img=false;imageRouteWorkers.terminated++;}return super.terminate();}};})();""")
    p.goto(origin,wait_until="domcontentloaded")
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&imageDeviceAllowed()&&currentClockScope()")
    assert p.evaluate("()=>chatReady") is ready
    field=p.locator("#message");send=p.get_by_role("button",name="Send message",exact=True);hint=p.locator("#image-recipient-description")
    d=p.get_by_role("dialog",name="Edit image on device",exact=True);picker=p.locator("#attachments")
    tap=(lambda l:l.tap()) if touch else (lambda l:l.click())
    original_sha=hashlib.sha256(raw).hexdigest()
    def exact_draft():
        assert p.evaluate("()=>selectedFiles.length")==1
        assert p.evaluate("()=>selectedFiles[0].name")=="source.png"
        actual=p.evaluate("""async()=>{const b=await selectedFiles[0].arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}""")
        assert actual==original_sha
    def close():
        tap(d.get_by_role("button",name="Cancel",exact=True));expect(d).to_have_count(0,timeout=10000)
        p.wait_for_function("()=>imageRouteWorkers.created===imageRouteWorkers.terminated",timeout=10000)
    def download():
        with p.expect_download(timeout=20000) as event:tap(d.get_by_role("button",name="Download edited copy",exact=True))
        v=event.value;data=Path(v.path()).read_bytes()
        digest=p.evaluate("""async()=>{const b=await imagePreviewBlobs.get(document.querySelector('.image-device-result img').src).arrayBuffer();return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',b)),x=>x.toString(16).padStart(2,'0')).join('')}""")
        assert hashlib.sha256(data).hexdigest()==digest
        return data
    def fit():
        assert hint.evaluate("e=>{const r=e.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&e.scrollWidth<=e.clientWidth+2}")
        assert d.evaluate("e=>{const r=e.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&e.scrollWidth<=e.clientWidth+2}")
    def begin(command):
        field.fill(command);expect(hint).to_have_text(DEVICE);expect(hint).to_be_visible()
        expect(send).to_be_enabled();expect(send).to_be_visible();expect(send).to_have_attribute("aria-describedby","image-recipient-description")
        assert send.evaluate("e=>{const r=e.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&r.top>=-1&&r.bottom<=innerHeight+1}")
        exact_draft();tap(send);expect(d.get_by_alt_text("Edited image preview")).to_be_visible(timeout=25000);fit()
        if not ready:
            expect(d.get_by_role("button",name="Replace selected image in draft",exact=True)).to_be_disabled()
            expect(d.get_by_text("Download the reviewed copy without a model.",exact=False)).to_be_visible()
        else:expect(d.get_by_role("button",name="Replace selected image in draft",exact=True)).to_be_enabled()
        assert field.input_value()==command;exact_draft()
    def run(command,fmt,size,pixels,tolerance=0):
        begin(command);data=download();decoded(data,fmt,size,pixels,tolerance);close();exact_draft()
        assert field.input_value()==command
    if not ready:
        # An exact missing-image command routes to a local clarification only.
        for missing in (EN,"\n  "+EN+"  \n"):
            field.fill(missing);expect(hint).to_have_text(MISSING);expect(send).to_be_enabled()
            tap(send);expect(p.locator("#turn-status")).to_have_text(NO_SOURCE);assert not d.count()
            assert field.input_value()==missing
        # Bad keyless source selection preserves the empty draft, no partial
        # pair and no silently ignored failure.
        picker.set_input_files([file(raw,"a.png"),file(raw,"b.png")])
        expect(p.locator("#turn-status")).to_have_text(PICKER);assert p.evaluate("()=>selectedFiles.length")==0
        picker.set_input_files(file(b"not an SVG","bad.svg","image/svg+xml"))
        expect(p.locator("#turn-status")).to_have_text(PICKER);assert p.evaluate("()=>selectedFiles.length")==0
        if w==1363:
            picker.set_input_files(file(b"x"*(8*1024*1024+1),"large.png"))
            expect(p.locator("#turn-status")).to_have_text(PICKER);assert p.evaluate("()=>selectedFiles.length")==0
    picker.set_input_files(file(raw));exact_draft()
    if not ready:
        picker.set_input_files(file(raw,"second.png"))
        expect(p.locator("#turn-status")).to_have_text(PICKER);exact_draft()
    else:
        # The shared recipient must not describe a recognized local edit,
        # even if a shared model is selected. No recipient is contacted.
        field.fill(EN)
        assert p.evaluate("""()=>{const old=window.sharedDemoSelected;window.sharedDemoSelected=()=>true;try{syncSharedDemoNotice();return send.getAttribute('aria-describedby')==='image-recipient-description'&&document.querySelector('#shared-recipient-description').hidden;}finally{window.sharedDemoSelected=old;syncSharedDemoNotice();}}""")
    run(TA if touch else EN,"PNG",(60,80),[COLORS[2],COLORS[0],COLORS[3],COLORS[1]])
    if not ready:
        # Outer LF/spaces have the same exact logical-command handling in
        # the visible recipient, Send guard and actual local edit.
        run("\n  "+(TA if touch else EN)+"  \n","PNG",(60,80),[COLORS[2],COLORS[0],COLORS[3],COLORS[1]])
        if w==1363:run(" "*200+EN+"  ","PNG",(60,80),[COLORS[2],COLORS[0],COLORS[3],COLORS[1]])
        run("crop this image to 1:1","PNG",(60,60),COLORS)
        run("இந்த படத்தை 40x30 அளவுக்கு மாற்று" if touch else "resize this image to 40x30","PNG",(40,30),COLORS)
        run("flip this image horizontally","PNG",(80,60),[COLORS[1],COLORS[0],COLORS[3],COLORS[2]])
        run("convert this image to JPEG","JPEG",(80,60),[*COLORS[:3],(255,255,255,255)],tolerance=18)
        # Do not silently degrade or send generative edits, multi-intent
        # edits or ordinary vision Q&A to any provider. The new exact
        # image-to-PDF lane is separate and private in signed-in General.
        for command in ("remove the background from this image","crop this image to 1:1 and add text","இந்த படத்தின் பின்னணியை நீக்கு","rotate this image\n90 degrees clockwise","rotate this image "+" "*200+"90 degrees clockwise"):
            field.fill(command);expect(hint).to_have_text(REFUSAL);expect(send).to_be_enabled()
            tap(send);expect(p.locator("#turn-status")).to_contain_text("No file sent; your draft is retained.")
            assert not d.count() and field.input_value()==command;exact_draft()
        command="What colors are in this image?"
        field.fill(command);expect(send).to_be_disabled();expect(hint).to_be_hidden()
        p.evaluate("()=>form.requestSubmit()");assert not d.count() and field.input_value()==command;exact_draft()
        command="convert this image to PDF"
        field.fill(command);expect(hint).to_be_hidden()
        if p.evaluate("()=>imagePdfAllowed()"):
            expect(send).to_be_enabled();expect(send).to_have_attribute("aria-describedby","image-pdf-recipient-description")
            tap(send);pdf=p.get_by_role("dialog",name="Create PDF from images on device",exact=True)
            expect(pdf).to_be_visible();tap(pdf.get_by_role("button",name="Cancel",exact=True));expect(pdf).to_have_count(0)
        else:
            # Accountless local image→PDF is still unavailable. The shared
            # refusal-only recipient now allows explaining that same scope
            # denial, rather than an inert Send button; no conversion starts.
            assert local and p.evaluate("()=>!window.account&&fileEditCopyAllowed()&&!imagePdfAllowed()")
            p.evaluate("()=>{window.refusedImageSource=selectedFiles[0]}")
            before=p.evaluate("()=>[searchAllWorkers,searchFileReads]");prior_assets=list(srv.image_asset_requests)
            expect(p.locator("#private-file-refusal-description")).to_have_text("This local file action is not supported. Nothing uploaded or sent to a model.")
            expect(send).to_have_attribute("aria-describedby","private-file-refusal-description");expect(send).to_be_enabled()
            scope_denial="Choose 1–4 distinct local PNG, JPEG or WebP images in an ordinary signed-in General chat. No file sent; your draft is retained."
            tap(send);expect(p.locator("#turn-status")).to_have_text(scope_denial)
            p.evaluate("()=>form.requestSubmit()");expect(p.locator("#turn-status")).to_have_text(scope_denial)
            assert p.evaluate("()=>[searchAllWorkers,searchFileReads]")==before
            assert p.evaluate("()=>selectedFiles.length===1&&selectedFiles[0]===refusedImageSource")
            assert srv.image_asset_requests==prior_assets and not sent and not outside and not errors and not p.locator("dialog[open]").count()
        assert not d.count() and field.input_value()==command;exact_draft()
        # Exact grammar requested an impossible/resolution excess; existing
        # worker/config refusal, never silently changed to a plausible output.
        field.fill("resize this image to 9999x9999");expect(send).to_be_enabled();tap(send)
        expect(d.get_by_role("status")).to_contain_text("Check the crop coordinates, rotation and output dimensions.",timeout=25000)
        expect(d.get_by_role("button",name="Download edited copy",exact=True)).to_be_disabled();close()
        # Preflight must not claim an image tool when exact context is blocked.
        for name in ("planForThisTurn","studyForThisTurn","providerMutationBusy"):
            assert p.evaluate("""name=>{const old=window[name];window[name]=()=>true;try{return imageDeviceDraftRoute('rotate this image 90 degrees clockwise',selectedFiles)===null;}finally{window[name]=old;}}""",name)
        assert p.evaluate("""()=>{const old=activeReplyQuote;activeReplyQuote='synthetic quote';try{return imageDeviceDraftRoute('rotate this image 90 degrees clockwise',selectedFiles)===null;}finally{activeReplyQuote=old;}}""")
        assert p.evaluate("""()=>{const old=activeCall;activeCall={};try{return imageDeviceDraftRoute('rotate this image 90 degrees clockwise',selectedFiles)===null;}finally{activeCall=old;}}""")
        # A filename that looks supported is not a container verdict: the
        # unchanged worker must reject malformed bytes before any preview.
        p.evaluate("()=>clearAttachments()");picker.set_input_files(file(b"not an image","bad.png"))
        field.fill(EN);expect(send).to_be_enabled();tap(send)
        expect(d.get_by_role("status")).to_contain_text("malformed",timeout=25000)
        expect(d.get_by_role("button",name="Download edited copy",exact=True)).to_be_disabled();close()
        p.evaluate("()=>clearAttachments()");picker.set_input_files(file(raw))
        # A changed selected original or message retires automatic keyless
        # review itself; no export of a stale operation, no draft mutations.
        begin(EN)
        downloads=[];p.on("download",lambda evt:downloads.append(evt.suggested_filename))
        p.evaluate("""()=>{selectedFiles=[new File(['replacement'],'changed.png',{type:'image/png'})];renderAttachments();syncSendButton();}""")
        expect(d).to_have_count(0,timeout=10000);p.wait_for_function("()=>imageRouteWorkers.created===imageRouteWorkers.terminated")
        assert not downloads
        p.evaluate("()=>{clearAttachments();input.value='';input.dispatchEvent(new Event('input',{bubbles:true}));}");picker.set_input_files(file(raw))
        begin(EN)
        p.evaluate("async()=>await switchThread('__temp__')");expect(d).to_have_count(0,timeout=10000)
        field.fill(EN);expect(send).to_be_disabled();expect(hint).to_be_hidden()
        assert not downloads and p.evaluate("()=>activeThreadId")== "__temp__"
        p.evaluate("async()=>await switchThread('__draft__')");p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
        p.evaluate("async()=>await switchThread('dot')");p.wait_for_function("()=>activeThreadId==='dot'")
        assert p.evaluate("()=>imageDeviceDraftRoute('rotate this image 90 degrees clockwise',[])===null")
    assert p.evaluate("()=>imageRouteWorkers.created===imageRouteWorkers.terminated&&imageRouteWorkers.created>0")
    assert not outside and not sent and not errors and not dialog_events,(outside,sent,errors,dialog_events)
    c.close();print(f"PASS {engine} {w} {'local' if local else 'signed-in'} ready={ready}: actual keyless/ready recipient, real private image pixels, no upload/provider/external; original and draft scope preserved.",flush=True)


def warm_offline(browser,origin,srv,raw):
    c=browser.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,accept_downloads=True)
    p=c.new_page();p.goto(origin);p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&!chatReady&&currentClockScope()&&imageDeviceAllowed()")
    p.locator("#attachments").set_input_files(file(raw))
    d=p.get_by_role("dialog",name="Edit image on device",exact=True)
    def go(command):
        p.locator("#message").fill(command);expect(p.get_by_role("button",name="Send message",exact=True)).to_be_enabled()
        p.get_by_role("button",name="Send message",exact=True).tap();expect(d.get_by_alt_text("Edited image preview")).to_be_visible(timeout=25000)
    go(EN);d.get_by_role("button",name="Cancel",exact=True).tap();expect(d).to_have_count(0)
    prior=list(srv.image_asset_requests);assert prior
    c.set_offline(True);go(TA)
    with p.expect_download() as event:d.get_by_role("button",name="Download edited copy",exact=True).tap()
    decoded(Path(event.value.path()).read_bytes(),"PNG",(60,80),[COLORS[2],COLORS[0],COLORS[3],COLORS[1]])
    assert srv.image_asset_requests==prior
    c.close();print("PASS Chromium keyless warm offline automatic Tamil image route, real pixels, zero new worker request.",flush=True)


def main():
    raw=variants()["png"]
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp);engines=os.getenv("IMAGE_ROUTE_TEST_ENGINE","chromium,webkit").split(",")
        widths={int(x) for x in os.getenv("IMAGE_ROUTE_TEST_WIDTHS","1363,390,320").split(",")}
        for engine in engines:
            args={"headless":True}
            if engine=="chromium" and os.getenv("OXYGEN_TEST_CHROMIUM"):args["executable_path"]=os.environ["OXYGEN_TEST_CHROMIUM"]
            browser=getattr(pw,engine).launch(**args)
            try:
                for local in (False,True):
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(RecordedQuiet,chat=Chat(root/(engine+"-keyless.sqlite3"),Adapter(False)) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.image_asset_requests=[]
                    if not local:srv.accounts=Accounts(root/(engine+"-accounts"),lambda path:Chat(path,Adapter(False)));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        for w,h,touch in ([(1363,936,False),(390,844,True),(320,640,True)] if not local else [(1363,936,False)]):
                            if w in widths:exercise(browser,origin,w,h,touch,local,engine,srv,raw)
                        if local and engine=="chromium" and 1363 in widths:warm_offline(browser,origin,srv,raw)
                    finally:srv.shutdown();srv.server_close()
                if engine=="chromium" and 1363 in widths:
                    # Model-ready baseline remains the same local edit, with
                    # corrected recipient label and intact replace gate.
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(RecordedQuiet,chat=Chat(root/"ready.sqlite3",Adapter(True)),transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.image_asset_requests=[];origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:exercise(browser,origin,1363,936,False,True,engine,srv,raw,ready=True)
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()

if __name__=="__main__":main()
