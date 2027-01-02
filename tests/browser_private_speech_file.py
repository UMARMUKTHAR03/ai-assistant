"""Actual private signed-in PCM WAV review with existing pinned TinyASR assets.
Original scripted eSpeak speech only, no real account, model download, microphone,
provider or recording upload. Uses the same real worker fixture as legacy UI.
"""
import hashlib,json,os,re,secrets,struct,time
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from tests.browser_tinyasr_file import Live,wave,assets,catalog,DIRECT,FIX,REPO
from tests.browser_current_clock import Adapter
from tests.browser_document_search_device import install_observer
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs

EN='Transcribe this WAV recording'
TA='இந்த ஒலிப்பதிவை உரையாக மாற்று'
CORRECTED='Corrected original draft.\nதமிழ் text: 10\n'
FIX=REPO/'tests/fixtures/speech'

def sha(raw):return hashlib.sha256(raw).hexdigest()
def clip(lang):
    raw=(FIX/(lang+'.f32')).read_bytes();manifest=json.loads((FIX/'manifest.json').read_text())['clips'][lang]
    assert sha(raw)==manifest['sha256'] and len(raw)==manifest['sample_count']*4
    return wave([x[0] for x in struct.iter_unpack('<f',raw)]),manifest['target']

def data(name,raw):return {'name':name,'mimeType':'audio/wav','buffer':raw}

def edit(a,b):
    row=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        nextrow=[i]
        for j,y in enumerate(b,1):nextrow.append(min(row[j]+1,nextrow[-1]+1,row[j-1]+(x!=y)))
        row=nextrow
    return row[-1]

def register(c,origin):
    r=c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic WAV QA','email':secrets.token_hex(10)+'@example.test','password':secrets.token_urlsafe(24)})
    assert r.ok,r.text()

def assert_compound_refusal(p,command,click,field,send,hint,dialog,raw):
    """Specific previously ordinary compound is now refusal-only (not speech execution)."""
    before=p.evaluate("()=>[searchAllWorkers,searchFileReads]")
    field.fill(command);expect(hint).to_be_hidden()
    expect(p.locator('#private-file-refusal-description')).to_have_text(
        'This local file action is not supported. Nothing uploaded or sent to a model.')
    expect(send).to_have_attribute('aria-describedby','private-file-refusal-description')
    expect(send).to_be_enabled();click(send)
    expect(p.locator('#turn-status')).to_have_text(
        'This local file action is not supported by the private tools. No file or chat sent; your draft and files are retained.')
    assert field.input_value()==command and p.evaluate('()=>selectedFiles.length===1&&selectedFiles[0]===originalWav')
    assert p.evaluate("()=>[searchAllWorkers,searchFileReads]")==before
    expect(dialog).to_have_count(0);assert not p.locator("dialog[open]").count()
    actual=p.evaluate("async()=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await selectedFiles[0].arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('')")
    assert actual==sha(raw)


