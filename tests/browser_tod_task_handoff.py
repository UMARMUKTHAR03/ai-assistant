"""Real saved private TOD voice→explicit reviewed ordinary task; synthetic media and model only."""
import hashlib
import io
import os
import re
import secrets
import wave
from urllib.parse import urlsplit
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic,sleep
from playwright.sync_api import sync_playwright,expect

from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend import storage
from contextlib import closing
from tests.test_tod_task_handoff import uid,voice_pair,end
from backend.delegated_tasks import TaskPump
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_assistant_controls import MEDIA,call_options,ready
from tests.browser_current_clock import Adapter
from tests.browser_workspace_entry import Quiet

VOICE="Solve 2x+5=13"
EDIT="Create a separate task: Solve 3x+2=14"
SOURCE_DRAFT="Preserve this unsent TOD draft"
TARGET_DRAFT="Existing ordinary draft, do not overwrite"



# Observe only the existing synthetic 50ms zero PCM startup audio. Capture
# actual generated object URL membership by checking its SHA, not by guessing
# from a URL prefix. Only a verified same-context local WAV media GET can
# continue; all other outside events retain the original abort/zero guard.
SILENT_BLOB_OBSERVER = """
(() => {
    const create = URL.createObjectURL, issued = new Map();
    URL.createObjectURL = function(blob) {
        const url = Reflect.apply(create, this, arguments);
        if (blob instanceof Blob && blob.type === "audio/wav" && blob.size === 1644) {
            const digest = blob.arrayBuffer().then(bytes => crypto.subtle.digest("SHA-256", bytes))
                .then(hash => Array.from(new Uint8Array(hash), n => n.toString(16).padStart(2, "0")).join(""))
                .catch(() => null);
            // Store the exact Blob-backed promise BEFORE returning its URL
            // to the player. A native media route may arrive before the
            // asynchronous binding reports the hash.
            issued.set(url, digest);
            void digest.then(sha => window.todFixtureSilentBlob(url, sha)).catch(() => {});
        }
        return url;
    };
    window.todFixtureSilentBlobSha = async url => {
        if (!issued.has(url)) return null;
        let timer;
        try {
            return await Promise.race([issued.get(url),
                new Promise(resolve => { timer = setTimeout(() => resolve(null), 1500); })]);
        } finally { clearTimeout(timer); }
    };
})();
"""


def silent_wav_sha():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as f:
        f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(bytes(1600))
    return hashlib.sha256(buffer.getvalue()).hexdigest()


def own_blob_uuid(raw, origin):
    return bool(re.fullmatch(re.escape("blob:" + origin + "/") +
        r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", raw))



def verified_local_wav(request, origin, known_sha, engine):
    # Actual WebKit27.2 reports the three exact generated zero-PCM local
    # native-player blob GETs as "other", not "media". No other engine
    # accepts that label; all UUID/origin/frame/digest gates remain required.
    local_media_type = request.resource_type == "media" or (
        engine == "webkit" and request.resource_type == "other")
    if (request.method != "GET" or not local_media_type
            or request.is_navigation_request() or not own_blob_uuid(request.url, origin)):
        return False
    try:
        # Actual digest of this URL's generated Blob is checked before
        # continue_(). Reading a Blob's bytes is not a network request.
        return request.frame.evaluate("url=>window.todFixtureSilentBlobSha?.(url)",request.url) == known_sha
    except Exception:
        return False

def outside_diagnostic(request, origin, phase):
    """Record only bounded fixture metadata, never URL paths or contents."""
    raw = request.url
    try:
        parsed = urlsplit(raw)
        embedded = urlsplit(raw[5:]) if parsed.scheme == "blob" else None
        own = urlsplit(origin)
        same_origin = (parsed.scheme, parsed.netloc) == (own.scheme, own.netloc)
        embedded_same_origin = bool(embedded and
            (embedded.scheme, embedded.netloc) == (own.scheme, own.netloc))
        host = parsed.hostname if parsed.scheme in ("http", "https") else None
        if not host or not re.fullmatch(r"[a-zA-Z0-9.-]{1,128}", host):
            host = None
        scheme = parsed.scheme if re.fullmatch(r"[a-z0-9+.-]{1,24}", parsed.scheme) else "other"
    except ValueError:
        scheme, host, same_origin, embedded_same_origin = "invalid", None, False, False
    return {
        "phase": phase, "scheme": scheme, "host": host,
        "sameOrigin": same_origin, "embeddedSameOrigin": embedded_same_origin,
        "ownBlobUuid": own_blob_uuid(raw, origin),
        "method": request.method, "type": request.resource_type,
        "navigation": request.is_navigation_request(),
    }

def register(ctx,origin,label):
    r=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
        "name":label,"email":secrets.token_hex(8)+"@example.test","password":secrets.token_urlsafe(20)})
    assert r.ok,r.text()


