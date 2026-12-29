# Optional signed-in shared free image pilot (off by default)

This is a verified-owner optional pilot. The signed-in UI can check eligibility, but no provider has been activated. A local test using synthetic raster bytes is not live inference
evidence. Chat-model keys, guest images, local diffusion and this capability
are separate. No paid fallback, alternate endpoint, provider account, AI
Gateway, credit purchase or new hosted service is introduced.

The fixed Cloudflare Workers AI FLUX.1 schnell [REST model](https://developers.cloudflare.com/workers-ai/models/flux-1-schnell/)
accepts only the submitted visual description and four diffusion steps. Never
send chat history, files, reference images, profile details, account identity,
cookies or provider-selected arbitrary URLs. A consented prompt leaves the
application for Cloudflare processing; the provider describes standard
inference [data usage](https://developers.cloudflare.com/workers-ai/platform/data-usage/)
and exceptions. Review the model license and acceptable use policy separately.
This code does not establish provider moderation adequacy.

Do not enable until the actual account's Workers Free plan, remaining shared
allocation, terms, credential scope and no-spend status have been independently
reviewed and explicitly authorized. The operator settings must all match:
`OXYGEN_SHARED_FREE_IMAGE_PILOT=1`, exact verified owner email allowlist
`OXYGEN_SHARED_FREE_IMAGE_TEST_EMAILS`, `OXYGEN_CF_FREE_PLAN_REVIEWED=1`,
`OXYGEN_CF_NO_SPEND_CONFIRMED=1`, `OXYGEN_CF_IMAGE_TERMS_REVIEWED=1`,
and existing server-only `OXYGEN_CF_ACCOUNT_ID` and `OXYGEN_CF_AI_TOKEN`.
These flags are attestations, not verification of the actual plan, remaining
balance or provider content controls. Never send the token to a browser,
Git/build args, user or logs. No actual token or provider was used in QA.

Cloudflare's [pricing](https://developers.cloudflare.com/workers-ai/platform/pricing/)
documents 10,000 neurons/day across the account on Workers Free; the provider
denies excess rather than billing the Free plan. Paid plans can incur overages.
FLUX schnell has tile/step-based pricing, so app limits are attempt caps, not
a provider billing meter. The new registry ledger requires verified durable
storage and commits before any provider request: up to 8 app-wide attempts in a
rolling day, 1/minute, 3/hour per peer network, 3/day and 2/hour per owner, one
active attempt. A pending reservation blocks dispatch across app processes and
restarts. A timeout, unknown outcome, crash or uncertain completion is not
refunded/expired; all attempts remain charged. The unresolved reservation
requires a separate operator-reviewed recovery, never a blind reset or retry.
When the pilot is requested, any existing guest image path uses this same
durable ledger, or is disabled if setup fails. When the pilot is not requested,
the previous separately configured guest behavior is unchanged. It cannot be
used to claim the new durable safety guarantees.

The signed-in pilot uses the existing verified Firebase session and workspace
context, exact HTTPS Host/Origin and allowlist. A separately reviewed owner may
explicitly use this independent image tool while a personal chat provider is
connected, only with its exact current session revision; ordinary shared text,
voice, and unreviewed accounts retain their existing restrictions. No chat key
or history is sent to Cloudflare. Same-origin POST status (empty body) at
`/api/shared-free-image/status` checks current authorization and readiness only, not the upstream provider model,
key or remaining quota. Unresolved reservations are reported as awaiting review;
they are never automatically reset. Cloudflare Free has a daily allocation;
Paid plans can charge overages. The pilot continues to require reviewed Free,
no-spend, and terms flags; a generic personal Cloudflare token is not offered
as a free-only guarantee. No automatic fallback or public image expansion.
POST `/api/shared-free-image/generate` accepts precisely JSON
`{requestId,prompt,consent:true}` (request id = 32 lowercase hex).
A successful response is private no-store `image/png`, at most 1024 pixels a
side and 3 MiB, re-encoded from one decoded RGB raster, with provider metadata
removed. Nothing is saved to a public URL, saved workspace, server history or
shared library. The owner may manually save the returned image locally.
POST `/api/shared-free-image/cancel` accepts only `{requestId}`.
Session and owner checks occur before dispatch and at the publication boundary.
Cancel and publication are serialized; no DB or provider I/O under that lock.
A client must also discard a late result on Stop/logout/navigation. A dispatched
provider request cannot be recalled and may consume allowance. This does not
verify physical-device or live provider success, provide arbitrary image editing,
or support claims of unlimited free image generation.

Local nonhosted users retain the separately licensed, explicitly installed
SD1.5 option described in [LOCAL_RUNTIME](LOCAL_RUNTIME.md), subject to actual
device performance. It needs locally installed weights/dependencies, no cloud
fallback, and does not run in the Render image. The offline text poster remains
clearly labeled and must never masquerade as an AI-generated image.


## Signed-in image chooser

The composer’s Create image action and the Space Images Create menu open the optional tool. It is separate from existing chat requests for local image generation and explicit text-poster layouts. Opening or declining the shared option makes no shared image service request. After affirmative prompt-only consent, Check availability sends an empty same-origin status POST. Only an eligible, fully matching status unlocks Generate; the submitted prompt is solely the dedicated description field, never a prefilled chat draft or attachment. Each result is one ephemeral, validated PNG preview with an explicit device download, not a chat message, saved image, or Space artifact. Closing, stopping, navigating, or replacing the workspace session aborts and discards the previous request. Same-session cancellation asks the server to stop by opaque request ID. A replacement session cannot cancel another session's request; backend session/disconnect checks govern that path. No client retries or fallbacks. This UI and synthetic fixture tests are not evidence of live inference, a reviewed Free account, or safe moderation.
