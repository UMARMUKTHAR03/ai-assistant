# Using the ChatTPG workspace

ChatTPG is an independent web assistant. The signed-in workspace supports private chat history, projects, files and reviewed assistant actions. Available models and tools depend on the local or hosted configuration; this guide does not promise every optional capability is enabled.

## Chat and your model

1. **New chat** starts a separate thread. A first successful reply becomes a saved conversation. Refresh retains the saved conversation or the selected project, and the history list retains account scope.
2. Open the composer model menu to choose the Free Demo or a connected provider model. Use **Manage Providers** to enter your own supported API key privately, retrieve its actual available models and connect. Do not paste a key into a message. The Free Demo is limited, with no automatic paid fallback.
3. Review any explicit data-sharing notice before sending. Attachments and earlier context are not silently forwarded to shared demo text. Personal API usage and capability depend on the selected provider.
4. A failed or interrupted eligible text-only turn can offer explicit **Recover text** or **Discard**. A recovered draft is not automatically resent; review the conversation before sending again. Temporary Chat and attachment material are excluded.

See [personal key setup](UNIFIED_PROVIDER_KEYS.md) and [local installation](LOCAL_RUNTIME.md).

## Projects, files and current information

- Open **Space** to find projects, private files, supported creation/editing, and the appropriate export tools. Select the intended project before sending. Project-specific drafts and URLs preserve the selected project; an unavailable project does not silently file a message in General.
- File upload limits depend on storage: the existing durable hosted path accepts up to 1 MiB per durable upload, while local workspace storage accepts up to 25 MiB. Separate guest and conversion paths have their own limits. Hosted PDF extraction remains disabled; supported local processing and file download are distinct.
- Public-source research is a separate explicitly selected capability. Check the dated source links. Unsupported or unavailable current data produces an honest notice, not a guessed answer or a paid fallback.
- **Plugins** lists genuine workspace tools and a broader informational catalog. An informational listing is not an installed connector. A connector must be configured and authorized before account data can be accessed.

## Microphone and TOD call

Use the microphone to dictate, press Stop, and review the editable draft. A browser permission does not authorize a provider automatically. Normal Chat Voice and TOD calls use the configured, consented speech path. TOD conversation history is bound to its original thread.

Start the TOD call in its own workspace. If you explicitly enable audio continuity for that call, a small active indicator remains in the sidebar while you open other workspace pages or browser tabs. Mute or End remains available. If the microphone is unavailable, the status reports that condition rather than falsely staying active. Return to TOD and explicitly retry. Website code cannot guarantee physical mobile OS background audio or real provider availability.

## Sky Dive and browser

Open the scoped **Control computer** entry. Type or dictate a supported action; reviewed external destinations and consequential local companion actions require the appropriate authorization. Stop/End cancels pending actions and unused reserved tabs. The website does not provide arbitrary system-wide automation, and full hosted interactive Chromium remains unavailable on the current Free service. The optional Windows companion requires local setup and physical review.

Read [Sky Dive scope](SKYDIVE.md), [Windows companion](SKYDIVE-WINDOWS-COMPANION.md) and [mobile web boundaries](MOBILE_WEB.md).

## Settings and privacy

The account menu provides Settings, logged-in account actions and available preferences. Sign out when finished. Provider keys and protected user data must not be committed, published in screenshots, or shared in chat. Review [known limitations](KNOWN_LIMITATIONS.md) and [verification evidence](VERIFICATION.md) before assuming a capability is live.

See the [current fixture gallery](screens/README.md). These rendered desktop and phone-sized examples use disposable accounts and simulated provider/media data, not a personal or production conversation.
