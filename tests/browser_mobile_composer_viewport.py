"""Real workspace, injected visualViewport geometry (not a physical IME).

Run: OXYGEN_TEST_CHROMIUM=/usr/bin/chromium python -m tests.browser_mobile_composer_viewport
The fixture models Safari's visual-only keyboard resize and subsequent pan,
and Chromium's layout resize. It never invokes a microphone/provider.
"""
from functools import partial
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect, sync_playwright
from app import Chat, Handler, ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs

class Quiet(Handler):
    def log_message(self, *_):
        pass

VIEWPORT_FIXTURE = r"""
(() => {
    const actual = window.visualViewport;
    let override = null;
    const fixture = new EventTarget();
    for (const key of ['width','height','scale','offsetTop','offsetLeft','pageTop','pageLeft']) {
        Object.defineProperty(fixture,key,{get:()=>override?.[key]??actual[key]});
    }
    Object.defineProperty(window,'visualViewport',{configurable:true,value:fixture});
    for(const type of ['resize','scroll']) actual.addEventListener(type,()=>fixture.dispatchEvent(new Event(type)));
    window.testVisualViewport = (height, top=0, event='resize', scale=1) => {
        override = height==null?null:{width:innerWidth/scale,height,scale,offsetTop:top,
            offsetLeft:0,pageTop:scrollY+top,pageLeft:scrollX};
        fixture.dispatchEvent(new Event(event));
    };
})();
"""

def settle(page):
    page.evaluate("() => new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))")

def geometry(page):
    return page.evaluate("""() => {
        const rect = s => {
            const r=document.querySelector(s).getBoundingClientRect();
            return {top:r.top,bottom:r.bottom,left:r.left,right:r.right,height:r.height,width:r.width};
        };
        return {
            viewport:{height:visualViewport.height,top:visualViewport.offsetTop,scale:visualViewport.scale},
            body:rect('body'),chat:rect('.chat'),header:rect('.chat-header'),
            composer:rect('.composer-wrap'),editor:rect('#message'),
            font:parseFloat(getComputedStyle(document.querySelector('#message')).fontSize),
            textEdge:rect('#message').left+parseFloat(getComputedStyle(document.querySelector('#message')).paddingInlineStart),
            applied:document.documentElement.style.getPropertyValue('--chat-viewport'),
            documentScroll:scrollY, overflow:document.documentElement.scrollWidth-innerWidth,
        };
    }""")

def check(page, stage):
    settle(page)
    g=geometry(page)
    top=g["viewport"]["top"]; bottom=top+g["viewport"]["height"]
    assert abs(g["chat"]["top"]-top)<=1.5, (stage,g)
    assert g["header"]["top"]>=top-1.5 and g["header"]["bottom"]<bottom-20, (stage,g)
    # Existing shell.css:287-289 explicitly uses bottom:.5rem
    # when the actual layout is short and the empty-home editor is focused.
    # Preserve that exact inset, not a general discrepancy tolerance.
    inset=page.evaluate("""() => matchMedia("(max-height:33rem)").matches &&
        document.body.matches(".is-empty-home:has(#message:focus)") ? 8 : 0""")
    assert abs(g["composer"]["bottom"]-(bottom-inset))<=1.5, (stage,g)
    assert g["editor"]["top"]>=g["header"]["bottom"]-1.5 and g["editor"]["bottom"]<=bottom+1.5,(stage,g)
    assert g["font"]>=16 and g["overflow"]<=1,(stage,g)
    assert g["documentScroll"]==0,(stage,g)
    print(stage,g,flush=True)
    return g

def check_home_touch_targets(page, width):
    """The empty-home spacing must not steal width from existing controls."""
    targets=page.evaluate("""() => ['#attach','#composer-model-pill','#mic','#voice-shortcut','#send','#temp-chat-btn']
        .map(selector => {const el=document.querySelector(selector),r=el.getBoundingClientRect();
            return {selector,x:r.x,y:r.y,width:r.width,height:r.height,right:r.right,bottom:r.bottom};})
        .filter(r=>r.width&&r.height)""")
    assert len(targets)==5,targets  # attach, model, mic, Voice/Send, Temporary
    for i,a in enumerate(targets):
        assert min(a["width"],a["height"])>=43.5 and a["x"]>=-1 and a["right"]<=width+1,a
        for b in targets[i+1:]:
            assert (min(a["right"],b["right"])-max(a["x"],b["x"])<=1 or
                    min(a["bottom"],b["bottom"])-max(a["y"],b["y"])<=1),(a,b)


