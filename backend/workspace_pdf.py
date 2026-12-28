"""Resource-bounded parsing of user-supplied PDFs on the hosted service.

The worker has no account/path arguments. Linux anonymous FDs avoid disk
retention; the output also has an OS-enforced size limit. This is workload
containment, not a promise that an OS process is a security sandbox.
"""
import io
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading

INPUT_MAX = 25 * 1024 * 1024
TEXT_MAX = 16_000
PAGE_LIMIT = 15
IMAGE_MAX = 6 * 1024 * 1024
PAGE_OUTPUT_MAX = 8 * 1024 * 1024
MEMORY_MAX = 256 * 1024 * 1024
WALL_SECONDS = 12
SMALL_INPUT_MAX = 2 * 1024 * 1024
SMALL_MEMORY_MAX = 96 * 1024 * 1024
SMALL_CPU_SECONDS = 3
SMALL_WALL_SECONDS = 7
SMALL_PAGE_LIMIT = 12
_SLOT = threading.BoundedSemaphore(1)
HOSTED_UNAVAILABLE = "PDF text preview and page rendering are unavailable on this host. The document contents were not read."
SMALL_TOO_LARGE = "This host can only extract text from PDFs up to 2 MiB. The document contents were not read."
MESSAGES = {
    2: "PDF could not be read within the processing limits.",
    3: "Password-protected PDF processing is unavailable.",
    4: "No selectable text found in this PDF.",
    5: "Bounded PDF processing is unavailable on this host.",
}

class PDFGuardError(ValueError):
    pass

def hosted():
    return os.environ.get("BOT_HOSTED") == "1"

def budget_reviewed(mode="text"):
    # Operator-only setting; never accepted from the browser. The smaller
    # budget never authorizes image rendering, even when text is available.
    budget = os.environ.get("CHATTPG_HOSTED_PDF_BUDGET")
    return budget == "signed-in-reviewed" or (
        mode == "text" and budget == "signed-in-text-reviewed")

def small_text_budget():
    return hosted() and os.environ.get("CHATTPG_HOSTED_PDF_BUDGET") == "signed-in-text-reviewed"

def text_unavailable(raw):
    if hosted():
        if not budget_reviewed():
            return HOSTED_UNAVAILABLE
        if small_text_budget() and len(raw) > SMALL_INPUT_MAX:
            return SMALL_TOO_LARGE
    return None

def _run(mode, raw):
    if mode not in ("text", "images") or not isinstance(raw, bytes) or not 0 < len(raw) <= INPUT_MAX:
        raise PDFGuardError(MESSAGES[2])
    if hosted() and not budget_reviewed(mode):
        raise PDFGuardError(HOSTED_UNAVAILABLE)
    small = mode == "text" and small_text_budget()
    if small and len(raw) > SMALL_INPUT_MAX:
        raise PDFGuardError(SMALL_TOO_LARGE)
    worker_mode = "text-small" if small else mode
    if sys.platform != "linux" or not hasattr(os,"memfd_create"):
        raise PDFGuardError(MESSAGES[5])
    if not _SLOT.acquire(blocking=False):
        raise PDFGuardError("PDF processing is busy. Try again shortly.")
    maximum = PAGE_OUTPUT_MAX if mode == "images" else TEXT_MAX * 4
    try:
        # Anonymous memory-backed output; no stdout/stderr pipe can accumulate
        # unbounded diagnostics in the web process. Only the fixed worker writes.
        with os.fdopen(os.memfd_create("workspace-pdf", os.MFD_CLOEXEC), "w+b") as output:
            result = subprocess.run(
                [sys.executable, "-I", "-B", str(Path(__file__).resolve()), worker_mode],
                input=raw, stdout=output, stderr=subprocess.DEVNULL,
                timeout=SMALL_WALL_SECONDS if small else WALL_SECONDS, close_fds=True, cwd="/",
                env={"LANG":"C.UTF-8","OPENBLAS_NUM_THREADS":"1","OMP_NUM_THREADS":"1"},
                check=False)
            if result.returncode:
                raise PDFGuardError(MESSAGES.get(result.returncode,MESSAGES[2]))
            n = os.fstat(output.fileno()).st_size
            if not 0 < n <= maximum:
                raise PDFGuardError(MESSAGES[2])
            output.seek(0)
            return output.read(n)
    except subprocess.TimeoutExpired:
        raise PDFGuardError("PDF exceeded the processing time limit.") from None
    except OSError:
        raise PDFGuardError(MESSAGES[5]) from None
    finally:
        _SLOT.release()

