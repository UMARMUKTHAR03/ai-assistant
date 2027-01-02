# Private exact sampled polynomial visualization

This is a bounded, original on-device mathematical artifact workflow,
not a general graphing calculator, model, or autonomous plotting tool.

## Ordinary user workflow

- Type `Plot y = 2x^2 - 3x + 1 from x = -5 to 5`, or the verified Tamil
  wrapper `வரைபடம் வரையவும்: y = x^2; x = -2 முதல் 2 வரை`.
- The normal Send recipient explains the local review. A signed-in
  ordinary General chat with no attached/quoted source, call, pending
  task or locked/study/project context opens an on-device review without
  choosing a model, provider or tool menu.
- Review all 101 exact rational points, including both interval
  endpoints, and the actual sampled PNG. Use the individual PNG or JSON
  download buttons, or Cancel. The original draft remains unchanged.
- The PNG is a **sampled polyline approximation between exact points**.
  It is not a certificate of roots, extrema, continuity, or all values
  between samples. Numeric axes and exact rational values are available
  in the full accessible table and JSON; pixel positions are rounded.

## Exact finite scope

One lowercase-x polynomial, degree 0–8, up to 16 signed monomials,
with exact integers/decimals or unambiguous rational coefficients,
such as `2x`, `2*x`, `(1/2)x`, `1/2*x`, `x/2`. Explicit rational
endpoints satisfy `-100 <= lower < upper <= 100`. The trimmed typed
command is limited to 180 Unicode code points, numeric tokens to 12
digits, reduced fractions to 128 bits and intermediate arithmetic to
256 bits. Individual evaluation or axis-scaling arithmetic overflow
refuses the entire plot, never approximates the numbers silently.

No arbitrary evaluator, trigonometric/general functions, implicit
domain, ambiguous `1/2x`, variable products/division, root solving,
higher/negative/fractional powers, compound instructions or selected
file inference. Existing data-backed CSV/TSV charting remains separate.
English and the documented Tamil wrapper are tested, not a general
multilingual natural-language parser.

## Exact sampled points and artifact boundaries

Evaluate `x_i = lower + i*(upper-lower)/100` for i=0…100 using bounded
BigInt rational arithmetic. The immutable, closed worker evaluates the
collected coefficients using Horner's rule. The review independently
reconstructs every point using the original signed terms and exact
powers; count, ordering, domain, all coefficients, and every reduced
fraction must agree. It constructs numeric geometry using exact rational
ratios and integer rounding, includes y=0 on the vertical axis extent
(and uses [-1,1] for an all-zero function), and checks point coordinates.

The browser's existing native Canvas rendering path creates a new,
bounded 1024×640 PNG (≤2 MiB); the exact JSON report (≤128 KiB)
contains source-command SHA-256, exact interval, collected coefficients,
all exact points, pixel geometry, PNG dimensions/bytes/SHA and the
approximation notice. The UI verifies the actual binary PNG signature,
dimensions and image decoding, and hashes both outputs. No original
files, user photos, external data or arbitrary executable expressions
are processed. Only an explicit individual download releases a result.

The worker accepts one closed `plot` message with no dynamic imports,
network, scripts, subworkers or model. Fixed core/worker bundle sizes and
SHA-256 hashes are independently checked by the server; static GET/HEAD
requests contain no typed query. The existing same-origin authenticated
session check is repeated before revealing a new result and before an
explicit export, together with the exact in-memory owner/context/thread,
generation/view and unchanged draft. Cancellation/changed context
terminates the worker and revokes object URLs. No result is automatically
sent, stored in chat history, uploaded or given to another tool. No
private task, planner, Voice/TOD or Sky Dive execution scope is widened.
If local runtime or arithmetic is unavailable, the explicit plot refuses,
without choosing another model.

## Verification

`tests/test_polynomial_plot.py`: 512 independently evaluated trusted
Fraction vectors with 51,712 exact x/y points, independent geometry,
strict grammar, immutable static assets and closed-worker results.
`tests/browser_polynomial_plot.py`: actual synthetic ordinary-chat
journeys in Chromium and WebKit, exact PNG pixels and independent
point/JSON arithmetic, EN/Tamil, no-key and configured mock/shared
states, source refusal, original draft/history isolation, cancellation,
pending task, and synthetic account/session change. Browser verification
uses the real application and native output, not a mock chart. This does
not establish physical mobile hardware compatibility or universal
polynomial syntax. Pinned modern Chromium/WebKit CI is required for
release. No new dependency, provider, or hosted execution is enabled.
