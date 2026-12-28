"""Signed-in Plugins list → connector → breadcrumb. Loopback fixtures only."""
import os
from pathlib import Path

from playwright.sync_api import expect
from tests import browser_workspace_entry as entry


def exercise(page, width, height, touch):
    page.set_default_timeout(15000)
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    posts=[]
    page.on("request", lambda req: posts.append(req.url) if req.method=="POST" and "provider-auth" in req.url else None)
    if touch: page.locator("#sidebar-toggle").click()
    page.locator("#sidebar-plugins-btn").click()
    view=page.locator("#plugins-view")
    search=view.get_by_role("searchbox", name="Search plugins")
    drive=view.locator('[data-plugin-id="google-drive"]')
    title=view.get_by_role("heading",name="Plugins",exact=True)
    expect(view.locator(".directory-entry")).to_have_count(10)
    if not touch:
        metrics={key: el.evaluate("""el=>{const r=el.getBoundingClientRect(),s=getComputedStyle(el);
          return [r.x,r.y,r.width,r.height,s.fontSize,s.fontWeight].map(x=>typeof x==='number'?Math.round(x):x)}""")
          for key,el in [("title",title),("search",search),("add",view.locator("#plugins-view-config")),
                         ("plugins",view.get_by_role("tab",name="Plugins",exact=True)),
                         ("skills",view.get_by_role("tab",name="Skills",exact=True))]}
        print("Desktop geometry [x,y,w,h,font,weight]:", metrics, flush=True)
        assert metrics["title"][3:]==[36,"24px","500"]
        assert metrics["add"][2:4]==[80,36] and metrics["search"][2]==187
        assert metrics["plugins"][2:]==[80,36,"14px","500"] and metrics["skills"][2:4]==[66,36]
        assert metrics["add"][0]-sum((metrics["search"][0],metrics["search"][2]))==24
    search.fill("Google Drive")
    expect(view.locator(".directory-entry")).to_have_count(1)
    expect(drive).not_to_contain_text("Unavailable",ignore_case=True)
    drive.click()
    detail=view.get_by_role("dialog",name="Google Drive",exact=True)
    expect(detail.get_by_role("navigation",name="Breadcrumb")).to_be_visible()
    expect(detail.get_by_role("heading",name="Google Drive",level=1)).to_be_visible()
    expect(detail.get_by_role("heading",name="Information")).to_be_visible()
    expect(detail).to_contain_text("hosted authorization for this service has not been configured")
    expect(detail.get_by_text("Capabilities",exact=True)).to_be_visible()
    expect(detail.get_by_text("ChatTPG (workspace connector)",exact=True)).to_be_visible()
    expect(detail.get_by_role("button",name="Connect with Google")).to_have_count(0)
    expect(detail.locator('input[type=password]')).to_have_count(0)
    expect(search).to_be_hidden()
    assert detail.evaluate("e=>e.scrollWidth <= e.clientWidth+1")
    if os.environ.get("CHATTPG_PLUGIN_EVIDENCE"):
        page.screenshot(path=str(Path(os.environ["CHATTPG_PLUGIN_EVIDENCE"])/f"plugins-{width}-detail.png"))
    detail.get_by_role("button",name="Plugins",exact=True).click()
    expect(drive).to_be_focused();expect(search).to_have_value("Google Drive")
    drive.click();detail.get_by_role("button",name="Plugins",exact=True).press("Escape")
    expect(drive).to_be_focused()
    if os.environ.get("CHATTPG_PLUGIN_EVIDENCE"):
        page.screenshot(path=str(Path(os.environ["CHATTPG_PLUGIN_EVIDENCE"])/f"plugins-{width}-list.png"))
    # Real action may only appear after separately verified, opt-in Drive state.
    page.evaluate("window.account.driveOAuth=true")
    page.route("**/provider-auth/drive/state",lambda r:r.fulfill(json={"connected":False,"maxBytes":1048576}))
    drive.click()
    expect(detail.locator("header").get_by_role("button",name="Connect with Google")).to_be_visible()
    expect(detail).to_contain_text("Not connected.")
    expect(detail.get_by_role("button",name="Disconnect")).to_have_count(0)
    if not touch:
        name=detail.get_by_role("heading",name="Google Drive",level=1).bounding_box()
        connect=detail.locator("header").get_by_role("button",name="Connect with Google").bounding_box()
        print("Desktop detail title/action:",name,connect,flush=True)
        assert abs(name["x"]-662)<1 and abs(name["y"]-76)<1
        assert abs(connect["x"]-1213)<1 and abs(connect["y"]-84)<1
        assert round(connect["width"])==97 and round(connect["height"])==36
    detail.get_by_role("button",name="Close",exact=True).click()
    expect(drive).to_be_focused()
    assert not posts, "Opening detail must never initiate a provider action"
    print(f"PASS {width}x{height}: list/search, same-workspace detail, breadcrumb/Escape restore, opt-in-only action, no external connections",flush=True)


if __name__=="__main__":
    entry.exercise=exercise
    entry.run(((1600,900,False),(390,844,True)))
