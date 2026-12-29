"""Signed-in image chooser: real local auth plus synthetic same-origin provider replies."""
import gzip
import io
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from tests import browser_workspace_entry as entry

PREFIX="/api/shared-free-image/"

def image():
    out=io.BytesIO()
    Image.new("RGB",(8,8),(25,100,180)).save(out,"PNG")
    return out.getvalue()


def exercise(page,width,height,touch):
    page.set_default_timeout(15000)
    page.wait_for_function("()=>window.account && !document.querySelector('#message').disabled")
    page.evaluate("window.prefsReady")
    origin=page.url.rstrip("/")
    ctx=page.context
    shared=[]
    eligible={"available":True,"provider":"Cloudflare Workers AI","model":"FLUX.1 schnell","promptOnly":True,"persistent":False}
    sample=image()
    wide=io.BytesIO();Image.new("RGB",(1025,1)).save(wide,"PNG")
    bad_pngs={"wrong-magic":b"not a PNG", "too-wide":wide.getvalue(), "too-large":b"0"*(3*1024*1024+1)}
    status_mode=[404]
    selected_revision=[None]
    generate_mode=["success"]
    def route(req):
        method=req.request.method
        assert method=="POST"
        path=req.request.url.split(PREFIX)[-1]
        assert req.request.headers.get("x-oxygen-workspace-context")
        assert req.request.headers.get("x-oxygen-provider")==selected_revision[0]
        body=req.request.post_data
        shared.append((path,json.loads(body) if body else None))
        if path=="status":
            assert not body
            if status_mode[0]==404:return req.continue_() # real default-off backend
            if status_mode[0]==403:return req.fulfill(status=403,json={"error":"Unavailable"})
            if status_mode[0]=="wrong":return req.fulfill(status=200,json={**eligible,"persistent":True})
            return req.fulfill(status=200,json=eligible)
        if path=="cancel":return req.fulfill(status=200,json={"stopped":True})
        assert path=="generate"
        if generate_mode[0]=="quota":return req.fulfill(status=429,json={"error":"Limit reached"})
        if generate_mode[0]=="bad":return req.fulfill(status=200,content_type="text/html",body="<p>Not an image</p>")
        if generate_mode[0] in bad_pngs:return req.fulfill(status=200,content_type="image/png",body=bad_pngs[generate_mode[0]])
        return req.fulfill(status=200,content_type="image/png",body=sample)
    page.route("**/api/shared-free-image/*",route)
    page.evaluate("""()=>{
        const make=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL),actual=window.fetch.bind(window);
        window.pilotRevoked=[];window.pilotCreated=[];
        URL.createObjectURL=(blob)=>{const u=make(blob);window.pilotCreated.push(u);return u;};
        URL.revokeObjectURL=u=>{window.pilotRevoked.push(u);return revoke(u);};
        window.fetch=(url,options)=>{
            const result=actual(url,options);
            if(window.holdPilot&&String(url).endsWith('/api/shared-free-image/generate')){
                window.holdPilot=false;
                return result.then(response=>new Promise(resolve=>{window.releasePilot=()=>resolve(response);}));
            }
            return result;
        };
    }""")
    dialog=page.get_by_role("dialog",name="Create image",exact=True)
    def chooser():
        page.locator("#attach").click()
        page.locator("#attachment-menu").get_by_role("button",name="Create image",exact=False).click()
        expect(dialog).to_be_visible()
        box=dialog.bounding_box()
        assert box["x"]>=-1 and box["y"]>=-1 and box["x"]+box["width"]<=width+1 and box["y"]+box["height"]<=height+1,box
    def consent():
        dialog.get_by_role("checkbox").check()
        dialog.get_by_role("button",name="Check availability").click()
    def prepare():
        status_mode[0]=200
        chooser()
        expect(dialog.get_by_role("textbox",name="Image description")).to_have_value("")
        dialog.get_by_role("textbox",name="Image description").fill("A small blue landscape")
        consent()
        expect(dialog.get_by_role("status")).to_contain_text("Available for this sign-in")
        expect(dialog.get_by_role("button",name="Generate",exact=True)).to_be_enabled()
    def close():
        dialog.get_by_role("button",name="Close",exact=True).click()
        expect(dialog).to_have_count(0)
    def run_image():
        dialog.get_by_role("button",name="Generate",exact=True).click()

    editor=page.locator("#message")
    editor.fill("Private draft not to be sent")
    chooser();expect(dialog.get_by_role("button",name="Generate",exact=True)).to_be_disabled()
    expect(dialog.get_by_role("button",name="Check availability")).to_be_disabled()
    dialog.get_by_role("textbox",name="Image description").fill("Never sent")
    close(); assert shared==[]
    expect(editor).to_have_value("Private draft not to be sent")

    chooser();consent();expect(dialog.get_by_role("status")).to_contain_text("unavailable")
    expect(dialog.get_by_role("button",name="Generate",exact=True)).to_be_disabled();close()
    assert shared==[("status",None)]
    for denied in (403,"wrong"):
        status_mode[0]=denied
        chooser();consent();expect(dialog.get_by_role("status")).to_contain_text("unavailable")
        expect(dialog.get_by_role("button",name="Generate",exact=True)).to_be_disabled();close()

    chooser();dialog.get_by_role("button",name="Local image request").click()
    expect(editor).to_have_value("Generate an image of Private draft not to be sent")
    chooser();dialog.get_by_role("button",name="Text-poster request").click()
    expect(editor).to_have_value("Create an offline text poster about Private draft not to be sent")
    assert all(action=="status" for action,_ in shared)

    assert len([action for action,_ in shared if action=="status"])==3
    for scenario in ("quota","bad","wrong-magic","too-wide","too-large"):
        before=len([action for action,_ in shared if action=="generate"])
        generate_mode[0]=scenario
        prepare();run_image();expect(dialog.get_by_role("status")).to_contain_text("No automatic retry")
        assert len([action for action,_ in shared if action=="generate"])==before+1
        expect(dialog.locator("img")).to_be_hidden()
        expect(dialog.get_by_role("button",name="Generate",exact=True)).to_be_disabled()
        close()
    generate_mode[0]="success"
    prepare();run_image()
    picture=dialog.get_by_role("img",name="Generated image preview")
    expect(picture).to_be_visible()
    page.wait_for_function("()=>document.querySelector('.shared-image-preview').naturalWidth===8")
    href=picture.get_attribute("src")
    assert href.startswith("blob:")
    with page.expect_download() as download:
        dialog.get_by_role("button",name="Download image").click()
    assert download.value.path().read_bytes()==sample
    close()
    assert page.evaluate("(u)=>window.pilotRevoked.includes(u)",href)
    generated=[payload for action,payload in shared if action=="generate"]
    for payload in generated:
        assert set(payload)=={"requestId","prompt","consent"} and payload["consent"] is True
        assert len(payload["requestId"])==32 and all(c in "0123456789abcdef" for c in payload["requestId"])
        assert payload["prompt"]=="A small blue landscape"
    assert not page.evaluate("""async()=> (await request('/api/workspace',{method:'POST',headers:{'Content-Type':'application/json'},body:'{"action":"list"}'})).files.length""")

    # The explicit image tool has an independent reviewed owner gate. The
    # frontend must send only the current chat revision, never its credential.
    selected_revision[0]="fixture-current-revision"
    page.evaluate("window.personalProvider={provider:'gemini',revision:'fixture-current-revision'}")
    prepare();run_image()
    expect(picture).to_be_visible()
    close()
    prepare()
    page.evaluate("()=>{window.holdPilot=true;window.releasePilot=null;}")
    run_image();page.wait_for_function("()=>typeof window.releasePilot==='function'")
    before=len(page.evaluate("window.pilotCreated"))
    page.evaluate("window.personalProvider={provider:'gemini',revision:'fixture-new-revision'}")
    expect(dialog).to_have_count(0)
    page.evaluate("window.releasePilot()")
    page.wait_for_timeout(200)
    assert len(page.evaluate("window.pilotCreated"))==before
    page.evaluate("()=>{window.personalProvider=null;window.holdPilot=false;}")
    selected_revision[0]=None

    for method in ("Stop","Close"):
        prepare()
        page.evaluate("()=>{window.holdPilot=true;window.releasePilot=null;}")
        run_image();page.wait_for_function("()=>typeof window.releasePilot==='function'")
        before=len(page.evaluate("window.pilotCreated"))
        rid=next(payload["requestId"] for action,payload in reversed(shared) if action=="generate")
        dialog.get_by_role("button",name=method,exact=True).click()
        page.wait_for_timeout(200)
        assert ("cancel",{"requestId":rid}) in shared
        page.evaluate("window.releasePilot()")
        page.wait_for_timeout(200)
        assert len(page.evaluate("window.pilotCreated"))==before
        if method=="Stop":expect(dialog.locator("img")).to_be_hidden();close()
        else:expect(dialog).to_have_count(0)

    # Open by the real Images view, not only the attachment menu.
    if touch and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
        page.locator("#sidebar-toggle").click()
    page.locator("#sidebar-more-btn").click()
    page.locator("#sidebar-more-menu").get_by_role("button",name="Images",exact=True).click()
    page.locator("#space-view header").get_by_role("button",name="Create",exact=True).click()
    page.get_by_role("dialog",name="Create",exact=True).get_by_role("button",name="Create image",exact=True).click()
    expect(dialog).to_be_visible();close()
    page.locator("#space-view").get_by_role("button",name="Back to chat",exact=True).click()

    # An actual replacement cookie invalidates an old context, even if a
    # previously completed response was delayed in the browser.
    prepare();page.evaluate("()=>{window.holdPilot=true;window.releasePilot=null;}")
    run_image();page.wait_for_function("()=>typeof window.releasePilot==='function'")
    before=len(page.evaluate("window.pilotCreated"))
    switched=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
          data={"name":"Second image fixture","email":f"image-new-{width}@example.test","password":"disposable-fixture-password"})
    assert switched.ok
    # Release without manually forcing a session check; production publication
    # must perform the ordinary signed-in context validation before pixels show.
    page.evaluate("window.releasePilot()")
    expect(page.locator("#workspace-session-recovery")).to_be_visible()
    expect(dialog).to_have_count(0)
    assert len(page.evaluate("window.pilotCreated"))==before
    page.locator("#workspace-session-recovery").get_by_role("link",name="Reload workspace").click()
    page.wait_for_function("()=>window.account?.name==='Second image fixture'&&!document.querySelector('#message').disabled")
    print(f"PASS {width}: no requests on decline; real off + ineligible/mismatched + available; prompt-only consent; quota/wrong MIME/magic/size/dimensions; exact ephemeral PNG and download; Stop/close cancel and revoke; Images entry; account replacement rejects late output",flush=True)

