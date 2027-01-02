"""Exact public native image-worker code only: never receives an image body."""
import hashlib
import os
from pathlib import Path
from backend.tinyasr_assets import _open_asset, _identity, _request_origin, _respond, DENY_POLICY

ROOT=Path(__file__).resolve().parents[1]
WORKER=ROOT/'web/image_device_worker.js'
WORKER_SHA='cc2de4624278c6ec1d643e9f9737b94daa1109f011e1c6e88dc31667cb047cb9'
WORKER_BYTES=12946
PREFIX='/image-device/cc2de4624278/'
URL=PREFIX+'worker.js'
# Separate generated-only PDF endpoint: the original editor's exact bytes,
# URL and integrity check remain unchanged. Both components are verified.
PDF_SUFFIX=ROOT/'web/image_pdf_worker.js'
PDF_SUFFIX_SHA='1657078dea407c9ec50dc45c6bca1bbf6a30bca6ad769544365b906f6aa68a99'
PDF_SUFFIX_BYTES=9320
PDF_URL=PREFIX+'compose-1657078dea40.js'

# Separate exact canonical image-PDF page selection. Old editor and writer pins unchanged.
PAGES_SUFFIX=ROOT/'web/image_pdf_pages_worker.js'
PAGES_SUFFIX_BYTES=12143
PAGES_SUFFIX_SHA='8cd9cfd21a66500003bc71329f21b4d4fc2c032147cf1907bfd93699abdb51f5'
PAGES_BUNDLE_BYTES=25092
PAGES_BUNDLE_SHA='fa160215967732f7cce6dd88cf00161cce3bc06cc9ebdfbeb608513e0fbf1605'
PAGES_URL=PREFIX+'pages-fa1602159677.js'

# Separate exact embedded JPEG copy. Old editor/composition/page-selection pins unchanged.
JPEGS_SUFFIX=ROOT/'web/image_pdf_jpegs_worker.js'
JPEGS_SUFFIX_BYTES=11978
JPEGS_SUFFIX_SHA='bbeb20709429c7013e64136742f61a2c2b211c75dcd1b56ab0fe65a406c1b08c'
JPEGS_BUNDLE_BYTES=24927
JPEGS_BUNDLE_SHA='9e41ca3ef18e999cb18d9cf43178566065f2b210cb596498387e3306012612fa'
JPEGS_URL=PREFIX+'jpegs-9e41ca3ef18e.js'



def handle(h):
    path=h.path.partition('?')[0]
    if not (path=='/image-device' or path.startswith('/image-device/')):return False
    if h.command not in ('GET','HEAD'):
        h.close_connection=True;_respond(h,405,b'Method not allowed.',extra=(('Allow','GET, HEAD'),));return True
    if (h.headers.get_all('Content-Length') not in (None,['0']) or h.headers.get_all('Transfer-Encoding') is not None or
        h.headers.get_all('Content-Encoding') is not None):
        h.close_connection=True;_respond(h,400,b'Image tools do not receive images.');return True
    origin=_request_origin(h)
    if not origin and not getattr(h.server,'oxygen_unified',None) and not getattr(getattr(h.server,'accounts',None),'origin',None) and h.server.server_address[0]=='127.0.0.1':
        host=h.headers.get_all('Host')
        port=h.server.server_port
        allowed=[f'127.0.0.1:{port}',f'localhost:{port}'] if port!=80 else ['127.0.0.1','localhost']
        if host and len(host)==1 and host[0] in allowed:
            candidate='http://'+host[0]
            if h.headers.get_all('Origin') in (None,[candidate]) and h.headers.get_all('Sec-Fetch-Site') in (None,['same-origin'],['none']):origin=candidate
    if not origin:_respond(h,403,b'Open ChatTPG at its own address.');return True
    if h.path not in (URL,PDF_URL,PAGES_URL,JPEGS_URL):_respond(h,404,b'On-device image tool unavailable.');return True
    try:
        opened,identity=_open_asset(WORKER,WORKER_BYTES)
        with opened as f:
            body=f.read(WORKER_BYTES+1)
            if len(body)!=WORKER_BYTES or hashlib.sha256(body).hexdigest()!=WORKER_SHA or _identity(os.fstat(f.fileno()))!=identity:raise ValueError('Image worker integrity mismatch.')
        if h.path==PDF_URL:
            opened,identity=_open_asset(PDF_SUFFIX,PDF_SUFFIX_BYTES)
            with opened as f:
                suffix=f.read(PDF_SUFFIX_BYTES+1)
                if len(suffix)!=PDF_SUFFIX_BYTES or hashlib.sha256(suffix).hexdigest()!=PDF_SUFFIX_SHA or _identity(os.fstat(f.fileno()))!=identity:raise ValueError('PDF composition worker integrity mismatch.')
            body+=b'\n;\n'+suffix
        elif h.path==PAGES_URL:
            opened,identity=_open_asset(PAGES_SUFFIX,PAGES_SUFFIX_BYTES)
            with opened as f:
                suffix=f.read(PAGES_SUFFIX_BYTES+1)
                if len(suffix)!=PAGES_SUFFIX_BYTES or hashlib.sha256(suffix).hexdigest()!=PAGES_SUFFIX_SHA or _identity(os.fstat(f.fileno()))!=identity:raise ValueError('Image-PDF page worker integrity mismatch.')
            body+=b'\n;\n'+suffix
            if len(body)!=PAGES_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=PAGES_BUNDLE_SHA:raise ValueError('Image-PDF page bundle integrity mismatch.')
        elif h.path==JPEGS_URL:
            opened,identity=_open_asset(JPEGS_SUFFIX,JPEGS_SUFFIX_BYTES)
            with opened as f:
                suffix=f.read(JPEGS_SUFFIX_BYTES+1)
                if len(suffix)!=JPEGS_SUFFIX_BYTES or hashlib.sha256(suffix).hexdigest()!=JPEGS_SUFFIX_SHA or _identity(os.fstat(f.fileno()))!=identity:raise ValueError('Image-PDF JPEG worker integrity mismatch.')
            body+=b'\n;\n'+suffix
            if len(body)!=JPEGS_BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=JPEGS_BUNDLE_SHA:raise ValueError('Image-PDF JPEG bundle integrity mismatch.')
        _respond(h,200,body,content_type='text/javascript; charset=utf-8',
                 policy=DENY_POLICY+"; script-src 'none'; worker-src 'none'; connect-src 'none'",
                 immutable=True)
    except (OSError,ValueError):_respond(h,503,b'On-device image worker failed integrity check.')
    return True
