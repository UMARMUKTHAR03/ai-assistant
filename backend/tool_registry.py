"""Closed, provider-neutral deterministic tool broker, schema version 1.

Only the closed read-only typed-chat tools listed below are registered. No user/model
supplied tool names, dynamic imports, arbitrary execution, network or new
permissions. HTTP account/context checks and Chat's durable thread/generation
checks remain authoritative; this broker additionally binds typed arguments,
request scope and result to the selected capability at every execution.
"""
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from types import MappingProxyType
from typing import Callable
import re

from backend import current_clock, math_solver, polynomial_derivative, polynomial_integral, unit_conversion, linear_system, matrix_math, descriptive_stats, combinatorial_probability

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
SCHEMA_VERSION = 1


class ToolRejected(ValueError):
    """No tool execution or result authorization."""


class ToolCancelled(Exception):
    """Current owner/session/turn was retired before/during execution."""


@dataclass(frozen=True)
class Capability:
    id: str
    endpoint: str
    receipt_prefix: str
    label: str
    input_kind: str
    output_kind: str
    language_codes: tuple[str, ...] = ("en", "ta")
    surface: str = "ordinary_typed_general_chat"
    recipient: str = "app_local_deterministic"
    action: str = "read_only"
    max_message_chars: int = 180
    max_body_bytes: int = 2048
    max_answer_chars: int = 8192
    account_calls_per_minute: int = 30
    external_network: bool = False
    model: bool = False
    file_inputs: bool = False
    allow_temporary: bool = True

    def __post_init__(self):
        # Deliberately narrow metadata v1. New surfaces/effects require a new
        # policy and independent review, not a permissive registry entry.
        if (type(self.id) is not str or not re.fullmatch(r"local\.[a-z_]{1,32}", self.id)
                or type(self.endpoint) is not str or not re.fullmatch(r"/api/[a-z-]{1,32}", self.endpoint)
                or type(self.receipt_prefix) is not str or not re.fullmatch(r"[a-z]{1,16}:", self.receipt_prefix)
                or type(self.label) is not str or not 1 <= len(self.label) <= 40
                or self.input_kind not in ("clock_query", "real_algebra_query", "polynomial_derivative_query", "polynomial_integral_query", "unit_conversion_query", "linear_system_query", "matrix_query", "descriptive_stats_query", "combinatorial_probability_query")
                or self.output_kind not in ("answer_iana_or_no_source", "answer_no_source")
                or type(self.language_codes) is not tuple or self.language_codes != ("en", "ta")
                or self.surface != "ordinary_typed_general_chat" or self.recipient != "app_local_deterministic"
                or self.action != "read_only" or self.external_network is not False or self.model is not False
                or self.file_inputs is not False or self.allow_temporary is not True
                or any(type(n) is not int or n <= 0 for n in (self.max_message_chars, self.max_body_bytes,
                                                             self.max_answer_chars, self.account_calls_per_minute))
                or self.max_message_chars > 180 or self.max_body_bytes > 2048 or self.max_answer_chars > 8192
                or self.account_calls_per_minute > 30):
            raise ToolRejected("Unsupported local capability schema or permission.")


CLOCK = Capability("local.current_clock", "/api/current-clock", current_clock.RECEIPT_PREFIX,
                   "Current time", "clock_query", "answer_iana_or_no_source")
ALGEBRA = Capability("local.exact_algebra", "/api/math-solve", math_solver.RECEIPT_PREFIX,
                     "Algebra", "real_algebra_query", "answer_no_source")
DERIVATIVE = Capability("local.polynomial_derivative", "/api/math-derivative", polynomial_derivative.RECEIPT_PREFIX,
                        "Polynomial derivative", "polynomial_derivative_query", "answer_no_source")
INTEGRAL = Capability("local.polynomial_integral", "/api/math-integral", polynomial_integral.RECEIPT_PREFIX,
                      "Polynomial integral", "polynomial_integral_query", "answer_no_source")
UNIT = Capability("local.unit_conversion", "/api/unit-convert", unit_conversion.RECEIPT_PREFIX,
                  "Unit conversion", "unit_conversion_query", "answer_no_source")
SYSTEM = Capability("local.linear_system", "/api/math-system", linear_system.RECEIPT_PREFIX,
                    "Simultaneous equations", "linear_system_query", "answer_no_source")
MATRIX = Capability("local.matrix_operations", "/api/math-matrix", matrix_math.RECEIPT_PREFIX,
                    "Matrix determinant and inverse", "matrix_query", "answer_no_source")