def exercise_http_encoding():
    """Real loopback HTTP wire framing; no live provider, no image generation."""
    eligible={"available":True,"provider":"Cloudflare Workers AI","model":"FLUX.1 schnell","promptOnly":True,"persistent":False}
    plain=json.dumps(eligible).encode()
    packed=gzip.compress(plain,compresslevel=1,mtime=0)
    assert len(packed)!=len(plain)
    large=gzip.compress(json.dumps({**eligible,"padding":"x"*5000}).encode(),mtime=0)
    assert len(large)<4096
    # Identity size must still match, but gzip Content-Length describes wire
    # bytes, not the decoded Fetch stream. Test actual Chromium decoding, not
    # Route.fulfill() with a synthetic already-decoded response.
    scenarios=[
        ("identity",plain,None,len(plain),True),
        ("no length",plain,None,None,True),
        ("gzip",packed,"gzip",len(packed),True),
        ("gzip no length",packed,"gzip",None,True),
        ("decoded limit",large,"gzip",len(large),False),
        ("invalid gzip",b"not gzip","gzip",8,False),
        ("truncated identity",plain,None,len(plain)+1,False),
    ]
    js=(Path(__file__).resolve().parents[1]/"web/js/shared-image.js").read_bytes()
    html=b'''<!doctype html><meta charset=utf-8><button id=open>Open</button><script>
window.account={email:'fixture@example.test',name:'Image fixture',sessionContext:'synthetic-context'};
const workspaceSessionContext=window.account.sessionContext;
let workspaceSessionBlocked=false,threadEpoch=1,workspaceViewEpoch=1;
const workspaceFetch=(path,opts)=>fetch(path,{...opts,headers:{...opts.headers,'X-Oxygen-Workspace-Context':workspaceSessionContext}});
</script><script src=/shared-image.js></script><script>
document.getElementById('open').onclick=()=>window.openSharedImagePicker();</script>'''
    state={"scenario":None,"hits":[]}
    class Fixture(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            if self.path not in ("/","/shared-image.js"):
                self.send_error(404);return
            data,ctype=(js,"text/javascript") if self.path=="/shared-image.js" else (html,"text/html")
            self.send_response(200);self.send_header("Content-Type",ctype)
            self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
        def do_POST(self):
            if (self.path!=PREFIX+"status" or self.headers.get("Content-Length","0")!="0" or
                    self.headers.get("X-Oxygen-Workspace-Context")!="synthetic-context"):
                state["hits"].append("unexpected request");self.send_error(400);return
            name,data,encoding,length,_=state["scenario"]
            state["hits"].append(name)
            self.send_response(200);self.send_header("Content-Type","application/json; charset=utf-8")
            if encoding is not None:self.send_header("Content-Encoding",encoding)
            if length is not None:self.send_header("Content-Length",str(length))
            self.end_headers();self.wfile.write(data)
    server=ThreadingHTTPServer(("127.0.0.1",0),Fixture)
    Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            try:
                ctx=browser.new_context(service_workers="block")
                ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                page=ctx.new_page();page.goto(origin)
                for scenario in scenarios:
                    state["scenario"]=scenario
                    name,_,_,_,ok=scenario
                    page.locator("#open").click()
                    dlg=page.get_by_role("dialog",name="Create image",exact=True)
                    dlg.get_by_role("checkbox").check()
                    dlg.get_by_role("button",name="Check availability").click()
                    expect(dlg.get_by_role("status")).to_contain_text("Available for this sign-in" if ok else "unavailable")
                    expect(dlg.get_by_role("button",name="Generate",exact=True)).to_be_disabled()
                    dlg.get_by_role("button",name="Close",exact=True).click()
                    print(f"PASS real HTTP {name}: {'available' if ok else 'fail closed'}; empty status only",flush=True)
                ctx.close()
            finally:browser.close()
        assert state["hits"]==[item[0] for item in scenarios]
    finally:
        server.shutdown();server.server_close()

if __name__=="__main__":
    exercise_http_encoding()
    entry.exercise=exercise
    entry.run(((1363,936,False),(390,844,True)))
