# Managed email-code sign-in (linked-existing pilot)

This optional, **default-off** pilot lets an approved existing ChatTPG account add Auth0 Passwordless Email as a separate authentication method. It does not turn ChatTPG into a different service or collect a verification code locally. Users enter the email and numeric code only on the official hosted Auth0 Universal Login origin. Do not enter another service's password or a code for any unrelated service.

## Scope and honest limits

- Existing verified Firebase accounts only, through explicit fresh reauthentication and an independent Auth0-hosted verification of the same address. No email-only identity linking, Firebase custom tokens, automatic account creation, or new Firebase credentials.
- The app's native owner stays unchanged. A durable Auth0 issuer/subject binding is immutable across owners; remove and relink only with another fresh original account proof. Removing the link revokes the associated email-code sessions.
- Auth0 login returns a short-lived, distinct opaque ChatTPG session only after an additional own-origin confirmation. It does not inherit Firebase-only OAuth, BYOK, shared-demo, QR approval, or account-security privileges; use the original method for those. The original Firebase password/verification links, Google methods where configured, and account data remain unchanged.
- **OTP-first new account signup is not included.** The production fresh-registry invariant requires every native account to have a verified Firebase UID. A new Auth0-only native owner, without a separately reviewed multi-issuer migration and age/onboarding validation, would break that startup invariant and risk ambiguous ownership. This pilot intentionally leaves that invariant intact.
- The official tenant, real sender, and provider acceptance remain unverified until a controlled mailbox test. Auth0's built-in email delivery is suitable only for test use and does not establish public-production deliverability.

## Provider setup prerequisites (do not change production by copying this list alone)

Use an explicitly approved Auth0 Free tenant, with no paid subscription or billing setup. Review actual Dashboard limits and email configuration before activating.

1. Create a **dedicated Regular Web Application**. Use the managed Auth0 tenant domain, RS256 ID tokens, Authorization Code grant, and confidential client authentication via client-secret POST. Disable refresh/offline and password grant methods not needed by this app. Enable New Universal Login and the **Passwordless Email** connection for the dedicated app, choosing the one-time **code**, not magic-link or SMS. Do not enable unrelated social/database connections for this dedicated app.
2. Configure one exact callback URL: `https://bot-assistant-umarmukthar03.onrender.com/auth/auth0/callback`. Allowed Web Origin if requested: `https://bot-assistant-umarmukthar03.onrender.com`. Optional allowed logout return: `https://bot-assistant-umarmukthar03.onrender.com/chattpg/`; the pilot uses local workspace logout and always requests a genuinely fresh hosted authentication (`connection=email`, `prompt=login`, `max_age=0`), rather than automatically inheriting an Auth0 SSO session.
3. Review test-only recipient controls, brute-force protection, Auth0 rate limits, and an approved free sender. The locally approved test-account list prevents unapproved ChatTPG identity linking/access; **it does not restrict direct public requests to a separately configured Auth0 tenant**. Keep the provider isolated and review provider-side signup/abuse controls before use. Do not widen mail volume or public availability merely because a Free tenant exists.
4. Create a separate Machine-to-Machine application for Auth0 Management API with **only** `read:users` permission (no create/update/delete, token retrieval, grants, or broad administrative scope). It verifies the current exact Auth0 subject, verified email, single passwordless-email identity and block status. Auth0 documents that its own Management API tokens do not count toward the general M2M token quota; tenant access and API rate limits still apply. Retain a properly scoped short-lived service token; never paste one into the browser or chat.
5. Verify that the existing Firebase original-method sign-in is healthy, the registry is durable, and the existing configuration encryption key works. Do not create a second identity authority or change the original Firebase project.

