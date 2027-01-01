"""Proposal-only structured intent contract, schema v1.

This module has NO model invocation, tool execution, authorization, endpoint,
network access, persistence, UI integration or permission grant. A validated
proposal is untrusted candidate data, NEVER executable intent. In particular,
exact copied evidence does not establish that the user wanted an action.

Imports below are static registry metadata and existing pure syntax/alias
rules. Do not import the app, model transport, registry executor or solver callable.
"""
from dataclasses import dataclass
from enum import Enum
import json
import re
import unicodedata

from backend.current_clock import PLACES
from backend import math_solver  # existing pure parse/term syntax; never solve()
from backend.tool_registry import manifest as _registry_manifest

SCHEMA_VERSION = 1
MAX_ORIGINAL_CHARS = 512
MAX_ORIGINAL_BYTES = 2048
MAX_RESPONSE_BYTES = 4096
MAX_JSON_DEPTH = 4
MAX_PLACE_CHARS = 70
MAX_EXPRESSION_CHARS = math_solver.MAX_QUERY - len("Solve ")
CLOCK_ID = "local.current_clock"
ALGEBRA_ID = "local.exact_algebra"


class ProposalRejected(ValueError):
    """Untrusted candidate did not meet the closed proposal contract."""


class Outcome(str, Enum):
    PROPOSE = "propose"
    NOT_TOOL = "not_tool"
    CLARIFY = "clarify"
    UNSUPPORTED = "unsupported"


@dataclass(frozen=True)
class ClockArguments:
    places: tuple[str, ...]  # known normalized aliases, not invented location IDs


@dataclass(frozen=True)
class AlgebraArguments:
    expression: str  # normalized literal supported equation; not an answer


@dataclass(frozen=True)
class Proposal:
    schema_version: int
    outcome: Outcome
    capability_id: str | None = None
    arguments: ClockArguments | AlgebraArguments | None = None
    evidence: tuple[str, ...] = ()

    @property
    def executable(self) -> bool:
        # Constant, not a model-provided field. No conversion into registry
        # PreparedTool, no authorization or dispatch method in this module.
        return False


def _registered_ids() -> frozenset[str]:
    """Only the stable, reviewed read-only metadata, never a handler/endpoint."""
    registry = _registry_manifest()
    if registry.get("schemaVersion") != 1:
        raise ProposalRejected("Proposal registry version unavailable.")
    eligible = set()
    expected = {CLOCK_ID: "clock_query", ALGEBRA_ID: "real_algebra_query"}
    for entry in registry["capabilities"]:
        cid = entry.get("id")
        if (cid in expected and entry.get("input_kind") == expected[cid]
                and entry.get("action") == "read_only" and entry.get("recipient") == "app_local_deterministic"
                and entry.get("surface") == "ordinary_typed_general_chat" and entry.get("model") is False
                and entry.get("external_network") is False and entry.get("file_inputs") is False):
            eligible.add(cid)
    if eligible != set(expected):
        raise ProposalRejected("Proposal registry unavailable.")
    return frozenset(eligible)


def capability_projection() -> dict:
    """Detached safe data for a *future* candidate generator. No permissions,
    endpoint, session, credentials, private context, or callable is projected.
    Candidate-generation language is deliberately not whitelisted.
    """
    _registered_ids()
    return {"schema_version": SCHEMA_VERSION, "proposal_only": True, "capabilities": [
        {"id": CLOCK_ID, "description": "Current local time/date for one or two explicitly named, known unambiguous places. Not historical time, forecasts, or inferred location.",
         "arguments": {"places": "One or two known normalized place aliases copied from original evidence, in original order."},
         "evidence": "Exact unique original span per place, no invented aliases."},
        {"id": ALGEBRA_ID, "description": "One supported real-domain equation in x, degree at most two (or supported constant equality). Not ordinary arithmetic, code, symbolic general mathematics, or other variables.",
         "arguments": {"expression": "Literal equation with only existing safe math normalization."},
         "evidence": "One exact unique original equation span. Do not change numbers, signs, variable or operators."},
    ]}


