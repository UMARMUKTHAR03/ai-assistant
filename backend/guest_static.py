"""Serve the exact mounted guest build. Unrelated requests stay with the caller."""
import hashlib
import html
import json
import re
from pathlib import Path

PREFIX = "/oxygen-app/"
MIME = {"html":"text/html; charset=utf-8", "css":"text/css; charset=utf-8",
        "js":"application/javascript; charset=utf-8", "png":"image/png", "svg":"image/svg+xml"}
SAFE = re.compile(r"(?:[A-Za-z0-9][A-Za-z0-9_.-]*/)*[A-Za-z0-9][A-Za-z0-9_.-]*")

class GuestStatic:
    def __init__(self, dist):
        dist = Path(dist)
        base = (dist / "oxygen-app").resolve(strict=True)
        manifest = json.loads((dist / "single-host-manifest.json").read_text())
        if not isinstance(manifest, list) or len(manifest) > 100 or "index.html" not in manifest:
            raise ValueError("Invalid guest asset manifest")
        self.assets = {}
        for entry in manifest:
            if not isinstance(entry, str) or not SAFE.fullmatch(entry) or entry in self.assets:
                raise ValueError("Invalid guest asset path")
            filename = base / entry
            if filename.resolve(strict=True) != filename or not filename.is_file():
                raise ValueError("Guest asset is not a regular file")
            mime = MIME.get(filename.suffix.lstrip("."))
            if not mime or (mime.startswith("text/html") and entry != "index.html"):
                raise ValueError("Invalid guest asset type")
            self.assets[entry] = (mime, filename.read_bytes())
        # Only exact static JS/CSS bytes may receive long cache lifetimes.
        # HTML, images, missing assets and unversioned URLs remain no-store.
        self.versions = {
            entry: hashlib.sha256(payload).hexdigest()
            for entry, (mime, payload) in self.assets.items()
            if mime in (MIME["js"], MIME["css"])
        }

    def set_public_origin(self, origin):
        # Called only with the validated configured HTTPS origin (never Host).
        # Keep the two guest HTML path aliases canonical to the same document.
        mime, payload = self.assets["index.html"]
        def version_ref(match):
            entry = match.group(2).decode("ascii")
            if entry not in self.versions:
                return match.group(0)
            return match.group(1) + b"./" + match.group(2) + b"?v=" + self.versions[entry].encode("ascii") + b'"'
        payload = re.sub(rb'((?:src|href)=")\./([A-Za-z0-9_./-]+\.(?:js|css))"', version_ref, payload)
        if b'rel="canonical"' in payload or payload.count(b"</head>") != 1:
            raise ValueError("Unexpected guest canonical metadata")
        canonical = html.escape(origin + PREFIX, quote=True).encode("utf-8")
        self.assets["index.html"] = (mime, payload.replace(
            b"</head>", b'<link rel="canonical" href="' + canonical + b'">\n</head>', 1))

    def enable_signup(self):
        """Only the opt-in auth runtime rewrites existing signup CTAs in memory.
        The static build and default guest bytes remain untouched.
        """
        name = "index.html"
        mime, payload = self.assets[name]
        old_mode, new_mode = b'data-guest-auth="login"', b'data-guest-auth="signup"'
        old_cta = b'hidden data-signup-gate href="/auth/firebase/login"'
        if payload.count(old_mode) != 1 or old_cta not in payload:
            raise ValueError("Guest signup CTA changed; review routing.")
        self.assets[name] = (mime, payload.replace(old_mode, new_mode).replace(
            old_cta, b'href="/auth/firebase/login#signup"'))

    def handle(self, handler):
        path, _, query = handler.path.partition("?")
        if handler.command not in ("GET", "HEAD") or (path != PREFIX[:-1] and not path.startswith(PREFIX)):
            return False
        if path == PREFIX[:-1]:
            handler.send_response(308)
            handler.send_header("Location", PREFIX)
            self._finish(handler, "text/plain; charset=utf-8", b"")
            return True
        entry = path[len(PREFIX):] or "index.html"
        asset = self.assets.get(entry)
        version = getattr(self, "versions", {}).get(entry)
        # Never serve changed bytes under a previously immutable URL. A fresh
        # HTML response points at the new version; stale references fail closed.
        immutable = bool(version and query == "v=" + version)
        if version and query.startswith("v=") and not immutable:
            asset = None
        if asset is None:
            handler.send_response(404)
            asset = ("text/plain; charset=utf-8", b"Guest asset not found.\n")
        else:
            handler.send_response(200)
        self._finish(handler, *asset, immutable=immutable and asset[0] != MIME["html"])
        return True

    @staticmethod
    def _finish(handler, mime, payload, *, immutable=False):
        handler.send_header("Content-Type", mime)
        handler.send_header("Content-Length", str(len(payload)))
        handler.send_header("Cache-Control", "public, max-age=31536000, immutable" if immutable else "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("Referrer-Policy", "no-referrer")
        handler.send_header("Permissions-Policy", "microphone=(), camera=(), geolocation=()")
        if mime == MIME["html"]:
            # frame-ancestors requires a response header; the existing meta resource policy still applies.
            handler.send_header("Content-Security-Policy", "frame-ancestors 'none'")
            handler.send_header("X-Frame-Options", "DENY")
        handler.end_headers()
        if handler.command == "GET" and payload:
            handler.wfile.write(payload)
