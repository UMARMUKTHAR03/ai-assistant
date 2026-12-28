# DeepSeek typed-text BYOK pilot (OFF)

This independent hosted API connection is a later, opt-in pilot only. The public
default server and guest models, login, OpenAI/Gemini connections and
OpenRouter free OAuth remain unchanged. It does not enable a new provider in
production, make DeepSeek free, or use ChatGPT subscription entitlements.

Official API contract reviewed (2026-12-28):
- [Lists Models](https://api-docs.deepseek.com/api/list-models/): fixed
  HTTPS model catalog returns account-visible model identifiers and optional
  capability metadata. Only provider-listed compatible text chat identifiers
  may be selected; the two documented text models may omit capability metadata.
  New model IDs require affirmative returned text input/output and adequate
  context/output limits. No fake list or arbitrary model URL.
- [Chat Completions](https://api-docs.deepseek.com/api/create-chat-completion/):
  fixed HTTPS text SSE endpoint, explicit completion and error handling.
- [Thinking Mode](https://api-docs.deepseek.com/guides/thinking_mode/):
  thinking explicitly disabled for this small text pilot.
- [Models and pricing](https://api-docs.deepseek.com/quick_start/pricing/):
  input/output use can be billed. An API key is not a free-plan guarantee.

The operator must separately approve and configure the existing HTTPS unified
BYOK pilot (verified native identity, exact email allowlist) and
`OXYGEN_HOSTED_DEEPSEEK_BYOK=1`. No project build or deployment config sets the
new flag. Each permitted user explicitly consents to using their own API
account, then selects one returned compatible model. Switching models changes
the revision; stale tabs cannot spend using the new connection. Discovery
expires after five minutes; an active key is memory-only per login/owner and
expires after six hours. Disconnect/logout/revocation removes the connection;
an already dispatched request cannot be unsent or refunded by this service.

Only a newly submitted typed message is forwarded, including in TOD; no
history, instructions, memories, attachments, search, tools, images, call
transcripts or screen frames. Voice, dictation and Sky Dive remain separate
engine/hardware capabilities; the text pilot refuses them instead of claiming
DeepSeek integration or silently falling back. A selected text model's
completion does not grant any computer permission. Local single-user/account
DeepSeek configuration and wider public BYOK are deliberately not enabled by
this patch. Existing local model and other provider routes remain unchanged.

Bounds: 6 typed requests per owner per minute (additional to account gates),
2 concurrent DeepSeek operations per web process, 8,000 UTF-8 input bytes,
1,024 output tokens, 16 KiB completed text, 512 KiB catalog, 256 KiB SSE stream
and 64 KiB line limits. Direct TLS, fixed hosts, no redirects or ambient proxy,
short connect/network operation timeouts and 45-second monotonic deadline
checks between response reads; this is not a process kill deadline or an
upstream billing cap. No partial provider reply is delivered, no hidden
reasoning included, no automatic fallback. Failures are generic; key and
provider response bodies are not logged by these routes.

Before enabling the pilot: review latest provider pricing and account limits,
separate full candidate security/functional QA, verify UI/device behavior,
owner authorization, then explicit consent to a controlled real API test with
a restricted own key (could incur charges). Do not enable public or paid
fallback without separately defined and verified policy.
