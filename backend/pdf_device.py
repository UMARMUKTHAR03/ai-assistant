"""Pinned, public text-extraction code only; never accepts a document body."""
import hashlib
import json
import os
from pathlib import Path
from threading import BoundedSemaphore
from backend.tinyasr_assets import _open_asset, _identity, _request_origin, _respond, DENY_POLICY

ROOT=Path(__file__).resolve().parents[1]
LOCK_BYTES=(ROOT/'backend/pdf_device.lock.json').read_bytes()
LOCK=json.loads(LOCK_BYTES)
PACK=ROOT/'web/pdf-device-assets'
WORKER=ROOT/'web/pdf_device_worker.mjs'
# Versioned exact URL for immutable code; update this revision with worker source.
WORKER_SHA='5fe8d736c550cc8b427b96464a6c7a1f6aa999f971c132e22c0d7fa8381f5d4e'
WORKER_BYTES=8006
REVISION='6.5.438-5fe8d736c550-cae1f57642f8'
PREFIX='/pdf-device/'+REVISION+'/'
# Separate whole-document literal page result controller. The existing
# extraction controller, PDF.js modules, resource pack and policy stay exact.
SEARCH_WORKER=ROOT/'web/pdf_literal_search_worker.mjs'
SEARCH_SHA='09509b12864118d9219645d923c13d0c408fd8012cb8d90d9859f1d10b90daf5'
SEARCH_BYTES=10882
SEARCH_NAME='literal-search-09509b128641.mjs'
SEARCH_URL=PREFIX+SEARCH_NAME
SLOTS=BoundedSemaphore(2)


def available():
    try:
        opened,identity=_open_asset(PACK/'.verified',65)
        with opened as marker:
            return marker.read(66)==(hashlib.sha256(LOCK_BYTES).hexdigest()+'\n').encode('ascii') and _identity(os.fstat(marker.fileno()))==identity
    except (OSError,ValueError):
        return False


def snapshot(name):
    meta=LOCK['resource_bundle'] if name=='resources.bin' else LOCK['files'][name]
    opened,identity=_open_asset(PACK/name,meta['bytes'])
    with opened as file:
        body=file.read(meta['bytes']+1)
        if (len(body)!=meta['bytes'] or hashlib.sha256(body).hexdigest()!=meta['sha256'] or
            _identity(os.fstat(file.fileno()))!=identity):raise ValueError('PDF.js asset integrity mismatch.')
    return body


def handle(h):
    path=h.path.partition('?')[0]
    if not (path=='/pdf-device' or path.startswith('/pdf-device/')):return False
    if h.command not in ('GET','HEAD'):
        h.close_connection=True;_respond(h,405,b'Method not allowed.',extra=(('Allow','GET, HEAD'),));return True
    if (h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') is not None or
        h.headers.get_all('Content-Encoding') is not None):
        h.close_connection=True;_respond(h,400,b'PDF tools do not receive documents.');return True
    origin=_request_origin(h)
    # Local Accounts may be opened on the exact loopback server without a
    # configured BOT_ORIGIN. Do not widen this fallback to LAN/public binds.
    if not origin and not getattr(h.server,'oxygen_unified',None) and not getattr(getattr(h.server,'accounts',None),'origin',None) and h.server.server_address[0]=='127.0.0.1':
        host=h.headers.get_all('Host')
        port=h.server.server_port
        allowed=[f'127.0.0.1:{port}',f'localhost:{port}'] if port!=80 else ['127.0.0.1','localhost']
        if host and len(host)==1 and host[0] in allowed:
            candidate='http://'+host[0]
            if h.headers.get_all('Origin') in (None,[candidate]) and h.headers.get_all('Sec-Fetch-Site') in (None,['same-origin'],['none']):origin=candidate
    if not origin:_respond(h,403,b'Open ChatTPG at its own address.');return True
    if h.path!=path or not path.startswith(PREFIX) or not available():
        _respond(h,404,b'On-device PDF tools unavailable.');return True
    name=path[len(PREFIX):]
    if name not in ('extract-worker.mjs',SEARCH_NAME,'pdf.min.mjs','pdf.worker.min.mjs','resources.bin') and not (name in LOCK['files'] and 'LICENSE' in name):
        _respond(h,404,b'On-device PDF asset unavailable.');return True
    if not SLOTS.acquire(False):
        _respond(h,429,b'PDF asset delivery busy. Try again.',extra=(('Retry-After','1'),));return True
    try:
        policy=DENY_POLICY;asset=origin+PREFIX
        if name in ('extract-worker.mjs',SEARCH_NAME):
            worker,limit,digest=(WORKER,WORKER_BYTES,WORKER_SHA) if name=='extract-worker.mjs' else (SEARCH_WORKER,SEARCH_BYTES,SEARCH_SHA)
            opened,identity=_open_asset(worker,limit)
            with opened as file:
                body=file.read(limit+1)
                if len(body)!=limit or hashlib.sha256(body).hexdigest()!=digest or _identity(os.fstat(file.fileno()))!=identity:raise ValueError('PDF controller integrity mismatch.')
            # Only fixed, versioned modules may be imported. WebKit also
            # applies worker-src to module dependencies. No wider app CSP.
            modules=asset+'pdf.min.mjs '+asset+'pdf.worker.min.mjs'
            policy+=f'; script-src {modules}; worker-src {modules}; connect-src {asset}resources.bin'
        else:
            body=snapshot(name)
            if name=='pdf.worker.min.mjs':
                policy+=f"; script-src 'none'; worker-src 'none'; connect-src 'none'"
        mime=('text/javascript; charset=utf-8' if name.endswith('.mjs') else 'text/plain; charset=utf-8' if 'LICENSE' in name else 'application/octet-stream')
        # Only public third-party code and fonts receive cacheable URLs;
        # no file, text, or workspace response ever uses this handler.
        _respond(h,200,body,content_type=mime,policy=policy,immutable=True)
    except (KeyError,OSError,ValueError):_respond(h,503,b'On-device PDF asset failed integrity check.')
    finally:SLOTS.release()
    return True