def exercise(page, width, height, mobile):
    editor=page.locator("#message")
    page.wait_for_function("() => window.account && !document.querySelector('#message').disabled")
    for mode in ("new","saved","dot"):
        if mode=="saved":
            editor.fill("First synthetic chat")
            page.locator("#send").click()
            expect(page.locator("#messages .assistant").last).to_contain_text("First synthetic chat")
            editor.evaluate("e=>e.blur()")
            settle(page)
        if mode=="dot":
            if mobile: page.locator("#sidebar-toggle").click()
            page.locator("#dot-mode-btn").click()
            expect(page.locator("#dot-intro")).to_be_visible()
        initial=geometry(page)
        if mobile and mode=="new":
            assert initial["editor"]["width"]>=width-64 and initial["overflow"]<=1,initial
            check_home_touch_targets(page,width)
        if mobile: editor.tap()
        else: editor.click()
        expect(editor).to_be_focused()
        # Focus resize before visualViewport reports the keyboard.
        settle(page)
        if mobile and mode=="new":
            focused=geometry(page)
            assert abs(focused["textEdge"]-initial["textEdge"])<=1 and focused["editor"]["width"]>=initial["editor"]["width"],(initial,focused)
            check_home_touch_targets(page,width)
            print(f"{width} empty-home text edge {initial['textEdge']:.2f} → {focused['textEdge']:.2f}; focus width {focused['editor']['width']:.2f}",flush=True)
        editor.fill("Unsent keyboard fixture")
        if mobile and mode=="new":
            settle(page);check_home_touch_targets(page,width)
        if not mobile:
            assert geometry(page)["applied"]==""
            assert geometry(page)["chat"]==initial["chat"]
            editor.fill("")
            editor.evaluate("e=>e.blur()")
            continue
        keyboard_height=max(300,height-300)
        page.evaluate("(h)=>testVisualViewport(h)",keyboard_height)
        check(page,f"{width} {mode} visual resize")
        page.evaluate("(h)=>testVisualViewport(h,72,'scroll')",keyboard_height)
        check(page,f"{width} {mode} visual pan (scroll only)")
        page.evaluate("(h)=>testVisualViewport(h,108,'scroll')",keyboard_height)
        check(page,f"{width} {mode} second pan")
        editor.fill("Unsent keyboard fixture")
        expect(editor).to_have_value("Unsent keyboard fixture")
        # A different tap target dismisses the IME before the viewport restores.
        editor.evaluate("e=>e.blur()")
        check(page,f"{width} {mode} blur while keyboard/pan remain")
        # The last few keyboard-closing frames may have zero offset but
        # still be short of the fully restored viewport.
        page.evaluate("(h)=>testVisualViewport(h)",height-50)
        check(page,f"{width} {mode} keyboard closing")
        page.evaluate("()=>testVisualViewport(null)")
        settle(page)
        restored=check(page,f"{width} {mode} restored")
        assert restored["applied"]==""
        # Native layout resize (Chromium interactive-widget=resizes-content).
        editor.evaluate("e=>e.focus({preventScroll:true})")
        page.set_viewport_size({"width":width,"height":keyboard_height})
        check(page,f"{width} {mode} layout resize")
        page.set_viewport_size({"width":width,"height":height})
        settle(page)
        # The keyboard code must not lock out intentional pinch zoom.
        page.evaluate("(h)=>testVisualViewport(h,40,'resize',1.2)",height/1.2)
        settle(page)
        assert geometry(page)["applied"]=="",geometry(page)
        page.evaluate("()=>testVisualViewport(null)")
        editor.fill("")
        editor.evaluate("e=>e.blur()")
        settle(page)
        assert geometry(page)["applied"]==""
    if mobile:
        editor.evaluate("e=>e.focus({preventScroll:true})")
        page.evaluate("(h)=>testVisualViewport(h,72)",max(300,height-300))
        # The 320x568 landscape remains below the existing 42rem mobile
        # breakpoint; the other two landscape widths cross into desktop.
        # Assert exact fitted alignment in mobile landscape, and cleanup
        # only when the actual desktop breakpoint is crossed.
        page.set_viewport_size({"width":height,"height":width})
        page.evaluate("()=>testVisualViewport(null)")
        settle(page)
        if page.evaluate('matchMedia("(max-width:42rem)").matches'):
            check(page,f"{width} mobile landscape")
        else:
            assert geometry(page)["applied"]=="",geometry(page)
        editor.evaluate("e=>e.blur()")
        page.set_viewport_size({"width":width,"height":height})
        settle(page)

def run():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            engine=os.getenv("OXYGEN_TEST_ENGINE","chromium")
            theme=os.getenv("OXYGEN_TEST_THEME","dark")
            assert theme in ("light","dark"),theme
            browser=getattr(pw,engine).launch(**({"executable_path":os.getenv("OXYGEN_TEST_CHROMIUM"),"args":["--disable-background-networking"]} if engine=="chromium" else {}))
            cases=[(320,568,True),(390,844,True),(430,932,True),(1363,936,False)]
            for w,h,m in cases:
                ctx=browser.new_context(viewport={"width":w,"height":h},is_mobile=m,has_touch=m,reduced_motion="reduce",locale="en-US",service_workers="block",color_scheme=theme)
                blocked=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    blocked.append("external request");return route.abort()
                ctx.route("**/*",guard)
                result=ctx.request.post(origin+"/auth/register",headers={"Origin":origin},
                  data={"name":"Viewport Fixture","email":f"viewport-{w}@example.test","password":secrets.token_urlsafe(20)})
                assert result.status==200
                ctx.add_init_script(f"localStorage.setItem('oxygen-preview-theme','{theme}')")
                ctx.add_init_script(VIEWPORT_FIXTURE)
                page=ctx.new_page()
                page.goto(origin,wait_until="domcontentloaded")
                expect(page.locator("html")).to_have_attribute("data-theme",theme)
                exercise(page,w,h,m)
                expect(page.locator("html")).to_have_attribute("data-theme",theme)
                assert not blocked
                ctx.close()
                print(f"PASS {engine} {w}x{h} three workspace modes",flush=True)
            browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=="__main__":
    run()
