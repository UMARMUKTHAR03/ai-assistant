# Deployment and rollback

The same hosted origin now uses the canonical public guest path `/chattpg/`. Earlier `/oxygen-app/` document links redirect on that origin; legacy versioned static asset paths still work. The existing auth and provider callback paths, cookie scope, Firebase project, durable databases, storage markers, and reviewed operator environment variable names remain unchanged compatibility contracts. No account, key, data or provider configuration migration is required.

The canonical source repository is now [UMARMUKTHAR03/ai-assistant](https://github.com/UMARMUKTHAR03/ai-assistant). The existing [hosted web app](https://bot-assistant-umarmukthar03.onrender.com/) retains its original public URL. Existing local clones and data directories do not need to be renamed.

## Single persistent Linux server

Use a server with enough disk for the image, model downloads, uploaded files and backups. Use at least 8 GB RAM for the recommended CPU configuration. Install Docker Engine with the Compose plugin. Copy .env.example to .env and set BOT_ORIGIN to the exact HTTPS origin, without a trailing slash. Keep this file outside Git.

```sh
docker compose config -q
docker compose up -d --build
docker compose ps
curl -fsS http://127.0.0.1:3000/api/health
```

Compose starts Ollama on an internal network, pulls the two text models and starts the assistant. The assistant and models use separate named volumes. Only port 3000 on loopback is published. For direct local use, leave BOT_ORIGIN at its default. The health route checks HTTP liveness. Confirm the selected model with a real chat after registration.

For public access, point your DNS record to the server and allow ports 80 and 443. A Caddy configuration with automatic HTTPS can use this shape after replacing the hostname.

```
assistant.example.org {
    request_body {
        max_size 38MB
    }
    reverse_proxy 127.0.0.1:3000 {
        flush_interval -1
    }
}
```

Preserve Host and Origin. Do not expose Ollama, the Docker socket or database files. Apply edge rate limits and storage monitoring. Set BOT_ACCOUNT_LIMIT before opening registration. Do not disable the Chromium sandbox to work around unsupported container hosts. Use a sandbox-capable host with appropriate namespace support.

## Provider hosting

Run your own independent ChatTPG deployment with your own model credentials. Operator credentials belong in the private server environment; visitors never enter an operator credential. Supported hosted account providers are Ollama, OpenAI-compatible and Gemini. The unified shared guest endpoints have their own separate provider configuration.

For your own Compose deployment, copy `.env.example` to a private `.env` and choose **one** provider:

| Provider | Private environment variables |
| --- | --- |
| Local Ollama | `BOT_PROVIDER=ollama` (default; no API key) |
| OpenAI-compatible | `BOT_PROVIDER=openai`, `BOT_OPENAI_API_KEY`, `BOT_OPENAI_MODEL`; optional trusted `BOT_OPENAI_BASE_URL` (default official OpenAI) |
| Gemini | `BOT_PROVIDER=gemini`, `BOT_GEMINI_API_KEY`, `BOT_GEMINI_MODEL` |

Never paste real values into chat, examples, command history or Git. Run `docker compose config -q` (not the expanded-config command that prints values), then `docker compose up -d --build`. This default Compose stack still includes local Ollama downloads even when you select a cloud model. The selected cloud credential is operator-only and the provider's limits, charges and data terms apply. Public deployment requires its own trusted HTTPS origin, persistent isolated data storage, rate limits and security review. The separate reviewed hosted BYOK path is not implied by these operator variables; keep it gated unless independently authorized and eligible. See [local session-scoped personal keys](LOCAL_RUNTIME.md).

A platform needs a persistent volume at /data and a private inference service or explicitly configured cloud provider. Render free web services have ephemeral local filesystems. Do not put enduring user accounts on an ephemeral volume. Set BOT_ORIGIN to the externally assigned HTTPS origin. Configure model variables from INFERENCE.md in the host secret manager. A paid plan or external model subscription needs the operator's approval.

## Backup

Stop writes before copying the registry, workspaces and project repositories as one set. On a direct installation run `python scripts/backup.py data backups` and save any .key files separately and securely. Use the project root as source for legacy databases. The backup utility uses the SQLite backup API and integrity checks. For Compose run the following from the project folder.

```sh
mkdir -p backups
docker compose stop assistant
docker compose run --rm --no-deps -u 0 -v "$PWD/backups:/backups" assistant python scripts/backup.py /data /backups
docker compose start assistant
```

Keep backups encrypted and off-host. For rollback stop the server, preserve the current data separately, restore the complete timestamped snapshot with its matching key material into an empty data directory and restore ownership to the service user (UID 10001 in the image). Start the matching code revision. Verify integrity, sign-in, history, files, tasks and model availability. Never replace a user's original database with test data.

## Render free: embedded workspace and unified guest entry

The unified hosted build adds a separate guest UI/API and Firebase handoff. It can be configured for durable Turso/libSQL storage; its guest Groq, Tavily or Cloudflare paths are not served by the embedded workspace model. See the [two runtime paths](../README.md#architecture) before selecting a deployment profile.

Use `Dockerfile.render` with the free plan, auto-deploy disabled and /api/health as the health check. The image downloads a SHA-256 checked llama.cpp CPU server and a quantized SmolLM2-135M-Instruct model. Both run on the same machine with inference restricted to loopback. This option needs no external AI billing key. It has a 2,048-token context and reply limits of 180, 320 or 512 tokens depending on effort. Voice replies use up to 96 tokens. It is less capable than the local Qwen build. The image includes multilingual Whisper Tiny Q5_1 and eSpeak NG for voice. Full hosted embedded browser control, hosted PDF extraction and public shared image generation are disabled in the current constrained deployment. Optional provider routes have separate review and entitlement gates; no paid fallback. Use the local setup for those features.

The service URL survives idle periods, but the free instance can sleep. Without verified external storage, SQLite files, accounts, reminders, and workspaces on the ephemeral service disk can be lost. Export anything important before leaving. Do not use real sensitive data. Use a local installation or a persistent volume with backups for durable storage.


## Unified Render configuration

Use the existing approved free service, not a new paid resource. Deploy the exact CI-green revision manually with auto-deploy off; the service must build `Dockerfile.render`, use the existing external HTTPS origin, and check `/api/health`. Configure reviewed external durable storage before opening verified enrollment. Do not rely on an ephemeral disk for accounts, files or quotas.

The following are **configuration names**, not credential values or a copy-paste activation recipe. Existing operator review and provider permission are prerequisites. Read [unified runtime](../backend/unified_runtime.py), [durable storage](../backend/storage.py), [shared text/speech](PUBLIC_GROQ_DEMO.md) and [hosted personal providers](PUBLIC_PERSONAL_BYOK.md) for exact conditional requirements.

| Purpose | Configuration names |
| --- | --- |
| Host/profile | `BOT_ORIGIN`, `BOT_PROVIDER`, `BOT_HOSTED_BROWSER_ENABLED`, `BOT_ACCOUNT_LIMIT` |
| Durable storage | `BOT_STORAGE_MODE`, `BOT_CONFIG_KEY`, `OXYGEN_DURABLE_DRIVER` (build arg), `OXYGEN_DURABLE_STORAGE_APPROVED`, `OXYGEN_LIBSQL_CONFIG_FILE` |
| Unified identity | `OXYGEN_UNIFIED_ENTRY`, `OXYGEN_UNIFIED_IDENTITY_MODE`, `OXYGEN_FIREBASE_PROJECT_ID`, `OXYGEN_FIREBASE_WEB_API_KEY`, `OXYGEN_FIREBASE_WEB_APP_ID`, `OXYGEN_FIREBASE_CREDENTIAL_FILE`, `OXYGEN_UNIFIED_SIGNUP`, `OXYGEN_SIGNUP_DURABLE_STORAGE_REVIEWED` |
| Sign-in options | `OXYGEN_UNIFIED_GOOGLE`, `OXYGEN_GOOGLE_SIGNIN_MODE`, `OXYGEN_GOOGLE_REDIRECT_REVIEWED_ORIGIN`, `OXYGEN_UNIFIED_QR` |
| Reviewed shared demo | `OXYGEN_PUBLIC_GROQ_KEY`, `OXYGEN_GROQ_FREE_PLAN_REVIEWED`, `OXYGEN_GROQ_NO_SPEND_CONFIRMED`, `OXYGEN_HOSTED_SHARED_DEMO`, `OXYGEN_HOSTED_SHARED_DEMO_REVIEWED`, `OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED` |
| Hosted BYOK | `OXYGEN_HOSTED_VERIFIED_TEXT_BYOK`, `OXYGEN_HOSTED_VERIFIED_TEXT_BYOK_REVIEWED`, `OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK`, `OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK_REVIEWED`, `OXYGEN_HOSTED_AUDIO_BYOK`, `OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED` |
| Separately gated guest build/runtime | `OXYGEN_PUBLIC_GUEST_FILES`, `OXYGEN_GUEST_SEARCH`, `OXYGEN_GUEST_RESEARCH`, `OXYGEN_GUEST_RESEARCH_SYNTHESIS`, `OXYGEN_GUEST_IMAGES` |

Set confidential values in the hosting secret manager or approved secret files only. Firebase's web client configuration is distinct from its server-side credential file. Feature-gate names are not evidence of enablement, and no example here requests a new credential or billable service. Keep matching guest build/runtime options and do not disable browser sandboxing, provider safety or auth checks. Follow the [verification workflow](VERIFICATION.md) and check exact deployed commit/health after release. Independently verify account durability and backups without reading private user data. Google Safe Browsing clearance requires official review; a healthy deployment or new repo name does not clear a warning.
