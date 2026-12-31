"""Optional publisher download installer. No server model proxy, inference, or user data."""
import json
import hashlib
import os
from pathlib import Path
from html import escape
from backend.tinyasr_assets import _respond, DENY_POLICY, _request_origin

ROOT=Path(__file__).resolve().parent.parent
DIR=ROOT/'web/voice-install'
MANIFEST=DIR/'manifest.json'
DOC=json.loads(MANIFEST.read_text(encoding='utf-8'))
PREFIX='/voice-install/'
SEEDS={d['url']:(ROOT/d['file'],d) for d in DOC['assets'].values() if 'file' in d}
JS_META='const VOICE_MANIFEST='+json.dumps(DOC,ensure_ascii=True,separators=(',',':'))+';\n'
# Keep the exact previously published cache namespace only when every
# group byte/path/source pin (and the ASR language map) still matches.
# A new unrelated asset, installer code, or protocol version must not force
# redistributing unchanged public model weights. The global status version
# remains independent and continues to invalidate an old online worker.
LEGACY_NAMESPACE="e6320893d1c3bae4d29d31cf4fa48ca2b9475cfe7edc729d1eb7aee6b47215ea"
LEGACY_GROUPS={
    "asr":"d1b11aaca1c03eb01d6afc54738be6bdcaa481504e1c090d94f46ad9f5ca6675",
    "mithi":"e3d51140fc0b44ac5cd34b631f3e1c9447ec99069819c83a8a04257643b03f0d",
}
def group_fingerprint(doc,group):
    payload={"group":group,"assets":{k:m for k,m in doc["assets"].items() if m["group"]==group}}
    if group=="asr":payload.update(languageToPack=doc["languageToPack"],revision=doc["revision"])
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
def group_version(doc,group):
    digest=group_fingerprint(doc,group)
    return LEGACY_NAMESPACE if LEGACY_GROUPS.get(group)==digest else digest
GROUP_VERSIONS={group:group_version(DOC,group) for group in ("asr","mithi","lid","textLid")}
GROUP_META=json.dumps(GROUP_VERSIONS,sort_keys=True,separators=(",",":"))
VERSION=hashlib.sha256(MANIFEST.read_bytes()+b"".join((DIR/n).read_bytes() for n in ("common.js","installer.js","sw.js"))+GROUP_META.encode()).hexdigest()
JS_BASE=(JS_META+'const VOICE_VERSION='+json.dumps(VERSION)+';\nconst VOICE_GROUP_VERSIONS='+GROUP_META+';\n').encode()+(DIR/'common.js').read_bytes()
ASR_REV=DOC['revision']
REMOTE_SOURCES=(
    f'https://raw.githubusercontent.com/dkaraush/tinyasr/{ASR_REV}/models/',
    f'https://raw.githubusercontent.com/dkaraush/tinyasr/{ASR_REV}/web/',
    'https://huggingface.co/Oomni/mithi-tiny/resolve/b56ed156bbcbd059bc70985542c01c16ed1d06ef/onnx/',
    'https://huggingface.co/spaces/Oomni/mithi-tiny-demo/resolve/3638bcfb4a32ba0c0953e0fae7bfbfcb48b8c587/',
    'https://huggingface.co/api/resolve-cache/models/Oomni/mithi-tiny/b56ed156bbcbd059bc70985542c01c16ed1d06ef/',
    'https://huggingface.co/api/resolve-cache/spaces/Oomni/mithi-tiny-demo/3638bcfb4a32ba0c0953e0fae7bfbfcb48b8c587/',
    'https://us.aws.cdn.hf.co/',
    'https://cdn.jsdelivr.net/pyodide/v0.26.4/full/',
    'https://cdn.jsdelivr.net/npm/onnxruntime-web@1.20.1/dist/',
    'https://cdn.jsdelivr.net/npm/fasttext.wasm.js@1.0.0/dist/core/fastText.common.wasm',
    'https://cdn.jsdelivr.net/npm/fasttext.wasm.js@1.0.0/dist/fastText/models/lid.176.ftz',
)
def enabled():
    # Exclusive mode: normal separately staged server packs stay independently
    # default-off; installation here must never accidentally proxy large bytes.
    return os.getenv('BOT_BROWSER_VOICE_INSTALLER')=='1' and not os.getenv('BOT_TINYASR_ASSET_DIR') and not (ROOT/'web/mithi/.verified').is_file()

def sw_prefix():
    return JS_BASE+(DIR/'sw.js').read_bytes()+b'\n' if enabled() else b''

def _read_seed(entry):
    path,meta=entry
    with path.open("rb") as f:b=f.read(meta["bytes"]+1)
    if len(b)!=meta['bytes'] or hashlib.sha256(b).hexdigest()!=meta['sha256']:raise ValueError('voice bootstrap pin mismatch')
    return b

