"""Full-page refresh does not fetch the hidden chat; actual loopback Chromium."""
import os, json, ssl, subprocess
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from playwright.sync_api import expect,sync_playwright
from app import Chat
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.guest_static import GuestStatic
from backend.unified_entry import UnifiedEntry
from tests.browser_workspace_boot_navigation import TLSFixtureServer,seed_session,Quiet

ROOT=Path(__file__).resolve().parents[1]
# Controlled response delays in browser after real loopback HTTP. History
# stays blocked until explicit release; other paths have finite fixed delay.
# This measures request ordering rather than claiming production RTT.
TIMING=r"""
(() => {
 if(window.top!==window)return;
 const original=window.fetch.bind(window);
 window.f9Reads=[];window.f9Paint=[];window.f9HistoryReleases=[];
 const delays={"/api/status":120,"/api/settings":180,"/api/conversations":250};
 const stamp=()=>Math.round(performance.now());
 const visible=e=>{if(!e||!e.getClientRects().length||getComputedStyle(e).visibility==="hidden")return false;
   return !e.closest("[hidden]")&&getComputedStyle(e).display!=="none";};
 let prior="";
 const sample=()=>{
   const names=["#workspace-route-message","#dot-history-message","#saved-history-status","#plugins-view","#space-view","#full-settings-view","#coding-view"];
   const t=names.map(sel=>document.querySelector(sel)).filter(visible).map(e=>[e.id,
       e.id.endsWith("message")||e.id==="saved-history-status"?e.innerText.trim():null]);
   const sig=JSON.stringify(t);
   if(sig!==prior){prior=sig;window.f9Paint.push({ms:stamp(),surfaces:t});}
   requestAnimationFrame(sample);
 };
 requestAnimationFrame(sample);
 window.fetch=(url,opts)=>{
   const u=new URL(typeof url==="string"?url:url.url,location.href);
   const row={path:u.pathname,query:u.search,start:stamp()};f9Reads.push(row);
   // A just-finished scheduled task is a controlled fixture: the real TOD
   // visibility poll must not fetch hidden/unconfirmed conversation history.
   if(u.pathname==="/api/tasks"&&window.f9TriggerTasks){
     row.response=row.end=stamp();
     return Promise.resolve(new Response(JSON.stringify({tasks:[{lastRunAt:new Date(Date.now()+1000).toISOString()}]}),{headers:{"Content-Type":"application/json"}}));
   }
   return original(url,opts).then(res=>{
     row.response=stamp();
     if(u.pathname==="/api/history"&&!window.f9Released)return new Promise(resolve=>{
       f9HistoryReleases.push(()=>{row.end=stamp();resolve(res)});
     });
     const delay=delays[u.pathname]||0;
     return new Promise(resolve=>setTimeout(()=>{row.end=stamp();resolve(res)},delay));
   });
 };
 window.f9Release=()=>{window.f9Released=true;f9HistoryReleases.splice(0).forEach(fn=>fn());};
})();
"""

