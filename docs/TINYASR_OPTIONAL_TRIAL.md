# Optional on-device TinyASR — integration scope

The configured speech engine remains the default. If an operator has staged
and verified the optional public model assets (see [asset setup](tinyasr-browser-assets.md)),
open Settings > Voice, choose TinyASR, select one of the 94 actual language /
script / dialect codes in the pinned catalog, and decide whether to retain
the last downloaded language pack. The publisher describes 75 languages +
variants; 94 UI codes do not mean 94 distinct languages. The model is loaded
only with the relevant user's recording/transcription consent. This trial
does not select or replace chat or speech output engines.

## Voice surface behavior
| Surface | Explicit TinyASR behavior |
|---|---|
| Normal composer, including TOD text composer | Mic → streaming editable text → Stop final draft. The user sends it separately. Cancel/stale context removes temporary ASR text; failure does not use another speech backend. |
| Ordinary Voice / TOD hands-free (non-managed call) | Recognizes speech locally and shows interim caption; after a valid turn and the call's own consent, recognized text enters the configured call's usual reply path. Reply synthesis and model quotas are separate. Explicit background permission for TOD is unchanged; ordinary calls stop when their view is left. With retention off the mic pauses after a spoken turn; unmute to initialize another model. |
| Managed shared Voice/TOD that requires combined WAV + signed receipt | Not supported by TinyASR in this trial. Call startup refuses rather than fabricating a receipt, uploading WAV or switching STT. Deliberately select the configured speech engine if you want that separate service. |
| Sky Dive | Consent, then bounded recording and local full-file decode. Review the recognized editable instruction; it never clicks a control or starts an action by itself. The existing exact-session/explicit action review and compact sign-in/permission gates remain. |
| WAV transcription | In Add tools choose Transcribe audio on device. Only 16-bit PCM WAV (mono or stereo, 8–48 kHz, 0.1–60 s, <=12 MiB) is accepted. Correct the output and explicitly add it to the current draft. No audio uploaded. Existing ordinary file attachment uploads remain exactly separate; no arbitrary compressed-audio file decoding is silently introduced. |
| Canonical before-login guest | Existing sign-in gate stays. Anonymous mic, Voice and account authorization have not been enabled by this change. |

## Offline, privacy and limits
Speech inference itself is local in browser WASM, no speech API. One selected
language pack is active; model + VAD + WASM are roughly 31–41 MiB transfer,
with ~88–96 MiB measured WASM linear memory on the small proof clips before
browser, JavaScript, cache and platform overhead. The server stores 38 packs
(~1.26 GiB) outside Git, but visitors do not download all packs.

If the user opts into retention, a browser supporting secure workers, locks
and CacheStorage may save one verified public pack and the two shared runtime
assets. The existing service worker may retain the **exact SHA-pinned public
worker JavaScript only**, with narrowly scoped worker CSP restored and hash
rechecked on reuse. It never caches auth/workspace documents, session tokens,
PCM, transcripts or chat responses. The worker's online 403/404/429 or digest
failure is respected; cached bootstrap is used only if the worker network
request fails. Disabling retention requests deletion of the selected model +
worker caches (public assets only). Normal HTTP page navigation fallback
remains unchanged.

A previously open accountless local workspace and already-cached assets
can run local recognition even if the original server is disconnected,
as verified in desktop Chromium. This is **not cold offline hosted login**.
The authenticated app still validates the current account before capture /
review / sending; it must reject stale or disconnected hosted authorization.
Chat generation and reply speech depend on separately configured services and
are not made offline by TinyASR. If an isolated local server and its independent
chat/TTS dependencies are running, those services can work without Internet
subject to their own configuration and resource needs.

All supported upstream options are discoverable; accuracy is not guaranteed.
Real selected human Tamil clips were recognizable but imperfect; synthetic
Tanglish was largely wrong and Spanish misheard a number. Hardware limits,
especially older iPhones, native Safari and Android still need physical tests.
Keep this optional; use review for uncertain text. No hidden paid fallback.

## QA
Tests use synthetic/public licensed fixtures with no physical media or
production service. The packaged test fixture provenance and pinned weight
digests are external to the source patch. In a development environment with a
local verified upstream checkout, stage assets as documented, point the tests
at its path and the fixture bundle, and use a Playwright-compatible Chromium.

- tests.test_tinyasr_assets: actual handler/policy/integrity boundaries.
- tests.browser_tinyasr_composer: actual settings, normal mic/default-off and
  selection/consent/cancel/owner/overload; set TINY_COMPOSER_REAL=1 for inference.
- tests.browser_call_tinyasr: normal/TOD call and stale account/capture
  checks with mock chat/speech reply; dedicated real-weight cases.
- tests.browser_sky_tinyasr and tests.browser_sky_tinyasr_real: reviewed action
  draft, cap, owner/logout, configured route and actual weight inference.
- tests.browser_tinyasr_file and tests.browser_tinyasr_offline_local:
  separate WAV review, no upload, accountless real local asset handler,
  retained fresh decoder with actual server stopped and browser offline,
  rejected online disable and corrupt offline bootstrap; cache removal.

This source patch is only an opt-in candidate. An actual hosted build,
physical iOS/Android acceptance, broader multilingual accuracy/latency tests,
independent deployment checks, and the user's release decision are distinct.
