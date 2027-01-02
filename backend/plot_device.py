"""Immutable closed on-device polynomial plot assets; never receives a query."""
import hashlib
import os
import re
import unicodedata
from pathlib import Path
from backend.tinyasr_assets import _open_asset,_identity,_request_origin,_respond,DENY_POLICY

ROOT=Path(__file__).resolve().parents[1]
CORE=ROOT/"web/polynomial_plot_core.js"
WORKER=ROOT/"web/polynomial_plot_worker.js"
PINS={CORE:(8216,"ce963ca73e4babdb40d9e90885f38ff66a432878368eb4c91dc0adfc09037f28"),
      WORKER:(628,"fc48df266bed025efae4631ec3fba0f17d84c3188341e24745a613613313a80f")}
CORE_URL="/plot-device/core-ce963ca73e4b.js"
WORKER_URL="/plot-device/worker-f9202018548f.js"
BUNDLE_BYTES=8847
BUNDLE_SHA="f9202018548fae8d78dcb14e96b981a10f770743be41f4adec6670e3c316e242"

def matches(message):
    """Refusal-only ordinary fallback recognition; no backend calculation."""
    if type(message) is not str:return False
    prefix=" ".join(message.lstrip()[:181].split())
    for replacement in (""," "):
        text="".join(replacement if unicodedata.category(c)[0]=="C" else c for c in prefix).strip()
        if re.match(r"^plot +y(?: *=|$)",text,re.ASCII|re.IGNORECASE) or text.startswith("வரைபடம் வரையவும்:"):
            return True
    return False

def snapshot(path):
    size,digest=PINS[path]
    opened,identity=_open_asset(path,size)
    with opened as f:
        body=f.read(size+1)
        if len(body)!=size or hashlib.sha256(body).hexdigest()!=digest or _identity(os.fstat(f.fileno()))!=identity:
            raise ValueError("Polynomial plot asset integrity mismatch.")
        return body

def handle(h):
    path=h.path.partition("?")[0]
    if not (path=="/plot-device" or path.startswith("/plot-device/")):return False
    if h.command not in ("GET","HEAD"):
        h.close_connection=True;_respond(h,405,b"Method not allowed.",extra=(("Allow","GET, HEAD"),));return True
    if h.headers.get_all("Content-Length") not in (None,["0"]) or h.headers.get_all("Transfer-Encoding") is not None or h.headers.get_all("Content-Encoding") is not None:
        h.close_connection=True;_respond(h,400,b"Plot assets do not receive user queries.");return True
    origin=_request_origin(h)
    if not origin and not getattr(h.server,"oxygen_unified",None) and not getattr(getattr(h.server,"accounts",None),"origin",None) and h.server.server_address[0]=="127.0.0.1":
        host=h.headers.get_all("Host");port=h.server.server_port
        allowed=[f"127.0.0.1:{port}",f"localhost:{port}"] if port!=80 else ["127.0.0.1","localhost"]
        if host and len(host)==1 and host[0] in allowed:
            candidate="http://"+host[0]
            if h.headers.get_all("Origin") in (None,[candidate]) and h.headers.get_all("Sec-Fetch-Site") in (None,["same-origin"],["none"]):origin=candidate
    if not origin:_respond(h,403,b"Open ChatTPG at its own address.");return True
    if h.path not in (CORE_URL,WORKER_URL):_respond(h,404,b"On-device plot unavailable.");return True
    try:
        body=snapshot(CORE)
        if h.path==WORKER_URL:
            body+=b"\n;\n"+snapshot(WORKER)
            if len(body)!=BUNDLE_BYTES or hashlib.sha256(body).hexdigest()!=BUNDLE_SHA:raise ValueError("Plot worker bundle integrity mismatch.")
    except (OSError,ValueError):
        _respond(h,503,b"On-device plot unavailable.");return True
    _respond(h,200,body,content_type="text/javascript; charset=utf-8",immutable=True,
             policy=DENY_POLICY+"; script-src 'none'; connect-src 'none'; worker-src 'none'")
    return True
