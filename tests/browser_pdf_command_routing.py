"""Real automatic private PDF routing; selected local bytes never sent."""
import hashlib
import os
import re
import secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright, expect

from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.pdf_device import PREFIX, available
from backend.transcribe import TranscriptionJobs, TestTranscriptionAdapter
from tests.browser_current_clock import Adapter
from tests.browser_local_command_preflight import not_local, prepare_local
from tests.browser_pdf_device import RecordedQuiet, fixture_variants

EN = "Extract text from this PDF"
TA = "இந்த PDF கோப்பிலிருந்து உரையை எடு"
RECIPIENT = "pdf-recipient-description"
READ = "On-device PDF text extraction. No model or upload."
MISSING = "Choose one PDF. No model needed."
REFUSE = "Choose one supported PDF for private extraction. Nothing uploaded."
ADD = "Add reviewed text and remove original attachment"
INVOICE_SHA = "90eff7ccaa36c2e9467abe95aed4a6a3d5ad04ed7c33275de4d7208b2810691f"


def payload(raw, name="invoice.pdf", mime="application/pdf"):
    return {"name": name, "mimeType": mime, "buffer": raw}


def exercise(browser, origin, w, h, local, ready, engine, fixtures, srv):
    c = browser.new_context(viewport={"width": w, "height": h}, has_touch=w < 500,
                            is_mobile=w < 500, service_workers="block", accept_downloads=True)
    sent = []; outside = []; errors = []; downloads = []; deliberate = False
    srv.pdf_asset_requests = []
    def guard(route):
        r = route.request; u = r.url
        if r.method == "GET" and re.fullmatch(re.escape("blob:" + origin + "/") + r"[0-9a-fA-F-]{36}", u):
            return route.continue_()
        if not u.startswith(origin + "/"):
            outside.append(u); return route.abort()
        if r.method == "POST" and any(u.endswith(x) for x in (
            "/api/chat", "/api/attachments", "/api/provider", "/api/transcribe",
            "/api/tts", "/api/image", "/api/current-clock", "/api/math-solve"
        )):
            path = u[len(origin):]; sent.append(path)
            if not deliberate or path not in ("/api/attachments", "/api/chat"):
                return route.abort()
        if r.method == "POST" and u.endswith("/api/workspace"):
            action = r.post_data_json.get("action")
            if action not in ("list", "favorite-state"):
                sent.append("unexpected workspace action " + str(action)); return route.abort()
        return route.continue_()
    c.route("**/*", guard)
    def signup():
        return c.request.post(origin + "/auth/register", headers={"Origin": origin}, data={
            "name": "Synthetic PDF route", "email": secrets.token_hex(8) + "@example.test",
            "password": secrets.token_urlsafe(20)})
    if not local: assert signup().ok
    p = c.new_page(); p.on("pageerror", lambda e: errors.append(str(e)))
    p.on("download", lambda d: downloads.append(d.suggested_filename))
    p.add_init_script("""(()=>{const Real=window.Worker;window.pdfCommandWorkers={created:0,terminated:0};
    window.Worker=class extends Real{constructor(...a){super(...a);this.pdf=String(a[0]).includes('/pdf-device/');if(this.pdf)pdfCommandWorkers.created++;}
    terminate(){if(this.pdf){this.pdf=false;pdfCommandWorkers.terminated++;}return super.terminate();}};})();""")
    p.goto(origin, wait_until="domcontentloaded")
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&currentClockScope()&&pdfDeviceAllowed()")
    assert p.evaluate("()=>chatReady") is ready
    assert not srv.pdf_asset_requests
    field = p.locator("#message"); picker = p.locator("#attachments")
    send = p.get_by_role("button", name="Send message", exact=True); hint = p.locator("#" + RECIPIENT)
    d = p.get_by_role("dialog", name="Read PDF on device", exact=True)
    tap = (lambda x: x.tap()) if w < 500 else (lambda x: x.click())
    review = d.get_by_role("textbox", name="Review extracted text")
    command = TA if w == 390 else EN
    raw = fixtures["invoice"]; original_sha = hashlib.sha256(raw).hexdigest()
    def source_is_original():
        assert p.evaluate("()=>selectedFiles.length===1&&selectedFiles[0].name==='invoice.pdf'")
        sha = p.evaluate("""async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),x=>x.toString(16).padStart(2,'0')).join('')""")
        assert sha == original_sha
    def no_output():
        expect(review).to_be_hidden()
        expect(d.get_by_role("button", name="Download TXT", exact=True)).to_be_disabled()
        expect(d.get_by_role("button", name="Download Markdown", exact=True)).to_be_disabled()
    def closed():
        expect(p.locator(".pdf-device-dialog")).to_have_count(0, timeout=10000)
        p.wait_for_function("()=>pdfCommandWorkers.created===pdfCommandWorkers.terminated", timeout=10000)
    def close():
        tap(d.get_by_role("button", name="Cancel", exact=True)); closed()
    def hold_read():
        # Intentionally hold the real selected File read. Release produces the
        # original actual ArrayBuffer; the retired operation must scrub it.
        p.evaluate("""()=>{const before=File.prototype.arrayBuffer,chosen=selectedFiles[0];
          window.pdfHeldRead=null;window.pdfLateBytes=null;
          File.prototype.arrayBuffer=function(){const file=this;if(file===chosen)return new Promise(resolve=>{
            window.pdfHeldRead=()=>{File.prototype.arrayBuffer=before;before.call(file).then(data=>{pdfLateBytes=new Uint8Array(data);resolve(data);});};
          });return before.call(file);};}""")
    def release_read():
        p.evaluate("()=>pdfHeldRead()")
        p.wait_for_function("()=>Boolean(pdfLateBytes?.length)&&pdfLateBytes.every(x=>x===0)",timeout=5000)
    def hold_hash():
        # Only the selected PDF's SHA-256 is held, not auth/session or other
        # digests. Verify held plaintext was wiped before resolving late.
        p.evaluate("""()=>{const before=SubtleCrypto.prototype.digest,size=selectedFiles[0].size;
          window.pdfHeldHash=null;window.pdfHashBytes=null;
          SubtleCrypto.prototype.digest=function(algorithm,bytes){
            if(algorithm==="SHA-256"&&bytes instanceof ArrayBuffer&&bytes.byteLength===size&&new Uint8Array(bytes,0,5)[0]===37){
              const context=this;pdfHashBytes=new Uint8Array(bytes);
              return new Promise(resolve=>{pdfHeldHash=()=>{SubtleCrypto.prototype.digest=before;before.call(context,algorithm,bytes).then(resolve);};});
            }return before.call(this,algorithm,bytes);
          };}""")
    timeout_probe=(w==390 and not local and not ready)
    def select(data):
        p.evaluate("()=>{clearAttachments();syncSendButton();}")
        picker.set_input_files(data)
    def open_selected(text=command):
        field.fill(text); expect(send).to_be_enabled()
        expect(send).to_have_attribute("aria-describedby", RECIPIENT)
        expect(hint).to_have_text(READ); tap(send); expect(d).to_be_visible()
        assert not d.get_by_label("Choose PDF").count()
        assert d.evaluate("d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}")
    def extract():
        tap(d.get_by_role("button", name="Extract text", exact=True))
        expect(review).to_be_visible(timeout=24000)
        text = review.input_value()
        assert hashlib.sha256(text.encode()).hexdigest() == INVOICE_SHA, text
        assert "Invoice 1234" in text and "Payment reference X19" in text and "[Page 2]" in text
        return text
    def download(label, text):
        with p.expect_download(timeout=15000) as event: tap(d.get_by_role("button", name=label, exact=True))
        dl = event.value
        ext = "txt" if label == "Download TXT" else "md"
        canonical = f"invoice - extracted text.{ext}"
        assert dl.suggested_filename == canonical or (engine == "webkit" and dl.suggested_filename == canonical.replace(" ", "_")), dl.suggested_filename
        assert Path(dl.path()).read_bytes() == text.encode("utf-8")
    # Exact missing-source request is a local clarification, not a model.
    field.fill("\n" + command + "\n"); expect(send).to_be_enabled()
    expect(hint).to_have_text(MISSING); expect(send).to_have_attribute("aria-describedby", RECIPIENT)
    tap(send); expect(p.get_by_text("Choose one nonempty PDF with Add photos & files, then send your extraction request. No model or upload needed.", exact=True)).to_be_visible()
    assert p.evaluate("()=>selectedFiles.length") == 0 and not sent
    if not ready:
        for invalid in [payload(b"", "empty.pdf"), payload(b"x" * (5 * 1024 * 1024 + 1), "large.pdf"),
                        [payload(raw, "a.pdf"), payload(raw, "b.pdf")]]:
            picker.set_input_files(invalid)
            assert p.evaluate("()=>selectedFiles.length") == 0
            expect(p.get_by_text("For private PDF extraction, choose exactly one nonempty PDF within the 5 MiB and current attachment limit. Your draft is retained.", exact=True)).to_be_visible()
    select(payload(raw)); source_is_original()
    not_local(p, field, send, "Summarize this PDF in one sentence.", RECIPIENT)
    not_local(p, field, send, "Extract text from this PDF and email it", RECIPIENT, private_hold=True)
    wrapped = prepare_local(p, field, send, command, RECIPIENT, overlong_refusal=True)
    expect(hint).to_have_text(READ); tap(send); expect(d).to_be_visible()
    assert not srv.pdf_asset_requests and not d.get_by_label("Choose PDF").count()
    no_output(); d.get_by_label("To page").fill("21")
    tap(d.get_by_role("button", name="Extract text", exact=True)); no_output()
    expect(d.get_by_role("status")).to_have_text("Choose a valid page range of up to 20 pages.")
    assert not srv.pdf_asset_requests
    d.get_by_label("To page").fill("2")
    # The reset occurs before the next tap, so numeric-input blur cannot
    # shift a narrow dialog's intended Extract target between touch and click.
    expect(d.get_by_role("status")).to_have_text("Nothing read yet.")
    if timeout_probe and engine=="chromium":
        hold_read(); n=len(downloads)
        tap(d.get_by_role("button",name="Extract text",exact=True))
        p.wait_for_function("()=>typeof pdfHeldRead==='function'")
        expect(d.get_by_role("status")).to_have_text("Private PDF source check timed out. Try again. No server PDF extraction attempted.",timeout=15000)
        no_output(); assert not srv.pdf_asset_requests and len(downloads)==n and not sent
        release_read()
    text = extract()
    download("Download TXT", text)
    if timeout_probe:
        # An output re-check timeout keeps the exact reviewed text; not an
        # empty success, hidden download, provider call or permanent busy UI.
        hold_read(); n=len(downloads)
        tap(d.get_by_role("button",name="Download TXT",exact=True))
        p.wait_for_function("()=>typeof pdfHeldRead==='function'")
        expect(d.get_by_role("status")).to_have_text("Private PDF source check timed out. Try again.",timeout=15000)
        expect(review).to_be_visible(); assert review.input_value()==text and len(downloads)==n and not sent
        expect(d.get_by_role("button",name="Download TXT",exact=True)).to_be_enabled()
        release_read(); download("Download TXT",text)
        if engine=="chromium":
            hold_hash(); n=len(downloads)
            tap(d.get_by_role("button",name="Download TXT",exact=True))
            p.wait_for_function("()=>typeof pdfHeldHash==='function'")
            expect(d.get_by_role("status")).to_have_text("Private PDF source check timed out. Try again.",timeout=15000)
            assert review.input_value()==text and len(downloads)==n and not sent
            p.wait_for_function("()=>Boolean(pdfHashBytes?.length)&&pdfHashBytes.every(x=>x===0)",timeout=5000)
            p.evaluate("()=>pdfHeldHash()")
            download("Download TXT",text)
        print(f"PASS {engine} 390 selected local source deadline, late-byte scrub and genuine reviewed retry.",flush=True)
    review.fill(text + "\n<synthetic literal & reviewed>")
    modified = review.input_value()
    download("Download Markdown", "# Extracted PDF text\n\n" + "\n".join("    " + line for line in modified.split("\n")) + "\n")
    assert not d.locator("img").count()
    source_is_original(); assert field.input_value() == wrapped and not sent
    if ready:
        expect(d.get_by_role("button", name=ADD, exact=True)).to_be_enabled()
        tap(d.get_by_role("button", name=ADD, exact=True)); closed()
        assert p.evaluate("()=>selectedFiles.length") == 0
        assert field.input_value() == wrapped + modified.strip() and not sent
        select(payload(raw)); open_selected(command); text = extract(); close()
        source_is_original()
    else:
        expect(d.get_by_role("button", name=ADD, exact=True)).to_be_hidden(); close()
        source_is_original(); assert field.input_value() == wrapped
    # A changed byte result for the same synthetic File object must fail
    # source-digest revalidation before output, not merely source identity.
    if engine == "chromium" and w == 1363:
        select(payload(raw)); open_selected(command); extract(); n = len(downloads)
        p.evaluate("""()=>{const original=File.prototype.arrayBuffer,chosen=selectedFiles[0];
          File.prototype.arrayBuffer=async function(){const data=await original.call(this);
          if(this===chosen){File.prototype.arrayBuffer=original;new Uint8Array(data)[0]^=1;}return data;};}""")
        tap(d.get_by_role("button", name="Download TXT", exact=True))
        expect(d.get_by_role("status")).to_contain_text("The selected PDF changed. Extract again.")
        no_output(); assert len(downloads) == n
        source_is_original(); close()
    if timeout_probe and engine=="chromium":
        # Explicit Cancel while the selected output re-check is pending must
        # close immediately; late read completion can neither reopen nor export.
        select(payload(raw)); open_selected(command); extract(); n=len(downloads)
        hold_read(); tap(d.get_by_role("button",name="Download TXT",exact=True))
        p.wait_for_function("()=>typeof pdfHeldRead==='function'")
        close(); release_read(); assert len(downloads)==n and not sent
    # Actual plain command, then late stale-source/draft retirement at output.
    select(payload(raw)); open_selected(command); extract()
    n = len(downloads)
    p.evaluate("""()=>{const before=File.prototype.arrayBuffer;window.pdfReadRelease=null;
      File.prototype.arrayBuffer=function(){const file=this;if(file===selectedFiles[0])return new Promise(resolve=>{window.pdfReadRelease=()=>{File.prototype.arrayBuffer=before;before.call(file).then(resolve);};});return before.call(file);};}""")
    tap(d.get_by_role("button", name="Download TXT", exact=True))
    p.wait_for_function("()=>typeof pdfReadRelease==='function'")
    p.evaluate("""()=>{selectedFiles=[new File(['replacement'], 'invoice.pdf',{type:'application/pdf'})];
      renderAttachments();syncSendButton();pdfReadRelease();}""")
    closed(); assert len(downloads) == n and p.evaluate("()=>selectedFiles[0].size===11")
    select(payload(raw)); open_selected(command); extract(); n = len(downloads)
    p.evaluate("""()=>{input.value+=' changed';input.dispatchEvent(new Event('input',{bubbles:true}));
      [...document.querySelectorAll('.pdf-device-dialog button')].find(b=>b.textContent==='Download TXT').click();}""")
    closed(); assert len(downloads) == n
    # Explicit PDF request with a different supported local file refuses.
    select(payload(b"category,value\nA,1\n", "data.csv", "text/csv"))
    field.fill(command); expect(hint).to_have_text(REFUSE); tap(send)
    assert not d.count() and p.evaluate("()=>selectedFiles[0].name") == "data.csv" and not sent
    if ready:
        select([payload(raw,"a.pdf"),payload(raw,"b.pdf")])
        field.fill(command); expect(hint).to_have_text(REFUSE); tap(send)
        assert not d.count() and p.evaluate("()=>selectedFiles.length") == 2 and not sent
    # Actual malformed/scanned/encrypted worker refusals, no alternate route.
    invalids = [b"%PDF-1.7\nnot a valid PDF\n%%EOF"] + ([fixtures["encrypted"], fixtures["scanned"]] if w == 1363 else [])
    for invalid in invalids:
        select(payload(invalid)); open_selected(command)
        tap(d.get_by_role("button", name="Extract text", exact=True))
        expect(d.get_by_role("status")).to_contain_text("No server PDF extraction attempted.", timeout=24000)
        no_output(); close(); assert not sent
    # Temporary navigation retires chosen review; keyless temp cannot read a
    # newly selected PDF. No stale content follows the source.
    select(payload(raw)); open_selected(command)
    tap(d.get_by_role("button", name="Extract text", exact=True))
    p.evaluate("async()=>await switchThread('__temp__')"); closed()
    field.fill(command)
    expect(hint).to_be_hidden()
    if not ready:
        picker.set_input_files(payload(raw)); assert p.evaluate("()=>selectedFiles.length") == 0
        expect(send).to_be_disabled()
    p.evaluate("async()=>await switchThread('__draft__')"); p.wait_for_function("()=>activeThreadId==='__draft__'&&!input.disabled")
    assert not sent and not outside and not errors, (sent, outside, errors)
    assert {x[len(PREFIX):] for x in srv.pdf_asset_requests} == {"extract-worker.mjs","pdf.min.mjs","pdf.worker.min.mjs","resources.bin"}
    if ready:
        # Ordinary Q&A remains the already-selected model route; synthetic
        # local test service only, separately deliberate user submission.
        select(payload(raw)); question = "Summarize this PDF in one sentence."
        not_local(p, field, send, question, RECIPIENT); deliberate = True
        tap(send)
        p.wait_for_function("()=>visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('Mock reply'))", timeout=20000)
        assert sent == ["/api/attachments", "/api/chat"] and not d.count()
        deliberate = False
    assert not outside and not errors, (outside, errors)
    print(f"PASS {engine} {w} {'local' if local else 'signed-in'} ready={ready}: exact EN/Tamil selected PDF recipient, real two-page TXT/MD, explicit review, unchanged originals/draft, digest/scope/cancel/refusal, no private-route upload/provider; old ready Q&A retained.", flush=True)
    c.close()


