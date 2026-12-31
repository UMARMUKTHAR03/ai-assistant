"""Optional, digest-pinned, same-origin browser speech assets. No audio API."""
import hashlib
import json
import logging
import os
import re
import stat
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit

PREFIX = "/tinyasr/"
REVISION = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"
ASSET_PREFIX = PREFIX + "assets/" + REVISION + "/"
CATALOG_SHA = "f12060d5e8a2e2fb7e8adc8697b2a7be064518d6e6587e5eb5395a3309a5cc9a"
WORKER_SHA = "ca750cde7ceb6385a6c392335422cd6197585ca2186689be1eb9647464662d8b"
LICENSES = {
    "LICENSE.tinyasr": "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
    "LICENSE.silero": "2e63e9a38b6e8fc0c7bc37ce174caca1862870856c6daf5697cfb785e925520b",
}
MAX_ASSET_BYTES = 50 * 1024 * 1024
logger = logging.getLogger(__name__)


def _digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def load_manifest(static):
    static = Path(static)
    data = (static / "catalog.json").read_bytes()
    worker = (static / "worker.js").read_bytes()
    if _digest_bytes(data) != CATALOG_SHA or _digest_bytes(worker) != WORKER_SHA:
        raise ValueError("TinyASR static digest mismatch")
    catalog = json.loads(data)
    if (catalog["upstream"] != REVISION or len(catalog["assets"]) > 50
            or not catalog["assets"]):
        raise ValueError("TinyASR catalog mismatch")
    for name, info in catalog["assets"].items():
        if (not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,79}", name) or not
                isinstance(info["bytes"], int) or not 1 <= info["bytes"] <= MAX_ASSET_BYTES
                or not re.fullmatch(r"[0-9a-f]{64}", info["sha256"])):
            raise ValueError("Invalid TinyASR asset metadata")
    return catalog, data, worker


