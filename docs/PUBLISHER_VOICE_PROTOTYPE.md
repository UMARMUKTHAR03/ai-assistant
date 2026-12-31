# Browser publisher model installer (local proof; not a production release)
This separate prototype does not modify existing login, service/provider options,
or the default deployed model pack flags. Explicit operator
`BOT_BROWSER_VOICE_INSTALLER=1` selects this mode only when the existing staged
server packs are disabled. Enable only on reviewed local fixtures/pilot.
Render still serves the existing app and small pinned public bootstrap; it does
not relay/download the large model assets for a visitor.

In a signed-in Voice settings dialog, select a TinyASR catalog language or
install the Mithi Tiny pack. Confirm and choose Download & install. One selected
ASR pack (about 31–41 MB) and one Mithi runtime pack (~43 MB; two voices, 11 languages)
are retained; remove public assets with the explicit controls. See original
README for exact speech workflow/limits. Account and workspace verification,
mic and call consent, review-before-send, managed call restrictions, and no
hidden provider fallback stay unchanged. Offline speech in an existing local
page is distinct from offline hosted login or AI reply generation.

**Privacy:** a dedicated installer receives only public model selection/optional
file, no voice input, answer, session cookie or API key. It uses pinned publisher
URLs, no request credentials/referrer, streaming exact size and SHA-256 checks,
fresh exact-account permission before each download and before committing the install marker; cancellable from the moment the explicit dialog starts; one sequential install per browser lock; a new per-attempt staging cache leaves prior verified pack available until the atomic active pointer commit, while failed or cancelled attempts cannot erase another tab’s active pack; reuse already-verified saved packs and limit direct publisher attempts to three per browser per 15 minutes (non-sensitive local timestamps; manual file import unaffected). No automatic retry or cross-provider
fallback. HF redirects are constrained by CSP to the specifically verified
`us.aws.cdn.hf.co` host or the publisher's exact repo/revision/file same-origin resolve-cache path; any other destination fails closed. Native executable
modules are never imported from external origins: only exact verified public
bytes go into the model cache; the same-origin service worker verifies every
asset before serving it to compute workers with their existing restrictive CSP.
No audio, text, authentication/workspace documents are cached by this path. The service worker checks a small same-origin status/version endpoint while online before serving retained bytes or reporting a warmed pack available; an explicit operator denial fails closed even from a stale page. Only a browser that reports itself offline can keep the existing accountless local page using retained assets. No online disable is silently bypassed.
Do not treat publisher/CDN terms as a bulk distribution entitlement; deployment
requires a separately reviewed bounded pilot and source availability. A physical
mobile browser, regional CDN and sustained provider traffic are unverified.

Manual import fallback (no publisher mode network at installation): use the
version-locked `scripts/pack_publisher_voice.py` with already verified assets
as described in the original speech guides. It emits a concatenation in exact
manifest order (not executable or arbitrary ZIP extraction). Every member
is verified by browser before use. Publish only as actual versioned software
packs, with source and notices; no package is published by this proof:
`python scripts/pack_publisher_voice.py --group asr --language ta --assets /absolute/tinyasr-assets --output ta.chattpg-voicepack`
or `--group mithi --assets /project/web/mithi --output mithi.chattpg-voicepack`.

