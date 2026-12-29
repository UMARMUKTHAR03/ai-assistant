"""Account-bound explicit local image conversion, direct private download."""
import os
import re
from threading import BoundedSemaphore
from time import monotonic

from backend import local_image_tools as image, storage
from backend.local_images import loopback_origin
from backend.providers import local_text_byok_enabled

# At most one upload body/conversion in flight, separate from text inference.
UPLOAD_SLOT=BoundedSemaphore(1)

def public_reviewed(h):
    return bool(getattr(h,"hosted_public_personal_byok",False)
        and getattr(getattr(h.server,"hosted_verified_text_api",None),"public_personal",False) is True
        and os.getenv("CHATTPG_PUBLIC_LOCAL_IMAGE_TOOLS_REVIEWED")=="1")

def handle(h):
    h.close_connection=True
    accounts=getattr(h.server,"accounts",None)
    session=getattr(h,"session_id",None);owner=getattr(h,"owner",None)
    unified=getattr(h.server,"oxygen_unified",None)
    local=local_text_byok_enabled(h.server)
    hosted_owner=getattr(h,"hosted_owner_router_key",False) is True
    public=public_reviewed(h)
    gate=getattr(h.server,"hosted_personal_api",None) if hosted_owner else getattr(h.server,"hosted_verified_text_api",None)
    project=getattr(getattr(unified,"signup_exchange",None),"project",None)
    email=getattr(h,"hosted_owner_router_email",None) if hosted_owner else getattr(h,"hosted_verified_text_email",None)
    def current():
        if not accounts or not session or not owner:return False
        if unified:
            if not (project and storage.production_ready() and gate and (hosted_owner or public and public_reviewed(h))):
                return False
            if hosted_owner:
                if getattr(h.server,"hosted_personal_api",None) is not gate or not gate.authorized(h,unified,email):return False
            elif getattr(h.server,"hosted_verified_text_api",None) is not gate or not gate.authorized(h,unified):return False
            return accounts.session_current(session,owner,project,email)
        return bool(local and local_text_byok_enabled(h.server) and accounts.session_current(session,owner))
    origin=h.headers.get_all("Origin",[])
    if (not current() or len(origin)!=1 or (origin!=[unified.origin] if unified else not loopback_origin(origin[0]))
        or h.headers.get_all("X-Oxygen-Workspace-Context") is None or h.headers.get_all("Sec-Fetch-Site") not in (None,["same-origin"])):
        return h._json(403,{"error":"Private local image conversion unavailable for this sign-in."})
    try:
        lengths=h.headers.get_all("Content-Length",[])
        targets=h.headers.get_all("X-Oxygen-Image-Target",[])
        width=h.headers.get_all("X-Oxygen-Image-Width",[])
        height=h.headers.get_all("X-Oxygen-Image-Height",[])
        if (h.headers.get_all("Content-Type")!=["application/octet-stream"]
                or h.headers.get_all("X-Oxygen-Image-Consent")!=["1"]
                or h.headers.get_all("Transfer-Encoding") or h.headers.get_all("Content-Encoding")
                or len(lengths)!=1 or not re.fullmatch(r"[1-9][0-9]{0,7}",lengths[0])
                or len(targets)!=1 or targets[0] not in image.FORMATS
                or any(len(v)!=1 or not re.fullmatch(r"[1-9][0-9]{0,3}",v[0]) or int(v[0])>image.MAX_OUTPUT_SIDE for v in (width,height))):
            return h._json(400,{"error":"Choose one image, output format and dimensions; explicitly approve private conversion."})
        size=int(lengths[0])
        if size>image.MAX_INPUT_BYTES:
            return h._json(413,{"error":"Select a single image under 8 MiB."})
        if not accounts.allow("local-image-convert:"+owner,4) or not UPLOAD_SLOT.acquire(False):
            return h._json(429,{"error":"Private image conversion is busy or rate limited. Try again shortly."})
        try:
            raw=bytearray()
            deadline=monotonic()+12
            while len(raw)<size:
                remain=deadline-monotonic()
                if remain<=0 or not current():
                    return h._json(409,{"error":"Upload interrupted or sign-in changed."})
                h.connection.settimeout(remain)
                part=h.rfile.read1(min(size-len(raw),65536))
                if not part:return
                raw.extend(part)
            def cancelled():return not current() or h._client_disconnected()
            if not current():return h._json(409,{"error":"Sign-in changed; no output delivered."})
            if h._client_disconnected():return
            filename,mime,converted=image.convert_image(bytes(raw),target=targets[0],max_width=int(width[0]),max_height=int(height[0]),cancelled=cancelled)
            if not current():return h._json(409,{"error":"Sign-in changed; no output delivered."})
            if h._client_disconnected():return
            # Immediate private binary response; no storage, remote requests or
            # original filename/metadata in output, no provider credentials.
            h.send_response(200)
            h.send_header("Content-Type",mime)
            h.send_header("Content-Length",str(len(converted)))
            h.send_header("Content-Disposition",f'attachment; filename="{filename}"')
            h.send_header("X-Content-Type-Options","nosniff")
            h.send_header("Content-Security-Policy","default-src 'none'; sandbox")
            h.send_header("Cache-Control","no-store")
            h.send_header("Referrer-Policy","no-referrer")
            h.end_headers()
            h.wfile.write(converted)
        finally:UPLOAD_SLOT.release()
    except image.ImageToolError as exc:
        if not current():return h._json(409,{"error":"Sign-in changed; no output delivered."})
        return h._json(400,{"error":str(exc)})
    except (OSError,ValueError):
        return