def run():
 with TemporaryDirectory() as temp,sync_playwright() as pw:
    folder=Path(temp)
    subprocess.run(["openssl","req","-x509","-newkey","rsa:2048","-nodes","-days","1","-subj","/CN=localhost","-keyout",str(folder/"key"),"-out",str(folder/"cert")],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(folder/"cert",folder/"key")
    server=TLSFixtureServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())),tls)
    server.accounts=Accounts(folder/"data",lambda p:Chat(p,MockAdapter()))
    origin=server.accounts.origin=f"https://127.0.0.1:{server.server_port}"
    server.local_personal_keys=False;server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/"public-preview-dist"),exchange=None,origin=origin)
    Thread(target=server.serve_forever,daemon=True).start()
    try:
      b=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
      for w,h in [(1363,936),(390,844),(320,568)]:
        ctx=b.new_context(viewport={"width":w,"height":h},ignore_https_errors=True,has_touch=w<672,is_mobile=w<672,service_workers="block",reduced_motion="reduce")
        errors=[];outside=[]
        ctx.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else outside.append(r.request.url) or r.abort())
        ctx.add_init_script(TIMING)
        owner=f"{w:032x}";seed_session(server,ctx,origin,owner,f"F9{w}")
        chat=server.accounts.workspace(owner)
        cid=chat.state.create_conversation("Saved route fixture")["id"]
        chat.turn("Saved route private marker",thread_id=cid);chat.turn("TOD private marker",thread_id="dot")
        page=ctx.new_page();page.set_default_timeout(30000);page.on("pageerror",lambda e:errors.append(str(e)));l=page.locator
        for thread,marker in [("dot","TOD private marker"),(cid,"Saved route private marker")]:
          url=origin+"/?view=plugins&section=skills&thread="+thread
          page.goto(url,wait_until="domcontentloaded")
          expect(l("#plugins-view")).to_be_visible();expect(l('[data-plugin-tab="skills"]')).to_have_attribute("aria-selected","true")
          expect(l(".chat")).to_be_hidden()
          # All three independent bootstrap responses have returned, but the
          # unrelated previous chat history remains intentionally unreleased.
          page.wait_for_function("()=>['/api/status','/api/settings','/api/conversations'].every(p=>f9Reads.some(r=>r.path===p&&r.end))")
          page.wait_for_function("()=>f9Paint.some(x=>x.surfaces.some(s=>s[0]==='plugins-view'))")
          data=page.evaluate("()=>({ready:chatReady,history:f9Reads.filter(r=>r.path==='/api/history'),paint:f9Paint,reads:f9Reads.filter(r=>['/api/status','/api/settings','/api/conversations'].includes(r.path)),now:Math.round(performance.now())})")
          print("PROBE",w,thread,json.dumps(data),flush=True)
          assert data["history"]==[],data
          page.wait_for_function("()=>chatReady")
          # Never paint the hidden saved/DOT conversation or a generic
          # opening message when restoring this explicit page.
          assert not any(s[0] in ("dot-history-message","saved-history-status") or s[0]=="workspace-route-message" and "Opening workspace" in s[1] for frame in data["paint"] for s in frame["surfaces"]),data
          assert "thread="+thread in page.url and "view=plugins" in page.url
          if thread=="dot":
            page.evaluate("async()=>{window.f9TriggerTasks=true;document.dispatchEvent(new Event('visibilitychange'));await new Promise(r=>setTimeout(r,100))}")
            assert page.evaluate("f9Reads.filter(r=>r.path==='/api/history').length")==0
          # On desktop the sidebar is persistent: moving among full pages
          # must not fetch the hidden conversation. The actual mobile Plugins
          # header exposes Back directly (its desktop Back is hidden).
          if w>=672:
            l("#sidebar-space-btn").click();expect(l("#space-view")).to_be_visible()
            assert page.evaluate("f9Reads.filter(r=>r.path==='/api/history').length")==0
            l("#sidebar-plugins-btn").click();expect(l("#plugins-view")).to_be_visible()
            assert page.evaluate("f9Reads.filter(r=>r.path==='/api/history').length")==0
            l("#account-menu-trigger").click()
            l("#account-menu-panel").get_by_role("button",name="Settings",exact=True).click()
            expect(l("#full-settings-view")).to_be_visible()
            assert page.evaluate("f9Reads.filter(r=>r.path==='/api/history').length")==0
            l("#full-settings-back").click()
          else:
            l("#plugins-view-back").tap()
          page.wait_for_function("()=>f9HistoryReleases.length===1")
          expect(l("#message")).to_be_disabled();expect(l("#mic")).to_be_disabled()
          if thread=="dot":
            page.evaluate("async()=>{document.dispatchEvent(new Event('visibilitychange'));await new Promise(r=>setTimeout(r,100))}")
            assert page.evaluate("f9Reads.filter(r=>r.path==='/api/history').length")==1
            expect(l("#message")).to_be_disabled()
          page.evaluate("f9Release()");expect(l("#conversation")).to_contain_text(marker)
          assert page.evaluate("f9Reads.filter(r=>r.path==='/api/history').length")==1
          expect(l("#message")).to_be_enabled()
          if thread=="dot":
            # Normal completed-task polling resumes only on the fully loaded
            # visible TOD; avoid disabling legitimate scheduled updates.
            page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
            page.wait_for_function("()=>f9Reads.filter(r=>r.path==='/api/history').length===2")
            expect(l("#conversation")).to_contain_text(marker)
          print(f"PASS {w}x{h}: explicit Plugins restores without hidden history, "+("full-view switch makes no history request, " if w>=672 else "")+"Back loads exactly one authorized thread",flush=True)
          assert not outside and not errors,(outside,errors)
        ctx.close()
      b.close()
    finally:server.shutdown();server.server_close()
if __name__=="__main__":run()
