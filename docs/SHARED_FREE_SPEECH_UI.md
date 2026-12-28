# Shared hosted speech — one reviewed turn, default off

This owner-allowlisted pilot is a **different** mode from the continuous TOD call,
local Whisper dictation, and existing explicit personal API settings. It is not
available by default and does not guarantee a provider free allocation. Actual
operator configuration, approved owner sign-in, verified HTTPS/current workspace
context, durable storage, fixed provider caps, and the existing no-spend gates
remain mandatory. No account, provider setting, secret, or deployment is changed
by this implementation.

- When the backend is configured, TOD More offers **Shared voice (one reviewed
  turn)**. Sky Dive expanded tools offers **Shared speech — review draft**.
  Neither entry appears when the configured hint is off. Eligibility is checked
  through the authenticated same-origin empty POST /api/shared-free-voice/status
  only after the user accepts the recording consent. This endpoint verifies
  authorization and storage configuration, never contacts a provider or reserves
  budget, and never implies a remaining quota or successful inference.
- Consent precedes any feature network request or microphone start. Recording
  is bounded locally to 60 seconds for TOD and 20 for Sky Dive; reaching the
  cap stops the microphone but does not upload. Only Stop & transcribe sends
  final canonical audio, with a unique request ID and explicit consent.
- For TOD the transcript is editable; a new explicit consent is required to send
  at most one reviewed 500-character text message. It receives no conversation,
  attachments, tools, memory, or recap; the result is ephemeral. No call timer,
  persistent transcript, continuous VAD, or automatic repeat is implied.
- For Sky Dive Copy reviewed draft inserts the edited transcript into the
  existing input. It does not submit or execute any command, request a screen
  or companion, or bypass the normal action review.
- Eligible short English/Arabic replies have an independently consented shared
  speech-clip control. The audio never autoplays. Other languages, including
  Tamil, remain text or explicit browser voices with a matching language and
  positive localService flag. No remote browser voice substitution.
- Cancel, Close, navigation/visibility, call/assistant and provider changes,
  Sky Dive hide/minimize/Stop, and changed account context invalidate the turn,
  release audio, stop playback, and abort in-flight work. An authorized same
  session may issue a best-effort cancel. A new account is not sent a cancel
  belonging to the old account. No late result can update another turn or draft;
  data already dispatched cannot be unsent. There is no silent retry or fallback.

The real-device checks, operator-approved live provider tests, provider quota/free
verification, and full persistent no-key TOD call (#20/#21/#29 in the original
audit) are still open. A one-reviewed-turn fixture is not evidence of continuous
call or native desktop parity.


## Normal and TOD composer dictation (reviewed owner path)

The existing local live-transcription preference is now honored when starting
server-local dictation in either composer. The waveform/label explicitly shows
live on/off, pending preview and final processing; a local no-words response
does not pretend that microphone permission failed or invent recognized text.
The original typed draft remains editable, and no transcription auto-sends a
chat message.

When the existing guarded owner speech configuration is present, clicking
Dictate checks the same current verified owner's inference-free status before
offering **shared Groq Whisper**. Approval is per recording, before microphone
access, and states whether one short live clip (at most 6 seconds) and one full
final recording (at most 60 seconds) may be sent. Both the sample and consent-
anchored wall cap release microphone access without uploading; the user must
still choose Stop, or the held recording is auto-discarded. Declining chooses only the
explicitly disclosed existing server-local mode if available. Once shared is
chosen, there is no automatic local/remote/paid fallback, no re-enabling the
legacy anonymous workspace speech gate, no broader cohort or new configuration.
The owner speech ledger remains 2 attempts/hour and 6/day across speech
features; global audio limits also apply. One preview plus one final may consume
both owner attempts; capacity can end sooner. No claim of streaming word-level
or unlimited recognition. Stop immediately ends capture and waits only for a
bounded already-dispatched preview before the single bounded final; Cancel
aborts, requests exact same-session cancellation where possible, and discards.
An authenticated empty owner status recheck before publication, including a
partial draft after a final error, protects against an actual replacement login
cookie. Local/legacy signed-in recognized text also rechecks its current cookie
before display. Unconfirmed eligibility clears the prior
recording/draft rather than publishing it in a changed session. The full final
replaces provisional text without duplication; if final fails, only a genuine
earlier recognized partial may be reviewed separately, never manufactured text.
The owner route leaves no completed audio recording in tab history. No live
provider, actual microphone, physical device or Render quality test is implied.

Before login, an explicit **Start with live draft** choice in the existing
permission pane authorizes that tab's live clips before recording, or ordinary
Stop-only mode remains available. No automatic live audio upload before
approval. A recording uses at most two guest preview attempts so that the
reviewed shared 3/minute STT window is not intentionally exhausted by four
drafts; other users may still consume capacity. Stop releases capture then
waits only for the bounded in-flight preview before final; limits/failure
preserve typed text and make genuine earlier partial text separately available.
Before-login Voice conversation remains a separate foreground final-turn mode.
No changes to public speech enablement or provider quota limits.
