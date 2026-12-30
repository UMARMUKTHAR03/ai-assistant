"""Actual local Chromium UI/API, synthetic voice registry, no playback or providers."""
import json
import os
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from secrets import token_urlsafe
from playwright.sync_api import sync_playwright,expect
from app import Chat,ThreadingHTTPServer
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter,TranscriptionJobs
from tests.browser_workspace_entry import Quiet

FIXTURE=r"""
window.voiceFixture=[
  {voiceURI:"fixture:remote",name:"Remote fixture",lang:"ta-IN",localService:false,default:true},
  {voiceURI:"fixture:en",name:"Local English",lang:"en-US",localService:true,default:false},
  {voiceURI:"fixture:ta",name:"Local Tamil",lang:"ta-IN",localService:true,default:false}
];
window.previewed=[];
Object.defineProperty(speechSynthesis,"getVoices",{configurable:true,value:()=>window.voiceFixture});
Object.defineProperty(speechSynthesis,"speak",{configurable:true,writable:true,value:u=>{
  if(u.voice?.localService!==true) throw Error("Unsafe remote voice");
  previewed.push({voice:u.voice.voiceURI,text:u.text});
  u.onstart?.();u.onend?.();
}});
Object.defineProperty(speechSynthesis,"cancel",{configurable:true,writable:true,value:()=>{}});
Object.defineProperty(window,"SpeechSynthesisUtterance",{configurable:true,value:class {constructor(text){this.text=text;}}});
"""


