# Automatic current time and date in normal chat

Type a clear named-city question in the normal composer, even with no connected
model: “What's the time in Abu Dhabi now?”, “சென்னையில் இப்போ என்ன நேரம்?” or
“Current time in Dubai and Chennai.” A deterministic route uses a single UTC
snapshot from the app's system clock. The answer shows each named location,
local 24-hour time/date, explicit UTC offset, IANA zone and the checked UTC
instant, with the time-zone database source. It is **not** a query to an online
time service or live general web search; accuracy depends on the system clock.
No API key, model quota, location permission, external lookup or paid fallback.

This route accepts exact bounded English/Tamil current time/date requests for
the following initially supported places / corresponding zones: Abu Dhabi,
Dubai, UAE (Asia/Dubai); Chennai, Tamil Nadu, India, Delhi, Mumbai (Asia/Kolkata);
Kathmandu/Nepal (Asia/Kathmandu); Singapore (Asia/Singapore); Tokyo/Japan
(Asia/Tokyo); New York City / NYC (America/New_York); London UK (Europe/London);
Paris France (Europe/Paris); Havana (America/Havana); UTC (Etc/UTC). Exact
supported IANA zone names can also be given. Common Tamil names and explicit
current-time phrases are supported; this is not general multilingual intent
understanding. Ambiguous London/Paris without qualifiers and multi-zone
countries, unsupported places or no place prompt for clarification; no inferred
geolocation. Multiple locations capped at two. Historical/future local wall
time, arbitrary conversions, maps/traffic, weather, AQI and broad search are
not part of this tool. Ordinary questions, attachments, quotes, projects, Study,
Plan, TOD and calls are distinct workflows. Temporary chat clock replies are
not persisted. Normal saved clock replies retain their original check time. An internal scoped
request receipt retains the original UUID outward; collisions with ordinary
model replies or edited clock receipts fail closed. A valid repeated clock
request returns the original saved reply, including a clarification or failure,
without another calculation or provider call.

This uses an independent source-only endpoint after normal account/context,
origin and rate guards, before any provider selection; exact request fields
only. The account/ordinary thread/generation and cancellation are rechecked
for the existing normal chat save transaction, no external source call or
automatic memory. Accountless local route is loopback only. No change to
existing Online research consent, BYOK, shared-model recipient, scheduler or
external-source/paid fallback settings. If a model is unavailable the ordinary
composer accepts draft text, but only eligible clock questions can be sent;
other messages remain gated; voice and attachment prerequisites are unchanged.
Local installed app can calculate offline; hosted phone needs connectivity to
the app, and Render Free can sleep.

## Data provenance and limits

[IANA Time Zone Database 2026f](https://www.iana.org/time-zones/releases/2026f)
(public-domain time zone data, released 2026-10-27) and Python standard-library
[zoneinfo](https://docs.python.org/3/library/zoneinfo.html) conversion. Explicitly
load allowlisted zone resource from Python's first-party
[tzdata 2026.6](https://pypi.org/project/tzdata/2026.6/) Apache-2.0 distribution
rather than stale/differing system data (including Windows). The universal
wheel is exactly 348,210 bytes, SHA256
0a10eec6e13ef16b627fabed9a5f2ba61a62b1c67f327305f4e7e412a70b4aec,
attested publishing source
[0d4342c29e1f64211181cf8ad2276cfa59c094ce](https://github.com/python/tzdata/tree/0d4342c29e1f64211181cf8ad2276cfa59c094ce).
Requirements uses its exact published HTTPS wheel with hash. Installed wheel's
LICENSE and LICENSE_APACHE remain included; no data/model hosted proxy. Actual
wheel hash and the ten relevant installed TZif resources verified byte-for-byte
against that wheel. Exact package/IANA version required at runtime; unavailable
data or clock returns an honest error, never guessed time. Future IANA changes
require a new reviewed pin. No network during calculation.

Test coverage: tests/test_current_clock.py (source and UTC offset transitions,
Cuba recent-rule change, fractional offsets, leap day/year rollover, strict
JS/Python intent parity, unsupported locations, actual account HTTP/expiry/
cross-thread/CSRF/duplicate/temporary privacy, provider/source prohibition),
tests/browser_current_clock.py (actual signed-in desktop/mobile Chromium and
WebKit, accountless loopback, model-unavailable and ready ordinary composer,
saved history/reopen, source display, scope and no external request).
