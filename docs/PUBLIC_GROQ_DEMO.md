# Bounded public Groq free text pilot

No personal API key is required for the ordinary Qwen text demo in the main composer. Its text grant is not authorization to use owner shared voice, owner-only chat, images, personal keys or other users' data. The legacy temporary text panel remains compatible but is no longer the normal model picker route.
Separately reviewed visitor speech/call allowances are described below. It must remain off
until the operator verifies the existing shared Groq backing credential is
dedicated to the reviewed free/no-spend pool (not an owner's personal key),
the fixed model and provider plan remain eligible, and durable registry
storage is healthy. Do not reveal the credential or make an inference just
to verify configuration. If these conditions cannot be confirmed, leave
the public demo disabled.

In addition to the existing owner pilot and reviewed Groq Free/no-spend
flags, require all of OXYGEN_HOSTED_SHARED_DEMO,
OXYGEN_HOSTED_SHARED_DEMO_REVIEWED, OXYGEN_GENERAL_FREE_TEXT_PILOT,
OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED, and
OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED=1. No deployment defaults are changed.
The dedicated flag is an operator attestation, not provider-account proof.

Exact verified native session, same HTTPS origin and durable current account
registry required. The main model picker defaults a keyless eligible account
to the one reviewed fixed Qwen model. The composer visibly explains that Send
shares only the current typed message (up to 500 characters) with Groq; saved
conversation history remains in the user's workspace and is not dispatched.
No quotes, files, project, Temporary, TOD text, Study, Plan, tools, memory or
web data are included. An explicit shared turn uses `sharedDemoCurrentTurn:true`;
if its eligibility or revision expires, it never falls back to another model.
A personal key may remain in that login's existing in-memory connection,
but switching to shared mode is an explicit, tab-scoped selection bound to the
exact account/revision. Switching back to an own-key model is explicit and
can use the same retained connection; no new key is sent to Groq. Recognizable
credentials and exact retained chat/audio keys are refused. No additional
key retention lifetime or persistence is introduced. A missing/stale status,
registry, revision or quota proof blocks sharing; reload preserves the shared
selection in the same tab rather than silently selecting another provider.

One live visitor provider turn globally. Every public attempt reserves both the
existing 24/rolling-day shared ledger and distinct public 8/rolling-day reserve,
atomically before provider call. Visitor limits: global two/minute, two/hour
per peer, four/day and two/hour per account; existing overall shared rate and
peer/account caps additionally apply. No refunds/retries; fail closed on ledger
uncertainty. A single effective app-attempt count is displayed, not actual
remaining upstream quota. Existing owner allowance remains independently
restricted to its allowlist. The legacy panel remains separately bounded and
uses the same ledger, requires no active personal connection, and still has
its 10-minute/six-attempt limit and per-message consent.

Shared text mode never dispatches an own-key STT/TTS or visual request.
Currently dedicated shared mic/TOD paths are available only without retained
personal chat/audio connections and after their own explicit consent and
quota checks. Normal chat calls and enhanced live dictation are separate
follow-up work, not claimed by this change. Select an own-key model explicitly
to use its compatible speech setup; no automatic alternate provider.

### Ordinary chat: check app quota without a model request

Current app-owned reservation snapshots distinguish available, temporary rolling-window
cooldown, daily app limit, unknown ledger, and unavailable sign-in. A displayed
next app window is a ledger timestamp, not a live countdown, provider status,
or guarantee that Groq will reply. A new eligible short ordinary shared-text
send checks this advisory state before recipient consent; the draft is retained
and **Recheck availability** is explicit. A selected supported on-device action
or exact calculator follows its existing separate route.

Recheck makes a bounded authenticated read-only status request and a final
same-session/connection/native eligibility confirmation, with a final durable
native identity check for positive evidence. The action belongs only to the
same held ordinary draft; editing, changing source, or switching conversation
retires it rather than bothering a separate local calculator/file workflow.
It neither reserves
quota nor discovers, selects, switches or requests a model. No polling, automatic
retry/send, billing change or fallback. It refreshes only the separate advisory
capacity, not the existing shared connection readiness or audio settings. If
the workspace originally had no verified shared connection, even a subsequently
available app window requires the existing explicit model/workspace refresh
before sending. An old failed ordinary card remains held without attaching a
quota action to a different draft. If an inline edit is refused by capacity,
the old card and edit remain until a replacement is actually admitted; the
unsent edited text can be explicitly recovered through the existing bounded
same-session/thread browser recovery without reusing or changing the old
send receipt. For first-draft original-ID retry, the held edit is secured
before dispatch and moved only after confirming the exact saved conversation.
If its destination cannot be confirmed, the committed original is not
retried; the held edit stays hidden from unrelated new drafts and is eligible
for manual recovery only in its exact authenticated saved conversation.
A different request cannot promote that generic New Chat while its earlier
held edit is unresolved, including a typed local calculator. The user may
explicitly recover or discard the edit, or resubmit its exact live failed
card as a new receipt. Existing private file review/download and other
conversations do not inherit this promotion hold. In a live page, a known
same-session generic held receipt stays protected during a temporary
browser-storage read denial, using only its bounded ID/expiry metadata,
not another copy of the edit. Unknown storage alone is not a new
ordinary-chat restriction.
Any actual send has its original authorization, recipient
consent and durable quota check; availability can change in between. Unsupported
scopes, retained personal keys, files, quotes, Temporary, Study, TOD and
Sky Dive keep their existing separate permissions and behavior.

## Separate visitor speech and TOD call gates

After the reviewed text demo is eligible, visitor direct dictation, reviewed
speech and the existing speech-backed Sky Dive action review may be enabled
only with all of OXYGEN_PUBLIC_GROQ_SPEECH_DEMO,
OXYGEN_PUBLIC_GROQ_SPEECH_DEMO_REVIEWED and
OXYGEN_PUBLIC_GROQ_SPEECH_KEY_DEDICATED set to 1, plus the existing shared
speech pilot, verified Groq Free/no-spend and reviewed speech limits. Verify
the actual configured credential and fixed model quota without reading its
secret or generating a request. This is not a claim that voice has been
verified on a physical device or account.

Each visitor speech attempt atomically reserves both the existing 24-attempt
overall audio ledger and a distinct 8-attempt rolling-day public audio subset:
at most 6 STT, 2 TTS, total STT seconds 180 (90 per account), total reviewed
TTS weight 600, 4 total speech attempts per account/day, 2/hour per account,
2/minute overall. Existing overall caps also apply. One shared audio provider
worker; visitor speech submissions 8/minute per account before provider dispatch.
No audio capture starts without explicit consent. Exact native/session
authorization is checked throughout; no automatic paid or alternate provider.

TOD additionally requires OXYGEN_PUBLIC_GROQ_CALL_DEMO and
OXYGEN_PUBLIC_GROQ_CALL_DEMO_REVIEWED set to 1 plus the existing shared TOD
pilot. Only one active visitor call, three starts per account/minute, three
minutes per call and at most three nominal turns (quotas may end earlier).
Every speech/text turn uses the above public subsets; input clips are capped
at 20 seconds. Output uses the user-selected compatible device-native voice, or explicit
Groq English/Arabic mode if OXYGEN_PUBLIC_GROQ_CALL_TTS_REVIEWED=1. That
mode sends only the exact generated call reply, one time, to the reviewed
fixed supported language TTS model, reserves the same public audio ledger
again, and never switches to local or other provider if it fails. Upstream
reply script and byte constraints are checked before dispatch. No unsupported
Tamil Groq TTS claim. Visitor server local TTS remains denied. Sky Dive remains reviewed actions only, not arbitrary remote
device control. Public image access is not granted by any of these flags.
