# Unmodified upstream Playwright seccomp profile

Only for isolated non-root CI runtime validation; not a production Docker setting. The Render image disables hosted browser capability until independently verified.

- Source: https://github.com/microsoft/playwright/blob/3c14ce782706e0a5c474a7034e5eafbd4fe0b7a4/utils/docker/seccomp_profile.json
- Official version tag: v1.66.0; tag resolved to immutable commit 3c14ce782706e0a5c474a7034e5eafbd4fe0b7a4.
- SHA256 independently computed from the immutable raw URL and rechecked on vendored bytes: cc3e61cabda6bbc1e53e54d27ba4d55a9d3be829b6dd1a596f4a7b31b1cc7849
- Default SCMP_ACT_ERRNO; 27 syscall rules, official namespace permission rule allowing clone, setns, unshare.
- Official docs: https://playwright.dev/docs/docker#crawling-and-scraping
- License: accompanying upstream Apache 2.0 license.
- No privileges, unconfined profile, host IPC, added capabilities or no-sandbox flag. No committed secrets.
