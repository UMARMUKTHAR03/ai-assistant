# Image generation boundary and retired signed-in cloud routes

The previous signed-in OpenAI and Gemini image transports were removed rather
than switching their configured keys to newer paid models. The image builder no longer reads configured provider keys. No key is
forwarded, included in a URL, or used for a paid image request by the signed-in
image creation path. A chat-model key never authorizes image generation.

## Verified provider lifecycle

- [OpenAI GPT Image 1](https://developers.openai.com/api/docs/models/gpt-image-1)
  was shut down on October 23, 2026. Its newer recommended replacement is a
  different billed model, not an automatic migration.
- The [official Imagen deprecation table](https://ai.google.dev/gemini-api/docs/deprecations)
  lists the November 10, 2025 shutdown of `imagen-3.0-generate-002`. [Imagen
  documentation](https://ai.google.dev/gemini-api/docs/imagen) confirms the
  family is retired.
- The [Google API authorization reference](https://ai.google.dev/api) specifies
  `x-goog-api-key` as the HTTPS request header; never put credentials in URLs
  or log query strings. No real leak was observed: this is a correction of a
  source-level risk. A later opt-in paid migration must use reviewed fixed
  official endpoints, explicit user decision, verified account/pricing, no
  redirects or automatic fallback, and bounded streamed JSON.

There is no new paid activation flag. The old signed-in scene request gives a
clear unavailable message, including when inherited operator keys exist. The
local diffusion path remains explicitly opt-in and exclusive; the local text
poster option remains deliberately labeled as an offline poster. A specifically
requested cloud/AI poster is not silently substituted with a text-poster image.

The signed-out Cloudflare guest adapter remains separate, under its existing
reviewed free-plan configuration. Its bounded raster decoder now accepts a
valid JPEG without assuming JPEG exposes a PNG animation field.

## Output validation

Before local generated PNGs reach workspace storage, require nonempty,
single-frame decoded PNG, bounded by 2,048 pixels per side and 8 MiB encoded
size. Decode the full raster, reject invalid or truncated inputs, and create a
clean PNG from pixel data only. Strip provider metadata and appended arbitrary
bytes. The existing local diffusion worker's stricter 512×512/1 MiB input
limit and safety checks remain unchanged.

The reusable retired-envelope parser for future cloud migration independently
bounds JSON, rejects duplicate keys/errors/malformed base64 and wrong MIME,
accepts only a single genuine decoded PNG or JPEG, and sanitizes the resulting
PNG. No network transport is connected to it. Synthetic tests do not establish
actual provider inference, artistic quality, free account availability or
physical GPU inference.