def run():
    with TemporaryDirectory() as tmp,sync_playwright() as pw:
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
        server.accounts=Accounts(Path(tmp),lambda path:Chat(path,MockAdapter()))
        server.local_personal_keys=False
        origin=f"http://127.0.0.1:{server.server_port}"
        Thread(target=server.serve_forever,daemon=True).start()
        try:
            browser=pw.chromium.launch(executable_path=os.getenv("OXYGEN_TEST_CHROMIUM"),args=["--disable-background-networking"])
            for mobile in (False,True):
                ctx=browser.new_context(viewport={"width":390 if mobile else 1363,"height":844 if mobile else 936},has_touch=mobile,service_workers="block")
                ctx.add_init_script(FIXTURE)
                outside=[];errors=[]
                def guard(route):
                    if route.request.url.startswith(origin+"/"):return route.continue_()
                    outside.append(route.request.url);route.abort()
                ctx.route("**/*",guard)
                def post(path,data):
                    response=ctx.request.post(origin+path,headers={"Origin":origin},data=data)
                    assert response.ok,(path,response.status,response.text())
                    return response.json()
                post("/auth/register",{"name":"Voice fixture","email":f"voice-{mobile}@example.test","password":token_urlsafe(18)})
                post("/api/settings",{"ui_prefs":json.dumps({"voice":"fixture:remote"})})
                page=ctx.new_page();page.set_default_timeout(7000)
                page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(origin)
                expect(page.locator("#message")).to_be_enabled()
                page.wait_for_function("() => prefs.voice==='fixture:remote'")
                assert page.evaluate("callVoice('இது சோதனை.').voiceURI==='fixture:ta'")
                assert page.evaluate("callVoice('English phrase').voiceURI==='fixture:en'")
                # A stale remote voice cannot be invoked directly; with no local
                # Tamil available, server-local failure gives truthful notice.
                result=page.evaluate("""async () => {
                  const list=voiceFixture,oldServer=speakViaServerTts;
                  voiceFixture=list.filter(v=>v.voiceURI==='fixture:remote'||v.voiceURI==='fixture:en');
                  let attempts=0,initial=previewed.length;
                  speakViaServerTts=async()=>{attempts++;throw Object.assign(Error('No local Tamil voice is available.'),{status:422})};
                  try{
                    const text='இது சோதனை.';
                    const noMatch=callVoice(text)===undefined;
                    const notice=await speakCallSentence(text,voiceFixture[0],new AbortController().signal,()=>{});
                    return {noMatch,notice,attempts,played:previewed.length-initial};
                  } finally{voiceFixture=list;speakViaServerTts=oldServer}
                }""")
                assert result=={"noMatch":True,"notice":"No local Tamil voice is available.","attempts":1,"played":0},result
                # Explicit API voice stays server-routed, never a remote
                # browser voice or unreported alternate after provider failure.
                result=page.evaluate("""async () => {
                  const oldProvider=window.personalProvider,oldServer=speakViaServerTts;
                  let attempts=0,initial=previewed.length;
                  window.personalProvider={speech:'alloy'};
                  speakViaServerTts=async()=>{attempts++;return ''};
                  try{
                    const text='இது சோதனை.';
                    const yes=await speakCallSentence(text,callVoice(text),new AbortController().signal,()=>{});
                    speakViaServerTts=async()=>{attempts++;throw Error('provider unavailable')};
                    const no=await speakCallSentence(text,callVoice(text),new AbortController().signal,()=>{});
                    return {yes,no,attempts,played:previewed.length-initial};
                  } finally{window.personalProvider=oldProvider;speakViaServerTts=oldServer}
                }""")
                assert result=={"yes":"","no":"Selected API voice is unavailable.","attempts":2,"played":0},result
                # A unified own-key selection cannot read locally or use an
                # independent/stale provider, even with an installed device
                # voice and a server failure. Only linked matching slots allow
                # provider playback and ordinary call eligibility.
                result=page.evaluate("""async () => {
                  const oldProvider=window.personalProvider,oldSpeech=window.personalSpeech,oldServer=speakViaServerTts;
                  let attempts=0,initial=previewed.length;
                  window.personalProvider={provider:'gemini-typed',revision:'chat',unifiedSpeech:true};
                  speakViaServerTts=async()=>{attempts++;throw Object.assign(Error('unavailable'),{status:403})};
                  const text='English fixture.', notices=[], eligible=[];
                  try{
                    const matching={provider:'gemini',linked:true,revision:'tts'};
                    for(const tts of [null,{...matching,linked:false},{...matching,provider:'groq'},matching]){
                      window.personalSpeech={stt:{...matching,revision:'stt'},tts};
                      eligible.push(eligiblePersonalVoice(selectedCallProvider()));
                      notices.push(await speakCallSentence(text,callVoice(text),new AbortController().signal,()=>{}));
                    }
                    return {attempts,played:previewed.length-initial,notices,eligible};
                  }finally{window.personalProvider=oldProvider;window.personalSpeech=oldSpeech;speakViaServerTts=oldServer;}
                }""")
                assert result=={"attempts":1,"played":0,"eligible":[False,False,False,True],"notices":[
                    "The selected model connection has no supported spoken-reply capability."]*3+
                    ["Selected API voice connection changed or is unavailable. Reconnect before calling."]},result
                # Stale preference cannot be re-confirmed; clear it manually.
                page.evaluate("chooseVoice('voice')")
                dlg=page.get_by_role("dialog",name="Chat voice",exact=True)
                expect(dlg.get_by_role("button",name="Remote fixture · ta-IN",exact=True)).to_have_count(0)
                expect(dlg.get_by_text("Saved voice is not available locally",exact=False)).to_be_visible()
                dlg.get_by_role("button",name="Done",exact=True).click()
                expect(dlg.get_by_role("status")).to_contain_text("Choose an available local voice")
                dlg.get_by_role("button",name="System default",exact=True).click()
                assert page.evaluate("previewed.at(-1).voice==='fixture:en'")
                dlg.get_by_role("button",name="Done",exact=True).click()
                expect(dlg).to_have_count(0)
                assert json.loads(ctx.request.get(origin+"/api/settings").json()["config"]["ui_prefs"])["voice"]==""
                # With only a remote voice available, preview cannot invoke it.
                page.evaluate("voiceFixture=voiceFixture.filter(v=>!v.localService); chooseVoice('voice')")
                expect(dlg.get_by_text("No installed local voices",exact=False)).to_be_visible()
                before=page.evaluate("previewed.length")
                dlg.get_by_role("button",name="System default",exact=True).click()
                expect(dlg.get_by_role("status")).to_contain_text("No local device voice")
                assert page.evaluate("previewed.length")==before
                dlg.get_by_role("button",name="Done",exact=True).click()
                expect(dlg).to_have_count(0)
                assert errors==[],errors
                assert outside==[],outside
                print(("mobile" if mobile else "desktop")+": stale remote blocked; matching local; no-local unavailable; explicit API preserved; manual clear PASS")
                ctx.close()
            browser.close()
        finally:server.shutdown();server.server_close()

if __name__=="__main__":run()
