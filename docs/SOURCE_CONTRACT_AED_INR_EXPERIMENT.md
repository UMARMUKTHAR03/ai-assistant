# One-time public-source integration contract (experiment branch only)

This isolated `source-contract-aed-inr` branch verifies whether the software can
read a real Frankfurter blended AED/INR **daily reference rate** from an ordinary
standard GitHub-hosted CI test runner. It is not a user-facing feature, a proxy,
a data source for user answers, a scheduled service, or proof of Render/local
device reachability. It must not be merged into main or deployed.

- Official [Frankfurter v2 documentation and FAQ](https://frankfurter.dev/)
  describes the free keyless blended reference-rate API, commercial use of
  calculated blended rates, rate limits, caching, and no public SLA.
  [Methodology](https://frankfurter.dev/methodology/) and
  [License and terms](https://frankfurter.dev/license/) distinguish blended
  calculations and individual provider data. No provider filter, provider
  attribution expansion, bank-specific or CBUAE-only rate is requested.
  [CBUAE exchange rates](https://centralbank.ae/en/forex-eibor/exchange-rates/)
  are explicitly published for VAT obligations and are not this experiment's
  source. Daily reference dates may precede today's date because of holidays,
  not live market quotes or executable remittance prices.
- Standard [GitHub Actions terms](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features)
  permit software project integration testing on associated standard runners.
  Standard runner compute in a public repository is free under the
  [billing documentation](https://docs.github.com/en/actions/concepts/billing-and-usage).
  This test uses no paid runner, secrets, provider credentials, private user
  information, user prompts, locations, amounts, account data or application
  login. No automatic deploy. CI emits only validated public contract fields
  or a bounded failure enum plus exact commit; the remote runtime is not tested.
- The one fixed direct HTTPS GET is
  `https://api.frankfurter.dev/v2/rate/AED/INR`. No query parameters, redirect,
  proxy, authentication, cookies, retry, fallback, arbitrary URL or source
  links followed. HTTPS default CA validation and hostname verification,
  per-socket timeout four seconds plus Linux main hard deadline ten seconds,
  uncompressed JSON body cap 16 KiB, requires HTTP200 and strict unique
  schema/date/base/quote/Decimal positive finite rate. UTC as-of age 0–5 days,
  original retrieval UTC timestamp, strict rejection for malformed, future,
  stale, nonfinite, oversize, wrong pair, framing or connection failures.
  Fixed synthetic arithmetic (100) occurs inside the test process and never
  forms part of the request. No rate is asserted until actual source response.
- First branch-creation push only; script independently refuses reruns and
  other repo/branch/event contexts. Do not create the base ref and then push
  new commits: publish the independently reviewed exact proposed commit as
  the new branch ref in one operation. No manual rerun, scheduling, retries,
  copied/stale rate fallback or alternative route if source contract fails.
  The branch's ordinary `verify.yml` excludes only this experiment's push;
  normal main/other branch/PR verification remains in its original form on
  production and this branch must never be merged. Enabled speech workflow
  is not changed. No branch protection/required check setting modified.
- Local offline testing: `python -m unittest -v tests.test_currency_source_contract`.
  Script import and fixtures make no public requests. Do not run the live
  probe locally; it is authorized solely in the one reviewed new branch CI
  context. Ordinary app runtime remains exactly the current release.

If the actual contract check fails, report its failure and stop; do not use
CI to proxy or retrieve a user answer. If it passes, a separate reviewed
application feature and explicit source-only user consent, rate limiting,
cache/retrieval date, no model fallback, owner/thread boundaries and actual
authorized host smoke are still required. The check by itself adds no source
connection to ChatTPG, does not enable global Online research/schedules or
BYOK, does not establish Render connectivity, and cannot justify an
unverified public availability claim.
