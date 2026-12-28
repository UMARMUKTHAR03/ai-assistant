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
