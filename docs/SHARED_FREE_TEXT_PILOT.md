# Authenticated shared free text backend pilot (off)

This candidate deliberately does **not** switch any public hosted default, add a public/guest API key field, connect a real provider, change an account, or claim a working call/image/browser service. It adds a backend-only experiment for separately reviewed future validation. Use **synthetic fixtures only** until a confirmed provider-side free/no-spend configuration and user release decision exist.

The existing public guest has a bounded Groq text transport and quota. The existing signed-in Render Docker default is embedded SmolLM2-135M. This pilot does not replace it and does not use the generic paid OpenAI/Gemini provider path.

## Explicit operator prerequisites (none enabled by this change)

- Existing configured unified HTTPS guest service with a real fixed Groq adapter (no new credential path).
- Current verified native Firebase email sessions only, exactly matched native project/owner. A small exact owner test allowlist (maximum ten) via `OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS`.
- Explicit flags `OXYGEN_SHARED_FREE_TEXT_PILOT=1`, `OXYGEN_GROQ_FREE_PLAN_REVIEWED=1`, `OXYGEN_GROQ_NO_SPEND_CONFIRMED=1`. The last is an operator attestation, **not** an independently enforced provider billing switch. Leave off pending verified provider allocation and no-spend limit. The shared app budget is in memory and resets on restart; this cannot guarantee no provider charges.
- Exact same origin, HTTPS, current workspace-context and no existing personal provider selection.

The isolated endpoint accepts one current message (no history/attachment/memory/voice/tool/alternate URL) with explicit consent, unique request ID, and nothing else. It uses the same guest peer bucket, worker semaphore and shared text budget (24 per 24h, 4/minute and 3/hour per peer), plus a stricter owner budget (6/24h, 2/minute, 2/hour, one concurrent). A repeated accepted request ID is rejected for 24h; no cross-account stopping. Cancel terminates the pending upstream socket and returns only an honest stopped/changed error, not a partial reply. A response must be a completed, nonempty reply from the fixed model; quota/provider errors do not retry, select another provider or fall back. No request content, conversation history, credentials or partial reply are persisted by the pilot.

The API is deliberately backend-only, with no website entry point and no automatic default switch until operator/customer review. Synthetic tests mock the existing transport and test tenant, HTTPS/session gates, consent, quota, stale and replay, cancellation. Actual English/Tamil quality, real speech recognition, playback and provider free allocation remain unverified.
