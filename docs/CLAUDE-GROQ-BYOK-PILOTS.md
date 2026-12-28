# Claude and Groq typed-text BYOK pilots (OFF)

These are separate optional direct personal API connections. The default
ChatTPG hosted/guest/local model, operator Groq guest credential, sign-in and
existing DeepSeek/OpenAI/Gemini/OpenRouter connections are not replaced. Nothing
in this change enables a new provider account, pays for inference, or validates
actual provider service availability.

Official API contracts reviewed 2026-12-28:
- Claude [model catalog](https://platform.claude.com/docs/en/api/models/list),
  [Messages API](https://platform.claude.com/docs/en/api/messages/create),
  and [named SSE](https://platform.claude.com/docs/en/build-with-claude/streaming).
  Fixed Anthropic HTTPS endpoints and versioned own-key authorization, bounded
  pagination, excludes retired/unsupported model records. Only a compatible
  account-returned Claude model is selectable.
- Groq [models](https://console.groq.com/docs/models) and
  [API reference](https://console.groq.com/docs/api-reference).
  Fixed Groq HTTPS endpoints, own key distinct from the operator guest key.
  Account catalog is intersected with official compatible text IDs; a new ID
  must declare compatible text input/output and sufficient limits. Inactive,
  unclassified, moderation, speech/transcription, and compound/tool models are
  excluded. The allowlist is a compatibility filter, not a manufactured list
  of models available to any user. Preview/enterprise access and prices can
  change; discovery does not prove inference or entitlement.

Each requires the existing HTTPS verified-native-account BYOK email allowlist
and an additional operator-reviewed flag (`OXYGEN_HOSTED_ANTHROPIC_BYOK=1` or
`OXYGEN_HOSTED_GROQ_BYOK=1`). Both default off, are independent of the DeepSeek
flag and each other, and are not set in project deployment config. No local or
all-users BYOK gate is expanded. A restricted personal API key and explicit
billing/data consent remain required; provider/API subscriptions and free-tier
entitlements are not interchangeable.

Only a new current typed text message can reach a selected pilot, including
typed TOD messages. No older chat instructions/history, attachments, model
memory, tools, web search, voice/screen/audio/control data or automatic
fallback. The transport explicitly excludes hidden reasoning and tool calls
from returned completions; it delivers visible text only after a normal final
provider stop. Unsupported hardware and media actions are refused before
capture/processing where applicable. Do not interpret a supported text API as
voice synthesis, device permission or autonomous computer-control capability.

All personal typed pilots (DeepSeek, Claude, Groq) share six requests per owner
per minute, two simultaneous transport slots per web process, 8,000 UTF-8 input
bytes, 1,024 completion tokens, 16 KiB final text, 256 KiB raw stream, 64 KiB
line and 512 KiB total catalog bounds. Claude pagination allows at most five
pages and fails closed if incomplete. Direct TLS with no ambient proxy or
redirects, short per-operation timeout and monotonic 45-second deadline
checks between reads, not a process kill deadline or upstream monetary cap.
Keys remain in a revision-bound per-owner/login memory-only session; logout,
expiration and disconnect invalidate it, and queued/interrupted sends check
revocation. An already dispatched upstream request cannot be unsent/refunded.
No provider response error body or credential is reflected.

Activation requires separate full candidate CI/security/functional review,
verified account configuration and explicit user consent to a restricted
own-key live test (which may be billed). Never enable by default or promise
free, unlimited or current account-wide model access based on these fixtures.
