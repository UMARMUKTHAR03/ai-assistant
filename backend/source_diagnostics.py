"""Ephemeral fixed-enum source failure classification; never query or user logging."""
from contextlib import contextmanager
from contextvars import ContextVar
from threading import Lock

_CODES={"dns","network","timeout","http_denied","rate_limited","upstream_unavailable","invalid_response",
        "stale","no_location","unmatched","offline","budget","unsupported"}
_PRIORITY=("offline","budget","dns","network","timeout","http_denied","rate_limited",
           "upstream_unavailable","stale","invalid_response","no_location","unsupported","unmatched")
_STAGES={"geocoding","forecast","news_feed","score_feed","currency","wiki","literature","source"}
_current=ContextVar("source_diagnostic",default=None)

class Attempt:
    def __init__(self):
        self._codes = {}
        self._lock = Lock()

    def _record(self, code, stage):
        with self._lock:
            self._codes.setdefault(code, stage)

    def _snapshot(self):
        with self._lock:
            reason = next((code for code in _PRIORITY if code in self._codes), "unmatched")
            return reason, self._codes.get(reason, "source")

    @property
    def reason(self):
        return self._snapshot()[0]

    @property
    def stage(self):
        return self._snapshot()[1]


def copy_attempt_to(context):
    """Share this capture's enum-only accumulator in a fresh source worker context."""
    context.run(_current.set, _current.get())

@contextmanager
def capture():
    attempt=Attempt();token=_current.set(attempt)
    try:yield attempt
    finally:_current.reset(token)

def note(code,stage="source"):
    attempt=_current.get()
    if attempt is not None and code in _CODES and stage in _STAGES:
        attempt._record(code,stage)

def failure_text(reason,tamil=False):
    en={
        "dns":"The public source's network address could not be resolved.",
        "network":"The public source could not be reached.",
        "timeout":"The public source timed out.",
        "http_denied":"The public source rejected access.",
        "rate_limited":"The public source rate limit was reached.",
        "upstream_unavailable":"The public source returned an unavailable response.",
        "invalid_response":"The public source returned incomplete or invalid data.",
        "stale":"The source data was outside the required freshness window.",
        "no_location":"The requested location could not be verified.",
        "offline":"Live source retrieval is offline.",
        "budget":"The public source lookup limit was reached.",
        "unsupported":"This source does not support the requested time or location format.",
        "unmatched":"No matching recent record was returned.",
    }
    ta={
        "dns":"பொது ஆதாரத்தின் இணைய முகவரியை உறுதிப்படுத்த முடியவில்லை.",
        "network":"பொது ஆதாரத்தை அணுக முடியவில்லை.",
        "timeout":"பொது ஆதாரம் நேர வரம்புக்குள் பதிலளிக்கவில்லை.",
        "http_denied":"பொது ஆதாரம் அணுகலை மறுத்தது.",
        "rate_limited":"பொது ஆதாரத்தின் பயன்பாட்டு வரம்பை அடைந்துவிட்டது.",
        "upstream_unavailable":"பொது ஆதாரம் கிடைக்கவில்லை.",
        "invalid_response":"பொது ஆதாரம் முழுமையான சரியான தரவை வழங்கவில்லை.",
        "stale":"தரவு தேவையான சமீபத்திய நேர வரம்பில் இல்லை.",
        "no_location":"கேட்ட இடத்தை உறுதிப்படுத்த முடியவில்லை.",
        "offline":"நேரடி ஆதார இணைப்பு முடக்கப்பட்டுள்ளது.",
        "budget":"பொது ஆதார தேடல் வரம்பை அடைந்துவிட்டது.",
        "unsupported":"கேட்ட நேரம் அல்லது இட வடிவத்தை இந்த ஆதாரம் ஆதரிக்கவில்லை.",
        "unmatched":"பொருத்தமான சமீபத்திய பதிவு கிடைக்கவில்லை.",
    }
    return (ta if tamil else en).get(reason,(ta if tamil else en)["unmatched"])
