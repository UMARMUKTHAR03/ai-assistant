"""Common pointer path for live workspace sidebar controls (no JS injection)."""


def sidebar_target(page, selector):
    if selector == "#account-settings":
        page.locator("#account-menu-trigger").click()
        return page.locator("#account-menu-panel").get_by_role("button", name="Settings", exact=True)
    return page.locator(selector)
