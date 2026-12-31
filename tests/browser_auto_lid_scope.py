"""Independent disposable-account preference-change regression. No real media/provider or actions."""
from pathlib import Path
import os,secrets,json
from tests.browser_auto_lid import *
os.environ["BOT_BROWSER_VOICE_INSTALLER"]="1"
with TemporaryDirectory() as tmp,sync_playwright() as pw:
 srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
 srv.accounts=Accounts(Path(tmp),lambda p:Chat(p,MockAdapter()));srv.local_personal_keys=False;origin=f'http://127.0.0.1:{srv.server_port}';Thread(target=srv.serve_forever,daemon=True).start()
 try:
  b=pw.chromium.launch(executable_path=os.environ['OXYGEN_TEST_CHROMIUM'],args=['--disable-background-networking']);c=b.new_context(service_workers='allow',viewport={'width':1363,'height':936})
  c.add_init_script(MEDIA);outside=[];posts=[];actions=[];errors=[];held=[];mode={'hold':False}
  def route(r):
   if not r.request.url.startswith((origin+'/', 'blob:')):outside.append(r.request.url);return r.abort()
   path=r.request.url.removeprefix(origin)
   if path=='/api/transcribe' and r.request.method=='POST':
    posts.append(path)
    if mode['hold']:held.append(r);return
    return r.fulfill(json={'outcome':'transcript','text':'Open YouTube'})
   if path=='/api/shared-free-voice/status':return r.fulfill(json={'available':True,'transcription':True,'reviewedText':True,'ttsLanguages':[]})
   if r.request.method=='POST' and any(x in path for x in ('/tts','/transcri','/api/chat','/api/shared-tod-call','/api/skydive','/api/browser')):actions.append(path);return r.abort()
   return r.continue_()
  c.route('**/*',route);assert c.request.post(origin+'/auth/register',headers={'Origin':origin},data={'name':'Synthetic choice fixture','email':secrets.token_hex(6)+'@example.test','password':secrets.token_urlsafe(20)}).ok
  p=c.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda d:d.accept());p.goto(origin);wait(p,'window.account && !input.disabled && window.publisherVoice.enabled && micConfig?.ready')
  def pref(value):p.evaluate('(v)=>savePreferences({sttEngine:v,deviceDictationChoice:v==="tinyasr-auto"?"auto":"configured"})',value);wait(p,'prefs.sttEngine==='+json.dumps(value))
  def end():
   if p.evaluate('!!activeCall'):p.locator('#call-end').click();wait(p,'!activeCall')
  def sky_open():sidebar_action(p,'#sky-open');expect(p.locator('#skydive')).to_be_visible()
  pref('tinyasr-auto');p.evaluate("window.sharedDemoSelected=()=>true");n=p.evaluate('fx.streams.length');p.locator('#voice-shortcut').click();expect(p.locator('#turn-status')).to_contain_text('Shared demo text does not use your key');assert p.evaluate('fx.streams.length')==n and p.evaluate('!activeCall')
  sidebar_action(p,'#dot-mode-btn');wait(p,"activeThreadId==='dot'&&!input.disabled");p.locator('#call-open').click();expect(p.locator('#turn-status')).to_contain_text('Shared demo text does not use your key');assert p.evaluate('fx.streams.length')==n and p.evaluate('!activeCall')
  p.evaluate("window.sharedDemoSelected=()=>false;micConfig.sharedTODCallConfigured=true");p.locator('#call-open').click();expect(p.locator('#turn-status')).to_contain_text('Managed or hosted shared calls require');assert p.evaluate('fx.streams.length')==n and p.evaluate('!activeCall')
  # In managed configured-speech entry, first-use ordinary Mithi setup
  # must not interrupt the actual receipt-bearing consent flow.
  pref('configured');p.evaluate("""()=>{fx.originalConfirm=window.confirm;fx.managedPrompts=[];window.confirm=m=>{fx.managedPrompts.push(m);return false;};}""")
  p.locator('#call-open').click();wait(p,"fx.managedPrompts.some(m=>m.startsWith('Use shared hosted voice'))")
  assert p.evaluate('!activeCall && fx.streams.length==='+str(n)+' && prefs.deviceReplyChoice==="ask"')
  expect(p.get_by_role('dialog',name='Set up private reply voice')).to_have_count(0)
  p.evaluate("()=>{window.confirm=fx.originalConfirm;delete fx.originalConfirm;}");pref('tinyasr-auto')
  print('PASS managed configured call reaches existing consent, not ordinary Mithi setup; cancel opens no mic',flush=True)
  p.evaluate("micConfig.sharedTODCallConfigured=false");sky_open();sky=p.locator('#skydive');smic=sky.locator('#sky-mic');result=sky.locator('.sky-result');field=sky.get_by_role('textbox',name='Control computer',exact=True)
  smic.click();expect(result).to_contain_text('Automatic');assert p.evaluate('fx.streams.length')==n
  # Text-only review is allowed and must survive a later speech preference change.
  field.fill('Open YouTube');p.evaluate("document.querySelector('#skydive form').requestSubmit()")
  expect(result).to_contain_text('Review action');expect(result.get_by_role('link')).to_be_visible();pref('configured');pref('tinyasr-auto');expect(result.get_by_role('link')).to_be_visible();expect(field).to_have_value('Open YouTube')
  result.get_by_role('button',name='Cancel action').click();field.fill('');p.evaluate('window.closeSkydive()');print('PASS new auto-mode guard ordinary/TOD/Sky; typed Sky review preserved across engine changes',flush=True)
  pref('configured');sidebar_action(p,'#new-chat-btn');wait(p,"activeThreadId==='__draft__'&&!input.disabled");p.evaluate("savePreferences({deviceReplyChoice:'configured'})");p.locator('#voice-shortcut').click();wait(p,"activeCall?.phase==='Listening'")
  assert p.evaluate("fx.streams.at(-1).readyState==='live'");pref('tinyasr-auto');wait(p,"!activeCall && fx.streams.at(-1).readyState==='ended'",5000);print('PASS configured ordinary call restored explicitly, retired on auto preference hydration with mic closed',flush=True)
  pref('configured');sky_open();smic.click();expect(sky).to_have_attribute('data-mic-state','recording');pref('tinyasr-auto');wait(p,"!window.skydiveMicActive() && fx.streams.at(-1).readyState==='ended'",5000);assert not posts;print('PASS configured Sky active mic retired on auto preference hydration, no audio POST',flush=True)
  # Actual prior speech Stop with response held. Preference changes while STT
  # pending must abort/discard results and prevent stale reviewed action.
  pref('configured');field.fill('');smic.click();expect(sky).to_have_attribute('data-mic-state','recording');p.evaluate('fx.node.port.onmessage({data:new Float32Array(16000).fill(.12)})');mode['hold']=True;smic.click()
  for i in range(100):
   if held:break
   p.wait_for_timeout(50)
  assert len(held)==1 and posts==['/api/transcribe'];pref('tinyasr-auto');p.wait_for_timeout(100)
  try:held.pop().fulfill(json={'outcome':'transcript','text':'Open YouTube'})
  except Exception:pass
  p.wait_for_timeout(400);expect(field).to_have_value('');expect(result.get_by_role('link')).to_have_count(0);assert p.evaluate("fx.streams.at(-1).readyState==='ended'")
  print('PASS held authorized local speech response cannot create stale draft/action after auto selection',flush=True)
  # A fresh, previously recognized spoken review is not permitted to survive
  # the change as an executable action, while a separately typed one is.
  pref('configured');mode['hold']=False;smic.click();expect(sky).to_have_attribute('data-mic-state','recording');p.evaluate('fx.node.port.onmessage({data:new Float32Array(16000).fill(.12)})');smic.click()
  expect(field).to_have_value('Open YouTube');expect(result.get_by_role('link')).to_be_visible();pref('tinyasr-auto');expect(result.get_by_role('link')).to_have_count(0)
  assert not actions and not outside and not errors,(actions,outside,errors)
  print('PASS previously recognized spoken action invalidated, no action/extra speech or external provider request',flush=True)
  # Existing signed-in shared reviewed turn is also explicitly consented voice.
  p.evaluate('window.closeSkydive()');pref('configured');sidebar_action(p,'#dot-mode-btn');wait(p,"activeThreadId==='dot'&&!input.disabled")
  p.evaluate("()=>{micConfig={...micConfig,sharedSpeechPilotConfigured:true};window.syncSharedVoiceEntry();window.openSharedVoice({scope:'tod',seconds:60});}")
  dialog=p.get_by_role('dialog',name='Shared voice — one reviewed turn');expect(dialog).to_be_visible();dialog.get_by_role('button',name='Record',exact=False).first.click();wait(p,"fx.streams.at(-1).readyState==='live' && window.sharedVoiceBusy()")
  pref('tinyasr-auto');wait(p,"!window.sharedVoiceBusy() && fx.streams.at(-1).readyState==='ended'",5000);assert not actions and len(posts)==2 and not outside and not errors,(actions,posts,outside,errors)
  print('PASS shared reviewed active capture retired without transcribe/send or receipt bypass; exactly two explicit local synthetic STT fixture requests total',flush=True)
  c.close();b.close()
 finally:srv.shutdown();srv.server_close()