def warm_offline(browser, origin, srv, raw):
    # No route interception here: preserve actual browser HTTP cache.
    c = browser.new_context(viewport={"width":390,"height":844}, accept_downloads=True)
    p = c.new_page(); p.goto(origin)
    p.wait_for_function("()=>workspaceStatusResolved&&!input.disabled&&pdfDeviceAllowed()&&currentClockScope()")
    assert not p.evaluate("()=>chatReady")
    posts=[]; p.on("request", lambda r: posts.append(r.url) if r.method=="POST" else None)
    field=p.locator("#message"); send=p.get_by_role("button",name="Send message",exact=True)
    d=p.get_by_role("dialog",name="Read PDF on device",exact=True)
    def read():
        p.evaluate("()=>{clearAttachments();syncSendButton();}")
        p.locator("#attachments").set_input_files(payload(raw))
        field.fill("\n"+TA+"\n");expect(send).to_be_enabled()
        send.click();d.get_by_role("button",name="Extract text",exact=True).click()
        review=d.get_by_role("textbox",name="Review extracted text");expect(review).to_be_visible(timeout=24000)
        assert hashlib.sha256(review.input_value().encode()).hexdigest()==INVOICE_SHA
    read();d.get_by_role("button",name="Cancel",exact=True).click();expect(p.locator(".pdf-device-dialog")).to_have_count(0)
    count=len(srv.pdf_asset_requests);c.set_offline(True);read()
    with p.expect_download(timeout=15000) as event:d.get_by_role("button",name="Download TXT",exact=True).click()
    assert hashlib.sha256(Path(event.value.path()).read_bytes()).hexdigest()==INVOICE_SHA
    assert len(srv.pdf_asset_requests)==count and not posts
    c.close();print("PASS Chromium local keyless automatic Tamil PDF warm offline: real TXT and zero new asset/server POST requests.",flush=True)


