# Provider-neutral local tool workflow registry — schema 1

**Scope:** the first Task 1.1 reusable broker slice, not general AI tool calling or unlimited model/language support. Verified live predecessor: 13ddf12af0d09060e0a8d702348984845a64f014. The original slice routed named-city clock/date and exact one-variable real-domain algebra through this closed, provider-neutral registry and policy. The scoped derivative and indefinite integral extensions add separate exact capabilities; the original two underlying grammars, source rules, calculation, rendering, endpoint contracts, per-tool rate caps and account/thread storage remain unchanged. There is no new generic tool endpoint, UI button, paid fallback, model invocation, download, external URL fetch, arbitrary command/evaluator, or permission expansion.

## Actual user journeys and source map

| Workflow | User input and visible result | Preflight / sender | Authoritative executor and evidence | Existing permissions preserved |
|---|---|---|---|---|
| `local.current_clock` | Exact supported named city time/date/comparison in ordinary chat. Existing Current time recipient label; local checked time and pinned IANA source, or honest clarification/unavailable. | [`current-clock.js`](../web/js/current-clock.js), closed [`chat.js`](../web/js/chat.js) registry | POST `/api/current-clock`; [`app.py`](../app.py) authenticated `_exact_chat` → [`tool_registry.py`](../backend/tool_registry.py) prepare/bind/authorize/execute → [`current_clock.py`](../backend/current_clock.py). Existing response and source receipt; [clock scope](CURRENT_CLOCK.md). | Owner/cookie/context, current generation/active General chat (including supported Temporary), no files/voice/camera/Plan/Study/private history/model/provider. |
| `local.exact_algebra` | Exact supported one-variable real linear/quadratic equation; existing Algebra recipient label, worked exact/fraction/radical solution with check, no invented source, or honest unsupported. | [`math-solver.js`](../web/js/math-solver.js), same closed registry | POST `/api/math-solve`; same authenticated broker → [`math_solver.py`](../backend/math_solver.py). Existing correctness checks; [algebra scope](EXACT_ALGEBRA.md). | Same ordinary typed scope and independent reply namespace. Original calculator/ordinary model route unchanged. |
| `local.polynomial_derivative` | Exact first derivative of a single bounded rational polynomial in lowercase x, powers 0–8; worked term-by-term power rule and checked coefficient result, or honest refusal. | [`math-derivative.js`](../web/js/math-derivative.js), same closed registry and explicit source/operand refusals | POST `/api/math-derivative`; authenticated broker → [`polynomial_derivative.py`](../backend/polynomial_derivative.py). [Derivative scope and verification](POLYNOMIAL_DERIVATIVE.md). | Same typed ordinary scope with its own receipt namespace and no sources; no upload, provider, general evaluator, task or planner expansion. |
| `local.polynomial_integral` | Exact indefinite integral of a single bounded rational polynomial in lowercase x, powers 0–8; per-source power rule, collected result through degree 9 and one +C, exact derivative check, or honest refusal. | [`math-integral.js`](../web/js/math-integral.js), same closed registry and explicit math/source refusal | POST `/api/math-integral`; authenticated broker → [`polynomial_integral.py`](../backend/polynomial_integral.py). [Integral scope and verification](POLYNOMIAL_INTEGRAL.md). | Same typed ordinary scope with separate receipt and no source/model/upload; no definite integration, general evaluator, task or planner expansion. |

One immutable registry entry contains stable ID, endpoint, receipt prefix, typed input/output kind, recipient, effect, explicit language codes, allowed surface/Temporary, max message/body/output/rate and no file/model/network capabilities. V1 is fail-closed: IDs/paths/prefixes are unique, schema is validated, only identity-registered entries execute, typed arguments are parsed again from submitted message and exactly bound to scope. The serializable internal manifest is detached data (no handler, token, owner identity or object reference); there is **no public manifest or arbitrary tool-call endpoint**. Future planner may use a safe metadata subset, not grant itself capabilities.

```mermaid
flowchart LR
  A[Ordinary text composer] --> B[Existing exact classifiers + closed client registry]
  B --> C[Existing recipient and typed scope]
  C --> D[Existing selected exact HTTP route]
  D --> E[Account cookie / origin / context + current session]
  E --> F[Registry typed input + turn policy]
  F --> G[Existing owner DB / thread / generation / replay fence]
  G --> H[Only registered clock, algebra, derivative or integral executor]
  H --> I[Bound typed result / source + current owner check]
  I --> J[Existing guarded commit or Temporary response]
```

