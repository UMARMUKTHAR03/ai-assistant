# Exact combinations, permutations and one binomial probability

## Ordinary typed workflow
- `Calculate combinations: n=10, r=3` returns C(10,3)=120 (order does not matter).
- `Calculate permutations: n=10, r=3` returns P(10,3)=720 (order matters).
- `Calculate binomial probability: n=10, k=3, p=1/2` returns exact P(X=3)=15/128.
- Tamil exact wrappers: `சேர்வுகளைக் கணக்கிடு:`, `வரிசைமாற்றங்களைக் கணக்கிடு:`, `இருறுப்புப் பரவல் நிகழ்தகவைக் கணக்கிடு:`, same literal parameters.

English colon or explicit finite "for/with n=" / "n=" forms, bare named
operation asks for typed clarification. Optional step by step, steps always
shown. Counts require canonical nonnegative integer n/r with 0≤r≤n≤100.
Single binomial requires integer n/k 0≤k≤n≤32 and literal finite decimal,
integer or fraction p in [0,1] (e.g. .5 or 1/2, not percent syntax).
The model does not infer p, k or n, a population, distribution or data
from uploaded files. Explicit source reference gets typed clarification;
ordinary how-to/software questions remain on their existing path.

## Exact arithmetic and proofs
Finite combination recurrence (at most 100 steps; symmetry reduces count),
exact integer division at each step, independent standard-library comb
with symmetry and applicable Pascal identities. Permutation descending
product, exact perm and C(n,r)×r! identity; empty product 1. Checked
128-bit reduced result and 256-bit unreduced integer intermediates mean
some otherwise valid high nPr inputs are honestly refused, not truncated.
No factorial expansion beyond the accepted finite bounded proof.

For independent trials with constant p, binomial P(X=k)=C(n,k) p^k (1−p)^(n−k),
exact Fraction arithmetic, exponent loops at most32, literal numerator/denominator
size12 digits. Independently verify by bounded Bernoulli convolution, checking
each probability in [0,1], total exact mass1 and actual point probability
equal to direct formula. n=0/k=0 and p=0 or1 handled exactly including empty
products. Output exact worked factors and rational answer, no floating
approximation or general probability/model/inference/cumulative-tail
or arbitrary evaluator. Raw180 Unicode codepoint cap, no inner controls,
128-bit reduced rational/256-bit checked intermediates and 8KiB UTF8 answer.
Over-limit values clarify rather than guess.

## Scope and verification
Separate `local.combinatorial_probability` capability, `/api/math-probability`
strict singleton typed UTF8 JSON message/threadId/requestId/generation,
distinct `probability:` receipt; actual current owner/account/session/context,
origin, current generation, ordinary active General or prior eligible
Temporary only; no file/quote/provider/voice/visual/Plan/Study/pending task.
Existing replay/commit/cancel checks all competing namespaces.
No new tool mode, key, model, provider, planner, preview, TOD or agent/task
execution permissions. Unavailable local controller for explicit exact or
local-reference wording produces narrow reload clarification before any
file or model action; unrelated ordinary software/educational workflow remains.

Independent trusted factorial/comb/perm and direct Fraction binomial point
probability/full outcome sum oracle: 512 generated vectors, overflow refusal
and endpoint/zero cases. Optional installed SymPy1.14.0 trusted numeric vectors
512, no raw symbolic text or runtime dependency. Actual disposable HTTP and
ordinary browser synthetic fixtures verify EN/TA, count/probability, precise
saved/Temporary/Stop/account/pending/no-source constraints, prior routes and
degraded controller. Fresh matching modern Chromium/WebKit CI mandatory;
no physical phone or general-purpose model capability claim.
