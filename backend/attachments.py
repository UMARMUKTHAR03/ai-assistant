"""Local, private attachment validation and text extraction."""

import io
from contextlib import closing
import ctypes
import sys
import math
from email import policy
from email.parser import BytesParser
import shutil
import zipfile
import stat
from xml.etree.ElementTree import ParseError
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException
from urllib.parse import unquote
import json
import os
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from time import monotonic

from PIL import Image, UnidentifiedImageError

from backend import workspace_pdf
from backend.transcribe import MIN_SIGNAL_PEAK, SAMPLE_RATE, TranscriptionError, WhisperAdapter

MAX_ATTACHMENTS = 5
MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_TEXT_PER_FILE = 16_000
MAX_TOTAL_ATTACHMENT_BYTES = 48 * 1024

XLSX_PREVIEW_SHEETS = 10
XLSX_PREVIEW_ROWS = 200
XLSX_PREVIEW_COLUMNS = 64
MAX_IMAGE_PIXELS = 40_000_000
HOSTED_OCR_PIXELS = 4_000_000
MAX_VIDEO_PIXELS = 4096 * 2160

TEXT_EXTENSIONS = {
    ".py", ".js", ".ts", ".jsx", ".tsx", ".css", ".sql", ".go", ".rs", ".java", ".c", ".cpp", ".h", ".sh",
    ".eml", ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".ipynb", ".log", ".yaml", ".yml", ".xml", ".html", ".htm",
}
DOC_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac", ".wma"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".webm"}
LEGACY_OFFICE_EXTENSIONS = {".doc", ".xls", ".ppt"}

SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | DOC_EXTENSIONS | IMAGE_EXTENSIONS | AUDIO_EXTENSIONS | VIDEO_EXTENSIONS

_PS_OCR = r"""
param([string]$ImgPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$bytes = [System.IO.File]::ReadAllBytes($ImgPath)
$ms = New-Object System.IO.MemoryStream(,$bytes)
try {
    $ras = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($ms)
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    if (-not $engine) {
        $lang = [Windows.Globalization.Language]::new("en-US")
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
    }
    if (-not $engine) { exit 4 }
    $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    Write-Output $res.Text
} finally {
    $ms.Dispose()
}
"""

_PS_TRANSCODE_WAV = r"""
param([string]$SrcPath, [string]$DstPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.MediaProperties.MediaEncodingProfile, Windows.Media, ContentType=WindowsRuntime]
$null = [Windows.Media.Transcoding.MediaTranscoder, Windows.Media, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
$asTaskProg = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncActionWithProgress`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
function AwaitProg($WinRtTask) {
    $asTask = $asTaskProg.MakeGenericMethod([double])
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
}
$srcStream = [System.IO.File]::OpenRead($SrcPath)
$dstStream = [System.IO.File]::Open($DstPath, [System.IO.FileMode]::Create, [System.IO.FileAccess]::ReadWrite)
try {
    $srcRas = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($srcStream)
    $dstRas = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($dstStream)
    $profile = [Windows.Media.MediaProperties.MediaEncodingProfile]::CreateWav(
        [Windows.Media.MediaProperties.AudioEncodingQuality]::Low
    )
    $profile.Audio.SampleRate = 16000
    $profile.Audio.ChannelCount = 1
    $profile.Audio.BitsPerSample = 16
    $transcoder = [Windows.Media.Transcoding.MediaTranscoder]::new()
    $prep = Await ($transcoder.PrepareStreamTranscodeAsync($srcRas, $dstRas, $profile)) ([Windows.Media.Transcoding.PrepareTranscodeResult])
    if (-not $prep.CanTranscode) {
        Write-Error ("Cannot transcode: " + $prep.FailureReason)
        exit 2
    }
    AwaitProg ($prep.TranscodeAsync())
    Write-Output "OK"
} finally {
    $srcStream.Dispose()
    $dstStream.Dispose()
}
"""


class AttachmentError(ValueError):
    pass


