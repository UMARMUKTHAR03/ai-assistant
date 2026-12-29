"""Regression for the confirmed signed-in visual defects at real CSS widths.
Uses only an isolated synthetic account; no microphone, providers, or real messages.
Reference targets concern measured boxes, not copied third-party artwork.
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from tests.browser_workspace_entry import Quiet
from tests.browser_assistant_controls import MEDIA
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TranscriptionJobs,TestTranscriptionAdapter

LABELS=("Draft a follow-up email","Create a presentation about solar energy","Help me plan my week")


def contained(child,parent,tolerance=.75):
    a,b=child.bounding_box(),parent.bounding_box()
    assert a and b
    assert a["x"] >= b["x"]-tolerance and a["y"] >= b["y"]-tolerance,(a,b)
    assert a["x"]+a["width"] <= b["x"]+b["width"]+tolerance,(a,b)
    assert a["y"]+a["height"] <= b["y"]+b["height"]+tolerance,(a,b)


def aligned(group,composer):
    a,b=group.bounding_box(),composer.bounding_box()
    assert a and b and abs(a["x"]-b["x"])<=.75 and abs(a["width"]-b["width"])<=.75,(a,b)


def hits(control):
    assert control.evaluate("""e=>{const r=e.getBoundingClientRect();
        return e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));}""")


def no_overflow(control):
    assert control.evaluate("e=>e.scrollWidth<=e.clientWidth+1"),control.bounding_box()


def verify_header(page,w,touch):
    l=page.locator
    brand=l(".sidebar-brand")
    if touch:l("#sidebar-toggle").click()
    expect(brand).to_be_visible()
    expect(brand).to_have_text("ChatTPG")
    expect(brand).to_have_css("font-size","18px")
    expect(brand).to_have_css("font-weight","700")
    expect(brand).to_have_css("border-radius","8px")
    chevron=brand.locator(".ui-icon")
    box,arrow=brand.bounding_box(),chevron.bounding_box()
    assert abs(arrow["width"]-14)<=.5 and abs(arrow["height"]-14)<=.5,arrow
    if not touch and w>=1363:
        # Observed external header container geometry; original independent
        # lettering has different glyph widths, so do not compare vector paths.
        for key,target in (("x",10),("y",10),("width",112),("height",32)):
            assert abs(box[key]-target)<=.75,(box,key)
        assert abs(arrow["x"]-102.57)<=1,arrow
        # Phase 2 measured the original reference label at x=41.98 with
        # an 8px icon gap. Keep our independent rail geometry (label x=41,
        # previously x=40 and gap 7), and prove the measured spacing across
        # every primary row, not just a stale absolute TOD coordinate.
        for selector in ("#new-chat-btn","#dot-mode-btn","#sidebar-space-btn",
                         "#sidebar-plugins-btn","#sidebar-more-btn"):
            row=l(selector)
            label=row.locator("span").first.bounding_box()
            icon=row.locator("svg.ui-icon").first.bounding_box()
            assert abs(label["x"]-41)<=.75,(selector,label)
            assert abs(label["x"]-41.98)<=1.25,(selector,label)
            assert abs(label["x"]-icon["x"]-icon["width"]-8)<=.25,(selector,icon,label)
            expect(row).to_have_css("gap","8px")
    if touch:assert box["height"]>=44,box
    for selector,symbol in (
        ("#dot-mode-btn","sidebar-tod"),("#sidebar-space-btn","sidebar-space-stack"),
        ("#sidebar-plugins-btn","sidebar-plugins-tiles"),("#sidebar-more-btn","sidebar-more-dots")):
        icon=l(selector+" > svg.ui-icon").first
        expect(icon).to_be_visible()
        expect(icon.locator("use")).to_have_attribute("href","#icon-"+symbol)
        assert icon.evaluate("e=>{const b=e.getBBox();return b.width>10&&b.height>10}")
    # Compare rendered selected/idle colors and actual WCAG text contrast
    # against the theme's effective sidebar background. Color conversion
    # via a local single-pixel canvas also supports color-mix() values.
    selected=l("#new-chat-btn");idle=l("#sidebar-plugins-btn")
    page.mouse.move(w-1,1)
    theme=page.locator("html").get_attribute("data-theme")
    assert idle.evaluate("""e=>{const ctx=document.createElement('canvas').getContext('2d');
        const rgb=c=>{ctx.fillStyle=c;ctx.fillRect(0,0,1,1);return [...ctx.getImageData(0,0,1,1).data].slice(0,3)};
        const lum=c=>rgb(c).map(v=>v/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4)
            .reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
        const a=lum(getComputedStyle(e).color),b=lum(getComputedStyle(document.querySelector('#sidebar')).backgroundColor);
        return (Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5;
    }""")
    assert idle.evaluate("e=>getComputedStyle(e).color")!=selected.evaluate("e=>getComputedStyle(e).color")
    if theme=="black":
        expect(idle).to_have_css("color","rgb(190, 190, 190)")
        expect(selected).to_have_css("color","rgb(237, 237, 237)")
    if not touch:
        idle.hover();expect(idle).to_have_css("color",selected.evaluate("e=>getComputedStyle(e).color"))
        page.mouse.move(w-1,1)
    if w==1600 and theme=="black":
        page.evaluate("savePreferences({contrast:'On'})")
        expect(idle).to_have_css("color",selected.evaluate("e=>getComputedStyle(e).color"))
        page.evaluate("savePreferences({contrast:'System'})")
        expect(idle).to_have_css("color","rgb(190, 190, 190)")
    # New original Plugins ring replaces rejected four-tile art while preserving
    # shared symbol ID for other directory surfaces.
    gear=l("symbol#icon-sidebar-plugins-tiles")
    expect(gear.locator("path[fill='none']")).to_have_count(3)
    expect(gear.locator("g[transform^='rotate('] > path[fill='none']")).to_have_count(2)
    expect(gear.locator("circle")).to_have_count(0)
    expect(gear.locator("rect")).to_have_count(0)
    if touch:
        page.keyboard.press("Escape")
        page.wait_for_function("()=>!document.body.classList.contains('mobile-sidebar-open')")


def verify_home(page,touch):
    l=page.locator
    composer=l(".composer-stack")
    expect(composer).to_be_visible()
    no_overflow(composer);contained(l("#message"),composer)
    group=l(".phone-tips" if touch else "#home-suggestions")
    expect(group).to_be_visible()
    aligned(group,composer)
    rows=group.locator(".home-suggestion-row")
    expect(rows).to_have_count(3)
    for index,label in enumerate(LABELS):
        row=rows.nth(index);choice=row.locator(".suggestion-choice");dismiss=row.locator(".suggestion-dismiss")
        expect(choice).to_have_text(label)
        expect(choice).to_have_accessible_name(label)
        expect(dismiss).to_have_accessible_name("Dismiss suggestion: "+label)
        contained(choice,row);contained(dismiss,row)
        no_overflow(choice)
        if touch:
            expect(row).to_have_css("border-top-width","1px")
            expect(row).not_to_have_css("background-color","rgba(0, 0, 0, 0)")
            label_span=choice.locator(".suggestion-label")
            expect(label_span).to_have_text(label)
            contained(label_span,choice)
            # Require every rendered line, including the previously clipped
            # final words, within its visible label box, not just DOM text.
            assert label_span.evaluate("""e=>{const b=e.getBoundingClientRect(),range=document.createRange();
                range.selectNodeContents(e);
                return [...range.getClientRects()].every(r=>r.x>=b.x-.75&&r.right<=b.right+.75
                    &&r.y>=b.y-.75&&r.bottom<=b.bottom+.75);}"""),label
            assert choice.bounding_box()["height"]>=52
            assert min(dismiss.bounding_box()["width"],dismiss.bounding_box()["height"])>=44
            hits(choice);hits(dismiss)
        else:
            # Desktop dismiss is deliberately hover/focus-revealed.
            choice.hover();hits(choice);hits(dismiss)
    if touch:
        for sel in ("#attach","#mic","#voice-shortcut","#composer-model-pill"):
            control=l(sel);contained(control,composer)
            assert control.bounding_box()["height"]>=44
        g,c=group.bounding_box(),composer.bounding_box()
        assert g["y"]+g["height"]<=c["y"]+.75,(g,c)
    else:
        page.mouse.move(0,0)
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def interactions(page,touch):
    l=page.locator
    group=l(".phone-tips" if touch else "#home-suggestions")
    choice=group.locator(".suggestion-choice")
    dismiss=group.locator(".suggestion-dismiss")
    if not touch:choice.first.hover()
    dismiss.first.click()
    expect(choice).to_have_count(2)
    expect(l("#message")).to_have_value("")
    group.get_by_role("button",name="Restore suggestions").click()
    expect(choice).to_have_count(3)
    choice.nth(1).click()
    expect(l("#message")).to_have_value(LABELS[1])
    expect(l("#messages .message")).to_have_count(0)
    l("#message").fill("");l("#message").blur()
    expect(choice).to_have_count(3)


def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for w,h,touch in ((320,568,True),(360,640,True),(390,844,True),(500,856,True),
                               (1024,576,False),(1363,936,False),(1600,732,False)):
                ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,
                    service_workers="block",reduced_motion="reduce",color_scheme="dark")
                blocked=[];errors=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    blocked.append("external request");return route.abort()
                ctx.route("**/*",guard);ctx.add_init_script(MEDIA)
                assert ctx.request.post(origin+"/auth/register",headers={"Origin":origin},data={
                    "name":"Fixture","email":f"acceptance-{w}@example.test","password":secrets.token_urlsafe(18)}).ok
                assert ctx.request.post(origin+"/api/settings",headers={"Origin":origin},data={
                    "ui_prefs_patch":{"compactMobileTabs":False,"theme":"black"}}).ok
                page=ctx.new_page();page.set_default_timeout(10000)
                page.on("pageerror",lambda e:errors.append(str(e)));page.goto(origin,wait_until="domcontentloaded")
                page.wait_for_function("()=>window.account && !document.querySelector('#message').disabled && window.prefs")
                page.evaluate("window.prefsReady")
                for compact,theme in ([(False,"black"),(False,"light"),(True,"black")] if touch
                                      else [(False,"black"),(False,"light")]):
                    page.evaluate("([compact,theme])=>savePreferences({compactMobileTabs:compact,theme})",[compact,theme])
                    expect(page.locator("html")).to_have_attribute("data-theme",theme)
                    verify_header(page,w,touch);verify_home(page,touch)
                    interactions(page,touch)
                    print(f"PASS {w}x{h} {'compact' if compact else 'web'} {theme}: header, glyphs, fully visible suggestions, separate dismiss, aligned bounded composer, no send",flush=True)
                assert not blocked and not errors,(blocked,errors)
                assert page.evaluate("fx.screenCalls===0&&fx.micStarts===0")
                ctx.close()
            browser.close()
        finally:
            server.shutdown();server.server_close()


if __name__=="__main__":run()
