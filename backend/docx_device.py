"""Verified DOCX parser/worker assets only; never receives a private document."""
import hashlib
import os
from pathlib import Path
from backend.table_device import snapshot, SAX_VENDOR, XLSX_PINS
from backend.tinyasr_assets import _open_asset, _identity, _request_origin, _respond, DENY_POLICY

ROOT=Path(__file__).resolve().parents[1]
WORKER=ROOT/'web/docx_device_worker.js'
WORKER_SHA='1ee8648a570af2d19d3816c9e018977e146e303d8e8987d3f9410b669c59dda9'
WORKER_BYTES=29322
PREFIX='/docx-device/2.0.1-1ee8648a570a-0e27a928cb68/'
URL=PREFIX+'worker.js'
LICENSE=PREFIX+'LICENSE.md'
# New generated-only text conversion suffix; exact original reader route stays unchanged.
TEXT_WORKER=ROOT/'web/text_docx_worker.js'
TEXT_PINS={TEXT_WORKER:(8259,'c16e16472b81644221fdfd28114014e698266e617f356e9f09567e59430597a6')}
TEXT_URL=PREFIX+'text-docx-3ecc51c98170.js'
TEXT_BUNDLE_BYTES=68436
TEXT_BUNDLE_SHA='3ecc51c981708dc42eaa676e3e6a43f0da848138dfc2a6e63abe78013ff7b47b'
# Separate closed literal search; existing reader and generated DOCX assets
# remain byte-identical. The pinned reader validates supported Word sources.
SEARCH_WORKER=ROOT/'web/document_search_worker.js'
SEARCH_PINS={SEARCH_WORKER:(7716,'7ef2b2b4c13570405130feb40d48ca7da7eec564202e3c64aae7d75a79655141')}
SEARCH_URL=PREFIX+'literal-search-fdf641004d15.js'
SEARCH_BUNDLE_BYTES=67893
SEARCH_BUNDLE_SHA='fdf641004d15c3716aac6ec924305669b84a8431840beb4bd02c79065453190f'
# Separate edit-copy suffix; no change to the existing reader or generators.
EDIT_WORKER=ROOT/'web/docx_paragraph_edit_worker.js'
EDIT_PINS={EDIT_WORKER:(17630,'1f6dda5a165461c24058a32a14a91f7e0d8ac9053a96a7ec1abd2c6e1ed0f140')}
EDIT_URL=PREFIX+'paragraph-edit-427a210ac440.js'
EDIT_BUNDLE_BYTES=77807
EDIT_BUNDLE_SHA='427a210ac4406f677ce5cd204ba0948976aad2ec3ec0419562e492f6d93e5724'
# A separate closed literal edit for already-supported styled body/table text.
LITERAL_EDIT_WORKER=ROOT/'web/docx_literal_edit_worker.js'
LITERAL_EDIT_PINS={LITERAL_EDIT_WORKER:(17258,'4bcaedd5139a7b64ec9801c845c78842afaa6fd96fee62c6a4033577845c0b2e')}
LITERAL_EDIT_URL=PREFIX+'literal-edit-79c20dd1ff7b.js'
LITERAL_EDIT_BUNDLE_BYTES=77435
LITERAL_EDIT_BUNDLE_SHA='79c20dd1ff7ba9e63849d24ff863f94180873fafaeb97d661a5dd6df28b9461a'
# Separate closed direct run formatting; earlier reader/edit routes unchanged.
DIRECT_FORMAT_WORKER=ROOT/'web/docx_direct_format_worker.js'
DIRECT_FORMAT_PINS={DIRECT_FORMAT_WORKER:(18713,'931710d7dd98b1c5cec5585ddaeebc3039ab4a621538cb0cfc612a2031a70d85')}
DIRECT_FORMAT_URL=PREFIX+'direct-format-b1ae85e7b972.js'
DIRECT_FORMAT_BUNDLE_BYTES=78890
DIRECT_FORMAT_BUNDLE_SHA='b1ae85e7b972e11c114e39a20e0a9372b284376dd6cfb232b3b81c17a01b4fca'
# Separate closed physical Word table cell value editor; earlier routes unchanged.
CELL_VALUE_WORKER=ROOT/'web/docx_cell_value_worker.js'
CELL_VALUE_PINS={CELL_VALUE_WORKER:(16136,'2bae58001c91d69f0a2d2da6c579f9e8b0e7debcb115b3398cd65b5462ddbe40')}
CELL_VALUE_URL=PREFIX+'cell-value-9088ef165347.js'
CELL_VALUE_BUNDLE_BYTES=76313
CELL_VALUE_BUNDLE_SHA='9088ef165347213e9948054e502027920b5461ea2e3d745f0751a9fdd1a85f84'