def exercise(browser,origin,w,h,touch,engine,ready,lang,extra):
    c=browser.new_context(viewport={'width':w,'height':h},has_touch=touch,is_mobile=touch,service_workers='block',accept_downloads=True)
    outside=[];posts=[];errors=[];downloads=[];held=[];delay=[False];before=len(assets)
    def guard(route):
        r=route.request;u=r.url
        if r.method=='GET' and re.fullmatch(re.escape('blob:'+origin+'/')+r'[0-9a-fA-F-]{36}',u):return route.continue_()
        if not u.startswith(origin+'/'):outside.append(u);return route.abort()
        if r.method=='POST' and (any(x in u for x in ('/api/chat','/api/attachments','/api/transcribe','/api/tts','/api/provider','/api/messages','/speech/'))):posts.append(u);return route.abort()
        if r.method=='POST' and u.endswith('/api/workspace') and r.post_data_json.get('action') not in {'list','favorite-state'}:posts.append('workspace '+r.post_data_json.get('action',''));return route.abort()
        if delay[0] and r.method=='GET' and u.endswith('/api/session'):delay[0]=False;held.append(route);return
        route.continue_()
    c.route('**/*',guard);register(c,origin)
    p=c.new_page();p.set_default_timeout(15000);p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda d:downloads.append(d.suggested_filename))
    install_observer(p)
    p.add_init_script('''(()=>{const R=FileReader.prototype.readAsArrayBuffer;window.wavReads=0;window.pauseWavRead=0;window.heldWavRead=null;FileReader.prototype.readAsArrayBuffer=function(f){if(f.name==='fixture.wav'){wavReads++;if(wavReads===pauseWavRead){heldWavRead=()=>R.call(this,f);return;}}return R.call(this,f);};const Real=Worker;window.asrWorkers={made:0,ended:0};window.Worker=class extends Real{constructor(...a){super(...a);this.asr=String(a[0]).includes('/tinyasr/worker.js');if(this.asr)asrWorkers.made++;}terminate(){if(this.asr){asrWorkers.ended++;this.asr=false;}return super.terminate();}};})();''')
    p.goto(origin,wait_until='domcontentloaded');p.wait_for_function('()=>workspaceStatusResolved&&!input.disabled&&window.speechFileDraftRoute&&window.fileEditCopyAllowed?.()');p.evaluate('()=>window.prefsReady')
    assert p.evaluate('()=>chatReady') is ready
    field=p.locator('#message');send=p.get_by_role('button',name='Send message',exact=True);picker=p.locator('#attachments');hint=p.locator('#speech-file-recipient-description');d=p.get_by_role('dialog',name='Transcribe audio on this device',exact=True);review=d.get_by_label('Review audio transcript');approve=d.get_by_role('button',name='Transcribe on device',exact=True);dl=d.get_by_role('button',name='Download reviewed TXT',exact=True);status=d.locator(':scope > p[role=status]')
    msg=EN if lang=='en' else TA;raw,target=clip(lang)
    def click(loc):loc.tap() if touch else loc.click()
    def begin(command=msg):
        field.fill(command);expect(hint).to_be_visible();expect(send).to_be_enabled();expect(send).to_have_attribute('aria-describedby','speech-file-recipient-description');click(send);expect(d).to_be_visible();assert field.input_value()==command
        assert d.evaluate('d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}'),d.bounding_box()
    def close(label='Cancel'):
        click(d.get_by_role('button',name=label,exact=True));expect(p.locator('.private-speech-file-dialog')).to_have_count(0)
        p.wait_for_function('()=>asrWorkers.made===asrWorkers.ended',timeout=10000)
    # Default off still exposes exact local recipient setup, not an automatic install.
    picker.set_input_files(data('fixture.wav',raw));p.wait_for_function('()=>selectedFiles.length===1')
    p.evaluate('()=>{window.originalWav=selectedFiles[0]}')
    begin();expect(d.get_by_role('button',name='Open Voice settings')).to_be_visible();expect(approve).to_be_disabled();assert len(assets)==before;close();assert p.evaluate('()=>selectedFiles[0]===originalWav')
    p.evaluate('lang=>{window.prefs.sttEngine="tinyasr";window.prefs.tinyAsrLanguage=lang;window.prefs.tinyAsrRememberModel=false;syncSendButton();}',lang)
    assert p.evaluate('()=>window.tinyAsrLanguage()')==lang
    # Exact wrapped request retains draft bytes. The explicit local first
    # clause plus unrelated question is now a refusal-only private file action.
    assert_compound_refusal(p,msg+'\nWhat is its meaning?',click,field,send,hint,d,raw)
    assert len(assets)==before and not downloads and not posts and not outside and not errors
    command=' \n'+msg+'\n ';begin(command);expect(approve).to_be_enabled();assert len(assets)==before
    started=time.monotonic();click(approve)
    # A synthetic robotic Tamil clip is a characterization, not a claimed
    # quality guarantee. The real pinned worker must either yield actual Tamil
    # text or explicitly refuse with no review/exports; do not invent output.
    outcome='No usable words recognized.'
    try:
        p.wait_for_function('outcome=>{const d=document.querySelector(".private-speech-file-dialog");return !!d&&(!d.querySelector("section").hidden||d.querySelector(":scope > p[role=status]").textContent.startsWith(outcome))}',arg=outcome,timeout=115000)
    except Exception as e:raise AssertionError({'status':status.inner_text(),'pageerrors':errors,'assets':assets[before:]}) from e
    elapsed=time.monotonic()-started
    if lang=='ta' and not review.is_visible():
        expect(status).to_have_text('No usable words recognized. Review the recording or choose a shorter clip. No server transcription was attempted.');expect(dl).to_be_hidden();assert not downloads and len(assets)>before
        close();assert p.evaluate('()=>selectedFiles[0]===originalWav') and field.input_value()==command and not outside and not posts and not errors
        assert not any(cookie for name,cookie in assets[before:])
        print(json.dumps({'engine':engine,'viewport':w,'model_ready':ready,'language':lang,'target':target,'actual':'','char_error_distance':len(target),'target_chars':len(target),'latency_seconds':round(elapsed,2),'no_upload_or_external':True,'source_sha':sha(raw),'honest_no_usable_words':True},ensure_ascii=False),flush=True)
        # Prove the Tamil *command* itself works for an independent explicitly
        # selected English speech language; do not conflate routing with ASR.
        raw,target=clip('en');p.evaluate('()=>{selectedFiles=[];renderAttachments();window.prefs.tinyAsrLanguage="en";syncSendButton();}');picker.set_input_files(data('fixture.wav',raw));p.wait_for_function('()=>selectedFiles.length===1');p.evaluate('()=>{window.originalWav=selectedFiles[0]}');begin(command);started=time.monotonic();click(approve);expect(review).to_be_visible(timeout=115000);elapsed=time.monotonic()-started;lang='en'
    else:expect(review).to_be_visible()
    text=review.input_value();assert text.strip(),text
    if lang=='en':assert 'meeting' in text.lower() and 'draft' in text.lower(),text
    else:assert re.search('[\u0b80-\u0bff]',text),text
    assert sha(raw) in d.inner_text() and 'TinyASR '+lang in d.inner_text()
    assert d.evaluate('d=>{const r=d.getBoundingClientRect();return r.left>=-1&&r.right<=innerWidth+1&&d.scrollWidth<=d.clientWidth+2}'),d.bounding_box()
    assert p.evaluate('()=>selectedFiles.length===1&&selectedFiles[0]===originalWav') and field.input_value()==command
    review.fill(CORRECTED)
    if extra:
        # The latest edited text, not a stale click-time snapshot, is only exported
        # after the user explicitly clicks again and source/session are rechecked.
        delay[0]=True;click(dl);p.wait_for_function('()=>document.querySelector(".private-speech-file-dialog textarea").disabled')
        deadline=time.monotonic()+8
        while not held and time.monotonic()<deadline:p.wait_for_timeout(20)
        assert held,'session check not reached'
        p.evaluate('()=>{const r=document.querySelector(".private-speech-file-dialog textarea");r.value="Edited during check — தமிழ்";r.dispatchEvent(new Event("input",{bubbles:true}));}')
        held.pop().continue_();expect(status).to_contain_text('Reviewed text changed');expect(review).to_be_visible();assert not downloads
        review.fill(CORRECTED)
    with p.expect_download(timeout=15000) as event:click(dl)
    download=event.value;assert download.suggested_filename=='reviewed-transcript.txt';assert Path(download.path()).read_bytes()==CORRECTED.encode()
    assert field.input_value()==command and p.evaluate('()=>selectedFiles[0]===originalWav')
    actual=CORRECTED
    if extra:
        # Source changed during the output re-read; no download or draft change.
        p.evaluate('()=>{pauseWavRead=wavReads+1;heldWavRead=null;}');n=len(downloads);click(dl);p.wait_for_function('()=>heldWavRead!==null')
        expect(status).to_contain_text('timed out',timeout=13000);assert len(downloads)==n;expect(review).to_be_hidden();assert p.evaluate('()=>selectedFiles[0]===originalWav')
        p.evaluate('()=>{heldWavRead=null;pauseWavRead=0}')
        click(approve);expect(review).to_be_visible(timeout=115000);review.fill(CORRECTED)
    click(d.get_by_role('button',name='Add reviewed text and remove WAV attachment',exact=True));expect(p.locator('.private-speech-file-dialog')).to_have_count(0)
    expect(field).to_have_value(command+'\n'+actual);assert p.evaluate('()=>selectedFiles.length===0');assert not outside and not posts and not errors,(outside,posts,errors)
    p.wait_for_function('()=>asrWorkers.made===asrWorkers.ended',timeout=10000)
    if extra:
        # Malformed and silent WAV never start an ASR worker; explicit picker
        # preserves typed text after cancellation.
        for invalid,err in ((bytes(48),'PCM WAV'),(wave([0.]*16000),'No audible signal')):
            begin(msg);d.get_by_label('Choose a WAV recording').set_input_files(data('fixture.wav',invalid));n=p.evaluate('()=>asrWorkers.made');click(approve);expect(status).to_contain_text(err);assert p.evaluate('()=>asrWorkers.made')==n;close()
        begin(msg);d.get_by_label('Choose a WAV recording').set_input_files(data('fixture.wav',raw));p.evaluate('()=>{pauseWavRead=wavReads+1;heldWavRead=null}');click(approve);p.wait_for_function('()=>heldWavRead!==null');close();p.evaluate('()=>{if(heldWavRead){heldWavRead();heldWavRead=null;}}');assert field.input_value()==msg
        # Runtime-generated/saved-like File objects cannot claim local chooser provenance.
        p.evaluate('()=>{selectedFiles=[new File([new Uint8Array(48)],"other.wav",{type:"audio/wav"})];renderAttachments();syncSendButton()}');expect(hint).to_contain_text('Choose one');click(send);expect(d).to_have_count(0);assert p.evaluate('()=>selectedFiles.length===1')
        p.evaluate('()=>{selectedFiles=[];renderAttachments();syncSendButton()}')
        # Already-installed-publisher prerequisite: no model worker/asset fetch
        # when its existing marker is absent, no settings click/automatic setup.
        p.evaluate('()=>{window.oldPublisher=window.publisherVoice;window.publisherVoice={enabled:true,have:async()=>false};}')
        before_missing=len(assets);n=p.evaluate('()=>asrWorkers.made');begin(msg);d.get_by_label('Choose a WAV recording').set_input_files(data('fixture.wav',raw));click(approve);expect(status).to_contain_text('Install the selected TinyASR language pack');expect(d.get_by_role('button',name='Open Voice settings')).to_be_visible();assert len(assets)==before_missing and p.evaluate('()=>asrWorkers.made')==n;close();p.evaluate('()=>{window.publisherVoice=oldPublisher;}')
        # Two real distinct disposable account cookies, same source file. Hold
        # source re-read *after* actual inference, replace cookie, then release.
        # The review section must never become visible, even transiently.
        begin(msg);d.get_by_label('Choose a WAV recording').set_input_files(data('fixture.wav',raw));p.evaluate('''()=>{window.exposed=false;const section=document.querySelector(".private-speech-file-dialog section");new MutationObserver(()=>{if(!section.hidden)exposed=true;}).observe(section,{attributes:true,attributeFilter:["hidden"]});pauseWavRead=wavReads+2;heldWavRead=null;}''');click(approve);p.wait_for_function('()=>heldWavRead!==null',timeout=115000)
        expect(review).to_be_hidden();other=browser.new_context();register(other,origin);replacement=other.cookies(origin);assert replacement and replacement!=c.cookies(origin);c.clear_cookies();c.add_cookies(replacement);other.close()
        p.evaluate('()=>{heldWavRead();heldWavRead=null;}');p.wait_for_function('()=>workspaceSessionBlocked||!document.querySelector(".private-speech-file-dialog")||document.querySelector(".private-speech-file-dialog > p[role=status]")?.textContent.includes("Workspace could not be confirmed")',timeout=10000);assert not p.evaluate('()=>exposed');assert len(downloads)==1;expect(review).to_be_hidden();p.wait_for_function('()=>asrWorkers.made===asrWorkers.ended',timeout=10000)

    assert not any(cookie for name,cookie in assets[before:]);assert not outside and not posts and not errors,(outside,posts,errors)
    print(json.dumps({'engine':engine,'viewport':w,'model_ready':ready,'language':lang,'target':target,'actual':text,'char_error_distance':edit(target,text),'target_chars':len(target),'latency_seconds':round(elapsed,2),'no_upload_or_external':True,'source_sha':sha(raw),'review_download_add':True,'extended_guards':extra},ensure_ascii=False),flush=True);c.close()

