"""One anonymous public-source integration contract, never an app data route.

This branch experiment tests software compatibility from a standard public
GitHub CI runner only. Importing this module and running its fixtures perform
no network requests. Do not use CI as a proxy or for user currency answers.
"""
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
import hashlib
import http.client
import json
import os
import re
import signal
import socket
import ssl
import sys
import time


HOST = "api.frankfurter.dev"
PATH = "/v2/rate/AED/INR"
SOURCE = "https://" + HOST + PATH
PAIR = ("AED", "INR")
MAX_BODY = 16 * 1024
MAX_AGE_DAYS = 5
SOCKET_TIMEOUT = 4
TOTAL_TIMEOUT = 10
BRANCH = "refs/heads/source-contract-aed-inr"
REPOSITORY = "umarmukthar03/ai-assistant"
HEADERS = {
    "Accept": "application/json",
    "Accept-Encoding": "identity",
    "User-Agent": "ChatTPG-SourceContract/1.0 (+https://github.com/UMARMUKTHAR03/ai-assistant)",
    "Connection": "close",
}


class ContractError(Exception):
    """Enum-only failure; never log raw upstream data or exception strings."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Snapshot:
    reference_date: date
    rate: Decimal
    retrieved_utc: datetime
    response_sha256: str
    response_bytes: int

    def receipt(self):
        return {
            "status": "contract_pass",
            "source": SOURCE,
            "publisher": "Frankfurter blended daily reference (not a market/remittance quote)",
            "base": PAIR[0],
            "quote": PAIR[1],
            "reference_date": self.reference_date.isoformat(),
            "retrieved_utc": self.retrieved_utc.isoformat(),
            "rate": str(self.rate),
            "response_sha256": self.response_sha256,
            "response_bytes": self.response_bytes,
            "synthetic_arithmetic_check": "passed",
            "scope": "CI source contract only; application host reachability not established",
        }


def fail(code):
    raise ContractError(code)


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            fail("duplicate_json_key")
        result[key] = value
    return result


def real_number(value):
    try:
        # Source's JSON value must be a number. No quoted-number coercion,
        # NaN, infinity, exponent with unbounded precision, bool or null.
        d = Decimal(value)
        if not d.is_finite():
            fail("invalid_rate")
        t = d.as_tuple()
        if len(t.digits) > 24 or not -24 <= t.exponent <= 6 or not Decimal("0.000001") <= d < Decimal("1000000"):
            fail("invalid_rate")
        return d
    except (InvalidOperation, TypeError, ValueError, OverflowError):
        fail("invalid_rate")


def parse_snapshot(body, fetched):
    """Strict source contract on bounded UTF-8 body and a single UTC receipt time."""
    if not isinstance(body, bytes) or not 0 < len(body) <= MAX_BODY:
        fail("invalid_body_size")
    if not isinstance(fetched, datetime) or fetched.tzinfo is None or fetched.utcoffset() is None:
        fail("invalid_receipt_time")
    fetched = fetched.astimezone(timezone.utc)
    try:
        payload = json.loads(body.decode("utf-8", errors="strict"), parse_float=real_number,
                             parse_int=real_number, parse_constant=lambda _: fail("invalid_rate"),
                             object_pairs_hook=unique_pairs)
    except ContractError:
        raise
    except (UnicodeError, ValueError, TypeError, RecursionError):
        fail("invalid_json")
    if type(payload) is not dict or set(payload) != {"date", "base", "quote", "rate"}:
        fail("invalid_schema")
    if payload["base"] != PAIR[0] or payload["quote"] != PAIR[1]:
        fail("wrong_pair")
    day_text = payload["date"]
    if not isinstance(day_text, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day_text):
        fail("invalid_reference_date")
    try:
        day = date.fromisoformat(day_text)
    except ValueError:
        fail("invalid_reference_date")
    age = (fetched.date() - day).days
    if not 0 <= age <= MAX_AGE_DAYS:
        fail("future_or_stale_reference")
    rate = payload["rate"]
    if type(rate) is not Decimal:
        fail("invalid_rate")
    # No amount transmitted to source. Synthetic arithmetic contract checks
    # this fixed fixture locally, including inverse and exact decimal behavior.
    with localcontext() as ctx:
        ctx.prec = 40
        amount = Decimal("100")
        converted = amount * rate
        if not converted.is_finite() or converted <= 0 or converted / rate != amount:
            fail("arithmetic_contract")
    return Snapshot(day, rate, fetched, hashlib.sha256(body).hexdigest(), len(body))


def headers(response):
    """Require suitable uncompressed JSON with bounded unambiguous framing."""
    by_name = {}
    for key, value in response.getheaders():
        by_name.setdefault(key.lower(), []).append(value.strip())
    kinds = by_name.get("content-type", [])
    if len(kinds) != 1 or kinds[0].split(";", 1)[0].strip().lower() != "application/json":
        fail("unexpected_content_type")
    enc = by_name.get("content-encoding", [])
    if enc and (len(enc) != 1 or enc[0].lower() != "identity"):
        fail("unsupported_content_encoding")
    lengths = by_name.get("content-length", [])
    transfer = by_name.get("transfer-encoding", [])
    if len(lengths) > 1 or len(transfer) > 1 or lengths and transfer:
        fail("invalid_response_framing")
    if transfer and transfer[0].lower() != "chunked":
        fail("invalid_response_framing")
    if lengths:
        if not re.fullmatch(r"[0-9]{1,6}", lengths[0]):
            fail("invalid_response_framing")
        if not 0 < int(lengths[0]) <= MAX_BODY:
            fail("invalid_body_size")
    return int(lengths[0]) if lengths else None


def fetch_contract(*, connection_factory=http.client.HTTPSConnection,
                   clock=lambda: datetime.now(timezone.utc)):
    """One fixed direct HTTPS request; no redirects, proxy, cookie, or retry."""
    conn = response = None
    start = time.monotonic()
    try:
        # Default checked CA roots + hostname verification; http.client direct
        # connection does not consult proxy env or follow redirects.
        conn = connection_factory(HOST, 443, timeout=SOCKET_TIMEOUT,
                                  context=ssl.create_default_context())
        conn.request("GET", PATH, headers=dict(HEADERS))
        response = conn.getresponse()
        if response.status != 200:
            # No response body or Location logged or acted on.
            if response.status == 429:
                fail("rate_limited")
            if response.status in (401, 403):
                fail("http_denied")
            if 300 <= response.status < 400:
                fail("redirect_refused")
            fail("upstream_status")
        declared = headers(response)
        body = bytearray()
        while True:
            if time.monotonic() - start >= TOTAL_TIMEOUT:
                fail("timeout")
            block = response.read1(min(4096, MAX_BODY + 1 - len(body)))
            if not block:
                break
            body.extend(block)
            if len(body) > MAX_BODY:
                fail("invalid_body_size")
        if declared is not None and len(body) != declared:
            fail("invalid_response_framing")
        if time.monotonic() - start >= TOTAL_TIMEOUT:
            fail("timeout")
        return parse_snapshot(bytes(body), clock())
    except ContractError:
        raise
    except (TimeoutError, socket.timeout):
        fail("timeout")
    except ssl.SSLError:
        fail("tls_error")
    except socket.gaierror:
        fail("dns_error")
    except (OSError, http.client.HTTPException):
        fail("transport_error")
    finally:
        # HTTPConnection may hand off a Connection: close response socket.
        # Close the actual response as well as the connection on every path.
        cleanup_failed = False
        if response is not None:
            try:
                response.close()
            except (OSError, http.client.HTTPException):
                cleanup_failed = True
        if conn is not None:
            try:
                conn.close()
            except (OSError, http.client.HTTPException):
                cleanup_failed = True
        if cleanup_failed:
            fail("transport_error")


def permitted_live_context(env):
    # Defense-in-depth: no live runner outside the single owner-approved new
    # branch first push. Workflow also gates github.event.created. No user or
    # arbitrary URL input; no secrets read. Re-running a completed/failed job
    # refuses before any source connection.
    return (
        env.get("GITHUB_ACTIONS") == "true"
        and env.get("GITHUB_EVENT_NAME") == "push"
        and env.get("GITHUB_REPOSITORY", "").casefold() == REPOSITORY
        and env.get("GITHUB_REF") == BRANCH
        and env.get("GITHUB_RUN_ATTEMPT") == "1"
        and env.get("SOURCE_CONTRACT_NEW_REF") == "true"
        and re.fullmatch(r"[0-9a-f]{40}", env.get("GITHUB_SHA", "")) is not None
        and hasattr(signal, "setitimer")
    )


def main(argv=None, *, env=None):
    args = sys.argv[1:] if argv is None else argv
    env = os.environ if env is None else env
    if args != ["--live-contract"] or not permitted_live_context(env):
        print(json.dumps({"status": "not_authorized", "source_request": False}), flush=True)
        return 2
    # Actual Linux CI hard wall deadline includes DNS/TLS/slow drip and is
    # independent of per-operation socket timeout. No unattended retry.
    old_handler = signal.signal(signal.SIGALRM, lambda *_: fail("timeout"))
    signal.setitimer(signal.ITIMER_REAL, TOTAL_TIMEOUT)
    try:
        snapshot = fetch_contract()
        receipt = snapshot.receipt()
        receipt["commit"] = env["GITHUB_SHA"]
        print(json.dumps(receipt, ensure_ascii=False), flush=True)
        return 0
    except ContractError as exc:
        print(json.dumps({"status": "contract_failed", "reason": exc.code,
                          "source": SOURCE, "commit": env["GITHUB_SHA"],
                          "scope": "source contract only; no availability claim"},
                         ensure_ascii=False), flush=True)
        return 1
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old_handler)


if __name__ == "__main__":
    raise SystemExit(main())