STATS = Capability("local.descriptive_statistics", "/api/math-statistics", descriptive_stats.RECEIPT_PREFIX,
                    "Descriptive statistics", "descriptive_stats_query", "answer_no_source")
PROBABILITY = Capability("local.combinatorial_probability", "/api/math-probability", combinatorial_probability.RECEIPT_PREFIX,
                    "Combinations and binomial probability", "combinatorial_probability_query", "answer_no_source")
_CAPABILITIES = (CLOCK, ALGEBRA, DERIVATIVE, INTEGRAL, UNIT, SYSTEM, MATRIX, STATS, PROBABILITY)
_BY_ID = MappingProxyType({spec.id: spec for spec in _CAPABILITIES})
_BY_ROUTE = MappingProxyType({spec.endpoint: spec for spec in _CAPABILITIES})
if (len(_BY_ID) != len(_CAPABILITIES) or len(_BY_ROUTE) != len(_CAPABILITIES)
        or len({spec.receipt_prefix for spec in _CAPABILITIES}) != len(_CAPABILITIES)):
    raise RuntimeError("Duplicate deterministic capability.")


def manifest():
    """Detached serializable metadata for trusted future planners; no handlers."""
    return {"schemaVersion": SCHEMA_VERSION, "capabilities": [asdict(spec) for spec in _CAPABILITIES]}


def by_route(path):
    return _BY_ROUTE.get(path) if type(path) is str else None


def _registered(spec):
    if type(spec) is not Capability or _BY_ID.get(spec.id) is not spec:
        raise ToolRejected("Unknown deterministic capability.")
    return spec


def receipt_keys(request_id):
    # Existing durable namespaces remain byte-identical; each new tool has its own.
    return (request_id, *(spec.receipt_prefix + request_id if request_id is not None else None
                          for spec in _CAPABILITIES))


@dataclass(frozen=True)
class ClockArguments:
    tamil: bool
    places: tuple[str, ...]


@dataclass(frozen=True)
class PreparedTool:
    capability: Capability
    message: str
    arguments: ClockArguments | math_solver.Query | polynomial_derivative.Query | polynomial_integral.Query | unit_conversion.Query | linear_system.Query | matrix_math.Query | descriptive_stats.Query | combinatorial_probability.Query

    def legacy_query(self):
        if self.capability is CLOCK:
            return self.arguments.tamil, self.arguments.places
        return self.arguments


def prepare(spec, message):
    """Closed existing grammar -> typed immutable arguments, no model."""
    _registered(spec)
    if type(message) is not str or not 1 <= len(message) <= spec.max_message_chars:
        raise ToolRejected("Unsupported deterministic request.")
    if spec is CLOCK:
        args = current_clock.parse(message)
        if (type(args) is not tuple or len(args) != 2 or type(args[0]) is not bool
                or type(args[1]) is not tuple or len(args[1]) > 2
                or any(type(p) is not str or not 1 <= len(p) <= 70 for p in args[1])):
            raise ToolRejected("Unsupported current time request.")
        arguments = ClockArguments(*args)
    elif spec is ALGEBRA:
        arguments = math_solver.parse(message)
        if (type(arguments) is not math_solver.Query or type(arguments.tamil) is not bool
                or type(arguments.expression) is not str or not 1 <= len(arguments.expression) <= 360):
            raise ToolRejected("Unsupported algebra request.")
    elif spec is DERIVATIVE:
        arguments = polynomial_derivative.parse(message)
        if (type(arguments) is not polynomial_derivative.Query or type(arguments.tamil) is not bool
                or type(arguments.expression) is not str or len(arguments.expression) > 360):
            raise ToolRejected("Unsupported polynomial derivative request.")
    elif spec is INTEGRAL:
        arguments = polynomial_integral.parse(message)
        if (type(arguments) is not polynomial_integral.Query or type(arguments.tamil) is not bool
                or type(arguments.expression) is not str or len(arguments.expression) > 360):
            raise ToolRejected("Unsupported polynomial integral request.")
    elif spec is UNIT:
        arguments = unit_conversion.parse(message)
        if not unit_conversion.valid_query(arguments):
            raise ToolRejected("Unsupported unit conversion request.")
    elif spec is SYSTEM:
        arguments = linear_system.parse(message)
        if not linear_system.valid_query(arguments):
            raise ToolRejected("Unsupported simultaneous-equation request.")
    elif spec is MATRIX:
        arguments = matrix_math.parse(message)
        if not matrix_math.valid_query(arguments):
            raise ToolRejected("Unsupported matrix request.")
    elif spec is STATS:
        arguments = descriptive_stats.parse(message)
        if not descriptive_stats.valid_query(arguments):
            raise ToolRejected("Unsupported descriptive statistics request.")
    elif spec is PROBABILITY:
        arguments = combinatorial_probability.parse(message)
        if not combinatorial_probability.valid_query(arguments):
            raise ToolRejected("Unsupported combinatorics or binomial probability request.")
    else:
        raise ToolRejected("Unknown deterministic capability.")
    return PreparedTool(spec, message, arguments)