def run():
    selected=os.getenv('SPEECH_FILE_ENGINE','chromium');sizes=os.getenv('SPEECH_FILE_WIDTH','');
    if DIRECT:
        names=('tinyasr.wasm','silero_vad.onnx.gz','en-ru-uk.tzf.gz','ta-te-kn-ml.tzf.gz')
        for name in names:
            p=DIRECT/name;meta=catalog['assets'][name];raw=p.read_bytes();assert len(raw)==meta['bytes'] and sha(raw)==meta['sha256'],name
    with TemporaryDirectory() as temp,sync_playwright() as pw:
        for ready,ws in ((False,((390,844,True,'en',True),(320,640,True,'ta',False))),(True,((1363,936,False,'en',False),))):
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Live,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(temp)/str(ready),lambda path:Chat(path,Adapter(ready)));server.local_personal_keys=False;Thread(target=server.serve_forever,daemon=True).start()
            origin=f'http://127.0.0.1:{server.server_port}'
            browser=getattr(pw,selected).launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM') if selected=='chromium' else None,args=['--disable-background-networking'] if selected=='chromium' else [])
            try:
                for w,h,touch,lang,extra in ws:
                    if sizes and str(w) not in sizes.split(','):continue
                    exercise(browser,origin,w,h,touch,selected,ready,lang,extra)
            finally:browser.close();server.shutdown();server.server_close()
if __name__=='__main__':run()
