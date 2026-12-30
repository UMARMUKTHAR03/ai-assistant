"""Per-call opt-in, actual local web UI and HTTP, fake mic/playback. No hardware or external services."""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Event, Thread
from tests.browser_sidebar_navigation import sidebar_target
from playwright.sync_api import expect, sync_playwright
from app import Chat, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs, TEST_TRANSCRIPT
from tests.browser_assistant_controls import call_options, MEDIA, Quiet, ready

class DelayedReply(MockAdapter):
    def __init__(self):
        self.entered, self.release = Event(), Event()

    def reply(self, messages, **kwargs):
        if kwargs.get("voice_call"):
            self.entered.set()
            if not self.release.wait(18): raise RuntimeError("local test gate timed out")
        return super().reply(messages, **kwargs)

CAPTURE = """() => {
    fx.plays=0;
    openMicrophone=async (device,current,samples)=>{
        if(!current()) return;
        fx.micStarts++;
        fx.samples=samples;
        device.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};
    };
    fx.turn=()=>{
        fx.samples(new Float32Array(16000).fill(.10));
        fx.samples(new Float32Array(16000));
    };
    // Exercise the production player pipeline without generating or playing audio.
    // Only its transport and audio device are substituted.
    fetchServerTtsBlob=async()=>new Blob(["fixture"],{type:"audio/wav"});
    HTMLMediaElement.prototype.play=function(){
        if(this===activeCall?.player) {
            fx.plays++; this.onplaying?.();
            if(fx.holdPlayback) fx.releasePlayback=()=>this.onended?.();
            else queueMicrotask(()=>this.onended?.());
        }
        return Promise.resolve();
    };
}"""

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        model=DelayedReply()
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,model))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking","--use-fake-device-for-media-stream"])
            for width,height in [(1363,936),(390,844),(320,568)]:
                mobile=width<=672
                ctx=browser.new_context(viewport=dict(width=width,height=height),is_mobile=mobile,has_touch=mobile,service_workers="block")
                payloads,errors,external=[],[],[]
                def route(r):
                    if not r.request.url.startswith(origin+"/"):
                        external.append(r.request.url);return r.abort()
                    if r.request.url==origin+"/api/chat" and r.request.method=="POST":payloads.append(r.request.post_data_json)
                    return r.continue_()
                ctx.route("**/*",route);ctx.add_init_script(MEDIA)
                reg=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={"name":"Call fixture","email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(17)})
                assert reg.ok
                p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
                dialogs=[]
                def dialog(d):
                    dialogs.append(d.message)
                    d.dismiss()
                p.on("dialog",dialog)
                p.goto(origin,wait_until="domcontentloaded")
                ready(p,"window.account && !input.disabled && micConfig?.ready && profile?.name")
                p.evaluate(CAPTURE); l=p.locator
                act=(lambda el:el.tap()) if mobile else (lambda el:el.click())
                def sidebar():
                    if mobile:act(l("#sidebar-toggle"))
                def tod():
                    sidebar();act(l("#dot-mode-btn"))
                    ready(p,"activeThreadId==='dot' && !input.disabled && !document.querySelector('.chat').hidden")
                # Ordinary local Voice never has TOD's background permission.
                # Minimize is presentation only; leaving the tab ends this call.
                act(l("#voice-shortcut"));ready(p,"activeCall?.mode==='voice' && activeCall.phase==='Listening'")
                assert p.evaluate("!activeCall.sharedTOD && !activeCall.personalVoice && !activeCall.background")
                stamp=p.evaluate("({id:activeCall.id,starts:fx.micStarts})")
                act(l("#call-minimize"));expect(l("#call-bar")).to_be_visible()
                assert p.evaluate("({id:activeCall.id,starts:fx.micStarts})")==stamp
                p.evaluate("Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'))")
                ready(p,"!activeCall && fx.micStarts===fx.micStops")
                p.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'))")
                assert not p.evaluate("!!activeCall") and not payloads
                tod();expect(l("#tod-call-scope")).to_have_count(0);act(l("#call-open"))
                ready(p,"activeCall?.connected && activeCall.background && activeCall.phase==='Listening'")
                assert not dialogs and p.evaluate("fx.backgroundPrompts===1")
                # Starting the visibly disclosed ongoing call accepts its current scope.
                # The connected caller can narrow it again in More > Call options.
                call_options(p,act)
                background=l("#call-background")
                expect(background).to_be_visible()
                expect(background).to_have_attribute("aria-pressed","true")
                expect(background).to_contain_text("Listen and reply outside TOD")
                # Scripted events may not change user-consented audio scope,
                # even when the actual connected control is visible.
                p.evaluate("document.querySelector('#call-background').click()")
                expect(background).to_have_attribute("aria-pressed","true")
                act(background);ready(p,"!activeCall.background")
                expect(background).to_have_attribute("aria-pressed","false")
                p.evaluate("document.querySelector('#call-background').dispatchEvent(new MouseEvent('click',{bubbles:true}))")
                expect(background).to_have_attribute("aria-pressed","false")
                act(background);ready(p,"activeCall.background")
                expect(background).to_have_attribute("aria-pressed","true")
                act(l("#assistant-menu summary"))
                assert not dialogs
                session=p.evaluate("activeCall.id")
                def hidden_panels():
                    for selector in ("#call-panel","#call-bar","#transcript-pane","#call-docked-profile",".dot-call-secondary","#side-rail"):
                        expect(l(selector)).to_be_hidden()
                    assert p.evaluate("!document.body.classList.contains('call-active') && !handleCallText && !activeCall.suspended")
                    assert p.evaluate("activeCall.id")==session
                    expect(l("#dot-mode-btn #sidebar-call-dot")).not_to_have_attribute("hidden","")
                    expect(l("#tod-away-controls")).to_be_visible()
                    assert l(".sidebar-call-dot").count()==1
                    assert "TOD call active" in p.title()
                for opener,target,back in [
                    ("#sidebar-plugins-btn","#plugins-view","#plugins-view-back"),
                    ("#sidebar-space-btn","#space-view",'#space-view button[aria-label="Back to chat"]'),
                    ("#account-settings","#full-settings-view","#full-settings-back"),
                ]:
                    starts=p.evaluate("fx.micStarts")
                    sidebar();act(sidebar_target(p,opener));expect(l(target)).to_be_visible();hidden_panels()
                    ready(p,"activeCall.device && activeCall.phase==='Listening'")
                    if l(back).is_visible():act(l(back))
                    else:act(l("#dot-mode-btn"))
                    ready(p,"!!handleCallText && activeCall.phase==='Listening' && callViewVisible(activeCall)")
                    expect(l("#call-panel")).to_be_visible()
                    assert starts==p.evaluate("fx.micStarts"),"navigation silently restarted the microphone"
                # Start speaking in a different chat; the actual local HTTP
                # transcription and reply must still be addressed to TOD.
                sidebar();act(l("#new-chat-btn"));ready(p,"activeThreadId==='__draft__' && !input.disabled");hidden_panels()
                expect(l("#mic")).to_be_disabled()  # one stream at a time; no cross-mic recording.
                model.release.clear();model.entered.clear();p.evaluate("fx.turn()")
                ready(p,"activeCall?.phase==='Thinking'")
                ready(p,"!!pendingReply")
                assert all(x.get_attribute("hidden") is not None for x in l(".assistant-thinking").all())
                # Browser-visibility event fixture; OS background suspension and
                # physical microphone availability are outside this test.
                p.evaluate("""()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});
                    document.dispatchEvent(new Event('visibilitychange'));}""")
                hidden_panels();model.release.set()
                ready(p,"fx.plays>0 && activeCall?.phase==='Listening' && !activeCall.work")
                assert p.evaluate("activeCall.lines.map(x=>x.content)")==[TEST_TRANSCRIPT,"Mock reply: "+TEST_TRANSCRIPT]
                assert not p.evaluate("visibleMessages.some(x=>x.content.includes('simulated transcription'))")
                assert payloads[-1]["threadId"]=="dot" and payloads[-1]["voice"]["session"]==session and "frame" not in payloads[-1]
                p.evaluate("""()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));}""")
                l("#message").fill("Ordinary separate draft");act(l("#send"))
                ready(p,"visibleMessages.some(x=>x.content==='Mock reply: Ordinary separate draft')")
                assert payloads[-1]["threadId"]=="__draft__" and "voice" not in payloads[-1]
                hidden_panels();tod()
                call_options(p,act);act(l("#live-transcript"))
                expect(l("#transcript-pane")).to_contain_text(TEST_TRANSCRIPT)
                act(l("#transcript-close"))
                if mobile:act(l("#call-restore"))
                # Mute/reopen works from the owning control; an already active
                # playback must be cancelled immediately through the keyboard
                # escape hatch from an unrelated page, even after a delayed callback.
                act(l("#call-mute"));ready(p,"activeCall.muted && !activeCall.device")
                assert "TOD call muted" in p.title()
                act(l("#call-mute"));ready(p,"!activeCall.muted && activeCall.phase==='Listening'")
                sidebar();act(l("#new-chat-btn"));ready(p,"activeThreadId==='__draft__'");hidden_panels()
                act(l("#tod-away-controls button",has_text="Mute"));ready(p,"activeCall.muted && !activeCall.device")
                p.keyboard.press("Alt+Shift+m");assert p.evaluate("activeCall.muted")
                tod();act(l("#call-mute"));ready(p,"!activeCall.muted && activeCall.phase==='Listening'")
                p.evaluate("fx.holdPlayback=true; fx.turn()");ready(p,"typeof fx.releasePlayback==='function'")
                sidebar();act(l("#new-chat-btn"));ready(p,"activeThreadId==='__draft__'");hidden_panels()
                plays=p.evaluate("fx.plays");act(l("#tod-away-controls button",has_text="End"));ready(p,"activeCall===null && fx.micStarts===fx.micStops")
                p.evaluate("fx.releasePlayback()")
                assert p.evaluate("fx.plays")==plays
                expect(l("#dot-mode-btn #sidebar-call-dot")).to_have_attribute("hidden","")
                assert "TOD call active" not in p.title()
                detail=ctx.request.get(origin+"/api/calls/"+session).json()
                assert any(m["content"]==TEST_TRANSCRIPT for m in detail["messages"]),detail
                # A connected call's next microphone acquisition can fail
                # after a completed voice turn while the caller works elsewhere.
                # The green handset and title must not claim working audio.
                tod();act(l("#call-open"));ready(p,"activeCall?.connected")
                failed_session=p.evaluate("activeCall.id")
                failed_start=p.evaluate("activeCall.startedAt")
                green=l("#sidebar-call-dot svg").evaluate("(e)=>getComputedStyle(e).color")
                sidebar();act(l("#new-chat-btn"));ready(p,"activeThreadId==='__draft__' && !input.disabled")
                p.evaluate("""()=>{fx.holdPlayback=false;fx.restoreOpen=openMicrophone;fx.reopenAttempts=0;
                    openMicrophone=async()=>{fx.reopenAttempts++;throw new DOMException("fixture private hardware error","NotReadableError")};fx.turn()}""")
                ready(p,"activeCall?.phase==='Microphone unavailable' && !activeCall.device")
                expect(l("#tod-away-controls")).to_contain_text("microphone unavailable")
                expect(l("#dot-mode-btn")).to_have_attribute("data-call-state","unavailable")
                expect(l("#dot-mode-btn")).to_have_attribute("aria-label","TOD, call microphone unavailable")
                assert "TOD call microphone unavailable" in p.title()
                assert "fixture private hardware error" not in l("#tod-away-controls").inner_text()
                assert l("#sidebar-call-dot svg").evaluate("(e)=>getComputedStyle(e).color") != green
                expect(l(".phone-tod-tab")).to_have_count(0)
                expect(l("#dot-mode-btn")).to_have_attribute("data-call-state","unavailable")
                bounds=l("#tod-away-controls").bounding_box()
                assert bounds and bounds["x"]>=0 and bounds["x"]+bounds["width"]<=width+1,bounds
                expect(l("#tod-away-controls button",has_text="End")).to_be_enabled()
                count=p.evaluate("fx.reopenAttempts")
                act(l("#tod-away-controls button",has_text="Open TOD"))
                ready(p,"activeThreadId==='dot' && !chatSurface.hidden && activeCall?.phase==='Microphone unavailable'")
                assert p.evaluate("fx.reopenAttempts")==count
                expect(l("#tod-away-controls")).to_be_hidden()
                expect(l("#call-detail")).to_contain_text("Check your input device")
                assert p.evaluate("activeCall.id")==failed_session and p.evaluate("activeCall.startedAt")==failed_start
                p.evaluate("void(openMicrophone=fx.restoreOpen)")
                act(l("#call-retry"))
                ready(p,"activeCall.phase==='Listening' && !!activeCall.device")
                expect(l("#dot-mode-btn")).to_have_attribute("data-call-state","active")
                assert l("#sidebar-call-dot svg").evaluate("(e)=>getComputedStyle(e).color")==green
                assert p.evaluate("activeCall.id")==failed_session
                act(l("#call-end"));ready(p,"!activeCall")
                expect(l("#sidebar-call-dot")).to_have_attribute("hidden","")
                expect(l("#tod-away-controls")).to_be_hidden()
                print(f"PASS {width}x{height}: background mic unavailable truthful amber badge/title/status, private error hidden, return without implicit retry, explicit retry restores same audio session and green badge",flush=True)
                if not mobile:
                    # Background cannot be enabled before the first microphone
                    # permission grant completes in the initiating visible view.
                    tod()
                    p.evaluate("""()=>{fx.normalOpen=openMicrophone;fx.lateStopped=0;
                        openMicrophone=async(device,current)=>new Promise(resolve=>{
                            fx.grant=()=>{if(current())throw Error('stale microphone grant accepted');
                                fx.lateStopped++;resolve();};
                        });}""")
                    act(l("#call-open"));ready(p,"!!fx.grant && !activeCall.connected && !activeCall.background")
                    expect(l("#call-detail")).to_have_text("")
                    call_options(p,act);expect(l("#call-background")).to_be_disabled()
                    act(l("#assistant-menu summary"))
                    p.evaluate("""()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));}""")
                    ready(p,"activeCall===null");p.evaluate("fx.grant()");ready(p,"fx.lateStopped===1")
                    p.evaluate("""()=>{delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));openMicrophone=fx.normalOpen;}""")
                    act(l("#call-open"));ready(p,"activeCall?.connected")
                    p.evaluate("window.dispatchEvent(new PageTransitionEvent('pagehide'))")
                    ready(p,"!activeCall && fx.micStarts===fx.micStops")
                    # Retiring an owner must discard, never restore a previous
                    # owner's unsent private draft or write a recap for it.
                    act(l("#call-open"));ready(p,"activeCall?.connected")
                    p.evaluate("""()=>{activeCall.queuedText={id:'owner-test',text:'Previous private draft'};
                        activeCall.context='retired-fixture';syncCallContext();}""")
                    ready(p,"!activeCall && fx.micStarts===fx.micStops && !displacedCallDrafts.size")
                    assert p.locator("#message").input_value()==""
                # A second tab logging out invalidates this document and stops
                # its active mic; no private transcript may enter another account.
                tod();expect(l("#tod-call-scope")).to_have_count(0);act(l("#call-open"));ready(p,"activeCall?.connected")
                alt=ctx.new_page();alt.goto(origin,wait_until="domcontentloaded");ready(alt,"!!window.account && !input.disabled")
                p.evaluate("""()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));}""")
                assert alt.evaluate("""async()=>{const r=await workspaceFetch('/auth/logout',{method:'POST'});return r.ok}""")
                ready(p,"workspaceSessionBlocked && !activeCall && fx.micStarts===fx.micStops")
                assert not external and not errors,(external,errors)
                print(f"PASS {width}x{height}: per-call consent, same microphone across Plugins/Space/Settings/New Chat, synthetic tab visibility, real local voice request and private persistence, delayed mocked output, accessible mute/end, no reply spill, cross-tab logout",flush=True)
                ctx.close()
            # Hardware-free native MediaStreamTrack. Only the device source is
            # replaced with browser-generated silence: production openMicrophone,
            # AudioContext, AudioWorklet and track release all remain genuine.
            native=browser.new_context(service_workers="block")
            native.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
            assert native.request.post(origin+"/auth/register",headers={"Origin":origin},data={
                "name":"Native mic fixture","email":secrets.token_hex(8)+"@example.test",
                "password":secrets.token_urlsafe(17)}).ok
            a=native.new_page();a.goto(origin,wait_until="domcontentloaded")
            ready(a,"window.account && !input.disabled && micConfig?.ready")
            a.locator("#dot-mode-btn").click();ready(a,"activeThreadId==='dot' && !input.disabled")
            expect(a.locator("#tod-call-scope")).to_have_count(0)
            a.on("dialog",lambda d:d.accept() if d.message.startswith("Continue TOD audio across chats and tabs?") else d.dismiss())
            a.evaluate("""() => {
                const generated=new AudioContext({sampleRate:16000});
                const signal=generated.createConstantSource(), output=generated.createMediaStreamDestination();
                signal.offset.value=0;signal.connect(output);signal.start();
                const track=output.stream.getAudioTracks()[0];
                Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,value:async()=>{
                    await generated.resume();return new MediaStream([track]);
                }});
                window.releaseProbe=async()=>{signal.stop();await generated.close()};
            }""")
            a.locator("#call-open").click()
            ready(a,"activeCall?.connected && activeCall.device?.stream?.getAudioTracks()[0]?.readyState==='live'")
            stamp=a.evaluate("window.probeTrack=activeCall.device.stream.getAudioTracks()[0];({s:activeCall.id,t:activeCall.startedAt,track:probeTrack.id})")
            a.locator("#new-chat-btn").click();ready(a,"activeThreadId==='__draft__' && !input.disabled")
            other=native.new_page();other.goto("about:blank");other.bring_to_front()
            assert a.evaluate("({s:activeCall.id,t:activeCall.startedAt,track:activeCall.device.stream.getAudioTracks()[0].id})")==stamp
            assert a.evaluate("probeTrack.readyState==='live' && !handleCallText")
            a.bring_to_front();a.locator("#tod-away-controls button",has_text="End").click()
            ready(a,"!activeCall && probeTrack.readyState==='ended'")
            expect(a.locator("#sidebar-call-dot")).to_be_hidden()
            a.evaluate("releaseProbe()")
            # Keep production getUserMedia resolution, Worklet setup and release
            # code intact. Deliver a synthetic native *late* permission grant.
            a.evaluate("""()=>{const ac=new AudioContext({sampleRate:16000});
                const stream=ac.createMediaStreamDestination().stream;
                window.lateTrack=stream.getAudioTracks()[0];window.closeLate=()=>ac.close();
                Object.defineProperty(navigator.mediaDevices,'getUserMedia',{configurable:true,
                    value:()=>new Promise(resolve=>{window.grantLate=()=>resolve(stream);})});}""")
            a.locator("#voice-shortcut").click();ready(a,"!!window.grantLate && activeCall?.mode==='voice'")
            a.evaluate("Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'))")
            ready(a,"!activeCall");a.evaluate("grantLate()");ready(a,"lateTrack.readyState==='ended'")
            a.evaluate("delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));closeLate()")
            assert not a.evaluate("!!activeCall")
            native.close()
            print("PASS browser-generated native audio input: AudioWorklet/track established, same unbroken track and call identity after New Chat and second tab; End releases track. No device/provider test.",flush=True)
            browser.close()
        finally:
            model.release.set();server.shutdown();server.server_close()

if __name__=="__main__":run()
