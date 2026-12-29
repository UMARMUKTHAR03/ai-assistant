# Verification and release evidence

The current verified application baseline is Phase 2, main commit [f6876dba](https://github.com/UMARMUKTHAR03/bot-assistant/commit/f6876dba1ab015875b6b75e8d9498f51f1222e77), exact source tree `b07c2cc6e88c2b60f3838b083cf6ec65ec4b2b9c`. Phase 3 organizes and documents this application; it does not introduce a different inference provider or imply new supported functionality.

| Verification gate | Result for Phase 2 |
| --- | --- |
| Backend Python | 660/660 tests |
| JavaScript / Node | 26/26 tests; source syntax and static guest build verified |
| Browser workspace | 41/41 modules |
| Browser authentication | 23/23 modules |
| Browser guest/provider/catalog | 26/26 modules |
| Browser voice/TOD/Sky Dive | 30/30 modules |
| Combined browser verification | 120/120 modules; complete CI suite, not a count of individual assertions |
| Focused visual acceptance | 18/18 desktop/mobile viewport, theme and layout states |
| GitHub Actions | CI 103: 7/7 checks, including production Render image job |
| Hosted public release | Cache-cleared deployment `dep-dcq43rou01pc73d75h9g`; 11/11 independent public smoke checks |

Full local verification used disposable account data, controlled provider/media fixtures and real Chromium responsive viewports. Three fixture-only corrections made ordering and visual assertions match observed behavior without changing runtime, quota, cancellation or security controls. The deployment initially returned stale public route behavior despite CI success; a same-commit cache-cleared redeploy was independently verified. Public checks covered health, guest entry, canonical and sitemap, immutable hash-versioned static assets, stale/bare cache boundaries, and private endpoint protection. These results do not claim live personal provider calls, unrestricted hosted browser access, physical microphone/camera or actual Windows actions.

## Run the checks

From the repository root, install the Python requirements, Node.js and Playwright Chromium (see the [local setup](LOCAL_RUNTIME.md)):

```sh
python -m unittest discover -s tests -v
node --test tests/test_email_action_return.mjs tests/test_google_redirect_guard.mjs tests/test_drive_picker.mjs tests/test_skydive_bridge_extension.mjs
for script in web/js/*.js; do node --check "$script" || exit 1; done
docker compose config -q
```

[CI workflow](../.github/workflows/verify.yml) runs all required browser modules and the production-image checks independently. Use a new generated guest build (the builder deliberately rejects an existing manifest) and disposable stores; never test with real credentials or private production data.

## Boundaries and historical evidence

Actual Google Search Console reports on 29 December 2026 indicated **No issues detected** for security issues and manual actions. The page-indexing report showed historical robots validation started; it did not establish future indexing or universal browser reputation. Do not enter credentials if a browser displays a safety warning.

The [current gallery](screens/README.md) identifies rendered screenshots and their provenance. [Known limitations](KNOWN_LIMITATIONS.md) distinguish supported paths, optional configurations and outstanding live-device/provider acceptance. Earlier checkpoints, release QA and screenshots remain in [the historical archive](archive/README.md).
