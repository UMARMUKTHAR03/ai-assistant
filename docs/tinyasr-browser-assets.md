# Optional TinyASR browser speech assets

TinyASR is **off by default**. It is not a server speech service, and this app
never fetches upstream weights in response to a visitor or microphone action.
The app checks all model files against its pinned TinyASR revision
`c2e03f26442ab2e4b9e14c3919a85eede2f86d84` before enabling the optional
browser worker. A missing, modified or incomplete model directory disables
the feature without changing existing speech-provider routes. Restart using
a verified directory to re-enable it.

## Staging the immutable assets

Use a dedicated absolute directory outside the project and user data. Allow
roughly 1.3 GiB of disk for the complete compressed language catalog; the app
sends only the selected language pack and shared runtime/VAD. Never commit
these weights to the ChatTPG repository or put application secrets next to them.

Offline from an existing exact TinyASR checkout:

```sh
python scripts/prepare_tinyasr_assets.py --source /absolute/upstream/tinyasr --dest /absolute/tinyasr-assets
```

Alternatively, an operator may explicitly prefetch from the pinned upstream
at image build or installation time:

```sh
python scripts/prepare_tinyasr_assets.py --download --dest /absolute/tinyasr-assets
```

The script refuses an existing destination, verifies length and SHA-256 before
publishing a staged directory, and never downloads audio. To verify an existing
stage without network or writes:

```sh
python scripts/prepare_tinyasr_assets.py --verify-only --dest /absolute/tinyasr-assets
```

Configure `BOT_TINYASR_ASSET_DIR=/absolute/tinyasr-assets` in the app process
environment before startup. Leave it unset to disable. Use the existing local
loopback address or the deployed app's exact configured HTTPS origin: browsers
require a secure context for microphone and cryptographic checks. A public
deployment needs build-time assets or a pre-provisioned read-only directory;
the existing free hosting plan's disk, build time, bandwidth and memory must
be checked before an actual release. Both Dockerfiles accept the default-off build argument
`BOT_TINYASR_PREFETCH=1` for an explicit build-time download to
`/opt/tinyasr-assets`. After such a build, runtime activation still requires
`BOT_TINYASR_ASSET_DIR=/opt/tinyasr-assets`; the vanilla image does not include
weights. No paid storage or provider is required for local validation. No external auth, microphone permission, or billing
configuration is activated by staging the weights.

For the existing loopback-only Docker Compose installation, use these explicit
settings in the local environment or uncommitted `.env` before building:

```dotenv
BOT_TINYASR_PREFETCH=1
BOT_TINYASR_ASSET_DIR=/opt/tinyasr-assets
```

Build once with `docker compose build assistant`, then start your existing
Compose stack as usual. Open only `http://127.0.0.1:3000/`; the loopback HTTP
exception requires this exact configured 127.0.0.1 origin, and does not permit
arbitrary HTTP origins, LAN names or localhost aliases. Subsequent startup
does not download weights. Leave `BOT_TINYASR_PREFETCH=0` and
`BOT_TINYASR_ASSET_DIR=` for the default disabled configuration. This guide
does not enable the feature, rebuild Docker, or activate production.

## Delivery and permissions

Only exact GET/HEAD routes respond under `/tinyasr/`. Missing, unconfigured,
tampered, unknown or query-bearing paths fail closed. There is no CORS,
upload endpoint, server-side audio, redirect, directory listing, range
delivery, or cookie processing. Worker requests can include the browser's
same-origin credentials by default; the endpoint deliberately ignores them,
and the worker's model fetches explicitly omit credentials. Data from
selected language is not transmitted to a speech service.

The worker's response has a separate, restrictive CSP; only that dedicated
worker may compile WASM and fetch the pinned asset path. The app's existing
page CSP, account routes and guest sign-in gate remain unchanged. The two
concurrent asset-delivery slots bound memory and return 429 if busy. Every
body is SHA-256 verified before sending by snapshot; the browser independently
checks digests and decompression limits. Immutable URLs receive a long HTTP
cache lifetime. The browser worker's explicit optional model cache retains
only one pack plus shared assets; no audio/text is cached.

## Attribution

- TinyASR code and models from [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr/tree/c2e03f26442ab2e4b9e14c3919a85eede2f86d84), Apache License 2.0; upstream license served at `/tinyasr/LICENSE.tinyasr` when enabled.
- Silero VAD from [snakers4/silero-vad](https://github.com/snakers4/silero-vad/blob/446da2ad95fc90d67a3b12e12ea3f5410b9b3ec4/LICENSE), MIT; attribution/license served at `/tinyasr/LICENSE.silero` when enabled.
- Upstream TinyASR describes training primarily on [YODAS v3](https://huggingface.co/datasets/espnet/yodas3), CC BY 3.0; see dataset card for per-source attribution. ChatTPG does not bundle or redistribute the training recordings.

The worker is a local wrapper around the pinned upstream WASM, not the original
demo site. The model's language coverage and real-device speech accuracy are
not guaranteed by these integrity checks alone. Initial pack downloads and
browser CPU/RAM usage are substantial on older phones. Physical iOS and live
hosted acceptance require independent testing before selecting TinyASR.