def bind_legacy(message, *, clock_query=None, math_query=None, derivative_query=None, integral_query=None, unit_query=None, system_query=None, matrix_query=None, stats_query=None, probability_query=None):
    """Internal compatibility with existing Chat.turn argument and replay tests.

    A caller cannot manufacture arguments different from the independently
    parsed original text. No route is inferred for ordinary model calls.
    """
    selected = [(spec, query) for spec, query in ((CLOCK,clock_query),(ALGEBRA,math_query),(DERIVATIVE,derivative_query),(INTEGRAL,integral_query),(UNIT,unit_query),(SYSTEM,system_query),(MATRIX,matrix_query),(STATS,stats_query),(PROBABILITY,probability_query)) if query is not None]
    if len(selected)>1:
        raise ToolRejected("Choose one deterministic reply kind.")
    if not selected:
        return None
    spec, supplied = selected[0]
    request = prepare(spec, message)
    if spec is CLOCK and (type(supplied) is not tuple or len(supplied) != 2 or type(supplied[0]) is not bool
                          or type(supplied[1]) is not tuple or any(type(p) is not str for p in supplied[1])):
        raise ToolRejected("Invalid deterministic arguments.")
    elif spec is ALGEBRA and (type(supplied) is not math_solver.Query or type(supplied.tamil) is not bool
                              or type(supplied.expression) is not str):
        raise ToolRejected("Invalid deterministic arguments.")
    elif spec is DERIVATIVE and (type(supplied) is not polynomial_derivative.Query or type(supplied.tamil) is not bool
                                 or type(supplied.expression) is not str):
        raise ToolRejected("Invalid deterministic arguments.")
    elif spec is INTEGRAL and (type(supplied) is not polynomial_integral.Query or type(supplied.tamil) is not bool
                               or type(supplied.expression) is not str):
        raise ToolRejected("Invalid deterministic arguments.")
    elif spec is UNIT and not unit_conversion.valid_query(supplied):
        raise ToolRejected("Invalid deterministic arguments.")
    elif spec is SYSTEM and not linear_system.valid_query(supplied):
        raise ToolRejected("Invalid deterministic arguments.")
    elif spec is MATRIX and not matrix_math.valid_query(supplied):
        raise ToolRejected("Invalid deterministic arguments.")
    elif spec is STATS and not descriptive_stats.valid_query(supplied):
        raise ToolRejected("Invalid deterministic arguments.")
    elif spec is PROBABILITY and not combinatorial_probability.valid_query(supplied):
        raise ToolRejected("Invalid deterministic arguments.")
    if supplied != request.legacy_query():
        raise ToolRejected("Invalid deterministic arguments.")
    return request


@dataclass(frozen=True)
class TurnScope:
    # Values constructed by the current trusted Chat.turn, never from a tool
    # response. Existing server-side DB/session checks remain outside this type.
    thread_id: str
    request_id: str
    draft_project: str
    has_project_id: bool = False
    has_files: bool = False
    has_personal_provider: bool = False
    has_shared_provider: bool = False
    has_voice: bool = False
    has_visual: bool = False
    plan: bool = False
    study: bool = False
    edit: bool = False
    reuse: bool = False
    context_consent: bool = False
    personalized: bool = False
    has_temporary_context: bool = False


def authorize_ingress(spec, *, accounts, owner_present, session_present, context_headers, local_loopback):
    """Additional deterministic-route ingress fence; not a replacement for
    authenticated cookie/origin/context comparison by existing Accounts.
    """
    _registered(spec)
    if type(accounts) is not bool or type(owner_present) is not bool or type(session_present) is not bool or type(context_headers) is not int or type(local_loopback) is not bool:
        raise ToolRejected("Invalid deterministic ingress scope.")
    if accounts:
        if not owner_present or not session_present or context_headers != 1:
            raise ToolRejected("Open " + spec.label.lower() + " from your workspace.")
    elif not local_loopback:
        raise ToolRejected("Open the local workspace on this computer.")


