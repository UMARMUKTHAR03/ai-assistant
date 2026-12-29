"""One explicit provider setup links same-key supported speech without inference."""
import unittest
from unittest.mock import patch
from backend import personal_audio as audio, providers
from tests import test_unified_provider_keys as fixture

def catalog(slot,provider,key,current):
    assert current()
    return ("gemini-transcribe-1",) if slot=="stt" else ("gemini-3.8-flash-tts","gemini-3.8-flash-lite-tts")

class AutoSettings(unittest.TestCase):
    setUp=fixture.UnifiedHTTP.setUp
    client=fixture.UnifiedHTTP.client
    signup=fixture.UnifiedHTTP.signup
    configure=fixture.UnifiedHTTP.configure
    setup_pilot=fixture.UnifiedHTTP.setup_pilot

    def exercise(self,hosted):
        self.configure(hosted)
        limiter=patch.object(self.accounts,"allow",return_value=True);limiter.start();self.addCleanup(limiter.stop)
        with patch.object(providers,"discover",return_value=("gemini-3.5-flash-lite","gemini-3.8-flash")):
            result=self.a.post("/api/provider",json=fixture.discover("gemini-typed",fixture.SECRET))
            self.assertEqual(result.status_code,200,result.text)
            pending=result.json()["pending"]
        self.assertEqual(pending["autoSpeechSlots"],["stt","tts"])
        with patch.object(audio,"catalog",side_effect=catalog) as discover:
            if hosted:
                result=self.b.post("/api/provider",json={**fixture.selection(pending),"autoSpeech":True})
                self.assertEqual(result.status_code,403)
                discover.assert_not_called()
            result=self.a.post("/api/provider",json={**fixture.selection(pending),"autoSpeech":True})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(discover.call_count,2)
            self.assertEqual([x.args[:3] for x in discover.call_args_list],[
                ("stt","gemini",fixture.SECRET),("tts","gemini",fixture.SECRET)])
        result=result.json()
        self.assertEqual(result["speechSetup"],{"stt":"connected","tts":"connected"})
        self.assertEqual(result["personalSpeech"]["stt"]["model"],"gemini-transcribe-1")
        self.assertEqual(result["personalSpeech"]["tts"]["model"],"gemini-3.8-flash-lite-tts")
        self.assertEqual(result["personalSpeech"]["tts"]["voice"],"Charon")
        self.assertFalse(result["personalSpeech"]["tts"]["quotaKnown"])
        self.assertTrue(result["personalSpeech"]["tts"]["linked"])
        chat=result["personal"];speech=result["personalSpeech"]
        self.assertNotIn(fixture.SECRET,str(result))
        with patch.object(audio,"catalog") as discover:
            for wrong in ({"activeRevision":"stale"},{"model":"not-in-catalog"},{"consent":True},{"autoSpeech":True}):
                r=self.a.post("/api/provider",json={"action":"select-model","activeRevision":chat["revision"],"model":"gemini-3.8-flash",**wrong})
                self.assertEqual(r.status_code,400,r.text)
            r=self.a.post("/api/provider",json={"action":"select-model","activeRevision":chat["revision"],"model":"gemini-3.8-flash"})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["personalSpeech"],speech)
            self.assertEqual(r.json()["personal"]["model"],"gemini-3.8-flash")
            self.assertNotEqual(r.json()["personal"]["revision"],chat["revision"])
            chat=r.json()["personal"]
            discover.assert_not_called()
            r=self.a.post("/api/provider",json={"action":"auto-speech","activeRevision":chat["revision"],"consent":True})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["speechSetup"],{"stt":"already-connected","tts":"already-connected"})
            discover.assert_not_called()
        r=self.a.post("/api/provider",json={"action":"disconnect","activeRevision":chat["revision"]})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.a.get("/api/mic").json()["personalSpeech"],{"stt":None,"tts":None})

    def test_owner_one_key_setup_and_compact_model_switch(self):self.exercise(True)
    def test_local_one_key_setup_and_compact_model_switch(self):self.exercise(False)

    def test_no_implicit_speech_and_explicit_existing_connection_setup(self):
        self.configure(False)
        with patch.object(audio,"catalog") as discover:
            chat=fixture.UnifiedHTTP.connect(self,"gemini-typed","gemini-3.8-flash")
            discover.assert_not_called()
            r=self.a.post("/api/provider",json={"action":"auto-speech","activeRevision":chat["revision"],"consent":False})
            self.assertEqual(r.status_code,400,r.text)
            discover.assert_not_called()
        with patch.object(audio,"catalog",side_effect=lambda slot,*args:("gemini-transcribe-1",) if slot=="stt" else (_ for _ in ()).throw(audio.AudioError())):
            r=self.a.post("/api/provider",json={"action":"auto-speech","activeRevision":chat["revision"],"consent":True})
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(r.json()["speechSetup"],{"stt":"connected","tts":"unavailable"})

    def test_agentrouter_and_paid_only_audio_are_never_auto_selected(self):
        self.configure(False)
        for provider in ("openai-typed","agentrouter"):
            with patch.object(providers,"discover",return_value=("model-a","model-b")),patch.object(audio,"catalog") as discover:
                fields={"freeCreditOnly":True} if provider=="agentrouter" else {}
                r=self.a.post("/api/provider",json={**fixture.discover(provider,fixture.SECRET),**fields})
                self.assertEqual(r.status_code,200,r.text)
                r=self.a.post("/api/provider",json={**fixture.selection(r.json()["pending"]),**fields,"autoSpeech":True})
                self.assertEqual(r.status_code,200,r.text)
                self.assertEqual(r.json()["speechSetup"],{"stt":"not-supported","tts":"not-supported"})
                chat=r.json()["personal"]
                r=self.a.post("/api/provider",json={"action":"select-model","activeRevision":chat["revision"],"model":"model-b"})
                self.assertEqual(r.status_code,200,r.text)
                if provider=="agentrouter":self.assertTrue(r.json()["personal"]["freeCreditOnly"])
                r=self.a.post("/api/provider",json={"action":"disconnect","activeRevision":r.json()["personal"]["revision"]})
                self.assertEqual(r.status_code,200,r.text)
                discover.assert_not_called()


