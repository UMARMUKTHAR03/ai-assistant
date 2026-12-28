# Hosted PDF processing boundary

On a hosted ChatTPG server, signed-in PDF uploads receive an envelope check only by default. A non-temporary upload can be downloaded from its original account; a temporary attachment is not saved. Text preview and PDF-to-image conversion state that document contents were not read. This does not change other file types, account permissions, or local single-user PDF processing. Successfully parsing a PDF would not certify it as safe.

Only on a Linux instance with verified resource headroom may the operator configure `CHATTPG_HOSTED_PDF_BUDGET=signed-in-reviewed`. No deployment config here enables it. Before opting in, exercise normal files on the *same* image and memory/CPU limit, including simultaneous model, mic and file work. Budget one potentially 256 MiB child plus web-process input/output copies, model and peak existing workloads with margin. If headroom and responsiveness cannot be demonstrated, keep it off. The slot is per web process, not per service. Multiple web processes or instances require separate accounting.

When opted in, the worker limits CPU to 5 seconds, wall time to 12 seconds, address space to 256 MiB, output to 16,000 characters or 8 MiB of PNGs, and concurrency to one immediate admission per process. It uses anonymous memory-backed output and does not inherit application secrets in its environment. These are resource and privacy protections, not a general OS security sandbox.

Hosted guest PDF text preview is unavailable even when signed-in parsing is enabled. The guest parser's independent worker permits up to 384 MiB per child and the guest file quota permits two workers, so its budget cannot be assumed safe alongside other service work on a 512 MiB host. Other enabled guest formats remain unchanged.