def authorize(request, scope):
    if type(request) is not PreparedTool or type(scope) is not TurnScope:
        raise ToolRejected("Invalid deterministic scope.")
    spec = _registered(request.capability)
    if (type(scope.thread_id) is not str or type(scope.draft_project) is not str
            or (scope.thread_id not in ("__draft__", "__temp__")
             and not _UUID.fullmatch(scope.thread_id)) or type(scope.request_id) is not str
            or not _UUID.fullmatch(scope.request_id) or scope.draft_project not in ("", "General")
            or scope.thread_id == "__temp__" and not spec.allow_temporary
            or any(value is not False for value in (scope.has_project_id, scope.has_files, scope.has_personal_provider,
                scope.has_shared_provider, scope.has_voice, scope.has_visual, scope.plan, scope.study, scope.edit,
                scope.reuse, scope.context_consent, scope.personalized, scope.has_temporary_context))):
        raise ToolRejected("Use an ordinary typed chat for " + spec.label.lower() + ".")
    # A typed dataclass from another step is not its own authorization.
    args=request.arguments
    if spec is CLOCK and (type(args) is not ClockArguments or type(args.tamil) is not bool
                          or type(args.places) is not tuple or any(type(p) is not str for p in args.places)):
        raise ToolRejected("Invalid deterministic arguments.")
    if spec is ALGEBRA and (type(args) is not math_solver.Query or type(args.tamil) is not bool
                            or type(args.expression) is not str):
        raise ToolRejected("Invalid deterministic arguments.")
    if spec is DERIVATIVE and (type(args) is not polynomial_derivative.Query or type(args.tamil) is not bool
                               or type(args.expression) is not str):
        raise ToolRejected("Invalid deterministic arguments.")
    if spec is INTEGRAL and (type(args) is not polynomial_integral.Query or type(args.tamil) is not bool
                             or type(args.expression) is not str):
        raise ToolRejected("Invalid deterministic arguments.")
    if spec is UNIT and not unit_conversion.valid_query(args):
        raise ToolRejected("Invalid deterministic arguments.")
    if spec is SYSTEM and not linear_system.valid_query(args):
        raise ToolRejected("Invalid deterministic arguments.")
    if spec is MATRIX and not matrix_math.valid_query(args):
        raise ToolRejected("Invalid deterministic arguments.")
    if spec is STATS and not descriptive_stats.valid_query(args):
        raise ToolRejected("Invalid deterministic arguments.")
    if spec is PROBABILITY and not combinatorial_probability.valid_query(args):
        raise ToolRejected("Invalid deterministic arguments.")
    if prepare(spec, request.message) != request:
        raise ToolRejected("Invalid deterministic arguments.")


@dataclass(frozen=True)
class Source:
    publisher: str
    title: str
    url: str
    retrieved: str
    dateType: str


@dataclass(frozen=True)
class ToolResult:
    answer: str
    sources: tuple[Source, ...]

    def message_sources(self):
        return [asdict(source) for source in self.sources]


def _validate_output(spec, answer, sources):
    if type(answer) is not str or not 1 <= len(answer) <= spec.max_answer_chars or type(sources) is not list:
        raise ToolRejected("Invalid deterministic tool result.")
    if (spec is not CLOCK and sources) or len(sources) > 1:
        raise ToolRejected("Invalid deterministic tool sources.")
    if spec in (DERIVATIVE, INTEGRAL, UNIT, SYSTEM, MATRIX, STATS, PROBABILITY):
        try:
            limit=polynomial_derivative.MAX_ANSWER_BYTES if spec is DERIVATIVE else polynomial_integral.MAX_ANSWER_BYTES if spec is INTEGRAL else unit_conversion.MAX_ANSWER_BYTES if spec is UNIT else linear_system.MAX_ANSWER_BYTES if spec is SYSTEM else matrix_math.MAX_ANSWER_BYTES if spec is MATRIX else descriptive_stats.MAX_ANSWER_BYTES if spec is STATS else combinatorial_probability.MAX_ANSWER_BYTES
            if len(answer.encode("utf-8")) > limit:
                raise ToolRejected("Invalid deterministic tool result.")
        except UnicodeError as exc:
            raise ToolRejected("Invalid deterministic tool result.") from exc
    validated = []
    for row in sources:
        if (type(row) is not dict or set(row) != {"publisher", "title", "url", "retrieved", "dateType"}
                or row["publisher"] != "IANA" or row["title"] != "IANA time zone database " + current_clock.IANA_VERSION
                or row["url"] != current_clock.SOURCE_URL or row["dateType"] != "retrieved"
                or type(row["retrieved"]) is not str or not 1 <= len(row["retrieved"]) <= 64
                or any(type(value) is not str for value in row.values())):
            raise ToolRejected("Invalid deterministic tool source.")
        try:
            if datetime.fromisoformat(row["retrieved"]).utcoffset() != timedelta(0):
                raise ValueError
        except (ValueError, OverflowError) as exc:
            raise ToolRejected("Invalid deterministic tool source time.") from exc
        validated.append(Source(**row))
    return ToolResult(answer, tuple(validated))


