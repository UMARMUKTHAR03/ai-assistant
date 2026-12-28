"""In-memory, single-use desktop proposals. No system action or network I/O here."""
import re
import secrets
import time
import unicodedata
from dataclasses import dataclass, field

ORIGIN = "https://bot-assistant-umarmukthar03.onrender.com"
EXTENSION = "bakciggekpepahnceggcmgfklgjjjagc"
EXTENSION_ORIGIN = f"chrome-extension://{EXTENSION}/"
HOST = "com.chattpg.skydive"
MAX_MESSAGE = 3072
SESSION_SECONDS = 180
REVIEW_SECONDS = 30


class Refused(ValueError):
    """No action was authorized."""


@dataclass(frozen=True)
class Proposal:
    seq: int
    kind: str
    value: str
    until: float


def validate(kind, value):
    if not isinstance(value, str) or not isinstance(kind, str):
        raise Refused("Invalid request.")
    if kind in ("find", "click"):
        if not re.fullmatch(r"[\w][\w -]{0,55}", value) or len(value.split()) > 8:
            raise Refused("Use one short visible label.")
    elif kind == "insert":
        if not 1 <= len(value) <= 120 or not value.strip() or any(
            unicodedata.category(c)[0] in "CZ" and c != " " for c in value
        ):
            raise Refused("Use one short line of plain text.")
    elif kind == "scroll":
        if value not in ("up", "down"):
            raise Refused("Choose up or down.")
    else:
        raise Refused("Unsupported action.")
    return kind, value


@dataclass
class Session:
    now: object = time.monotonic
    key: str = field(default="", repr=False)
    expiry: float = 0
    sequence: int = 0
    pending: Proposal | None = None
    suspended: bool = False

    def pair(self):
        # Called by the *local* Allow button only. No inbound pair command.
        self.stop()
        self.key = secrets.token_urlsafe(32)
        self.expiry = self.now() + SESSION_SECONDS
        return self.key

    def stop(self):
        self.key = ""
        self.expiry = self.sequence = 0
        self.pending = None
        self.suspended = False

    def suspend(self):
        """Local window minimization cancels a review before hiding it."""
        item = self.pending
        self.pending = None
        self.suspended = True
        return item

    def resume(self):
        # Restoring the window neither extends pairing nor restores a proposal.
        self.suspended = False

    def active(self):
        if self.key and self.now() >= self.expiry:
            self.stop()
        return bool(self.key)

    def submit(self, msg, received_hidden=False):
        if not self.active() or not isinstance(msg, dict) or set(msg) != {"key","seq","kind","value"}:
            raise Refused("Not paired or malformed request.")
        key, seq = msg["key"], msg["seq"]
        if not isinstance(key, str) or not key.isascii() or not secrets.compare_digest(self.key, key):
            raise Refused("Invalid session.")
        if self.pending or type(seq) is not int or seq != self.sequence + 1:
            raise Refused("Busy or invalid sequence.")
        kind, value = validate(msg["kind"], msg["value"])
        self.sequence = seq
        item = Proposal(seq, kind, value, min(self.now()+REVIEW_SECONDS, self.expiry))
        # Keep the sequence synchronized with the browser, but never retain a
        # proposal received while the local review window is hidden. The native
        # host replies with a fixed, non-retryable status for this item.
        if not self.suspended and not received_hidden:
            self.pending = item
        return item

    def check(self, item):
        if not self.active() or self.suspended or item is None or item is not self.pending or self.now() >= item.until:
            self.pending = None
            raise Refused("The review expired. Nothing executed.")

    def consume(self, item):
        self.check(item)
        self.pending = None    # revoke BEFORE a single bounded side effect

    def cancel(self):
        self.pending = None