def validate_filename(name):
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= 160
        or not name.isprintable()
        or any(char in name for char in "/\\:")
    ):
        raise AttachmentError("Use a short filename without path separators.")
    return name


def _clip_text(text, limit=MAX_TEXT_PER_FILE):
    cleaned = "\n".join(line.rstrip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")).strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit].rstrip() + "\n[Truncated]"


def _windows_system_directory():
    """Ask the Windows OS, never PATH or an environment-provided SystemRoot."""
    if sys.platform != "win32":
        return None
    try:
        kernel = ctypes.WinDLL("kernel32.dll", use_last_error=True)
        get_directory = kernel.GetSystemDirectoryW
        get_directory.argtypes = (ctypes.POINTER(ctypes.c_wchar), ctypes.c_uint)
        get_directory.restype = ctypes.c_uint
        buffer = ctypes.create_unicode_buffer(32768)
        length = get_directory(buffer, len(buffer))
        if 0 < length < len(buffer):
            return Path(buffer.value)
    except (AttributeError, OSError, ValueError):
        pass
    return None


def _windows_powershell():
    try:
        directory = _windows_system_directory()
        if directory is None or not directory.is_absolute():
            return None
        executable = directory / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        if not executable.is_symlink() and executable.is_file():
            return executable
    except (OSError, ValueError):
        pass
    return None


def _run_ps_script(script_text, *args, timeout=30):
    # These are the only bundled WinRT scripts. Never accept script code or
    # PowerShell command-line switches from an attachment or caller's data.
    expected_args = 1 if script_text == _PS_OCR else 2 if script_text == _PS_TRANSCODE_WAV else 0
    if not expected_args or len(args) != expected_args or type(timeout) is not int or not 0 < timeout <= 45:
        return None
    try:
        if any(not isinstance(arg, str) or "\x00" in arg or not Path(arg).is_absolute() for arg in args):
            return None
        executable = _windows_powershell()
        if executable is None:
            return None
        with tempfile.TemporaryDirectory() as tmpdir:
            ps_path = Path(tmpdir) / "run.ps1"
            ps_path.write_text(script_text, encoding="utf-8")
            # Deliberately respect host execution policy; this unsigned helper
            # may be blocked. No retry with weaker policy or alternative shell.
            return subprocess.run(
                [str(executable), "-NoLogo", "-NoProfile", "-NonInteractive", "-File", str(ps_path), *args],
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                shell=False,
                cwd=tmpdir,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
    except (OSError, subprocess.TimeoutExpired, ValueError):
        # No provider or policy bypass: callers report unavailable/undecoded.
        return None


def _ocr_png_bytes(png_bytes):
    if sys.platform != "win32":
        executable = shutil.which("tesseract")
        if executable is None:
            return None
        try:
            result = subprocess.run([executable, "stdin", "stdout"], input=png_bytes,
                                    capture_output=True, timeout=25)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return result.stdout.decode("utf-8", "replace").strip() if result.returncode == 0 else None
    with tempfile.TemporaryDirectory() as tmpdir:
        img_path = Path(tmpdir) / "frame.png"
        img_path.write_bytes(png_bytes)
        result = _run_ps_script(_PS_OCR, str(img_path), timeout=25)
    if result is None or result.returncode != 0:
        return None
    return " ".join(result.stdout.split())


def _transcode_to_wav(src_bytes, suffix, dst_wav_path):
    if sys.platform != "win32":
        executable = shutil.which("ffmpeg")
        if executable is None:
            return False
        try:
            result = subprocess.run([executable, "-nostdin", "-protocol_whitelist", "pipe",
                                     "-i", "pipe:0", "-t", "600", "-vn", "-ar", "16000", "-ac", "1", str(dst_wav_path)],
                                    input=src_bytes, capture_output=True, timeout=45)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return result.returncode == 0 and dst_wav_path.exists()
    with tempfile.TemporaryDirectory() as tmpdir:
        src_path = Path(tmpdir) / f"input{suffix}"
        src_path.write_bytes(src_bytes)
        result = _run_ps_script(_PS_TRANSCODE_WAV, str(src_path), str(dst_wav_path), timeout=45)
    return result is not None and result.returncode == 0 and dst_wav_path.is_file() and dst_wav_path.stat().st_size > 44


def _wav_info(wav_path):
    with wave.open(str(wav_path), "rb") as wav:
        frames = wav.getnframes()
        rate = wav.getframerate()
        channels = wav.getnchannels()
        width = wav.getsampwidth()
        duration = frames / rate if rate else 0.0
        pcm = wav.readframes(min(frames, rate * 120))
    peak = 0.0
    if width == 2 and pcm:
        import array
        samples = array.array("h", pcm)
        if samples:
            peak = max(abs(min(samples)), abs(max(samples))) / 32768.0
    return {"duration": duration, "rate": rate, "channels": channels, "peak": peak}


def _transcribe_wav_file(wav_path, transcriber_adapter):
    if transcriber_adapter is None or not transcriber_adapter.status().get("ready"):
        return None, "Local speech transcription (Whisper) is not configured."
    if isinstance(transcriber_adapter, WhisperAdapter):
        command = [
            str(transcriber_adapter.executable), "-m", str(transcriber_adapter.model),
            "-f", str(wav_path), "-l", "auto", "-nt", "-np", "-ng",
        ]
        try:
            proc = subprocess.run(
                command,
                capture_output=True,
                timeout=90,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise AttachmentError("Audio transcription timed out or failed.") from exc
        if proc.returncode != 0:
            raise AttachmentError("Local Whisper could not transcribe this audio.")
        text = " ".join(proc.stdout.decode("utf-8", errors="replace").split())
        return ("" if text == "[BLANK_AUDIO]" else text), None
    # TestTranscriptionAdapter or other adapter: pass raw WAV bytes
    try:
        text = transcriber_adapter.transcribe(wav_path.read_bytes(), lambda: False)
        return text, None
    except TranscriptionError as exc:
        raise AttachmentError(str(exc)) from exc


def _email_text(name, raw):
    if len(raw) > 2 * 1024 * 1024:
        raise AttachmentError("Choose an email smaller than 2 MB.")
    try:
        mail = BytesParser(policy=policy.default).parsebytes(raw)
        body = mail.get_body(preferencelist=("plain", "html"))
        if body is None or body.get_filename() or body.is_attachment():
            raise AttachmentError("Choose an email with a readable message body.")
        content = body.get_content()
        if body.get_content_type() == "text/html":
            content = _extract_text_file(name, content.encode("utf-8"), ".html")
        headers = "\n".join(f"{key}: {mail[key]}" for key in ("From","To","Date","Subject") if mail[key])
        return _extract_text_file(name, (headers + "\n\n" + content).encode("utf-8"), ".txt")
    except AttachmentError:
        raise
    except (ValueError, LookupError, TypeError, RecursionError, AttributeError) as exc:
        raise AttachmentError("This email could not be read.") from exc


def _extract_text_file(name, raw, suffix):
    if suffix == ".eml":
        return _email_text(name, raw)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AttachmentError(f"{name} could not be decoded as UTF-8 text.") from exc
    if any((ord(ch) < 32 and ch not in "\t\n\r") or 127 <= ord(ch) <= 159 for ch in text):
        raise AttachmentError(f"{name} contains binary control characters.")
    if suffix in (".html", ".htm"):
        stripped = re.sub(r"(?is)<(script|style)\b.*?>.*?</\1>", " ", text)
        stripped = re.sub(r"(?s)<[^>]+>", " ", stripped)
        text = " ".join(stripped.split())
    if not text.strip():
        raise AttachmentError(f"{name} is empty.")
    return _clip_text(text)


def _extract_pdf(name, raw):
    if workspace_pdf.hosted():
        # For disabled or over-small-budget previews, retain the original
        # using the existing owner-scoped upload and download boundary.
        validate_pdf_container(raw)
        unavailable = workspace_pdf.text_unavailable(raw)
        if unavailable:
            return unavailable
        try:
            return workspace_pdf.text(raw)
        except workspace_pdf.PDFGuardError as exc:
            raise AttachmentError(str(exc)) from None
    if not raw.lstrip().startswith(b"%PDF-"):
        raise AttachmentError(f"{name} is not a valid PDF file.")
    try:
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(raw))
        if reader.is_encrypted and reader.decrypt("") == 0:
            raise AttachmentError(f"{name} is password-protected and cannot be read.")
        parts = []
        total_chars = 0
        has_images = False
        for idx, page in enumerate(reader.pages[:50], 1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                parts.append(f"[Page {idx}]\n{page_text}")
                total_chars += len(page_text)
                if total_chars >= MAX_TEXT_PER_FILE:
                    break
            elif idx <= 10 and getattr(page, "images", None):
                has_images = True
    except AttachmentError:
        raise
    except Exception as exc:
        raise AttachmentError(f"{name} could not be parsed as a PDF.") from exc
    if not parts:
        if has_images:
            return f"PDF metadata: {len(reader.pages)} page(s), image-based PDF (no selectable text layer)."
        raise AttachmentError(
            f"No selectable text found in {name}. Scanned or image-only PDFs require a PDF renderer/OCR pipeline."
        )
    return _clip_text("\n\n".join(parts))


def _extract_docx(name, raw):
    try:
        import docx
        document = docx.Document(io.BytesIO(raw))
        parts = [p.text.strip() for p in document.paragraphs if p.text and p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [" ".join(cell.text.split()) for cell in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
    except Exception as exc:
        raise AttachmentError(f"{name} could not be read as a valid .docx file.") from exc
    if not parts:
        raise AttachmentError(f"{name} contains no readable text.")
    return _clip_text("\n".join(parts))


def _xlsx_preview_tokens(book):
    sheets = book.worksheets
    range_limited = len(sheets) > XLSX_PREVIEW_SHEETS
    unknown_dimensions = False
    seen = False
    for sheet in sheets[:XLSX_PREVIEW_SHEETS]:
        # Normal streaming workbook writers can omit the dimension record.
        # Do not scan the entire sheet just to determine a preview boundary.
        unknown_dimensions |= sheet.max_row is None or sheet.max_column is None
        range_limited |= ((sheet.max_row or 0) > XLSX_PREVIEW_ROWS or
                          (sheet.max_column or 0) > XLSX_PREVIEW_COLUMNS)
        first_row = True
        for row in sheet.iter_rows(max_row=XLSX_PREVIEW_ROWS, max_col=XLSX_PREVIEW_COLUMNS,
                                   values_only=True):
            previous = None
            for index, value in enumerate(row):
                if value is None:
                    continue
                text = str(value).strip()
                if not text:
                    continue
                if previous is None:
                    if first_row:
                        if seen:
                            yield "\n\n"
                        yield "[Sheet: "
                        yield sheet.title
                        yield "]\n"
                        seen, first_row = True, False
                    else:
                        yield "\n"
                yield " | " * (index - (previous or 0))
                yield text
                previous = index
    if seen and (range_limited or unknown_dimensions):
        yield "\n[Spreadsheet preview shows at most %d sheets, %d rows and %d columns per sheet.]" % (
            XLSX_PREVIEW_SHEETS, XLSX_PREVIEW_ROWS, XLSX_PREVIEW_COLUMNS)


def _extract_xlsx(name, raw):
    out = io.StringIO()
    clipped = False
    try:
        import openpyxl
        with closing(openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True,
                                            keep_links=False)) as wb:
            for token in _xlsx_preview_tokens(wb):
                remaining = MAX_TEXT_PER_FILE - out.tell()
                out.write(token[:remaining])
                if len(token) > remaining:
                    clipped = True
                    break
    except Exception as exc:
        raise AttachmentError(f"{name} could not be read as a valid .xlsx workbook.") from exc
    text = _clip_text(out.getvalue())
    if not text:
        raise AttachmentError(f"{name} contains no readable spreadsheet cells within the preview range.")
    return text + ("\n[Truncated]" if clipped else "")


def _extract_pptx(name, raw):
    try:
        from pptx import Presentation
        pres = Presentation(io.BytesIO(raw))
        parts = []
        for idx, slide in enumerate(pres.slides, 1):
            if idx > 60:
                break
            texts = []
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    t = "\n".join(p.text.strip() for p in shape.text_frame.paragraphs if p.text.strip())
                    if t:
                        texts.append(t)
                if getattr(shape, "has_table", False):
                    for row in shape.table.rows:
                        cells = [" ".join(c.text.split()) for c in row.cells]
                        if any(cells):
                            texts.append(" | ".join(cells))
            if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                if notes:
                    texts.append(f"[Notes] {notes}")
            if texts:
                parts.append(f"[Slide {idx}]\n" + "\n".join(texts))
    except Exception as exc:
        raise AttachmentError(f"{name} could not be read as a valid .pptx presentation.") from exc
    if not parts:
        raise AttachmentError(f"{name} contains no readable slide text.")
    return _clip_text("\n\n".join(parts))


def _extract_image(name, raw):
    try:
        with Image.open(io.BytesIO(raw)) as probe:
            width, height = probe.size
            if width <= 0 or height <= 0 or width * height > MAX_IMAGE_PIXELS:
                raise AttachmentError(f"{name} has unsupported image dimensions.")
            probe.verify()
            if workspace_pdf.hosted() and width * height > HOSTED_OCR_PIXELS:
                return (f"[Image metadata: {probe.format or 'IMAGE'}, {width}x{height} px]\n"
                        "[Text extraction skipped: image exceeds the hosted OCR pixel limit. "
                        "Use a smaller image for text extraction.]")
        with Image.open(io.BytesIO(raw)) as img:
            fmt = img.format or "IMAGE"
            width, height = img.size
            rgb = img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="PNG")
            png_bytes = buf.getvalue()
    except AttachmentError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise AttachmentError(f"{name} is not a valid or readable image file.") from exc

    ocr_text = _ocr_png_bytes(png_bytes)
    lines = [f"[Image metadata: {fmt}, {width}x{height} px]"]
    if ocr_text is None:
        lines.append("[Local OCR unavailable in this session.]")
    elif ocr_text:
        lines.append(f"[Extracted image text (local OCR)]:\n{ocr_text}")
    else:
        lines.append(
            "[Extracted image text (local OCR): none detected. "
            "Visual scene description is unavailable because no local vision model is installed.]"
        )
    return _clip_text("\n".join(lines))


def _extract_audio(name, raw, suffix, transcriber_adapter):
    with tempfile.TemporaryDirectory() as tmpdir:
        wav_path = Path(tmpdir) / "audio.wav"
        if suffix == ".wav":
            wav_path.write_bytes(raw)
            try:
                info = _wav_info(wav_path)
            except (wave.Error, EOFError, ValueError) as exc:
                raise AttachmentError(f"{name} is not a valid PCM WAV audio file.") from exc
            if info["rate"] != SAMPLE_RATE or info["channels"] != 1:
                converted = Path(tmpdir) / "converted.wav"
                if _transcode_to_wav(raw, suffix, converted):
                    wav_path = converted
                    info = _wav_info(wav_path)
        elif _transcode_to_wav(raw, suffix, wav_path):
            info = _wav_info(wav_path)
        elif suffix in (".mp3", ".ogg", ".flac"):
            # Whisper.cpp handles mp3/ogg/flac natively via file path.
            direct_path = Path(tmpdir) / f"audio{suffix}"
            direct_path.write_bytes(raw)
            transcript, warning = _transcribe_wav_file(direct_path, transcriber_adapter)
            lines = [f"[Audio file: {suffix.lstrip('.').upper()}, {len(raw)} bytes]"]
            if warning:
                lines.append(f"[{warning}]")
            elif transcript:
                lines.append(f"[Audio transcript]:\n{transcript}")
            else:
                lines.append("[Audio transcript: no speech detected (music or silence).]")
            return _clip_text("\n".join(lines))
        else:
            raise AttachmentError(f"{name} could not be decoded as audio on this PC.")

        lines = [f"[Audio metadata: {info['duration']:.1f}s, {info['channels']} ch, {info['rate']} Hz]"]
        if info["peak"] < MIN_SIGNAL_PEAK:
            lines.append("[Audio transcript: no audible signal detected.]")
        else:
            transcript, warning = _transcribe_wav_file(wav_path, transcriber_adapter)
            if warning:
                lines.append(f"[{warning}]")
            elif transcript:
                lines.append(f"[Audio transcript]:\n{transcript}")
            else:
                lines.append("[Audio transcript: no speech detected (music or non-speech audio).]")
        return _clip_text("\n".join(lines))


def _extract_video(name, raw, suffix, transcriber_adapter):
    import cv2
    with tempfile.TemporaryDirectory() as tmpdir:
        vid_path = Path(tmpdir) / f"video{suffix}"
        vid_path.write_bytes(raw)
        cap = cv2.VideoCapture(str(vid_path))
        if not cap.isOpened():
            cap.release()
            raise AttachmentError(f"{name} could not be opened as a valid video file.")
        try:
            reported_count = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
            frame_count = int(reported_count) if math.isfinite(reported_count) and reported_count > 0 else 0
            fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
            width = cap.get(cv2.CAP_PROP_FRAME_WIDTH)
            height = cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
            pixel_limit = HOSTED_OCR_PIXELS if workspace_pdf.hosted() else MAX_VIDEO_PIXELS
            if not all(math.isfinite(v) and v >= 1 for v in (width, height)):
                raise AttachmentError(f"{name} contains no readable video frames.")
            if width * height > pixel_limit:
                raise AttachmentError(f"{name} exceeds the supported video frame dimensions. Use a smaller video.")
            width, height = int(width), int(height)
            fps = fps if math.isfinite(fps) and fps > 0 else 0.0
            duration = frame_count / fps if frame_count > 0 and fps else None
            sample_indices = (
                sorted({int(frame_count * frac) for frac in (0.1, 0.4, 0.7, 0.9)})
                if frame_count >= 4 else list(range(max(1, min(frame_count, 3))))
            )
            ocr_snippets, seen_text, decoded_at = [], set(), []
            ocr_completed = frames_with_text = 0
            for idx in sample_indices:
                if frame_count > 1:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, min(idx, frame_count - 1))
                ok, frame = cap.read()
                if not ok or frame is None:
                    continue
                # Native decoders may return frames with different dimensions.
                if (len(frame.shape) < 2 or min(frame.shape[:2]) < 1 or
                        int(frame.shape[0]) * int(frame.shape[1]) > pixel_limit):
                    raise AttachmentError(f"{name} exceeds the supported video frame dimensions. Use a smaller video.")
                # The requested seek is not necessarily what the decoder returned.
                next_frame = cap.get(cv2.CAP_PROP_POS_FRAMES)
                observed = int(next_frame) - 1 if math.isfinite(next_frame) and next_frame >= 1 else None
                at = ("position unavailable" if observed is None else
                      f"~{observed / fps:.1f}s" if fps else f"frame {observed}")
                decoded_at.append(at)
                ok_enc, png_arr = cv2.imencode(".png", frame)
                if ok_enc:
                    text = _ocr_png_bytes(png_arr.tobytes())
                    ocr_completed += int(text is not None)
                    frames_with_text += int(bool(text))
                    if text and text not in seen_text:
                        seen_text.add(text)
                        ocr_snippets.append(f"[{at}] {text}")
        finally:
            cap.release()

        duration_label = f"{duration:.1f}s" if duration is not None else "duration unknown"
        fps_label = f"{fps:.1f} fps" if fps else "frame rate unknown"
        where = "; sample positions: " + ", ".join(decoded_at) if decoded_at else ""
        lines = [f"[Video metadata: {width}x{height} px, {duration_label}, {fps_label}]",
                 f"[Visual coverage: sampled text extraction only, not full-motion analysis. "
                 f"Decoded {len(decoded_at)} of {len(sample_indices)} sample reads{where}. "
                 f"OCR completed on {ocr_completed}; text found on {frames_with_text}.]"]
        wav_path = Path(tmpdir) / "video_audio.wav"
        if _transcode_to_wav(raw, suffix, wav_path):
            info = _wav_info(wav_path)
            decoded = f"decoded {info['duration']:.1f}s"
            if info["peak"] >= MIN_SIGNAL_PEAK:
                transcript, warning = _transcribe_wav_file(wav_path, transcriber_adapter)
                if warning:
                    lines.append(f"[Audio coverage: {decoded}; transcription unavailable.]")
                    lines.append(f"[{warning}]")
                elif transcript:
                    lines.append(f"[Audio coverage: {decoded}; transcribed.]")
                    lines.append(f"[Video audio transcript]:\n{transcript}")
                else:
                    lines.append(f"[Audio coverage: {decoded}; no speech detected by transcriber.]")
            else:
                lines.append(f"[Audio coverage: {decoded}; no audible signal in the checked window; not transcribed.]")
        else:
            lines.append("[Audio coverage: audio track could not be decoded or was absent.]")

        if ocr_snippets:
            lines.append("[On-screen text from sampled frames (local OCR)]:\n" + "\n".join(ocr_snippets))
        elif ocr_completed:
            lines.append("[On-screen text (local OCR): none detected on frames where OCR completed.]")
        else:
            lines.append("[On-screen text (local OCR): no OCR result available.]")
        return _clip_text("\n".join(lines))


OFFICE_PARTS = {
    ".docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml", "document",
              "wordprocessingml"),
    ".xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml", "workbook",
              "spreadsheetml"),
    ".pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml", "presentation",
              "presentationml"),
}


