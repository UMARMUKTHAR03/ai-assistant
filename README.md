# ChatTPG | Independent Multimodal AI Assistant

[![CI | Verify assistant](https://github.com/UMARMUKTHAR03/ai-assistant/actions/workflows/verify.yml/badge.svg)](https://github.com/UMARMUKTHAR03/ai-assistant/actions/workflows/verify.yml)
[![License | MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**[Live web app](https://bot-assistant-umarmukthar03.onrender.com/) · [Run locally](#run-locally) · [Architecture](#architecture) · [Verification](#verification) · [Creator](#creator)**

ChatTPG is an independent, responsive AI workspace for conversational assistance, voice, documents, research, projects and personal task tracking. It combines a bounded hosted demo with optional personal API connections and a local-first runtime. It is **not an OpenAI service** and does not copy or provide a ChatGPT subscription. The former Oxygen name remains in internal paths and configuration identifiers.

## Explore the workspace

- **Chat and projects:** streamed replies, saved conversations, separate project drafts, history, Temporary Chat, Study and text recovery after interrupted sends.
- **Voice and TOD:** editable mic dictation, live draft transcription where supported, conversation history, reminders, and calls with an explicit background-audio choice. TOD can keep the same authorized call active while navigating within the workspace; Mute and End remain accessible.
- **Space:** private documents, uploads, generated files, editing copies and version history, Trash and export.
- **Research and Sky Dive:** source-linked search where configured, reviewed public browser actions, and optional local document assistance. No arbitrary remote computer control.
- **Provider choice:** discover available models using the user's own restricted key; attach compatible speech models where supported. Provider catalog access does not establish inference quality, quota or free entitlement.
- **Responsive web:** desktop and phone-sized interfaces, accessible controls and independent ChatTPG branding.

## Screenshots

The [gallery and capture provenance](docs/screens/README.md) distinguishes actual rendered fixture screens from physical-device or live-provider evidence. Example replies, identities and microphone input are synthetic; no private production account data is included.

| Live hosted: guest home | Live hosted: sign-in chooser |
| --- | --- |
| ![ChatTPG guest home on the hosted service](docs/screens/hosted-guest.jpg) | ![ChatTPG sign-in chooser on the hosted service](docs/screens/hosted-login.jpg) |

The hosted captures show the public interface only. The local gallery below uses the same verified Phase 2 source and synthetic accounts/configuration, not a live signed-in user or live provider.

| Desktop auth fixture | Mobile auth fixture |
| --- | --- |
| ![Desktop sign-in chooser fixture](docs/screens/phase3-guest-desktop-login-chooser.webp) | ![Mobile sign-in chooser fixture](docs/screens/phase3-guest-mobile-login-chooser.webp) |

| Desktop signed-in workspace (fixture) | Mobile signed-in workspace (fixture) |
| --- | --- |
| ![Desktop workspace home](docs/screens/phase3-workspace-home-desktop.png) | ![Mobile workspace home](docs/screens/phase3-workspace-home-mobile.png) |

| Connected-model settings (synthetic catalog) | Shared free demo reply (synthetic response) |
| --- | --- |
| ![Desktop Model and API settings](docs/screens/phase3-workspace-models-api-desktop.png) | ![Mobile shared demo response fixture](docs/screens/phase3-workspace-hosted-demo-chat-mobile.png) |

**More rendered output:** [TOD desktop](docs/screens/tod-desktop-phase3.webp) · [TOD mobile](docs/screens/tod-mobile-phase3.webp) · [Sky Dive action review](docs/screens/sky-dive-review-phase3.webp) · [Sky Dive mobile](docs/screens/sky-dive-mobile-phase3.webp) · [Space](docs/screens/phase3-workspace-space-desktop.png) · [Plugins](docs/screens/phase3-workspace-plugins-mobile.png) · [Local BYOK reply fixture](docs/screens/phase3-workspace-local-byok-chat-desktop.png) · [Local loopback browser interaction](docs/screens/browser-local-loopback-phase3.webp) · [Hosted-mode browser limitation](docs/screens/browser-hosted-unavailable-phase3.webp). The last two are distinct local fixtures, not evidence of live hosted browser control.

## Choose an operating mode

| Mode | Setup | Processing and data |
| --- | --- | --- |
| **Hosted free demo** | Open the hosted link; sign in where required. No personal key. | Reviewed fixed Groq text route and shared quotas, not unlimited access. Current typed text only on the ordinary shared model; separately consented speech, search and other gates vary. |
| **Hosted BYOK** | Verified sign-in → Choose model → Manage Providers. Use your own key, not your account password. | The selected compatible provider receives the disclosed request. Session-scoped keys; provider quotas, terms and charges remain separate. |
| **Local BYOK** | Run ChatTPG on your computer, create a local account, connect your key. | Local storage and a deliberate network connection to your selected provider; not offline. |
| **Local offline** | Prepare Ollama, Whisper and local speech using the launcher, then restart without downloads. | Chat, dictation and supported offline tools run on your machine. No cloud per-message quota; hardware and installed models determine quality and speed. No live Internet search offline. |

The free demo never distributes the operator's credential, promises unlimited calls, or silently falls back to a paid or different provider. A personal API key does not imply a free plan; a consumer ChatGPT subscription is not API access.

### What is supported?

| Area | Supported behavior and important limit |
| --- | --- |
| Chat and voice | Bounded shared text; own-key/local chat; separate dictation and speech paths. Stop produces an editable draft where compatible. Physical mic, network and provider availability affect results. |
| TOD calls | User-approved continuation across workspace views/tab visibility while the original call document stays open; active, muted, paused and unavailable status; completed text stored privately. Shared calls are separately quota-limited (up to 3 minutes/3 final turns, often fewer); ordinary hosted chat calls stop when leaving the foreground. Raw call audio is not retained as a recording. |
| Provider connections | Google Gemini, OpenAI, Groq, Claude, DeepSeek, OpenRouter free-key (subject to eligible metadata) and restricted AgentRouter pilot. Voice, images, search and file context depend on implemented adapter and review gates. No arbitrary endpoint or paid fallback. |
| Files | Hosted durable signed-in uploads: **1 MiB per file**; local signed-in: **25 MiB per file**. Separate guest parser, if enabled: supported text and 2 MiB cap. Hosted PDF extraction and public shared image generation remain disabled in the constrained deployment. Storage and per-feature caps also apply. |
| Browser / Sky Dive | Reviewed public links/search and bounded action previews. Local Chromium reader can work when configured/sandboxed; full embedded browser control is disabled on the hosted deployment. Windows companion is an optional, reviewed Notepad/WordPad pilot, not general OS input or full desktop automation. |
| Authentication | Verified email and configured Google sign-in, with separate phone-to-laptop QR approval when enabled. QR is not SMS login. Apple/SMS options are unavailable in the current deployment. Use official sign-in surfaces; do not enter passwords or keys if a browser shows a safety warning. |
| Coding and scheduled tasks | Local editor, limited Git operations and sandboxed JavaScript worker; hosted AI Coding Ask disabled. Hosted scheduled reminders, bounded private recent TOD excerpts, public source results and monitoring; no silent host-model synthesis. Network schedules repeat no more frequently than every 15 minutes. |

See [runtime limits](docs/KNOWN_LIMITATIONS.md), [provider keys](docs/UNIFIED_PROVIDER_KEYS.md), [shared demo limits](docs/PUBLIC_GROQ_DEMO.md), [TOD calls](docs/SHARED_TOD_CALL_PILOT.md), [connector scope](docs/CONNECTORS.md) and [mobile web](docs/MOBILE_WEB.md). Listings in the connector catalog do not imply installed or authorized services.

## Architecture

```mermaid
flowchart TB
    subgraph H["Hosted · Render HTTPS"]
        U["Browser · guest and private workspace"] --> E["Unified entry · app.py"]
        U --> A["Firebase sign-in"]
        A -->|"Verified identity / session"| E
        E --> G["Bounded guest + shared API"]
        G --> Q["Reviewed Groq text / speech"]
        G --> R["Optional public sources"]
        E --> W["Account workspace"]
        W --> D[("Durable registry + per-owner libSQL")]
        W --> P["Session-scoped provider router"]
        P --> K["Explicit personal provider"]
        W --> L["Local tools / scoped tasks"]
    end
    subgraph N["Local · loopback"]
        B["Browser"] --> S["Python account server"]
        S --> DB[("SQLite + files")]
        S --> O["Ollama + Whisper + local speech"]
        S -->|"Optional BYOK"| K
    end
```

The hosted guest experience, reviewed shared demo and account-specific model routes have separate authorization and quota paths. A local installation requires no Firebase or durable cloud registry. See the [architecture guide](docs/ARCHITECTURE.md) for request flow, data boundaries and module responsibilities.

### Technology stack

| Layer | Technologies |
| --- | --- |
| Web UI | HTML, CSS, JavaScript, AudioWorklet, responsive browser media APIs |
| Backend | Python 3.12 HTTP server, bounded request/media/file processing, streamed responses |
| Identity and storage | Firebase Authentication (hosted), SQLite (local), libSQL/Turso (configured hosted durable mode) |
| Inference and speech | Ollama, llama.cpp embedded profile, whisper.cpp, installed local speech, selected provider adapters incl. Groq |
| Documents and tools | Python document builders, file parsing, source retrieval, private workspace and optional scoped Windows companion |
| Delivery and testing | Docker / Compose, Node 22 guest build, GitHub Actions, Playwright, Render |

## Run locally

No install is required for the hosted app. For a separate self-hosted account, clone the repository:

```sh
git clone --branch main https://github.com/UMARMUKTHAR03/ai-assistant.git ai-assistant
cd ai-assistant
```

The repository is now **ai-assistant** (formerly bot-assistant). Existing clones can keep their current local folder; do not copy or rename local account data to follow the GitHub rename. The [legacy Windows download helper](scripts/windows/Save-Bot-Assistant.cmd) retains its compatibility folder and original repository URL. The public web address is unchanged.

### Native Windows / Linux (recommended)

Install Git, Python 3.12 and [Ollama](https://ollama.com/download) from their official sources. Start from a clean checkout. Linux:

```sh
python scripts/run_local.py --plan
python scripts/run_local.py
```

Windows PowerShell:

```powershell
py -3.12 scripts/run_local.py --plan
py -3.12 scripts/run_local.py
```

The optional plan is read-only. Setup asks before first-time dependency and model downloads, chooses a conservative supported local Qwen3 tag, verifies multilingual Whisper Base, and starts a separate loopback Ollama instance with cloud disabled. Open **http://127.0.0.1:8000/**, create your local account and use Ctrl+C to stop. A prepared installation can start without downloads:

```sh
python scripts/run_local.py --no-downloads
```

On Windows use `py -3.12`. For offline use, disconnect Internet after preparation and keep online research, remote voice and personal keys off. This startup option is not an OS firewall. The launcher detects unavailable local models or voices rather than silently substituting a cloud service.

### Linux with Python

If you prefer individual commands instead of the launcher, follow the [manual Linux setup](docs/LOCAL_RUNTIME.md#manual-linux-installation).

### Docker Compose

Install Docker with the Compose plugin. The basic CPU profile recommends 8 GB RAM or more; allow space for images and models. Windows/macOS/Linux:

```sh
docker compose config -q
docker compose up -d --build
docker compose ps
```

Open **http://127.0.0.1:3000/** after model setup. Register a local account. `docker compose down` stops the services and retains named account/model volumes. Do not use `-v` unless intentionally erasing local data. See the [full local setup and offline readiness guide](docs/LOCAL_RUNTIME.md) for manual Windows/Linux setup and troubleshooting.

## Deploy and configure

The hosted service uses the existing [Render URL](https://bot-assistant-umarmukthar03.onrender.com/) and a separate Docker build, [Dockerfile.render](Dockerfile.render). Health check: `/api/health`. Render Free may sleep; local service files are ephemeral, so durable account data and quota ledgers require reviewed external storage. Hosted embedding, costly image/PDF workloads and paid fallback are not enabled merely by installing the image. Any feature activation or billing change requires separate review.

The [deployment guide](docs/DEPLOYMENT.md) documents environment **names**, deployment, durable storage and backup. Configure secrets privately in the hosting provider, never in Git, chat, screenshots, shell output or a public form. A model API key is not an account password.

## Verification

[Verification report](docs/VERIFICATION.md) · [CI workflow](.github/workflows/verify.yml) · [Security and capability boundaries](docs/KNOWN_LIMITATIONS.md)

The verified Phase 2 release is `f6876dba1ab015875b6b75e8d9498f51f1222e77` (CI 103, **7/7 jobs passed**). CI uses disposable fixture accounts, mocked provider/audio responses and actual browser rendering across responsive viewports. It establishes tested behavior, not physical-device, production-provider quality, public load, unlimited availability or external safety certification.

From an isolated Python 3.12 test environment (install test prerequisites from [CI setup](.github/actions/setup-verification/action.yml)):

```sh
python -m unittest discover -s tests -v
node --test tests/test_email_action_return.mjs tests/test_google_redirect_guard.mjs tests/test_drive_picker.mjs tests/test_skydive_bridge_extension.mjs
docker compose config -q
```

Build current guest assets with `node scripts/build_unified_guest.mjs .` before guest browser tests. The full ordered browser suites are listed in CI. A green test alone does not deploy a release. Never run test fixtures against production accounts or credentials.

## Repository layout

```text
ai-assistant/
├── app.py                      # HTTP server and request routing
├── backend/                    # Identity, storage, models, speech, tasks and files
├── web/                        # Signed-in responsive workspace
├── guest/                      # Public UI/API, provider adapters, Firebase UI
├── desktop/                    # Optional local desktop helper
├── deploy/                     # Render startup
├── scripts/                    # Setup, build and maintenance
├── tests/                      # Unit, browser and security regressions
└── docs/                       # Guides, gallery, verification and archive
```

Generated guest assets in `public-preview-dist/` are build output, not tracked application source.

## Creator

**Umar Mukthar** · AI/ML and software developer building practical multimodal assistants and full-stack applications.

[GitHub](https://github.com/UMARMUKTHAR03) · [Portfolio](https://umar-mukthar.is-a.dev/)

ChatTPG is an independent project, not affiliated with OpenAI or the listed providers. Application code: [MIT License](LICENSE). Models, third-party artwork and external services have their own terms and licenses.
