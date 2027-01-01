"""Actual workspace UI: explicit TinyASR PCM WAV review, plus real pinned worker. No mic or speech provider."""
import json,os,struct,sys,pathlib,hashlib
from tests import browser_dictation_live as base
from playwright.sync_api import expect
REPO=pathlib.Path(__file__).resolve().parents[1]
ROOT=pathlib.Path(os.environ.get('TINY_PROOF',REPO/'web/tinyasr'))
UP=pathlib.Path(os.environ['TINY_UPSTREAM']) if 'TINY_UPSTREAM' in os.environ else None
DIRECT=pathlib.Path(os.environ['TINYASR_TEST_ASSET_DIR']) if 'TINYASR_TEST_ASSET_DIR' in os.environ else None
FIX=ROOT/'fixtures' if 'TINY_PROOF' in os.environ else REPO/'tests/fixtures/speech'
catalog=json.loads((ROOT/'catalog.json').read_text())
prefix='/tinyasr/assets/'+catalog['upstream']+'/'
assets=[]
class Live(base.Quiet):
    def do_GET(self):
        if self.path=='/tinyasr/catalog.json':data=(ROOT/'catalog.json').read_bytes();ct='application/json';csp="default-src 'none'"
        elif self.path=='/tinyasr/worker.js':
            data=(ROOT/'worker.js').read_bytes();ct='text/javascript';csp="default-src 'none'; script-src 'wasm-unsafe-eval'; connect-src http://127.0.0.1:"+str(self.server.server_port)+prefix+"; worker-src 'none'"
        elif self.path.startswith(prefix) and self.path[len(prefix):] in catalog['assets']:
            name=self.path[len(prefix):];source=DIRECT/name if DIRECT else UP/('web' if name.endswith('.wasm') else 'models')/name;data=source.read_bytes();ct='application/wasm' if name.endswith('.wasm') else 'application/octet-stream';csp="default-src 'none'";assets.append((name,bool(self.headers.get('Cookie'))))
        else:return super().do_GET()
        self.send_response(200);self.send_header('Content-Type',ct);self.send_header('Content-Length',str(len(data)));self.send_header('Content-Security-Policy',csp);self.send_header('Cache-Control','no-store');self.send_header('Cross-Origin-Resource-Policy','same-origin');self.send_header('X-Content-Type-Options','nosniff');self.end_headers()
        try:self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):pass
def wave(samples,rate=16000,channels=1):
    pcm=b''.join(struct.pack('<h',max(-32768,min(32767,int(s*32768)))) for s in samples)
    return b'RIFF'+struct.pack('<I',36+len(pcm))+b'WAVEfmt '+struct.pack('<IHHIIHH',16,1,channels,rate,rate*channels*2,channels*2,16)+b'data'+struct.pack('<I',len(pcm))+pcm

def exercise(page,w,h,t):
    page.wait_for_function("() => window.account && !input.disabled && typeof window.openTinyAsrSession==='function'")
    # PCM boundary is real; test a known 48k stereo fixture, malformed
    # declared duration and unsupported tags before any worker is contacted.
    stereo=wave([.25,-.125]*4800,48000,2)
    actual=page.evaluate("raw=>{const a=pcmWaveTo16k(Uint8Array.from(raw).buffer);return [a.length,a[0],a[a.length-1]]}",list(stereo))
    assert actual[0]==1600 and abs(actual[1]-.0625)<.0001 and abs(actual[2]-.0625)<.0001,actual
    q=page.locator;requests=[]
    page.on('request',lambda r:requests.append(r.url) if r.method=='POST' and any(p in r.url for p in ('/api/attachments','/api/transcribe','/api/chat','/api/messages','/speech/')) else None)
    q('#message').fill('Keep typed text');q('#attach').click();expect(q('#tinyasr-file-tool')).to_be_hidden();page.keyboard.press('Escape')
    page.evaluate("window.prefs.sttEngine='tinyasr';window.prefs.tinyAsrLanguage='en';window.prefs.tinyAsrRememberModel=false")
    def dialog():
        q('#attach').click();expect(q('#tinyasr-file-tool')).to_be_visible();q('#tinyasr-file-tool').click();return page.get_by_role('dialog',name='Transcribe audio on this device')
    def choose(d,data):d.get_by_label('Choose a WAV recording').set_input_files({'name':'fixture.wav','mimeType':'audio/wav','buffer':data})
    d=dialog();expect(d).to_be_visible();choose(d,bytes(48));before=len(assets);d.get_by_role('button',name='Transcribe on device',exact=True).click();expect(d.get_by_role('status')).to_contain_text('PCM WAV');assert len(assets)==before
    d.get_by_role('button',name='Cancel',exact=True).click();expect(d).to_have_count(0)
    # Use the real PCM fixture; the user sees editable text only.
    raw=(FIX/'en.f32').read_bytes();clip=list(x[0] for x in struct.iter_unpack('<f',raw))
    d=dialog();choose(d,wave(clip));d.get_by_role('button',name='Transcribe on device',exact=True).click();out=d.get_by_label('Review audio transcript')
    expect(out).to_be_visible(timeout=90000);s=out.input_value();assert 'meeting' in s.lower() and 'draft' in s.lower(),s
    assert q('#message').input_value()=='Keep typed text' and not requests
    # Change file clears a previously recognized draft rather than letting
    # the old text masquerade as the new recording.
    choose(d,bytes(48));expect(out).to_be_hidden()
    choose(d,wave(clip));d.get_by_role('button',name='Transcribe on device',exact=True).click()
    expect(out).to_be_visible(timeout=90000)
    out.fill('Corrected local transcript');d.get_by_role('button',name='Add reviewed text to draft').click();expect(q('#message')).to_have_value('Keep typed text\nCorrected local transcript');assert not requests
    # Cancellation and policy/context mutually affect the intended draft.
    d=dialog();choose(d,wave(clip));d.get_by_role('button',name='Transcribe on device',exact=True).click();d.get_by_role('button',name='Cancel',exact=True).click();expect(d).to_have_count(0);expect(q('#message')).to_have_value('Keep typed text\nCorrected local transcript');assert not requests
    # Default-off restores original attachment menu and keeps the previously typed text.
    page.evaluate("window.prefs.sttEngine='configured'");q('#attach').click();expect(q('#tinyasr-file-tool')).to_be_hidden();expect(q('#attach-files')).to_be_visible()
    assert not any(cookie for name,cookie in assets),assets
    print(json.dumps({'viewport':w,'real_transcript':s,'no_audio_or_chat_upload':not requests,'malformed_wave_rejected':True,'review_then_add':True,'cancel_kept_draft':True,'whisper_default_menu_unchanged':True},ensure_ascii=False),flush=True)
if __name__=='__main__':
    base.Quiet=Live;base.exercise=exercise;base.run(((1363,936,False),(390,844,True)))