def validate_archive(raw, suffix=None):
    """Bound ZIP metadata and verify basic OOXML structure without extracting files.

    This is a container/format check, not a malware scan or a full document parse.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            if len(members) > 2500 or sum(x.file_size for x in members) > 64 * 1024 * 1024:
                raise AttachmentError("Expanded Office document is too large.")
            seen = set()
            for info in members:
                name = info.orig_filename
                parts = name.rstrip("/").split("/")
                if (not name or name.startswith("/") or any(c in name for c in "\\:\x00")
                        or any(part in ("", ".", "..") for part in parts)
                        or name in seen or stat.S_ISLNK(info.external_attr >> 16)
                        or info.flag_bits & 1):
                    raise AttachmentError("Invalid or unsafe Office document archive.")
                seen.add(name)
            if suffix is None:
                return
            content_type, tag, schema = OFFICE_PARTS[suffix]
            manifest_name = "[Content_Types].xml"
            required = {manifest_name, "_rels/.rels"}
            if not required <= seen or any(archive.getinfo(n).file_size == 0 for n in required):
                raise AttachmentError("Office document is missing its required package entries.")
            manifest = archive.getinfo(manifest_name)
            if manifest.file_size > 1024 * 1024:
                raise AttachmentError("Office document content type metadata is too large.")
            xml = archive.read(manifest)
            root = ET.fromstring(xml, forbid_dtd=True)
            ns = "{http://schemas.openxmlformats.org/package/2006/content-types}"
            if root.tag != ns + "Types":
                raise AttachmentError("Invalid Office document content types.")
            # Permit a valid non-conventional main part, as OPC relationships can
            # point to alternate paths. Do not treat an arbitrary ZIP as Office.
            main = [el.get("PartName", "")[1:] for el in root.findall(ns+"Override")
                    if el.get("ContentType") == content_type and el.get("PartName", "").startswith("/")]
            if len(main) != 1 or main[0] not in seen:
                raise AttachmentError("Office document does not match the selected file format.")
            rels = archive.getinfo("_rels/.rels")
            if rels.file_size > 1024 * 1024:
                raise AttachmentError("Office document relationship metadata is too large.")
            relationships = ET.fromstring(archive.read(rels), forbid_dtd=True)
            rel_ns = "{http://schemas.openxmlformats.org/package/2006/relationships}"
            office_types = {
                "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
                "http://purl.oclc.org/ooxml/officeDocument/relationships/officeDocument",
            }
            targets = [unquote(el.get("Target", "")).lstrip("/") for el in relationships.findall(rel_ns+"Relationship")
                       if el.get("Type") in office_types and el.get("TargetMode", "Internal") == "Internal"]
            if relationships.tag != rel_ns+"Relationships" or targets != main:
                raise AttachmentError("Invalid Office document main relationship.")
            part = archive.getinfo(main[0])
            if part.file_size == 0:
                raise AttachmentError("Office document is missing its main content.")
            # Read only a bounded prefix to identify the main XML element.
            with archive.open(part) as stream:
                prefix = stream.read(65536)
            found = next(ET.iterparse(io.BytesIO(prefix), events=("start",), forbid_dtd=True), None)
            expected = ("{http://schemas.openxmlformats.org/"+schema+"/2006/main}"+tag,
                        "{http://purl.oclc.org/ooxml/"+schema+"/main}"+tag)
            if found is None or found[1].tag not in expected:
                raise AttachmentError("Invalid Office document main content.")
    except AttachmentError:
        raise
    except (zipfile.BadZipFile, ParseError, DefusedXmlException, KeyError, OSError, RuntimeError, ValueError, NotImplementedError) as exc:
        raise AttachmentError("Invalid Office document.") from exc


def validate_pdf_container(raw):
    """Cheap PDF envelope check; not OCR, full parsing, or a malware scan."""
    if not raw.startswith(b"%PDF-"):
        raise AttachmentError("Invalid PDF header.")
    tail = raw[-65536:]
    match = re.search(rb"startxref\s+(\d{1,12})\s+%%EOF\s*\Z", tail)
    if not match:
        raise AttachmentError("Invalid PDF: missing cross-reference or end marker.")
    offset = int(match.group(1))
    if not 0 < offset < len(raw) - 5 or not re.match(
        rb"(?:xref\b|\d+\s+\d+\s+obj\b)", raw[offset:offset+128].lstrip()
    ):
        raise AttachmentError("Invalid PDF cross-reference.")


def extract_attachment(name, raw, *, transcriber_adapter=None):
    """Validate and extract readable content from a local attachment."""
    name = validate_filename(name)
    if not raw:
        raise AttachmentError(f"{name} is empty.")
    if len(raw) > MAX_UPLOAD_BYTES:
        raise AttachmentError(f"{name} exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MiB upload limit.")
    suffix = Path(name).suffix.lower()
    if suffix in LEGACY_OFFICE_EXTENSIONS:
        raise AttachmentError(f"Legacy {suffix} files are not supported. Save as .docx, .xlsx, .pptx, or .pdf.")
    if suffix not in SUPPORTED_EXTENSIONS:
        raise AttachmentError(f"Unsupported file format ({suffix or 'no extension'}) for {name}.")
    if suffix in {".docx", ".xlsx", ".pptx"}:
        validate_archive(raw, suffix)
    if suffix in TEXT_EXTENSIONS:
        content = _extract_text_file(name, raw, suffix)
    elif suffix == ".pdf":
        content = _extract_pdf(name, raw)
    elif suffix == ".docx":
        content = _extract_docx(name, raw)
    elif suffix == ".xlsx":
        content = _extract_xlsx(name, raw)
    elif suffix == ".pptx":
        content = _extract_pptx(name, raw)
    elif suffix in IMAGE_EXTENSIONS:
        content = _extract_image(name, raw)
    elif suffix in AUDIO_EXTENSIONS:
        content = _extract_audio(name, raw, suffix, transcriber_adapter)
    elif suffix in VIDEO_EXTENSIONS:
        content = _extract_video(name, raw, suffix, transcriber_adapter)
    else:
        raise AttachmentError(f"Unsupported file format for {name}.")
    return {"name": name, "content": content}