The server reconstructs eligibility independently of browser state or proposed arguments. The trusted handler checks exact request shape (only `message`, `threadId`, `requestId`, `generation`), existing cookie/origin/current workspace context; accountless mode remains loopback-only. The turn constructs actual scope flags (project, files, provider, voice/camera, Plan/Study, edit/reuse, personalization and history) rather than accepting flags supplied by a planner. Existing DB checks before execution/replay and at commit still authenticate the owned active thread and invalidate lock/archive/study/scope changes; the broker also checks actual session/generation/disconnection before and after the bounded pure computation and verifies the returned typed result. Only the fixed IANA citation record for clock is accepted, with UTC checked timestamp; algebra, derivative and integral carry no citations. Result type and size are constrained. No external call is performed to the citation URL. Tool inputs are text ≤180 characters, request body ≤2,048 bytes, per-account existing 30 calls/minute per tool, result ≤8,192 answer characters with ≤1 bounded fixed source; underlying parser/term/city and integer-size limits remain. Existing frontend network timeout and cancellation remain; pure algorithms have already bounded operations, not a new general execution runtime. Errors are honest and never invoke an ordinary model as fallback.

Existing ordinary model, clock and algebra namespaces remain byte-compatible for UUID replay, and derivative and integral each have a separate internal namespace; same committed receipt returns original history, mismatched route-kind/edited/locked/cross-owner receipts fail. Concurrent mixed-kind DB collision checks retained. The exact receipt queries use a fixed registered tuple of ordinary, clock, math, derivative and integral namespaces; both replay and guarded commit check every competing kind. Adding another durable tool still requires a reviewed receipt/query compatibility update, not arbitrary capability discovery. Temporary results do not persist as before. In an ordinary model-ready chat, unrelated natural-language/prompt, arithmetic punctuation and file route behavior remains on its existing path; it is not covertly submitted to this registry. Both dispatch and preflight use same closed client registry and existing trim normalization; eligible image/PDF/table/Word/PPTX/comparison routes remain earlier; the derivative and integral explicitly refuse unsupported file/quote/voice/task context before any provider or upload. The inert proposal planner continues to project only the original clock and algebra IDs, and separate durable tasks still support only their original linear algebra scope. Other existing permissions unchanged: TOD, files, connectors, public research consent, scheduler, explicit BYOK and shared model, no new automatic actuation. Sky Dive has only the separately scoped read-only preview described below.

### Sky Dive read-only preview

A separate, nonpersisting **typed source-free preview** uses only the
original clock and algebra parsers and the same internal closed pure
calculation/output validation. The ordinary registry metadata,
endpoint/receipt namespaces, permissions, planner projection and delegated
task allowlist are unchanged. No capability ID or arguments are supplied by
the client. A genuine unchanged typed Sky Dive submit uses same-origin
`POST /api/local-tool-preview` with precisely `message`, saved UUID
`threadId`, and `generation`. The server independently parses the
original text against exactly two allowlisted grammars; no arbitrary
execution, visual/media, speech, new task, model/provider or history path.

The existing signed-in cookie/origin/identity/security gates remain
authoritative; preview ingress does not select a provider or create a
workspace. The already-open owner workspace must contain that active
saved ordinary General conversation; reject accountless, new draft,
Temporary, TOD, project, locked/archived/Study, assistant paused and
pending separate tasks. A read-only eligibility check and actual current
session/generation/disconnection checks run before and after calculation.
The final non-computing `POST /api/local-tool-preview-scope` accepts only
`threadId` and `generation`, authenticates the actual owner/session/context
and rechecks exact saved-thread eligibility, and returns just `ok`,
`threadId` and `generation`. Both endpoint fences check the actual session
before the last short state/generation/eligibility read, never after it.
Neither accepts a caller-supplied tool kind or reads history. The exact JSON
singleton body is at most 2048 bytes, calculation text at most 180
characters, separate 30 calculations/minute and 30 scope checks/minute
per account (existing general account rate still applies), 5s body-read
and 8s processing eligibility deadline. Output/source rules are the
existing bounded pure tools. Infrastructure
or database timeouts may still preclude an answer; nothing retries or
changes recipient. This new route does not construct `Chat.turn` or an
ordinary turn/receipt, and it does not claim a new general registry surface.