def exercise(browser,server,origin,width):
    touch=width<=390
    ctx=browser.new_context(viewport={"width":width,"height":844 if touch else 936},
        is_mobile=touch,has_touch=touch,service_workers="block",locale="en-US")
    ctx.add_init_script(MEDIA)
    outside=[];outside_raw=[];verified_silent_blobs=set();observed_local_wavs=[]
    forbidden=[];voice_posts=[];end_posts=[];task_actions=[];errors=[]
    phase="initial workspace"
    known_sha=silent_wav_sha()
    def observe_silent_blob(_source,url,sha):
        if type(url) is str and own_blob_uuid(url,origin) and sha==known_sha:
            verified_silent_blobs.add(url)
    ctx.expose_binding("todFixtureSilentBlob",observe_silent_blob)
    ctx.add_init_script(SILENT_BLOB_OBSERVER)
    hold_end=[False];fail_end=[False];held_end=[];hold_read=[False];held_read=[];hold_voice=[False];held_voice=[]
    hold_final_read=[False];held_final_read=[]
    def guard(route):
        r=route.request;u=r.url
        if not u.startswith(origin+"/"):
            if verified_local_wav(r,origin,known_sha,browser.browser_type.name):
                observed_local_wavs.append(u)
                return route.continue_()
            outside_raw.append(u)
            outside.append(outside_diagnostic(r,origin,phase))
            return route.abort()
        if r.method=="POST":
            if u.endswith("/api/chat"):
                payload=r.post_data_json;voice_posts.append(payload)
                assert payload.get("voice") and payload["threadId"]=="dot" and "x-oxygen-provider" not in r.headers
                if hold_voice[0]:hold_voice[0]=False;held_voice.append(route);return
            elif u.endswith("/api/call-end"):
                payload=r.post_data_json;end_posts.append(payload)
                assert payload["threadId"]=="dot" and "sharedTurns" not in payload
                if hold_end[0]:hold_end[0]=False;held_end.append(route);return
                if fail_end[0]:
                    fail_end[0]=False;return route.fulfill(status=503,json={"error":"Synthetic failed call save"})
            elif u.endswith("/api/delegated-tasks"):
                payload=r.post_data_json;task_actions.append(payload["action"])
                assert "x-oxygen-provider" not in r.headers
            elif any(u.endswith(x) for x in ("/api/attachments","/api/tts","/api/transcribe","/api/provider","/api/math-solve","/api/current-clock","/api/shared-free-text")):
                forbidden.append(u);return route.abort()
        if r.method=="GET" and "/api/calls/" in u and hold_final_read[0]:
            # Hold the post-navigation read BEFORE it reaches the server.
            hold_final_read[0]=False;held_final_read.append(route);return
        if r.method=="GET" and "/api/calls/" in u and hold_read[0]:
            hold_read[0]=False;held_read.append((route,route.fetch()));return
        return route.continue_()
    ctx.route("**/*",guard)
    register(ctx,origin,"Synthetic TOD task handoff")
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    p.goto(origin,wait_until="domcontentloaded")
    ready(p,"window.account && !input.disabled && micConfig?.ready && profile?.name")
    p.evaluate("""()=>{openMicrophone=async(session,valid,onSamples)=>{
        if(!valid())return;fx.micStarts++;fx.samples=onSamples;session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};};
        fx.voiceText='';fx.spoken=[];
        transcribeRecording=async()=>({outcome:'transcript',text:fx.voiceText});
        window.prefs.voice='Fixture chat';window.prefs.dotVoice='Fixture dot';window.prefs.turnPause='Short';
        Object.defineProperty(window.speechSynthesis,'getVoices',{configurable:true,value:()=>[
            {voiceURI:'Fixture chat',lang:'en-US',localService:true},{voiceURI:'Fixture dot',lang:'en-US',localService:true}]});
        speakCallSentence=async(text,voice,signal,start)=>{if(signal.aborted)return 'Stopped';fx.spoken.push(text);start();return '';};
        fx.backgroundChoice=false;
    }""")
    tap=lambda x:x.tap() if touch else x.click()
    loc=p.locator;field=loc("#message");pane=loc("#transcript-pane")
    review=p.get_by_role("dialog",name="Review saved call task draft")
    task_review=p.get_by_role("dialog",name="Review separate task",exact=True)
    copy=lambda:review.get_by_role("button",name="Copy to ordinary task draft",exact=True)
    handoff=lambda:pane.get_by_role("button",name="Review for separate algebra task",exact=True)
    def go(thread):
        # Actual router used by visible navigation, retains all ordinary
        # storage/identity/thread-change behavior even on narrow viewports.
        p.evaluate("id=>switchThread(id)",thread)
        p.wait_for_function("id=>activeThreadId===id&&!input.disabled",arg=thread)
    def start():
        tap(loc("#call-open"));ready(p,"activeCall?.connected && activeCall.phase==='Listening' && activeCall.device")
        return p.evaluate("()=>activeCall.id")
    def speech(text,finished=True):
        p.evaluate("""text=>{fx.voiceText=text;fx.samples(new Float32Array(16000).fill(.15));fx.samples(new Float32Array(16000));}""",text)
        if finished:ready(p,"activeCall?.completedVoiceTurns.length===1 && !activeCall.work && activeCall.device")
        else:ready(p,"activeCall?.pendingSpeech?.user===fx.voiceText && !!activeCall.work")
    def live_transcript():
        call_options(p,tap);tap(loc("#live-transcript"));expect(pane).to_be_visible()
    def end_call():
        control=loc("#call-end") if loc("#call-end").is_visible() else loc("#bar-end")
        tap(control);ready(p,"!activeCall");expect(loc("#call-panel")).to_be_hidden()
    def card(sid):
        return loc(f'[data-call-session="{sid}"]')
    def open_saved(sid):
        tap(card(sid));expect(pane).to_be_visible();expect(handoff()).to_have_count(1)
    def wait_list(rows):
        for _ in range(100):
            if rows:return
            p.wait_for_timeout(20)
        assert rows,"Fixture did not receive held request"

    phase="first saved voice call"
    go("__draft__");field.fill(TARGET_DRAFT)
    go("dot");field.fill(SOURCE_DRAFT)
    sid=start();speech(VOICE)
    assert len(voice_posts)==1 and voice_posts[0]["message"]==VOICE
    live_transcript();expect(pane).to_contain_text(VOICE);expect(handoff()).to_have_count(0)
    hold_end[0]=True;end_call();wait_list(held_end)
    expect(handoff()).to_have_count(0);expect(card(sid)).to_have_count(0)
    assert end_posts[-1]["handoffVoiceTurns"]==[voice_posts[0]["voice"]["turn"]]
    held_end.pop().continue_()
    expect(card(sid)).to_be_visible();expect(handoff()).to_have_count(1)
    expect(pane.locator("li.assistant [data-call-task-handoff]")).to_have_count(0)

    phase="ordinary target draft conflict"
    # Existing ordinary target draft is protected, before emitting any
    # task/voice/upload request. The original TOD draft survives.
    tap(handoff());expect(review).to_be_visible();expect(review.get_by_role("textbox")).to_have_value("Create a separate task: "+VOICE)
    tap(copy());expect(review.get_by_role("status")).to_contain_text("Nothing was overwritten")
    assert p.evaluate("()=>activeThreadId")== "dot" and not task_actions and len(voice_posts)==1
    tap(review.get_by_role("button",name="Cancel"));expect(review).to_have_count(0)
    tap(loc("#transcript-close"))
    go("__draft__");expect(field).to_have_value(TARGET_DRAFT);field.fill("")
    go("dot");expect(field).to_have_value(SOURCE_DRAFT)
    open_saved(sid)
    phase="genuine selected file and quote"
    # Genuine selected attachment blocks handoff, does not clear its bytes.
    # Choose it before opening the review, then check the preserved DOM.
    loc("#attachments").set_input_files({"name":"hold.txt","mimeType":"text/plain","buffer":b"Fixture source file"})
    tap(handoff());tap(copy());expect(review.get_by_role("status")).to_contain_text("Nothing was overwritten")
    assert p.evaluate("()=>selectedFiles.length===1&&selectedFiles[0].name==='hold.txt'")
    tap(review.get_by_role("button",name="Cancel"));p.evaluate("()=>clearAttachments()")
    p.evaluate("()=>replyToMessage('Keep this explicit source quote',true)")
    tap(handoff());tap(copy());expect(review.get_by_role("status")).to_contain_text("Nothing was overwritten")
    assert p.evaluate("()=>activeReplyQuote==='Keep this explicit source quote'")
    tap(review.get_by_role("button",name="Cancel"));p.evaluate("()=>clearReplyQuote()")
    phase="held review and competing draft"
    # Even a programmatic change to the disabled review during a delayed
    # authenticated check cannot substitute different selected task words.
    tap(handoff());hold_read[0]=True;tap(copy());wait_list(held_read)
    p.evaluate("()=>document.querySelector('#tod-task-handoff-review input').value='Create a separate task: Solve 99x=1'")
    route,response=held_read.pop();route.fulfill(response=response)
    expect(review.get_by_role("status")).to_contain_text("changed. Nothing copied")
    assert p.evaluate("()=>activeThreadId==='dot'") and not task_actions
    tap(review.get_by_role("button",name="Cancel"))
    # A newly written ordinary draft during the exact source read wins.
    tap(handoff());hold_read[0]=True;tap(copy());wait_list(held_read)
    p.evaluate("()=>localStorage.setItem('assistant:'+(window.account.storageKey||window.account.email)+':draft:__draft__',JSON.stringify('Concurrent ordinary draft'))")
    route,response=held_read.pop();route.fulfill(response=response)
    expect(review.get_by_role("status")).to_contain_text("changed. Nothing copied")
    tap(review.get_by_role("button",name="Cancel"));tap(loc("#transcript-close"))
    go("__draft__");expect(field).to_have_value("Concurrent ordinary draft");field.fill("")
    go("dot");open_saved(sid)
    phase="stale route"
    # A stale scope after an in-flight exact read cannot mutate the newly
    # visible ordinary draft. The server still owns the saved call.
    tap(handoff());hold_read[0]=True;tap(copy());wait_list(held_read)
    go("__draft__");expect(review).to_have_count(0)
    route,response=held_read.pop()
    try:route.fulfill(response=response)
    except Exception:pass
    expect(field).to_have_value("");assert not task_actions and len(voice_posts)==1
    go("dot");expect(field).to_have_value(SOURCE_DRAFT);open_saved(sid)

    phase="same-owner source lock"
    # Real same-owner source revocation after the first exact read and
    # AFTER routing to the ordinary destination. Generic cookie verification
    # alone would have copied this now-ineligible source.
    tap(handoff());hold_read[0]=True;tap(copy());wait_list(held_read)
    route,response=held_read.pop();hold_final_read[0]=True;route.fulfill(response=response)
    wait_list(held_final_read)
    assert p.evaluate("()=>activeThreadId")== "__draft__"
    _,workspace=server.accounts.workspaces_snapshot()[0]
    with closing(storage.connect(workspace.database)) as db,db:db.execute("UPDATE conversations SET locked=1 WHERE id='dot'")
    held_final_read.pop().continue_()
    expect(loc("#turn-status")).to_contain_text("saved utterance or ordinary draft changed")
    expect(field).to_have_value("");assert not task_actions and len(voice_posts)==1
    with closing(storage.connect(workspace.database)) as db,db:db.execute("UPDATE conversations SET locked=0 WHERE id='dot'")
    go("dot");open_saved(sid)

    phase="review and create task"
    # User explicitly edits the exact saved words, then copies once.
    tap(handoff());review.get_by_role("textbox").fill(EDIT)
    hold_read[0]=True;tap(copy());wait_list(held_read)
    expect(copy()).to_be_disabled()
    p.evaluate("()=>document.querySelector('#tod-task-handoff-review button.confirm').click()")
    assert len(held_read)==1,held_read
    route,response=held_read.pop();route.fulfill(response=response)
    p.wait_for_function("()=>activeThreadId==='__draft__'&&input.value===\""+EDIT+"\"")
    expect(review).to_have_count(0);expect(field).to_have_value(EDIT)
    assert not task_actions and len(voice_posts)==1
    expect(p.get_by_role("button",name="Send message",exact=True)).to_have_attribute("aria-describedby","delegated-task-recipient-description")
    tap(p.get_by_role("button",name="Send message",exact=True))
    expect(task_review.get_by_text("Solve 3x+2=14",exact=True)).to_be_visible()
    assert task_actions==["preview"]
    tap(task_review.get_by_role("button",name="Cancel",exact=True));expect(field).to_have_value(EDIT)
    tap(p.get_by_role("button",name="Send message",exact=True))
    expect(task_review.get_by_text("Solve 3x+2=14",exact=True)).to_be_visible()
    tap(task_review.get_by_role("button",name="Create task",exact=True))
    p.wait_for_function("()=>activeThreadId!=='dot'&&activeThreadId!=='__draft__'&&visibleMessages.some(m=>m.content==='Solve 3x+2=14')")
    target=p.evaluate("()=>activeThreadId");owner,workspace=server.accounts.workspaces_snapshot()[0]
    assert workspace.delegated_tasks.status(target)["state"]=="queued";assert task_actions==["preview","preview","create"]
    phase="closed-page task completion and reopen"
    # Task work completes only after End, independent of the closed page.
    p.close();server.delegated_task_pump.start();deadline=monotonic()+8
    while monotonic()<deadline and workspace.delegated_tasks.status(target)["state"]!="completed":sleep(.03)
    assert workspace.delegated_tasks.status(target)["state"]=="completed"
    p=ctx.new_page();p.on("pageerror",lambda e:errors.append(str(e)))
    # Locators belong to the replacement page after the closed-task proof.
    loc=p.locator;field=loc("#message");pane=loc("#transcript-pane")
    review=p.get_by_role("dialog",name="Review saved call task draft")
    task_review=p.get_by_role("dialog",name="Review separate task",exact=True)
    p.goto(origin+"/?thread="+target,wait_until="domcontentloaded")
    p.wait_for_function("id=>activeThreadId===id&&visibleMessages.some(m=>m.role==='assistant'&&m.content.includes('x = 4'))",arg=target)
    assert p.evaluate("()=>visibleMessages.length") == 2
    expect(p.get_by_role("region",name="Separate task status").get_by_role("status")).to_contain_text("Task completed")
    assert workspace.state.call_transcript(sid,allow_task_handoff=True)["messages"][0]["content"]==VOICE
    # New document has normal app boot; recreate synthetic local media rather
    # than touching a physical microphone.
    ready(p,"window.account && !input.disabled && micConfig?.ready")
    p.evaluate("""()=>{openMicrophone=async(session,valid,onSamples)=>{if(!valid())return;fx.micStarts++;fx.samples=onSamples;session.stream={getTracks:()=>[{stop:()=>fx.micStops++}]};};
        transcribeRecording=async()=>({outcome:'transcript',text:fx.voiceText});window.prefs.voice='Fixture chat';window.prefs.turnPause='Short';fx.backgroundChoice=false;
        speakCallSentence=async(text,voice,signal,start)=>{if(signal.aborted)return 'Stopped';start();return '';};}""")
    go("dot");expect(field).to_have_value(SOURCE_DRAFT)

    phase="interrupted voice"
    # Interrupted unsent model turn is visible as optional interrupted
    # history but never eligible for handoff.
    interrupted=start();hold_voice[0]=True;speech("Solve 7x=21",False);wait_list(held_voice)
    live_transcript();expect(handoff()).to_have_count(0);end_call()
    try:held_voice.pop().abort()
    except Exception:pass
    expect(card(interrupted)).to_be_visible()
    p.wait_for_function("()=>transcriptOpen&&transcriptSession!==null&&!document.querySelector('#transcript-messages').textContent.includes('Loading')")
    expect(handoff()).to_have_count(0)
    assert not any(m.get("taskHandoff") for m in workspace.state.call_transcript(interrupted,allow_task_handoff=True)["messages"])
    tap(loc("#transcript-close"))

    phase="failed saved-call End"
    # A failed save may leave persisted reply pairs, but there is no ended
    # marker and no task button/card; opening the internal read cannot infer it.
    failed=start();speech("Solve 9x=27");fail_end[0]=True;end_call()
    expect(loc("#turn-status")).to_contain_text("could not be saved")
    expect(card(failed)).to_have_count(0)
    assert workspace.state.call_transcript(failed,allow_task_handoff=True)["ended"] is False
    p.evaluate("id=>openCallTranscript(id)",failed)
    expect(pane).to_contain_text("Solve 9x=27");expect(handoff()).to_have_count(0)
    tap(loc("#transcript-close"))

    phase="replaced account cookie"
    # Replace the real authenticated cookie after a valid old GET completed
    # server-side but before its response is delivered. The final authenticated saved-pair
    # check rejects it; even a late eligible utterance cannot populate a new
    # account's ordinary draft.
    open_saved(sid);tap(handoff());hold_read[0]=True;tap(copy());wait_list(held_read)
    route,response=held_read.pop();register(ctx,origin,"Replacement synthetic account");route.fulfill(response=response)
    p.wait_for_function("()=>workspaceSessionBlocked")
    assert p.evaluate("()=>!input.value.includes('Create a separate task:')")
    assert task_actions==["preview","preview","create"]
    new=ctx.new_page();new.goto(origin,wait_until="domcontentloaded")
    ready(new,"window.account && !input.disabled")
    expect(new.locator("#message")).to_have_value("")
    assert not new.locator(f'[data-call-session="{sid}"]').count()
    for row,url in zip(outside,outside_raw):
        row["matchedGeneratedSilentWav"] = url in verified_silent_blobs
    assert not outside and not forbidden and not errors,(
        outside,forbidden,errors,{"verifiedSilentWavCount":len(verified_silent_blobs)})
    assert len(verified_silent_blobs)==3,{"verifiedSilentWavCount":len(verified_silent_blobs)}
    expected_wav_routes=3 if browser.browser_type.name=="webkit" else 0
    assert len(observed_local_wavs)==len(set(observed_local_wavs))==expected_wav_routes and set(observed_local_wavs)<=verified_silent_blobs,(
        {"verifiedSilentWavCount":len(verified_silent_blobs),"observedExactLocalWavRoutes":len(observed_local_wavs)})
    ctx.close()
    print(f"PASS {browser.browser_type.name} {width}: real synthetic private TOD completed utterance, no live/interrupted/failed-save handoff, preserved source/target drafts/file/quote, stale route/changed review/competing target/duplicate copy/late post-destination source lock/replaced cookie guarded, explicit edited ordinary review/confirm then closed-page exact task result x=4; no extra model/upload/external; verified {len(verified_silent_blobs)} zero PCM blobs, {len(observed_local_wavs)} exact local media route events.",flush=True)


