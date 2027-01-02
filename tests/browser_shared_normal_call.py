"""Actual native hosted HTTPS normal shared voice, desktop/mobile, mock upstream only."""
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch,Mock
import os,secrets,sqlite3,ssl,subprocess,time,sys,http.client
from http.server import BaseHTTPRequestHandler
from app import ThreadingHTTPServer
from playwright.sync_api import expect,sync_playwright
from app import Chat
from backend.accounts import Accounts,digest
from backend.firebase_native import NativeFirebaseExchange
from backend.guest_static import GuestStatic
from backend.model import MockAdapter
from backend.providers import HostedPersonalAPI
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from backend.unified_entry import UnifiedEntry
from backend.shared_free_text import SharedFreeText
from backend.general_free_text import GeneralFreeText
from backend.shared_free_speech import SharedFreeSpeech
from backend.shared_tod_call import SharedTODCall
from tests.browser_shared_tod_call import FIXTURE,audio
from tests.browser_assistant_controls import MEDIA
from tests.browser_workspace_boot_navigation import TLSFixtureServer,Quiet,ROOT
from tests.browser_assistant_controls import ready
from tests.browser_call_surface import assert_minimized_bar
sys.path.insert(0,str(ROOT/'guest/public-text-backend'))
from guest_api import GuestAPI
from groq_adapter import GroqAdapter,MODEL