def proposal_json_schema() -> dict:
    """Closed structured-output shape; runtime evidence checks still required.
    A model-generated object meeting this schema has NO semantic authorization.
    """
    _registered_ids()
    branches=[]
    for outcome in (Outcome.NOT_TOOL, Outcome.CLARIFY, Outcome.UNSUPPORTED):
        branches.append({"type": "object", "additionalProperties": False,
            "properties": {"schema_version": {"type": "integer", "const": 1}, "outcome": {"const": outcome.value}},
            "required": ["schema_version", "outcome"]})
    for cid, args, evidence_count, max_evidence in (
        (CLOCK_ID, {"places": {"type": "array", "minItems": 1, "maxItems": 2,
                                "items": {"type": "string", "minLength": 1, "maxLength": MAX_PLACE_CHARS}}}, 2, MAX_PLACE_CHARS),
        (ALGEBRA_ID, {"expression": {"type": "string", "minLength": 1, "maxLength": MAX_EXPRESSION_CHARS}}, 1, MAX_EXPRESSION_CHARS),
    ):
        branches.append({"type": "object", "additionalProperties": False,
            "properties": {"schema_version": {"type": "integer", "const": 1}, "outcome": {"const": "propose"},
                "capability_id": {"const": cid},
                "arguments": {"type": "object", "additionalProperties": False,
                              "properties": args, "required": list(args)},
                "evidence": {"type": "array", "minItems": 1, "maxItems": evidence_count,
                             "items": {"type": "string", "minLength": 1, "maxLength": max_evidence}}},
            "required": ["schema_version", "outcome", "capability_id", "arguments", "evidence"]})
    return {"oneOf": branches}


def _bounded_text(value, limit):
    # No language whitelist: Unicode letters/marks (including RTL) are valid;
    # controls, invisible format characters, surrogates, and unbounded values
    # aren't. Evidence remains literally copied, not translated or normalized.
    if (type(value) is not str or not 1 <= len(value) <= limit or not value.strip()
            or any(unicodedata.category(c)[0] == "C" for c in value)):
        raise ProposalRejected("Invalid bounded text.")
    return value


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProposalRejected("Duplicate candidate field.")
        result[key] = value
    return result


def _bounded_integer(token):
    if len(token) > 3:
        raise ProposalRejected("Invalid candidate integer.")
    return int(token)


def _reject_number(_token):
    raise ProposalRejected("Invalid candidate number.")


def _check_depth(text):
    # Bound nesting BEFORE json.loads, honoring strings and escapes. The
    # actual decoder still validates syntax (matching braces, escapes, etc.).
    depth = 0
    quoted = escaped = False
    for c in text:
        if quoted:
            if escaped:
                escaped = False
            elif c == "\\":
                escaped = True
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c in "{[":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ProposalRejected("Candidate nesting exceeds limit.")
        elif c in "}]":
            depth -= 1
            if depth < 0:
                raise ProposalRejected("Invalid candidate structure.")
    if quoted or depth != 0:
        raise ProposalRejected("Invalid candidate structure.")


def _decode(raw) -> dict:
    try:
        if type(raw) is bytes:
            if not 1 <= len(raw) <= MAX_RESPONSE_BYTES:
                raise ProposalRejected("Candidate exceeds byte limit.")
            text = raw.decode("utf-8", errors="strict")
        elif type(raw) is str:
            if not 1 <= len(raw) <= MAX_RESPONSE_BYTES or len(raw.encode("utf-8", errors="strict")) > MAX_RESPONSE_BYTES:
                raise ProposalRejected("Candidate exceeds byte limit.")
            text = raw
        else:
            raise ProposalRejected("Candidate must be raw JSON.")
        _check_depth(text)
        value = json.loads(text, object_pairs_hook=_unique_pairs, parse_int=_bounded_integer,
                           parse_float=_reject_number, parse_constant=_reject_number)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ProposalRejected("Malformed candidate JSON.") from exc
    if type(value) is not dict:
        raise ProposalRejected("Candidate must be an object.")
    return value