def initial_disclosure_race(browser,server,origin,width):
    # In the previous exact runtime an old successful GET response from
    # a prior cookie could render the new button before the next session
    # probe. Hold the actual old response before replacing the real cookie.
    ctx=browser.new_context(viewport={"width":width,"height":844},is_mobile=width<=390,
        has_touch=width<=390,service_workers="block")
    prior={owner for owner,_ in server.accounts.workspaces_snapshot()}
    register(ctx,origin,"Synthetic initial saved-call owner")
    p=ctx.new_page();p.goto(origin);ready(p,"window.account&&!input.disabled")
    new=[w for owner,w in server.accounts.workspaces_snapshot() if owner not in prior]
    assert len(new)==1
    sid,turn=uid(),uid();voice_pair(new[0],sid,turn);new[0].state.record_call_end(end(sid,[turn]))
    p.evaluate("()=>switchThread('dot')");ready(p,"activeThreadId==='dot'&&!input.disabled")
    card=p.locator(f'[data-call-session="{sid}"]');expect(card).to_be_visible()
    held=[];outside=[]
    def route(r):
        u=r.request.url
        if not u.startswith(origin+"/"):outside.append(outside_diagnostic(r.request,origin,"initial disclosure race"));return r.abort()
        if u.endswith("/api/calls/"+sid):
            old=r.fetch();assert old.ok and any(m.get("taskHandoff") for m in old.json()["messages"])
            held.append((r,old));return
        return r.continue_()
    ctx.route("**/*",route)
    (card.tap() if width<=390 else card.click())
    for _ in range(150):
        if held:break
        p.wait_for_timeout(20)
    assert len(held)==1
    register(ctx,origin,"Synthetic initial replaced-cookie owner")
    r,old=held.pop();r.fulfill(response=old)
    p.wait_for_function("()=>workspaceSessionBlocked")
    pane=p.locator("#transcript-pane")
    expect(pane.get_by_role("button",name="Review for separate algebra task",exact=True)).to_have_count(0)
    assert not pane.get_by_text(VOICE,exact=True).count()
    assert not outside,outside
    ctx.close()
    print(f"PASS {browser.browser_type.name} {width}: valid old saved-call response after real cookie replacement is blocked before new eligible handoff control or selected text is displayed.",flush=True)

def main():
    with TemporaryDirectory() as folder,sync_playwright() as pw:
        engine=os.getenv("TOD_HANDOFF_ENGINE","chromium")
        args={"headless":True};exe=os.getenv("OXYGEN_TEST_"+engine.upper())
        if exe:args["executable_path"]=exe
        if engine=="chromium":args["args"]=["--disable-background-networking"]
        browser=getattr(pw,engine).launch(**args)
        try:
            for width in map(int,os.getenv("TOD_HANDOFF_WIDTHS","1363,390").split(",")):
                adapter=Adapter(True);root=Path(folder)/str(width);root.mkdir()
                server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
                server.accounts=Accounts(root,lambda p:Chat(p,adapter));server.local_personal_keys=False
                server.delegated_task_pump=TaskPump(server.accounts,lambda:True)
                origin=f"http://127.0.0.1:{server.server_port}";Thread(target=server.serve_forever,daemon=True).start()
                try:
                    exercise(browser,server,origin,width)
                    if width==390:initial_disclosure_race(browser,server,origin,width)
                finally:server.delegated_task_pump.stop();server.shutdown();server.server_close()
        finally:browser.close()


if __name__=="__main__":main()