def run_case(browser,width,height):
    with TemporaryDirectory() as tmp:
        path=Path(tmp)
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-keyout',str(path/'tls.key'),'-out',str(path/'tls.crt')],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(path/'tls.crt',path/'tls.key')
        # Mirror Render's real HTTPS termination: browser TLS to a small
        # loopback proxy, ordinary HTTP from proxy to the genuine application.
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        class Proxy(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def forward(self):
                body=self.rfile.read(int(self.headers.get('Content-Length','0')))
                headers={k:v for k,v in self.headers.items() if k.lower() not in ('connection','x-forwarded-proto','content-length')}
                headers['X-Forwarded-Proto']='https'
                if self.command=='POST':headers['Content-Length']=str(len(body))
                con=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=30)
                try:
                    con.request(self.command,self.path,body or None,headers)
                    res=con.getresponse();payload=res.read()
                    self.send_response(res.status)
                    for k,v in res.getheaders():
                        if k.lower() not in ('content-length','transfer-encoding','connection','server','date'):self.send_header(k,v)
                    self.send_header('Content-Length',str(len(payload)));self.end_headers();self.wfile.write(payload)
                finally:con.close()
            do_GET=do_POST=forward
        proxy=TLSFixtureServer(('127.0.0.1',0),Proxy,tls)
        server.accounts=Accounts(path/'data',lambda p:Chat(p,MockAdapter()))
        origin=server.accounts.origin=f'https://127.0.0.1:{proxy.server_port}'
        server.local_personal_keys=False;server.hosted_verified_text_api=None
        server.hosted_personal_api=HostedPersonalAPI(origin,'first@example.org')
        project='fixture-project';server.oxygen_unified=UnifiedEntry(guest=GuestStatic(ROOT/'public-preview-dist'),exchange=None,origin=origin)
        server.oxygen_unified.signup_exchange=SimpleNamespace(project=project,extended_sessions=True,verify_workspace_session=lambda *_:None)
        api=GuestAPI(origin,provider=GroqAdapter('synthetic-server-key'),trusted_https_proxy=True);server.oxygen_unified.guest_api=api
        NativeFirebaseExchange.initialize(server.accounts.db)
        token='v2.'+secrets.token_hex(32);session=digest(token);owner='0'*31+'1';now=int(time.time())
        with sqlite3.connect(server.accounts.db) as db:
            db.execute('CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)')
            db.execute('INSERT INTO accounts VALUES(?,?,?,?,?,?)',(owner,'first@example.org','First',b'',b'',now))
            db.execute('INSERT INTO sessions VALUES(?,?,?)',(session,owner,now+3600))
            db.execute('INSERT INTO oxygen_firebase_native_identity VALUES(?,?,?)',(project,'first',owner))
            db.execute('INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)',(session,project,'first',now-1,0))
        env={'BOT_ORIGIN':origin,'OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS':'first@example.org',**{flag:'1' for flag in ('OXYGEN_SHARED_FREE_TEXT_PILOT','OXYGEN_GENERAL_FREE_TEXT_PILOT','OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED','OXYGEN_GROQ_FREE_PLAN_REVIEWED','OXYGEN_GROQ_NO_SPEND_CONFIRMED','OXYGEN_HOSTED_SHARED_DEMO','OXYGEN_HOSTED_SHARED_DEMO_REVIEWED','OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED','OXYGEN_SHARED_FREE_SPEECH_PILOT','OXYGEN_GROQ_SPEECH_LIMITS_REVIEWED','OXYGEN_SHARED_TOD_CALL_PILOT','OXYGEN_SHARED_TOD_CALL_GROQ_TTS_REVIEWED')},'OXYGEN_PUBLIC_GROQ_KEY':'synthetic-speech-key'}
        outside=[];errors=[];payloads=[];personal=[];posts=[]
        def mock_shared(prompt,turn,progress):
            turn.check();payloads.append(prompt);return {'reply':'Hello from Qwen','model':MODEL}
        def mock_personal(_self,messages,**kw):
            personal.append(messages);return 'Own fixture reply'
        try:
            with patch('backend.storage.production_ready',return_value=True),patch.object(api.state.provider,'complete',side_effect=mock_shared),patch('backend.providers.discover',return_value=('deepseek-chat','deepseek-reasoner')),patch('backend.providers.PersonalAdapter.reply',autospec=True,side_effect=mock_personal):
                server.shared_free_text=SharedFreeText.from_env(env,server.oxygen_unified,server.accounts)
                server.general_free_text=GeneralFreeText.from_env(env,server.oxygen_unified,server.shared_free_text)
                assert server.general_free_text
                api.state.mic=(9600,1920000,192000,Mock(side_effect=AssertionError('legacy audio fallback')))
                server.shared_free_speech=SharedFreeSpeech.from_env(env,server.oxygen_unified,server.accounts,server.shared_free_text)
                assert server.shared_free_speech
                transport=server.shared_free_speech.transport=Mock(stt=Mock(return_value="Recognized voice"),tts=Mock(return_value=audio()))
                server.shared_tod_call=SharedTODCall.from_env(env,server.shared_free_speech)
                assert server.shared_tod_call and server.shared_tod_call.owner_groq_tts_enabled
                Thread(target=server.serve_forever,daemon=True).start()
                Thread(target=proxy.serve_forever,daemon=True).start()
                ctx=browser.new_context(ignore_https_errors=True,service_workers='block',viewport={'width':width,'height':height});ctx.add_cookies([{'name':'bot_session','value':token,'url':origin,'secure':True,'httpOnly':True}])
                ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else outside.append(r.request.url) or r.abort())
                ctx.add_init_script(MEDIA)
                page=ctx.new_page();page.on('pageerror',lambda e:errors.append(str(e)));page.on("request",lambda req:posts.append(req.url) if req.method=="POST" else None)
                page.on("dialog",lambda dialog:dialog.accept())
                page.on('response',lambda resp:print('ROUTE',resp.status,resp.url.removeprefix(origin),flush=True) if '/api/shared-tod-call/' in resp.url else None)
                page.goto(origin)
                ready(page,'window.sharedDemoSelected?.() && chatReady && !input.disabled && micConfig?.sharedTODCallConfigured')
                page.evaluate(FIXTURE)
                expect(page.locator('#voice-shortcut')).to_be_visible()
                page.locator('#voice-shortcut').click()
                expect(page.get_by_role('dialog',name='Choose spoken reply')).to_be_visible()
                assert transport.stt.call_count==0 and not payloads
                page.get_by_role('button',name='Groq English').click()
                ready(page,'activeCall?.sharedTOD && activeCall.mode==="voice" && activeCall.phase==="Listening"')
                thread=page.evaluate('activeThreadId');assert thread not in ('__draft__','dot')
                expect(page.locator('#call-video')).to_be_hidden()
                for control in ('#call-mute','#call-end','#call-cc'):
                    expect(page.locator(control)).to_be_visible()
                    box=page.locator(control).bounding_box();assert box["width"]>=44 and box["height"]>=44,(control,box)
                    assert box["x"]>=0 and box["x"]+box["width"]<=width+1,(control,box,width)
                # The explicit toolbar is separate from the call identity.
                buttons=['#call-minimize','#call-cc','#live-transcript']
                bounds=[page.locator(b).bounding_box() for b in buttons]
                for i,a in enumerate(bounds):
                    assert a and a["width"]>=44 and a["height"]>=44 and a["x"]>=0 and a["x"]+a["width"]<=width+1,(buttons[i],a)
                    for b in bounds[i+1:]:
                        assert max(a["x"],b["x"])>=min(a["x"]+a["width"],b["x"]+b["width"]) or max(a["y"],b["y"])>=min(a["y"]+a["height"],b["y"]+b["height"]),(a,b)
                original=page.evaluate('({id:activeCall.id,start:activeCall.startedAt,opens:fx.micStarts})')
                page.locator('#call-cc').click()
                cc=page.locator('#call-cc').get_attribute('aria-pressed')
                page.locator('#call-minimize').click()
                expect(page.locator('#call-bar')).to_be_visible()
                expect(page.locator('#call-panel')).to_be_hidden()
                assert_minimized_bar(page)
                assert page.evaluate('({id:activeCall.id,start:activeCall.startedAt,opens:fx.micStarts})')==original
                page.locator('#bar-mute').click();ready(page,'activeCall.muted && !activeCall.device')
                assert_minimized_bar(page)
                page.locator('#bar-mute').click();ready(page,'!activeCall.muted && !!activeCall.device')
                page.locator('#call-restore').click();expect(page.locator('#call-panel')).to_be_visible()
                expect(page.locator('#call-cc')).to_have_attribute('aria-pressed',cc)
                page.locator('#live-transcript').click();expect(page.locator('#transcript-pane')).to_be_visible()
                if width<500:
                    expect(page.locator('#call-bar')).to_be_visible()
                    page.locator('#call-restore').click();expect(page.locator('#transcript-pane')).to_be_hidden()
                else:page.locator('#transcript-close').click()
                assert page.evaluate('activeCall.id')==original['id']
                page.evaluate('fx.speakTurn()')
                try:ready(page,'activeCall?.phase==="Listening" && activeCall.lines.length===2')
                except AssertionError:
                    print('DEBUG',page.evaluate('({phase:activeCall?.phase,lines:activeCall?.lines,notice:document.querySelector("#turn-status").innerText,detail:callDetail.innerText,play:fx.plays})'),[u.removeprefix(origin) for u in posts],transport.stt.call_count,transport.tts.call_count,len(payloads),errors,flush=True);raise
                assert transport.stt.call_count==1 and transport.tts.call_count==1 and len(payloads)==1
                assert payloads[-1][-1]['content']=='Recognized voice'
                session=page.evaluate('activeCall.id')
                page.locator('#call-end').click()
                ready(page,'!activeCall')
                response=page.request.get(origin+'/api/calls/'+session,headers={'X-Oxygen-Workspace-Context':page.evaluate('workspaceSessionContext')})
                assert response.ok,response.text()
                # The fire-and-forget browser history save can finish just after the UI closes.
                for _ in range(30):
                    response=page.request.get(origin+'/api/calls/'+session,headers={'X-Oxygen-Workspace-Context':page.evaluate('workspaceSessionContext')})
                    if len(response.json().get('messages',[]))==2:break
                    page.wait_for_timeout(100)
                assert [m['content'] for m in response.json()['messages']]==['Recognized voice','Hello from Qwen']
                assert response.json()['ended'] is True and response.json()['threadId']==thread
                assert not any(m.get('taskHandoff') for m in response.json()['messages'])
                assert page.evaluate('activeThreadId')==thread
                assert not any(url.endswith(('/api/transcribe','/api/tts','/api/chat')) for url in posts)
                assert not outside and not errors,(outside,errors);ctx.close()
                print(f'PASS {width}x{height}: actual HTTPS native account, shared normal composer voice shortcut, owned thread creation, Groq STT/Qwen/Groq TTS synthetic transport, responsive controls, transcript save, no legacy provider calls',flush=True)
        finally:proxy.shutdown();proxy.server_close();server.shutdown();server.server_close()

if __name__=='__main__':
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.getenv('OXYGEN_TEST_CHROMIUM'),args=['--disable-background-networking'])
        for w,h in ((1363,936),(390,844)):run_case(browser,w,h)
        browser.close()
