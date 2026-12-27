# Verified partial release scope
The published hosted web app uses its existing Render service and account
configuration. This release intentionally keeps hosted Chromium browser
control disabled (BOT_HOSTED_BROWSER_ENABLED=0 in Dockerfile.render) until
the actual Render runtime supports the non-root Chromium sandbox. Public
keyword search, approved provider quotas and verified safe external links
remain separate available functionality. No browser session, screenshots,
managed page navigation, page evidence, or Take over control can be started
while disabled. No sandbox weakening or alternate cloud provider is used.

Prior CI A/B diagnosis (run 52089324592 / job 161064114142) returned default
Docker launch 1 (namespace denied), official Playwright profile launch 0.
This is CI evidence only, not a Render result. Mandatory image workflow
runs the actual sandboxed Chromium fixture under the pinned official
deny-by-default CI runtime profile, with the production-disabled state
independently checked and fixture-only enablement. All previous checks
remain mandatory; CI profile is not a runtime setting in Render. The real
hosted runtime still requires an independent approved safe probe and
acceptance before enabling hosted control. The diagnostic branch A/B failure
is not rewritten or treated as a pass.

Live voice retains existing language-confidence/recognition safeguards;
reliable automatic Tamil/English voice conversation is not verified and
not claimed. Local native Windows Notepad pilot retains its existing
explicit selection, permission review, supported operations, scope and
Stop; not arbitrary desktop control. No new credentials, paid services,
hidden control or probe endpoints are introduced.
