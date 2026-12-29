"""Real browser; synthetic PCM, guarded endpoint fixtures and no actual devices/providers."""
from functools import partial
import io
import os
import struct
import wave
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_assistant_controls import MEDIA, Quiet, ready, reveal_sky_tools, open_sky_tools

PREFIX="/api/shared-free-voice/"
TEXT="/api/shared-free-text"

def wav():
    fp=io.BytesIO()
    with wave.open(fp,"wb") as f:
        f.setparams((1,2,16000,0,"NONE",""))
        f.writeframes(b"\x00\x20"*4800)
    return fp.getvalue()

FIXTURE="""
openMicrophone=async(session,current,samples,ended)=>{
    if(!current())throw Error("inactive fixture");
    fx.micStarts++;fx.samples=samples;fx.ended=ended;
    session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
};
const realWorkspaceFetch=workspaceFetch;
workspaceFetch=(path,opts={})=>{
    if(path==="/api/shared-free-voice/transcribe" && fx.lateMode){
        fx.lateMode=false;fx.lateId=opts.headers["X-Shared-Voice-Request"];fx.lateSignal=opts.signal;
        return new Promise(resolve=>{fx.lateResult=()=>resolve(new Response(JSON.stringify({outcome:"transcript",text:"stale draft"}),{headers:{"Content-Type":"application/json"}}));});
    }
    return realWorkspaceFetch(path,opts);
};
"""

