# ChatTPG architecture

[Main README](../README.md) · [Deployment](DEPLOYMENT.md) · [Local runtime](LOCAL_RUNTIME.md) · [Security and limits](KNOWN_LIMITATIONS.md)

ChatTPG has two entry paths: a unified HTTPS hosted service and a separate loopback-local account app. It is independently branded and does not call a proprietary assistant backend. The hosted build uses Node 22 to assemble the public UI and bundle the Firebase client, then serves assets and API requests via Python. The native local account launcher does not require Node for normal app use.

## Request and data flow

```mermaid
sequenceDiagram
  participant Browser as ChatTPG web UI
  participant Server as Python app
  participant Identity as Firebase/session registry
  participant State as Owner workspace
  participant Router as Selected model or tool

  Browser->>Server: session and workspace route
  Server->>Identity: verify current account/session
  Identity-->>Server: authorized session
  Server->>State: load owner-scoped history/settings
  State-->>Browser: workspace data
  Browser->>Server: reviewed send + current route/revision
  Server->>Identity: revalidate authorization
  Server->>Router: bounded selected request
  Router-->>Server: stream/result or honest unavailable
  Server->>State: commit allowed result
  Server-->>Browser: response/state update
```

A normal shared demo turn uses a separate durable quota and current-text-only dispatch. BYOK sends only the selected provider's permitted request and context; it does not borrow shared quota or silently fall back. Guest operations have distinct feature gates. Research, image, file and voice capabilities have separate permission and resource checks.

### Hosted runtime

- `backend/unified_runtime.py` checks build/runtime feature alignment and installs `UnifiedEntry` for the canonical configured origin. Public guest HTML is no-store, exact content-hashed CSS/JS may be immutable, private/API responses are no-store and account data never appears in the sitemap.
- `guest/public-text-backend/` contains fixed external provider adapters. The guarded shared text and speech routes reserve quotas before provider dispatch. Shared demos do not distribute their operator key. A failed attempt can consume a reservation.
- Firebase sign-in uses an official identity flow, followed by server-side verification, registry association, exact session checks and explicit identity boundaries. The QR route uses a short-lived ticket, separate approval and one-time exchange. Hosted legacy password login is blocked; local account login has its own independent path.
- `backend/storage.py` routes the configured registry and recognized owner databases to reviewed durable libSQL slots. Local SQLite is the alternative; Render's service filesystem itself is ephemeral. Account text and files require secure storage/backups. Durable uploads are capped at 1 MiB per file (local signed-in uploads: 25 MiB).
- `Dockerfile.render` packages an optional constrained embedded SmolLM2 CPU model, Whisper Tiny and local speech. The default image is not a promise of equivalent hosted language quality or enabled capabilities. The reviewed shared Groq and BYOK routes are independent of it.

### Account and tool boundaries

| Module | Responsibility |
| --- | --- |
| `app.py`, `backend/accounts.py` | HTTP framing, bounded hosted ingress, cookies, same-origin policy, authenticated workspace dispatch |
| `backend/assistant_state.py`, `backend/conversations.py`, `backend/projects.py` | Account timelines, request IDs, saved projects, temporary chat and history |
| `backend/providers.py`, `backend/personal_audio.py` | Session-held provider credentials and exact connection revision, catalog discovery, explicit modality routing |
| `backend/model.py`, `backend/transcribe.py`, `backend/tts_engine.py` | Embedded/local/selected inference, isolated transcription, selected speech output |
| `backend/shared_free_budget.py`, `backend/general_free_text.py`, `backend/shared_free_speech.py`, `backend/shared_tod_call.py` | Separate bounded shared-demo quotas, speech and call lifecycle |
| `backend/workspace_api.py`, `backend/attachments.py`, `backend/files_gen.py` | Private Space and document processing, reviewed file output, limited coding/editor routes |
| `backend/research.py`, `backend/scheduler.py` | Source retrieval, active-server scheduling, reminders, local excerpts and monitoring |
| `backend/browser_agent.py`, `web/js/skydive.js`, `web/js/sky-companion.js` | Restricted browser and reviewed local-action scopes; no full embedded hosted control |

No general shell, arbitrary code execution, email mailbox, or native mobile agent is provided. Hosted Coding Ask is disabled rather than silently sending code to a host-model adapter; the editor and isolated JavaScript worker remain available. Hosted scheduled research returns source results without automatic model synthesis; summary mode uses bounded private TOD excerpts. Repeating hosted network schedules require at least 15 minutes, including legacy paused tasks.

## Voice and TOD lifecycle

AudioWorklet/browser recording captures bounded mono audio. Dictation may show interim text; final Stop returns editable text, not an automatic command. Call input, text inference and spoken output are distinct stages.

An ordinary or shared TOD call can keep the **same call** listening and replying across workspace views and browser-tab visibility when the person selects the disclosed continuation choice and the initial foreground microphone grant succeeds. With continuation off, leaving TOD pauses audio; returning can resume the same authorized session. Capture is not started solely by navigation. Camera/screen sharing stops on leaving the foreground. Mute, End and session expiry/replacement retire capture; normal hosted chat calls terminate on leaving their foreground view. Active, muted, paused and unavailable states are surfaced in the HUD. Background OS/browser permission and physical device behavior still matter; closing or reloading the call document is not a durable live connection.

Shared call context is bounded and separate from normal chat history. At End, validated completed text is written to the private originating history. Raw recordings are not persisted as call artifacts. Shared call caps and speech routing are detailed in [TOD call pilot](SHARED_TOD_CALL_PILOT.md).

## Local runtime

```mermaid
flowchart LR
    U["Browser on loopback"] --> S["Python app"]
    S --> D[("SQLite owner workspaces")]
    S --> O["Ollama installed Qwen3"]
    S --> W["Whisper installed weights"]
    S --> V["Installed local voice"]
    S -->|"Optional deliberate network connection"| P["Personal API provider"]
```

The launcher prepares a virtual environment, local weights and a dedicated loopback Ollama process with cloud disabled. The prepared no-downloads mode cannot install absent models or dependencies. Offline mode requires local voices and no selected remote tools; it is not an OS firewall. Native Windows companion is a separate explicitly reviewed extension/helper, with narrowly scoped supported document actions, not a system-wide agent. See [local guide](LOCAL_RUNTIME.md) and [companion scope](SKYDIVE-WINDOWS-COMPANION.md).
