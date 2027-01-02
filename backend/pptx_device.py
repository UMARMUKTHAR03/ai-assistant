"""Verified PPTX parser/worker assets only; never receives a private document."""
import hashlib
import os
from pathlib import Path
from backend.table_device import snapshot, SAX_VENDOR, XLSX_PINS
from backend.tinyasr_assets import _open_asset, _identity, _request_origin, _respond, DENY_POLICY

ROOT=Path(__file__).resolve().parents[1]
WORKER=ROOT/'web/pptx_device_worker.js'
WORKER_SHA='86f69f710ab6b6e20803bc6f0e8c9eff81386014d34b829dad90bff4ae7b5a51'
WORKER_BYTES=38838
PREFIX='/pptx-device/2.0.1-86f69f710ab6-0e27a928cb68/'
URL=PREFIX+'worker.js'
LICENSE=PREFIX+'LICENSE.md'
# Fixed generated-only outline suffix: original reader response unchanged.
OUTLINE_WORKER=ROOT/'web/outline_pptx_worker.js'
OUTLINE_PINS={OUTLINE_WORKER:(13811,'9437b679c9d67ed7aed420a8afe3dcbaf1b3e3c021f7112f7a1209487a4676de')}
OUTLINE_URL=PREFIX+'outline-pptx-dee77612eef1.js'
OUTLINE_BUNDLE_BYTES=83504
OUTLINE_BUNDLE_SHA='dee77612eef1d3ea1a717e49ffd659ee9afc01517f3e91bb5dda793fa7b5c048'

# Closed addressed text-shape edit; prior reader and outline bytes unchanged.
LITERAL_WORKER=ROOT/'web/pptx_literal_edit_worker.js'
LITERAL_PINS={LITERAL_WORKER:(11948,'08949cc0329c5cc94199dfdfdba06f5c91840db902d01ab8806022c4ea66af3d')}
LITERAL_URL=PREFIX+'literal-edit-64db8806e243.js'
LITERAL_BUNDLE_BYTES=81641
LITERAL_BUNDLE_SHA='64db8806e243e3f0024c201ad91e29879c1e50039931fb3e8fda6ee2c30af2d0'

# Closed exact existing simple slide table-cell value copy.
CELL_WORKER=ROOT/'web/pptx_cell_value_worker.js'
CELL_PINS={CELL_WORKER:(12359,'2ae635b0616642af7139745d6def088e90105bbc2381cd08e6a569c2454ee2ce')}
CELL_URL=PREFIX+'cell-value-efa5f7c2130e.js'
CELL_BUNDLE_BYTES=82052
CELL_BUNDLE_SHA='efa5f7c2130ec100b85de9564f6469202b91df767d04e2209382d0a05e60bfac'


def handle(h):
    path=h.path.partition('?')[0]
    if not (path=='/pptx-device' or path.startswith('/pptx-device/')):return False
    if h.command not in ('GET','HEAD'):
        h.close_connection=True;_respond(h,405,b'Method not allowed.',extra=(('Allow','GET, HEAD'),));return True
    if (h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') is not None or
        h.headers.get_all('Content-Encoding') is not None):
        h.close_connection=True;_respond(h,400,b'PPTX reading does not receive files.');return True
    origin=_request_origin(h)
    if not origin and not getattr(h.server,'oxygen_unified',None) and not getattr(getattr(h.server,'accounts',None),'origin',None) and h.server.server_address[0]=='127.0.0.1':
        host=h.headers.get_all('Host')
        port=h.server.server_port
        allowed=[f'127.0.0.1:{port}',f'localhost:{port}'] if port!=80 else ['127.0.0.1','localhost']
        if host and len(host)==1 and host[0] in allowed:
            candidate='http://'+host[0]
            if h.headers.get_all('Origin') in (None,[candidate]) and h.headers.get_all('Sec-Fetch-Site') in (None,['same-origin'],['none']):origin=candidate
    if not origin:_respond(h,403,b'Open ChatTPG at its own address.');return True
    if h.path not in (URL,LICENSE,OUTLINE_URL,LITERAL_URL,CELL_URL):_respond(h,404,b'On-device PPTX reader unavailable.');return True
    try:
        opened,identity=_open_asset(WORKER,WORKER_BYTES)
        with opened as f:
            body=f.read(WORKER_BYTES+1)
            if len(body)!=WORKER_BYTES or hashlib.sha256(body).hexdigest()!=WORKER_SHA or _identity(os.fstat(f.fileno()))!=identity:raise ValueError('PPTX worker integrity mismatch.')
        notice=snapshot(SAX_VENDOR/'LICENSE.md',XLSX_PINS)
        if h.path in (URL,OUTLINE_URL,LITERAL_URL,CELL_URL):
            body=(b'/*\n'+notice+b'\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n'
                  +snapshot(SAX_VENDOR/'index.min.js',XLSX_PINS)+b'\n;return exports.parser;})();\n'+body)
            if h.path==OUTLINE_URL:
                body+=b'\n;\n'+snapshot(OUTLINE_WORKER,OUTLINE_PINS)
                if len(body)!=OUTLINE_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=OUTLINE_BUNDLE_SHA:
                    raise ValueError('Outline-to-PPTX bundle integrity mismatch.')
            elif h.path==LITERAL_URL:
                body+=b'\n;\n'+snapshot(LITERAL_WORKER,LITERAL_PINS)
                if len(body)!=LITERAL_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=LITERAL_BUNDLE_SHA:
                    raise ValueError('Presentation literal edit bundle integrity mismatch.')
            elif h.path==CELL_URL:
                body+=b'\n;\n'+snapshot(CELL_WORKER,CELL_PINS)
                if len(body)!=CELL_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=CELL_BUNDLE_SHA:
                    raise ValueError('Presentation table cell edit bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        else:
            body=notice;mime='text/plain; charset=utf-8'
        _respond(h,200,body,content_type=mime,
                 policy=DENY_POLICY+"; script-src 'none'; worker-src 'none'; connect-src 'none'",
                 immutable=True)
    except (OSError,ValueError):_respond(h,503,b'On-device PPTX worker failed integrity check.')
    return True