def text(raw):
    try:
        value = _run("text",raw).decode("utf-8")
    except UnicodeDecodeError:
        raise PDFGuardError(MESSAGES[2]) from None
    if not value.strip() or len(value) > TEXT_MAX:
        raise PDFGuardError(MESSAGES[2])
    return value

def images(raw):
    data = _run("images",raw)
    pages, pos = [], 0
    while pos < len(data):
        if len(data) - pos < 4 or len(pages) >= PAGE_LIMIT:
            raise PDFGuardError(MESSAGES[2])
        length, = struct.unpack_from("!I",data,pos)
        pos += 4
        if not 8 <= length <= IMAGE_MAX or pos+length > len(data) or not data.startswith(b"\x89PNG\r\n\x1a\n",pos):
            raise PDFGuardError(MESSAGES[2])
        pages.append(data[pos:pos+length])
        pos += length
    return pages

def _limits(output_max, *, small=False):
    import resource
    for kind, limit in ((resource.RLIMIT_CORE,0),(resource.RLIMIT_AS,SMALL_MEMORY_MAX if small else MEMORY_MAX),
                        (resource.RLIMIT_CPU,SMALL_CPU_SECONDS if small else 5),(resource.RLIMIT_FSIZE,output_max),
                        (resource.RLIMIT_NOFILE,32)):
        old = resource.getrlimit(kind)[1]
        limit = limit if old == resource.RLIM_INFINITY else min(old,limit)
        resource.setrlimit(kind,(limit,limit))

def _worker(mode):
    if mode not in ("text","text-small","images") or sys.platform != "linux":
        return 5
    try:
        small = mode == "text-small"
        _limits(PAGE_OUTPUT_MAX if mode=="images" else TEXT_MAX*4, small=small)
        import logging
        logging.disable(logging.CRITICAL)
        from pypdf import PdfReader
        if mode == "images":
            import pypdfium2
    except (OSError,ValueError,ImportError,MemoryError):
        return 5
    try:
        max_input = SMALL_INPUT_MAX if small else INPUT_MAX
        raw=sys.stdin.buffer.read(max_input+1)
        if len(raw)>max_input or not raw.lstrip().startswith(b"%PDF-"):
            return 2
        reader=PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            return 3
        if mode in ("text","text-small"):
            pieces, used, pictures = [],0,False
            for index in range(min(len(reader.pages),SMALL_PAGE_LIMIT if small else 50)):
                page=reader.pages[index]
                content=(page.extract_text() or "").strip()
                if content:
                    value=("[Page %d]\n"%(index+1))+content
                    remaining=TEXT_MAX-used-(2 if pieces else 0)
                    if remaining <= 0: break
                    pieces.append(value[:remaining])
                    used+=len(pieces[-1])+(2 if len(pieces)>1 else 0)
                    if used>=TEXT_MAX: break
                elif not small and index<10 and page.images:
                    pictures=True
            if not pieces and pictures:
                pieces=["PDF metadata: %d page(s), image-based PDF (no selectable text layer)." % len(reader.pages)]
            if not pieces:
                return 4
            sys.stdout.buffer.write("\n\n".join(pieces).encode("utf-8","replace"))
        else:
            sent=0
            with pypdfium2.PdfDocument(raw) as document:
                if not len(document): return 2
                for index in range(min(len(document), PAGE_LIMIT)):
                    page=document[index]
                    try:
                        scale=min(2,2000/max(page.get_size()))
                        buf=io.BytesIO()
                        page.render(scale=scale).to_pil().save(buf,"PNG")
                        view=buf.getbuffer()
                        if len(view)>IMAGE_MAX or sent+4+len(view)>PAGE_OUTPUT_MAX:
                            return 2
                        sys.stdout.buffer.write(struct.pack("!I",len(view)))
                        sys.stdout.buffer.write(view)
                        sent+=4+len(view)
                    finally:
                        page.close()
        sys.stdout.buffer.flush()
        return 0
    except Exception:
        return 2

if __name__ == "__main__":
    raise SystemExit(_worker(sys.argv[1] if len(sys.argv)==2 else ""))
