"""One isolated Chromium session per assistant. Browser automation is read-only."""
from collections import Counter
from concurrent.futures import Future
from datetime import datetime, timezone
from http.client import HTTPSConnection
import ipaddress
import os
import queue
import re
import shutil
import socket
import unicodedata
from threading import BoundedSemaphore, Lock, Thread
from urllib.parse import quote_plus, urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, HTTPSHandler, Request

VIEWPORT = {"width": 1024, "height": 640}
# The hosted service has no general-purpose URL fetch endpoint. Only these
# curated public origins are available, with no credentials or cookie jar.
PUBLIC_SITES = frozenset("""
example.com www.example.com www.iana.org www.bing.com www.google.com
www.wikipedia.org en.wikipedia.org ta.wikipedia.org github.com github.githubassets.com
docs.github.com python.org www.python.org docs.python.org pypi.org
developer.mozilla.org www.w3.org www.rfc-editor.org www.nasa.gov
""".split())
_SLOTS = BoundedSemaphore(3)
# The free hosted instance shares 512 MiB with inference and request workers.
_HOSTED_SLOTS = BoundedSemaphore(1)
_HOSTED_IDLE_SECONDS = 120


def validate_http_url(raw):
    text = raw.strip() if isinstance(raw, str) else ""
    if not text or len(text) > 2048 or any(ord(c) < 32 for c in text) or "\\" in text:
        raise ValueError("Enter a URL or search query.")
    if "://" not in text:
        if re.match(r"^(?:javascript|file|data|about|blob|mailto):", text, re.I):
            raise ValueError("Only HTTP and HTTPS addresses are allowed.")
        if "." in text and " " not in text:
            text = "https://" + text
        else:
            return "https://www.bing.com/search?q=" + quote_plus(text)
    parsed = urlsplit(text)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
        raise ValueError("Enter a public HTTP or HTTPS address without credentials.")
    return text


def check_public(url):
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc.lower() not in PUBLIC_SITES:
        raise ValueError("This hosted browser allows HTTPS on selected public sites only. Try github.com or docs.python.org.")
    return url


def _letter_scripts(text):
    """Conservative script counts, not language identification or translation."""
    counts = Counter()
    for character in text:
        if not character.isalpha():
            continue
        name = unicodedata.name(character, "")
        # Treat the scripts used together in Chinese/Japanese/Korean search as
        # compatible; a short brand name can otherwise distort the signal.
        script = name.split(" ", 1)[0]
        if script in {"CJK", "HIRAGANA", "KATAKANA", "HANGUL", "IDEOGRAPHIC", "BOPOMOFO"}:
            script = "EAST_ASIAN"
        if script and script != "MODIFIER":
            counts[script] += 1
    return counts


def _query_result_rank(query, item):
    """Return a deterministic relevance rank, or None for a clear script mismatch.

    Keep exact provider text and URL. English technical references are still
    useful for multilingual queries; matching-script results rank first.
    Short or ambiguous snippets are not treated as reliable language signals.
    """
    scripts = _letter_scripts(query)
    title, detail = item["title"], item["detail"]
    if scripts:
        compatible = set(scripts) | {"LATIN"}
        # Language names in a Latin-script query may explicitly request
        # non-Latin content (e.g. "Japanese subtitles" or "Tamil news").
        explicit_scripts = {
            "tamil":"TAMIL", "chinese":"EAST_ASIAN", "mandarin":"EAST_ASIAN",
            "japanese":"EAST_ASIAN", "korean":"EAST_ASIAN",
            "hindi":"DEVANAGARI", "arabic":"ARABIC", "russian":"CYRILLIC",
            "hebrew":"HEBREW", "thai":"THAI", "greek":"GREEK",
        }
        requested = {script for language, script in explicit_scripts.items()
                     if re.search(r"\b" + language + r"\b", query, re.I)}
        compatible |= requested
        for text in (title, detail):
            counts = _letter_scripts(text)
            total = sum(counts.values())
            foreign = sum(count for script, count in counts.items() if script not in compatible)
            if foreign >= 4 and total and foreign / total >= .6:
                return None
        combined = _letter_scripts(title + " " + detail)
        nonlatin_query = (set(scripts) | requested) - {"LATIN"}
        language_match = int(bool(nonlatin_query & set(combined))) if nonlatin_query else 0
    else:
        language_match = 0
    # Do not demand literal keywords for every valid hit; related synonyms can
    # be useful. Give an exact title, phrase, domain label and token overlap
    # precedence over unrelated items while retaining provider order for ties.
    normalized = " ".join(query.casefold().split())
    words = set(re.findall(r"[^\W_]+", normalized, re.UNICODE))
    title_words = set(re.findall(r"[^\W_]+", title.casefold(), re.UNICODE))
    detail_words = set(re.findall(r"[^\W_]+", detail.casefold(), re.UNICODE))
    parsed = urlsplit(item["url"])
    host_labels = set((parsed.hostname or "").casefold().split("."))
    title_normalized = " ".join(title.casefold().split())
    return (language_match,
            int(bool(normalized) and normalized in host_labels),
            int(bool(normalized) and normalized == title_normalized),
            int(bool(normalized) and normalized in title_normalized),
            len(words & title_words), len(words & detail_words))