def _regular_stat(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or path.resolve(strict=True) != path:
        raise ValueError("TinyASR assets must be ordinary files")
    return st


def _identity(st):
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def _open_asset(path, expected_size):
    before = _regular_stat(path)
    if before.st_size != expected_size:
        raise ValueError("TinyASR asset size mismatch")
    # NOFOLLOW and NONBLOCK guard file substitution on platforms providing
    # them; compare file identity and digest on *all* platforms.
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(path, flags)
    try:
        actual = os.fstat(fd)
        if not stat.S_ISREG(actual.st_mode) or _identity(actual) != _identity(before):
            raise ValueError("TinyASR asset changed before verification")
        return os.fdopen(fd, "rb"), _identity(actual)
    except BaseException:
        os.close(fd)
        raise


def verify_asset(path, info):
    with_file, identity = _open_asset(path, info["bytes"])
    with with_file as f:
        sha = hashlib.file_digest(f, "sha256").hexdigest()
        if sha != info["sha256"] or _identity(os.fstat(f.fileno())) != identity:
            raise ValueError("TinyASR asset digest mismatch")
    return identity


class TinyASRAssets:
    def __init__(self, directory, static):
        self.catalog, self.catalog_bytes, self.worker = load_manifest(static)
        self.licenses = {name: (Path(static) / name).read_bytes() for name in LICENSES}
        if any(_digest_bytes(data) != LICENSES[name] for name, data in self.licenses.items()):
            raise ValueError("TinyASR license digest mismatch")
        self.directory = Path(directory)
        if (not self.directory.is_absolute() or self.directory.resolve(strict=True) != self.directory
                or not self.directory.is_dir()):
            raise ValueError("TinyASR needs an absolute ordinary asset directory")
        self.identities = {}
        for name, info in self.catalog["assets"].items():
            self.identities[name] = verify_asset(self.directory / name, info)
        # At most two hashed byte snapshots in memory. Work never queues
        # behind unlimited active downloads on small free hosted instances.
        self.download_slots = BoundedSemaphore(2)
        self.valid = True

    def available(self):
        if not self.valid:
            return False
        try:
            for name, identity in self.identities.items():
                if _identity(_regular_stat(self.directory / name)) != identity:
                    raise ValueError("TinyASR asset changed after startup")
        except (OSError, ValueError):
            self.valid = False
            logger.warning("TinyASR assets changed; disabled until a verified restart.")
        return self.valid

    def snapshot(self, name):
        info = self.catalog["assets"][name]
        try:
            f, identity = _open_asset(self.directory / name, info["bytes"])
            with f:
                if identity != self.identities[name]:
                    raise ValueError("TinyASR asset changed after startup")
                data = f.read(info["bytes"] + 1)
                if (len(data) != info["bytes"] or _digest_bytes(data) != info["sha256"]
                        or _identity(os.fstat(f.fileno())) != identity):
                    raise ValueError("TinyASR asset integrity mismatch")
            return data
        except (OSError, ValueError):
            self.valid = False
            logger.warning("TinyASR asset integrity check failed; disabled until a verified restart.")
            return None


def from_env(env, static):
    directory = env.get("BOT_TINYASR_ASSET_DIR")
    if not directory:
        return None
    try:
        return TinyASRAssets(directory, static)
    except (OSError, ValueError, KeyError, TypeError):
        # Do not print file paths or local configuration. Existing voice
        # methods stay available when this optional method is unavailable.
        logger.warning("TinyASR assets not fully verified; local browser speech disabled.")
        return None


def _request_origin(handler):
    """Only the already configured HTTPS origin, or existing exact loopback."""
    server = handler.server
    unified = getattr(server, "oxygen_unified", None)
    candidate = getattr(unified, "origin", None)
    if not candidate:
        candidate = getattr(getattr(server, "accounts", None), "origin", None)
    if candidate:
        try:
            u = urlsplit(candidate)
            loopback = not unified and u.scheme == "http" and u.hostname == "127.0.0.1"
            if ((u.scheme != "https" and not loopback) or not u.hostname or u.username or u.password or u.path
                    or u.query or u.fragment or not re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", u.netloc)
                    or (u.port is not None and not 0 < u.port <= 65535)):
                return None
        except ValueError:
            return None
    else:
        if getattr(server, "accounts", None) or server.server_address[0] != "127.0.0.1":
            return None
        port = server.server_port
        candidate = "http://127.0.0.1" + (f":{port}" if port != 80 else "")
    host = urlsplit(candidate).netloc
    if (handler.headers.get_all("Host") != [host]
            or handler.headers.get_all("Origin") not in (None, [candidate])
            or handler.headers.get_all("Sec-Fetch-Site") not in (None, ["same-origin"], ["none"])):
        return None
    return candidate


DENY_POLICY = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; object-src 'none'"


def _respond(handler, status, body=b"", *, content_type="text/plain; charset=utf-8",
             length=None, immutable=False, policy=DENY_POLICY, extra=()):
    handler.send_response(status)
    headers = (
        ("Content-Type", content_type), ("Content-Length", str(len(body) if length is None else length)),
        ("Cache-Control", "public, max-age=31536000, immutable" if immutable else "no-store"),
        ("Content-Security-Policy", policy),
        ("Permissions-Policy", "microphone=(), camera=(), geolocation=()"),
        ("Referrer-Policy", "no-referrer"), ("X-Content-Type-Options", "nosniff"),
        ("Cross-Origin-Resource-Policy", "same-origin"), ("Accept-Ranges", "none"),
        ("X-Robots-Tag", "noindex, nofollow"),
    ) + tuple(extra)
    for key, value in headers:
        handler.send_header(key, value)
    handler.end_headers()
    if handler.command != "HEAD" and body:
        try:
            handler.wfile.write(body)
        except OSError:
            handler.close_connection = True


def handle(handler):
    path = handler.path
    raw_path = path.partition("?")[0]
    if not (raw_path == PREFIX[:-1] or raw_path.startswith(PREFIX)):
        return False
    # Intercept the reserved prefix before auth routing or POST body admission.
    # No request cookies are ever read and no server-side state or uploads.
    if handler.command not in ("GET", "HEAD"):
        handler.close_connection = True
        _respond(handler, 405, b"Method not allowed.\n", extra=(("Allow", "GET, HEAD"),))
        return True
    if (handler.headers.get_all("Content-Length") not in (None, ["0"])
            or handler.headers.get_all("Transfer-Encoding") is not None
            or handler.headers.get_all("Content-Encoding") is not None):
        handler.close_connection = True
        _respond(handler, 400, b"TinyASR does not accept request bodies.\n")
        return True
    service = getattr(handler.server, "tinyasr_assets", None)
    if not service:
        _respond(handler, 404, b"TinyASR unavailable.\n")
        return True
    origin = _request_origin(handler)
    if not origin:
        _respond(handler, 403, b"Open ChatTPG at its own address.\n")
        return True
    if path != raw_path or not service.available():
        _respond(handler, 404, b"TinyASR unavailable.\n")
        return True
    name = path[len(ASSET_PREFIX):] if path.startswith(ASSET_PREFIX) else None
    info = service.catalog["assets"].get(name)
    if path == PREFIX + "catalog.json":
        data, mime = service.catalog_bytes, "application/json; charset=utf-8"
        policy = DENY_POLICY
    elif path == PREFIX + "worker.js":
        data, mime = service.worker, "text/javascript; charset=utf-8"
        # Dedicated worker policy only. Do not add unsafe-eval or change
        # workspace or guest CSP. No child workers, external origin or API.
        policy = (DENY_POLICY + "; script-src 'wasm-unsafe-eval'; worker-src 'none'; connect-src "
                  + origin + ASSET_PREFIX)
    elif path.startswith(PREFIX) and path[len(PREFIX):] in service.licenses:
        data, mime = service.licenses[path[len(PREFIX):]], "text/plain; charset=utf-8"
        policy = DENY_POLICY
    elif info:
        data, mime = None, "application/wasm" if name.endswith(".wasm") else "application/octet-stream"
        policy = DENY_POLICY
    else:
        _respond(handler, 404, b"TinyASR asset not found.\n")
        return True
    length = info["bytes"] if info else len(data)
    if handler.headers.get_all("Range") is not None:
        _respond(handler, 416, extra=(("Content-Range", f"bytes */{length}"),))
        return True
    if handler.command == "HEAD":
        _respond(handler, 200, content_type=mime, length=length, immutable=bool(info), policy=policy)
        return True
    if not info:
        _respond(handler, 200, data, content_type=mime, policy=policy)
        return True
    if not service.download_slots.acquire(blocking=False):
        _respond(handler, 429, b"TinyASR asset delivery is busy. Retry shortly.\n",
                 extra=(("Retry-After", "2"),))
        return True
    try:
        if not service.valid:
            _respond(handler, 404, b"TinyASR unavailable.\n")
            return True
        data = service.snapshot(name)
        if data is None:
            _respond(handler, 404, b"TinyASR unavailable.\n")
            return True
        # Snapshot itself is immutable verified bytes, avoiding a file
        # mutation race between hash verification and network delivery.
        _respond(handler, 200, data, content_type=mime, immutable=True)
    finally:
        service.download_slots.release()
    return True
