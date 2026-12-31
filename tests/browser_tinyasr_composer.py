"""Real ChatTPG composer + settings entrypoints; original synthetic/public fixture audio only.
The test server uses exact verified static catalog; boundary tests substitute the worker response only.
Run with TINY_PROOF and TINY_UPSTREAM, TINY_COMPOSER_REAL=1 for actual pinned model runs.
"""
import base64,hashlib,json,os
from pathlib import Path
from urllib.parse import urljoin
import time
from tests import browser_dictation_live as base
from tests.browser_sidebar_navigation import sidebar_target
from playwright.sync_api import expect
ROOT=Path(__file__).resolve().parents[1]
CATALOG=(ROOT/'web/tinyasr/catalog.json').read_bytes()
C=json.loads(CATALOG)
PREFIX='/tinyasr/assets/'+C['upstream']+'/'
REAL=os.environ.get("TINY_COMPOSER_REAL")=="1"
UP=Path(os.environ.get("TINY_UPSTREAM","/tmp/umar-tinyasr-proof/tinyasr"))
FIX=Path(os.environ.get("TINY_PROOF","/workspace/scratch/063164e6e18d/tinyasr-c465-local-proof"))/'fixtures'
ASSETS=[]
STUB=b"""
let got=false,frames=0;
onmessage=({data})=>{
    if(data.op==="start")postMessage({type:"initialized",lang:data.lang,mode:data.mode});
    else if(data.op==="pcm"){got=true;frames+=data.pcm.length;postMessage({type:"events",events:[{type:"partial",open:[{text:"example"}],tail:[]}]});}
    else if(data.op==="finish"){if(got)postMessage({type:"events",events:[{type:"commit",words:[{text:"final"},{text:"draft"}]}]});postMessage({type:"finished",frames});}
};
"""
class Pilot(base.Quiet):
    def do_GET(self):
        if self.path=="/tinyasr/catalog.json":data=CATALOG;ct="application/json";policy="default-src 'none'"
        elif self.path=="/tinyasr/worker.js":
            data=(ROOT/"web/tinyasr/worker.js").read_bytes() if REAL else STUB;ct="text/javascript"
            policy="default-src 'none'; script-src 'wasm-unsafe-eval'; connect-src http://127.0.0.1:"+str(self.server.server_port)+PREFIX+"; worker-src 'none'" if REAL else "default-src 'none'; connect-src 'none'"
        elif REAL and self.path.startswith(PREFIX) and self.path[len(PREFIX):] in C["assets"]:
            name=self.path[len(PREFIX):];data=(UP/("web" if name.endswith(".wasm") else "models")/name).read_bytes();ct="application/wasm" if name.endswith(".wasm") else "application/octet-stream";policy="default-src 'none'";ASSETS.append((name,bool(self.headers.get("Cookie"))))
        else:return super().do_GET()
        self.send_response(200);self.send_header("Content-Type",ct);self.send_header("Content-Length",str(len(data)));self.send_header("Content-Security-Policy",policy);self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.send_header("Cross-Origin-Resource-Policy","same-origin");self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass
