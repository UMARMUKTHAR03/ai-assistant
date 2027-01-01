# External current-information follow-up
The independent daily AED/INR currency-reference source is not shipped.
The one-time official Frankfurter integration-contract experiment on the
isolated repository branch `source-contract-aed-inr` (commit `597a61bc`)
did not pass its strict daily-reference freshness check
(`future_or_stale_reference`). No current rate/date sufficient for the
integration was verified. The branch is separate; application main and
the hosted release were not changed or deployed for that experiment.
There is no retry, relaxed freshness, proxy, fallback source, model-generated
rate, live-currency claim or permission expansion from this experiment.
General live web/maps/currency/weather have independent source/consent and
availability requirements; local mathematical calculations do not substitute
for verified current external information. Existing configured research
workflows retain their independent permissions and limitations.
