"""Pinned public CSV parser + numeric worker; never receives a table body."""
import hashlib
import os
from pathlib import Path
from backend.tinyasr_assets import _open_asset, _identity, _request_origin, _respond, DENY_POLICY

ROOT=Path(__file__).resolve().parents[1]
WORKER=ROOT/'web/table_device_worker.js'
VENDOR=ROOT/'web/vendor/papaparse-5.7.2'
PINS={
    WORKER:(8053,'bb2ef4d47e2dad08b832062450d7095406d6d88ece01e63e86af6d1d02c92283'),
    VENDOR/'papaparse.min.js':(19025,'d2009fd09efaec312e3174c4b6c91ea9b6bf7896cab171de79794d535cb1910a'),
    VENDOR/'LICENSE':(1079,'99aa68e4b42758b09828a46515f70369e5463458ab7a990189f641af2b8d9b4e'),
}
PREFIX='/table-device/5.7.2-bb2ef4d47e2d-d2009fd09efa/'
URL=PREFIX+'worker.js'

def snapshot(path):
    size,digest=PINS[path]
    opened,identity=_open_asset(path,size)
    with opened as f:
        body=f.read(size+1)
        if len(body)!=size or hashlib.sha256(body).hexdigest()!=digest or _identity(os.fstat(f.fileno()))!=identity:
            raise ValueError('Table tool integrity mismatch.')
    return body


def handle(h):
    path=h.path.partition('?')[0]
    if not (path=='/table-device' or path.startswith('/table-device/')):return False
    if h.command not in ('GET','HEAD'):
        h.close_connection=True;_respond(h,405,b'Method not allowed.',extra=(('Allow','GET, HEAD'),));return True
    if (h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') is not None or
        h.headers.get_all('Content-Encoding') is not None):
        h.close_connection=True;_respond(h,400,b'Table tools do not receive tables.');return True
    origin=_request_origin(h)
    if not origin and not getattr(h.server,'oxygen_unified',None) and not getattr(getattr(h.server,'accounts',None),'origin',None) and h.server.server_address[0]=='127.0.0.1':
        host=h.headers.get_all('Host')
        port=h.server.server_port
        allowed=[f'127.0.0.1:{port}',f'localhost:{port}'] if port!=80 else ['127.0.0.1','localhost']
        if host and len(host)==1 and host[0] in allowed:
            candidate='http://'+host[0]
            if h.headers.get_all('Origin') in (None,[candidate]) and h.headers.get_all('Sec-Fetch-Site') in (None,['same-origin'],['none']):origin=candidate
    if not origin:_respond(h,403,b'Open ChatTPG at its own address.');return True
    if h.path not in (URL,PREFIX+'LICENSE'):
        _respond(h,404,b'On-device table tool unavailable.');return True
    try:
        license=snapshot(VENDOR/'LICENSE')
        if h.path==URL:
            # One classic worker response, verified code + full notice. No
            # imports/CDN, network, subordinate workers or dynamic execution.
            body=b'/*\n'+license+b'\n*/\n'+snapshot(VENDOR/'papaparse.min.js')+b'\n;\n'+snapshot(WORKER)
            mime='text/javascript; charset=utf-8'
        else:body=license;mime='text/plain; charset=utf-8'
        _respond(h,200,body,content_type=mime,
                 policy=DENY_POLICY+"; script-src 'none'; worker-src 'none'; connect-src 'none'",
                 immutable=True)
    except (OSError,ValueError):_respond(h,503,b'On-device table worker failed integrity check.')
    return True