def exercise(p,w,h,touch):
    def wait(expr,timeout=40):
        until=time.monotonic()+timeout
        while not p.evaluate("()=>Boolean("+expr+")"):
            if time.monotonic()>=until:raise AssertionError((expr,p.locator("#mic-status").inner_text()))
            p.wait_for_timeout(50)
    field=p.locator("#message");mic=p.locator("#mic");stop=p.locator("#dictation-confirm");cancel=p.locator("#dictation-cancel")
    act=lambda el:el.tap() if touch else el.click()
    sent=[];workers=[];routes=[]
    p.on("request",lambda r:routes.append(r.url))
    p.on("request",lambda r:sent.append(r.url) if r.method not in ("GET","HEAD") else None)
    p.on("worker",lambda wk:workers.append(wk.url))
    wait("window.account && !input.disabled && micConfig?.ready")
    p.evaluate("window.prefsReady")
    assert p.evaluate("!window.tinyAsrSelected()"),"default changed"
    # Real existing path, default engine remains independent of TinyASR.
    field.fill("Original");act(mic);wait("capture?.phase==='recording'");p.evaluate("fx.samples(fx.rate,.14)");act(stop);wait("!capture");expect(field).to_have_value("Original "+base.TEST_TRANSCRIPT)
    assert not workers and len([r for r in sent if r.endswith("/api/transcribe")])==1
    sent.clear()
    # Actual profile/settings navigation; acknowledged account preference and complete exact catalog.
    if touch and not p.evaluate("document.body.classList.contains('mobile-sidebar-open')"):p.locator("#sidebar-toggle").click()
    sidebar_target(p,"#account-settings").click()
    p.get_by_role("searchbox",name="Search settings").fill("live transcription")
    p.get_by_role("searchbox",name="Search settings").press("Enter")
    engine=p.get_by_role("combobox",name="Speech-to-text engine");language=p.get_by_role("combobox",name="TinyASR language")
    expect(engine).to_have_value("configured");expect(language).to_be_enabled()
    vals=language.locator("option").evaluate_all("opts=>opts.map(o=>o.value)");assert set(vals)==set(C["languageToPack"])|{""}, len(vals)
    lang="ta" if touch else "en"
    if not REAL:lang="ar-Gulf"
    engine.select_option("tinyasr");expect(engine).to_be_enabled()
    language.select_option(lang);expect(language).to_be_enabled()
    parsed=json.loads(p.request.get(urljoin(p.url,"/api/settings")).json()["config"]["ui_prefs"])
    assert parsed["sttEngine"]=="tinyasr" and parsed["tinyAsrLanguage"]==lang
    p.locator("#full-settings-back").click()
    p.evaluate("fx.approve=false;window.confirm=()=>fx.approve;fx.count=fx.streams.length")
    field.fill("Keep");before=len(workers);act(mic);wait("!capture")
    assert p.evaluate("fx.streams.length===fx.count") and len(workers)==before
    p.evaluate("fx.approve=true")
    act(mic);wait("capture?.phase==='recording'",80)
    if REAL:
        previews=[];lab="human-ta1" if lang=="ta" else "en";clip=(FIX/(lab+".f32")).read_bytes();p.evaluate("fx.rate=48000")
        # Current fake AudioContext is at 48k; repeat each source sample 3x
        # so the real resampling path feeds exact 16k source frames.
        for off in range(0,len(clip),12800):
            packet=base64.b64encode(clip[off:off+12800]).decode()
            p.evaluate("""b=>{const o=Uint8Array.from(atob(b),c=>c.charCodeAt(0));const src=new Float32Array(o.buffer);const res=new Float32Array(src.length*3);for(let i=0;i<src.length;i++)res.fill(src[i],i*3,i*3+3);fx.node.port.onmessage({data:res})}""",packet)
            p.wait_for_timeout(450)
            partial=field.input_value()
            if partial!="Keep" and (not previews or previews[-1]!=partial):previews.append(partial)
        act(stop);wait("!capture",90)
        got=field.input_value();assert got.startswith("Keep ") and len(got)>9,got
        assert p.evaluate("fx.streams.at(-1).stopped&&!visibleMessages.length")
        assert not any(cookie for _,cookie in ASSETS)
        print(json.dumps({"viewport":w,"real_fixture":lab,"transcript":got,"asset_cookies":0,"language_options":len(vals)-1,"live_preview_updates":len(previews)},ensure_ascii=False),flush=True)
    else:
        p.evaluate("fx.samples(fx.rate*.4,.16)");expect(field).to_have_value("Keep example")
        act(stop);expect(field).to_have_value("Keep final draft");expect(p.locator("#dictation-bar")).to_be_hidden()
        assert p.evaluate("fx.streams.at(-1).stopped&&!visibleMessages.length")
        # Edit protection, cancellation, hidden-page termination and stale/late worker events.
        act(mic);wait("capture?.phase==='recording'");p.evaluate("fx.samples(fx.rate*.4,.16)");expect(field).to_have_value("Keep final draft example")
        field.fill("My edit");act(stop);review=p.get_by_role("dialog",name="Review dictation");expect(review).to_be_visible();expect(field).to_have_value("My edit");review.get_by_role("button",name="Keep current draft").click()
        act(mic);wait("capture?.phase==='recording'");p.evaluate("fx.samples(fx.rate*.4,.16)");expect(field).to_have_value("My edit example");act(cancel);expect(field).to_have_value("My edit")
        act(mic);wait("capture?.phase==='recording'");p.evaluate("fx.samples(fx.rate*.4,.16);window.dispatchEvent(new Event('pagehide'))");expect(field).to_have_value("My edit")
        act(mic);wait("capture?.phase==='recording'");p.evaluate("fx.samples(fx.rate*.4,.16);fx.oldAcct=window.account;window.account={...account}");wait("!capture");expect(field).to_have_value("My edit");p.evaluate("window.account=fx.oldAcct;syncDictationUI()")
        p.evaluate("""fx.originalWorker=Worker;window.Worker=class{constructor(){fx.curWorker=this;}postMessage(m){fx.lastOp=m;}terminate(){this.dead=true;}};fx.count=fx.streams.length;""")
        act(mic);wait("capture?.phase==='starting' && !!fx.curWorker");assert p.evaluate("fx.lastOp.lang==='ar-Gulf'");act(cancel);p.evaluate("fx.curWorker.onmessage({data:{type:'initialized',lang:'ar-Gulf'}})");assert p.evaluate("fx.curWorker.dead && fx.count===fx.streams.length && !capture")
        act(mic);wait("capture?.phase==='starting'&&!fx.curWorker.dead");p.evaluate("fx.curWorker.onmessage({data:{type:'error',message:'unsupported'}})");wait("!capture");assert p.evaluate("fx.count===fx.streams.length&&!visibleMessages.length")
        p.evaluate("void(window.Worker=fx.originalWorker)")
        # Worker cannot keep up: no drop/skip/fallback.
        act(mic);wait("capture?.phase==='recording'");p.evaluate("for(let i=0;i<30 && capture;i++)fx.samples(fx.rate*.2,.11)");wait("!capture")
        expect(field).to_have_value("My edit");assert p.evaluate("fx.streams.every(t=>t.stopped)")
        p.evaluate("window.prefs.tinyAsrLanguage='not-supported';syncDictationUI();fx.count=fx.streams.length");act(mic);wait("!capture");assert p.evaluate("fx.count===fx.streams.length")
        # Actual HttpOnly-cookie loss while model preparation is pending;
        # document account object is deliberately unchanged. The worker-ready
        # continuation must ask the server before it can open the microphone.
        p.evaluate("""window.prefs.tinyAsrLanguage='ar-Gulf';syncDictationUI();window.Worker=class{
            constructor(){fx.curWorker=this;this.dead=false;}postMessage(m){fx.lastOp=m;}terminate(){this.dead=true;}
        };fx.count=fx.streams.length;fx.docAccount=window.account;""")
        act(mic);wait("capture?.phase==='starting' && !fx.curWorker.dead && fx.lastOp.lang==='ar-Gulf'")
        assert p.context.cookies(),"disposable account cookie was missing before the test"
        late=os.environ.get("TINY_COOKIE_GATE")=="after-grant"
        if late:
            # Hold the synthetic physical permission request after the server
            # has authorized capture. No physical microphone is used.
            p.evaluate("""Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:()=>new Promise(resolve=>{
                fx.grant=()=>{const track={stopped:false,stop(){this.stopped=true;},addEventListener(){}};
                fx.streams.push(track);resolve({getTracks:()=>[track],getAudioTracks:()=>[track]});};
            })})""")
            p.evaluate("fx.curWorker.onmessage({data:{type:'initialized',lang:'ar-Gulf',mode:'stream'}})")
            wait("typeof fx.grant==='function' && capture.phase==='starting'")
        session_checks=len([u for u in routes if u.endswith("/api/session")])
        p.context.clear_cookies()
        assert p.evaluate("window.account===fx.docAccount"),"must exercise stale document metadata, not JS account replacement"
        if late:p.evaluate("fx.grant()")
        else:p.evaluate("fx.curWorker.onmessage({data:{type:'initialized',lang:'ar-Gulf',mode:'stream'}})")
        wait("!capture && fx.curWorker.dead")
        if late:
            assert p.evaluate("fx.count+1===fx.streams.length && fx.streams.at(-1).stopped && fx.lastOp.op==='start'"),"late microphone grant not discarded"
        else:assert p.evaluate("fx.count===fx.streams.length"),"microphone opened after cookie expiry"
        assert len([u for u in routes if u.endswith("/api/session")])>session_checks,"missing exact-session verification"
        print(f"PASS {w}x{h}: default-off original route; {len(vals)-1} exact catalog choices/persisted variant; explicit consent; live/final/edits/cancel/pagehide/session/late-init/error/overload fail closed; actual expired-cookie {'post-grant' if late else 'pre-mic'} fence blocks recording",flush=True)
    assert not any("transcrib" in r or "/api/chat" in r or "/speech/" in r or "/api/shared-free-voice/" in r for r in sent),sent
    # Settings loaded catalog once, warm sessions reused the verified page snapshot.
    assert len([u for u in routes if u.endswith("/tinyasr/catalog.json")])==1,routes
if __name__=='__main__':
    base.Quiet=Pilot;base.exercise=exercise;base.run(((1363,936,False),(390,844,True)))
