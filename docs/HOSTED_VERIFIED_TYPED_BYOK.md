# Optional verified-account personal API text chat (off)

This is an independent, current-message-only mode for ChatTPG. It is not an
OpenAI/Google sign-in flow, not a shared free provider, not a promise of free
usage, and not the older advanced allowlisted BYOK owner mode. Leave
`OXYGEN_HOSTED_VERIFIED_TEXT_BYOK` and
`OXYGEN_HOSTED_VERIFIED_TEXT_BYOK_REVIEWED` unset/off until separate operator
authorization, hosted durable-registry/capacity/abuse review, and live owner
acceptance. No provider keys or settings were activated in synthetic QA.

The general mode requires exact approved HTTPS unified origin, currently
verified-email native Firebase session/exact current digest, project, uid and issued registry binding, durable production
registry, current workspace context, and an authenticated account. Neither an
email address alone, a legacy password-only account, browser-supplied flags nor
a plain anonymous request enables it. Existing advanced owner BYOK allowlist
remains separate. A user with an existing active OpenRouter OAuth connection
must disconnect it before another provider connection; the separate OAuth
flow remains available.

Under Settings → Model & API, a verified account without older advanced owner
access can explicitly select OpenAI, Google Gemini, DeepSeek, Claude, or Groq.
Use a restricted **provider API key**, never a sign-in password, and accept
billing consent before listing models and before connecting. Each provider may
charge your own provider account, including a request that times out or is
cancelled. No application fallback, retry, shared operator key, cross-provider
or automatic model switch. Disconnect returns to the independent host model.
Existing approved advanced owner connections retain their separate functionality
and consent; this flag never grants those capabilities to other accounts.

OpenAI and Gemini use new bounded final-only text transports; DeepSeek, Claude
and Groq reuse existing bounded final-only adapters. Model lists come only from
the current key's official authenticated provider catalog (bounded pages/bytes).
Google Gemini must advertise `generateContent` and appropriate token ranges, match reviewed text-model families and not be a specialty Nano Banana, Omni, video, music, image or audio family;
OpenAI's model list does not establish endpoint-level capability, so conservative
text model-family filtering intersects the actual account catalog. Specialty
audio/image/realtime/search/tool/embedding models and unconfirmed entries are
excluded. Availability/catalog membership does not prove a particular project can
generate with that model. No paid inference probes or invented model lists.

A typed send provides only the explicitly submitted current text, never stored
history, personal instructions, files, memory, citations, search/tools, Study,
Plan, call audio or screen/control data. OpenAI uses Chat Completions with
`store:false`, bounded completion tokens, no tools or priority service; Gemini
uses text-only streamGenerateContent with a bounded output and one candidate.
Both new routes explicitly request only text modalities. Provider SSE is consumed privately under strict size/deadline/terminal validation;
no partial visible content before a complete valid final answer. Reasoning and
metadata are not returned. Exact reflected credentials fail closed. There is
no claim about provider-side retention beyond the submitted API settings.

Connection secrets are only memory-resident for the login: 5-minute pending
discovery, 6-hour active session, strict revision binding, revoke on disconnect,
logout, restart or login invalidation. Current-login and exact verified digest/project/uid/issued binding checks precede discovery and every next catalog page; a revoked discovery marker stops further pages. Checks precede
connection publication, provider dispatch and final response/commit; stale
sessions, provider changes, unavailable registry or expired login are denied.
Already dispatched data cannot be unsent, and a completed result is not rolled
back. Existing account-level connection/request rate gates, two shared bounded
typed transport slots, 8,000-byte input, ≤1,024 output tokens, 45-second provider
deadlines and bounded wire/catalog bytes apply. Operator cost is not covered by
user BYOK, but service resource capacity and external provider billing cannot be
guaranteed by fixtures. Actual free/paid model availability, device/network
performance and hosted deployment remain separate manual acceptance.

Protocol references: [OpenAI model list](https://developers.openai.com/api/reference/resources/models/methods/list),
[OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create),
[Gemini models](https://aistudio.google.com/api-reference/models),
[Gemini content generation](https://aistudio.google.com/api-reference/generate-content).
