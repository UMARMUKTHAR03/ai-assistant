"""Use the actual mobile sidebar, never the retired bottom tabs."""
def sidebar(page):
    if page.evaluate("matchMedia('(max-width:42rem)').matches"):
        if not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
            page.locator("#sidebar-toggle").tap()
    return page.locator("#sidebar")

def sidebar_action(page,selector):
    sidebar(page)
    node=page.locator(selector)
    node.tap() if page.evaluate("matchMedia('(max-width:42rem)').matches") else node.click()

def sidebar_more(page,name):
    sidebar(page)
    node=page.locator("#sidebar-more-btn");mobile=page.evaluate("matchMedia('(max-width:42rem)').matches")
    node.tap() if mobile else node.click()
    node=page.locator("#sidebar-more-menu").get_by_role("button",name=name,exact=True)
    node.tap() if mobile else node.click()

def search_action(page,name):
    sidebar(page)
    page.locator("#sidebar-search-btn").click()
    dialog=page.locator("dialog[open]")
    dialog.get_by_role("searchbox").fill(name)
    dialog.get_by_role("button",name=name,exact=False).first.click()
