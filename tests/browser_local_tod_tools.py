"""Real calculator-only TOD UI + HTTP, synthetic final STT/device boundary.
No model weights, physical microphone, TTS or provider calls are exercised.
"""
from contextlib import closing
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect

from app import Chat,ThreadingHTTPServer
from backend import local_tod_tools,storage
from backend.accounts import Accounts
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import MEDIA,ready,call_options
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet

SETUP="""lang => {
  // Deliberate synthetic boundary: already-installed selected pack is
  // simulated, no claim of actual TinyASR language recognition quality.
  Object.assign(window.prefs,{sttEngine:'tinyasr',tinyAsrLanguage:lang,tinyAsrRememberModel:true,liveTranscript:true,handsFree:false});
  window.publisherVoice={enabled:true,have:async(group,lang)=>group==='asr'&&['en','ta'].includes(lang)&&!fx.missingPack,setupReplyVoice:()=>false};
  fx.final=lang==='ta'?'சென்னையில் இப்போ என்ன நேரம்?':'Time in Abu Dhabi'; fx.finalized=0; fx.opened=0; fx.cancelled=0;
  window.openTinyAsrSession=async o=>{
    if(!o.isCurrent()||o.lang!==lang||o.mode!=='stream'||!o.rememberModel)throw Error('invalid local STT scope');
    fx.opened++;let stopped=false;
    return {push:a=>{if(stopped||!o.isCurrent()||!(a instanceof Float32Array))throw Error('invalid synthetic PCM');
        o.onPreview('synthetic interim never sent');return true;},
      finish:async()=>{fx.finalized++;if(fx.holdFinal)await new Promise(r=>fx.releaseFinal=r);return fx.final;},
      cancel:()=>{if(!stopped){stopped=true;fx.cancelled++;}}};
  };
  openMicrophone=async(device,current,samples,onerror,options)=>{
    if(!current())return;
    if(options?.verifyGrant&&!await options.verifyGrant())throw Error('stale mic grant');
    if(!current())return;
    fx.micStarts++;fx.samples=samples;device.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
  };
  fx.turn=()=>{
    fx.samples(new Float32Array(16000).fill(.1));fx.samples(new Float32Array(16000));
  };
  // No normal player or server speech is allowed in the calculator pilot.
  fetchServerTtsBlob=async()=>{throw Error('unexpected server TTS');};
}"""

