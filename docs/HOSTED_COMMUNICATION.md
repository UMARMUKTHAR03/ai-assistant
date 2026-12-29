# Hosted and local communication modes

This guide describes the current reviewed source and deployment boundaries. It is not a claim of provider entitlement, zero-cost personal usage, real-device language quality or permanent public uptime. Never enter the maintainer's credential.

| Route | Model and speech boundary |
| --- | --- |
| Local offline | Installed Ollama Qwen3, multilingual Whisper Base and local/system voice. No remote inference when deliberately configured offline. |
| Local BYOK | Own restricted provider key; explicit supported chat and speech selections. Local account data; selected requests go to that provider. |
| Hosted BYOK | Verified account, eligible direct provider catalog, session-scoped credential and current connection revision. Actual model/adapter capability and quotas vary. |
| Hosted shared free demo | Reviewed fixed Groq text and speech routes and durable quotas. Shared ordinary text sends the current typed message only (500 characters), no stored chat history/files or alternate provider. |
| Embedded hosted profile | Optional small SmolLM2 CPU model, Whisper Tiny and eSpeak in the Render image. Separate from reviewed shared Groq; not equivalent to a large cloud model. |

The [public demo guide](PUBLIC_GROQ_DEMO.md) lists the exact quota/permission gates and current source limits. Shared voice and call access need separate verified eligibility and explicit audio consent; speech can exhaust its own allowance before text. A live draft preview, final transcript, chat completion and spoken reply are separate bounded actions. Device/local speech support depends on installed voices; explicitly reviewed Groq TTS selections are English/Arabic, not certified Tamil. No automatic paid or alternate-provider fallback.

TOD background continuation requires the disclosed per-call choice, an initial foreground microphone grant and the same live account/session/document. Mute or End remains available; leaving the foreground with continuation off suspends TOD audio. Ordinary hosted chat calls end on leaving their own foreground view. Shared TOD remains capped at three minutes and at most three final turns, often fewer due to quota. Completed authorized text can be saved to the originating history; raw audio is not retained as a call recording. Browser/OS background suspension remains possible.

For technical provider distinctions, see [personal keys](UNIFIED_PROVIDER_KEYS.md), [shared TOD](SHARED_TOD_CALL_PILOT.md), [local mode](LOCAL_RUNTIME.md) and [known limits](KNOWN_LIMITATIONS.md).
