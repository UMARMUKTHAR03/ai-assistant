"""One credential per provider, optional independent speech overrides; synthetic only."""
import json
import sqlite3
import unittest
from unittest.mock import patch
from uuid import uuid4
from backend import personal_audio as audio, providers
from backend.accounts import digest, workspace_context
from backend.hosted_oauth import HostedOAuth
from tests import test_hosted_byok, test_accounts

SECRET="synthetic-unified-chat-secret"
OTHER="synthetic-other-credential"
OWNER="a"*32
SESSION="c"*64


def discover(provider,key,active=""):
    return {"action":"discover","activeRevision":active,"provider":provider,"key":key,"consent":True}


def selection(pending,active="",action="connect",model=None):
    return {"action":action,"activeRevision":active,"revision":pending["revision"],"model":model or pending["models"][0],"search":"off","speech":"","consent":True}


def linked(slot,revision,active=""):
    return {"action":"discover-linked","slot":slot,"activeRevision":active,"chatRevision":revision,"consent":True,"version":audio.VERSION}


def speech_selection(pending,slot,active="",voice=""):
    return {"action":"connect","slot":slot,"activeRevision":active,"revision":pending["revision"],"model":pending["models"][0],"voice":voice,"consent":True,"version":audio.VERSION}


class LinkedStore(unittest.TestCase):
    def setUp(self):
        self.store=providers.SessionConnections();self.audio=self.store.audio
        self.addCleanup(self.store.revoke,SESSION)

    def chat(self,provider="gemini-typed",key=SECRET,active=""):
        with patch.object(providers,"discover",return_value=("model-one","model-two")):
            result=self.store.change(SESSION,OWNER,discover(provider,key,active),local_text=True,current=lambda:True)
        result=self.store.change(SESSION,OWNER,selection(result["pending"],active),local_text=True,current=lambda:True)
        return self.store.get(SESSION,OWNER),result["personal"]

    def speech(self,source,slot="stt",model="gemini-transcribe-1",voice="",active=""):
        current=lambda:bool((conn:=self.store.get(SESSION,OWNER)) and conn.credential_id==source.credential_id)
        with patch.object(audio,"catalog",return_value=(model,)) as catalog:
            r=self.audio.change(SESSION,OWNER,linked(slot,source.revision,active),lambda:True,source=source,source_current=current)
            self.assertEqual(catalog.call_args.args[:3],(slot,"gemini" if source.provider=="gemini-typed" else "groq",source.key))
        self.assertTrue(r["pending"]["linked"])
        self.assertNotIn(SECRET,json.dumps(r));self.assertNotIn(source.credential_id,json.dumps(r))
        r=self.audio.change(SESSION,OWNER,speech_selection(r["pending"],slot,active,voice),lambda:True,source=source,source_current=current)
        self.assertTrue(r["personalSpeech"][slot]["linked"])
        return self.audio.get(SESSION,OWNER,slot)

    def test_model_update_keeps_linked_but_new_credential_revokes(self):
        chat,pub=self.chat();self.assertEqual(pub["linkedSpeechSlots"],["stt","tts"])
        stt=self.speech(chat);tts=self.speech(chat,"tts","gemini-3.8-flash-tts","Charon")
        self.assertEqual(stt.key,SECRET);self.assertEqual(tts.key,SECRET)
        self.assertNotIn(SECRET,repr(self.audio.entries));self.assertNotIn(chat.credential_id,repr(self.audio.entries));self.assertNotIn(SECRET,repr(self.store.entries))
        result=self.store.change(SESSION,OWNER,selection(pub,chat.revision,"update","model-two"),local_text=True,current=lambda:True)
        current=self.store.get(SESSION,OWNER)
        self.assertNotEqual(current.revision,chat.revision);self.assertEqual(current.credential_id,chat.credential_id)
        self.assertIs(self.audio.get(SESSION,OWNER,"stt"),stt);self.assertIs(self.audio.get(SESSION,OWNER,"tts"),tts)
        next_chat,_=self.chat("gemini-typed",OTHER,result["personal"]["revision"])
        self.assertNotEqual(next_chat.credential_id,chat.credential_id);self.assertIsNone(self.audio.get(SESSION,OWNER,"stt"));self.assertIsNone(self.audio.get(SESSION,OWNER,"tts"))

    def test_separate_override_survives_chat_disconnect_and_linked_discovery_cancel(self):
        chat,_=self.chat();self.speech(chat)
        data={"action":"discover","slot":"tts","activeRevision":"","provider":"gemini","key":OTHER,"consent":True,"version":audio.VERSION}
        with patch.object(audio,"catalog",return_value=("gemini-3.8-flash-tts",)):
            p=self.audio.change(SESSION,OWNER,data,lambda:True)["pending"]
        r=self.audio.change(SESSION,OWNER,speech_selection(p,"tts",voice="Charon"),lambda:True)
        self.assertFalse(r["personalSpeech"]["tts"]["linked"])
        self.store.change(SESSION,OWNER,{"action":"disconnect","activeRevision":chat.revision},local_text=True,current=lambda:True)
        self.assertIsNone(self.audio.get(SESSION,OWNER,"stt"));self.assertEqual(self.audio.get(SESSION,OWNER,"tts").key,OTHER)
        chat,_=self.chat()
        def catalog(*args):
            self.store.change(SESSION,OWNER,{"action":"disconnect","activeRevision":chat.revision},local_text=True,current=lambda:True)
            return ("gemini-transcribe-1",)
        with patch.object(audio,"catalog",side_effect=catalog):
            with self.assertRaises(audio.AudioError):
                self.audio.change(SESSION,OWNER,linked("stt",chat.revision),lambda:True,source=chat,source_current=lambda:self.store.get(SESSION,OWNER) is chat)
        self.assertNotIn((SESSION,"stt",True),self.audio.entries)

    def test_compact_unified_audio_never_activates_independent_key(self):
        from types import SimpleNamespace
        with patch.object(audio,"catalog",return_value=("whisper-large-v3",)):
            initial=self.audio.change(SESSION,OWNER,{"action":"discover","slot":"stt","activeRevision":"","provider":"groq","key":OTHER,"consent":True,"version":audio.VERSION},lambda:True)["pending"]
        self.audio.change(SESSION,OWNER,speech_selection(initial,"stt"),lambda:True)
        independent=self.audio.get(SESSION,OWNER,"stt")
        with patch.object(providers,"discover",return_value=("model-one","model-two")):
            pending=self.store.change(SESSION,OWNER,discover("gemini-typed",SECRET),local_text=True,current=lambda:True)["pending"]
        result=self.store.change(SESSION,OWNER,{**selection(pending),"unifiedSpeech":True,"autoSpeech":True},local_text=True,current=lambda:True)
        self.assertTrue(result["personal"]["unifiedSpeech"])
        chat=self.store.get(SESSION,OWNER)
        fixture=SimpleNamespace(server=SimpleNamespace(accounts=SimpleNamespace(providers=self.store)),owner=OWNER,session_id=SESSION,audio_enabled=True,headers=SimpleNamespace(get_all=lambda *_:None))
        self.assertIsNone(audio.get(fixture,"stt"))
        with self.assertRaises(audio.AudioError):audio.check_slot(fixture,"stt")
        self.assertIs(self.audio.get(SESSION,OWNER,"stt"),independent)
        with patch.object(audio,"catalog",side_effect=lambda slot,*args:("gemini-transcribe-1",) if slot=="stt" else ("gemini-3.8-flash-tts",)) as lookup:
            self.assertEqual(self.audio.auto_setup(SESSION,OWNER,chat,lambda:True),{"stt":"connected","tts":"connected"})
            self.assertTrue(all(call.args[1:3]==("gemini",SECRET) for call in lookup.call_args_list))
        self.assertIs(self.audio.get(SESSION,OWNER,"stt"),independent)
        self.assertEqual(audio.get(fixture,"stt").key,SECRET)
        self.assertEqual(audio.get(fixture,"tts").key,SECRET)
        self.assertNotIn(OTHER,json.dumps(audio.public(fixture)))
        switched=self.store.change(SESSION,OWNER,{"action":"select-model","activeRevision":chat.revision,"model":"model-two"},local_text=True,current=lambda:True)["personal"]
        self.assertTrue(switched["unifiedSpeech"])
        self.assertEqual(audio.get(fixture,"stt").key,SECRET)
        self.store.change(SESSION,OWNER,{"action":"disconnect","activeRevision":switched["revision"]},local_text=True,current=lambda:True)
        self.assertIs(self.audio.get(SESSION,OWNER,"stt"),independent)
        self.assertFalse(any(idx[2]=="unified-active" for idx in self.audio.entries))

    def test_compact_legacy_local_marker_only_strengthens_revision_gate(self):
        # Legacy local OpenAI path accepts the compact marker, but cannot
        # use it to grant new typed-pilot privileges or silently switch tabs.
        with patch.object(providers,"discover",return_value=("gpt-4o-mini",)) as lookup:
            pending=self.store.change(SESSION,OWNER,{**discover("openai",SECRET),"unifiedSpeech":True})["pending"]
            result=self.store.change(SESSION,OWNER,{**selection(pending),"unifiedSpeech":True})
            active=result["personal"]["revision"]
            self.assertTrue(result["personal"]["unifiedSpeech"])
            with self.assertRaises(ValueError):
                self.store.change(SESSION,OWNER,{**discover("openai",OTHER),"unifiedSpeech":True})
            with self.assertRaises(ValueError):
                self.store.change(SESSION,OWNER,{**discover("deepseek",OTHER,active),"unifiedSpeech":True})
            self.assertEqual(lookup.call_count,1)
            with self.assertRaises(ValueError):
                self.store.change(SESSION,OWNER,{"action":"disconnect","activeRevision":"stale","unifiedSpeech":True})
            self.assertEqual(self.store.get(SESSION,OWNER).revision,active)
            self.store.change(SESSION,OWNER,{"action":"disconnect","activeRevision":active,"unifiedSpeech":True})
            self.assertIsNone(self.store.get(SESSION,OWNER))

    def test_retained_catalog_uses_only_exact_saved_provider_key(self):
        source,_=self.chat()
        data={"action":"discover-retained","activeRevision":source.revision,"provider":source.provider,
              "consent":True,"unifiedSpeech":True}
        with patch.object(providers,"discover",return_value=("model-three",)) as lookup:
            for bad in ({**data,"activeRevision":"stale"},{**data,"provider":"groq"},{**data,"key":OTHER},{**data,"consent":False}):
                with self.assertRaises(ValueError):self.store.change(SESSION,OWNER,bad,local_text=True,current=lambda:True)
            lookup.assert_not_called()
            pending=self.store.change(SESSION,OWNER,data,local_text=True,current=lambda:True)["pending"]
            self.assertEqual(lookup.call_args.args[:2],(source.provider,SECRET))
        self.assertNotIn(SECRET,json.dumps(pending))
        result=self.store.change(SESSION,OWNER,{**selection(pending,source.revision),"unifiedSpeech":True},local_text=True,current=lambda:True)
        self.assertEqual(result["personal"]["model"],"model-three")
        self.assertEqual(self.store.get(SESSION,OWNER).credential_id,source.credential_id)

    def test_expiry_clears_linked_pending_and_active(self):
        chat,_=self.chat();self.speech(chat)
        with patch.object(audio,"catalog",return_value=("gemini-3.8-flash-tts",)):
            self.audio.change(SESSION,OWNER,linked("tts",chat.revision),lambda:True,source=chat,source_current=lambda:True)
        with self.store.lock:self.store._remove((SESSION,False),chat.revision)
        self.assertFalse(self.audio.entries)

    def test_link_requires_current_exact_revision_consent_and_supported_adapter(self):
        chat,_=self.chat()
        with patch.object(audio,"catalog") as catalog:
            for data in (linked("stt","stale"),{**linked("stt",chat.revision),"consent":False},{**linked("stt",chat.revision),"provider":"groq"},{**linked("stt",chat.revision),"key":OTHER}):
                with self.subTest(data=list(data)):
                    with self.assertRaises(audio.AudioError):self.audio.change(SESSION,OWNER,data,lambda:True,source=chat,source_current=lambda:True)
            with self.assertRaises(audio.AudioError):self.audio.change(SESSION,OWNER,linked("stt",chat.revision),lambda:True,source=chat,source_current=lambda:False)
            catalog.assert_not_called()
        for provider in ("anthropic","openrouter-free-key","deepseek","openai-typed"):
            chat,pub=self.chat(provider,active=chat.revision)
            self.assertEqual(pub["linkedSpeechSlots"],["stt"] if provider=="openai-typed" else [])
            with patch.object(audio,"catalog") as catalog:
                with self.assertRaises(audio.AudioError):self.audio.change(SESSION,OWNER,linked("tts",chat.revision),lambda:True,source=chat,source_current=lambda:True)
                catalog.assert_not_called()


