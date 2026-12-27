"""Run the actual hosted browser worker inside the final image as its service user.

A harmless inline fixture needs no public network or account. Verify the production
sandbox remains enabled through the same worker, scripts remain disabled, and the
browser is completely closed afterwards. Do not weaken the sandbox to pass CI.
"""
import os
import shutil
from pathlib import Path
from backend.browser_agent import DotBrowserManager

assert os.geteuid() != 0, "Hosted browser smoke check requires the service user"
assert os.getenv("BOT_HOSTED") == "1", "Hosted browser mode required"
assert shutil.which("chromium"), "Missing server Chromium"
assert Path("/usr/lib/chromium/chrome-sandbox").is_file(), "Missing Chromium sandbox"
manager = DotBrowserManager()
assert manager.hosted
try:
    def fixture(page):
        page.set_content("<title>ChatTPG browser smoke</title><p>Hosted reader check</p>"
                         "<script>document.title='unsafe script ran'</script>")
        assert page.title() == "ChatTPG browser smoke", "Hosted scripts must be disabled"
        return page.locator("p").inner_text()

    assert manager._submit(fixture) == "Hosted reader check"
    assert manager.status()["active"] and manager.status()["restricted"]
    assert manager.screenshot().startswith(b"\xff\xd8")
finally:
    manager.close()
assert not manager.status()["active"], "Hosted browser was not cleaned up"
print("PASS: non-root sandboxed hosted worker, script restriction, screenshot, cleanup")