def _word_char(c):
    return bool(c and (unicodedata.category(c)[0] in "LMN" or c == "_"))


def _span(original, evidence, *, math=False):
    # Only exact unique source strings. Do not match part of a longer word or
    # equation, guesses, aliases fabricated by candidate, or duplicate spans.
    start = original.find(evidence)
    if start < 0 or original.find(evidence, start + 1) >= 0:
        raise ProposalRejected("Evidence is missing or ambiguous.")
    end = start + len(evidence)
    before=original[start - 1] if start else ""
    after=original[end:end + 1]
    if _word_char(before) or _word_char(after):
        raise ProposalRejected("Evidence is not an isolated span.")
    # Explicit complete, known IANA alias may contain a slash, but never
    # extract a place/equation token from a larger URL/path/email/domain.
    if before in ("/", "\\", "@") or after in ("/", "\\", "@") or before=="." or after=="." and _word_char(original[end+1:end+2]):
        raise ProposalRejected("Evidence may be inside a URL, path or identifier.")
    left_token=start
    right_token=end
    while left_token and not original[left_token-1].isspace():left_token-=1
    while right_token<len(original) and not original[right_token].isspace():right_token+=1
    token=original[left_token:right_token].lower()
    if ("://" in token or "www." in token or "@" in token
            or token.startswith(("/", "\\", "../", "./", "~/"))):
        raise ProposalRejected("Evidence may be inside a URL, path or identifier.")
    if math:
        # Also reject a selected substring of a larger mathematical expression
        # separated by ordinary spaces. This is literal input safety, not a
        # natural-language classifier or proof of semantic intent.
        left = original[:start].rstrip()
        right = original[end:].lstrip()
        math_adjacent = "0123456789xX+-−*/×÷^=()²³"
        if (left and left[-1] in math_adjacent) or (right and right[0] in math_adjacent):
            raise ProposalRejected("Evidence may be part of a larger equation.")
        if (left.endswith(".") and len(left) >= 2 and left[-2].isdigit()) or (right.startswith(".") and len(right) >= 2 and right[1].isdigit()):
            raise ProposalRejected("Evidence may be part of a decimal.")
    return start, end


def _clock_normalize(text):
    # Same limited canonical lower/NFC/space behavior as clock syntax. No
    # translation, transliteration, geocoding, casefold expansion or guessing.
    return " ".join(unicodedata.normalize("NFC", text).lower().split())


def _clock_arguments(original, args, evidence):
    if set(args) != {"places"} or type(args["places"]) is not list or not 1 <= len(args["places"]) <= 2 or len(args["places"]) != len(evidence):
        raise ProposalRejected("Invalid clock proposal arguments.")
    canonical = []
    resolved = []
    previous_end = -1
    for raw, copied in zip(args["places"], evidence):
        _bounded_text(raw, MAX_PLACE_CHARS)
        _bounded_text(copied, MAX_PLACE_CHARS)
        start, end = _span(original, copied)
        alias = _clock_normalize(copied)
        if start < previous_end or _clock_normalize(raw) != alias or alias not in PLACES:
            raise ProposalRejected("Unknown, changed, or unordered clock evidence.")
        # Two aliases that resolve to the same registered display place are
        # duplicative. Distinct cities sharing a time zone remain allowed.
        place = PLACES[alias]
        if place in resolved:
            raise ProposalRejected("Duplicate clock place.")
        previous_end = end
        resolved.append(place)
        canonical.append(alias)
    return ClockArguments(tuple(canonical))


def _algebra_normalize(text):
    return " ".join(unicodedata.normalize("NFC", text).lower().split()).translate(math_solver._SYMBOLS)