class AutoRaces(unittest.TestCase):
    def setUp(self):
        self.store=providers.SessionConnections()
        self.source=providers.Connection("gemini-typed",fixture.SECRET,("a",),"a",search="off")
        self.session=fixture.SESSION;self.owner=fixture.OWNER
        with self.store.lock:self.store._save(self.session,self.owner,self.source,False)
        self.addCleanup(self.store.revoke,self.session)

    def test_manual_pending_override_not_replaced(self):
        conn=audio.SpeechConnection("stt","groq",fixture.OTHER,models=("whisper-large-v3",))
        with self.store.audio.lock:self.store.audio._save((self.session,"stt",True),self.owner,conn,300)
        with patch.object(audio,"catalog",side_effect=catalog) as discover:
            result=self.store.audio.auto_setup(self.session,self.owner,self.source,lambda:True)
            self.assertEqual(result,{"stt":"kept-override","tts":"connected"})
            self.assertEqual(discover.call_count,1)
        self.assertIs(self.store.audio.entries[(self.session,"stt",True)][1],conn)

    def test_revocation_during_catalog_prevents_new_slot(self):
        def revoke(slot,provider,key,current):
            self.store.revoke(self.session)
            self.assertFalse(current())
            return ("gemini-transcribe-1",)
        with patch.object(audio,"catalog",side_effect=revoke) as discover:
            result=self.store.audio.auto_setup(self.session,self.owner,self.source,lambda:self.store.get(self.session,self.owner) is self.source)
            self.assertEqual(result,{"stt":"changed","tts":"changed"})
            self.assertEqual(discover.call_count,1)
        self.assertFalse(self.store.audio.entries)

    def test_slot_disconnect_during_catalog_wins(self):
        def disconnect(slot,provider,key,current):
            if slot=="stt":
                self.store.audio.change(self.session,self.owner,{"action":"disconnect","slot":"stt","activeRevision":""},lambda:True)
                self.assertFalse(current())
                return ("gemini-transcribe-1",)
            return ("gemini-3.8-flash-lite-tts",)
        with patch.object(audio,"catalog",side_effect=disconnect):
            result=self.store.audio.auto_setup(self.session,self.owner,self.source,lambda:True)
            self.assertEqual(result,{"stt":"changed","tts":"connected"})
        self.assertIsNone(self.store.audio.get(self.session,self.owner,"stt"))

if __name__=="__main__":unittest.main()