The Sky Dive client requires actual trusted typed input and submit gesture,
no file/quote/frame/call/voice/browser/native review, source/saved scope
eligibility, matching local draft and account/thread/view/generation
throughout, abort/deadline, and one final fresh actual scoped acknowledgement
before literal text disclosure, with exact same thread/gen and no further
await. This does not claim atomicity across browser and server after the
response. Explicit existing visual-source questions remain on their reviewed
frame path; clearly compound local question plus another action refuses
instead of submitting a frame. Neither `show()` nor `speak()` is used for
the new read-only result. No
server chat-history/task mutation or model fallback; existing ordinary,
visual, fixed-action and reviewed media journeys remain separate.
Tests: [pure/HTTP](../tests/test_sky_local_tool_preview.py),
[actual browser workflow](../tests/browser_sky_local_tool_preview.py) and
existing [shared model browser fixture](../tests/browser_shared_main_chat.py).
Fresh matching Chromium/WebKit and hosted verification are required before
live; physical mobile and broad multilingual/voice/Sky planning are not
inferred from these bounded tests.

### Language and model candidacy (explicitly limited)

Supported natural-language command wrappers for these deterministic capabilities are the explicit English and Tamil forms, plus existing supported standalone algebra notation. Each calculus operation requires its explicit supported mathematical imperative and has no general-language or symbolic parser. This is **not** multilingual semantic understanding. Hindi, Arabic, Telugu, French, Japanese and other ordinary-language requests are not silently recast as exact local calls. Unknown city under recognized English syntax receives clarification; no location inference. Ordinary requests may use an explicitly selected usable model according to existing behavior; missing key/model preserves draft and disables unsupported send. General multilingual intent planning requires a separate proven model/structured intent and safe clarification path; it cannot extend the broker's permission or grammar by guessing. Do not mislabel the current scope as all languages.

Candidate review (official sources checked 1 January 2027):