class UnifiedHTTP(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp;client=test_accounts.HostedTests.client;signup=test_accounts.HostedTests.signup
    setup_pilot=test_hosted_byok.HostedBYOK.setup_pilot

    def configure(self,hosted):
        if hosted:
            import time
            self.setup_pilot()
            self.server.hosted_personal_api=providers.HostedPersonalAPI(self.accounts.origin,"first@example.org")
            self.server.hosted_oauth=HostedOAuth(self.accounts.origin,openrouter=True,openrouter_test_emails="first@example.org,other@example.org")
            self.server.hosted_verified_text_api=None
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("CREATE TABLE oxygen_verified_workspace_session (digest TEXT PRIMARY KEY,project TEXT NOT NULL,uid TEXT NOT NULL,issued INTEGER NOT NULL,qr_until INTEGER NOT NULL)")
                db.execute("INSERT INTO oxygen_verified_workspace_session SELECT s.digest,i.project,i.uid,?,0 FROM sessions s JOIN oxygen_firebase_native_identity i ON i.owner=s.owner",(int(time.time())-1,))
            flags={"OXYGEN_HOSTED_AUDIO_BYOK":"1","OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED":"1"}
            ready=patch("backend.storage.production_ready",return_value=True);ready.start();self.addCleanup(ready.stop)
        else:
            self.server.local_personal_keys=True;self.server.local_text_byok=True
            for client,name in ((self.a,"first"),(self.b,"other")):
                self.signup(client,name);client.headers.update({"X-Oxygen-Workspace-Context":workspace_context(client.cookies.get("bot_session")),"Sec-Fetch-Site":"same-origin"})
            flags={"OXYGEN_LOCAL_AUDIO_BYOK":"1"}
        env=patch.dict("os.environ",flags);env.start();self.addCleanup(env.stop)

    def connect(self,provider,model):
        with patch.object(providers,"discover",return_value=(model,)) as discover_mock:
            r=self.a.post("/api/provider",json=discover(provider,SECRET));self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(discover_mock.call_args.args[:2],(provider,SECRET));self.assertTrue(callable(discover_mock.call_args.args[2]))
        self.assertNotIn(SECRET,r.text)
        r=self.a.post("/api/provider",json=selection(r.json()["pending"]));self.assertEqual(r.status_code,200,r.text)
        self.assertNotIn(SECRET,r.text);return r.json()["personal"]

    def exercise_linked(self,hosted):
        self.configure(hosted)
        chat=self.connect("gemini-typed","gemini-3.8-flash")
        self.assertEqual(chat["linkedSpeechSlots"],["stt","tts"])
        headers={"X-Oxygen-Provider":chat["revision"]}
        for slot,model,voice in (("stt","gemini-transcribe-1",""),("tts","gemini-3.8-flash-tts","Charon")):
            req=linked(slot,chat["revision"])
            with patch.object(audio,"catalog",return_value=(model,)) as catalog:
                for foreign in (self.b,):
                    self.assertIn(foreign.post("/api/provider/audio",json=req).status_code,(403,409))
                self.assertIn(self.a.post("/api/provider/audio",json={**req,"chatRevision":"stale"}).status_code,(403,409));catalog.assert_not_called()
                r=self.a.post("/api/provider/audio",json=req);self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(catalog.call_args.args[:3],(slot,"gemini",SECRET));catalog.assert_called_once()
            self.assertNotIn(SECRET,r.text);self.assertTrue(r.json()["pending"]["linked"])
            r=self.a.post("/api/provider/audio",json=speech_selection(r.json()["pending"],slot,voice=voice));self.assertEqual(r.status_code,200,r.text)
            headers["X-Oxygen-Audio-"+slot.upper()]=r.json()["personalSpeech"][slot]["revision"]
        self.assertEqual(self.b.get("/api/mic").json()["personalSpeech"],{"stt":None,"tts":None})
        self.assertTrue(self.a.get("/api/mic").json()["personalSpeech"]["stt"]["linked"])
        with patch("backend.verified_og_text.reply",return_value="Linked own-key voice result") as reply:
            r=self.a.post("/api/chat",headers=headers,json={"message":"Hello","threadId":"dot","personalVoice":True,"voice":{"session":str(uuid4()),"turn":str(uuid4())}})
            self.assertEqual(r.status_code,200,r.text);self.assertIn("Linked own-key voice result",r.text);self.assertEqual(reply.call_args.args[0].key,SECRET)
        r=self.a.post("/api/provider",json={"action":"disconnect","activeRevision":chat["revision"]});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.a.get("/api/mic").json()["personalSpeech"],{"stt":None,"tts":None})
        for path in self.root.rglob("*"):
            if path.is_file():self.assertNotIn(SECRET.encode(),path.read_bytes())

    def test_hosted_private_key_once_chat_and_voice(self):self.exercise_linked(True)
    def test_local_key_once_chat_and_voice(self):self.exercise_linked(False)

    def test_exact_owner_gate_all_other_typed_provider_catalogs(self):
        self.configure(True)
        # Reset synthetic test limiter between distinct provider choices; no live calls.
        for provider,model in (("openai-typed","gpt-6"),("groq","openai/gpt-oss-20b"),("anthropic","claude-sonnet-fixture"),("deepseek","deepseek-chat"),("openrouter-free-key","openrouter/free")):
            with self.subTest(provider=provider),patch.object(self.accounts,"allow",return_value=True):
                self.assertEqual(self.b.post("/api/provider",json=discover(provider,OTHER)).status_code,403)
                chat=self.connect(provider,model)
                self.assertEqual(self.a.get("/api/status").json()["personal"]["provider"],provider)
                self.assertNotIn("personal",self.b.get("/api/status").json())
                r=self.a.post("/api/provider",json={"action":"disconnect","activeRevision":chat["revision"]});self.assertEqual(r.status_code,200,r.text)
        with sqlite3.connect(self.accounts.db) as db:
            session=digest(self.a.headers["Cookie"].split("=",1)[1]);db.execute("DELETE FROM oxygen_verified_workspace_session WHERE digest=?",(session,))
        with patch.object(providers,"discover") as catalog:
            self.assertEqual(self.a.post("/api/provider",json=discover("groq",SECRET)).status_code,403);catalog.assert_not_called()

if __name__=="__main__":unittest.main()
