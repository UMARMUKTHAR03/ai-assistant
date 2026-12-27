"""Pure, bounded generated-raster validation; no network or credential access.

Future explicitly authorized cloud routes must bound their streams before
calling this parser. No paid transport is enabled here.
"""
import base64
import io
import json
from PIL import Image, ImageOps, UnidentifiedImageError

MAX_RASTER_BYTES = 8 * 1024 * 1024
MAX_B64_BYTES = 4 * ((MAX_RASTER_BYTES + 2) // 3)
MAX_JSON_BYTES = MAX_B64_BYTES + 64 * 1024
MAX_SIDE = 2048


class RasterRejected(ValueError):
    pass


def _check(cancelled):
    if cancelled is not None and cancelled():
        raise RasterRejected("Image generation cancelled.")


def _dimensions(image):
    if not (1 <= image.width <= MAX_SIDE and 1 <= image.height <= MAX_SIDE and
            image.width * image.height <= MAX_SIDE ** 2 and getattr(image,"n_frames",1)==1
            and image.format in ("PNG","JPEG")):
        raise ValueError


def normalized_png(raw, *, declared_mime=None, cancelled=None):
    """Fully decode a single bounded PNG/JPEG, then re-encode clean pixels."""
    _check(cancelled)
    try:
        if type(raw) is not bytes or not 0 < len(raw) <= MAX_RASTER_BYTES:
            raise ValueError
        valid_formats = ("PNG", "JPEG")
        with Image.open(io.BytesIO(raw), formats=valid_formats) as probe:
            _dimensions(probe)
            if declared_mime is not None and declared_mime != Image.MIME.get(probe.format):
                raise ValueError
            probe.verify()
        _check(cancelled)
        with Image.open(io.BytesIO(raw), formats=valid_formats) as source:
            _dimensions(source)
            source.load()  # detect truncated/corrupt data, not just the header
            source = ImageOps.exif_transpose(source)
            mode = "RGBA" if "A" in source.getbands() or "transparency" in source.info else "RGB"
            pixels = source.convert(mode)
            # Construct a clean image from decoded pixels rather than saving
            # provider metadata, original compressed bytes or trailing data.
            clean = Image.frombytes(mode,pixels.size,pixels.tobytes())
            _check(cancelled)
            output = io.BytesIO()
            clean.save(output,format="PNG")
        result = output.getvalue()
        if not 0 < len(result) <= MAX_RASTER_BYTES:
            raise ValueError
        _check(cancelled)
        return result
    except RasterRejected:
        raise
    except (ValueError,TypeError,OSError,SyntaxError,AttributeError,RuntimeError,MemoryError,Image.DecompressionBombError,UnidentifiedImageError):
        raise RasterRejected("Image result was invalid or exceeded safe raster limits.") from None


def _unique_pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result: raise ValueError
        result[key]=value
    return result


def parse_provider_image(body, provider, *, cancelled=None):
    """Legacy response-envelope parser retained for synthetic migration QA only.

    A caller must limit response bytes while streaming, reject non-JSON or
    redirected responses, and use only reviewed official HTTPS endpoints.
    This helper does not accept a URL and cannot perform a request.
    """
    _check(cancelled)
    try:
        if type(body) is not bytes or not 0 < len(body) <= MAX_JSON_BYTES:
            raise ValueError
        payload=json.loads(body,object_pairs_hook=_unique_pairs)
        if (not isinstance(payload,dict) or payload.get("error") is not None
                or payload.get("errors") not in (None,[])
                or ("success" in payload and payload["success"] is not True)):
            raise ValueError
        fields={"openai":("data","b64_json"),"gemini":("predictions","bytesBase64Encoded")}
        if provider not in fields: raise ValueError
        collection,field=fields[provider]
        rows=payload.get(collection)
        if not isinstance(rows,list) or len(rows)!=1 or not isinstance(rows[0],dict):
            raise ValueError
        image=rows[0]
        encoded=image.get(field)
        declared=image.get("mimeType")
        if (not isinstance(encoded,str) or not 0<len(encoded)<=MAX_B64_BYTES
                or ("mimeType" in image and declared not in ("image/png","image/jpeg"))):
            raise ValueError
        raw=base64.b64decode(encoded,validate=True)
    except (ValueError,TypeError,KeyError,RecursionError):
        raise RasterRejected("Image provider did not return a valid bounded image.") from None
    return normalized_png(raw,declared_mime=declared,cancelled=cancelled)
