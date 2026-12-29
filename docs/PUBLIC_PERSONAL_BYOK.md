# Verified public personal provider pilot

Default off. The hosted personal-provider route requires the existing reviewed
verified-typed flags and native registry, plus both
`OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK=1` and
`OXYGEN_HOSTED_PUBLIC_PERSONAL_BYOK_REVIEWED=1` to enable the expanded
one-key/model selector and AgentRouter typed-only pilot for verified non-owner
accounts. Compatible voice also requires separately reviewed hosted audio
flags. The native session, source origin, durable current account identity,
current connection revision and provider authorizations are enforced server-side;
keys are held per session, not shared or provided to another account. Revocation
or expiry denies later requests. No shared owner provider permission is conferred.

Each provider's own billing and quotas remain distinct; a personal key is not
a guarantee of free inference. AgentRouter requires explicit promotional-credit
attestation and remains typed-only; the service does not verify account credits.
No implicit paid or alternate-provider fallback is introduced. Enable only
after exact release tests and operator review of the hosted configuration.