def handle(h):
    raw=h.path.partition('?')[0]
    if not enabled() and raw!=PREFIX+"status":return False
    if raw not in ('/tinyasr/catalog.json','/tinyasr/LICENSE.tinyasr','/tinyasr/LICENSE.silero','/mithi/licenses/') and not raw.startswith(PREFIX):return False
    if h.command not in ('GET','HEAD'):
        h.close_connection=True;_respond(h,405,b'Method not allowed.');return True
    if (h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') is not None or h.headers.get_all('Content-Encoding') is not None):
        h.close_connection=True;_respond(h,400,b'No request body.');return True
    origin=_request_origin(h)
    if not origin:_respond(h,403,b'Open this app at its own origin.');return True
    if raw!=h.path:_respond(h,404,b'Not found.');return True
    try:
        if raw==PREFIX+"status":
            _respond(h,200,VERSION.encode()) if enabled() else _respond(h,503,b"Publisher installation unavailable.")
        elif raw in SEEDS:
            _respond(h,200,_read_seed(SEEDS[raw]),content_type='application/octet-stream')
        elif raw=='/tinyasr/catalog.json':
            _respond(h,200,_read_seed(SEEDS[PREFIX+'seed/tiny-catalog']),content_type='application/json')
        elif raw.startswith('/tinyasr/LICENSE.'):
            from backend.tinyasr_assets import LICENSES
            name=raw.rsplit('/',1)[-1];b=(ROOT/'web/tinyasr'/name).read_bytes()
            if hashlib.sha256(b).hexdigest()!=LICENSES[name]:raise ValueError()
            _respond(h,200,b)
        elif raw==PREFIX+'installer.js':
            policy=DENY_POLICY+'; script-src \'none\'; worker-src \'none\'; connect-src '+origin+PREFIX+'seed/ '+' '.join(REMOTE_SOURCES)
            _respond(h,200,JS_BASE+(DIR/'installer.js').read_bytes(),content_type='text/javascript; charset=utf-8',policy=policy)
        elif raw=='/mithi/licenses/':
            # Publisher data are downloaded directly by the browser; corresponding
            # GPL source and exact licenses remain independently obtainable.
            links=''.join(f'<li><a href="{escape(x["url"],quote=True)}">{escape(n)}</a> (SHA-256 {x["sha256"]})</li>' for n,x in DOC['licenses'].items())
            links+=''.join(f'<li><a href="{PREFIX}source/text-lid/{n}">{n}</a></li>' for n in ('NOTICE.txt','fasttext-MIT.txt','fasttext-wasm-MIT.txt','franc-MIT.txt','CC-BY-SA-3.0.txt','devanagari.json','fasttext-core.mjs','text-lid-worker.mjs'))
            links+='<li><a href="https://github.com/echogarden-project/espeak-ng-emscripten/compare/91684612252f6195bc576545f1b88129f7f2c993...ea36b43595facf07f1c5dc487b9f0de3340c1b5e">Echogarden port changes</a></li>'
            links+=''.join(f'<li><a href="{PREFIX}source/{n}">{n}</a></li>' for n in ('prepare_mithi.py','reproduce_mithi_espeak.py','mithi-espeak-file-list.json','mithi_assets.lock.json','manifest.json'))
            _respond(h,200,('<!doctype html><meta charset=utf-8><h1>Device speech sources and licenses</h1><p>Mithi Tiny by Oomni; ONNX Runtime by Microsoft; Pyodide, CPython, eSpeak-NG and AI4Bhārat retain their licenses. TinyASR by dkaraush/Telegram is Apache-2.0 with Silero VAD MIT.</p><ul>'+links+'</ul>').encode(),content_type='text/html; charset=utf-8')
        elif raw.startswith(PREFIX+'source/'):
            sources={n:ROOT/'scripts'/n for n in ('prepare_mithi.py','reproduce_mithi_espeak.py','mithi-espeak-file-list.json')}
            sources['mithi_assets.lock.json']=ROOT/'backend/mithi_assets.lock.json';sources['manifest.json']=MANIFEST
            for n in ('NOTICE.txt','fasttext-MIT.txt','fasttext-wasm-MIT.txt','franc-MIT.txt','CC-BY-SA-3.0.txt','devanagari.json','fasttext-core.mjs','text-lid-worker.mjs'):
                sources['text-lid/'+n]=DIR/'seed/text-lid'/n
            f=sources.get(raw.removeprefix(PREFIX+'source/'))
            if f:_respond(h,200,f.read_bytes())
            else:_respond(h,404,b'Not found.')
        else:_respond(h,404,b'Not found.')
    except (OSError,ValueError,KeyError):_respond(h,503,b'Voice bootstrap unavailable.')
    return True