def run(browser,server,origin,width):
    mobile=width<600
    language="ta" if mobile else "en"
    c=browser.new_context(viewport={"width":width,"height":844 if mobile else 936},is_mobile=mobile,has_touch=mobile,service_workers="block",locale="en-US")
    c.add_init_script(MEDIA)
    outside=[];forbidden=[];errors=[];requests=[];end_posts=[];held=[];hold_scope=[False];tamper=[None]
    def guard(route):
        req=route.request;url=req.url
        if not url.startswith(origin+"/"):
            outside.append((req.resource_type,req.method));return route.abort()
        if req.method=="POST" and url.startswith(origin+local_tod_tools.PREFIX):
            op=url.rsplit("/",1)[1];data=req.post_data_json
            requests.append((op,data))
            assert not any(k in req.headers for k in ("x-oxygen-provider","x-oxygen-audio-stt","x-oxygen-audio-tts"))
            if op=="scope" and data.get("turn") and hold_scope[0]:
                hold_scope[0]=False;held.append(route);return
            if op=="turn":
                assert set(data)=={"session","generation","nonce","turn","message"}
                assert "interim" not in data["message"]
                if tamper[0]:
                    mode=tamper[0];tamper[0]=None
                    response=route.fetch();body=response.json()
                    assert response.status==200 and body["message"]==data["message"]
                    if mode=="answer":body["answer"]="x = 999 (tampered fixture)"
                    elif mode=="source":
                        assert len(body["sources"])==1
                        body["sources"][0]["retrieved"]="2000-01-01T00:00:00+00:00"
                    elif mode=="capability":body["capability"]="local.current_clock"
                    elif mode=="turn":body["turn"]="00000000-0000-4000-8000-000000000001"
                    return route.fulfill(json=body)
        elif req.method=="POST" and url.endswith("/api/call-end"):
            end_posts.append(req.post_data_json)
        elif req.method=="POST" and ("/api/chat" in url or "/api/tts" in url or "/api/transcribe" in url or
               "/api/skydive" in url or "/api/provider" in url or "/api/delegated-tasks" in url or "/api/attachments" in url):
            forbidden.append(url.split(origin)[-1]);return route.abort()
        return route.continue_()
    c.route("**/*",guard)
    before={owner for owner,_ in server.accounts.workspaces_snapshot()}
    r=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Calculator fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(24)})
    assert r.ok,r.text()
    p=c.new_page();p.on("pageerror",lambda error:errors.append(str(error)));p.goto(origin,wait_until="domcontentloaded")
    ready(p,"window.account && workspaceStatusResolved && micConfig?.privateCalculatorCall && profile?.name")
    [(owner,chat)]=[(o,w) for o,w in server.accounts.workspaces_snapshot() if o not in before]
    chat.state.update_config({"ui_prefs_patch":{"sttEngine":"tinyasr","tinyAsrLanguage":language,"tinyAsrRememberModel":True}})
    p.evaluate(SETUP,language);l=p.locator
    act=lambda target:target.tap() if mobile else target.click()
    if mobile:act(l("#sidebar-toggle"))
    act(l("#dot-mode-btn"))
    ready(p,"activeThreadId==='dot' && !chatSurface.hidden && workspaceStatusResolved")
    # The application may reapply persisted UI prefs during route load.
    p.evaluate(SETUP,language)
    p.evaluate("""()=>{fx.rendered=[];const original=recordSpeech;recordSpeech=function(call,role,content,sources){
        if(role==='assistant')fx.rendered.push(content);
        return original(call,role,content,sources);
    };}""")
    def start():
        act(l("#call-open"))
        dialog=p.get_by_role("dialog",name="Private local calculator call")
        expect(dialog).to_be_visible()
        assert p.evaluate("fx.micStarts===fx.micStops && !activeCall")
        act(dialog.get_by_role("button",name="Start private calculator call",exact=True))
    def listening():
        ready(p,"activeCall?.localToolPilot && activeCall.phase==='Listening' && !!activeCall.device && !!activeCall.tinyTurn?.tinySession")
    def rows():
        with closing(storage.connect(chat.database)) as db:
            return db.execute("SELECT role,content,voice_session,voice_turn,local_voice_tool FROM messages ORDER BY id").fetchall()
    def speak(text):
        p.evaluate("text=>{fx.final=text;fx.turn();}",text)
    # Ordinary choice remains separate and model-gated in this keyless
    # fixture; Cancel never creates a calculator receipt or opens mic.
    act(l("#call-open"))
    dialog=p.get_by_role("dialog",name="Private local calculator call")
    act(dialog.get_by_role("button",name="Ordinary call",exact=True))
    ready(p,"!activeCall && !pendingCallSetup && turnStatus.textContent.includes('ready microphone and chat')")
    assert not requests and p.evaluate("fx.micStarts===0")
    # Missing pack does not start mic, provider, or hidden download.
    p.evaluate("fx.missingPack=true");start()
    ready(p,"!pendingCallSetup && !activeCall && turnStatus.textContent.includes('Install')")
    assert not any(op=="start" for op,_ in requests)
    p.evaluate("fx.missingPack=false");start();listening()
    assert p.evaluate("!activeCall.background && activeCall.captions && !chatReady && document.querySelector('#call-video').disabled")
    sid=p.evaluate("activeCall.id")
    # Even direct form submission with a selected genuine file cannot
    # reach attachment extraction, task review or any provider.
    p.evaluate("""()=>{input.value='Review a separate task: Solve 2x=4';
        selectedFiles.push(new File(['synthetic content'],'fixture.txt',{type:'text/plain'}));
        form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));}""")
    assert p.evaluate("input.value.includes('Review a separate task') && selectedFiles.length===1")
    assert "End the private calculator call" in l("#turn-status").inner_text()
    assert not forbidden
    p.evaluate("input.value='';clearAttachments();input.dispatchEvent(new Event('input',{bubbles:true}));")
    speak("சென்னையில் இப்போ என்ன நேரம்?" if mobile else "Time in Abu Dhabi")
    offset="UTC+05:30" if mobile else "UTC+04:00"
    ready(p,f"activeCall?.lines.length===2 && activeCall.lines[1].content.includes('{offset}')")
    listening()
    speak("தீர்க்கவும்: 3x+2=14" if mobile else "Solve 2x+5=13")
    ready(p,"activeCall?.lines.length===4 && activeCall.lines[3].content.includes('x = 4')")
    listening()
    assert p.evaluate("activeCall.id")==sid
    # Unsupported final speech refuses without a model or a synthetic pair.
    speak("வானிலை பற்றி சொல்லுங்கள்" if mobile else "Explain the weather")
    ready(p,"activeCall?.phase==='Listening' && callDetail.textContent.includes('Calculator-only')")
    assert len(rows())==4
    # Real final-pair gate: commit may complete, but a concurrent same-owner
    # lock before final scope verification must never reveal that answer.
    hold_scope[0]=True;speak("Solve 3x=15")
    ready(p,"activeCall?.work && activeCall.lines.length===4")
    deadline=__import__("time").monotonic()+8
    while not held and __import__("time").monotonic()<deadline:p.wait_for_timeout(30)
    assert len(held)==1 and len(rows())==6
    with chat.state.lock,closing(storage.connect(chat.database)) as db,db:
        db.execute("UPDATE conversations SET locked=1 WHERE id='dot'")
    held.pop().continue_()
    ready(p,"!activeCall && fx.micStarts===fx.micStops")
    assert "x = 5" not in l("#call-caption").inner_text()
    # No unnoticed draft/provider action; unlock synthetic fixture and inspect
    # only the owner-authorized persisted actual pairs.
    with chat.state.lock,closing(storage.connect(chat.database)) as db,db:
        db.execute("UPDATE conversations SET locked=0 WHERE id='dot'")
    assert all(row[4]==1 and row[2]==sid for row in rows())
    assert chat.history("dot")==[]
    assert chat.state.next_call_recap() is None
    assert len([d for op,d in requests if op=="turn"])==4
    # A new explicit call after the prior authoritative End is allowed;
    # cancellation while STT finalization is pending must never send text.
    start();listening()
    p.evaluate("fx.holdFinal=true;delete fx.releaseFinal;fx.turn()")
    ready(p,"!!fx.releaseFinal && activeCall?.work")
    act(l("#call-end"))
    ready(p,"!activeCall && fx.micStarts===fx.micStops")
    p.evaluate("fx.holdFinal=false;fx.releaseFinal()")
    ready(p,"!activeCall")
    assert len([d for op,d in requests if op=="turn"])==4
    assert len(rows())==6
    # Same-origin controlled fixture corruption is not an asserted attack;
    # the real backend persisted the correct result, final exact readback
    # must prevent any altered answer/source/capability/turn being displayed.
    for mode in (("capability","turn") if mobile else ("answer","source")):
        deadline=__import__("time").monotonic()+8
        while owner in server.local_tod_tools.active and __import__("time").monotonic()<deadline:p.wait_for_timeout(30)
        assert owner not in server.local_tod_tools.active
        start();listening();n=p.evaluate("fx.rendered.length");count=len(rows())
        tamper[0]=mode
        speak("Time in Abu Dhabi" if mode=="source" else "Solve 2x=12")
        ready(p,"!activeCall && fx.micStarts===fx.micStops")
        assert tamper[0] is None and p.evaluate("fx.rendered.length")==n
        assert len(rows())==count+2 and "999" not in rows()[-1][1]
    if mobile:
        deadline=__import__("time").monotonic()+8
        while owner in server.local_tod_tools.active and __import__("time").monotonic()<deadline:p.wait_for_timeout(30)
        assert owner not in server.local_tod_tools.active
        # Actual cookie replacement while final scope is held. No old answer
        # paints the new principal and no new calculator task/provider runs.
        start();listening();hold_scope[0]=True;speak("தீர்க்கவும்: 2x=18")
        deadline=__import__("time").monotonic()+8
        while not held and __import__("time").monotonic()<deadline:p.wait_for_timeout(30)
        assert len(held)==1 and len(rows())==12
        replacement=c.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Replacement fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(24)})
        assert replacement.ok
        held.pop().continue_()
        ready(p,"workspaceSessionBlocked && !activeCall && fx.micStarts===fx.micStops")
        assert "x = 9" not in l("#call-caption").inner_text()
        for other,workspace in server.accounts.workspaces_snapshot():
            if other!=owner:assert not workspace.history("dot")
    assert not outside and not forbidden and not errors,(outside,forbidden,errors)
    print(f"PASS private TOD {browser.browser_type.name} {width}: keyless consent, missing pack no mic, two exact same-call answers, unsupported refusal, final scope lock/account, controlled exact response tampering and held STT cancellation; synthetic {language} STT only",flush=True)
    c.close()

def main():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        engine=os.getenv("LOCAL_TOD_ENGINE","chromium")
        args={"headless":True};exe=os.getenv("OXYGEN_TEST_"+engine.upper())
        if exe:args["executable_path"]=exe
        if engine=="chromium":args["args"]=["--disable-background-networking"]
        browser=getattr(pw,engine).launch(**args)
        try:
            for width in map(int,os.getenv("LOCAL_TOD_WIDTHS","1363,390").split(",")):
                root=Path(tmp)/str(width);root.mkdir();adapter=Adapter(False)
                server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                server.accounts=Accounts(root,lambda db:Chat(db,adapter));server.local_personal_keys=False
                server.local_tod_tools=local_tod_tools.Pilot()
                origin=f"http://127.0.0.1:{server.server_port}"
                Thread(target=server.serve_forever,daemon=True).start()
                try:run(browser,server,origin,width)
                finally:server.shutdown();server.server_close()
                assert not adapter.calls
        finally:browser.close()
if __name__=="__main__":main()