def handle(h):
    path=h.path.partition('?')[0]
    if not (path=='/docx-device' or path.startswith('/docx-device/')):return False
    if h.command not in ('GET','HEAD'):
        h.close_connection=True;_respond(h,405,b'Method not allowed.',extra=(('Allow','GET, HEAD'),));return True
    if (h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') is not None or
        h.headers.get_all('Content-Encoding') is not None):
        h.close_connection=True;_respond(h,400,b'DOCX reading does not receive files.');return True
    origin=_request_origin(h)
    if not origin and not getattr(h.server,'oxygen_unified',None) and not getattr(getattr(h.server,'accounts',None),'origin',None) and h.server.server_address[0]=='127.0.0.1':
        host=h.headers.get_all('Host')
        port=h.server.server_port
        allowed=[f'127.0.0.1:{port}',f'localhost:{port}'] if port!=80 else ['127.0.0.1','localhost']
        if host and len(host)==1 and host[0] in allowed:
            candidate='http://'+host[0]
            if h.headers.get_all('Origin') in (None,[candidate]) and h.headers.get_all('Sec-Fetch-Site') in (None,['same-origin'],['none']):origin=candidate
    if not origin:_respond(h,403,b'Open ChatTPG at its own address.');return True
    if h.path not in (URL,LICENSE,TEXT_URL,SEARCH_URL,EDIT_URL,LITERAL_EDIT_URL,DIRECT_FORMAT_URL,CELL_VALUE_URL):_respond(h,404,b'On-device DOCX reader unavailable.');return True
    try:
        opened,identity=_open_asset(WORKER,WORKER_BYTES)
        with opened as f:
            body=f.read(WORKER_BYTES+1)
            if len(body)!=WORKER_BYTES or hashlib.sha256(body).hexdigest()!=WORKER_SHA or _identity(os.fstat(f.fileno()))!=identity:raise ValueError('DOCX worker integrity mismatch.')
        notice=snapshot(SAX_VENDOR/'LICENSE.md',XLSX_PINS)
        if h.path in (URL,TEXT_URL,SEARCH_URL,EDIT_URL,LITERAL_EDIT_URL,DIRECT_FORMAT_URL,CELL_VALUE_URL):
            body=(b'/*\n'+notice+b'\n*/\nconst DeviceSaxParser=(()=>{const exports={};\n'
                  +snapshot(SAX_VENDOR/'index.min.js',XLSX_PINS)+b'\n;return exports.parser;})();\n'+body)
            if h.path==TEXT_URL:
                body+=b'\n;\n'+snapshot(TEXT_WORKER,TEXT_PINS)
                if len(body)!=TEXT_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=TEXT_BUNDLE_SHA:
                    raise ValueError('Text-to-DOCX bundle integrity mismatch.')
            if h.path==SEARCH_URL:
                body+=b'\n;\n'+snapshot(SEARCH_WORKER,SEARCH_PINS)
                if len(body)!=SEARCH_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=SEARCH_BUNDLE_SHA:
                    raise ValueError('Literal search bundle integrity mismatch.')
            if h.path==EDIT_URL:
                body+=b'\n;\n'+snapshot(EDIT_WORKER,EDIT_PINS)
                if len(body)!=EDIT_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=EDIT_BUNDLE_SHA:
                    raise ValueError('Word paragraph edit bundle integrity mismatch.')
            if h.path==LITERAL_EDIT_URL:
                body+=b'\n;\n'+snapshot(LITERAL_EDIT_WORKER,LITERAL_EDIT_PINS)
                if len(body)!=LITERAL_EDIT_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=LITERAL_EDIT_BUNDLE_SHA:
                    raise ValueError('Word literal edit bundle integrity mismatch.')
            if h.path==DIRECT_FORMAT_URL:
                body+=b'\n;\n'+snapshot(DIRECT_FORMAT_WORKER,DIRECT_FORMAT_PINS)
                if len(body)!=DIRECT_FORMAT_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=DIRECT_FORMAT_BUNDLE_SHA:
                    raise ValueError('Word direct format bundle integrity mismatch.')
            if h.path==CELL_VALUE_URL:
                body+=b'\n;\n'+snapshot(CELL_VALUE_WORKER,CELL_VALUE_PINS)
                if len(body)!=CELL_VALUE_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=CELL_VALUE_BUNDLE_SHA:
                    raise ValueError('Word cell value bundle integrity mismatch.')
            mime='text/javascript; charset=utf-8'
        else:
            body=notice;mime='text/plain; charset=utf-8'
        _respond(h,200,body,content_type=mime,
                 policy=DENY_POLICY+"; script-src 'none'; worker-src 'none'; connect-src 'none'",
                 immutable=True)
    except (OSError,ValueError):_respond(h,503,b'On-device DOCX worker failed integrity check.')
    return True
