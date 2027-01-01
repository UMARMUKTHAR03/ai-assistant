"""One-shot, direct HTTPS reads for the existing fixed public source routes."""

import ipaddress
import queue
import re
import socket
import ssl
from threading import BoundedSemaphore, Thread
from time import monotonic
from urllib.parse import unquote, urlsplit

import certifi
import httpcore


FEED_HOST = "feeds.bbci.co.uk"
FEEDS = {"news": "/news/world/rss.xml", "cricket": "/sport/cricket/rss.xml"}
WIKI_HOSTS = {"en": "en.wikipedia.org", "ta": "ta.wikipedia.org"}
FEED_LIMIT = 512 * 1024
USER_AGENT = "DotAssistant/1.0 (+https://github.com/UMARMUKTHAR03/ai-assistant)"

_EXACT = {
    FEED_HOST: frozenset(FEEDS.values()),
    "api.openalex.org": {"/works"},
    "api.open-meteo.com": {"/v1/forecast"},
    "geocoding-api.open-meteo.com": {"/v1/search"},
    "sportscore.com": {"/api/widget/matches/"},
    **{host: {"/w/api.php"} for host in WIKI_HOSTS.values()},
}
_PREFIX = {"api.frankfurter.dev": "/v2/rate/",
           **{host: "/api/rest_v1/page/summary/" for host in WIKI_HOSTS.values()}}
_TIMEOUT = 6.0
_DNS_TIMEOUT = 2.0
_DNS_SLOTS = BoundedSemaphore(4)
_MAX_RECORDS = 32
# Include HTTP framing and bounded header overhead, not just decoded body.
_MAX_WIRE = 2 * FEED_LIMIT + 128 * 1024

# Explicit exceptions cover special-use classifications that differ among
# Python versions. Restrict IPv6 to the currently allocated global unicast
# block, excluding transition/documentation ranges within it.
_V4_SPECIAL = tuple(map(ipaddress.ip_network, ("192.0.0.0/24", "192.88.99.0/24")))
_V6_UNICAST = ipaddress.ip_network("2000::/3")
_V6_SPECIAL = tuple(map(ipaddress.ip_network, ("2001::/23", "2001:db8::/32", "2002::/16", "3fff::/20")))


class PublicReadError(Exception):
    """Only fixed diagnostic enums leave the transport boundary."""
    def __init__(self, reason):
        self.reason = reason if reason in ("unsupported", "dns", "network", "timeout", "invalid_response") else "invalid_response"
        super().__init__(self.reason)


def approved_source_host(url):
    """Return the approved original authority, or None; never resolve here."""
    if (not isinstance(url, str) or not url.startswith("https://") or len(url) > 4096
            or not url.isascii() or any(ord(c) <= 32 or ord(c) == 127 for c in url)
            or "\\" in url or re.search(r"%(?![0-9a-fA-F]{2})", url)):
        return None
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if (parsed.scheme != "https" or not host or parsed.netloc.lower() != host
                or parsed.fragment or "#" in url):
            return None
        # Reject traversal/control ambiguity while still allowing percent-encoded
        # UTF-8 titles and encoded '/' in Wikipedia titles.
        path = unquote(parsed.path, errors="strict")
        # Check nested encodings of path delimiters, dots, percent signs and
        # controls without interpreting literal percent-like title text as
        # another UTF-8 sequence (e.g. a legitimate title containing "%FF").
        for _ in range(4):
            if ("\\" in path or any(ord(c) < 32 or ord(c) == 127 for c in path)
                    or any(p in (".", "..") for p in path.split("/"))):
                return None
            decoded = re.sub(r"%([0-9a-fA-F]{2})",
                             lambda m: chr(int(m[1], 16)) if int(m[1], 16) in
                             (0x25, 0x2e, 0x2f, 0x5c, 0x7f) or int(m[1], 16) < 32 else m[0],
                             path)
            if decoded == path:
                break
            path = decoded
        else:
            return None
        if parsed.path in _EXACT.get(host, ()) or (
                host in _PREFIX and parsed.path.startswith(_PREFIX[host])):
            return host
    except (ValueError, UnicodeError):
        pass
    return None


def _remaining(deadline, cap=None):
    value = deadline - monotonic()
    if value <= 0:
        raise PublicReadError("timeout")
    return value if cap is None else min(cap, value)


