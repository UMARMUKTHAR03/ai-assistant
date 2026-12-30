# ChatTPG screenshot gallery

Exactly 14 actual rendered ChatTPG screenshots: seven application surfaces, each shown mobile web first (390×844) and desktop web second (1363×936). The [capture manifest](manifest.json) records exact source tree, dimensions, bytes and SHA-256, with fixture and evidence details. All protected state and model/media inputs are synthetic or local fixtures, never a private production account, real provider key or physical-device recording. These are responsive web captures, not native applications.

| Mobile web · 390×844 | Desktop web · 1363×936 |
| --- | --- |
| **Before-login homepage** | **Before-login homepage** |
| ![Before-login homepage mobile web](new16-01-before-login-mobile.webp) | ![Before-login homepage desktop web](new16-01-before-login-desktop.webp) |
| **Intermediate authentication** | **Intermediate authentication** |
| ![Intermediate authentication mobile web](new16-02-authentication-mobile.webp) | ![Intermediate authentication desktop web](new16-02-authentication-desktop.webp) |
| **Workspace** | **Workspace** |
| ![Workspace mobile web](new16-03-workspace-mobile.webp) | ![Workspace desktop web](new16-03-workspace-desktop.webp) |
| **Models & API** | **Models & API** |
| ![Models & API mobile web](new16-04-models-api-mobile.webp) | ![Models & API desktop web](new16-04-models-api-desktop.webp) |
| **TOD home** | **TOD home** |
| ![TOD home mobile web](new16-05-tod-home-mobile.webp) | ![TOD home desktop web](new16-05-tod-home-desktop.webp) |
| **Ongoing TOD call** | **Ongoing TOD call** |
| ![Ongoing TOD call mobile web](new16-06-tod-call-mobile.webp) | ![Ongoing TOD call desktop web](new16-06-tod-call-desktop.webp) |
| **Sky Dive** | **Sky Dive** |
| ![Sky Dive mobile web](new16-07-sky-dive-mobile.webp) | ![Sky Dive desktop web](new16-07-sky-dive-desktop.webp) |

The current captures show the implemented interface and configured capabilities in controlled test fixtures; they do not imply live API inference, unlimited shared access, actual device microphone quality, or unrestricted computer control. Hosted interactive browser and provider capabilities remain subject to the reviewed gates.

- [Verification guide](../VERIFICATION.md) and [CI browser workflow](../../.github/workflows/verify.yml).
- [Historical Phase 3 gallery](../archive/screens/phase3/README.md) retains the previous 24 screenshots and their original capture manifest without altering image bytes.
- [Earlier historical gallery](../archive/screens/README.md) retains the original seven fixture screenshots.

Rebuild guest assets in a clean checkout with `node scripts/build_unified_guest.mjs .`. Use a separate output directory for any new local captures; never overwrite a previous manifest or mix source provenance.
