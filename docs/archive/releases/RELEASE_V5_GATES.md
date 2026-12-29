# V5 hosted rollout gates (nonsecret settings only)

> Historical record, retained for provenance. For current behavior and verified release boundaries, see [the current verification guide](../../VERIFICATION.md).

Do not enable any public provider capability until exact source review, CI and
existing Free service health pass. Existing exact HTTPS origin, native
verified-email registry, durable storage and owner allowlists stay unchanged.
Before-login is preview-only by construction of UnifiedEntry; no configuration
flag enables anonymous provider/file/mic access. Local account workflow remains
separate, loopback-only.

## Reviewed verified personal account

Set each additional group to `1` only after its independent review:
- `OXYGEN_HOSTED_VERIFIED_TEXT_BYOK` and `OXYGEN_HOSTED_VERIFIED_TEXT_BYOK_REVIEWED`
- `OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK` and `OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK_REVIEWED`
- `OXYGEN_HOSTED_AUDIO_BYOK` and `OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED`
- `CHATTPG_PUBLIC_GEMINI_CONTEXT_REVIEWED`, `CHATTPG_PUBLIC_TYPED_CONTEXT_REVIEWED`
- `CHATTPG_PUBLIC_LOCAL_IMAGE_TOOLS_REVIEWED`, `CHATTPG_PUBLIC_LOCAL_TABLE_TOOLS_REVIEWED`

These tools use the user's separately consented own key only for supported
provider operations; private file conversion requires no model key and is not
AI image generation. All independently reviewed context/file gates default off.
Own keys may have their own provider billing, quota and language restrictions;
no automatic paid/alternate-provider fallback. AgentRouter remains attested
promotional-credit typed-only, and the app cannot independently verify credits.

## Dedicated shared Free Groq visitor demo (no personal key required)

Keep previously reviewed existing owner pilot/allowlist:
`OXYGEN_SHARED_FREE_TEXT_PILOT`, `OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS`,
`OXYGEN_GROQ_FREE_PLAN_REVIEWED`, `OXYGEN_GROQ_NO_SPEND_CONFIRMED`.
The last two are explicit operator attestations, not a provider billing check.

Set all new public demo gates to `1` only after actual existing credential is
confirmed to belong to the dedicated, reviewed Free/no-card/no-spend shared
Groq pool:
- `OXYGEN_HOSTED_SHARED_DEMO`, `OXYGEN_HOSTED_SHARED_DEMO_REVIEWED`
- `OXYGEN_GENERAL_FREE_TEXT_PILOT`, `OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED`
- `OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED`

Compatible shared speech separately requires existing
`OXYGEN_SHARED_FREE_SPEECH_PILOT`, `OXYGEN_GROQ_SPEECH_LIMITS_REVIEWED` and:
- `OXYGEN_PUBLIC_GROQ_SPEECH_DEMO`, `OXYGEN_PUBLIC_GROQ_SPEECH_DEMO_REVIEWED`
- `OXYGEN_PUBLIC_GROQ_SPEECH_KEY_DEDICATED`

Shared TOD additionally requires existing `OXYGEN_SHARED_TOD_CALL_PILOT` and:
- `OXYGEN_PUBLIC_GROQ_CALL_DEMO`, `OXYGEN_PUBLIC_GROQ_CALL_DEMO_REVIEWED`
- optional explicit Groq spoken-reply mode: `OXYGEN_PUBLIC_GROQ_CALL_TTS_REVIEWED`

All are default-off absent an explicit reviewed flag. No new credential, paid
hosting, paid model, provider fallback, shared personal key or anonymous
provider access is implied. User has confirmed prior Groq account Free/no-card
and authorized existing operator demo credential; actual current backing token's
account identity remains independently unverified. Do not assert that a flag
proves actual provider quota or model availability. See PUBLIC_GROQ_DEMO.md for
atomic shared/public reservation limits; app counts are not provider balance.

## Other gates

Source tools use separate Online research consent, fixed reviewed sources,
no added key, process-local bounded daily/minute counters and cache. Offline-ready
sets `CHATTPG_OFFLINE_RESEARCH=1` locally. Do not set it on hosted if the
reviewed online sources are meant to be available. No actual live SportScore
feed is claimed without successful endpoint verification.

Do not enable `OXYGEN_HOSTED_SHARED_IMAGE_DEMO` or
`OXYGEN_HOSTED_SHARED_IMAGE_DEMO_REVIEWED`. Leave existing separately reviewed
owner Cloudflare image configuration and exact allowlist unchanged. Private
raster conversion is not public AI image generation.