def visible_search_results(results, query="", *, managed_available=True):
    """Return vetted public HTTPS URLs with independent managed-browser scope.

    A result being displayable or externally openable never authorizes the
    server to navigate there. Managed Chromium keeps its existing strict
    allowlist and private-network/redirect protection.
    """
    items, seen = [], set()
    for result in results:
        if not isinstance(result, dict):
            continue
        raw = result.get("url", "")
        if not isinstance(raw,str) or len(raw)>2048 or raw!=raw.strip() or "\\" in raw or any(c.isspace() or unicodedata.category(c)[0]=="C" for c in raw):
            continue
        try:
            parsed=urlsplit(raw)
            host=parsed.hostname
            authority=re.match(r"https://([a-z0-9.-]+)(?::443)?(?:[/?#]|$)", raw, re.I)
            if (not authority or authority.group(1).lower()!=host or parsed.scheme!="https" or not host or parsed.username is not None or parsed.password is not None
                or parsed.port not in (None,443) or "." not in host or host.endswith((".localhost",".local",".internal",".test",".invalid",".onion",".home.arpa"))
                or len(host)>253 or any(not label or len(label)>63 or label.startswith("-") or label.endswith("-") for label in host.split("."))
                or not re.fullmatch(r"[a-zA-Z0-9.-]+", host)
                # Refuse numeric/ambiguous terminal labels that WHATWG URL
                # parsers may interpret as alternate IPv4 notation.
                or not re.match(r"[a-z]", host.rsplit(".",1)[-1], re.I)
                or re.fullmatch(r"0x[0-9a-f]+", host.rsplit(".",1)[-1], re.I)):
                continue
            try:
                ipaddress.ip_address(host)
                continue
            except ValueError:
                pass
            if any(not isinstance(result.get(field), str) for field in ("title","detail","publisher")):
                continue
            try:
                check_public(raw)
                allowed=True
            except ValueError:
                allowed=False
            if raw in seen:
                continue
            item={"title":result["title"][:240], "url":raw, "detail":result["detail"][:500],
                  "publisher":result["publisher"][:80], "browserAllowed":allowed and managed_available}
            rank = _query_result_rank(query, item) if query else ()
            if rank is None:
                continue
            seen.add(raw)
            items.append((rank,item))
        except (ValueError, KeyError, TypeError):
            continue
    items.sort(key=lambda pair:pair[0], reverse=True)
    return [item for _,item in items]

def public_ipv4(hostname):
    if hostname not in PUBLIC_SITES:
        raise ValueError("This site is outside the hosted browser's public site list.")
    addresses = socket.getaddrinfo(hostname, 443, socket.AF_INET, socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(info[4][0]).is_global for info in addresses):
        raise ValueError("A private network address was blocked.")
    return addresses[0][4][0]


class PublicHTTPSConnection(HTTPSConnection):
    def connect(self):
        # Direct connections pin the validated IP while retaining TLS hostname
        # verification. With an operator-configured CONNECT proxy, leave its
        # connection intact: the proxy resolves only the approved named origin.
        if self._tunnel_host:
            public_ipv4(self._tunnel_host)
        else:
            ip = public_ipv4(self.host)
            self._create_connection = lambda address, *args: socket.create_connection((ip, 443), *args)
        super().connect()


class PublicHTTPSHandler(HTTPSHandler):
    def https_open(self, request):
        return self.do_open(PublicHTTPSConnection, request, context=self._context)