def exercise(browser,origin,width,height):
    context=browser.new_context(viewport={"width":width,"height":height},service_workers="block")
    seen=[];blocked=[];errors=[];permit=[True];available=[True];reply=["வணக்கம்"]
    prompt_response=["Open YouTube."]
    def route(r):
        path=r.request.url
        if path.startswith(origin+PREFIX) or path==origin+TEXT or path==origin+TEXT+"/cancel":
            endpoint=path.removeprefix(origin); req=r.request; headers=req.headers
            seen.append((endpoint,headers,req.post_data_buffer))
            assert req.method=="POST" and headers.get("x-oxygen-workspace-context") and "x-oxygen-provider" not in headers, headers
            if endpoint==PREFIX+"status":
                assert not req.post_data_buffer
                return r.fulfill(status=200 if available[0] else 403,json={"available":True,"transcription":True,"reviewedText":True,"ttsLanguages":["en","ar"]})
            if endpoint==PREFIX+"transcribe":
                body=req.post_data_buffer
                assert headers["content-type"]=="audio/wav" and headers["x-shared-voice-consent"]=="1"
                assert len(headers["x-shared-voice-request"])==32 and headers["x-speech-language"]=="ta"
                with wave.open(io.BytesIO(body),"rb") as f:
                    assert f.getnchannels()==1 and f.getsampwidth()==2 and f.getframerate()==16000
                    assert 4800 <= f.getnframes() <= 960000
                assert len(body)==44+2*struct.unpack_from("<I",body,40)[0]//2
                return r.fulfill(json={"outcome":"transcript","text":prompt_response[0]})
            if endpoint==PREFIX+"tts":
                assert headers["x-shared-voice-consent"]=="1" and req.post_data_json=={"text":"Hello there!","language":"en"}
                return r.fulfill(content_type="audio/wav",body=wav())
            if endpoint==PREFIX+"cancel":
                assert headers.get("x-shared-voice-request") and not req.post_data_buffer
                return r.fulfill(json={"stopped":False})
            if endpoint==TEXT:
                assert req.post_data_json["consent"] is True and set(req.post_data_json)=={"requestId","message","consent"}
                assert len(req.post_data_json["requestId"])==32
                return r.fulfill(json={"reply":reply[0],"model":"fixture"})
            raise AssertionError(endpoint)
        if path.startswith(origin+"/") or path.startswith("blob:"): return r.continue_()
        blocked.append(path);return r.abort()
    context.route("**/*",route)
    context.add_init_script(MEDIA)
    assert context.request.post(origin+"/auth/register",headers={"Origin":origin},data={
        "name":"Reviewed speech fixture","email":token_urlsafe(8)+"@example.test","password":token_urlsafe(20)}).ok
    page=context.new_page()
    page.on("pageerror",lambda error:errors.append(str(error)))
    page.on("dialog",lambda d:d.accept() if permit[0] else d.dismiss())
    page.goto(origin,wait_until="domcontentloaded")
    ready(page,"window.account && workspaceSessionContext && !input.disabled && typeof window.openSharedVoice==='function' && micConfig?.ready")
    page.evaluate("()=>{"+FIXTURE+"}")
    page.locator("#dot-mode-btn").click()
    ready(page,"activeThreadId==='dot' && !chatSurface.hidden")
    menu=page.locator("#assistant-menu")
    # More no longer advertises the separate pilot; exercise its retained
    # internal reviewer directly to keep regression coverage for Sky helpers.
    def open_tod():
        page.evaluate("window.openSharedVoice({scope:'tod',seconds:60})")
        expect(page.locator("#shared-voice-dialog")).to_be_visible()
    expect(page.locator("#shared-voice-options")).to_have_count(0)
    expect(page.locator("#shared-voice-entry")).to_have_count(0)
    page.evaluate("micConfig={...micConfig,sharedSpeechPilotConfigured:true};window.syncSharedVoiceEntry()")
    menu.locator("summary").click()
    expect(page.locator("#shared-tod-call-entry")).to_have_count(0)
    expect(page.locator("#shared-voice-entry")).to_have_count(0)
    menu.locator("summary").click()
    page.evaluate("pendingCallSetup={};window.openSharedVoice({scope:'tod',seconds:60})")
    expect(page.locator("#shared-voice-dialog")).to_have_count(0)
    page.evaluate("pendingCallSetup=null")
    open_tod(); dialog=page.locator("#shared-voice-dialog")
    btn=lambda name:dialog.get_by_role("button",name=name,exact=True)
    dialog.get_by_label("Speech language").select_option("ta")
    permit[0]=False;btn("Record one turn").click()
    assert not seen and page.evaluate("fx.micStarts")==0
    permit[0]=True;available[0]=False;btn("Record one turn").click()
    expect(dialog.get_by_role("status")).to_contain_text("Could not start")
    assert page.evaluate("fx.micStarts")==0
    available[0]=True
    def record_frame(frames=8000):
        btn("Record one turn").click()
        expect(btn("Stop & transcribe")).to_be_visible()
        previous=page.evaluate("fx.micStops")
        page.evaluate("(n)=>fx.samples(new Float32Array(n).fill(.2))",frames)
        btn("Stop & transcribe").click()
        expect(dialog.get_by_label("Review transcript")).to_be_visible()
        assert page.evaluate("fx.micStops")>previous
    record_frame()
    edit=dialog.get_by_label("Review transcript")
    expect(edit).to_have_value("Open YouTube.")
    assert not any(item[0]==TEXT for item in seen)
    edit.fill("Edited review only")
    permit[0]=False;btn("Send reviewed text").click()
    assert not any(item[0]==TEXT for item in seen)
    permit[0]=True;btn("Send reviewed text").click()
    expect(dialog).to_contain_text("வணக்கம்")
    expect(btn("Create shared English / Arabic audio")).to_be_disabled()
    assert not any(item[0]==PREFIX+"tts" for item in seen)
    btn("Cancel turn").click()
    expect(dialog).to_have_count(0)
    open_tod();dialog.get_by_label("Speech language").select_option("ta")
    reply[0]="Hello there!";record_frame(960000)
    btn("Send reviewed text").click()
    expect(dialog).to_contain_text("Hello there!")
    permit[0]=False;btn("Create shared English / Arabic audio").click()
    assert not any(item[0]==PREFIX+"tts" for item in seen)
    permit[0]=True;btn("Create shared English / Arabic audio").click()
    expect(dialog.locator("audio")).to_be_visible()
    assert dialog.locator("audio").evaluate("el=>el.paused && !el.autoplay")
    btn("Cancel turn").click()
    # In-flight cancellation must locally suppress even a published stale result.
    open_tod();dialog.get_by_label("Speech language").select_option("ta")
    btn("Record one turn").click();expect(btn("Stop & transcribe")).to_be_visible()
    page.evaluate("fx.lateMode=true;fx.samples(new Float32Array(8000).fill(.2))")
    btn("Stop & transcribe").click();ready(page,"fx.lateResult")
    btn("Cancel turn").click();ready(page,"fx.lateSignal.aborted")
    page.evaluate("fx.lateResult()")
    expect(dialog).to_have_count(0)
    ready(page,"!window.sharedVoiceBusy()")
    # An account-change signal retires the local turn, without sending a cancel
    # against a potentially new account. Even a late success is ignored.
    open_tod();dialog.get_by_label("Speech language").select_option("ta")
    btn("Record one turn").click();expect(btn("Stop & transcribe")).to_be_visible()
    cancel_count=len([item for item in seen if item[0]==PREFIX+"cancel"])
    page.evaluate("fx.lateResult=null;fx.lateMode=true;fx.samples(new Float32Array(8000).fill(.2))")
    btn("Stop & transcribe").click();ready(page,"fx.lateResult")
    page.evaluate("window.dispatchEvent(new StorageEvent('storage',{key:'chattpg-workspace-changed',newValue:'fixture'}))")
    expect(dialog).to_have_count(0);ready(page,"fx.lateSignal.aborted")
    page.evaluate("fx.lateResult()")
    assert len([item for item in seen if item[0]==PREFIX+"cancel"])==cancel_count
    # Sky Dive explicitly transcribes one phrase and copies it only as a draft.
    page.evaluate("window.openSkydive()")
    sky=page.locator("#skydive");expect(sky).to_be_visible()
    open_sky_tools(page)
    sky.get_by_role("button",name="Shared speech — review draft").click()
    expect(dialog).to_be_visible();dialog.get_by_label("Speech language").select_option("ta")
    before=len([item for item in seen if item[0]==TEXT])
    record_frame(320000)
    edit.fill("Open YouTube")
    btn("Copy reviewed draft").click()
    expect(dialog).to_have_count(0)
    expect(sky.get_by_role("textbox")).to_have_value("Open YouTube")
    assert len([item for item in seen if item[0]==TEXT])==before
    # Sky Dive's Stop/minimize path aborts an in-flight shared result too.
    sky.get_by_role("button",name="Shared speech — review draft").click()
    dialog.get_by_label("Speech language").select_option("ta")
    btn("Record one turn").click();expect(btn("Stop & transcribe")).to_be_visible()
    page.evaluate("fx.lateResult=null;fx.lateMode=true;fx.samples(new Float32Array(8000).fill(.2))")
    btn("Stop & transcribe").click();ready(page,"fx.lateResult")
    sky.get_by_role("button",name="Minimize Skydive").evaluate("button=>button.click()")
    expect(dialog).to_have_count(0);ready(page,"fx.lateSignal.aborted")
    page.evaluate("fx.lateResult()")
    expect(sky).to_have_class("mini")
    page.evaluate("window.closeSkydive()")
    expect(sky).to_be_hidden()
    assert not blocked and not errors,(blocked,errors)
    assert any(item[0]==PREFIX+"cancel" for item in seen)
    context.close()
    print(f"PASS {width}x{height}: off, explicit consent, eligibility, exact WAV, review, Tamil text-only, manual English clip, stale cancel/account change, Sky draft-only and stop; synthetic provider/audio.",flush=True)

def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            exercise(browser,origin,1363,936)
            browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":run()
