# ChatTPG | Independent Multimodal AI Assistant

[![CI | Verify assistant](https://github.com/UMARMUKTHAR03/ai-assistant/actions/workflows/verify.yml/badge.svg)](https://github.com/UMARMUKTHAR03/ai-assistant/actions/workflows/verify.yml)
[![License | MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**[Live web app](https://bot-assistant-umarmukthar03.onrender.com/) · [Run locally](#run-locally) · [Architecture](#architecture) · [Verification](#verification) · [Creator](#creator)**

ChatTPG is an independent, responsive AI workspace for conversational assistance, voice, documents, research, projects and personal task tracking. It combines a bounded hosted demo with optional personal API connections and a local-first runtime. It is **not an OpenAI service** and does not copy or provide a ChatGPT subscription. The public guest page uses the ChatTPG route. Earlier guest links and versioned assets remain compatible; existing internal configuration, database, session headers and callback identifiers are preserved to protect saved data and integrations.

## Explore the workspace

- **Chat and projects:** streamed replies, saved conversations, separate project drafts, history, Temporary Chat, Study and text recovery after interrupted sends.
- **Voice and TOD:** editable mic dictation, live draft transcription where supported, optional [on-device speech engines](#optional-on-device-speech), conversation history, reminders, and calls with an explicit background-audio choice. TOD can keep the same authorized call active while navigating within the workspace; Mute and End remain accessible.
- **Space:** private documents, uploads, generated files, editing copies and version history, Trash and export.
- **Research and Sky Dive:** source-linked search where configured, reviewed public browser actions, and optional local document assistance. No arbitrary remote computer control.
- **Current time and date:** ask a supported named-city question directly in normal chat, such as “Time in Abu Dhabi” or “சென்னையில் இப்போ என்ன நேரம்?”. The independent local clock uses pinned IANA 2026f time-zone rules; no model, API key, Internet lookup, location inference or paid fallback. Local app works offline; hosted app needs connection to the app. [Supported cities, source and limits](docs/CURRENT_CLOCK.md).
- **Exact algebra:** solve supported typed one-variable linear/quadratic equations in ordinary chat, such as `Solve 2x+5=13` or `தீர்க்கவும்: x²−5x+6=0`. Exact fractions, worked steps and checked real-number roots; no model, API key or external lookup. [Scope and verification](docs/EXACT_ALGEBRA.md).
- **Exact polynomial differentiation:** ask `Differentiate 3x^4 - 2x^2 + 5x - 7` or `வகையிடு: (1/2)x^8 - x/2` in ordinary chat. Bounded first derivative in lowercase x, rational coefficients and integer powers 0–8, each power-rule step and exact coefficient identity checked. No API key, model, external lookup or general symbolic evaluator. [Scope, formulas and verification](docs/POLYNOMIAL_DERIVATIVE.md).
- **Exact indefinite polynomial integration:** ask `Integrate 3x^2 - 4x + 5` or `தொகையிடு: (1/2)x^8 - x/2` in ordinary chat. Bounded rational polynomial in lowercase x, degrees 0–8, exact power-rule terms, degree 9 antiderivative where applicable, one arbitrary +C, checked by differentiating every exact coefficient. No definite bounds, general calculus, model, API key or external lookup. [Scope, formulas and verification](docs/POLYNOMIAL_INTEGRAL.md).
- **Provider choice:** discover available models using the user's own restricted key; attach compatible speech models where supported. Provider catalog access does not establish inference quality, quota or free entitlement.
- **Provider-neutral local tool workflow:** the current-time, exact algebra, first polynomial derivative and indefinite polynomial integral routes share a closed schema-validated registry and permission broker, with typed input/output, actual ordinary-chat scope and existing owner/replay/cancellation fences. No arbitrary tool-call endpoint, provider or all-language planner is enabled. [Workflow, permissions, implementation map and next gates](docs/TOOL_WORKFLOW_REGISTRY.md).
- **Saved private TOD utterance → reviewed separate task draft:** after a newly completed and successfully saved private TOD call, choose an eligible user utterance and explicitly review/edit it into an empty ordinary General task draft. Existing separate-task review and Create are still required for one supported linear algebra task. No voice authorization, auto-send, automatic creation or provider call; shared/legacy/interrupted calls remain transcript-only. [Workflow and limits](docs/DELEGATED_TASKS.md#private-saved-tod-utterance-to-reviewed-task-draft).
- **Separate task recovery (conditional):** existing saved one-shot task chats may expose owner-scoped status and cancellation only when the hosted operator explicitly disables execution and durable remote storage is verified. No task execution, wake, idle polling or fallback. [Policy, manual recovery workflow and limits](docs/DELEGATED_TASKS.md).
- **Responsive web:** desktop and phone-sized interfaces, accessible controls and independent ChatTPG branding.

## Screenshots

The [current gallery and capture provenance](docs/screens/README.md) contains **14 rendered ChatTPG screenshots**, seven mobile/desktop pairs. The mobile-web view appears first in every pair. These are actual application screens from isolated browser fixtures with synthetic identities, provider configuration and media; they are not physical-device or live-provider evidence.

| Mobile web · 390×844 | Desktop web · 1363×936 |
| --- | --- |
| **Before-login homepage** | **Before-login homepage** |
| ![Before-login homepage mobile web](docs/screens/new16-01-before-login-mobile.webp) | ![Before-login homepage desktop web](docs/screens/new16-01-before-login-desktop.webp) |
| **Intermediate authentication** | **Intermediate authentication** |
| ![Intermediate authentication mobile web](docs/screens/new16-02-authentication-mobile.webp) | ![Intermediate authentication desktop web](docs/screens/new16-02-authentication-desktop.webp) |
| **Workspace** | **Workspace** |
| ![Workspace mobile web](docs/screens/new16-03-workspace-mobile.webp) | ![Workspace desktop web](docs/screens/new16-03-workspace-desktop.webp) |
| **Models & API** | **Models & API** |
| ![Models & API mobile web](docs/screens/new16-04-models-api-mobile.webp) | ![Models & API desktop web](docs/screens/new16-04-models-api-desktop.webp) |
| **TOD home** | **TOD home** |
| ![TOD home mobile web](docs/screens/new16-05-tod-home-mobile.webp) | ![TOD home desktop web](docs/screens/new16-05-tod-home-desktop.webp) |
| **Ongoing TOD call** | **Ongoing TOD call** |
| ![Ongoing TOD call mobile web](docs/screens/new16-06-tod-call-mobile.webp) | ![Ongoing TOD call desktop web](docs/screens/new16-06-tod-call-desktop.webp) |
| **Sky Dive** | **Sky Dive** |
| ![Sky Dive mobile web](docs/screens/new16-07-sky-dive-mobile.webp) | ![Sky Dive desktop web](docs/screens/new16-07-sky-dive-desktop.webp) |

[Historical Phase 3 gallery and public hosted screenshots](docs/archive/screens/phase3/README.md) remain archived separately.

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
        U --> V["Optional browser ASR/TTS workers · fixed model assets"]
        E -->|"Pinned public asset bytes"| V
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
        B --> X["Optional browser ASR/TTS workers · local CPU"]
        S -->|"Pinned public asset bytes"| X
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
| Inference and speech | Ollama, llama.cpp embedded profile, whisper.cpp, installed local speech, selected provider adapters incl. Groq; optional browser-only TinyASR (WASM) and Mithi Tiny (ONNX Runtime, Pyodide) |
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

## Optional on-device speech

Both feature choices are **off by default**. The configured speech route and
installed browser voices remain available, and an explicitly selected compatible
BYOK speech route retains its own consent and provider behavior. These local
engines do not supply the chat/LLM answer, an API entitlement, or online search.

| Engine | Scope | Language and resource limits |
| --- | --- | --- |
| **TinyASR** · speech → text | Normal and TOD composer mic → live editable draft → Stop; ordinary/non-managed TOD call turns; Sky Dive reviewed instruction; explicit bounded PCM WAV → reviewed draft or TXT copy. | Upstream advertises 75 languages plus variants; pinned catalog has 94 selectable language/script/dialect codes. Explicit selected-language mode remains. The guarded publisher installer also offers automatic TinyLID recognition in normal/TOD dictation after consent: ~6.7 MB language detector, then one explicitly installed detected ASR pack (~31–41 MB). 74 mapped spoken-language classes; short/mixed speech may require retry. One ASR pack retained, no automatic switch/download. Eligible ordinary local or connected-model foreground calls can explicitly use automatic language detection with the retained matching pack; no automatic Sky Dive or managed shared-call support. |
| **Mithi Tiny** · text → speech | Existing Read aloud, ordinary/TOD device reply, shared TOD device voice and optional Sky Dive reply readout. | Satvik and Charvi in English, Hindi, Bengali, Gujarati, Kannada, Malayalam, Marathi, Odia, Punjabi, Tamil and Telugu. About 43 MB runtime/model download plus an optional ~1.5 MB broad text-language detector. An explicit one-time device setup is offered from Read aloud and eligible ordinary calls; language resolution uses the complete reply. Ambiguous/unsupported replies do not guess or silently invoke another service. |

In Settings → Voice, explicitly choose TinyASR and its language, then decide
whether the browser may retain one verified language pack. The mic opens only
after the consent and current-account checks; recorded PCM is decoded on the
user's device. Stop keeps an editable composer draft, never sends it. A voice
call's final recognized text enters its existing, consented chat path. Select
Mithi Tiny for Chat voice and/or TOD voice for local spoken replies. The chat
model still generates the reply independently; Mithi reads that text locally. With the browser publisher installer, the first eligible Read aloud or ordinary Call offers private reply setup; after explicit download/verification, close and tap again. Existing explicit browser/API voices and speech language selections remain unchanged. Supported distinctive short scripts need strong model agreement; short Latin, Bengali and Devanagari, mixed or unsupported replies can abstain. Choose a supported language explicitly when uncertain. No automatic microphone or playback after setup. Automatic speech detection and reply-language detection are separate verified model packs. Each first setup or language replacement needs explicit consent. The installer allows three publisher attempts per browser in 15 minutes; setting up both detectors and both speech engines can require waiting or explicitly importing exact verified model files. It never bypasses this limit, downloads automatically, or sends recorded audio to the publisher.
The microphone stays off during Mithi synthesis/playback (no barge-in for this
voice). Foreground automatic-ASR calls end when leaving the owning view,
if language is unclear or the matching pack is unavailable; neither background
capture nor automatic reopening is enabled. Chat answers still come from the
existing explicitly configured local or connected model, subject to its own
limits. No-key hosted managed/shared calls are not converted to text-only
client calls; their required audio receipt and quota are preserved. End/Stop cancel reply speech. Mute also cancels in TinyASR and managed
shared calls; ordinary calls using the configured speech-to-text route retain
their existing microphone-only Mute behavior. The canonical signed-out guest and
managed shared-call receipt requirements are unchanged: a managed WAV+receipt
call cannot switch to TinyASR; use the configured engine or local dictation.
Sky Dive never performs an action based solely on speech; review and existing
controls are still required. No automatic paid or alternate provider fallback.

In a signed-in **saved ordinary General chat**, type a supported current-time
or algebra question directly into Sky Dive (for example `Time in Abu Dhabi`,
`சென்னையில் இப்போ என்ன நேரம்?`, `Solve 2x+5=13`). It uses the same bounded
built-in ChatTPG server calculator as ordinary chat, with pinned IANA timezone
data for clock results, even when no chat model is ready. The literal
read-only result is **not saved** and is never read aloud automatically. No
file, frame, microphone, conversation history, task or provider is submitted;
only the typed question and authenticated saved-chat scope reach ChatTPG.
The final no-computation scope check verifies that the same chat remains
eligible before displaying the result.
Use a saved unlocked General chat with no pending task, source, call or
other active review; clear the source and retype if necessary. This pilot
does not add live Internet search, other tools, spoken/TOD execution,
guest/Temporary access or general computer control. [Workflow and
limits](docs/SKYDIVE.md#typed-read-only-clock-and-algebra-preview).

### Private local speech file review (PCM WAV)

In an ordinary signed-in **General** chat, attach one real local `.wav` and
request `Transcribe this WAV recording` (or `இந்த ஒலிப்பதிவை உரையாக மாற்று`).
The exact supported English/Tamil command routes to the on-device review, even
without a ready chat model. An empty selection offers an explicit file picker.
Choose **TinyASR** and an explicit language in Voice settings first; an absent
publisher-installed pack offers Voice setup, never a new automatic download,
language switch, microphone capture or server/provider fallback. The existing
manual **Transcribe audio on device** entry still requires the selected engine
and retains its prior eligibility, except that a queued, running or paused separate task target blocks both manual and automatic speech file review until terminal. Another ordinary chat remains available. Ordinary model-backed unrelated questions
retain their existing deliberately selected recipient.

The selected source must be one immutable local PCM16 mono/stereo WAV (8–48 kHz,
0.1–60 s, 12 MiB absolute cap and the workspace's smaller attach limit where
applicable); no compressed audio/video, arbitrary URL, saved-chat file fetch,
OCR, automatic file-language detection or music recognition. RIFF chunk/format
and decoded-frame bounds are checked before the existing pinned TinyASR worker.
Local source read/digest is bounded to 10 s, session check to 5 s, the attempted
transcription to 120 s; the worker retains its existing narrower internal
bounds. A one-time explicitly approved pre-provisioned model may retrieve only
its pinned public app-hosted assets; installed publisher packs are not newly
installed by this operation. The raw recording does not leave the device.

Review and correct recognized speech before **Download reviewed TXT**. The
UTF-8 copy contains exactly the reviewed editable text. The original file is
unchanged, and Download/Cancel preserves the draft and selected attachment.
**Add reviewed text and remove WAV attachment** in the attached-source flow is
an explicit separate action: append the reviewed text, remove only the exact
selected WAV from the composer (not from the device), and do not send. The
picker/manual flow instead appends reviewed text without removing other draft
attachments. Source identity/SHA-256, draft, account/session, conversation,
view and engine/language are checked again immediately before preview/export;
switching workspace, cancelling, or selecting a changed source retires the old
operation. Temporary/shared conversations, unsupported or ambiguous exact
requests do not automatically upload. Warm model assets help offline processing,
but this signed-in review requires a current authenticated app session check;
do not assume the hosted app works without its server connection.

Speech recognition is imperfect and selected-language pack availability varies.
No natural-speech accuracy, physical phone or universal language promise is made.
The enabled browser suite uses original scripted synthetic English and Tamil
speech and reports actual outputs. The scripted English fixture produced a
usable but imperfect transcript (3 edits over 58 reference characters in
local Chromium and WebKit); the scripted Tamil clip returned no usable words
in both engines and was refused. Tamil prompt routing was separately verified with the explicitly
selected English speech pack; it is not proof of Tamil recognition. The pinned
Telegram TinyASR and Silero model
licenses/asset identities remain those already documented below.

### Prepare local or hosted voice assets

A native local launcher uses the existing exact `http://127.0.0.1` loopback
origin. Full browser model assets are not committed to Git. Prepare before
startup (no runtime upstream downloads, no keys or personal recordings):

```sh
python scripts/prepare_mithi.py
python scripts/prepare_tinyasr_assets.py --download --dest /absolute/tinyasr-assets
```

Set `BOT_TINYASR_ASSET_DIR=/absolute/tinyasr-assets` in the process environment
before starting the native launcher, using your actual absolute path. Both Docker
recipes require explicit `CHATTPG_MITHI_PACK=1` and `BOT_TINYASR_PREFETCH=1`
build arguments to provision the optional assets; the normal build skips both.
For Compose, set those two environment values and
`BOT_TINYASR_ASSET_DIR=/opt/tinyasr-assets`, then build the existing assistant
service. Hosted requires the exact configured HTTPS origin and separate build
and runtime configuration after capacity review. The complete TinyASR catalog
adds roughly 1.26 GiB of server-side public packs; Mithi adds about 69 MB total
including corresponding source and notices. Neither needs inference on Render,
but image storage, build bandwidth, startup verification and per-visitor asset
traffic still matter. Preparing a local pack does not change the hosted service. In browser publisher mode (BOT_BROWSER_VOICE_INSTALLER=1 without prebundled server packs), scripts/prepare_mithi_text_lid.py stages the two exact public detector binaries and scripts/pack_publisher_voice.py --group textLid creates an exact browser import. Current publisher download budget is unchanged. This mode is available on exact accountless loopback and configured signed-in HTTPS, not canonical signed-out guests.
Leave the settings unset/default-off to use the original routes unchanged. On Render, the three named nonsecret environment settings provide both build arguments and runtime path ([Docker setup](https://render.com/docs/docker-secrets)). Review current free allowance and spend policy before enabling. Cold combined asset transfer is substantial; a free host does not promise unlimited speech.

**Privacy and offline:** both engines verify pinned public assets, bound workload,
and never send microphone PCM or reply text to an STT/TTS remote service when
selected. Explicit chat sends still use the user's chosen chat route. TinyASR can
retain one verified pack plus runtime and exact service-worker bootstrap on
supported browsers if opted in; disabling retention removes the app-managed
cache. Prebundled Mithi uses only a bounded warm in-memory worker (idle eviction after 25 seconds). The opt-in publisher installer retains only hash-verified public model bytes (Mithi and text detector in separate removable packs), never reply text or audio; the original demo cache is not used. A prepared accountless local page can use warm/cached speech while
network is disconnected; authenticated sessions still require their current
account check. There is no cold offline hosted login or guaranteed offline app.
Older phones, physical Safari/Android, Bluetooth/audio routing, mixed-language
recognition and perceived voice quality require separate real-device checks.

[ASR setup and integrity](docs/tinyasr-browser-assets.md) · [ASR workflow and limits](docs/TINYASR_OPTIONAL_TRIAL.md) · [Mithi Tiny setup, exact licenses and source](docs/mithi-device-voice.md)

## Reviewed file edits

In a signed-in workspace (or a trusted loopback-only single-user installation), choose **+ → Edit a file** to upload an original into private Space without sending it to the chat model. For a previously saved file choose **Space → More options → Edit copy**; saved conversation attachments and downloadable generated files also expose Edit copy where supported. The composer edit tool is unavailable in Temporary chat; a pending dialog is retired on thread or workspace changes.

- Enter one literal request, for example `Replace "Old heading" with "New heading"` or `In "Budget!B1", replace "125" with "130"`. Alternatively choose exact values. This tool does not infer replacement text or send the document to a provider. An unquoted general rewrite, unsupported edit or ambiguous match is refused.
- Review the actual matched field and proposed text, then explicitly **Save edited copy** and download it. The 10-minute review receipt is account-local and bound to the original bytes, exact requested edit and source folder. Retrying the same confirmed receipt returns its already-saved artifact instead of creating another. Expired, tampered, hidden, locked, deleted or changed sources cannot be silently edited. The original stays unchanged. A chat-origin copy inherits the original chat lock; other accounts cannot access it. The copy is a separate downloadable version, not an overwrite or collaborative editor.
- **Supported literal edits (up to 1 MiB input and output, local and hosted):** .docx main-document single text run, .pptx single text run on a referenced slide, .xlsx eligible existing text or numeric cell (sheet/cell selector available), and UTF-8 .txt/.md/.csv/.tsv/.json. Unrelated Office package member contents and existing formatting are preserved rather than rebuilding a document from extracted text. Exact typography/pagination is not guaranteed. Complex Word fields, split runs, signatures, macro-enabled files, shared strings reused by several spreadsheet cells, embedded/active resources and external data sources are unsupported. Ordinary pre-existing web/email links are preserved but not opened. Ordinary existing spreadsheet formulas are preserved; external/active formula patterns and formula input are rejected, and automatic recalculation is unsupported. Recalculate affected formulas in a compatible spreadsheet viewer. The app does not execute file contents or formula text. CSV edits stream row-by-row, preserve table shape and reject formula-like cells (20,000 rows, 2,048 columns, 100,000 cells maximum); JSON output must parse without duplicate keys.
- The existing creators for new PDF/DOCX/XLSX/PPTX are unchanged. PDF layout edits, image editing, rich Office structural changes, larger files, general model-guided rewriting and real-time co-editing are not part of this tool. Hosted PDF reading remains restricted. Download an original or use a genuinely supported creation/conversion workflow instead. Office validation is resource-bounded (12 MiB expanded, 2 MiB per member, 400 members, XML element/depth budgets); it is not antivirus or a guarantee every original is safe to open. Inspect rendered output in an appropriate document viewer.

No new paid API, model, database service, or document-converter dependency is required. Docling and MarkItDown can help extract text/Markdown, but converting to text and back cannot promise fidelity for an existing Office package. This editor verifies the original package and patches only the selected supported field. See `tests/test_file_edit_copy.py` and `tests/browser_file_edit_copy.py` for disposable-document and workspace tests.


### Read PDF on this device

In a normal signed-in chat (or the trusted loopback-only local workspace), choose **+ → Read PDF on device**. Select a local PDF, choose up to 20 pages, then explicitly extract its selectable text. Review and optionally correct the page-labeled text, download **TXT** or **Markdown** locally, or explicitly **Add reviewed text to chat draft**. This does not submit a chat message. In Space, use a saved PDF's **More options → Read PDF on device**; the selected private original is fetched only after Extract and must still be available, unlocked and unchanged before review/export/draft. The separate source file stays intact. No document, resulting text or chat is sent to an AI provider by extraction; the original is never uploaded by the local-file path. Temporary-chat composer actions and stale workspace dialogs are retired. No OCR, PDF layout editing, form access, visual rendering or guaranteed text reading order; image-only/scanned or encrypted PDFs fail honestly.

In ordinary General chat, **Add photos & files** can also select one nonempty local PDF within 5 MiB and the current attachment limit, even without a ready chat model. Send an exact supported instruction such as `Extract text from this PDF`, `Read this PDF on my device`, or `இந்த PDF கோப்பிலிருந்து உரையை எடு`. The composer identifies **On-device PDF text extraction. No model or upload.** The reader then shows the selected file and page-range controls; **Extract text** is still an explicit click. Missing, mixed or unsupported selections are clarified/refused, and deliberate semantic PDF questions retain their normal model/consent route. No automatic server extraction, OCR or paid fallback.

The selected file, literal chat draft, workspace and extract result stay bound together. The selected local File is size-bounded, read and hashed within the existing 10-second source deadline both before extraction and before output; a timed-out output check leaves the reviewed result available for explicit retry. Late or canceled bytes cannot be exported; changing the draft/file or leaving the authorized view retires review. Download TXT/Markdown and Cancel leave source/draft untouched. Without a ready model, automatic review is download-only; a separate model-ready review allows **Add reviewed text and remove original attachment**, explicitly removing only the selected raw PDF from the draft, not the source file, before adding editable reviewed text. It never sends the draft. Existing saved PDF owner/lock/digest checks and manual reader are unchanged. Browser cache can reuse verified public assets while an open local workspace is offline; no private PDF cache. Actual stored text may contain font/reading-order inaccuracies; scanned/image-only/encrypted documents remain unsupported. See `tests/browser_pdf_command_routing.py` and retained manual PDF tests.

The browser-only feature uses an exact pinned PDF.js release with no model or API key. Local file limit 5 MiB; saved PDFs respect the existing workspace storage limit (1 MiB in the hosted durable workspace). Each operation accepts at most 20 requested pages per range, 16,000 characters and a 20-second worker deadline and 10-second private source/session check deadline; only one active device PDF dialog per workspace tab. Unrelated PDF server extraction/preview policies remain unchanged, including disabled hosted parsing. On source installs, run `python scripts/prepare_pdf_device.py` once; Docker/Render builds verify and install the same small public asset pack. Initial asset load requires connectivity; the app does not persist private PDF bytes or extracted text for offline use. See [Device PDF implementation, licenses and limits](docs/pdf-device.md).


### Edit image on this device

Use **+ → Edit image on device** in a normal signed-in chat or the trusted loopback-only local workspace. Choose a PNG, JPEG or WebP file, then **Open image**. Select a crop visually or enter its exact pixel rectangle, choose a crop aspect, rotate in 90° increments, flip horizontally/vertically, and set exact output width, height and format. **Preview changes** displays the actual encoded new image; then explicitly **Download edited copy** or **Attach edited copy to draft** (review the message before sending). In Space and saved conversation file cards, open **Edit image on device** for an eligible saved image; its owner-scoped original is fetched only after Open image and revalidated by filename, byte length and SHA-256 before review/export/attach. Locked, removed and changed originals fail closed. Uploaded conversation cards use the exact persisted message slot, displayed filename and same-thread bound original verified inside the owner workspace; normal chat history remains name-only and carries no attachment storage identifier or extracted content. Legacy/unbound copies require selecting an eligible original in Space. No overwrite or silent upload.

With exactly one local selected image in a normal composer, the following complete English commands (plus the exact Tamil equivalents below) automatically select the device editor when you press Send, before any provider/attachment upload: `crop this image to 1:1` (supported aspect choices: 1:1, 4:3, 3:4, 16:9, 9:16, 3:2, 2:3), `rotate this image 90 degrees clockwise`, `flip this image horizontally`, `resize this image to 800x600`, `convert this image to PNG` (or JPEG/WebP). Exact Tamil examples: `இந்த படத்தை 1:1 விகிதத்தில் வெட்டு`, `இந்த படத்தை 90 டிகிரி சுழற்று` (clockwise), `இந்த படத்தை கிடைமட்டமாக புரட்டு`, `இந்த படத்தை 800x600 அளவுக்கு மாற்று`, `இந்த படத்தை PNG ஆக மாற்று`. This is a small explicit grammar, not general multilingual intent understanding. Identifiable unsupported or ambiguous image-edit commands are retained instead of automatically sent to a model as a fallback. Your original attachment and message remain untouched unless you explicitly replace the selected attachment with the reviewed copy. The message remains verbatim: change the handled command to your next question before sending. Normal unrelated chat, explicit existing image-to-PDF creation, the existing server image converter and provider-backed generation remain separate. This device editor does not do generative edits, identity/face changes, semantic object replacement, background removal, upscaling models or OCR. Temporary-chat editing is unavailable.

For an ordinary General chat without a connected/ready model, **Add photos & files** now accepts one supported, nonempty local PNG/JPEG/WebP within the image cap and current draft attachment limit. The same exact English/Tamil commands open the existing device editor and the composer visibly identifies **On-device image edit. No model or upload.** A missing image on an exact keyless command asks you to choose one; mixed, invalid or unsupported edits are declined or clarified, never sent to a provider. The keyless automatic review permits **Download edited copy** only; replacing/attaching for another chat message requires a separate model-ready edit under the existing draft gate. Source selection, typed request and original remain unchanged, and changing the source/request or workspace retires the keyless review. No automatic model/provider change, hidden upload or fallback. Unrelated keyless Q&A, PDF generation, Temporary, Dot, Project/Study/Plan, active call and inaccessible chat scopes do not obtain this new keyless route. Previously available model-ready editing and its explicit attachment replacement remain unchanged.

Exact clock, algebra, table, file comparison, Word/PowerPoint review and image commands use the same outer-whitespace normalization when enabling Send, describing the local recipient and submitting the existing route. Pasted blank lines or spaces around a bounded command do not require a model; internal line breaks, unsupported commands and actual logical-length limits still follow the existing grammar. File review retains the editable draft and original file bytes until the user explicitly chooses an existing review action. Ordinary model-dependent prompts, account/temporary/call protections and upload consent are unchanged.

The no-dependency worker uses browser-native `createImageBitmap` and `OffscreenCanvas` under a pinned, same-origin, no-network/no-import CSP. Single-frame PNG, JPEG (8-bit, grayscale/RGB baseline/extended/progressive) and WebP only, checked container/signature, dimensions, frame count and EXIF orientation before native decode. Animated PNG/WebP, multipicture JPEG, SVG, GIF, HEIC and unsupported or malformed containers are rejected. Up to 8 MiB local source, at most 4096 pixels per side and 8,388,608 pixels total; saved sources and attaching the output obey existing workspace limits. Output up to 2048 pixels per side and 8 MiB; PNG/WebP retain transparency where the native encoder supports it, JPEG flattens on white. EXIF orientation is applied once; source EXIF, comments, thumbnails, embedded color profiles and other ancillary metadata are stripped, so color/metadata fidelity is not guaranteed. Output sizes are exact and may stretch; review the result. Unsupported native encoders are refused rather than silently substituting a format.

The first public worker request requires connectivity; a warm open workspace can use the browser HTTP cache for the public worker code alone, with local image processing offline if supported. There is no persistent private image cache, local original upload, provider fallback, new paid API, model download or Render compute dependency. Worker deadlines are 20 seconds per operation; local file reads and private source checks have 10-second deadlines. One active image editor per workspace tab, canceled/terminated on scope/owner/visibility change. Browser/native decoder limits still apply; this is not antivirus. See `tests/test_image_device.py`, `tests/browser_image_device.py` and `tests/browser_image_keyless_routing.py` for synthetic pixel, privacy, model-ready/keyless automatic routing and browser exercises.


## Private image-to-PDF (generated image-only pages)

In an ordinary signed-in **General chat**, choose 1–4 explicit local PNG, JPEG or WebP images, then ask `Convert this image to PDF`, `Convert these images to PDF`, `Create a PDF from these photos` or `இந்த படங்களை ஒரே pdf ஆக மாற்று`. The exact bounded English/Tamil commands automatically open the private review before any model, attachment upload or existing server converter. No key or shared-provider quota is used. The missing-source command opens the local picker; **+ → Create PDF from images on device** is an optional way to choose files. A singular request selects one image; a plural request selects 2–4. The manual picker can choose 1–4. The previously typed one-image edit commands still require exactly one input in their existing picker. Existing ordinary unrelated requests and the prior server-side conversion helpers remain separate; no automatic fallback from the private request. Saved/project/Space/history sources, guest, Temporary chat, TOD and shared conversation modes are not part of this slice.

Each selected image becomes one centered A4 page with automatic portrait/landscape to retain the full aspect, 18-point margins and no crop. Change page order or remove files in the private review; the current original chat draft, attachments and files are unchanged. Press **Create PDF**, review the actual embedded page JPEG previews and their position in the A4 page, then separately **Download PDF**. The review reports source filenames, sizes, SHA-256, original and generated pixel dimensions and EXIF orientation, page orientation and output SHA-256. Original metadata is stripped; source filenames are never injected into the PDF. This is a newly created raster, image-only PDF: EXIF orientation applied once, downscale to at most 2,048 pixels per side (no upscaling), transparent pixels flattened white, lossy JPEG re-encoding. It is not pixel-identical or original-resolution archival conversion, OCR, searchable text, visual editing of arbitrary PDFs, PDF merging/redaction, or a PDF viewer.

Resource limits: at most 4 distinct input file objects, 8 MiB each and aggregate input, verified sanitized and generated JPEG aggregate also at most 8 MiB, 4,096 pixels per input side and 8 mebipixels per input (8 × 1,048,576 pixels), 12 mebipixels total preflight-decoded pixels; PDF output at most 8 MiB, including all objects, streams and xref. Existing composer file cap still applies when adding attachments; the private picker never uploads. Malformed or mismatched formats, animated/multi-picture inputs, over-limit inputs, duplicate indistinguishable selections and unverified output fail without downloading. Only native browser decoder/encoder support already vetted by the image editor is used. No new dependency, model, public service or host image/PDF processing. Old pinned image editor and its asset URL remain byte-identical; the composition endpoint concatenates that exact independently hash-checked worker with a separately pinned, closed generated-only suffix, replacing the old worker's handler so old load/render actions are refused here. The worker creates fixed PDF catalog/page/image/content objects with checked generated JPEG streams, lengths and actual xref offsets; no arbitrary PDF input, user text, source names, forms, links, scripts, attachments or document metadata dictionaries.

Both selected source identity and raw SHA-256, generated PDF SHA-256 and embedded JPEG hashes are rechecked before review and explicit download; owner/session/thread/view/selection/cancel changes retire stale work, with no stale preview, upload or provider fallback. Local source reads/session checks/preview and verification are bounded (10 seconds each); a single composition worker has a 30-second deadline. Download is a separate local artifact, not a Space save or an automatic chat message. Current signed-in app session checks require app connectivity (a local installation can use loopback); do not infer offline hosted session or physical phone certification.

Verification: `tests/test_image_pdf_device.py`, `tests/browser_image_pdf_device.py` and the earlier image/PDF/table/ordinary server conversion regressions. Actual generated PDFs are independently parsed with pypdf for fixed object and xref structure and embedded JPEG color/orientation/alpha results; current pinned PDF.js is also exercised with synthetic generated pages in the browser. Desktop and mobile viewport tests are not physical-device certification.

## Private CSV/TSV to values-as-text XLSX

In an ordinary **signed-in General chat**, choose one local CSV or TSV and ask `Convert this CSV to XLSX`, `Convert this TSV to Excel`, `Convert this table to XLSX` or `இந்த csv கோப்பை xlsx ஆக மாற்று`. These exact English/Tamil forms automatically open private conversion review before any model or attachment upload; no key or shared-provider quota is used. An exact request without an attachment opens the local picker; **+ → Create XLSX from table on device** is optional. Existing ordinary analysis, comparison, table combination and prior server-side table conversion remain separate. Unsupported exact local requests are refused with the original draft retained, never silently uploaded. This slice does not accept saved/Space/project/history files, user-supplied XLSX, guest, Temporary, TOD or shared conversation scopes.

The output is one new, real XLSX workbook with a single `Data` worksheet. Every cell including headings, date-looking text, long numbers, leading zeros, canonical signed numeric-looking text, Unicode, quoted multiline data and explicit empty fields is stored as literal `inlineStr` with `xml:space="preserve"`; no numerical or date inference, formulas, workbook edit, chart, macro, style, links, external data or formula evaluation. CR is escaped as an XML character reference to preserve literal CR/LF; XML metacharacters are escaped. Explicit empty fields remain actual empty inline text cells (displayed as blank in spreadsheet readers, not silently omitted). Formula-like cells with significant/NFKC prefixes, Excel escape-like `_xHHHH_` text, malformed UTF-8/XML/control characters and ambiguous blank physical records are refused, rather than modified. Headers preserve exact order/case/literal characters and must be unique and nonblank; duplicate data rows are retained.

Review the literal text preview, source filename, size, SHA-256, BOM/record-ending/final-newline metadata, generated sheet/range/data-row/column/cell counts and workbook SHA-256. Preview shows the first five rows and last if more (values >100 characters clipped only on screen). The output is a fixed five-part transitional OOXML package in a deterministic stored ZIP32 with bounded serial size, CRC and intact local/central/EOCD offsets. Existing exact pinned Papa Parse 5.7.2 (MIT), SAX 2.0.1 (Blue Oak) and DeviceXlsx reader are reused unchanged: the new worker parses the source, writes only the five fixed internal parts and opens/re-parses only its own generated copy to check every exact ordered text value. The original source filename/text never becomes ZIP member names, attributes, relationships or a formula. No workbook import or arbitrary XML/ZIP processing is added. **Download XLSX** creates a separate reviewed local `table-values.xlsx`; no automatic chat submission or Space save, original file and draft unchanged.

Bounds: one nonempty UTF-8 source at most 512 KiB; one optional BOM, consistent LF or CRLF between records, strict quotes and non-ragged width; 1–1,000 data rows, 40 columns, 20,000 cells total including header, 2,000 UTF-16 code units per cell and 160 per heading; serialized XLSX at most 2 MiB including all five ZIP parts/headers. Per-source reads, SHA-256 and current session checks are bounded to 10 seconds; one conversion worker has a 20-second deadline. Before publication or output, source identity and SHA-256, generated output SHA-256 and current authenticated scope must match; changed selection, owner/thread/view, hidden page or cancellation retires stale work and revokes local output URLs. No local raw data is sent to server/model, but signed-in session verification requires the application connection (local installation may use loopback). No offline hosted account verification or physical mobile hardware claim.

Verification: `tests/test_csv_xlsx_device.py` and `tests/browser_csv_xlsx_device.py` check actual pinned-reader exact grid round-trip, fixed five-part ZIP/CRC/offsets and independent openpyxl 3.1.5 all-string values, XML-escaped Unicode/CRLF/empty and literal leading zeros/long numbers, bound/refusal cases, real downloadable workbook bytes, owner/scope/late selection safeguards, actual keyless/mobile-size Chromium/WebKit, and zero raw upload/provider/external request. These are native browser viewport tests, not physical-device certification.

## Private two-table combination (CSV / TSV)

In an ordinary **signed-in General chat**, select exactly two local CSV files or two local TSV files, in intended order, then type an exact request such as `Combine these two CSV files`, `Append the two TSV files` or `இந்த இரண்டு csv கோப்புகளை இணை`. The existing composer automatically recognizes these bounded English/Tamil forms before provider or file-upload processing and shows the on-device recipient. No model, API key or shared-provider quota is used. An exact request with one or no selected file opens a private source picker; the optional **+ → Combine tables on device** is also available. Unrelated and unsupported requests retain their existing behavior. This is a literal append operation, not a semantic data join, deduction, deduplication, general model planner or all-language interpretation.

Review Source 1 followed by Source 2; swap the order and Combine again if needed. Headers must be identical in order and exact characters, unique and nonblank. A header-only source is supported; ambiguous blank physical records, ragged/malformed records, invalid UTF-8, mismatched schemas, mixed types and unsupported controls fail without changing data. Duplicates, quoted multiline data, Unicode, empty quoted fields, spaces and leading zeros are preserved as literal values. Formula-like prefixes (including hidden Unicode prefixes) are refused instead of mutated; the only signed numeric exemption is a bounded plain ASCII decimal. The result is re-parsed and checked against every exact original ordered cell value. Review shows each source name, size, SHA-256, record counts, BOM/line-ending/final-newline metadata, up to five first rows and the final row, and the output size and SHA-256. Preview cells over 100 characters are clipped only on screen.

**Download combined table** is a separate explicit action after review. It creates a new UTF-8 file with one BOM, safely quoted literal cells and CRLF record endings, not a byte-for-byte concatenation. Both selected originals, existing message and attachments stay unchanged; nothing is uploaded, auto-sent, saved to Space or added to a chat draft. Quoted CSV cannot prevent all spreadsheet programs from auto-formatting values such as leading zeros: choose Text columns when importing these literal values. This release supports local selected files only, not saved/Space/project sources, guest, Temporary chat, TOD or shared conversation modes. Signed-in session checks require the app connection (local installation may use its loopback app); there is no claim of offline hosted-session verification.

Limits: two distinct file objects (same name, length, modification time and bytes are indistinguishable and refused), 2 MiB individual, aggregate and output size, 2,000 data rows total, 40 columns, 40,000 source cells including both headers, 2,000 UTF-16 units per field / 160 per heading. One optional source BOM, consistent LF or CRLF record delimiters per source. Independent source reads/SHA-256 and current signed-in session checks are bounded to 10 seconds each; one pinned private combine worker per dialog has a 15-second deadline. Both sources and output are verified before review and again before an explicit download. Cancellation, source replacement, owner/session/thread/view change or hidden page retires the dialog and worker; a stale result must never produce an output. No additional package or service: the same pinned MIT Papa Parse 5.7.2 as existing table analysis is bundled with a separately hashed, network-denied worker.

Evidence: `tests/test_table_combine_device.py` and `tests/browser_table_combine_device.py` verify byte pins and strict worker policy, limits/refusals, literal reparse and ordered artifact bytes, source selection/swap, session cancellation, actual desktop/mobile-size Chromium/WebKit, and no raw upload/provider/external request. These browser viewport tests are not physical-device certification.

## Private device table analysis (CSV / TSV / XLSX)

Choose **+ → Analyze table on device**, or attach one supported CSV/TSV to an ordinary chat and send an exact command such as `Analyze this CSV`, `Create a bar chart from this CSV` or `இந்த csv கோப்பை பகுப்பாய்வு செய்`. These closed English/Tamil forms open private review before any attachment upload or model path; the ordinary keyless chat send gate also supports this explicit one-file workflow. Other questions and arbitrary or mixed instructions retain their existing behavior. A private saved CSV/TSV or supported XLSX in Space can also be explicitly opened through its More options menu. Temporary-chat use is disabled. No unrestricted language interpretation, AI analysis, arbitrary code execution, web request, paid provider or automatic fallback is introduced.

1. **Open table** to inspect the first five records and numbered column labels. Explicitly select a numeric column; optionally select a different categorical column. Duplicate column headings are disambiguated by 1-based position, not merged.
2. **Analyze selected columns** yields record/valid/missing/invalid counts, sum, minimum, maximum, mean and median, a corresponding chart and exact accessible tables. Plain decimal values only (optional sign, up to 12 whole and 6 fractional digits, not leading-zero IDs, units, currency formats, exponent, date or formula). Blanks/whitespace count as missing. Invalid nonblank entries stop the calculation and report counts and the first eight record numbers, counting the header as record 1. Sum/min/max and median are exact; the mean is rounded half away from zero to six decimal places only if necessary, and marked as rounded. Median may have seven decimals. No implicit coercion or formula evaluation. Grouped sums show first 12 groups containing valid numbers in file order with any remainder combined as Other, separating blank categories from literal labels; counts and sums include only valid numeric records. Ungrouped chart shows minimum/maximum/mean/median; negative values use a zero baseline and exact table values. Long graph labels may be shortened; report/table retain them.
3. After reviewing, explicitly **Download JSON report** or **Download PNG chart** (actual native Canvas bytes; if native PNG encoding is unavailable, JSON remains available). Both are separate local files, not saved to Space, and preserve the input file. Or **Add reviewed summary to chat draft**; if the original was already selected in the composer, the explicitly labeled Add summary action also removes only that original attachment from the draft, not from disk. Cancel and Download leave the selected input and message unchanged. Nothing is submitted. The user may revise the draft before deciding whether to send it.

Limits: UTF-8 CSV/TSV, 2 MiB max local source, 2,000 data records, 40 columns, 40,000 data cells, up to 2,000 characters per cell / 160 per nonblank header; consistent LF or CRLF record delimiters, quoted cells (escaped double quotes, multiline fields) and one optional UTF-8 BOM. Ragged/malformed records, unsupported controls/empty physical lines, invalid UTF-8 and over-limit inputs are rejected, not repaired silently. Saved source reads also respect the existing hosted per-file cap and explicitly verify owner, source, lock/trash state, filename/length and SHA256 before reviewed outputs. Worker job deadline 15 seconds, local reads/saved checks 10 seconds, PNG encoding 5 seconds; output JSON bounded 128 KiB and PNG 2 MiB. One active analysis worker per workspace tab; close, cancel, visibility or owner/thread/view change retires work. No raw local file is sent to the server or model. For a saved file only the exact owner-scoped source read goes to the existing workspace; no new file is persisted. Draft addition is a separate explicit user action.

Implementation: same-origin exact versioned worker includes Papa Parse **5.7.2** (MIT, [official source](https://github.com/mholt/PapaParse), [npm release](https://www.npmjs.com/package/papaparse/v/5.7.2)), full license notice in `web/vendor/papaparse-5.7.2/LICENSE` and worker response. Registry tarball SRI `sha512-yRPSoKeuvndaxIyK7YYBQ0ZA9OvF7DkDIH4PYB5Ro7lUi3nB8hQhqELHlJ1DwyrTa25jORyhyiG0OsN1RbBdhA==`, SHA-1 `fd7569ddc7245c1320c81d1b008c76ef9aa921bc`. Only its verified 19,025-byte minified script and MIT notice are vendored; the exact public worker, parser and license hashes/lengths are verified on serving, and the worker's own CSP denies imports, network and subordinate workers. Strict linear lexical bounds and a streaming parser callback cap resource use; literal values are never executed. All calculation uses BigInt, native Canvas only for chart geometry. First use needs the public code loaded; a warm open local workspace can analyze/download offline if its browser caches the worker. No private-file cache, GPU or added Render service. Existing server table conversion (see [private table conversion](docs/LOCAL_TABLE_CONVERSION.md)), file editors, provider-assisted file Q&A, PDF/image tools and current-time route are separate, unchanged capabilities. This slice does not calculate XLSX formulas or pivots, arbitrary AI data science, infer columns or forecasting, evaluate code or provide live Internet data.

Verification: `tests/test_table_device.py` and `tests/browser_table_device.py` exercise the exact pinned worker, real artifact bytes, hostile bounds, keyless and model-enabled browsers, owner/scope separation, and warm offline behavior. Mobile browser emulation is not physical-device certification.


### Private ordered CSV/TSV line chart

In an ordinary signed-in General chat, select one genuine local CSV/TSV and send `Create a line chart of "Revenue" by "Month" from this CSV` (or `TSV`), or `இந்த TSV கோப்பில் "வருவாய்" மதிப்பை "மாதம்" அடிப்படையில் கோடு வரைபடமாக உருவாக்கு`. These are bounded English/Tamil command forms, not unrestricted natural-language or language/model detection. The exact case-sensitive headings inside ASCII double quotes must be distinct; if no source is selected, a private local file picker opens. The chart is prepared automatically when an eligible attachment is present. No mode/model selection, key, provider, external service, upload, or automatic chat send. Explicit malformed/compound local line-chart commands, unsupported/mixed attachment sets and wrong formats stop with the original draft unchanged. General questions and the existing bar/statistics/worksheet lanes are separate.

The PNG connects **all** 2–50 data records in their existing source order, at equal ordinal spacing (not a date/time axis), including repeated and out-of-order labels. There is no sort, aggregation, interpolation, or missing/invalid record drop. The exact accessible table shows the original label and raw numeric text (quoted for visibility) and exact normalized decimal string; one JSON report contains every point, complete header names, source hash/size/type/BOM/record-ending metadata, original numeric text, exact decimal string, numeric domain, integer pixel coordinates and PNG hash. The 1024 × 640 native Canvas PNG draws every point/connecting segment, a zero-inclusive axis (all-zero uses [-1,1]), a sample of labels, exact selected columns and source SHA-256. Browser font support affects visible glyphs; table and JSON retain exact text. The plot geometry is calculated with bounded scaled BigInt and integer rounding; no floating-point numerical inference. Data-record positions count logical records (header record 1); quoted multiline unselected cells do not become additional records.

Limits: 256 KiB source (also current attachment limit), strict UTF-8 with at most one BOM, consistent LF or CRLF, 2–50 data records, at most 40 columns and 2,000 total cells **including the header**, 2,000 characters per cell / 160 per nonblank unique heading. Selected labels/headings up to 64 UTF-16 units, nonblank single-line, no unsupported controls or invisible formatting. Selected numeric values must be present plain signed ASCII decimals (up to 12 whole and 6 fractional digits; no currency, exponent, leading-zero IDs, dates or spreadsheet formula evaluation; ASCII leading/trailing space/tab permitted). Formula-like fields anywhere in the source, malformed/ambiguous records, missing/invalid selected values, unsupported controls and excess limits refuse rather than silently mutate. Separate PNG ≤2 MiB and JSON ≤64 KiB downloads require explicit review actions; both must be available within bounds before showing review. Nothing is added to Space or chat draft; input file, attachments and typed message remain unchanged. No saved/Space, guest, Temporary, shared conversation, TOD or project mode. Default selected shared text provider in an ordinary private chat does not participate.

Same existing MIT Papa Parse 5.7.2 ([official source](https://github.com/mholt/PapaParse), [npm](https://www.npmjs.com/package/papaparse/v/5.7.2)), full pinned license and dedicated closed worker in one immutable same-origin response, no new dependency, evaluator, CDN, network or subworker. Source read/digest, PNG encoding/decoding, current session checks and output digests have individual 10-second deadlines; worker parsing 15 seconds. Revalidate exact original File, account/context/thread/view/generation/draft and SHA before showing decoded PNG, and again before explicit download. Cancel, source change, visibility/session/owner/thread change or pending separate task retires output/worker/Blob URLs. Signed-in session verification requires the app connection (local loopback app works without public Internet). No claim of offline hosted account authorization. Test evidence: `tests/test_table_line_device.py`, `tests/browser_table_line_device.py`, `tests/browser_task_csv_xlsx_integration.py` and `tests/browser_shared_main_chat.py` check exact pins/denials, independent Python CSV/Decimal point calculations, actual PNG signature/dimensions/line pixels and JSON, English/Tamil command/labels, repeated/negative/constant/zero values, owner/source races and pending/other/terminal chat, genuine desktop/mobile-size Chromium/WebKit. Physical device testing remains separate.

### Private selected-sheet XLSX analysis

Choose a single supported .xlsx workbook using the same **Analyze table on device** tool, or attach one .xlsx and enter **Analyze this Excel file** / **இந்த Excel கோப்பை ஆய்வு செய்**, or exact generic **Analyze this table** / **Create a bar chart from this table** with one supported workbook in an ordinary General chat. Open the workbook, explicitly choose a visible worksheet, optionally approve the separate **Use saved formula values** checkbox, then **Open selected worksheet**. Review the first five data rows, original sheet name/range and numbered column labels; choose existing exact numeric/group analysis. No raw local workbook upload, AI provider, formula evaluation, workbook edit or arbitrary tool execution. Hidden sheets are not offered and their data is not shown. A supported saved Space workbook uses the same explicit bounded owner/source/lock/digest checks before displaying or exporting a result. Only one worksheet contributes to analysis.

In a simple sheet, row 1 must contain nonblank contiguous headers from A1; missing cells and rows within the bounded grid are blank. Supported ordinary plain inline/shared strings, raw plain decimals (General/basic number styles, including explicit row/column defaults) and literal boolean labels. Styles are not reproduced: dates, currency, percentages, exponent/out-of-range numeric precision, complex/rich-text cells, merged/hidden rows or columns, filters, worksheet/workbook protection, embedded/external/active workbook content, named ranges, unsupported XML or package layouts are refused rather than silently misread. Only a restricted ordinary ZIP/SpreadsheetML .xlsx subset; not .xls, .xlsm or all Excel features. Formula cells are never calculated; a supported saved nonempty cache can be used only with explicit opt-in, with count and stale-value warning in the review/report/draft. Missing or complex/active formula caches refused. A workbook saved by Excel may contain unsupported features; save a simple values-only copy externally if desired.

After selected-column analysis, actual JSON and PNG include the same exact existing stats and selected worksheet provenance (visible sheet/range/cache count); standalone PNG visibly prints the worksheet/range and stale-cache/not-recalculated warning on the actual chart. **Download selected-sheet CSV copy** exports the bounded selected grid as a new UTF-8 file with quoted fields, not a workbook overwrite, only if formula-like text and unsafe control prefixes cannot be mistaken for spreadsheet formulas. Refused CSV leaves JSON/PNG available. Explicit Add summary writes only the reviewed draft, with the original attachment replacement disclosure; no submission. Original workbook immutable. Local-file analysis may run in a warm open offline tab once public static code is cached; hosted saved-file retrieval/session and first code load still require connection. Physical device support separately from mobile viewport testing.

Implementation: native browser **DecompressionStream (deflate-raw)** with chunked output caps, central/local ZIP records and CRC32, no ZIP64, encrypted/multidisk, unknown parts or external relationship fetch. 2 MiB archive limit, <=100 members, each <=2 MiB and total <=8 MiB expanded; explicit XML tag/depth/attribute/node and selected-table limits, no DTD/entities beyond valid built-in XML references, no executable content or general DOM. Exact versioned same-origin static XLSX worker bundles independent preflight, bounded strict SAX and existing Papa Parse/exact math. SAX **2.0.1** ([signed official release](https://github.com/isaacs/sax-js/releases/tag/v2.0.1), [source commit](https://github.com/isaacs/sax-js/commit/9b2f313f77bcbccf653b9cc3d93d319762d5170a), BlueOak-1.0.0, full notice and pinned artifact in web/vendor/sax-2.0.1). Official npm archive SHA256 e0e3b05705b9efda6a6fd38fb584a2fbab80fc87fee269c8068e008969875845; registry SRI sha512-3EGFTcmUfMSr5kv7XkRjsSAGgSza416ZQltLa777RtdT3vQeOO9FIisJzqe/u9dE3/MgFUg9uG5j7T+rHnJrvA==. All seven included TypeScript source files and license independently matched exact source Git blobs; the 29,217-byte official dependency-free CJS bundle is statically enclosed, with SHA256 0e27a928cb68509a1e1e4698662144dee1f8395bd5bcd9541083a0f490b27a88. No install scripts, runtime CDN, dynamic imports or general eval. The publisher explicitly notes SAX alone is not hardened against malicious XML, so independent byte, lexical, namespace, duplicate attribute, structure and runtime/cancellation gates are required; this is not antivirus. Both parser licenses and exact bytes checked on serving; existing worker no-network/no-import/no-subworker CSP preserved. No new service, keys, paid fallback, model download, or new persistent private cache.

Verification: tests/test_xlsx_device.py and tests/browser_xlsx_device.py cover actual multi-sheet Unicode data, bounded ZIP formats/explicit saved cached values and refusal, exact math/real JSON/PNG/CSV bytes, selected sheet scope, original saved source, owner/lock/deletion, mobile-sized Chromium/WebKit, no raw uploads or provider/external requests, and warm local offline. General image OCR remains deferred: the examined official Tesseract core binary allows growth to 2 GiB (not actual allocation) and exact linked notices remain unresolved; no private OCR capability/quality claim.


## Private two-file text comparison

In an ordinary General chat or trusted local workspace choose **+ → Compare files on device**, or select exactly two UTF-8 TXT/MD attachments and use a complete comparison command such as **Compare these two files**, **Show changes between these two files**, or **இந்த இரண்டு கோப்புகளை ஒப்பிடு**. The closed English/Tamil forms open a private review before any ordinary model or attachment-upload path; unsupported file counts, types or scopes refuse with the draft retained. General semantic questions use the existing deliberate model route, not a hidden local or paid fallback. Explicitly confirm the Original/Revised order (Swap if needed) and Compare. In Space, start with an individual TXT/MD file's More options → Compare files on device, then select a local file or another saved Space file. Up to 200 recent suitable saved-file names are shown when explicitly requested; the selected saved references, never guessed filenames, determine the pair. Distinct records with the same name can be compared.

The review shows exact added, removed and unchanged logical lines with both line numbers; replaced or moved lines are remove/add, not AI semantic revisions or a unique alignment of repeated lines. UTF-8 BOM, uniform LF or CRLF, final newline, byte counts, SHA-256 and exact byte identity are reported separately. No trim, case folding or Unicode normalization. Blank/empty local text is supported; existing chat attachment rules remain unchanged. Binary controls, malformed UTF-8, mixed/bare-CR endings or over-limit files fail. Two local originals never leave the device. A saved source requires explicit owner-scoped bounded read, with both saved references validated atomically under the same workspace lock/transaction. Unknown legacy provenance, pending uploads, locked/deleted/trashed/changed sources and duplicate saved references refuse; a linked-project exception cannot override an original chat lock for this new tool. The exact filename, byte length and SHA-256 of each saved source are revalidated before review and immediately before every reviewed export. Local selections, account/session, current thread/view and source order are guarded; close/cancel/Temporary or scope/visibility change retires work.

Review literal escaped text, not HTML/Markdown/commands, in side-by-side (stacked on small screens) pages of 100 operations. Format/direction controls and non-ASCII separators are escaped in exports; exact decoded JSON strings preserve all original line content. **Download comparison TXT** or **JSON** creates a separate report of all operations and both source metadata, never an executable patch, modified original, automatic chat attachment/send, merge or new saved file. This slice does not compare Office/PDF layout or meaning, perform Track Changes or restore Space historical revisions.

Implementation: original bounded native JS longest common subsequence worker (no third-party dependency, model, API key or external service). 512 KiB per input (1 MiB combined), ≤1,500 logical lines and ≤4,096 UTF-16 code units per line; intern exact strings as integer tokens, use Uint16 dynamic programming with at most 2,253,001 cells (4,506,002 matrix bytes), match first/equal tie remove-first, and exact replay of both input line streams. Maximum 3,000 operations; full report bound 3 MiB each TXT/JSON; source read and comparison deadlines 10 seconds. The same-origin versioned worker is hash/length pinned and its CSP denies network, additional workers, imports or dynamic script execution. One comparison worker at a time is terminated on finish/cancel/retirement. Public worker first load requires a connection; tested warm-open local browser cache can compare local files offline. Saved source fetch/revalidation needs its owner workspace server; no shared private file cache, automatic upload or paid provider.

Verification: focused tests/test_text_compare_device.py and real tests/browser_text_compare_device.py cover exhaustive small-sequence oracle and deterministic replay, exact metadata and over-limit denials, owner/pair/locked-source restrictions, literal Tamil/English, Unicode control handling, review and actual full TXT/JSON bytes, explicit draft retention/no provider, selection/scope/worker cancellation, desktop/mobile-size Chromium/WebKit and warm local offline. Real physical device performance remains separately unverified.

## Deploy and configure

The hosted service uses the existing [Render URL](https://bot-assistant-umarmukthar03.onrender.com/) and a separate Docker build, [Dockerfile.render](Dockerfile.render). Health check: `/api/health`. Render Free may sleep; local service files are ephemeral, so durable account data and quota ledgers require reviewed external storage. Hosted embedding, costly image/PDF workloads and paid fallback are not enabled merely by installing the image. Any feature activation or billing change requires separate review.

The [deployment guide](docs/DEPLOYMENT.md) documents environment **names**, deployment, durable storage and backup. Configure secrets privately in the hosting provider, never in Git, chat, screenshots, shell output or a public form. A model API key is not an account password.

## Verification

[Verification report](docs/VERIFICATION.md) · [CI workflow](.github/workflows/verify.yml) · [Security and capability boundaries](docs/KNOWN_LIMITATIONS.md)

The verified Phase 2 release is `f6876dba1ab015875b6b75e8d9498f51f1222e77` (CI 103, **7/7 jobs passed**). CI uses disposable fixture accounts, mocked provider/audio responses and actual browser rendering across responsive viewports. It establishes tested behavior, not physical-device, production-provider quality, public load, unlimited availability or external safety certification.

From an isolated Python 3.12 test environment (install test prerequisites from [CI setup](.github/actions/setup-verification/action.yml)):

```sh
python -m unittest discover -s tests -v
node --test tests/test_email_action_return.mjs tests/test_google_redirect_guard.mjs tests/test_drive_picker.mjs tests/test_skydive_bridge_extension.mjs tests/test_unified_voice_guard.mjs
docker compose config -q
```

Build current guest assets with `node scripts/build_unified_guest.mjs .` before guest browser tests. The full ordered browser suites are listed in CI. A green test alone does not deploy a release. Never run test fixtures against production accounts or credentials.

The separate [enabled speech workflow](.github/workflows/voice-assets.yml) runs on voice-source changes or explicit dispatch; it preserves all ordinary verification jobs, tests actually staged public assets, and builds the explicitly enabled Render image for offline integrity checks. Optional speech QA also includes exact asset and account-boundary unit tests,
real pinned-model browser fixtures (no physical microphone/live provider),
all 22 supported Mithi language/voice combinations, TinyASR editable drafts,
reviewed Sky Dive and PCM WAV, and combined ASR→mock chat→TTS call turns.
See the linked speech guides for test commands and current limitations. Actual
speech intelligibility, physical devices, production provider quality and a live
hosted release require separate evidence; a viewport test is not a physical phone.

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

### Private Word main-body text review (on device)

In an ordinary General chat, choose **Add files and more → Read Word on device**, or attach exactly one supported DOCX and ask **Extract text from this Word document** / **இந்த Word கோப்பிலிருந்து உரையை எடு**. In Space, use Read Word on device for an available saved DOCX. The private tool opens a review, not an automatic chat turn. It reads stored main-body paragraphs (including ordinary split runs, whitespace, tabs, soft breaks and blank paragraphs) interleaved with simple rectangular, unmerged, unnested tables. Review the literal result; download TXT or structured JSON with source name, byte length, SHA-256, exact blocks and counts, or explicitly add the reviewed text to the current draft. TXT includes source and table labels/paragraph separators and discloses direction/format controls; lossless JSON preserves the exact stored strings after XML normalization. Add from an attached DOCX explicitly removes only that selected original attachment from the draft, never the source; typed draft text is preserved and no message is sent. If the existing draft is too small for the full result, use the downloadable report rather than truncation.

No new model, API key, paid service, CDN, or local document upload is required. The separate bounded classic worker bundles the already pinned SAX 2.0.1 Blue Oak 1.0.0 license/code with native raw DEFLATE and verifies source size, exact bytes and CRC. It never renders Office, runs macros/fields, resolves links or fetches external data. Fixed allowlist of package parts, types and relationship URIs, exact ZIP central/local/CRC/flag/path checks, 200:1 maximum expansion ratio, up to 2 MiB input/part, 8 MiB expanded, 100 members, 110,000 XML nodes, 32 depth, 4,096 token limit, 64 attributes, bounded deadline. One worker per active review. Up to 1,000 paragraphs, 100 tables, 100 rows/table, 20 columns, 2,000 total cells, 100,000 UTF-16 code units and 256 KiB stored text, 1 MiB per report. Supported default empty bibliography metadata of standard generated Word files is inert; no arbitrary custom XML or opaque embeddables. Unsupported files fail with no partial text.

This is **stored text extraction, not visual fidelity or complete Word compatibility**, OCR, document conversion, semantic summarization, list-number rendering or page layout. Active/macro-enabled, older DOC, hidden-text styles, revisions, protection, relationships to other content (including hyperlinks), headers/footers/notes/comments, media/drawings, fields, custom content, nested/merged/irregular tables or malformed packages are refused by this first narrow subset. Formatting is not interpreted. Existing server-side document extraction/Q&A, generator and literal edit-copy workflows remain separate.

A saved document is fetched only explicitly from the current owner's available known original (actual workspace limit; hosted durable file limit may be lower than 2 MiB). Metadata/name/size/digest and locked/pending/orphan/trashed originals are checked before review and before each output; old context/identity/selection cannot carry a review into another workspace or Temporary chat. Raw local bytes and reviewed text never leave the device during processing/export. Local warm offline extraction/export can work after the code is loaded; saved-file revalidation and signed-in Add to draft require the existing app connection. Browser support depends on native worker/DEFLATE; mobile-size Chromium/WebKit tests are not physical-device guarantees.

### Private PowerPoint slide text review (on device)

In an ordinary General chat, choose **Add files and more → Read PowerPoint on device**, or attach exactly one supported PPTX and ask **Extract text from this PowerPoint** / **இந்த PowerPoint கோப்பிலிருந்து உரையை எடு**. In Space, explicitly choose Read PowerPoint on device for an available saved PPTX. A separate local review reads direct stored text paragraphs, split runs, significant whitespace and soft breaks, plus simple rectangular table cells, in the actual presentation slide-list and shape-tree order (not filename order or visual reading order). Blank slides/paragraphs/cells remain represented. Review literal text, download actual TXT or structured JSON with input name/size/SHA-256 and exact slide blocks/counts, or explicitly add the reviewed text to the chat draft without sending. TXT adds slide/shape/table labels; format/direction controls are disclosed; JSON retains the exact stored strings after XML normalization. Add from an attached PPTX removes only that original draft attachment on the disclosed user click; it does not delete the file or overwrite existing typed text. If the whole report exceeds available draft capacity, download instead of truncating.

No new dependency, model, API key or external request is used. The dedicated same-origin pinned worker uses the existing SAX 2.0.1 Blue Oak 1.0.0 parser and browser raw DEFLATE, validates exact central/local ZIP headers/flags/size/CRC, typed internal relationships, package reachability and declared OOXML part types, then string-only bounded parsing. One master with up to 32 associated layouts, their typed cyclic backlinks/shareable references, and exactly the presentation's referenced slides are validated; unsupported or unbound parts fail closed. Native worker caps: 2 MiB source/per part, 8 MiB expanded, 100 members, 200:1 expansion ratio, 8,000 XML elements per part/110,000 total, depth32, 4,096 token, 64 attributes, 15-second job deadline; up to 30 slides, 500 direct shapes, 100 simple tables, 100 rows/table, 20 columns, 2,000 cells, 1,000 paragraphs, 100,000 UTF-16 units/256 KiB stored text, 1 MiB per report. Known inert default generator metadata only: optional exact pinned default printer/thumbnail bytes never decoded, printed or exported; known default template placeholder text/field/creation metadata is validated and never evaluated or surfaced. Unknown binary or custom inherited template text is refused. The actual app-generated text-only decks and independent benign python-pptx test packages are covered.

This is **stored slide-owned text extraction, not visual layout, animation, complete PowerPoint compatibility or OCR**. Hidden/unsupported slides/shapes, notes and custom shows, custom template content, links, charts/images/media, fields in actual slide content, macro-enabled/older PPT, external/embedded/grouped/merged/complex or malformed parts are refused without partial output. Master/slide-layout inherited text and geometry, visual visibility, bullet numbering and rendering are not reconstructed. Existing ordinary server extraction/Q&A, presentation generation and literal edit-copy remain separate. Local original bytes stay on this device and are not sent to a model; no auto-send. Saved files require explicit current owner-known original permission with name, size, lock/trash/pending/orphan checks and SHA revalidation before review and each output; stale picker/account/thread/view or Temporary transitions retire the review. Device-side local warm offline export is supported after verified code is loaded; saved-source revalidation and signed-in Add to draft require app connectivity. Native browser APIs and physical-device capabilities vary; no rendered-slide or physical phone guarantee.


### Private literal TXT/Markdown to Word DOCX (on device)

Attach exactly one local UTF-8 `.txt` or `.md` in an ordinary signed-in General chat and ask **Convert this text file to DOCX**, **Convert this Markdown file to Word**, or **இந்த txt கோப்பை docx ஆக மாற்று**. The exact supported command selects the private on-device recipient without a ready chat model; an absent file opens the explicit picker. Existing unrelated/model-backed generation and Word read/compare remain separate; a queued/running/paused separate task target refuses typed or direct conversion and file entry until terminal. Another ordinary private chat remains usable. No paid/API fallback or upload, no automatic send.

The generated editable copy has one main-body paragraph per logical line, preserving literal leading/trailing spaces, tabs, Unicode, blank lines and an explicit terminal blank paragraph for a final newline. Markdown remains literal, not interpreted or rendered; no links, images, active objects, macros, user metadata or semantic styles. UTF-8 only, optional leading BOM is disclosed and excluded from document body, consistent LF/CRLF represented as paragraphs with source ending disclosed. Bare CR, mixed endings, invalid Unicode/XML controls, unreadable blank, malformed and over-limit inputs refused. Source up to 256 KiB (also subject to attachment cap), 100,000 UTF-16 characters, 1,000 paragraphs, 4,096 per line, 16,000 tabs, 2 MiB output. No page layout, physical Word or mobile Office rendering guarantee.

One dedicated same-origin, hash-verified generated-only worker composes the existing pinned DOCX/SAX 2.0.1 Blue Oak licensed parser and a native fixed three-member stored ZIP writer. It re-reads only a copy of its own generated document, verifies every stored paragraph, and returns a paginated literal review plus exact source/output hashes. Source, selection, account/session, thread/view and typed draft are revalidated before revealing and explicit **Download DOCX**; timeout, cancellation or stale context retire work. Original text file and draft remain unchanged. Source content never leaves this device; a current signed-in app session check still requires the app connection. No new library/model or API key required. See [Microsoft WordprocessingML structure](https://learn.microsoft.com/en-us/office/open-xml/word/structure-of-a-wordprocessingml-document) and [ECMA-376](https://ecma-international.org/publications-and-standards/standards/ecma-376/).

### Private outline TXT/Markdown to editable PowerPoint PPTX (on device)

Select one local UTF-8 `.txt` or `.md` in an ordinary signed-in General chat and ask **Convert this outline to PowerPoint** or **இந்த குறிப்புக் கோப்பை PowerPoint ஆக மாற்று**. These exact bounded English/Tamil commands choose the local recipient without key/model/mode selection, prepare the attached source automatically, or open a local file picker if absent. Explicit malformed/compound local requests and unsupported/mixed source selections refuse without sending; ordinary deliberate AI deck generation, PPTX reading and file Q&A retain existing routes.

Example literal outline:

```text
# First slide
One body paragraph
**Literal markup**, not rich Markdown

# Next slide
A second slide paragraph
```

The first line must be `# Title`. Each line beginning with ASCII `# ` opens the next slide, removes only that marker space/hash, and preserves the rest of the title exactly, including leading/trailing spaces. Remaining lines are editable body paragraphs in source order, including each blank line and a terminal blank paragraph for a final newline. No preamble, empty/malformed single-hash title, tabs, bare CR or mixed LF/CRLF. Other markup (including `##` headings and literal URLs) is text only; no active links or interpreted Markdown. A heading immediately followed by the next is title-only, with no synthesized body paragraph. Optional single UTF-8 BOM omitted from deck text and disclosed; consistent LF/CRLF are represented by stored paragraph boundaries. Invalid UTF-8, XML noncharacters, unsupported controls/format characters (including internal BOM, bidi override/isolate and Unicode line/paragraph separators; ordinary script joiners U+200C/U+200D retained) and over-limit sources refuse rather than truncate. Limits: 32 KiB raw source, 1–12 slides, title ≤60 UTF-16 units, ≤6 body lines of ≤72 units per slide including blank lines, ≤512 KiB generated package.

Original fixed 16:9 simple editable title/body text boxes, 26-point title and 18-point body, ordinary wrapping and fixed geometry, blank master/layout/theme. No copied template, images, hyperlinks, active objects, macros, notes pages, user document metadata or rich/semantic formatting. Text preview is **not a rendered slide**: it lists every exact stored slide/title/body paragraph, source marker/BOM/ending and byte hashes, with quotes exposing blank/leading/trailing spaces. Actual presentation apps and installed fonts may differ. The local generated output was independently opened as editable paragraphs with python-pptx and genuine installed LibreOffice-rendered synthetic English/Tamil/CJK maximum-width fixtures were checked visually/geometrically; no Microsoft Office or physical-device typography guarantee. See [PresentationML structure](https://learn.microsoft.com/en-us/office/open-xml/presentation/structure-of-a-presentationml-document) and [ECMA-376](https://ecma-international.org/publications-and-standards/standards/ecma-376/).

One dedicated exact same-origin licensed immutable bundle combines the unchanged pinned PPTX reader/SAX 2.0.1 and native fixed stored ZIP32 writer; the existing reader re-parses only a copy of its own generated package and verifies every exact slide/shape/paragraph. Browser separately reconstructs the complete outline including marker/BOM/line endings and checks the original byte SHA, output SHA and original source read. Source file, owner/session/generation/thread/view/draft/attachment membership and digest checked before showing review and each explicit **Download PPTX**, with bounded 10-second reads/digests/session checks, 20-second worker deadline. Cancel/visibility/stale context retires worker/Blob and review. Source and draft unchanged; no raw file upload, automatic send, Space save, paid fallback, dependency/model download or upstream request. A current signed-in app session check still requires app connectivity; hosted offline authorization is not claimed. Pending separate task target blocks local commands and file entry while queued/running/paused; another ordinary private chat remains usable; terminal target resumes. No guest/Temporary/Dot/TOD/project/shared conversation. A selected shared text provider in an ordinary private chat is not used or charged. Tests: `tests/test_outline_pptx_device.py`, `tests/browser_outline_pptx_device.py`, existing task/shared integration; actual Chromium/WebKit viewport coverage with independent ZIP/XML/python-pptx and account/source refusal; physical mobile validation separate.

### Private exact duplicate-row removal (on device)

In ordinary signed-in General chat choose one genuine local CSV or TSV and enter `Remove duplicate rows from this CSV` / `Remove duplicate rows from this TSV` or `இந்த csv கோப்பில் உள்ள ஒரே மாதிரியான வரிசைகளை நீக்கு` (TSV analogous). Exact typed commands auto-open local review without a model/key/mode. Missing source opens a picker, selected-file malformed explicit near-matches and wrong/multiple/unsupported sources refuse without upload. Ordinary questions such as “How do I remove duplicates?” and deliberate semantic/provider/web workflows remain separate. This is **only exact full ordered row equality**, not broad AI cleaning, selected-key matching, normalization, case/whitespace trimming, date/numeric inference, imputation or deletion of missing values. First equal row retained in source order; header not deduplicated. Cell strings, leading zeros, whitespace, quotes, Unicode, multiline, explicit empty strings and all retained values preserved. Even zero duplicates and safely parsed header-only tables yield a reviewed canonical copy, not a mutation of the original.

One closed exact immutable worker uses unchanged pinned Papa Parse 5.7.2 MIT license and existing strict lexical preflight. Input ≤512 KiB and current attachment cap, 0–500 data rows, ≤40 columns, ≤10,000 cells including header, 2,000 UTF-16 units per field / 160 per heading, valid UTF-8 and exact unique nonblank headings, rectangular rows, consistent LF/CRLF logical records outside quotes. Explicit quoted empty cells supported; ambiguous blank physical records and malformed/unsupported controls refused. Every original header/cell including removed rows must pass existing conservative spreadsheet formula-like significant-prefix inspection (canonical bounded signed numeric exception); no formula execution or silent escaping/normalization of literal values. Generated separate CSV/TSV is canonical UTF-8 BOM + all fields double-quoted with doubled internal quotes + CRLF records/final newline; bytes may differ from source representation, literal values remain exact. Spreadsheet import may coerce display (leading zeros/dates); import as Text for fidelity. No XLSX conversion or generalized spreadsheet formula claims.

Output and complete review each ≤1 MiB; 15-second worker deadline. Full ordered cell tuple equality, not hash-only; exact original logical record numbers (header =1), every retained source→output mapping and full removed rows with first retained source/output reference, exact empty-string counts for every column before/after. All original rows available untruncated in paginated literal review (≤10 rows per page) with source/output SHA256; bounded output reparsed using same pinned parser and all retained values verified, independent frontend full partition/order/reference/count and reconstructed canonical bytes/size checks, integrity hash. Full review overflow refuses, not partial. Literal quoted values safely text-rendered, no active HTML/formulas. Same source identity/member/digest, owner/session/thread/view/draft/pending fences checked after async read/hash/worker and before visible review, and re-read source+rehash output+final fresh authenticated session before explicit download. Cancel/visibility/scope changes retire worker/read/Blob/review. No guest, Temporary, Dot/TOD, shared conversation, saved source, upload, model/provider, auto-send or Space creation. Shared provider selected in ordinary private chat not used. No claim fully disconnected hosted auth or physical phone QA. Tests `tests/test_table_dedup_device.py`, `tests/browser_table_dedup_device.py`, retained task/shared actual integration.

### Private literal document search with exact source citations (on device)

In ordinary signed-in General chat select one genuine local UTF-8 TXT/Markdown, supported DOCX, or supported complete selectable-text PDF and enter `Find "cancellation fee" in this document` or `இந்த ஆவணத்தில் "தமிழ்" என்பதைத் தேடு`. The narrow English/Tamil exact commands use a private local recipient without a ready model/key/mode selection. If no source is selected, a local picker opens. Explicit malformed/compound local search commands or unsupported/mixed source choices fail closed without sending; ordinary deliberate provider-backed semantic document Q&A, existing extraction/edit/compare/generation and web questions remain separate. Old DOC, macro-enabled DOCM and other unsupported formats are refused. PDF support is selectable-text only; image/scanned text OCR and visual/semantic PDF understanding are not supported.

Case-sensitive literal query 1–160 UTF-16 units inside ASCII double quotes (no embedded ASCII quote, invalid Unicode, query line breaks/control characters). No regex, escaping grammar, case folding, normalization, translation, stemming, ranked retrieval, embeddings or semantic answer. Search each supported stored record independently; non-overlapping substring matches in source record order. No match crosses separate TXT logical lines, DOCX body/cell paragraphs or physical PDF pages. Word split text runs within one stored paragraph are joined by the existing exact reader; not visual pages, layout, OCR, field evaluation, headers, hidden/revised or complex unsupported content.

Complete supported corpus validated before displaying any result, even zero matches: TXT/MD ≤256 KiB raw, 100,000 UTF-16 source units, ≤1,000 logical lines of 4,096 units each, existing strict UTF-8/one starting BOM disclosure, LF/CRLF consistency and unsupported control/tab-budget checks, terminal blank logical line preserved. Readable content required. DOCX follows unchanged strict reader ≤2 MiB raw, existing typed/checked package members and expanded limits, ≤1,000 stored body/cell paragraphs, ≤2,000 simple table cells, ≤100,000 retained UTF-16 text units / 256 KiB UTF-8 text. Unsupported or encrypted/malformed/late invalid content returns **no partial citation result**, not false zero. All exact matches counted, show only first 50 with total versus shown count. Each citation names exact original source filename + full SHA-256 and 1-based logical line, stored Word body-block/body-paragraph/table/row/column/cell-paragraph address, or physical PDF page index; record-relative 0-based UTF-16 half-open offsets, excerpt up to 100 units context on each side without splitting a surrogate pair. Record positions are stored order, not page numbers or inferred document meaning. Literal source snippets are safely text-rendered, escaped controls and matched phrase highlighting; document-supplied apparent citations/links/markup never execute or become trusted citation metadata.

The TXT/Markdown/DOCX closed exact immutable same-origin search worker combines the unchanged pinned DOCX reader and SAX 2.0.1 Blue Oak license; no new model/dependency/network/index/cache/history/storage. Worker completes validation and literal scan with 15-second deadline, returns only bounded first-match snippets and complete corpus/count metadata, not the complete extracted document. Original file identity/member/SHA, owner/session/generation/thread/view/draft are checked before reveal including zero, with bounded 10-second source read/digest/current session verification and final exact source reread. Cancel/scope change retires worker, source buffer and review. No automatic Add, send, download, saved Space file or server upload. Signed-in current session requires the app connection, no fully disconnected hosted authorization claim. Same-target queued/running/paused task denies; other ordinary private chat and terminal target remain usable. No guest/Temporary/Dot/TOD/project/shared conversation. Selected shared text provider is not a participant. Evidence: `tests/test_document_search_device.py`, `tests/browser_document_search_device.py`, existing task/shared integration. Native browser viewport tests are not physical-device certification.

#### Complete selectable-text PDF page citations

The same exact quoted literal-search commands accept one local PDF ≤5 MiB **and the existing attachment limit**, with the **entire document** 1–20 physical pages. The separate immutable hash-pinned PDF controller uses the identical old PDF.js 6.5.438 Apache-2.0 package, exact resource bundle with its included license notices, and existing old extraction parser invocation/options, geometry, encryption/permissions, text-item filtering and bounds. It reads each physical page once in sequential order, checks the returned physical page index, consumes its complete `streamTextContent`, and keeps page text separate. No new parser, rendering, script/actions, OCR, form evaluation, document networking or full flattened copy. Existing original range extraction, preview and export routes unchanged.

The old ≤16,000 UTF-16 extraction limit still includes every reserved synthetic `[Page n]` label and no-selectable-text placeholder budget, although neither synthetic text can match. Existing 100,000 item, 512 resource-read and 8 MiB cumulative resource-read limits, fixed resource-pack integrity and 20-second controller deadline retained. Any truncation, incomplete extraction, unsupported/malformed/encrypted input or exceeded limit refuses the **whole** search without partial citations or false zero. Fully image-only/no selectable text explicitly refuses; mixed PDFs display the exact physical page numbers without selectable text that were not searched, along with coverage and searched text units. Text on an actual page that resembles a fake citation remains literal text, not metadata. Match offsets are into that page's reconstructed extracted selectable text, not printed labels, visual reading order, rendered layout, hidden text detection or source byte offsets. The existing text parser's own filtering/normalization applies; no claim of perfect text extraction, arbitrary PDF safety or hard process heap bound.

First 50 literal matches with complete count; exact query/size/hash, page coverage, old synthetic budget accounting and hit schema checked before displaying, same final local source re-read/hash and fresh current session/owner/thread/draft/pending fences including zero, no hidden upload or provider. PDF parser assets are fixed same-origin only, loaded on explicit request and shared with the prior safe text-only reader. No saved source/Space expansion. Tests `tests/test_pdf_literal_search.py` (byte-equivalence, controller protocol doubles, schema and static policy), `tests/browser_pdf_literal_search.py` (actual pinned PDF.js with generated benign PDF and normal UI). Mobile-width browser test is not physical phone QA.

### Private Word version comparison (on device)

In General chat, **Add files and more → Compare files on device** accepts an Original and a Revised supported DOCX, or the existing two TXT/MD selection. For two selected DOCX files, use **Compare these two Word documents** / **இந்த இரண்டு Word கோப்புகளை ஒப்பிடு** (the exact generic Compare these two files command also works); in Space, explicitly open Compare files on device on the saved Word file and select another saved or local DOCX. Swap the sources if needed. Review exact stored-content differences side by side, then download a literal TXT or structured JSON report. Both originals, existing draft and all attachments remain unchanged; no automatic send, merge or edit. Ordinary deliberate model-backed Q&A is separate. An exact local comparison command with an incompatible selection (including mixed types, PDF, older DOC/DOCM) is refused without uploading, as are unsupported Word contents when reviewed.

This is **not a visual Word redline, formatting/metadata comparison, page order, OCR, or semantic analysis.** It reuses the exact existing private DOCX main-body worker and its narrow format/refusal rules, including rejection of hidden/revised/protected, linked, embedded, complex or unsupported contents, then the unchanged line-comparison worker. One worker is active at a time. Main-body paragraphs, table start/end and row/column cell boundaries, and cell paragraphs become typed canonical JSON-array records, one record per LF-terminated line. Blank paragraphs and significant whitespace/tab/line-break strings remain exact after the supported XML extraction; there is no trim/case/Unicode normalization. The deterministic longest common subsequence matches exact typed records, not visual lines or semantic edits; ties remove first, repeated/moved records can align differently, structural table markers count as records, and changed records are removal + addition. A formatting-only change can leave all stored records unchanged; source SHA-256 and size are reported separately from canonical SHA-256/size. TXT quotes literal paragraph strings and labels structural records; JSON preserves the exact typed records and original/revised record indices, including escaped direction controls.

Each native DOCX worker retains all existing package checks and limits (2 MiB raw per source, 8 MiB expanded and 15-second extraction deadline), used sequentially. The comparison additionally requires at most 512 KiB of encoded records, 1,500 records and 4,096 encoded UTF-16 code units per record, per source; the bounded exact comparison deadline is 10 seconds. The 3 MiB limit applies per complete report, and review renders at most 100 operation rows at a time. The existing text/Markdown worker, BOM/line-ending/final-newline semantics and TXT/MD reports are unchanged.

No extra dependency, model, API key, CDN, or local document upload. Saved sources use a separate Word-only atomic paired owner-scoped read with metadata/name/size/digest/lock/trash/pending/orphan validation before review and again before every export; no partial pair, no raw local bytes ever transmitted. Hosted storage/attachment caps may be lower than the manual local chooser. Stale selection/account/thread/view/Temporary transitions stop and retire the review. After both verified public worker assets are loaded, local warm-offline review/export is supported; saved-source revalidation needs app connectivity. Browser API support varies; mobile-size Chromium/WebKit tests do not establish physical phone performance.



### Private exact CSV/TSV filter, sort, select, rename and calculated column family

In ordinary signed-in General chat, choose one local CSV/TSV and type one exact command, e.g. `Keep rows where "Department" equals "Sales" in this CSV`, `Keep rows where "Email" is empty in this TSV`, `Sort this CSV by "Amount" ascending as number`, `Keep columns "ID", "Name" in this CSV`, `Rename column "Old" to "New" in this CSV`, or `Add calculated column "Net" as "Income" minus "Expense" in this CSV`. Exact Tamil wrappers are supported too. Private literal transformation review opens automatically without a model/key/extra tool mode; a missing source opens the local picker only. Full original/output row and column mappings, exact literal values, counts and SHA-256 verified; explicit download creates a separate canonical copy. One new calculated column may add or subtract two strict exact numeric columns, preserving all original strings; no spreadsheet formula engine, upload, model, inferred cleaning, XLSX transform, auto-send or overwrite. [Exact commands, limits, privacy and actual verification](docs/TABLE_TRANSFORM.md).

### Private local ZIP packaging (generated-only)

In an ordinary signed-in General chat, type `Create a ZIP from these files` (or `Zip these files`), or Tamil `இந்த கோப்புகளை ஒரே ZIP ஆக உருவாக்கு`. Select genuine local files in the existing composer (up to its unchanged five-file limit), or send the exact command without attachments to open the dedicated 2–8-file private picker. No model, key, extra tool mode, automatic upload or send. Review the exact original member names in selected order, sizes, CRC32, SHA-256, total and ZIP hash, then explicitly **Download ZIP** creates a separate `local-files.zip`. Original files and draft remain unchanged.

Each file ≤4 MiB, total original bytes ≤8 MiB, 2–8 distinct files; only TXT, MD, CSV, TSV, PDF, PNG, JPG/JPEG, WebP, DOCX, XLSX and PPTX extensions (case-insensitive). Zero-byte files allowed in the private picker, opaque content untouched. Conservative flat portable ASCII basenames ≤96 characters, starting with a letter/number; letters/numbers/spaces/underscore/hyphen/dot only, no consecutive dots or trailing dot/space, hidden/path or reserved Windows device names, duplicate names ignoring case, directory-relative paths or archive/executable/extensionless names. No silent renaming. Standard stored ZIP32 (no compression/password/encryption, no extra fields/comments/directories, no imported timestamps or permission/symlink metadata; neutral 1980-01-01 date). Output bytes ≤8 MiB plus 2,166 bytes fixed bounded records. Extension checks do not establish content validity: member bytes are copied exactly, not opened, interpreted, scanned or sanitized; do not open untrusted files. No arbitrary ZIP extraction or repair.

One independently integrity-pinned same-origin classic worker with no scripts/subworkers/connects or external dependencies, fixed standard local/central/EOCD records and own generated-only archival reread, CRC and SHA-256 for every member plus direct source-byte comparison. The browser independently reconstructs exact member record layout and checks CRC/SHA on each output member against actual source digests, with bounded original reread/session checks before any visible review and explicit download. Each worker operation is limited to 15 seconds; source and main verification phases use 10-second per-operation / 20-second aggregate deadlines. Source/selection/draft/owner/session/thread/view/generation/pending status are fenced; cancellation, hidden/scope changes terminate worker/read and revoke object URLs. Signed-in current session check requires the app connection (local loopback works); no hosted offline auth or physical device guarantee. Format reference: [PKWARE ZIP APPNOTE, established file record layout](https://pkware.cachefly.net/webdocs/casestudies/APPNOTE.TXT), §§4.3.7, 4.3.12, 4.3.16. Tests: `tests/test_zip_device.py` independent Python stdlib ZIP/CRC/struct oracle and actual worker/main checks; `tests/browser_zip_device.py` actual desktop/mobile-size Chromium/WebKit downloads, source/worker/account/pending integrity and no hidden attachment path.

### Private local TOD calculator call (bounded pilot)

On the signed-in trusted loopback workspace only, the existing browser publisher voice installer and retained English/Tamil TinyASR selection offer a separate explicitly consented calculator-only foreground call. Final recognized text invokes supported exact city time/date or linear/quadratic algebra automatically in the same call; actual completed pairs are saved privately, with text results and no audio reply, provider, automatic task or model recap. No hidden pack installation or general speech/semantic-quality claim. Ordinary voice remains a separate choice. [Workflow and limits](docs/LOCAL_TOD_CALCULATOR.md).
