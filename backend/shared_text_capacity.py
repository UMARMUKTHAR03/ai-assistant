"""Advisory app-ledger availability, never an upstream provider guarantee.

The explicit read-only status variant uses the existing authenticated status
route. It cannot select a provider, call adapter.status, reserve quota, start a
model, or alter conversation/session state.
"""
import re
import sqlite3
from backend import storage

VERSION = "shared-text-status-v1"
HEADER = "X-Oxygen-Shared-Text-Status"
MODES = ("recheck-v1", "confirm-v1")
_MAX_DAILY = 24
_MAX_EPOCH = 253402300799
_LABELS = {
    "available": "Qwen · Free demo (app quota available)",
    "cooldown": "Qwen · Free demo temporarily limited by app quota",
    "daily_limit": "Qwen · Free demo app daily limit reached",
    "unknown": "Qwen · Free demo app quota not verified",
}


def ledger_projection(model, snapshot=None):
    """Closed projection of the existing read-only reservation snapshot."""
    unknown = {"model": model, "available": False, "dailyRemaining": None,
               "resetAt": None, "maxChars": 500, "appQuotaStatus": "unknown",
               "providerQuotaKnown": False}
    if not isinstance(snapshot, dict) or snapshot.get("providerQuotaKnown") is not False:
        return unknown
    remaining = snapshot.get("sharedDailyRemaining")
    personal = snapshot.get("personalDailyRemaining", remaining)
    available = snapshot.get("available")
    reset = snapshot.get("resetAt")
    if (type(remaining) is not int or type(personal) is not int or
            not 0 <= remaining <= _MAX_DAILY or not 0 <= personal <= _MAX_DAILY or
            type(available) is not bool):
        return unknown
    remaining = min(remaining, personal)
    if available and remaining > 0 and reset is None:
        state = "available"
    elif not available and type(reset) is int and 0 < reset <= _MAX_EPOCH:
        state = "daily_limit" if remaining == 0 else "cooldown"
    else:
        return unknown
    return {"model": model, "available": available, "dailyRemaining": remaining,
            "resetAt": reset, "maxChars": 500, "appQuotaStatus": state,
            "providerQuotaKnown": False}


def status_label(snapshot):
    state = snapshot.get("appQuotaStatus") if isinstance(snapshot, dict) else None
    return _LABELS.get(state, _LABELS["unknown"]) if type(state) is str else _LABELS["unknown"]


def _public_snapshot(value):
    # Return only the known advisory fields, never arbitrary internals even
    # if an implementation supplied a malformed result.
    if value is None:return None
    from groq_adapter import MODEL
    if not isinstance(value,dict) or value.get("model")!=MODEL or value.get("maxChars")!=500:
        return ledger_projection(MODEL)
    result=ledger_projection(MODEL,{"available":value.get("available"),
        "sharedDailyRemaining":value.get("dailyRemaining"),"resetAt":value.get("resetAt"),
        "providerQuotaKnown":value.get("providerQuotaKnown")})
    if result["appQuotaStatus"]!=value.get("appQuotaStatus"):
        return ledger_projection(MODEL)
    return result


def recheck(h):
    """Handle only the explicit marker on the existing authenticated GET.
    Returns False for normal status requests, preserving their behavior.
    A failed explicit variant never falls through to adapter.status.
    """
    modes = h.headers.get_all(HEADER)
    if modes is None:
        return False
    def respond(status, payload):
        h._json(status, payload)
        return True
    unchanged = {"error": "The workspace or model connection changed. Refresh and check again."}
    revisions = h.headers.get_all("X-Oxygen-Provider")
    if (h.command != "GET" or h.path != "/api/status" or len(modes)!=1 or
            modes[0] not in MODES or not revisions or len(revisions)!=1 or
            not re.fullmatch(r"(?:[0-9a-f]{24})?", revisions[0]) or
            h.headers.get_all("Content-Length") not in (None, ["0"]) or
            h.headers.get_all("Transfer-Encoding") or h.headers.get_all("Content-Encoding")):
        h.close_connection = True
        return respond(400, {"error": "Invalid shared text availability check."})
    accounts = getattr(h.server, "accounts", None)
    owner, session = getattr(h, "owner", None), getattr(h, "session_id", None)
    context = h.headers.get_all("X-Oxygen-Workspace-Context")
    if not accounts or not owner or not session or not context or len(context)!=1:
        return respond(403, {"error": "Open the shared text availability check in your signed-in workspace."})
    personal = getattr(h, "personal", None)
    expected = revisions[0]
    def current():
        # Do not adopt a changed/now-ineligible retained connection. The
        # outer existing account middleware already checked the cookie and
        # workspace context. Recheck the owner/session and exact revision
        # immediately before reporting, including the confirm-only request.
        return (expected == getattr(personal, "revision", "") and
                accounts.session_current(session, owner) and
                accounts.providers.get(session, owner) is personal)
    try:
        if not current():
            return respond(409, unchanged)
        general = getattr(h.server, "general_free_text", None)
        unified = getattr(h.server, "oxygen_unified", None)
        validator = getattr(unified, "signup_exchange", None)
        project = getattr(validator, "project", None)
        authorize = getattr(general, "_authorize", None)
        def native_current(email):
            # After the last potentially slow eligibility/ledger read, fence
            # the exact connection then re-read the existing durable native
            # identity join. A cached provider validation or basic cookie row
            # alone is never enough to publish eligible quota evidence.
            return (type(email) is str and bool(email) and type(project) is str and bool(project)
                    and current() and getattr(h.server, "general_free_text", None) is general
                    and getattr(h.server, "oxygen_unified", None) is unified
                    and getattr(unified, "signup_exchange", None) is validator
                    and getattr(validator, "project", None) == project
                    and getattr(validator, "extended_sessions", False)
                    and storage.production_ready()
                    and accounts.session_current(session, owner, project=project, email=email))
        if modes[0] == "confirm-v1":
            # Reuse existing verified eligibility, never the quota ledger.
            email = authorize(h, main=True, read_only=True) if callable(authorize) else None
            if not (current() if email is None else native_current(email)):
                return respond(409, unchanged)
            return respond(200, {"version": VERSION, "current": True, "eligible": email is not None})
        shared = general.main_status(h) if callable(getattr(general, "main_status", None)) else None
        configured = bool(h._shared_demo_configured() and getattr(h, "extended_native_session", False))
        projected = _public_snapshot(shared)
        if shared is not None:
            # main_status checked eligibility before reading the reservations.
            # Recheck after that read, then perform the final native fence.
            email = authorize(h, main=True, read_only=True) if callable(authorize) else None
            if not native_current(email):
                return respond(409, unchanged)
        elif not current():
            return respond(409, unchanged)
        return respond(200, {"version": VERSION, "personalRevision": expected,
                             "configured": configured, "sharedMain": projected})
    except (AttributeError, TypeError, ValueError, OSError, sqlite3.Error):
        return respond(503, {"error": "Could not check shared text app availability. No model request was sent."})
