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
