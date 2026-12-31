"""Public speech assets: exact pinned bytes, no text/audio or credential API."""
from html import escape
import hashlib
import json
import os
from pathlib import Path
from threading import Lock, BoundedSemaphore
from backend.tinyasr_assets import (_digest_bytes, _regular_stat, _identity,
    _open_asset, verify_asset, _request_origin, _respond, DENY_POLICY)

ROOT=Path(__file__).resolve().parent.parent
PACK=ROOT/'web/mithi'
LOCK_BYTES=(ROOT/'backend/mithi_assets.lock.json').read_bytes()
LOCK=json.loads(LOCK_BYTES)
VERSION=hashlib.sha256(LOCK_BYTES).hexdigest()
INTEGRITY={'bytes':7726,'sha256':'6462fb45baf2d43567be2d2106fb946edd951f23163a7ec1f5622eeb034b51f9'}
PACK_LOCK=Lock()
SLOTS=BoundedSemaphore(2)
SMALL_SLOTS=BoundedSemaphore(4)
# Keep the checked-in helper outside generated/ignored pack bytes.
RUNTIME={name:(PACK/name,{'bytes':item.get('installed_bytes',item['bytes']),
                      'sha256':item.get('installed_sha256',item['sha256'])}) for name,item in LOCK.items()}
RUNTIME['verified-fetch.mjs']=(ROOT/'web/mithi_integrity.mjs',INTEGRITY)
_IDENTITIES=None
_VALID=True

def available():
    global _IDENTITIES,_VALID
    with PACK_LOCK:
        if not _VALID:return False
        try:
            with (PACK/'.verified').open('rb') as marker:
                if marker.read(66)!=VERSION.encode()+b'\n':return False
            if _IDENTITIES is None:
                _IDENTITIES={name:verify_asset(path,meta) for name,(path,meta) in RUNTIME.items()}
            else:
                for name,(path,meta) in RUNTIME.items():
                    if _identity(_regular_stat(path))!=_IDENTITIES[name]:raise ValueError("Mithi pack changed")
            return True
        except (OSError,ValueError,KeyError):
            _VALID=False
            return False

def snapshot(name):
    global _VALID
    path,meta=RUNTIME[name]
    try:
        f,identity=_open_asset(path,meta['bytes'])
        with f:
            if identity!=_IDENTITIES[name]:raise ValueError("Mithi pack identity changed")
            data=f.read(meta['bytes']+1)
            if (len(data)!=meta['bytes'] or _digest_bytes(data)!=meta['sha256']
                    or identity!=_identity(os.fstat(f.fileno()))):raise ValueError("Mithi asset integrity mismatch")
        return data
    except(OSError,ValueError,KeyError):
        with PACK_LOCK:_VALID=False
        return None

def handle(h):
    raw=h.path.partition('?')[0]
    if raw!='/mithi' and not raw.startswith('/mithi/'):return False
    if h.command not in ('GET','HEAD'):
        h.close_connection=True;_respond(h,405,b'Method not allowed.',extra=(('Allow','GET, HEAD'),));return True
    if (h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') is not None or h.headers.get_all('Content-Encoding') is not None):
        h.close_connection=True;_respond(h,400,b'Mithi does not accept request bodies.');return True
    origin=_request_origin(h)
    if not origin:
        _respond(h,403,b'Open ChatTPG at its own address.');return True
    if h.path!=raw or not available():
        _respond(h,404,b'Device voice unavailable.');return True
    source={
        '/mithi/licenses/voice-pack-build.py':ROOT/'scripts/prepare_mithi.py',
        '/mithi/licenses/reproduce-espeak.py':ROOT/'scripts/reproduce_mithi_espeak.py',
        '/mithi/licenses/espeak-data-list.json':ROOT/'scripts/mithi-espeak-file-list.json',
        '/mithi/licenses/asset-hashes.json':ROOT/'backend/mithi_assets.lock.json',
    }
    # These repository source files are license artifacts, not runtime executable inputs.
    if raw in source and source[raw].is_file():
        _respond(h,200,source[raw].read_bytes());return True
    if raw=='/mithi/licenses/':
        paths=[f for f in sorted(LOCK) if f.startswith('licenses/') or f=='vendor/espeak/COPYING']
        links=''.join(f'<li><a href="/mithi/{escape(f)}">{escape(f.rsplit("/",1)[-1])}</a></li>' for f in paths)
        links+=''.join(f'<li><a href="{url}">{url.rsplit("/",1)[-1]}</a></li>' for url in source)
        links+='<li><a href="https://github.com/echogarden-project/espeak-ng-emscripten/compare/91684612252f6195bc576545f1b88129f7f2c993...ea36b43595facf07f1c5dc487b9f0de3340c1b5e">Echogarden port fixes after compilation</a></li>'
        body=('<!doctype html><html lang=en><meta charset=utf-8><title>ChatTPG device voice notices</title>'
              '<h1>Mithi Tiny: licenses and component sources</h1><p>Model and browser engine by Oomni. '
              'ONNX Runtime by Microsoft; Pyodide, CPython, regex and eSpeak NG retain their own licenses. '
              'Assamese number data from AI4Bhārat (MIT); see pinned license. '
              'This site localizes assets, verifies every byte, disables persistent cache and automatic warm-up.</p><ul>'+links+'</ul></html>').encode()
        _respond(h,200,body,content_type='text/html; charset=utf-8');return True
    name=raw.removeprefix('/mithi/')
    if name not in RUNTIME:
        _respond(h,404,b'Device voice asset unavailable.');return True
    slots=SMALL_SLOTS if RUNTIME[name][1]["bytes"]<=1024*1024 else SLOTS
    if not slots.acquire(blocking=False):
        _respond(h,429,b'Device voice asset delivery is busy. Try later.',extra=(('Retry-After','1'),));return True
    try:
        data=snapshot(name)
        if data is None:
            _respond(h,503,b'Device voice asset integrity mismatch.');return True
        mime={'.js':'text/javascript','.mjs':'text/javascript','.wasm':'application/wasm','.json':'application/json','.md':'text/plain','.txt':'text/plain'}.get(Path(name).suffix,'application/octet-stream')
        policy=DENY_POLICY
        if name in ('worker.mjs','decoder_worker.mjs'):
            permitted=origin+'/mithi/'
            policy+=f"; script-src {permitted} 'wasm-unsafe-eval'; worker-src {permitted}; connect-src {permitted}"
        _respond(h,200,data,content_type=mime,policy=policy)
    finally:slots.release()
    return True