- [Ollama tool support](https://ollama.com/blog/tool-support) and [structured outputs](https://docs.ollama.com/capabilities/structured-outputs) describe local JSON/function-call possibilities, not accuracy or authorization. Existing ChatTPG supports configured local Ollama and limited model adapters. The isolated review computer had no installed/running Ollama binary or available model, and the explicit 127.0.0.1:11434 connection probe returned ECONNREFUSED; no model was downloaded, called or tested. No inference or multilingual planner claim. A future explicit existing installed compatible local model (e.g. a verified Qwen family digest) may produce structured candidate intent only, not execute. Check exact weights/license/RAM/latency, actual unseen multilingual positives, negation, ambiguous and unknown/unsafe request abstention, and reject extra/oversized fields before trusted scope binding.
- [FunctionGemma official overview](https://ai.google.dev/gemma/docs/functiongemma): research candidate 270M function-calling base, intended for further task tuning, open weights under Gemma terms (not interchangeable with permissively licensed software). Exact redistribution/license, quantization, accuracy especially Tamil/Hindi/Arabic and CPU/memory proof are prerequisites. No model download or runtime integration in v1. No automatic cloud fallback.
- [LangGraph MIT license](https://github.com/langchain-ai/langgraph/blob/main/LICENSE) and [overview](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/README.md) describe graph orchestration/durable state/interrupts; [dependency manifest](https://github.com/langchain-ai/langgraph/blob/main/libs/langgraph/pyproject.toml) on the rolling main branch shows several supporting packages. MIT code is not free compute. Two closed existing single-step tools do not need new framework dependency, arbitrary executor or separate service. Existing standard-library Python dataclasses/strict validation + browser JS + current SQLite receipts are the minimal fit. Re-evaluate graph orchestration only after the authorized scoped planner and multi-step workflow proof, with exact released version/license/pin review. No LangGraph install.

### Maintained workflow roadmap — gates before new capability

1. **Registry and permission broker (this slice):** original clock + algebra foundation plus separately bounded derivative and indefinite integral, deterministic real UI and HTTP proof; no new user-facing feature claim except the common safe foundation and preserved behavior.
2. **Automatic multilingual planner (next feasibility):** model-backed structured *proposal* only when approved installed local model exists, language identity and route confidence/clarification; no direct executing model output, generic route or model fallback. Compare representative unseen languages, exact typed field schema, negative prompt injection, mixed request, ordinary Q&A, scope and data transfer, no permission extension.
3. **Multistep, evidence and progress:** bounded declarative DAG of already registered read-only tools, explicit owner/scope and exact resource limits; source-derived receipt, cancellation, duplicate prevention. Separate artifact/download approval. Not arbitrary Python, shell or background subscription.
4. **Generic file operations:** progressively register existing private deterministic file readers/editors/diff/table and actual output operations only after preserving each source identity/digest/cancel/consent; native local processing and original unchanged. No PDF/OCR/image generative or visual fidelity claims beyond proven boundaries.
5. **Grounded public web:** external sources remain separate capability class and default-off scoped query consent. Only after real lawful source/retrieval date/schema/rate/availability proof; existing source contract holds remain. No use of schedule permission or model hallucination as live information.

### Acceptance and tests

- [`test_tool_registry.py`](../tests/test_tool_registry.py): checked schema and immutable closed registry, allowed current endpoint only, client/backend metadata and unseen exact command parity, representative unsupported language natural commands, forged/changed typed arguments and mode/owner ingress denials, typed answer/source output bounds and cancellation, actual authenticated HTTP broker invocation of both original endpoints with saved replay/no extra computation, wrong-account denial, Temporary no history, no generic execution endpoint or external/model fallback, direct internal call restriction.
- Existing [`test_current_clock.py`](../tests/test_current_clock.py), [`test_math_solver.py`](../tests/test_math_solver.py): unchanged DST/math, reply namespace and race, parser, owner/context/generation/thread/lock/temporary and provider-arithmetic regressions. Existing real [`browser_current_clock.py`](../tests/browser_current_clock.py) and [`browser_math_solver.py`](../tests/browser_math_solver.py) now additionally check closed registry and unsupported-language wrappers; established signed-in desktop/mobile Chromium/WebKit, local, model-ready and exact receipt evidence preserved; no remote provider call except synthetic fixture ordinary model path. Fresh exact full CI/review required before live. Physical device and general planner not verified by these tests.

Derivative extension verification: [`test_polynomial_derivative.py`](../tests/test_polynomial_derivative.py), [`browser_polynomial_derivative.py`](../tests/browser_polynomial_derivative.py), fixed-registry assertions and preserved existing clock/algebra/task/shared tests. Independent local SymPy oracle is test-only and requires the already installed 1.14.0; no dependency or model acquisition is part of runtime.

Integral extension verification: [`test_polynomial_integral.py`](../tests/test_polynomial_integral.py), [`browser_polynomial_integral.py`](../tests/browser_polynomial_integral.py), all five receipt aliases checked before replay/commit; prior derivative, algebra and clock IDs/paths remain unchanged. The installed local SymPy1.14 oracle is optional test evidence using trusted coefficients only; no runtime dependency. Planner and separate-task capability projections are intentionally unchanged. Exact current modern CI/browser and hosted release verification are prerequisites, not inferred from local tests.

### Exact simultaneous equations extension

The sixth ordinary typed deterministic capability is `local.linear_system` at `/api/math-system`, with independent `system:` receipt namespace. One explicit bounded two-variable linear system, exact Fraction solution and both-original-equations verification. The existing five endpoints/IDs remain unchanged and all seven receipt aliases are fenced before replay and commit; this does not add any planner, separate-task, Sky Dive preview or TOD capability. Independent trusted coefficient matrix oracle and real scoped ordinary-chat verification: [full linear system workflow](LINEAR_SYSTEM.md). No new runtime dependency, model or external lookup.

### Private local TOD calculator-only call

A separate explicitly consented foreground local account pilot reuses only clock and algebra's exact parsers and bounded computation, not an ordinary registry scope, model reply, task planner or generic voice authorization. Final selected TinyASR text only (no audio) → ephemeral owner/session/generation/call receipt → actual paired private saved call text → final non-computing receipt/scope fence → visible text. No hosted, provider, recap, auto task or TTS fallback. See [workflow, provenance and limits](LOCAL_TOD_CALCULATOR.md). Existing ordinary/mixed-model call remains separate.


### Exact matrix determinant and inverse

The seventh ordinary typed capability `local.matrix_operations` at
`/api/math-matrix` uses the distinct internal `matrix:` receipt.
One literal 2×2/3×3 rational matrix, determinant or inverse only.
[Exact arithmetic, scope and verification](MATRIX_MATH.md).
All existing seven other receipt kinds are checked for collisions, and
Sky Dive, local TOD, the inert planner and delegated tasks retain their
original, separately authorized projections.


### Exact typed descriptive statistics

The eighth ordinary typed capability `local.descriptive_statistics`
at `/api/math-statistics` uses a distinct `stats:` receipt.
One bounded literal numeric list, exact Fraction measures; separate explicitly
named population/sample variance and rational or exact radical standard deviations.
[Scope and verification](DESCRIPTIVE_STATS.md). Prior namespaces and all
separate Sky, TOD, planner and task projections remain unchanged.


### Exact combinations, permutations and one binomial probability

The ninth ordinary typed capability `local.combinatorial_probability`
at `/api/math-probability` uses distinct `probability:` receipt.
Finite literal n/r/k/p only, exact count and one point probability,
independent integer/recurrence and Bernoulli convolution checks.
[Scope and tests](COMBINATORIAL_PROBABILITY.md). No new task, planner,
Sky, TOD or agent permission; prior receipt kinds retained.
