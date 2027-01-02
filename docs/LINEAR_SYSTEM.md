# Exact simultaneous two-variable linear equations

## Ordinary typed chat

Use one explicit bounded English or Tamil request:

- `Solve the system: 2x + y = 5; x - y = 1`
- `Solve simultaneous linear equations: x + y = 2; 2x + 2y = 4`
- `சமன்பாட்டுத் தொகுப்பைத் தீர்க்கவும்: (1/2)x + y = 2; x - y = 1`

The existing typed composer selects the built-in exact deterministic **simultaneous equations** recipient before any provider, attachment processing or model/key requirement. No external lookup, AI model or file inputs; existing private local and signed-in ordinary General chat and Temporary typed-chat scope rules apply. The output is a worked text answer, not tool output from a model, arbitrary expression evaluation, task agent or a voice/visual/action grant. The input equations must use lowercase x/y, exactly two equalities separated by exactly one semicolon. No inferred equations from a source, picture or document. Exact math wrapper may include `step by step`; steps are always supplied. Ordinary unrelated system design, single-variable algebra, integration, unit conversion, generic calculus/educational questions retain their own existing paths.

Supported term syntax is a signed sum of constants and linear x/y terms on either original side: integers, decimals and explicit rational coefficients, e.g. `2x`, `2*x`, `.5y`, `(1/2)x`, `1/2*x`, `x/2`. No ambiguous `1/2x`, variable product or division, powers or functions, other variables, general parentheses/products, conditionals, inequalities, code, arbitrary mathematical statements, inferred equations or commands. The known minus/multiplication/division mathematical symbols are recognized without changing meaning; only bounded literal coefficients evaluated. Raw request length at most 180 codepoints, no inner control characters; total at most 16 terms per equation, 12 numeric digits per coefficient literal, 128-bit reduced rational numerator/denominator and 256-bit unreduced operations, ≤8 KiB UTF-8 answer. Oversized or unsupported math is an explicit local clarification rather than guessed or fallback output. No general all-language/model claim.

## Exact solution and proof

Uses the existing bounded pure [Python Fraction](https://docs.python.org/3/library/fractions.html) helper policy from the verified polynomial parser; separate finite linear term grammar, no `eval`, symbolic raw user-string parsing or dynamic code. Normalize each original equality to `a*x + b*y = c`, checking the original left/right coefficient identity. Use the exact determinant and augmented minors (Cramer's rule and consistency) with bounded Fraction arithmetic.

- Nonzero coefficient determinant: unique exact rational pair. Substitute the computed pair into **both original left and right sides** and normalized equations before returning an answer.
- Zero determinant, inconsistent zero row or nonzero augmented minor: no solution, show the exact contradiction.
- One independent consistent equation: infinitely many real solutions, explicit free parameter t and exact affine expressions for x and y. Verify both the constant and parameter coefficient against **both original equations**.
- Both normalized rows tautological: every real pair (x,y) solves the original system.

The optional installed SymPy 1.14 reference test consumes only generated trusted coefficient matrices and RHS vectors, never user strings, and is not imported at runtime or required by ordinary CI. Full standard-library independent reference row reduction always runs.

## Exact broker and scope

Separate capability `local.linear_system`, fixed `/api/math-system`, durable `system:` receipt namespace, singleton strict JSON typed request (message/threadId/requestId/generation; no duplicate keys/extra fields, strict UTF-8/body limits), previous five capability identifiers and namespaces unchanged. Existing account/session/context/origin/rate ordinary General saved/thread/generation, pending task, source-free, no quote/files, Stop/cancel, replay/cross-kind collision and stale commit fences apply. All seven ordinary receipt aliases (unprefixed provider + six deterministic) are checked before replay and commit. Temporary replies do not become saved history. A direct ordinary provider path must not execute an explicit recognized system request. A missing/noncallable optional calculator allows a narrow explicit known system prefix to show reload clarification rather than read files or delegate to a model. Unrelated ordinary and old exact tools retain previous readiness/consent.

No new capability in Sky Dive preview, local TOD calculator call, planner proposal or delegated-task execution allowlist: preview/TOD stay only existing clock/algebra and the existing task lane remains its bounded previously authorized algebra subset. No account, storage or provider activation. See [registry](TOOL_WORKFLOW_REGISTRY.md).

Verification: `tests/test_linear_system.py` generates 512 trusted exact rational systems across all ranks, independent Fraction row reduction, finite wrapper/refusal/browser parity, real synthetic HTTP strict scope/account/replay/all kind collision and concurrent commit/cancel tests. Run optional `verify_installed_sympy_oracle()` only where exact SymPy 1.14 is already installed (trusted matrices 512, no runtime dependency). `tests/browser_linear_system.py` exercises actual ordinary keyless/ready/retained shared-mode local recipient, EN/Tamil, exact saved transcript/reload/Temporary and no-source/selected-file/Stop/pending/account boundaries, ordinary and unavailable-calculator synthetic fixtures in Chromium/WebKit. Full current CI and review remain mandatory; mobile viewports do not establish physical-device or general model accuracy.
