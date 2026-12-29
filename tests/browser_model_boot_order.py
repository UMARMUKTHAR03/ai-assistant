"""Do not let delayed boot/menus override a confirmed newer personal model."""
import os,json,secrets
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch
from playwright.sync_api import expect,sync_playwright
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet
from tests.browser_assistant_controls import ready

HOLD="""(() => {
 const real=window.fetch.bind(window);
 window.holdBootStatus=true;window.holdBootHistory=true;window.holdModelMenu=false;
 window.fetch=(url,opts)=>{
   const p=real(url,opts),path=new URL(url,location.href).pathname;
   if(path==='/api/status'&&window.holdBootStatus){
      window.holdBootStatus=false;
      return p.then(response=>new Promise((resolve,reject)=>window.releaseInitialStatus=failed=>failed?reject(Error('synthetic status failure')):resolve(response)));
   }
   if(path==='/api/history'&&window.holdBootHistory){
      window.holdBootHistory=false;
      return p.then(response=>new Promise(resolve=>window.releaseInitialHistory=()=>resolve(response)));
   }
   if(path==='/api/provider'&&window.loseModelMutation&&opts?.method==='POST'&&JSON.parse(opts.body).action==='select-model'){
      window.loseModelMutation=false;
      return p.then(response=>{if(response.ok)throw Error('Synthetic lost mutation response');return response;});
   }
   if(path==='/api/settings'&&window.holdModelMenu&&(!opts?.method||opts.method==='GET')){
      window.holdModelMenu=false;return p.then(response=>new Promise(resolve=>window.releaseOldMenu=()=>resolve(response)));
   }
   return p;
 };
})();"""
def run():
 with TemporaryDirectory() as tmp,sync_playwright() as pw:
  srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
  srv.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()))
  origin=srv.accounts.origin=f'http://127.0.0.1:{srv.server_port}'
  srv.local_personal_keys=True;srv.local_text_byok=True
  Thread(target=srv.serve_forever,daemon=True).start()
  try:
   with patch('backend.providers.discover',return_value=('deepseek-chat','deepseek-reasoner')):
    b=pw.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
    for scenario in ('late success','late failure','failed then recover'):
     c=b.new_context(viewport={'width':1363,'height':936},service_workers='block')
     ext=[];err=[]
     c.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else ext.append(r.request.url) or r.abort())
     c.add_init_script(HOLD)
     assert c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Boot order fixture','email':secrets.token_hex(8)+'@example.test','password':secrets.token_urlsafe(18)}).ok
     saved=c.request.post(origin+'/api/conversations',headers={'Origin':origin},data={'action':'create','title':'Saved order fixture'})
     assert saved.ok
     cid=saved.json()['created']['id']
     p=c.new_page();p.on('pageerror',lambda e:err.append(str(e)))
     p.goto(origin+'/?thread='+cid,wait_until='domcontentloaded')
     ready(p,"typeof window.releaseInitialStatus==='function' && typeof window.releaseInitialHistory==='function'")
     expect(p.locator('#saved-history-status')).to_be_visible()
     assert p.evaluate("!chatReady && !workspaceStatusResolved && !canStartWorkspaceCapture()")
     if scenario=='failed then recover':
      p.evaluate("window.releaseInitialStatus(true);window.releaseInitialHistory()")
      ready(p,"!chatReady&&!workspaceStatusResolved&&savedHistoryState==='confirmed'")
      expect(p.locator('#model-status')).to_contain_text('Could not check the model')
     p.locator('#composer-model-pill').click()
     p.get_by_role('button',name='Model & API settings',exact=True).click()
     d=p.get_by_role('dialog',name='Model & API')
     d.get_by_role('combobox').first.select_option('deepseek')
     d.get_by_placeholder('Paste your API key').fill('synthetic-key-only')
     d.get_by_role('button',name='Get models',exact=True).click()
     expect(d.get_by_label('Model ID',exact=True)).to_have_count(1)
     d.get_by_label('Model ID',exact=True).select_option('deepseek-chat')
     d.get_by_role('checkbox').check()
     d.get_by_role('button',name='Connect',exact=True).click()
     ready(p,"window.personalProvider?.model==='deepseek-chat' && workspaceStatusResolved && !window.providerMutationBusy()")
     rev=p.evaluate("window.personalProvider.revision")
     expect(d).to_have_count(0)
     if scenario!='failed then recover':
      assert p.evaluate("chatReady && !canStartWorkspaceCapture() && input.disabled")
      # A prior host response/failure arrives after new model confirmation.
      p.evaluate('failed=>window.releaseInitialStatus(failed)',scenario=='late failure')
      p.evaluate("window.releaseInitialHistory()")
     ready(p,"(document.querySelector('#message')?.disabled===false) && canStartWorkspaceCapture()")
     assert p.evaluate("window.personalProvider.revision")==rev
     expect(p.locator('#composer-model-label')).to_have_text('deepseek-chat')
     # Now hold a real older menu read, use the same authorized model-switch
     # function as its UI, and prove the stale read cannot repaint/rebind.
     p.evaluate('window.holdModelMenu=true')
     p.locator('#composer-model-pill').click()
     ready(p,"typeof window.releaseOldMenu==='function'")
     p.evaluate("async ({rev})=>await window.selectConnectedModel('deepseek-reasoner',rev)",{'rev':rev})
     newer=p.evaluate("window.personalProvider.revision")
     assert newer!=rev
     p.evaluate('window.releaseOldMenu()')
     expect(p.locator('#configured-model-menu')).to_be_hidden()
     expect(p.locator('#composer-model-label')).to_have_text('deepseek-reasoner')
     assert p.evaluate("window.personalProvider.revision")==newer
     assert p.evaluate("chatReady && workspaceStatusResolved && canStartWorkspaceCapture() && workspaceModelPendingEpoch===null")
     if scenario=='late success':
      def reject_switch(r):
       if r.request.method=="POST" and r.request.post_data_json.get("action")=="select-model":
        return r.fulfill(status=429,json={"error":"Synthetic rate cap"})
       return r.continue_()
      p.route("**/api/provider",reject_switch)
      assert p.evaluate("async rev=>{try{await window.selectConnectedModel('deepseek-chat',rev);return false}catch(e){return e.status===429}}",newer)
      p.unroute("**/api/provider",reject_switch)
      assert p.evaluate("chatReady && workspaceStatusResolved && canStartWorkspaceCapture()")
      assert p.evaluate("window.personalProvider.revision")==newer
      print("PASS rate rejection restores readiness only after same-revision authenticated status",flush=True)
      # The real server commits a newer selection, but its response is lost.
      # Never restore the old selection/ready flag under that uncertainty.
      p.evaluate("window.loseModelMutation=true")
      assert p.evaluate("async rev=>{try{await window.selectConnectedModel('deepseek-chat',rev);return false}catch(e){return e.message.includes('Synthetic lost')}}",newer)
      assert p.evaluate("!chatReady && !workspaceStatusResolved && !canStartWorkspaceCapture() && workspaceModelPendingEpoch===null")
      expect(p.locator('#message')).to_be_disabled()
      assert p.evaluate("!submitTextTurn({id:crypto.randomUUID(),message:'Blocked retry',attachments:[]}) && !pendingTextTurns.size")
      expect(p.locator('#turn-status')).to_contain_text('Confirm the current model connection')
      observed=p.evaluate("async()=>await request('/api/status')")
      assert observed['personal']['model']=='deepseek-chat' and observed['personal']['revision']!=newer
      assert p.evaluate("window.personalProvider.revision")==newer
      p.locator('#composer-model-pill').click()
      expect(p.locator('#configured-model-menu')).to_contain_text("Connection changed in another tab")
      p.get_by_role("button",name="Refresh workspace",exact=True).click()
      ready(p,"typeof window.releaseInitialStatus==='function' && typeof window.releaseInitialHistory==='function'")
      p.evaluate("window.releaseInitialStatus(false);window.releaseInitialHistory()")
      ready(p,"(document.querySelector('#message')?.disabled===false) && window.personalProvider?.model==='deepseek-chat' && canStartWorkspaceCapture()")
      assert p.evaluate("window.personalProvider.revision")==observed['personal']['revision']
      print("PASS uncertain committed switch blocks capture and sending until verified refresh",flush=True)
     assert not ext and not err,(ext,err)
     c.close()
     print("PASS "+scenario+", real provider Connect while saved history held, atomic current revision, obsolete menu read ignored and capture gate",flush=True)
    b.close()
  finally:srv.shutdown();srv.server_close()

if __name__=='__main__':run()
