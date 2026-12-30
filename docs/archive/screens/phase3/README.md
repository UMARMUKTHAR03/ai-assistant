# Historical Phase 3 ChatTPG screenshot gallery

These **24 historical rendered ChatTPG screenshots** show the verified Phase 2 source used for Phase 3 presentation. Two are real public hosted screens. All other screens use Chromium at desktop or mobile-web viewports with isolated synthetic accounts, provider/configuration responses and media where applicable. They do not prove a physical phone, live protected hosted account, real API quota or unlimited provider access. The [capture manifest](manifest.json) records source, viewport, mode, evidence, SHA-256 and exact byte size for each asset.

## Public hosted interface (actual deployment)

[Open the hosted app](https://bot-assistant-umarmukthar03.onrender.com/). See the [current gallery](../../../screens/README.md) for the newer release. These captures show the signed-out public interface and empty login chooser, not a signed-in production user.

| Guest home | Sign-in chooser |
| --- | --- |
| ![Actual hosted signed-out home](hosted-guest.jpg) | ![Actual hosted empty login chooser](hosted-login.jpg) |

## Before login and authentication (local exact-source fixture)

| Desktop, 1363×936 | Mobile web, 390×844 |
| --- | --- |
| [Guest home with sidebar](phase3-guest-desktop-home.webp) | [Guest home](phase3-guest-mobile-home.webp) |
| [Login chooser](phase3-guest-desktop-login-chooser.webp) | [Login chooser](phase3-guest-mobile-login-chooser.webp) |
| [Signup chooser](phase3-guest-desktop-signup-chooser.webp) | [Password step, empty password](phase3-guest-mobile-password.webp) |
| [Full-page email entry](phase3-guest-desktop-email-entry.webp) | [Neutral authentication processing UI](phase3-guest-mobile-auth-processing.webp) |

The method choices are driven by synthetic capability configuration; no OAuth or real identity/session exchange was performed.

## Signed-in workspace (local exact-source fixtures)

| Desktop home | Mobile home |
| --- | --- |
| ![Desktop signed-in fixture workspace](phase3-workspace-home-desktop.png) | ![Mobile signed-in fixture workspace](phase3-workspace-home-mobile.png) |

| Surface | Desktop | Mobile web |
| --- | --- | --- |
| Model & API settings | [Masked synthetic local key and catalog](phase3-workspace-models-api-desktop.png) | [Touch layout, synthetic connected state](phase3-workspace-models-api-mobile.png) |
| Chat response | [Local BYOK synthetic reply](phase3-workspace-local-byok-chat-desktop.png) | [Hosted free-demo path reproduced locally; synthetic reply](phase3-workspace-hosted-demo-chat-mobile.png) |
| Projects and tools | [Space fixture](phase3-workspace-space-desktop.png) | [Plugins fixture](phase3-workspace-plugins-mobile.png) |

The response and connection screenshots exercise application paths with explicitly synthetic data. They are not actual Gemini/Groq responses or proof of live provider access.

## TOD, Sky Dive and browser (local exact-source fixtures)

| Surface | Evidence |
| --- | --- |
| TOD | [Desktop](tod-desktop-phase3.webp) · [Mobile web](tod-mobile-phase3.webp) |
| Sky Dive | [Compact mobile controls](sky-dive-mobile-phase3.webp) · [Desktop reviewed search action](sky-dive-review-phase3.webp) |
| Browser | [Actual local Chromium loopback page and reviewed interaction](browser-local-loopback-phase3.webp) · [Hosted-disabled configuration reproduced locally](browser-hosted-unavailable-phase3.webp) |

The local Browser fixture used a self-contained loopback page and verified an actual click and readback. The reviewed Sky Dive external-tab target was intercepted by the fixture, not fetched live. Full hosted interactive browser control is not available on the current Free deployment.

## Source and reproduction

- Application source commit: `f6876dba1ab015875b6b75e8d9498f51f1222e77`; source tree: `b07c2cc6e88c2b60f3838b083cf6ec65ec4b2b9c`.
- Actual hosted public captures: verified cache-cleared Render deployment `dep-dcq43rou01pc73d75h9g`, no credentials supplied.
- Rebuild exact guest assets with `node scripts/build_unified_guest.mjs .` in a clean checkout. The [verification guide](../../../VERIFICATION.md) and [CI browser workflow](../../../../.github/workflows/verify.yml) identify reproducible disposable fixtures. Use a separate screenshot output directory when running the legacy screenshot helper; do not overwrite or mix provenance.
- [Earlier screenshot gallery](../README.md) preserves the original seven fixture images from a historical version. No original ChatGPT reference assets or real private user content are included.