def _compute(request):
    # Only prepared and authorized internal callers reach this closed dispatch.
    if request.capability is CLOCK:
        output=current_clock.clock_answer(request.legacy_query())
        if type(output) is not tuple or len(output) != 2:
            raise ToolRejected("Invalid deterministic tool result.")
        answer, sources = output
    elif request.capability is ALGEBRA:
        answer, sources = math_solver.solve(request.arguments), []
    elif request.capability is DERIVATIVE:
        answer, sources = polynomial_derivative.solve(request.arguments), []
    elif request.capability is INTEGRAL:
        answer, sources = polynomial_integral.solve(request.arguments), []
    elif request.capability is UNIT:
        answer, sources = unit_conversion.solve(request.arguments), []
    elif request.capability is SYSTEM:
        answer, sources = linear_system.solve(request.arguments), []
    elif request.capability is MATRIX:
        answer, sources = matrix_math.solve(request.arguments), []
    elif request.capability is STATS:
        answer, sources = descriptive_stats.solve(request.arguments), []
    elif request.capability is PROBABILITY:
        answer, sources = combinatorial_probability.solve(request.arguments), []
    else:
        raise ToolRejected("Unknown deterministic capability.")
    return answer, sources


def execute(request, scope, *, current: Callable[[], bool]):
    """Execute one registered pure, bounded tool only. Reject stale result.

    `current` is a server-owned session/generation/cancellation predicate.
    The caller also holds the existing owner DB/thread and commit fences. The
    v1 algorithms already have strict input/operation bounds; no subprocess,
    arbitrary evaluator, provider, callable from user, or generic HTTP dispatch.
    """
    authorize(request, scope)
    if not callable(current):
        raise ToolRejected("Invalid deterministic execution scope.")
    if current() is not True:
        raise ToolCancelled
    answer, sources = _compute(request)
    if current() is not True:
        raise ToolCancelled
    return _validate_output(request.capability, answer, sources)


@dataclass(frozen=True)
class PreviewScope:
    # Nonpersisting saved General conversation, not a Chat.turn receipt or a
    # client-selected capability. The authenticated handler checks the real
    # owner DB, current session, generation, pending task and conversation.
    thread_id: str
    generation: int


def prepare_preview(message):
    """Exactly one original-text clock/algebra parser; no client tool selector."""
    if type(message) is not str or not 1 <= len(message) <= 180 or message.strip() != message:
        raise ToolRejected("Use a supported typed clock or algebra question.")
    choices = []
    for spec in (CLOCK, ALGEBRA):
        try:
            choices.append(prepare(spec, message))
        except ToolRejected:
            pass
    if len(choices) != 1:
        raise ToolRejected("Use one supported typed clock or algebra question.")
    return choices[0]


def execute_preview(message, scope, *, current):
    """Only the explicitly allowlisted, nonpersisting preview surface.

    This does not construct an ordinary turn, receipt, or task, and does not
    authorize a general registry/planner operation on another surface.
    """
    if (type(scope) is not PreviewScope or type(scope.thread_id) is not str
            or not _UUID.fullmatch(scope.thread_id) or type(scope.generation) is not int
            or not 0 <= scope.generation <= (1 << 53) - 1 or not callable(current)):
        raise ToolRejected("Choose an active saved ordinary chat.")
    request = prepare_preview(message)
    if current(scope) is not True:
        raise ToolCancelled
    answer, sources = _compute(request)
    result = _validate_output(request.capability, answer, sources)
    if current(scope) is not True:
        raise ToolCancelled
    return request.capability, result
