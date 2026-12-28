"""Exercise screen guidance, camera lifecycle, task approval and mail export locally."""

from email import policy
from email.parser import BytesParser
import secrets
import shutil
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from scripts.navigation import url, shots


def expand_skydive(page):
    """Verify the slim launcher, then open the separate visual tool surface."""
    sky = page.locator("#skydive")
    expect(sky).to_be_visible()
    expect(sky).to_have_class("mini")
    field = sky.get_by_role("textbox", name="Control computer", exact=True)
    expect(field).to_be_visible()
    expect(sky.get_by_role("button", name="Speak one reviewed action", exact=True)).to_be_visible()
    expect(sky.get_by_role("button", name="Expand Skydive", exact=True)).to_have_count(0)
    expect(sky.locator(".sky-body")).to_be_hidden()
    quick = sky.locator(".sky-quick-tools")
    compact_close = quick.get_by_role("button", name="Stop and hide composer", exact=True)
    touch = page.evaluate("matchMedia('(pointer:coarse)').matches")
    if touch:
        field.tap()
    else:
        sky.locator("form").hover()
    expect(quick).to_have_css("opacity", "1")
    expect(quick).to_have_css("pointer-events", "auto")
    assert compact_close.evaluate("""el => {
        const r=el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
    }"""), "Revealed compact stop is not a reachable hit target"
    # Visual tools are explicitly opened from the visible attachment menu;
    # this never requests media permission and does not require force-clicks.
    act = lambda ctl: ctl.tap() if touch else ctl.click()
    menu = page.locator("#attachment-menu")
    if not menu.is_visible():
        act(page.locator("#attach"))
    visual = menu.get_by_role("button", name="Skydive visual tools", exact=True)
    expect(visual).to_be_visible()
    # A short/desktop viewport clips later items in the scrollable menu.
    # Perform the normal browser scroll a non-forced click also requires,
    # then ensure its center is genuinely within the visible hit region.
    visual.scroll_into_view_if_needed()
    expect(visual).to_be_in_viewport()
    assert visual.evaluate("""el => {
        const r=el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
    }"""), "Visual tools row is not a reachable hit target"
    act(visual)
    expect(sky.locator(".sky-body")).to_be_visible()
    expect(sky).not_to_have_class("mini")
    expect(sky.locator(".sky-frame img")).to_have_count(0)
    expect(sky.locator(".sky-frame video")).to_have_count(0)

