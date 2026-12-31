"""Responsive workspace surfaces: no provider or account changes."""
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(page, width, height, touch):
    page.set_default_timeout(20000)
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    page.evaluate("window.prefsReady")
    def rail():
        if touch and not page.evaluate("document.body.classList.contains('mobile-sidebar-open')"):
            page.locator("#sidebar-toggle").click()
    def measure(selector):
        return page.locator(selector).evaluate("""e=>{const r=e.getBoundingClientRect(),c=getComputedStyle(e);return {x:r.x,y:r.y,w:r.width,h:r.height,font:c.fontSize,line:c.lineHeight,weight:c.fontWeight}}""")
    def near(item,target,keys="xywh",tol=1):
        for key,value in zip(keys,target):assert abs(item[key]-value)<=tol,(key,item,target)
    # The editor and its surrounding shell expose just one continuous focus edge.
    editor=page.locator("#message");editor.click()
    expect(editor).to_have_css("outline-style","none")
    box=page.locator(".composer-stack")
    expect(box).to_have_css("outline-style","none")
    expect(box).to_have_css("border-top-width","1px")
    expect(box).to_have_css("border-top-color",editor.evaluate("e=>getComputedStyle(e).color"))
    expect(box).to_have_css("box-shadow","none")
    page.locator("#attach").focus();page.keyboard.press("Shift+Tab");expect(editor).to_be_focused()
    expect(box).to_have_css("border-top-color",editor.evaluate("e=>getComputedStyle(e).color"))
    page.emulate_media(forced_colors="active")
    expect(box).to_have_css("outline-style","solid");expect(box).to_have_css("outline-width","2px")
    page.emulate_media(forced_colors="none");expect(box).to_have_css("outline-style","none")
    rail()
    if not touch:
        for selector,x in (("#sidebar-search-btn",182),("#sidebar-close-btn",218)):
            near(measure(selector),(x,8,36,36))
        for selector,y in (("#new-chat-btn",60),("#dot-mode-btn",96),("#sidebar-space-btn",132),("#sidebar-plugins-btn",168),("#sidebar-more-btn",204)):
            box=measure(selector)
            near(box,(3,y,229 if selector=="#sidebar-space-btn" else 237,35))
            assert (box["font"],box["line"],box["weight"])==("14px","20px","400")
    page.locator("#sidebar-more-btn").click()
    more=page.locator("#sidebar-more-menu")
    expect(more).to_be_visible()
    assert more.get_by_role("button",name="Maps").count()==1
    if not touch:
        box=measure("#sidebar-more-menu")
        print("More",box,flush=True)
        near(box,(245,194,188,253),tol=2)
        for i,button in enumerate(more.locator("button:visible").all()):
            rect=button.bounding_box()
            near({"x":rect["x"],"y":rect["y"],"w":rect["width"],"h":rect["height"]},(255,[204,240,276,312,348,401][i],168,36),tol=2)
    else:
        assert more.locator("button:visible").first.bounding_box()["height"]>=44
    page.keyboard.press("Escape")
    expect(more).to_be_hidden()
    rail()
    page.locator("#sidebar-space-btn").click()
    space=page.locator("#space-view")
    expect(space).to_be_visible()
    search=space.locator(".ws-search-field input");search.click()
    expect(search).to_have_css("outline-style","none")
    frame=space.locator(".ws-search-field")
    expect(frame).to_have_css("outline-style","solid")
    expect(frame).to_have_css("outline-width","2px")
    expect(frame).to_have_css("outline-offset","-2px")
    if not touch:
        print("Space",measure("#space-view header h2"),flush=True)
        near(measure("#space-view header h2"),(309,60),keys="xy",tol=2)
        # The fresh 1600px reference defines relative tab offsets; the
        # workspace origin changes with the measured sidebar/window width.
        origin=measure("#space-view header h2")["x"]
        for label,offset,w in (("Suggested",0,100.6),("All",104.6,50.4),("Spaces",159,76.9),
                               ("Pages",256.9,70.7),("Slides",331.5,70.5),("Sheets",406,75.4),
                               ("Images",485.4,79.3),("Sites",568.8,63.4),("Meetings",636.1,92.8)):
            button=space.get_by_role("button",name=label,exact=True)
            b=button.bounding_box()
            assert abs(b["x"]-origin-offset)<=2 and abs(b["width"]-w)<=2 and abs(b["y"]-112)<=2 and abs(b["height"]-36)<=2,(label,b)
        for label in ("Grid view","List view"):
            b=space.get_by_role("button",name=label,exact=True).bounding_box()
            assert b["y"]==112 and b["width"]==b["height"]==36,(label,b)
    else:
        assert space.get_by_role("button",name="Suggested",exact=True).bounding_box()["height"]>=44
    space.get_by_role("button",name="All",exact=True).click()
    assert space.get_by_role("button",name="All",exact=True).get_attribute("aria-pressed")=="true"
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    space.get_by_role("button",name="Back to chat").click()
    rail()
    page.locator("#sidebar-plugins-btn").click()
    plugins=page.locator("#plugins-view")
    expect(plugins).to_be_visible()
    search=plugins.locator("#plugins-search");search.click()
    expect(search).to_have_css("outline-style","solid")
    expect(search).to_have_css("outline-width","2px")
    expect(search).to_have_css("outline-offset","-2px")
    if not touch:
        heading=measure("#plugins-view .space-header h2")
        print("Plugins heading",heading,flush=True)
        near(heading,(428,60),keys="xy",tol=2)
        assert heading["font"]=="24px" and abs(heading["h"]-36)<=1
        for label,expected in (("Plugins",80),("Skills",66)):
            b=plugins.get_by_role("tab",name=label,exact=True).bounding_box()
            assert abs(b["width"]-expected)<=1 and abs(b["height"]-36)<=1,b
    # Conditional/local tools are listed honestly even when not currently enabled.
    expect(plugins.locator(":scope > .directory-disclaimer")).to_have_text(
        "ChatTPG workspace tools and connectors. Availability depends on your installation and separate provider authorization.")
    tools=plugins.locator(".directory-entry")
    expect(tools).to_have_count(10)
    assert set(tools.evaluate_all("rows => rows.map(row => row.dataset.pluginId)"))=={
        "google-drive","gmail","google-calendar","outlook","github","web_search","browser","slack","scheduler","voice_tts"}
    expect(plugins.locator(".directory-reference-row")).to_have_count(0)
    archive=plugins.get_by_role("tab",name="Reference directory archive",exact=True)
    expect(archive).to_be_visible()
    expect(archive).to_have_attribute("aria-selected","false")
    plugins.get_by_role("tab",name="Skills",exact=True).click()
    expect(plugins.get_by_role("searchbox",name="Search skills")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    # TOD reuses the actual workspace composer; check it directly instead of
    # assuming the guest/ordinary chat CSS applies in that mode.
    if touch:
        page.locator("#plugins-view-back").click()
        expect(page.locator(".chat")).to_be_visible()
    rail();page.locator("#dot-mode-btn").click()
    expect(page.locator(".chat")).to_have_attribute("aria-label","TOD chat")
    expect(editor).to_be_visible();editor.click();expect(editor).to_be_focused()
    tod_box=page.locator(".composer-stack")
    expect(tod_box).to_have_css("outline-style","none");expect(tod_box).to_have_css("border-top-width","1px")
    expect(tod_box).to_have_css("border-top-color",editor.evaluate("e=>getComputedStyle(e).color"))
    page.emulate_media(forced_colors="active");expect(tod_box).to_have_css("outline-style","solid");expect(tod_box).to_have_css("outline-width","2px")
    page.emulate_media(forced_colors="none");expect(tod_box).to_have_css("outline-style","none")
    print(f"PASS {width}x{height}: measured shared surfaces, local navigation, truthful directory, TOD composer focus",flush=True)


if __name__ == "__main__":
    entry.exercise=exercise
    entry.run(((1363,936,False),(390,844,True),(320,568,True)))
