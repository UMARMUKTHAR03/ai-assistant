# Private exact CSV/TSV transformation family

One genuine local selected CSV/TSV, an exact normal-chat command, an actual
bounded on-device worker, complete review, and an explicit independent copy
download. No API key, provider, model, additional tool-mode selection,
source upload, original mutation, task execution, file added to chat or
automatic send. A missing source opens the private picker only. Existing
deduplication, table combination, statistics, charts and XLSX conversion
remain separate; one explicitly named calculated column is supported below. No general agent, formula engine or XLSX edits.

## Supported explicit requests (one operation per request)

Quoted operands are individual JSON-style double-quoted string literals;
use a backslash for a literal quote/backslash. The wrapper is fixed, operand
values remain exactly case-sensitive. No formula/regex/model interpretation,
compound action, inference, normalization, trim, or ambiguous columns. Use
CSV or TSV matching the actual one file.

| Operation | English example | Exact effect |
|---|---|---|
| Filter | Keep rows where "Department" equals "Sales" in this CSV | Keep literal equals, or use "does not equal" for exact not-equals. |
| Empty filter | Keep rows where "Email" is empty in this TSV | Exactly empty string only, or "is nonempty". Space, zero and NA are not missing. |
| Stable sort | Sort this CSV by "Amount" ascending as number | Explicit ascending/descending, "as text" or "as number". |
| Projection | Keep columns "Department", "ID", "Name" in this CSV | Preserve requested ordered unique exact headings. |
| Rename | Rename column "Old" to "New" in this CSV | One exact heading renamed to a nonblank safe unique name; no data change. |
| Calculated column | Add calculated column "Net" as "Income" minus "Expense" in this CSV | Append one new exact numeric value column; use "plus" for addition. All source columns and order unchanged. |

Tamil examples use the same exact quoted operands:

- இந்த CSV கோப்பில் "Department" என்பது "Sales" க்கு சமமான வரிசைகளை மட்டும் வை (or சமமில்லாத)
- இந்த TSV கோப்பில் "Email" காலியாக உள்ள வரிசைகளை மட்டும் வை (or காலியாக இல்லாத)
- இந்த CSV கோப்பை "Name" அடிப்படையில் உரையாக ஏறுவரிசையில் வரிசைப்படுத்து (or எண்ணாக, இறங்குவரிசையில்)
- இந்த CSV கோப்பில் "ID", "Name", "Department" என்ற நெடுவரிசைகளை மட்டும் வை
- இந்த CSV கோப்பில் "Old" நெடுவரிசையின் பெயரை "New" என மாற்று
- இந்த CSV கோப்பில் "நிகர" என்ற புதிய நெடுவரிசையை "Income" கழித்தல் "Expense" என கணக்கிட்டு சேர் (or கூட்டல்)

This is a closed English/Tamil grammar, not multilingual semantic intent
understanding. One bounded command (≤1,024 code points /4 KiB UTF-8; literals
≤320 code points, headings≤160 UTF-16 units). Command literals with control
characters are refused, including escaped newline/tab; valid source cells
can still contain internal multiline text. Obvious selected-table
malformed/compound/unsupported transformation requests refuse rather than
send the source to a ready model. Other ordinary how-to, semantic and web
requests retain their existing pathways. Exact duplicate rows use the
separate existing deduplication command.

Text sorting is Unicode scalar ordinal (NOT locale collation, UTF-16
surrogate order, case-folded or normalized order). Equal keys retain original
logical record order even descending. Numeric sorting requires every selected
value match the strict signed decimal grammar, ≤12 whole and ≤6 fractional
digits, with no whitespace, NA, blank, exponent or leading zeros (other than
zero itself). Compare exact signed micro-unit BigInts, not floats. A numeric
sort with any invalid targeted value refuses; it never drops or coerces data.
A calculated column uses only the same two named exact decimal operand
columns, addition or subtraction, and a new nonblank unique heading.
Every operand is validated; a missing/noncanonical value or a result
outside 12 whole / 6 fractional digits refuses the whole copy. No
rounding, missing-as-zero, formula expression, multiplication, arbitrary
constant, or overwrite. New values use canonical plain decimal text
(no redundant trailing fractional zero or negative zero); original cell
strings retain their original signs, decimal zeros and whitespace.
Same source operand twice is literal and supported. The output must also
fit the original 40-column/10,000-cell and byte/review caps; a header-only
input adds only the requested header. The appended column's source
operands and new output position are explicitly reviewed; row and
original-column maps remain exact, with zero omissions.

