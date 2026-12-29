"""Local capability preflight for the shared main composer (never performs a lookup).

A plainly separable text request may proceed. Do not forward unsupported action
clauses and hope a text-only model correctly reports whether they happened.
Other modes and the existing reviewed fixed-source router remain independent.
"""
import re
from backend.files_gen import detect_file_action
from backend.research import automatic_source_allowed, current_topic, is_plain_instruction

# Split only at the start of another explicit instruction. Preserve ordinary
# text and the original message verbatim when there is nothing to dispatch locally.
_COURTESY = r"(?:please\s+)?(?:(?:can|could|would|will)\s+you\s+(?:(?:please|also)\s+){0,2})?"
_BOUNDARY = re.compile(r"(?:[,;.!?]\s*(?:and\s+)?|\s+and\s+)(?="+_COURTESY+r"(?:explain|describe|list|summarize|compare|generate|draw|design|create|make|render|find|look up|search|provide|give|cite|include|link to|clearly identify)\b)", re.I)
_COURTEOUS_REQUEST = re.compile(r"^(?:please\s+)?(?:can|could|would|will)\s+you\s+",re.I)
_CREATE = re.compile(r"^"+_COURTESY+r"(?:create|generate|make|draw|design|render|paint|sketch|illustrate|build|write|export|convert)\b",re.I)
_SOURCE = re.compile(r"^(?:please\s+)?(?:find|look up|search|provide|give|cite|include|link to)\b.{0,110}\b(?:sources?|links?|citations?|online|the web)\b", re.I)
_META = re.compile(r"^(?:please\s+)?(?:clearly\s+)?(?:identify|list|note|state)\s+(?:any\s+)?unavailable features?[.!?]*$", re.I)

# For explicit direct objects, a later qualifier such as "without text" or
# quoted caption describes the artifact, not consent to call an external tool.
_DIRECT_ARTIFACT = re.compile(r"^"+_COURTESY+r"(?:create|generate|make|draw|design|render|paint|sketch|illustrate|export)\s+(?:(?:an?|the|simple|small|new|detailed)\s+){0,4}(?P<kind>image|picture|illustration|photo|poster|diagram|PNG|JPEG|JPG|PDF|DOCX|PPTX|spreadsheet|CSV|presentation|text file)\b", re.I)

def _artifact_action(part):
    if not _CREATE.match(part):
        return None
    direct=_DIRECT_ARTIFACT.match(part)
    # Extending courteous wrappers must not turn discussion of an artifact
    # (e.g. "can you write an explanation about PDF") into a creation intent.
    if _COURTEOUS_REQUEST.match(part) and not direct:
        return None
    if direct and direct.group("kind").lower() in {"png","jpeg","jpg"}:
        return "create_image"
    return detect_file_action(part)

def split_request(message):
    if not is_plain_instruction(message, max_length=500):
        if isinstance(message,str) and len(message)<=500 and _DIRECT_ARTIFACT.match(message) and len(_BOUNDARY.split(message))==1:
            # Keep the existing imperative escape-hatch for artifact
            # qualifiers. For newly accepted courteous wording, permit only
            # the clear "without text/words/caption" qualifier, not quoted
            # or hypothetical examples of an action.
            if _COURTEOUS_REQUEST.match(message) and not re.search(r"\bwithout (?:text|words|a caption|caption)\b",message,re.I):
                return message, ()
            action=_artifact_action(message)
            if action: return "", ("image" if action=="create_image" else "file",)
        return message, ()
    parts = _BOUNDARY.split(message)
    available, notices = [], []
    for part in parts:
        part = part.strip()
        action = _artifact_action(part)
        if action:
            notices.append("image" if action == "create_image" else "file")
        elif (_SOURCE.search(part) and not current_topic(part)) or (not automatic_source_allowed(message) and current_topic(part)):
            notices.append("source")
        else:
            available.append(part)
    if not notices:
        return message, ()
    return ". ".join(p for p in available if p and not _META.fullmatch(p)), tuple(dict.fromkeys(notices))


def notice_text(actions, *, research_enabled):
    labels = {
        "source": ("This shared demo can't verify a current source for this topic; no link was retrieved."
                   if research_enabled else "Online research is off or unavailable; no source was checked."),
        "image": "Image generation isn't available in this shared text composer; no image was generated.",
        "file": "File generation isn't available in this shared text composer; no file was generated.",
    }
    return tuple(labels[action] for action in actions)