class PublicRedirects(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return super().redirect_request(request, fp, code, msg, headers, check_public(urljoin(request.full_url, newurl)))


class PublicReader:
    """Serve bounded GET responses into Chromium with all its direct networking denied."""

    def __init__(self):
        self.opener = build_opener(PublicHTTPSHandler(), PublicRedirects())
        self.resources = 0
        self.error = ""

    def __call__(self, route):
        request = route.request
        main = request.resource_type == "document" and not request.frame.parent_frame
        try:
            if request.method != "GET":
                return route.abort()
            if main:
                self.resources = 0
                self.error = ""
            elif request.resource_type != "stylesheet" or self.resources >= 3:
                return route.abort()
            self.resources += 1
            url = check_public(request.url)
            with self.opener.open(Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; DotReader/1.0)"}), timeout=5) as response:
                if response.url != url:
                    # Render relative links under the destination origin.
                    return route.fulfill(status=302, headers={"location": check_public(response.url)})
                mime = response.headers.get_content_type()
                if mime not in ({"text/html", "text/plain", "application/json"} if main else {"text/css"}):
                    raise ValueError("This file type is unavailable in hosted reading mode.")
                data = response.read(3_000_001)
                if len(data) > 3_000_000:
                    raise ValueError("Page is larger than 3 MB.")
                route.fulfill(status=200, body=data, content_type=response.headers["Content-Type"], headers={
                    "Content-Security-Policy": "default-src 'none'; style-src https: 'unsafe-inline'; form-action https://www.bing.com https://www.google.com; frame-src 'none'; base-uri 'self'",
                    "X-Content-Type-Options": "nosniff",
                    "Referrer-Policy": "no-referrer",
                })
        except Exception as exc:
            if main:
                self.error = str(exc) if isinstance(exc, ValueError) else "This website could not be loaded in hosted reading mode."
            route.abort()


class DotBrowserManager:
    def __init__(self):
        self.hosted = os.getenv("BOT_HOSTED") == "1"
        # Render's partial release explicitly disables hosted Chromium until
        # its real sandbox runtime is verified. Local installs retain their
        # pre-existing behavior; CI can exercise the sandboxed worker itself.
        self.enabled = not self.hosted or os.getenv("BOT_HOSTED_BROWSER_ENABLED", "1") == "1"
        self._lock = Lock()
        self._tasks = queue.Queue(24)
        self._thread = None
        self._reset()

    def _reset(self):
        self._active = False
        self._control = "dot"
        self._last_url = "about:blank"
        self._last_title = "New tab"
        self._last_jpeg = b""
        self._reader = None

    def status(self):
        return {"active": self._active, "control": self._control, "url": self._last_url,
                "title": self._last_title, "restricted": self.hosted, "managedAvailable": self.enabled, **VIEWPORT}

    def _require_enabled(self):
        if not self.enabled:
            raise ValueError("Hosted browser control is temporarily unavailable. Use public search or open a result in your browser.")

    def _submit(self, fn, timeout=28):
        self._require_enabled()
        fut = Future()
        with self._lock:
            if self._tasks.full():
                raise ValueError("The browser is busy. Try again shortly.")
            self._tasks.put_nowait((fn, fut))
            if self._thread is None:
                self._thread = Thread(target=self._worker_loop, daemon=True, name="dot-browser")
                self._thread.start()
        try:
            return fut.result(timeout=timeout)
        except TimeoutError:
            fut.cancel()
            raise ValueError("Browser timed out. Try refreshing the page.") from None

    def _worker_loop(self):
        slots = _HOSTED_SLOTS if self.hosted else _SLOTS
        acquired = slots.acquire(blocking=False)
        startup_error = "Chromium is unavailable. Check installation or retry later."
        try:
            if not acquired:
                startup_error = "The hosted browser is busy. Close another browser session or retry shortly."
                return
            from playwright.sync_api import sync_playwright
            with sync_playwright() as pw:
                args = []
                if self.hosted:
                    args = ["--proxy-server=127.0.0.1:0", "--proxy-bypass-list=<-loopback>",
                            "--host-resolver-rules=MAP * ~NOTFOUND", "--disable-quic"]
                # Prefer the browser matched to Playwright over system snap wrappers.
                bundled = pw.chromium.executable_path
                executable = bundled if os.path.isfile(bundled) else shutil.which("chromium")
                browser = pw.chromium.launch(headless=True, executable_path=executable,
                                             chromium_sandbox=self.hosted, args=args)
                context = browser.new_context(viewport=VIEWPORT, java_script_enabled=not self.hosted,
                                              service_workers="block", accept_downloads=False)
                context.set_default_timeout(8000)
                if self.hosted:
                    self._reader = PublicReader()
                    context.route("**/*", self._reader)
                page = context.new_page()
                context.on("page", lambda p: p.close() if p != page else None)
                self._active = True
                while True:
                    try:
                        item = self._tasks.get(timeout=_HOSTED_IDLE_SECONDS if self.hosted else 600)
                    except queue.Empty:
                        break
                    if item is None:
                        break
                    fn, fut = item
                    if not fut.set_running_or_notify_cancel():
                        continue
                    try:
                        result = fn(page)
                        fut.set_result(result)
                    except ValueError as exc:
                        fut.set_exception(exc)
                    except Exception:
                        message = self._reader.error if self._reader else ""
                        fut.set_exception(ValueError(message or "Could not complete the browser action. Try another page."))
                browser.close()
        except Exception as exc:
            # Never send a Chromium process log or local file paths to a client.
            import logging
            logging.getLogger(__name__).warning("Browser worker stopped (%s)", type(exc).__name__)
        finally:
            if acquired:
                slots.release()
            with self._lock:
                self._reset()
                self._thread = None
                while not self._tasks.empty():
                    item = self._tasks.get_nowait()
                    if item and not item[1].done():
                        item[1].set_exception(ValueError(startup_error))

    def _refresh_meta(self, page):
        self._last_url = page.url if page.url.startswith(("https://", "http://")) else "about:blank"
        self._last_title = page.title()[:200] or self._last_url

    def _require(self, actor):
        if actor != self._control:
            raise ValueError("Return control before asking the assistant to browse." if actor == "dot"
                             else "Take over the browser first.")

    def require_search(self, actor):
        self._require(actor)

    def navigate(self, url_or_query, actor="dot"):
        self._require_enabled()
        target = validate_http_url(url_or_query)
        if self.hosted:
            check_public(target)

        # Reject invalid ownership without paying Chromium startup cost.
        # Recheck in the worker in case control changed while queued.
        self._require(actor)

        def go(page):
            self._require(actor)
            self._last_jpeg = b""
            page.goto(target, wait_until="domcontentloaded", timeout=18_000)
            self._refresh_meta(page)
            return self.status()
        return self._submit(go)

    def screenshot(self):
        if not self.enabled or not self._active:
            return None

        def snap(page):
            self._refresh_meta(page)
            self._last_jpeg = page.screenshot(type="jpeg", quality=80)
            return self._last_jpeg
        return self._submit(snap)

    def cached_screenshot(self):
        return self._last_jpeg if self.enabled else b""

    def set_control(self, control):
        self._require_enabled()
        if control not in ("dot", "user"):
            raise ValueError("Control must be 'dot' or 'user'.")

        with self._lock:
            if self._thread is None:
                self._control = control
                return self.status()

        def transfer(page):
            self._control = control
            return self.status()
        return self._submit(transfer)

    def interact(self, action, payload):
        self._require_enabled()
        self._require("user")
        if self.hosted and (action == "type" or (action == "key" and payload.get("key") not in (
                "Enter", "Tab", "Shift+Tab", "Escape", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
                "Home", "End", "PageDown", "PageUp"))):
            raise ValueError("Hosted reading mode does not accept text entry. Open the official site separately for sign-in or forms.")

        def act(page):
            self._require("user")
            if action == "click":
                x, y = float(payload["x"]), float(payload["y"])
                if not 0 <= x < VIEWPORT["width"] or not 0 <= y < VIEWPORT["height"]:
                    raise ValueError("Click inside the page.")
                page.mouse.click(x, y)
            elif action == "type":
                page.keyboard.insert_text(str(payload.get("text", ""))[:1500])
            elif action == "key":
                key = payload.get("key")
                if key not in ("Enter", "Tab", "Shift+Tab", "Escape", "ArrowUp", "ArrowDown", "ArrowRight",
                               "ArrowLeft", "Home", "End", "PageDown", "PageUp", "Delete", "Backspace", "Control+a"):
                    raise ValueError("Unsupported key.")
                page.keyboard.press(key)
            elif action == "scroll":
                page.mouse.wheel(float(payload.get("dx", 0)), float(payload.get("dy", 240)))
            elif action in ("back", "forward", "reload"):
                op = {"back": page.go_back, "forward": page.go_forward, "reload": page.reload}[action]
                op(wait_until="domcontentloaded", timeout=15_000)
            else:
                raise ValueError("Unsupported browser action.")
            self._refresh_meta(page)
            return self.status()
        return self._submit(act)

    def read_text(self, limit=3000, *, actor=None):
        self._require_enabled()
        if actor:
            self._require(actor)
        if not self._active:
            return ""

        def read(page):
            if actor:
                self._require(actor)
            self._refresh_meta(page)
            return " ".join(page.locator("body").inner_text().split())[:limit]
        return self._submit(read)

    def evidence(self, message):
        """Only explicit requests attach page content to the current model turn."""
        match = re.fullmatch(r"(?:/browse|browse|open in (?:the |your )?browser)\s+(.+)", message, re.I)
        if match:
            self.navigate(match[1])
        elif not re.search(r"\b(?:current browser page|page in (?:your |the )?browser)\b", message, re.I):
            return None
        text = self.read_text(5000, actor="dot")
        if not text or self._last_url == "about:blank":
            raise ValueError("Open a readable page in the browser first.")
        return {"title": self._last_title, "url": self._last_url, "publisher": "Browser · retrieved",
                "published": datetime.now(timezone.utc).isoformat(), "detail": text}

    def close(self):
        with self._lock:
            thread = self._thread
            if thread:
                self._tasks.put(None)
            else:
                self._reset()
        if thread:
            thread.join(timeout=5)
