# Bounded public Groq free text pilot

No personal API key is required for this temporary text-only panel. It is
not an authorization to use owner shared voice, direct shared owner chat,
TOD/Sky Dive, images, personal keys or other users' data.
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
registry required. No active personal provider; consent on start and each
message. Up to 500 characters, optional last two panel pairs only, no saved
history, files, tools, voice, images, search or paid fallback. Ten-minute panel
with up to six attempts; visitor daily caps can end it earlier. One live
visitor provider turn globally. Every public attempt reserves both the existing
24/rolling-day shared ledger and distinct public 8/rolling-day reserve, atomically
before provider call. Visitor limits: global two/minute, two/hour per peer,
four/day and two/hour per account; existing overall shared rate and peer/account
caps additionally apply. No refunds/retries; fail closed on ledger uncertainty.
Counts show app reservations, not actual remaining provider quota.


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
