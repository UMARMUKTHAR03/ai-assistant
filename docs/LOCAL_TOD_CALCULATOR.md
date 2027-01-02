# Private TOD local calculator-only call (bounded pilot)

This is a separate **foreground, text-result** pilot, not a general voice model,
a mixed model/tool call, hosted free speech, or an automatic task executor. The
existing ordinary call remains selectable and unchanged.

## User workflow and actual data path

1. Open the signed-in TOD workspace on the actual trusted local
   `127.0.0.1` server. Use the existing explicit browser publisher
   voice installer in its existing approved mode; select and retain the
   already installed TinyASR English or Tamil pack. This pilot neither
   acquires nor downloads a pack. An absent/evicted pack is a stop, not an
   automatic install or another speech service. The original public packs and
   their notices/pins are unchanged.
2. Tap Start, choose **Start private calculator call** in the separate explicit
   disclosure, or choose **Ordinary call** (which still has its existing
   readiness, consent and provider requirements). The calculator pilot
   requires an idle saved General TOD view with no other media/typed draft,
   attachments, quote, provider connection, temporary/shared/hosted mode, or
   pending setup. No new model/key selection is required to calculate.
3. The selected existing TinyASR worker receives microphone PCM locally.
   Only its final text, not interim hypotheses or audio, is sent to the
   signed-in **same-loopback** application server. The server does not attest
   the physical origin or correctness of the client's transcript. Check the
   exact recognized wording, especially equation signs/numbers. For example,
   if recognized as `Time in Abu Dhabi`, `Solve 2x+5=13` or
   `தீர்க்கவும்: 3x+2=14`, the existing closed clock/algebra parsers and
   deterministic algorithms answer automatically. Natural spoken-equation
   normalization, general semantic intent, all languages and physical device
   accuracy are not established. Unsupported wording produces a refusal, never
   provider fallback.
4. A real completed pair is committed atomically in the same owner's private
   saved TOD. The text answer and optional IANA citation appear only after an
   additional authenticated receipt/saved-scope validation, no second
   computation. The complete answer is available in the ordinary call
   Transcript. Audio reply is deliberately **not included** in this pilot:
   no automatic Mithi, browser speech synthesis, server TTS, mic fallback, web
   search, camera/frame, file upload, typed-send, task execution, model recap,
   or provider retry. Stop/End/interruption revokes the call; loss of foreground
   ends it, with no automatic resume. Up to 5 minutes and 20 completed
   supported questions, further bounded by existing request limits.
5. End retains already committed actual text pairs in call history. An
   unacknowledged committed reply may be retained as actual persisted text;
   do not rerun a possibly committed turn after an uncertain reply. No
   fabricated completion or interrupted text is inserted. Any separately
   reviewed saved-speech task handoff is the existing explicit post-call
   user action, not a capability of this call.

## Architecture and permissions

`web/js/call.js` uses existing TinyASR finalization, not the legacy model
stream or TTS branch. `backend/local_tod_tools.py` enables the four exact
POST operations only for a trusted local bind, signed-in account/session,
same loopback Host/Origin, no proxy/public hosted/unified/Render/remote/ephemeral configuration and
the existing publisher-pack mode. The existing account-mode internal
`BOT_HOSTED` flag alone does not identify public hosting; the literal local
bind, direct client and exact request origin are separate mandatory gates. No hosted activation. It accepts a strict
2 KiB JSON body, canonical call/turn UUIDs, generation and selected language;
the server creates a high-entropy ephemeral nonce, retains only its digest,
and binds it to exact account, session, workspace, generation and eligible
TOD. One call per owner, one inflight turn, bounded capacity, expiry,
rate and synchronous cancellation/metadata fences. No persistent token, raw
audio, provider/model key or transcript cache. Provider changes revoke the
old call. DB commit stores the ordinary voice session/turn identity and
separate default-false `local_voice_tool` provenance on the two actual
messages. Exact replay of an active receipt requires original content and
stored pair digest; no recomputation. The final scope check returns
authoritative exact input/answer/sources/capability for only that known
persisted pair, not generic history. The browser compares both structured
responses before revealing it. Known active or retired call UUIDs cannot
be ended by a different session of the same owner or a changed generation;
bounded memory-only tombstones also prevent canceled setup resurrection.
After receipt loss, owner-authorized durable actual pairs can be recovered
without creating synthetic interrupted text or re-executing. No absolute browser/server atomicity claim
across later independent state changes.

The marker is additive and default 0 for every existing/historical/ordinary
message. Generic same-call model use is blocked by current ephemeral
reservation or persisted marker, including restart with no nonce. Generic
ordinary history/context excludes local pilot pairs; legacy End cannot
schedule a recap or inject fabricated completed/pending text for a marked
session. Only existing owner-authorized call history can read actual
persisted pairs; invalid or retired receipt never authorizes computation.
The ordinary [tool registry](TOOL_WORKFLOW_REGISTRY.md), planner,
delegated task allowlist, hosted and BYOK permission policy are unchanged.

## Verification and limitations

The exact HTTP suite exercises local disposable accounts and actual SQLite
transactions, and separately staged local libSQL 0.1.11 migration, no
remote production storage or user data. The real desktop/mobile-size
browser fixture drives actual consent controls, calls and HTTP endpoints
with deliberately synthetic mic and finalized-STT boundary; it is **not**
a measured speech model, physical phone, multilingual comprehension,
TTS or real-device latency test. Actual current Chromium/WebKit CI is
required. Existing optional pinned TinyASR pack workflow and independent
speech quality evidence have separate constraints and are not expanded.