Other cell values, including literal leading-zero IDs, Unicode, whitespace,
quotes and multiline text, remain unchanged. Header-only/zero-match result
can be verified and downloaded.

## Bounds, provenance and reviewed copy

UTF-8 source ≤512 KiB and existing attachment cap, ≤500 logical data records,
40 columns, 10,000 cells including header, 2,000 UTF-16 units per cell
(160 per header). Exact unique nonblank headers, one optional UTF-8 BOM,
consistent LF/CRLF records, strict quotes and rectangular shape. Blank
physical records, invalid controls/UTF-8, malformed quotes/width or bounds
refused. Every original header/cell is checked even in omitted rows/columns.
Conservative formula-like first significant NFKC markers =, +, -, −,
@ are refused except the strict reviewed signed decimal grammar. Leading
tab/CR/LF among initial whitespace also refused; internal supported multiline
values retained. No apostrophe escape, formula engine or silent mutation.

The exact existing pinned MIT Papa Parse 5.7.2 and full notice are reused
in a new separately hash-verified classic worker with connect-src 'none',
worker-src 'none', no imports or dynamic execution. Prior immutable
worker bundles unchanged. The original five-operation immutable worker remains byte-exact; the calculation-only sibling reuses that strict parser, serializer and full notice with a separate fixed integrity-pinned URL. One bounded 15-second worker operation. Output
and full review each ≤1 MiB; overflow refuses, never a clipped review.
Canonical UTF-8 BOM, all fields quoted and double-escaped, same delimiter,
CRLF records, final newline, original filename unchanged and separate
transformed-table.csv / .tsv copy. Spreadsheet import may auto-format
text despite byte preservation; choose text columns if necessary.

Complete original and output values and exact source record → output record
(order starts at logical record 2; header=1), original column → output
column (or omitted), all omitted data, before/after exact-empty counts,
SHA-256 of actual source/output and line-ending/BOM disclosure are shown
as inert escaped literal text, ≤10 records per page. No inferred rows or
columns, no hidden partial output. Worker reconstructs mapped output and
strictly reparses it. The main thread independently derives exact
operation/record/column maps and empty counts, reconstructs canonical
bytes, compares output SHA-256, and independently scans the reread actual
source bytes to verify the complete source grid, including omitted cells.
Actual File identity/name/size/mtime/selection/digest/draft/owner/session/
thread/view/generation/privacy/pending status are fenced throughout; final
fresh session verification immediately precedes review and later download.
Stop/cancel/hidden/scope changes terminate/wipe bounded worker, read, review
and local object-URL state. No all-format or disconnected hosted account
promise; physical devices separate. Guest, Temporary, TOD, project/locked/
pending and shared-conversation routes remain excluded.

Tests: tests/test_table_transform_device.py actual pinned Node worker,
independent Python CSV/Decimal/scalar oracle 560 seeded cases plus specific
fixtures and malformed/limit cases, full source/map/hash/tamper checks;
tests/browser_table_transform_device.py actual signed-in Chromium; matching CI is configured for WebKit and
modern Chromium desktop/mobile-size, real six downloaded copies,
both sort modes/EN/Tamil, source/draft/account/worker/task guard. The
existing task/file coexistence browser fixture also checks that queued
and paused task targets refuse the operation and stale picker/paste/drop,
while another saved ordinary chat and the completed task chat can each
explicitly review/download the same verified copy without new messages.
A synthetic shared-provider selection latch verifies recipient priority;
this is not an external provider, quota, or shared-conversation test.

Calculated-column tests: tests/test_table_calculated_device.py independently verifies exact Python Decimal/CSV values, limits and the closed worker/independent UI reconstruction; tests/browser_table_calculated_device.py verifies actual EN/Tamil plus/minus copies, complete appended-column provenance, refusal/integrity/account/cancellation and no private upload. The shared task coexistence fixture covers the new operation without changing earlier assertions.