def _validated_addresses(records):
    """Validate every returned address before starting any connection."""
    if not isinstance(records, (tuple, list)) or not 1 <= len(records) <= _MAX_RECORDS:
        raise PublicReadError("dns")
    out = []
    try:
        for family, kind, proto, _, address in records:
            if (family not in (socket.AF_INET, socket.AF_INET6) or kind != socket.SOCK_STREAM
                    or proto not in (0, socket.IPPROTO_TCP) or not isinstance(address, tuple)
                    or len(address) != (2 if family == socket.AF_INET else 4)
                    or address[1] != 443 or not isinstance(address[0], str) or "%" in address[0]):
                raise ValueError
            ip = ipaddress.ip_address(address[0])
            if (ip.version != (4 if family == socket.AF_INET else 6)
                    or not ip.is_global or ip.is_private or ip.is_reserved
                    or ip.is_multicast or ip.is_loopback or ip.is_link_local or ip.is_unspecified):
                raise ValueError
            if family == socket.AF_INET6:
                if (address[2:] != (0, 0) or ip.is_site_local or ip not in _V6_UNICAST
                        or any(ip in network for network in _V6_SPECIAL)):
                    raise ValueError
                sockaddr = (str(ip), 443, 0, 0)
            else:
                if any(ip in network for network in _V4_SPECIAL):
                    raise ValueError
                sockaddr = (str(ip), 443)
            pair = (family, sockaddr)
            if pair not in out:
                out.append(pair)
    except (ValueError, TypeError, IndexError):
        raise PublicReadError("dns") from None
    return out


def _resolve(host, deadline):
    # getaddrinfo itself has no portable cancellation deadline. A fixed slot
    # cap and daemon worker bound outstanding resolver calls. Only the caller
    # can connect; results arriving after it times out are never used.
    dns_deadline = min(deadline, monotonic() + _DNS_TIMEOUT)
    _remaining(dns_deadline)
    if not _DNS_SLOTS.acquire(blocking=False):
        raise PublicReadError("timeout")
    result = queue.Queue(maxsize=1)

    def resolve():
        try:
            try:
                records = socket.getaddrinfo(host, 443, socket.AF_UNSPEC, socket.SOCK_STREAM,
                                             socket.IPPROTO_TCP)
            except Exception:
                records = None
            result.put_nowait(records)
        finally:
            _DNS_SLOTS.release()

    try:
        Thread(target=resolve, daemon=True, name="public-source-dns").start()
    except (RuntimeError, OSError):
        _DNS_SLOTS.release()
        raise PublicReadError("dns") from None
    try:
        records = result.get(timeout=_remaining(dns_deadline))
    except queue.Empty:
        raise PublicReadError("timeout") from None
    _remaining(dns_deadline)
    return _validated_addresses(records)


class _DeadlineStream(httpcore.NetworkStream):
    def __init__(self, sock, host, deadline):
        self.sock, self.host, self.deadline = sock, host, deadline
        self.received = 0

    def read(self, max_bytes, timeout=None):
        try:
            self.sock.settimeout(_remaining(self.deadline, timeout))
            data = self.sock.recv(min(max_bytes, _MAX_WIRE - self.received + 1))
            _remaining(self.deadline)
        except TimeoutError:
            raise PublicReadError("timeout") from None
        except OSError:
            raise PublicReadError("network") from None
        self.received += len(data)
        if self.received > _MAX_WIRE:
            raise PublicReadError("invalid_response")
        return data

    def write(self, buffer, timeout=None):
        try:
            self.sock.settimeout(_remaining(self.deadline, timeout))
            self.sock.sendall(buffer)
            _remaining(self.deadline)
        except TimeoutError:
            raise PublicReadError("timeout") from None
        except OSError:
            raise PublicReadError("network") from None

    def start_tls(self, ssl_context, server_hostname=None, timeout=None):
        if (server_hostname != self.host or not ssl_context.check_hostname
                or ssl_context.verify_mode != ssl.CERT_REQUIRED):
            self.close()
            raise PublicReadError("network")
        try:
            self.sock.settimeout(_remaining(self.deadline, timeout))
            # An abrupt TLS EOF is not authenticated end-of-body. Especially
            # for close-delimited HTTP, suppressing ragged EOFs could cache a
            # truncated response as a complete successful result.
            self.sock = ssl_context.wrap_socket(self.sock, server_hostname=self.host,
                                                suppress_ragged_eofs=False)
            _remaining(self.deadline)
        except TimeoutError:
            self.close()
            raise PublicReadError("timeout") from None
        except OSError:
            self.close()
            raise PublicReadError("network") from None
        except PublicReadError:
            self.close()
            raise
        return self

    def get_extra_info(self, info):
        if info == "ssl_object" and isinstance(self.sock, ssl.SSLSocket):
            return self.sock
        # No connection reuse; this stream is scoped to one request only.
        if info == "is_readable":
            return True
        return None

    def close(self):
        self.sock.close()


