# Built-in exact one-variable algebra

Type a supported equation directly in the ordinary chat composer; no model
connection or API key is required. For example:

- `Solve 2x + 5 = 13` → x = 4 with original-equation substitution.
- `x/2 + 1/3 = 5/6` → x = 1, exact fractions.
- `தீர்க்கவும்: x²−5x+6=0` → x = 2 and x = 3 with Tamil worked steps.
- `x²−2=0` → exact radical roots plus explicitly rounded approximations.
- `x²+1=0` → no real solutions; complex roots are out of scope.
- `Solve x−x=0` → every real x is a solution.

## Scope

Recognized exact English commands include “Solve …”, “solve for x: …”,
“find x in …”, and an explicit “step by step” suffix. Tested Tamil forms
include “தீர்க்கவும்: …” and “… என்பதைத் தீர்க்கவும்”. A bare unambiguous
nontrivial equation in x is also supported. General multilingual intent,
word problems, images, handwritten mathematics, equations inside documents,
arbitrary systems, inequalities, graphing, calculus, symbolic functions,
complex roots, arbitrary code execution and unified AI reasoning are not
implemented by this tool. Ordinary prose and existing numeric calculator
expressions such as `3 x 4`, `Solve 3+4=` and `Solve 3+4==` retain their previous routes; a numeric calculator’s terminal equals/punctuation is not an algebra equation. A variable-free algebra equality must have content on both sides. Simple assignment
syntax such as `x=3+4` is not automatically treated as algebra. Use an
explicit Solve command for a single simple equality or a degenerate constant
equation.

An equation must be one equality of polynomials of degree at most two in
one variable x. Signed decimal/integer/rational coefficients, `x`, `x²`
or `x^2`, `2x`, `2*x`, `x/2`, `(1/2)x` and `1/2*x` are supported.
The ambiguous `1/2x`, division by a variable or zero, multiple equalities,
other variables, higher powers, general products/parentheses and oversized
numbers produce a supported-scope clarification where the exact math-shaped
intent was recognized. They are not evaluated. No answer is guessed. Prose
outside the exact grammar remains on its original conversational path.

The implementation uses only Python standard-library **Fraction**, **gcd**,
**lcm**, **isqrt**, and **Decimal** (no new dependency/model, no eval, general
expression evaluator or external lookup). It accepts at most 180 characters,
16 signed terms, 12 digits per numeric literal and bounded 128-bit reduced
coefficient magnitude. Independent exact rational operations collect the
original two sides and normalize by a verified nonzero scale. Linear and
rational quadratic roots are substituted into the original left and right
sides using exact fractions. Negative, zero and positive discriminants are
distinguished. Irrational roots use the exact radical formula and verify both
original sides via exact rational/radical coefficients. Approximation is
labeled with a maximum of 12 significant digits; integer square-root bounds
enclose the radical and both interval endpoints must agree on the rounded
representation before an approximate number is shown. Identities and
contradictions are handled without a division by zero.

## Privacy and processing

The ordinary signed-in chat uses the existing account-owned storage and
session/context, thread, generation and cancellation guards. The typed
equation is sent to the ChatTPG application itself for deterministic
calculation. On a hosted connection it is processed by the ChatTPG host;
on a local installation it is computed on your machine, including without
Internet access. It is **not** a browser-only private file tool, no provider,
API service, research query or external network lookup occurs. Hosted
phones need a connection to the app; Render Free may sleep.

There is no new attachment upload or sharing, no online-research opt-in,
scheduler, provider key, automatic memory, speech or paid fallback. The
tool handles only new ordinary text (unlocked General chat/draft), not
attachments, quotes, Project, Study, Plan, TOD or ongoing calls. Temporary
Chat uses no history or persistent receipt. The accountless local application
allows the endpoint only on loopback. Normal saved replies keep the original
calculation in history. The durable receipt distinguishes this reply kind
from ordinary and current-clock replies while retaining the original public
request UUID. Replays of edited, incomplete, conflicting or unavailable
receipts fail closed; valid saved replay returns the original calculation
or clarification. Clear scope restrictions are independently enforced by the
backend; unsupported/ineligible ordinary chat requests are not silently sent
to a different model by this route.

## Verification

- `tests/test_math_solver.py`: real exact result/steps, rational and radical
  validation, malformed/bounded expressions, frontend/server intent
  parity, hundreds of independently generated rational/integer known-root
  equations, actual authenticated HTTP across synthetic accounts, cancellation,
  lock, Temporary privacy, receipt replay and cross-kind transaction races.
- `tests/browser_math_solver.py`: actual Chromium/WebKit responsive ordinary
  composer, including unavailable-model and model-ready paths, accountless
  loopback, EN/Tamil, original results, saved reload, unsupported/refusal and
  Temporary privacy. External/tool/provider network requests are monitored and
  blocked in the synthetic test. Ordinary CI includes this test separately.
- Existing numeric arithmetic, time/source, file/image/PDF/table tools and
  providers continue to have their own tests; neither this feature nor its
  tests broaden external connectivity or promise AI solver coverage.
