"""Small fixed public projection of provider-listed IDs. Never a dispatch allowlist."""
from contextlib import contextmanager
from contextvars import ContextVar
import re

from backend.model import ModelError

_VIEW = ContextVar("provider_catalog_view", default=None)
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,255}")
TYPES = ("text", "image", "audio", "video", "embedding", "speech", "transcription", "rerank")
MAX_IDS = 10000


class CatalogStatusError(ModelError):
    """Only messages composed here, never upstream exception strings/bodies."""


def status(provider, code):
    errors = {400:"rejected the catalog request", 401:"did not accept this key",
              402:"requires billing access", 403:"did not grant catalog access",
              404:"did not find the catalog", 429:"reported a quota or rate limit"}
    if code != 200:
        raise CatalogStatusError(f"{provider}: {errors.get(code, 'catalog unavailable')} "
                                 f"(HTTP {code}). No generation or fallback was attempted.")


@contextmanager
def capture(enabled):
    # New dict for each discovery; no shared cache across sessions or keys.
    result = {}
    token = _VIEW.set(result if enabled else None)
    try:
        yield result
    finally:
        _VIEW.reset(token)


def capturing():
    return _VIEW.get() is not None


def has_rows():
    return bool(_VIEW.get())


def record(provider, rows, key):
    out = _VIEW.get()
    if out is None:
        return
    gemini = provider in ("gemini", "gemini-typed")
    for row in rows:
        if not isinstance(row,dict):
            continue
        mid = row.get("name" if gemini else "id")
        if gemini:
            if not isinstance(mid,str) or not mid.startswith("models/"):
                continue
            mid = mid[7:]
        elif provider=="anthropic":
            if row.get("type")!="model": continue
        elif provider!="openrouter-free-key" and row.get("object","model")!="model":
            continue
        if not isinstance(mid,str) or not ID.fullmatch(mid) or key in mid:
            continue
        kinds = set()
        architecture = row.get("architecture")
        output = row.get("output_modalities", row.get("outputModalities",
                    architecture.get("output_modalities") if isinstance(architecture,dict) else None))
        if isinstance(output,list):
            kinds.update(x.lower() for x in output if isinstance(x,str) and x.lower() in TYPES)
        if isinstance(output,list) and "embeddings" in output:kinds.add("embedding")
        methods = row.get("supportedGenerationMethods")
        if isinstance(methods,list) and any(x in ("embedContent","batchEmbedContents") for x in methods):
            kinds.add("embedding")
        # Clearly identified families with no modality metadata; new/unclear IDs
        # remain unknown. Never turn the ID/name into a claim of entitlement.
        for pattern, kind in ((r"(^|[/._-])(sora|veo|video)([/._-]|$)", "video"),
                              (r"(^|[/._-])(imagen|image|dall-e)([/._-]|$)", "image"),
                              (r"(^|[/._-])(whisper|transcribe|transcription)([/._-]|$)", "transcription"),
                              (r"(^|[/._-])(tts|orpheus)([/._-]|$)", "speech"),
                              (r"(^|[/._-])(audio|speech|lyria|realtime)([/._-]|$)", "audio"),
                              (r"(^|[/._-])(embedding|embed)([/._-]|$)", "embedding"),
                              (r"(^|[/._-])(moderation|guard|safeguard)([/._-]|$)", "moderation"),
                              (r"^gemini-omni-1\.2-flash(?:-|$)", "video"),
                              (r"^gemini-nano-banana-", "image"),
                              (r"(^|[/._-])(live)([/._-]|$)", "realtime")):
            if not kinds and re.search(pattern,mid,re.I):
                kinds.add(kind)
        out[mid] = tuple(sorted(kinds))
        if len(out)>MAX_IDS:
            raise ValueError("Incomplete catalog: provider list exceeds the supported size.")


def public(captured, compatible):
    # A catalog may describe output types without chat compatibility. Keep
    # selection membership in the established session-bound connection.models.
    for mid in compatible:
        captured.setdefault(mid, ())
    return tuple((mid, ",".join(kinds) or ("text" if mid in compatible else "unknown"))
                 for mid,kinds in sorted(captured.items()))
