"""Conservative, dependency-free local Ollama model discovery and RAM profiling.

This module never installs a model, sends a prompt, or guesses available VRAM.
It consumes only bounded local metadata, and the caller owns all HTTP access.
"""
import os
import re
import sys

GIB = 1024 ** 3
MAX_TAG_BYTES = 262144
MAX_SHOW_BYTES = 1048576
MAX_MODELS = 128
MAX_SHOW_CHECKS = 3
LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}
_TAG = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9._-]*(?::[0-9]{1,5})?/)?(?:[A-Za-z0-9][A-Za-z0-9._-]*/){0,2}[A-Za-z0-9][A-Za-z0-9._-]*:[A-Za-z0-9][A-Za-z0-9._-]*\Z", re.ASCII)
# Exact, known text-model tags only. Installed custom/unknown models remain
# manually selectable, never automatically selected. No 'latest' or cloud tags.
AUTO_TEXT_MODELS = frozenset({
    "qwen3:0.6b", "qwen3:1.7b", "qwen3:4b", "qwen3:8b", "qwen3:14b", "qwen3:32b",
    "qwen2.5:0.5b", "qwen2.5:1.5b", "qwen2.5:3b", "qwen2.5:7b", "qwen2.5:14b", "qwen2.5:32b",
    "llama3.2:1b", "llama3.2:3b", "llama3.1:8b", "llama3.1:70b",
    "gemma3:1b", "gemma3:4b", "gemma3:12b", "gemma3:27b",
    "mistral:7b", "phi4-mini:3.8b",
})


def loopback_profile_enabled():
    # Hosted/account deployments and private operator endpoints keep their
    # existing operator-selected model policy; do not probe new destinations.
    return (os.getenv("BOT_HOSTED") != "1" and
            not os.getenv("RENDER") and not os.getenv("OXYGEN_UNIFIED_ENTRY") and
            os.getenv("BOT_OLLAMA_HOST", "127.0.0.1") in LOOPBACK_HOSTS)


def cloud_tag(name):
    # Ollama can expose remote/cloud-backed variants as locally listed tags.
    # Do not use a recognized cloud variant as a private on-device model.
    return isinstance(name, str) and bool(re.search(r"(?:^|[/:._-])cloud(?:$|[/:._-])", name, re.I))


def remote_metadata(row):
    keys = ("remote_model", "remote_host", "remoteModel", "remoteHost")
    details = row.get("details")
    return (any(bool(row.get(key)) for key in keys) or
            isinstance(details, dict) and any(bool(details.get(key)) for key in keys))


def parse_tags(data):
    """Return bounded exact local names and trustworthy positive size hints."""
    if not isinstance(data, dict) or not isinstance(data.get("models"), list):
        raise ValueError("Ollama returned an invalid model list. Retry or choose a model manually.")
    rows = data["models"]
    if len(rows) > MAX_MODELS:
        raise ValueError("The installed model list is too large to inspect safely. Narrow the list and retry.")
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("name") or row.get("model")
        if not isinstance(name, str) or len(name) > 160 or not _TAG.fullmatch(name):
            continue
        if cloud_tag(name) or remote_metadata(row):
            continue
        size = row.get("size")
        size = size if type(size) is int and 0 < size <= 512 * GIB else None
        if name in result and result[name] != size:
            # A conflicting duplicate is not a reliable automatic memory hint.
            size = None
        result[name] = size
    return dict(sorted(result.items()))


def capabilities(data):
    if not isinstance(data, dict) or remote_metadata(data):
        return []
    values = data.get("capabilities")
    if not isinstance(values, list) or len(values) > 32:
        return []
    return [v for v in values if isinstance(v, str) and len(v) <= 48 and v.isascii()]


def _read_positive(path):
    try:
        with open(path, encoding="ascii") as stream:
            raw = stream.read(128).strip()
        return int(raw) if raw.isdigit() else None
    except (OSError, ValueError, UnicodeError):
        return None


def available_ram_bytes():
    """Best-effort available physical RAM, never total RAM or invented VRAM."""
    try:
        if os.name == "nt":
            import ctypes
            class MemoryStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_uint32), ("dwMemoryLoad", ctypes.c_uint32)] + [
                    (name, ctypes.c_uint64) for name in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile",
                                                        "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual", "ullAvailExtendedVirtual")]
            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(status)
            return int(status.ullAvailPhys) if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)) else None
        available = None
        if sys.platform.startswith("linux"):
            try:
                with open("/proc/meminfo", encoding="ascii") as stream:
                    match = re.search(r"^MemAvailable:\s*(\d+)\s+kB\s*$", stream.read(32768), re.M)
                if match:
                    available = int(match.group(1)) * 1024
            except (OSError, ValueError, UnicodeError):
                pass
            # In a constrained local container, host MemAvailable can exceed
            # our cgroup allowance. The lower observed limit is conservative.
            limit = _read_positive("/sys/fs/cgroup/memory.max")
            used = _read_positive("/sys/fs/cgroup/memory.current")
            if limit and used is not None and available is not None:
                available = max(0, min(available, limit - used))
        if available is None and hasattr(os, "sysconf"):
            pages, size = os.sysconf("SC_AVPHYS_PAGES"), os.sysconf("SC_PAGE_SIZE")
            if pages > 0 and size > 0:
                available = pages * size
        return available if type(available) is int and available > 0 else None
    except (AttributeError, OSError, ValueError, OverflowError, TypeError):
        return None


def memory_estimate(size):
    # Reported size is an on-disk byte count, not a benchmark or a memory
    # guarantee. Use a generous headroom factor for weights/context/runtime.
    return 2 * size + GIB // 2


def safe_candidates(catalog, available):
    """Largest conservative fit first, deterministic tie by exact tag."""
    if type(available) is not int or available <= 0:
        return []
    # Always leave a full GiB and at least half the currently available RAM
    # for the OS, other applications and unmeasured runtime costs.
    budget = min(available // 2, max(0, available - GIB))
    eligible = [(name, size) for name, size in catalog.items()
                if name in AUTO_TEXT_MODELS and size is not None and memory_estimate(size) <= budget]
    return sorted(eligible, key=lambda item: (-item[1], item[0]))[:MAX_SHOW_CHECKS]


def recommendation_reason(name, size, available):
    return (f"Automatically selected installed {name}: reported model size {size/GIB:.1f} GiB, "
            f"conservative RAM estimate {memory_estimate(size)/GIB:.1f} GiB, "
            f"available RAM at selection {available/GIB:.1f} GiB. "
            "GPU memory is not measured; this is an estimate, not a performance guarantee. "
            "No model will be downloaded. You can choose another installed model in Model & API.")
