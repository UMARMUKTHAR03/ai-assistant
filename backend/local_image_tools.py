"""Explicit private, bounded raster conversion; no network, credentials or disk IO."""
from io import BytesIO
from threading import BoundedSemaphore
from zlib import crc32

from PIL import Image, ImageOps

MAX_INPUT_BYTES = 8 * 1024 * 1024
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
MAX_INPUT_SIDE = 4096
MAX_PIXELS = 12_000_000
MAX_OUTPUT_SIDE = 2048
FORMATS = {"png": ("PNG", "image/png"), "jpeg": ("JPEG", "image/jpeg"), "webp": ("WEBP", "image/webp")}
SLOT = BoundedSemaphore(1)


class ImageToolError(ValueError):
    pass


def _check(cancelled):
    if cancelled is not None and cancelled():
        raise ImageToolError("Image conversion cancelled.")


def _clean_png(raw):
    # Verify every bounded chunk, omit textual/profiling metadata before Pillow
    # can decompress it. Retain transparency and bounded EXIF orientation.
    pos = 8
    chunks = [raw[:8]]
    count = 0
    while pos < len(raw):
        count += 1
        if count > 1024 or len(raw) - pos < 12:
            raise ValueError
        size = int.from_bytes(raw[pos:pos + 4], "big")
        kind = raw[pos + 4:pos + 8]
        nxt = pos + size + 12
        if nxt > len(raw) or crc32(raw[pos + 4:nxt - 4]) != int.from_bytes(raw[nxt - 4:nxt], "big"):
            raise ValueError
        if kind in (b"acTL", b"fcTL", b"fdAT"):
            raise ValueError
        if kind == b"eXIf" and size > 65535:
            raise ValueError
        if kind not in (b"tEXt", b"zTXt", b"iTXt", b"iCCP"):
            chunks.append(raw[pos:nxt])
        pos = nxt
        if kind == b"IEND":
            if size or pos != len(raw):
                raise ValueError
            return b"".join(chunks)
    raise ValueError


def _source(raw):
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return _clean_png(raw), "PNG"
    if raw.startswith(b"\xff\xd8") and raw.endswith(b"\xff\xd9"):
        return raw, "JPEG"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        if int.from_bytes(raw[4:8], "little") + 8 != len(raw):
            raise ValueError
        return raw, "WEBP"
    raise ValueError


def _validate(image, fmt):
    if (image.format != fmt or not 1 <= image.width <= MAX_INPUT_SIDE
            or not 1 <= image.height <= MAX_INPUT_SIDE
            or image.width * image.height > MAX_PIXELS or getattr(image, "n_frames", 1) != 1):
        raise ValueError


def convert_image(raw, *, target, max_width=MAX_OUTPUT_SIDE, max_height=MAX_OUTPUT_SIDE, cancelled=None):
    """Return fixed safe (filename, MIME, bytes), fitting within requested size.

    A caller must verify the user owns the currently selected upload and explicitly
    approved conversion locally. Never supply a path, URL, provider response, key,
    model-generated action or a different conversation's attachment. No upscaling;
    preserve aspect ratio. JPEG output flattens transparency onto white.
    """
    if (type(target) is not str or target not in FORMATS
            or type(max_width) is not int or type(max_height) is not int
            or not 1 <= max_width <= MAX_OUTPUT_SIDE or not 1 <= max_height <= MAX_OUTPUT_SIDE):
        raise ImageToolError("Choose PNG, JPEG or WebP and dimensions from 1 to 2048 pixels.")
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_INPUT_BYTES:
        raise ImageToolError("Select one image under 8 MiB.")
    _check(cancelled)
    if not SLOT.acquire(blocking=False):
        raise ImageToolError("Another image conversion is in progress.")
    try:
        source, fmt = _source(raw)
        with Image.open(BytesIO(source), formats=(fmt,)) as probe:
            _validate(probe, fmt)
            probe.verify()
        _check(cancelled)
        with Image.open(BytesIO(source), formats=(fmt,)) as image:
            _validate(image, fmt)
            image.load()
            oriented = ImageOps.exif_transpose(image)
            _check(cancelled)
            oriented.thumbnail((max_width, max_height), Image.Resampling.LANCZOS)
            if target == "jpeg":
                rgba = oriented.convert("RGBA")
                pixels = Image.new("RGB", rgba.size, "white")
                pixels.paste(rgba, mask=rgba.getchannel("A"))
            else:
                mode = "RGBA" if "A" in oriented.getbands() or "transparency" in oriented.info else "RGB"
                pixels = oriented.convert(mode)
            clean = Image.frombytes(pixels.mode, pixels.size, pixels.tobytes())
            _check(cancelled)
            output = BytesIO()
            out_fmt, mime = FORMATS[target]
            options = {"quality": 88} if target == "jpeg" else ({"lossless": True, "method": 4} if target == "webp" else {})
            clean.save(output, format=out_fmt, **options)
        result = output.getvalue()
        if not 0 < len(result) <= MAX_OUTPUT_BYTES:
            raise ValueError
        _check(cancelled)
        return "converted-image." + ("jpg" if target == "jpeg" else target), mime, result
    except ImageToolError:
        raise
    except (ValueError, OSError, SyntaxError, TypeError, AttributeError, RuntimeError, MemoryError, Image.DecompressionBombError):
        raise ImageToolError("Image conversion could not read a single safe PNG, JPEG or WebP within the size limits.") from None
    finally:
        SLOT.release()
