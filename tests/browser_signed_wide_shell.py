"""Measured layout at the two observed CSS viewport widths, not OS image pixels."""
from pathlib import Path
import os
from playwright.sync_api import expect
from tests import browser_workspace_entry as entry

def exercise(p,w,h,touch):
    p.wait_for_function("()=>window.account && !input.disabled")
    p.evaluate("window.prefsReady")
    p.evaluate("savePreferences({theme:'black'})")
    selected=p.locator("#new-chat-btn")
    expect(selected).to_have_attribute("aria-current","page")
    rail=p.locator("#sidebar")
    assert abs(rail.bounding_box()["width"]-({1600:312,1363:260}[w]))<=1
    for loc in (selected,p.locator("#sidebar-more-btn")):
        box=loc.bounding_box()
        print(w,"nav",(box["x"],box["width"],box["height"]),loc.evaluate("e=>{const c=getComputedStyle(e);return [c.color,c.fontFamily,c.fontWeight,c.borderRadius,c.backgroundColor,c.padding]}"),flush=True)
        assert abs(box["x"]-3)<=.5 and abs(box["width"]-({1600:289,1363:237}[w]))<=.65 and box["height"]==35
        for prop,value in {"font-weight":"400","font-size":"14px","border-radius":"8px",
                           "color":"rgb(237, 237, 237)" if loc==selected else "rgb(190, 190, 190)","padding":"6px 8px 6px 10px"}.items():
            expect(loc).to_have_css(prop,value)
        assert "ui-sans-serif" in loc.evaluate("e=>getComputedStyle(e).fontFamily")
    expect(selected).to_have_css("background-color","rgba(255, 255, 255, 0.1)")
    # Every small sidebar glyph is a real decorative, independent SVG and
    # retains the measured theme colour and existing named button semantics.
    for button,href in (("#new-chat-btn","#icon-sidebar-newchat"),("#dot-mode-btn","#icon-sidebar-tod"),
                        ("#sidebar-space-btn","#icon-sidebar-space-stack"),("#sidebar-plugins-btn","#icon-sidebar-plugins-tiles"),("#sidebar-more-btn","#icon-sidebar-more-dots")):
        glyph=p.locator(button).locator(".ui-icon").first
        expect(glyph).to_be_visible()
        expect(glyph).to_have_attribute("aria-hidden","true")
        expect(glyph.locator("use")).to_have_attribute("href",href)
        expect(glyph).to_have_css("stroke","rgb(237, 237, 237)" if button=="#new-chat-btn" else "rgb(190, 190, 190)")
        expect(glyph).to_have_css("fill","none")
        box=glyph.bounding_box();row=p.locator(button).bounding_box()
        assert box and row and abs(box["width"]-20)<=.5 and abs(box["height"]-20)<=.5,(button,box)
        assert abs(box["x"]-row["x"]-10)<=.5,(button,box,row)
        assert glyph.evaluate("el=>{const r=el.getBBox();return r.width>0 && r.height>0}")
    # The distinct small TOD launcher retains its transparent outline and
    # two smiling eye arcs. Desktop and mobile now share that approved symbol.
    assert p.locator("symbol#icon-sidebar-tod path[fill='none'][stroke-width='1.6']").count()==1
    assert p.locator("symbol#icon-sidebar-tod path[fill='none'][stroke-linecap='round'][stroke-width='1.8']").count()==2
    # Compatibility name must reference only the canonical symbol, never
    # retain the superseded independent geometry. The mobile launcher must
    # use that same canonical symbol directly (touch visibility and bounds
    # are covered by browser_signed_in_icon_consistency).
    legacy=p.locator("symbol#icon-dod-launcher")
    expect(legacy.locator(":scope > *")).to_have_count(1)
    expect(legacy.locator(":scope > use")).to_have_attribute("href","#icon-sidebar-tod")
    expect(p.locator(".phone-tod-tab > svg.ui-icon > use")).to_have_attribute("href","#icon-sidebar-tod")
    assert p.locator("symbol#icon-sidebar-more-dots circle").count()==4
    # The previously rejected four tile art is replaced by an original electrical plug with an open cord.
    ring=p.locator("symbol#icon-sidebar-plugins-tiles")
    assert ring.locator("path[fill='none']").count()==3
    assert ring.locator("g[transform^='rotate('] > path[fill='none']").count()==2
    assert ring.locator("circle").count()==0
    assert ring.locator("rect").count()==0
    assert rail.evaluate("e=>getComputedStyle(e).getPropertyValue('--muted').trim()")=="#afafaf"
    for name in ("#attach","#mic"):
        ctl=p.locator(name);expect(ctl).to_be_visible()
        assert ctl.bounding_box()["width"]==36 and ctl.bounding_box()["height"]==36
    if path:=os.getenv("OXYGEN_SHELL_REFERENCE_SHOTS"):p.screenshot(path=str(Path(path)/f"{w}-wide-shell.png"),animations="disabled")
    p.locator("#sidebar-close-btn").click()
    assert abs(rail.bounding_box()["width"]-52)<=.5
    print(f"PASS {w}x{h}: expanded sidebar, collapsed sidebar, typography, 10% active fill, 36px attach/mic",flush=True)

if __name__=="__main__":
    entry.exercise=exercise;entry.run(((1600,732,False),(1363,936,False)))