Official references:
- [Auth0 Passwordless with Universal Login](https://auth0.com/docs/authenticate/passwordless/passwordless-with-universal-login)
- [Auth0 Passwordless Email (test delivery and Universal Login)](https://developer.auth0.com/resources/labs/authentication/passwordless-with-email)
- [Auth0 Authorization Code Flow with PKCE](https://auth0.com/docs/get-started/authentication-and-authorization-flow/authorization-code-flow-with-pkce)
- [Auth0 User Account Linking](https://auth0.com/docs/manage-users/user-accounts/user-account-linking)
- [Management API tokens and the M2M quota](https://support.auth0.com/center/s/article/Do-Management-API-tokens-count-towards-my-M2M-token-quota)
- [Auth0 Management API production tokens](https://auth0.com/docs/secure/tokens/access-tokens/management-api-access-tokens/get-management-api-access-tokens-for-production)

## Server configuration

The existing Free hosted service and its current exact HTTPS origin are reused. Do not create new paid resources. Set secrets only through the reviewed hosting secret-management mechanism, never in Git, screenshots, command output, chat, or frontend configuration.

| Variable | Purpose |
| --- | --- |
| CHATTPG_AUTH0_EMAIL_MODE | `linked-existing` only; missing/empty means disabled |
| CHATTPG_AUTH0_ISSUER | Exact actual managed tenant HTTPS issuer, including trailing slash |
| CHATTPG_AUTH0_CLIENT_ID | Dedicated regular web app client ID |
| CHATTPG_AUTH0_CLIENT_SECRET | Dedicated regular web app secret |
| CHATTPG_AUTH0_MANAGEMENT_ID | Dedicated M2M application ID |
| CHATTPG_AUTH0_MANAGEMENT_SECRET | Dedicated read:users M2M secret |
| CHATTPG_AUTH0_EMAIL_TEST_ACCOUNTS | Exact comma-separated approved existing test addresses, at most ten; empty/invalid denies activation |
| CHATTPG_AUTH0_EMAIL_REVIEWED_ORIGIN | Exact app origin, no trailing slash |
| CHATTPG_AUTH0_FREE_PLAN_REVIEWED | `1` only after Free/no-billing review |
| CHATTPG_AUTH0_EMAIL_PROVIDER_REVIEWED | `1` only after approved sender/recipient/delivery review |
| CHATTPG_AUTH0_CONNECTION_REVIEWED | `1` only after dedicated email-only app and signup/abuse controls reviewed |
| CHATTPG_AUTH0_STATUS_SCOPE_REVIEWED | `1` only after exact separate read:users scope review |
| BOT_CONFIG_KEY | Existing reviewed encryption key (already used by durable hosting); do not rotate simply to enable this pilot |

Activation requires the existing reviewed durable Firebase **fresh** mode with extended native sessions. It initializes separate pilot-only tables; no change to existing account rows or Firebase UID ownership. With the mode turned off, Auth0 routes are unavailable and old `a0.` sessions are not accepted; regular Firebase users and legacy tables still load. The separate link table remains as metadata; it cannot mint a Firebase identity. A changed issuer or Firebase project requires explicit migration review.

## Verification and deployment gates

Before any public deployment, run:
- `python -m unittest tests.test_auth0_email tests.test_auth0_email_http -v`: signed synthetic ID tokens, immutable provider binding, collision and status checks, replay/CSRF, final confirmation and same-browser account-switch cancellation, logout/disable behavior on actual loopback HTTP handlers.
- `node --test tests/test_auth0_email_flow.mjs tests/test_google_redirect_guard.mjs`: explicit first-party reauthentication flow, unchanged regular and disabled flow, no stale provider return.
- The dedicated built-guest Chromium fixture `python -m tests.browser_auth0_email`: real HTTPS browser at desktop/mobile viewport sizes with only local synthetic provider responses. Set `OXYGEN_TEST_CHROMIUM` to the reviewed runner. The test's fake provider hostname is mapped strictly to its own loopback TLS fixture; it does not access an Auth0 tenant.
- The full existing build, backend test, provider/auth/QR/browser suites and CI gate.

Actual test-mail acceptance happens separately on the official managed tenant: confirm plan and sender, allow only the explicitly approved test account, reauthenticate through existing Firebase controls, verify and enter the real email code **on Auth0**, then confirm the linked workspace and sign out/re-enter using the new option. Do not paste the verification code or secrets into chat or ChatTPG. Test unlink, original sign-in and configuration disable/rollback. Never declare mailbox delivery, free-tier availability, or production approval from fixtures alone.
