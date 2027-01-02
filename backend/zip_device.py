"""Integrity-pinned public generated-only ZIP worker; never receives files."""
import hashlib
import os
from pathlib import Path

from backend.tinyasr_assets import _open_asset, _identity, _request_origin, _respond, DENY_POLICY

ROOT=Path(__file__).resolve().parents[1]
WORKER=ROOT/"web/zip_pack_worker.js"
WORKER_SHA="cebf8dabc207a808ae406549d25ba1125121c01f3ad4bab67b88d6416c208886"
WORKER_BYTES=8618
PREFIX="/zip-device/cebf8dabc207/"
URL=PREFIX+"pack.js"


def handle(h):
    path=h.path.partition("?")[0]
    if not (path=="/zip-device" or path.startswith("/zip-device/")):
        return False
    if h.command not in ("GET","HEAD"):
        h.close_connection=True
        _respond(h,405,b"Method not allowed.",extra=(("Allow","GET, HEAD"),))
        return True
    if (h.headers.get_all("Content-Length") not in (None,["0"]) or
            h.headers.get_all("Transfer-Encoding") is not None or
            h.headers.get_all("Content-Encoding") is not None):
        h.close_connection=True
        _respond(h,400,b"ZIP packaging does not receive files.")
        return True
    origin=_request_origin(h)
    # Same existing narrowly scoped loopback-only asset policy as the
    # private image/table workers; no host, forwarding or account widening.
    if not origin and not getattr(h.server,"oxygen_unified",None) and not getattr(getattr(h.server,"accounts",None),"origin",None) and h.server.server_address[0]=="127.0.0.1":
        host=h.headers.get_all("Host");port=h.server.server_port
        allowed=[f"127.0.0.1:{port}",f"localhost:{port}"] if port!=80 else ["127.0.0.1","localhost"]
        if host and len(host)==1 and host[0] in allowed:
            candidate="http://"+host[0]
            if h.headers.get_all("Origin") in (None,[candidate]) and h.headers.get_all("Sec-Fetch-Site") in (None,["same-origin"],["none"]):
                origin=candidate
    if not origin:
        _respond(h,403,b"Open ChatTPG at its own address.")
        return True
    if h.path!=URL:
        _respond(h,404,b"On-device ZIP packaging unavailable.")
        return True
    try:
        opened,identity=_open_asset(WORKER,WORKER_BYTES)
        with opened as f:
            body=f.read(WORKER_BYTES+1)
            if len(body)!=WORKER_BYTES or hashlib.sha256(body).hexdigest()!=WORKER_SHA or _identity(os.fstat(f.fileno()))!=identity:
                raise ValueError("ZIP worker integrity mismatch.")
        _respond(h,200,body,content_type="text/javascript; charset=utf-8",
                 policy=DENY_POLICY+"; script-src 'none'; worker-src 'none'; connect-src 'none'",immutable=True)
    except (OSError,ValueError):
        _respond(h,503,b"On-device ZIP worker failed integrity check.")
    return True