def replacement_owner(browser,origin,raw):
    c=browser.new_context(viewport={"width":390,"height":844},accept_downloads=True)
    def signup():
        return c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"PDF review owner","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert signup().ok
    p=c.new_page();p.goto(origin);p.wait_for_function("()=>workspaceStatusResolved&&chatReady&&!input.disabled&&currentClockScope()")
    p.locator("#attachments").set_input_files(payload(raw));p.locator("#message").fill(EN)
    p.get_by_role("button",name="Send message",exact=True).click()
    d=p.get_by_role("dialog",name="Read PDF on device",exact=True);d.get_by_role("button",name="Extract text",exact=True).click()
    expect(d.get_by_role("textbox",name="Review extracted text")).to_be_visible(timeout=24000)
    assert signup().ok
    d.get_by_role("button",name=ADD,exact=True).click()
    expect(p.locator("#workspace-session-recovery")).to_be_visible(timeout=10000)
    expect(p.locator(".pdf-device-dialog")).to_have_count(0,timeout=10000)
    assert "Invoice 1234" not in p.locator("#message").input_value()
    c.close();print("PASS Chromium actual replacement signed-in cookie denies Add from selected-PDF review.",flush=True)


def main():
    assert available(), "Prepare the existing verified PDF.js device assets first."
    fixtures=fixture_variants()
    engines=os.getenv("PDF_ROUTE_TEST_ENGINE","chromium,webkit").split(",")
    widths={int(x) for x in os.getenv("PDF_ROUTE_TEST_WIDTHS","1363,390,320").split(",")}
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        root=Path(tmp)
        for engine in engines:
            kwargs={"headless":True}
            if engine=="chromium" and os.getenv("OXYGEN_TEST_CHROMIUM"):kwargs["executable_path"]=os.environ["OXYGEN_TEST_CHROMIUM"]
            browser=getattr(pw,engine).launch(**kwargs)
            try:
                for local,ready in [(False,False),(True,False)]+([(True,True),(False,True)] if engine=="chromium" else []):
                    srv=ThreadingHTTPServer(("127.0.0.1",0),partial(RecordedQuiet,chat=Chat(root/(engine+f"-{ready}.sqlite3"),Adapter(ready)) if local else None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                    srv.pdf_asset_requests=[]
                    if not local:srv.accounts=Accounts(root/(engine+f"-accounts-{ready}"),lambda path:Chat(path,Adapter(ready)));srv.local_personal_keys=False
                    origin=f"http://127.0.0.1:{srv.server_port}";Thread(target=srv.serve_forever,daemon=True).start()
                    try:
                        if not local and ready:
                            if 390 in widths:replacement_owner(browser,origin,fixtures["invoice"])
                            continue
                        for w,h in ([(1363,936),(390,844),(320,640)] if not local else [(1363,936)]):
                            if w in widths:exercise(browser,origin,w,h,local,ready,engine,fixtures,srv)
                        if local and not ready and engine=="chromium" and 1363 in widths:warm_offline(browser,origin,srv,fixtures["invoice"])
                    finally:srv.shutdown();srv.server_close()
            finally:browser.close()


if __name__=="__main__":main()
