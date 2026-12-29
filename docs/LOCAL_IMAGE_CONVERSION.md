# Local raster file processing (not AI generation)

`backend.local_image_tools.convert_image(raw, target="png"|"jpeg"|"webp", max_width=2048, max_height=2048, cancelled=None)` produces the same `(filename, MIME, bytes)` tuple as the contextual artifact writer. The helper does not read files, persist data, access network/keys or infer intent. It supports single-frame PNG, JPEG and WebP; validates real format and structure, caps input to 8 MiB and 12M pixels (4096 per side), caps output to 8 MiB and dimensions to 2048, preserves aspect ratio without upscaling, corrects EXIF orientation, removes metadata, and flattens JPEG transparency against white. It allows one in-flight conversion per process.

## Integration boundary

Use only an explicit user-confirmed raster action on exactly one current user-owned uploaded image. Obtain raw bytes from verified current account, session, and selected attachment (never paths/URLs or an attachment from another conversation). The route must enforce existing native verified/local authorization, CSRF/same-origin, file and per-account resource budgets and cancellation; resolve and validate the exact input and action, then call the helper and attach the returned tuple via existing generated-file storage, with origin_thread and normal ownership/ACL. A failed or cancelled operation must not commit output. Do not send source bytes or operation to Gemini/other providers, and do not infer a conversion from chat/model text. This helper is not a new route or enabled UI.

## AI image generation verification boundary

Existing local SD1.5 optional adapter already requires local trusted safetensors, safety checker, dependencies, explicit loopback mode; no model or inference has been physically verified by this patch. Existing Cloudflare owner-only image pilot has a bounded explicit request, no fallback; do not widen its owner gate or expose shared credentials. The provider's Free allocation supports 10,000 Workers AI neurons/day and FLUX.1 Schnell is a listed text-to-image model; actual account plan, remaining quota and successful runtime generation were not proven. Do not enable paid Workers plan or a new provider transport. OpenAI image requests have separate API pricing; no verified free image API entitlement. No claim of Gemini free image generation.

Primary documentation:
- https://developers.cloudflare.com/workers-ai/platform/pricing/
- https://developers.cloudflare.com/workers-ai/models/flux-1-schnell/
- https://developers.openai.com/api/docs/guides/image-generation

## Private direct upload/download endpoint

`POST /api/image/convert` accepts the explicit user's currently chosen image bytes as `application/octet-stream`. Requires native local or exact hosted owner account, current same-origin workspace session, and explicit unique headers: `X-Oxygen-Image-Consent: 1`, `X-Oxygen-Image-Target: png|jpeg|webp`, `X-Oxygen-Image-Width` / `X-Oxygen-Image-Height` (decimal 1–2048). No URLs, paths, file IDs or saved chat attachments; the currently selected file is uploaded directly, not looked up by an arbitrary path. The request is limited to one global in-flight upload/conversion, 8 MiB, 12-second body read and per-account rate limit. Current account registry/gate is checked before/while upload and during conversion. The binary attachment response is noncached, fixed filename and exact MIME; nothing is stored to chat or sent to a provider.

Broad verified personal accounts require an independent reviewed operator gate `CHATTPG_PUBLIC_LOCAL_IMAGE_TOOLS_REVIEWED=1` (default off). It is not shared-demo authorization. This is conversion/resizing only, not AI image generation or editing. Existing local/hosted PDF/image generation guards are unchanged.