def _algebra_syntax(expression):
    # Existing parser is a pure classifier. Prefix is used ONLY to validate a
    # literal expression candidate; never sent to Chat.turn or tool registry.
    # Validate existing term syntax without doing the solve or computing roots.
    if not 1 <= len(expression) <= MAX_EXPRESSION_CHARS or expression.count("=") != 1:
        raise ProposalRejected("Unsupported equation literal.")
    parsed = math_solver.parse("Solve " + expression)
    if parsed is None or parsed.expression != expression:
        raise ProposalRejected("Unsupported equation literal.")
    count = 0
    for side in expression.split("="):
        pieces = re.split(r"([+-])", side.strip())
        if not pieces[0].strip():
            if len(pieces) < 3:
                raise ProposalRejected("Missing equation term.")
            pieces = pieces[2:]
        for raw in pieces[::2]:
            matched = next((m for pattern in math_solver._PATTERNS if (m := pattern.fullmatch(raw.strip()))), None)
            if matched is None:
                raise ProposalRejected("Unsupported equation term.")
            fields = matched.groupdict()
            if any(len(value.replace(".", "")) > math_solver.MAX_DIGITS for value in (fields.get("num"), fields.get("den")) if value):
                raise ProposalRejected("Equation coefficient exceeds limit.")
            den = fields.get("den")
            if den and not any(c != "0" for c in den.replace(".", "")):
                raise ProposalRejected("Zero equation denominator.")
            count += 1
            if count > math_solver.MAX_TERMS:
                raise ProposalRejected("Equation term limit exceeded.")
    # Numeric bit/normalization and actually solving remain the existing
    # executor's separate authority. A proposal alone never guarantees success.


def _algebra_arguments(original, args, evidence):
    if set(args) != {"expression"} or len(evidence) != 1:
        raise ProposalRejected("Invalid algebra proposal arguments.")
    raw = _bounded_text(args["expression"], MAX_EXPRESSION_CHARS)
    copied = _bounded_text(evidence[0], MAX_EXPRESSION_CHARS)
    _span(original, copied, math=True)
    expression = _algebra_normalize(copied)
    if _algebra_normalize(raw) != expression:
        raise ProposalRejected("Equation differs from original evidence.")
    _algebra_syntax(expression)
    return AlgebraArguments(expression)


def parse_proposal(original_message: str, raw_response: str | bytes) -> Proposal:
    """Validate synthetic/future model candidate shape and literal arguments.

    NEVER returns granted permission or executes anything. Even a perfectly
    copied equation in a negative, quoted, compound, hypothetical or unrelated
    prompt may be proposed incorrectly by a generator. No semantic classifier
    is implemented here. Adapter, quality evaluation and authenticated proposal
    review/execution lifecycle are separate work.
    """
    original = _bounded_text(original_message, MAX_ORIGINAL_CHARS)
    if len(original.encode("utf-8")) > MAX_ORIGINAL_BYTES:
        raise ProposalRejected("Original exceeds byte limit.")
    data = _decode(raw_response)
    if type(data.get("schema_version")) is not int or data["schema_version"] != SCHEMA_VERSION or type(data.get("outcome")) is not str:
        raise ProposalRejected("Unknown proposal version or outcome.")
    try:
        outcome = Outcome(data["outcome"])
    except ValueError as exc:
        raise ProposalRejected("Unknown proposal outcome.") from exc
    if outcome is not Outcome.PROPOSE:
        if set(data) != {"schema_version", "outcome"}:
            raise ProposalRejected("Non-proposal may not carry arguments or actions.")
        return Proposal(SCHEMA_VERSION, outcome)
    if set(data) != {"schema_version", "outcome", "capability_id", "arguments", "evidence"}:
        raise ProposalRejected("Unexpected proposal fields.")
    cid = data["capability_id"]
    if type(cid) is not str or cid not in _registered_ids():
        raise ProposalRejected("Unknown proposal capability.")
    args, evidence = data["arguments"], data["evidence"]
    if type(args) is not dict or type(evidence) is not list or not 1 <= len(evidence) <= 2:
        raise ProposalRejected("Invalid proposal evidence or arguments.")
    if cid == CLOCK_ID:
        typed = _clock_arguments(original, args, evidence)
    elif cid == ALGEBRA_ID:
        typed = _algebra_arguments(original, args, evidence)
    else:
        raise ProposalRejected("Unknown proposal capability.")
    return Proposal(SCHEMA_VERSION, outcome, cid, typed, tuple(evidence))