Sources: [TinyASR upstream Apache-2.0](https://github.com/dkaraush/tinyasr/tree/c2e03f26442ab2e4b9e14c3919a85eede2f86d84),
[publisher individual model downloads](https://huggingface.co/TelegramMessenger/TinyASR), its Silero VAD license.
[Mithi model](https://huggingface.co/Oomni/mithi-tiny/tree/b56ed156bbcbd059bc70985542c01c16ed1d06ef) and [publisher browser demo](https://huggingface.co/spaces/Oomni/mithi-tiny-demo/tree/3638bcfb4a32ba0c0953e0fae7bfbfcb48b8c587);
exact source/licenses/reconstruction scripts linked at /mithi/licenses/ in enabled mode.
Optional downloads use [jsDelivr](https://www.jsdelivr.com/) public open-source runtime versions;
[GitHub acceptable use](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies), [HF Hub rate/egress limits](https://huggingface.co/docs/hub/rate-limits), [GitHub software release docs](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases).
No account/API/paid service is necessary to fetch these public files, but publishers
can change service limits or block requests. Existing host egress/charges are not
eliminated by this feature. Default-off remains until verified separately.

### Guarded automatic language detection (composer pilot)

The normal-chat and TOD **dictation composers** can opt into automatic
on-device speech from the first microphone prompt or the shared-speech quota
notice. The explicit initial ~6.7 MB TinyLID+WASM+Silero download contains
public model assets only; no microphone is opened during setup. A later
microphone tap captures bounded PCM locally. Confidence must be sufficiently high and stable across different voiced observations before the decoder receives audio. A first strong candidate can prewarm its already installed verified model in parallel, without sending PCM or downloading another pack; disagreement cancels it. After an explicit detected-language pack install, only that selected language code is remembered in account-scoped tab storage as a startup hint, allowing the next mic tap to prepare the retained decoder before opening the microphone. The detector still independently confirms actual spoken language; the hint is never sent to a provider or saved on the server. Slow devices may pause at a bounded local buffer limit and show a locally processed partial with the microphone off; choose Stop or Cancel. This is distinct from live text during speech; unclear or unsupported speech is not sent to a different provider.
At Stop a strong final classification can select the decoder, or the user
can retry or pick a language for that recording only. No automatic translated
text, message send, paid fallback or provider retry.

TinyLID has 78 spoken-language classes plus an 'other' class. The frozen
TinyASR catalog's 94 language/script/dialect codes map 74 identifiable
classes with explicit aliases. The four unmatched languages and 'other'
are not silently mapped. The ASR models are separate; a detected language
family not already installed requires explicit 31–41 MB download confirmation.
The first sample is discarded, and the user speaks again after installation.
Only one ASR pack is retained; switching language family replaces it, so
frequent cross-family switching may require another explicit download within
publisher limits. More storage/repeated downloads are not implicit. The public-cache namespace is stable per exact asset group. The previous installed TinyASR and Mithi groups retain their exact verified cache namespace when unchanged, avoiding another download after a detector/software update. Each served asset remains length- and SHA-256-checked; mismatched or corrupted bytes fail closed. A changed asset group can require one explicit reinstall; no automatic download. Dominant
language recognition does not guarantee natural code-switch/Tanglish or
instant live text for a short or unclear phrase. Known local-only offline
usage still depends on retained assets and browser capability; hosted sessions
remain subject to authenticated boundaries.

Switching the saved engine to automatic mode cancels any current configured call, voice recording, or pending voice-derived Sky Dive action without sending more speech. The editable draft and separately reviewed typed or visual actions are not converted into speech or executed. Automatic mode does not control a managed hosted voice call, which requires
its authorized WAV receipt. An ordinary local loopback or already eligible explicit own-key call can opt into foreground automatic language detection with local PCM, no publisher downloads during capture, no background or automatic re-opening on view return, stable/final language decision and exact session checks before final text goes to the existing selected chat. An unavailable/unclear language or bounded buffer stops the current call, with explicit re-start after any model install. This is not an unattended hosted shared free-call path. A short utterance may first be decoded at its pause and produce final text rather than a visible live caption; no universal real-time latency is claimed. Sky Dive automatic integration remains separate work. The same prior configured/manual selected-language modes
remain available through explicit settings. No silently selected service.
The local test used six real CC BY 4.0 FLEURS-derived evaluation clips for
language ID and two reproducible licensed Tamil/English clips for actual
automatic composer inference (see tests/fixtures/speech/auto-lid-manifest.json
for attribution and hashes); these limited samples are not a population
accuracy benchmark or a physical iPhone test.

The TinyLID binary and WASM are from the exact upstream TinyASR revision
linked above (Apache-2.0; reused Silero VAD retains MIT). For offline manual
import, use the pack_publisher_voice.py helper with --group lid, --assets
pointing to verified public models, and --output language.chattpg-voicepack.
Publish only as separately authorized, versioned software artifacts with notices.

Ordinary-call synthetic test uses the same two licensed FLEURS clips with a documented English-only non-clipping gain of 64 (original RMS 0.00088, peak 0.0063; runtime onset threshold unchanged), true 16 kHz sample cadence, local MockAdapter chat and mocked playback. Desktop and 390-width actual ASR final turns do not attest physical-device audio, active live captions on short phrases, or hosted managed calling.