class _PinnedNetwork(httpcore.NetworkBackend):
    def __init__(self, host, deadline):
        self.host, self.deadline = host, deadline
        self.started = False

    def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
        if (self.started or host != self.host or port != 443 or local_address is not None
                or socket_options):
            raise PublicReadError("unsupported")
        self.started = True
        addresses = _resolve(host, self.deadline)
        timed_out = False
        # Try another already-validated address only after a TCP connect
        # failure, never after a TLS/HTTP denial; no second DNS resolution.
        for family, sockaddr in addresses:
            sock = None
            try:
                remaining = _remaining(self.deadline, 2.0)
                sock = socket.socket(family, socket.SOCK_STREAM, socket.IPPROTO_TCP)
                sock.settimeout(remaining if timeout is None else min(timeout, remaining))
                sock.connect(sockaddr)
                _remaining(self.deadline)
                return _DeadlineStream(sock, host, self.deadline)
            except TimeoutError:
                timed_out = True
            except OSError:
                pass
            except PublicReadError:
                if sock is not None:
                    sock.close()
                raise
            if sock is not None:
                sock.close()
        raise PublicReadError("timeout" if timed_out else "network")

    def connect_unix_socket(self, *args, **kwargs):
        raise PublicReadError("unsupported")

    def sleep(self, seconds):
        raise PublicReadError("unsupported")


def _response_size(headers):
    values = {}
    for name, value in headers:
        key = name.lower()
        if key in (b"content-encoding", b"content-length", b"transfer-encoding"):
            if key in values:
                raise PublicReadError("invalid_response")
            values[key] = value.strip().lower()
    encoding = values.get(b"content-encoding", b"identity")
    transfer = values.get(b"transfer-encoding")
    length = values.get(b"content-length")
    if (encoding != b"identity" or transfer not in (None, b"chunked")
            or transfer is not None and length is not None):
        raise PublicReadError("invalid_response")
    if length is not None:
        if not re.fullmatch(rb"[0-9]{1,7}", length) or int(length) > FEED_LIMIT:
            raise PublicReadError("invalid_response")
        return int(length)
    return None


def read_public_source(url, *, local_feed=False):
    """Read one allowlisted source, with no proxy, redirect, cookies or retries."""
    host = approved_source_host(url)
    if host is None or (local_feed and host != FEED_HOST):
        raise PublicReadError("unsupported")
    deadline = monotonic() + _TIMEOUT
    headers = {"Host": host, "Accept-Encoding": "identity", "Connection": "close",
               "Accept": "application/rss+xml, application/xml" if local_feed else "*/*"}
    if not local_feed:
        headers["User-Agent"] = USER_AGENT
    try:
        # Same explicit CA bundle as HTTPX trust_env=False, never a proxy or
        # environment-supplied CA path. The pool retains the original hostname.
        context = ssl.create_default_context(cafile=certifi.where())
        with httpcore.ConnectionPool(ssl_context=context, network_backend=_PinnedNetwork(host, deadline),
                                     max_connections=1, max_keepalive_connections=0,
                                     http1=True, http2=False, retries=0) as pool:
            with pool.stream("GET", url, headers=headers,
                             extensions={"timeout": dict.fromkeys(("connect", "read", "write", "pool"), _TIMEOUT)}) as response:
                _remaining(deadline)
                if response.status != 200:
                    return response.status, b""
                expected = _response_size(response.headers)
                body = bytearray()
                for chunk in response.iter_stream():
                    _remaining(deadline)
                    if len(body) + len(chunk) > FEED_LIMIT:
                        raise PublicReadError("invalid_response")
                    body.extend(chunk)
                _remaining(deadline)
                if expected is not None and len(body) != expected:
                    raise PublicReadError("invalid_response")
                return 200, bytes(body)
    except httpcore.TimeoutException:
        raise PublicReadError("timeout") from None
    except (httpcore.NetworkError, OSError):
        raise PublicReadError("network") from None
    except (httpcore.ProtocolError, httpcore.UnsupportedProtocol, ValueError):
        raise PublicReadError("invalid_response") from None
