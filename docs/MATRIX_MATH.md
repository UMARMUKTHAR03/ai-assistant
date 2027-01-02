# Exact small matrix determinant and inverse

## Ordinary user workflow
- Type `Find the determinant of [[1,2],[3,4]]` for the exact scalar -2.
- Type `Find the inverse of [[2,1],[1,1]]` for the exact rational matrix [[1,-1],[-1,2]].
- Tamil: `அணிக்கோவையைக் கணக்கிடு: [[1,2],[3,4]]` and `தலைகீழ் அணியைக் கணக்கிடு: [[2,1],[1,1]]`.
- One literal bracket/comma square matrix, exactly 2×2 or 3×3; optional
  “matrix” noun or trailing “step by step”, signed integers, finite decimal
  fractions or literal numerator/positive-denominator (e.g. -1/2).
  Explicit attached-matrix references need typed clarification, not automatic
  file input. Unsupported shapes, variables, expressions, exponent notation,
  zero denominators, oversized inputs and compounds produce clarification,
  not a guessed answer. Ordinary software/how-to or non-matrix inverse
  questions are not this exact tool.

## Verification and limits
Bounded parser, 180 raw Unicode codepoints, 12 decimal digits per numeric
token, 128-bit reduced rational numerator/denominator, 256-bit checked
unreduced intermediates, 8KiB UTF-8 answer cap. Fraction arithmetic only,
no arbitrary expression interpreter or model. Exact first-row cofactor
expansion independently checked by at most six signed permutation products.
A nonzero determinant enables deterministic Gauss–Jordan elimination with
elementary row swaps, scaling and subtraction, never an approximate inverse.
The left augmented block must equal I, and both A×A⁻¹ and A⁻¹×A must equal I
exactly. Singular matrices have no inverse. No generalized linear algebra,
matrix expression language, pseudoinverse, eigenvalues or complex entries.

Separate `local.matrix_operations` capability, fixed `/api/math-matrix`,
strict singleton JSON message/threadId/requestId/generation only, distinct
`matrix:` receipt. Current owner/account/session and workspace context,
origin, active ordinary General thread or allowed Temporary typed chat,
current generation, no attachments/quotes/voice/visual/provider/Plan/Study,
no pending task, cancellation and exact multi-kind replay/commit checks.
No new planner/TOD/Sky/agent/task capacity; all earlier routes remain
unchanged. Optional missing local script for documented command gives
reload clarification before any ordinary send. No file transfer or model.

The standard-library independent reference uses trusted generated Fraction
matrices, triangular elimination for determinant and adjugate for inverse;
replays actual elementary row operations and verifies both products. 512
seeded positive/singular rational matrices. Optional locally installed
SymPy1.14.0 separate oracle uses numeric matrices only (no user-text
sympify), not a new application/CI dependency. Tests also exercise real
disposable authenticated HTTP, strict envelope, route-kind collisions,
owner/Stop/Temporary/task, and ordinary typed browser journeys for EN/TA
with no provider or raw source transfer. Fresh matching Chromium/WebKit CI
is required before release; viewport emulation is not physical mobile proof.