def check(browser):
    page = browser.new_page(viewport={"width": 1366, "height": 768}, permissions=["camera", "microphone"])
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    screenshot = page.screenshot()
    page.fill("[name=name]", "QA")
    page.fill("[name=email]", secrets.token_hex(10) + "@example.org")
    page.fill("[name=password]", secrets.token_urlsafe())
    page.click("form button[type=submit]")
    page.wait_for_selector("#message:enabled")
    page.wait_for_selector("#mic:enabled")
    page.keyboard.press("Control+Space")
    expand_skydive(page)
    ask = page.locator("#skydive input[type=text]")
    ask.fill("Find voice settings")
    ask.press("Enter")
    expect(page.locator(".sky-result")).to_contain_text("Settings")
    expect(page.locator(".sky-point")).to_have_count(1)
    page.locator(".sky-result").get_by_role("button",name="Do it",exact=True).click()
    page.wait_for_selector("#full-settings-view")
    page.click("#full-settings-back")
    page.keyboard.press("Escape")
    page.click("#sky-open")
    expand_skydive(page)
    with page.expect_file_chooser() as chooser:
        page.get_by_role("button", name="Image or video", exact=True).click()
    chooser.value.set_files({"name": "sample.png", "mimeType": "image/png", "buffer": screenshot})
    page.wait_for_selector(".sky-frame img")
    ask.fill("Find Email")
    ask.press("Enter")
    page.wait_for_selector(".sky-pin", timeout=30000)
    expect(page.locator(".sky-result")).to_contain_text("Email")
    page.screenshot(path=shots / "skydive.png")
    page.locator(".sky-media-controls").get_by_text("Enlarge").click()
    page.locator(".sky-zoom").get_by_text("Actual size").click()
    page.wait_for_selector(".sky-scroller.full .sky-pin")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    expect(page.locator(".sky-frame canvas")).to_have_count(0)
    page.click('#skydive [aria-label="Close Skydive"]')
    print("Guidance, local action, label recognition, annotations and stop passed")

    page.click("#dot-mode-btn")
    page.wait_for_selector("#dot-remind")
    page.wait_for_timeout(350)
    page.screenshot(path=shots / "dot-tools.png")
    request = "Remind me to water my plants in 15 minutes every day"
    page.fill("#message", request)
    page.click("#send")
    expect(page.locator(".dot-form textarea")).to_have_value("water my plants")
    expect(page.locator(".dot-form select").last).to_have_value("1440")
    page.keyboard.press("Escape")
    expect(page.locator("#message")).to_have_value(request)
    assert not page.request.get(url + "api/tasks").json()["tasks"]
    page.click("#send")
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_selector(".dot-form")
    page.wait_for_timeout(400)
    page.screenshot(path=shots / "review-task.png")
    page.click(".dot-form .primary")
    expect(page.locator("#message")).to_have_value("")
    (task,) = page.request.get(url + "api/tasks").json()["tasks"]
    assert task["intervalMinutes"] == 1440 and task["enabled"]
    page.set_viewport_size({"width": 1366, "height": 768})
    page.click("#profile-identity")
    page.get_by_role("button", name="water my plants").first.click()
    with page.expect_download() as calendar:
        page.get_by_text("Add to calendar", exact=True).click()
    contents = Path(calendar.value.path()).read_text()
    assert "RRULE:FREQ=DAILY;INTERVAL=1" in contents and "SUMMARY:water my plants" in contents
    page.keyboard.press("Escape")
    summary = page.locator("#profile-open")
    expect(summary).to_have_attribute("aria-expanded", "true")
    summary.click()
    expect(summary).to_have_attribute("aria-expanded", "false")
    expect(page.locator("#profile-details")).to_be_hidden()
    page.fill("#message", "7 + 88")
    page.click("#send")
    page.locator("#messages .assistant").last.hover()
    page.click('#messages [aria-label="Draft email"]')
    page.fill('.dot-form [aria-label="Subject"]', "Project — review")
    with page.expect_download() as saved:
        page.click(".dot-form .primary")
    draft = BytesParser(policy=policy.default).parsebytes(Path(saved.value.path()).read_bytes())
    assert (
        draft["Subject"] == "Project — review"
        and "95" in draft.get_content()
        and draft["X-Unsent"] == "1"
    )
    page.keyboard.press("Escape")
    print("Explicit approval, daily schedule and editable email download passed")

    page.set_viewport_size({"width": 390, "height": 844})
    page.click("#call-open")
    page.wait_for_selector("#call-panel[data-phase=Listening]")
    page.click("#call-mute")
    expect(page.locator("#call-panel")).to_have_attribute("data-mode", "dot")
    # TOD has three primary header controls. Its genuine call options are
    # accessible through More; there is no standalone Options header button.
    more = page.locator("#assistant-menu")
    options = more.locator("#call-options-toggle")
    camera = more.locator("#call-video")
    expect(page.locator(".header-actions > :visible")).to_have_count(3)
    expect(options).to_be_hidden()
    expect(camera).to_be_hidden()
    expect(page.locator("#call-mute")).to_have_attribute("aria-pressed", "true")

    def open_call_options():
        if not more.evaluate("node => node.open"):
            more.locator("summary").click()
        expect(options).to_be_visible()
        if options.get_attribute("aria-expanded") != "true":
            options.click()
        expect(options).to_have_attribute("aria-expanded", "true")
        expect(camera).to_be_visible()

    for selector in (".call-preview button", "#call-minimize", "#call-end"):
        # Open the real visible More → Call options hierarchy before each
        # explicit camera choice. Activation closes the menu, not the call.
        open_call_options()
        camera.click()
        page.locator("#visual-choice").get_by_text("Camera", exact=True).click()
        page.wait_for_selector(".call-preview video")
        page.wait_for_function("() => (document.querySelector('.call-preview video')?.readyState >= 2)")
        track = page.evaluate_handle(
            "document.querySelector('.call-preview video').srcObject.getVideoTracks()[0]"
        )
        assert track.evaluate("t=>t.readyState") == "live"
        assert page.evaluate("window.callFrame()?.startsWith('/9j/')")
        if selector == "#call-minimize":
            open_call_options()
        page.click(selector)
        expect(page.locator(".call-preview")).to_be_hidden()
        assert track.evaluate("t=>t.readyState") == "ended"
        assert page.evaluate("window.callFrame()===undefined")
        if selector == "#call-minimize":
            page.click("#call-restore")
            expect(options).to_have_attribute("aria-expanded", "false")
            expect(options).to_be_hidden()
            expect(camera).to_be_hidden()
            expect(page.locator("#call-mute")).to_have_attribute("aria-pressed", "true")
    assert not errors, errors
    print("Visual frames and camera release after Stop sharing, Minimize and End Call passed")


if __name__ == "__main__":
    with sync_playwright() as pw:
        executable = None if Path(pw.chromium.executable_path).is_file() else shutil.which("chromium")
        browser = pw.chromium.launch(
            executable_path=executable,
            args=["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
        )
        try:
            check(browser)
        finally:
            browser.close()
