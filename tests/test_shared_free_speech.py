"""Synthetic provider and local fixture registry; never contacts Groq."""
import io
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Thread
from concurrent.futures import ThreadPoolExecutor
import uuid
import unittest
from unittest.mock import patch,Mock
from queue import Queue
import wave
from backend.shared_free_speech import SpeechBudget,SpeechFailure,SpeechTransport,Turn,SharedFreeSpeech,audio_units,tts_input
from tests import test_shared_free_text as shared_tests

ROUTE='/api/shared-free-voice/'


def waveform(seconds=1):
    out=io.BytesIO()
    with wave.open(out,'wb') as f:
        f.setparams((1,2,16000,0,'NONE',''));f.writeframes(b'\x00\x20'*(16000*seconds))
    return out.getvalue()


class SpeechBudgetTests(unittest.TestCase):
    def test_quantized_duration_and_language_bounds(self):
        self.assertEqual(audio_units(bytes(9600)),10)
        self.assertEqual(audio_units(bytes(32000*11+2)),12)
        self.assertEqual(audio_units(bytes(32000*60)),60)
        self.assertGreater(tts_input({'text':'Hello','language':'en'})[2],len('Hello'))
        self.assertEqual(tts_input({'text':'مرحبا','language':'ar'})[1],'ar')
        self.assertEqual(tts_input({'text':'“Hello”—I’m ready…','language':'en'})[0], chr(34)+'Hello'+chr(34)+'-I'+chr(39)+'m ready...')
        for data in ({'text':'வணக்கம்','language':'en'},{'text':'வணக்கம்','language':'ta'},{'text':'[shout] Hi','language':'en'},{'text':'a'*201,'language':'en'}):
            with self.assertRaises(SpeechFailure):tts_input(data)
    def test_concurrency_replay_restart_and_failure(self):
        with TemporaryDirectory() as d,patch('backend.storage.production_ready',return_value=True):
            db=Path(d)/'registry.db';owner=uuid.uuid4().hex;rid=uuid.uuid4().hex
            b=SpeechBudget(db);b.reserve('stt',10,owner=owner,request=rid)
            with self.assertRaises(SpeechFailure) as e:SpeechBudget(db).reserve('tts',150,owner=owner,request=rid)
            self.assertEqual(e.exception.status,409)
            b.reserve('tts',150,owner=owner,request=uuid.uuid4().hex)
            with self.assertRaises(SpeechFailure) as e:b.reserve('stt',10,owner=owner,request=uuid.uuid4().hex)
            self.assertEqual(e.exception.status,429)
            ledgers=[SpeechBudget(db) for _ in range(8)]
            def charge(i):
                try:ledgers[i].reserve('stt',10);return 0
                except SpeechFailure as e:return e.status
            with ThreadPoolExecutor(max_workers=8) as pool:results=list(pool.map(charge,range(8)))
            self.assertEqual(results.count(0),2)
            self.assertEqual(results.count(429),6)
            self.assertNotIn(owner.encode(),db.read_bytes())
            self.assertNotIn(rid.encode(),db.read_bytes())
            with sqlite3.connect(db) as cn:cn.execute('DROP TABLE oxygen_shared_voice_reservations_v1')
            with self.assertRaises(SpeechFailure) as e:b.reserve('stt',10)
            self.assertEqual(e.exception.status,503)
    def test_fixed_transport_and_429(self):
        con=Mock();con.sock=None;response=con.getresponse.return_value
        response.status=429;factory=Mock(return_value=con);adapter=SpeechTransport('synthetic-fixture-key-only',factory)
        with self.assertRaises(SpeechFailure) as e:adapter.stt(bytes(32000),'ta',Turn())
        self.assertEqual(e.exception.status,429)
        self.assertEqual(factory.call_args.args[:2],('api.groq.com',443))
        args=con.request.call_args.args
        self.assertEqual(args[1],'/openai/v1/audio/transcriptions');self.assertIn(b'whisper-large-v3',args[2]);con.request.assert_called_once()
        response.status=200;response.getheader.return_value='audio/wav';response.read.return_value=waveform()
        self.assertEqual(adapter.tts('Hello','en',Turn()),waveform())
        self.assertEqual(con.request.call_args.args[1],'/openai/v1/audio/speech')
        self.assertIn(b'canopylabs/orpheus-v1-english',con.request.call_args.args[2])

    def test_audio_seconds_and_tts_weighted_caps(self):
        with TemporaryDirectory() as d,patch('backend.storage.production_ready',return_value=True):
            db=Path(d)/'db';b=SpeechBudget(db)
            for _ in range(8):
                b.reserve('stt',60)
                with sqlite3.connect(db) as cn:cn.execute("UPDATE oxygen_shared_voice_reservations_v1 SET at=CAST(strftime('%s','now') AS INTEGER)-61")
            with self.assertRaises(SpeechFailure) as e:b.reserve('stt',10)
            self.assertEqual(e.exception.status,429)
            for _ in range(5):
                b.reserve('tts',328)
                with sqlite3.connect(db) as cn:cn.execute("UPDATE oxygen_shared_voice_reservations_v1 SET at=CAST(strftime('%s','now') AS INTEGER)-61")
            with self.assertRaises(SpeechFailure) as e:b.reserve('tts',328)
            self.assertEqual(e.exception.status,429)
        with TemporaryDirectory() as d,patch('backend.storage.production_ready',return_value=False):
            with self.assertRaises(sqlite3.Error):SpeechBudget(Path(d)/'db')
    def test_transport_timeout_transient_and_bad_audio_never_retry(self):
        con=Mock();con.sock=None;adapter=SpeechTransport('synthetic-fixture-key-only',Mock(return_value=con));turn=Turn()
        con.connect.side_effect=turn.expire
        with self.assertRaises(SpeechFailure) as e:adapter.stt(bytes(32000),'ta',turn)
        self.assertEqual(e.exception.status,503);con.request.assert_not_called()
        con.connect.side_effect=None;result=con.getresponse.return_value;result.status=502
        with self.assertRaises(SpeechFailure) as e:adapter.stt(bytes(32000),'ta',Turn())
        self.assertEqual(e.exception.status,503);con.request.assert_called_once()
        result.status=200;result.getheader.return_value='audio/wav';result.read.return_value=waveform()[:-1]
        with self.assertRaises(SpeechFailure) as e:adapter.tts('Hello','en',Turn())
        self.assertEqual(e.exception.status,503);self.assertEqual(con.request.call_count,2)


class SpeechHTTPTests(unittest.TestCase):
    setUp=shared_tests.SharedFreeTests.setUp
    client=shared_tests.SharedFreeTests.client
    signup=shared_tests.SharedFreeTests.signup
    setup_pilot=shared_tests.SharedFreeTests.setup_pilot
    configure=shared_tests.SharedFreeTests.configure
    def prepare(self):
        self.configure()
        self.api.state.mic=(9600,1920000,192000,Mock(side_effect=AssertionError('legacy upstream bypass')))
        self.api.workspace_dictation=True
        self.env.update({'OXYGEN_SHARED_FREE_SPEECH_PILOT':'1','OXYGEN_GROQ_SPEECH_LIMITS_REVIEWED':'1','OXYGEN_PUBLIC_GROQ_KEY':'synthetic-fixture-key-only'})
        self.speech=self.server.shared_free_speech=SharedFreeSpeech.from_env(self.env,self.server.oxygen_unified,self.accounts,self.server.shared_free_text)
        self.assertIsNotNone(self.speech)
        self.transport=self.speech.transport=Mock(stt=Mock(return_value='வணக்கம்'),tts=Mock(return_value=waveform()))
    def headers(self,rid=None,**extra):
        return {'X-Shared-Voice-Request':rid or uuid.uuid4().hex,'X-Shared-Voice-Consent':'1','X-Speech-Language':'ta','Content-Type':'audio/wav',**extra}
    def test_status_is_current_session_only_and_does_not_reserve(self):
        self.prepare()
        self.assertTrue(self.a.get('/api/mic').json()['sharedSpeechPilotConfigured'])
        result=self.a.post(ROUTE+'status')
        self.assertEqual(result.status_code,200,result.text)
        self.assertEqual(result.json(),{'available':True,'transcription':True,'reviewedText':True,'ttsLanguages':['en','ar'],'livePrefixAvailable':True})
        self.assertEqual(self.a.post(ROUTE+'status',content=b'not empty').status_code,400)
        self.assertEqual(self.a.post(ROUTE+'status',headers={'Origin':'https://bad.invalid'}).status_code,403)
        self.assertEqual(self.a.post(ROUTE+'status',headers={'X-Oxygen-Workspace-Context':'stale'}).status_code,401)
        self.assertEqual(self.a.post(ROUTE+'status',headers={'X-Shared-Voice-Consent':'1'}).status_code,400)
        self.transport.stt.assert_not_called();self.transport.tts.assert_not_called()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],0)
        with patch('backend.storage.production_ready',return_value=False):
            self.assertEqual(self.a.post(ROUTE+'status').status_code,403)
        self.server.shared_free_speech=None
        self.assertFalse(self.a.get('/api/mic').json()['sharedSpeechPilotConfigured'])
        self.assertEqual(self.a.post(ROUTE+'status').status_code,404)

    def test_one_remaining_attempt_prefers_final_not_live_prefix(self):
        self.prepare()
        self.assertTrue(self.a.post(ROUTE+'status').json()['livePrefixAvailable'])
        self.assertEqual(self.a.post(ROUTE+'transcribe',content=waveform(),headers=self.headers()).status_code,200)
        status=self.a.post(ROUTE+'status')
        self.assertTrue(status.json()['available'])
        self.assertFalse(status.json()['livePrefixAvailable'])
        self.transport.stt.assert_called_once()

    def test_status_denies_revoked_native_registry_even_with_cached_login(self):
        self.prepare()
        self.assertEqual(self.a.get('/api/session').status_code,200)
        self.assertEqual(self.a.post(ROUTE+'status').status_code,200)
        with sqlite3.connect(self.accounts.db) as db:
            db.execute("DELETE FROM oxygen_verified_workspace_session WHERE uid='first'")
        self.assertEqual(self.a.get('/api/session').status_code,200)
        self.assertEqual(self.a.post(ROUTE+'status').status_code,403)
        self.transport.stt.assert_not_called();self.transport.tts.assert_not_called()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_text_reservations_v1').fetchone()[0],0)

    def test_default_off_and_invalid_activation(self):
        self.prepare()
        self.assertFalse(self.api.workspace_dictation)
        with patch('backend.storage.production_ready',return_value=False):
            self.assertIsNone(SharedFreeSpeech.from_env(self.env,self.server.oxygen_unified,self.accounts,self.server.shared_free_text))
        self.assertIsNone(self.api.state.mic)
        self.server.shared_free_speech=None
        self.assertEqual(self.a.post(ROUTE+'transcribe',content=waveform(),headers=self.headers()).status_code,404)
        self.transport.stt.assert_not_called()
    def test_http_consent_mime_language_quotas_and_guest(self):
        self.prepare(); self.server.oxygen_unified.handle=self.api.handle
        self.assertEqual(self.a.post(ROUTE+'transcribe',content=waveform(),headers=self.headers(**{'X-Shared-Voice-Consent':'0'})).status_code,400)
        self.assertEqual(self.a.post(ROUTE+'transcribe',content=waveform()[:-2],headers=self.headers()).status_code,400)
        self.assertEqual(self.a.post(ROUTE+'transcribe',content=waveform(),headers=self.headers(Origin='https://bad.invalid')).status_code,403)
        self.assertEqual(self.a.post(ROUTE+'tts',json={'language':'ta','text':'வணக்கம்'},headers=self.headers(**{'Content-Type':'application/json'})).status_code,400)
        self.transport.stt.assert_not_called();self.transport.tts.assert_not_called()
        rid=uuid.uuid4().hex
        r=self.a.post(ROUTE+'transcribe',content=waveform(),headers=self.headers(rid));self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['text'],'வணக்கம்')
        self.assertEqual(self.a.post(ROUTE+'transcribe',content=waveform(),headers=self.headers(rid)).status_code,409)
        r=self.b.post(ROUTE+'tts',json={'language':'en','text':'Hello'},headers=self.headers(**{'Content-Type':'application/json'}));self.assertEqual(r.status_code,200);self.assertEqual(r.content,waveform())
        for _ in range(2):
            r=self.a.post('/v1/mic',content=waveform()[44:],headers={'Content-Type':'application/octet-stream'});self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.b.post('/v1/mic',content=waveform()[44:],headers={'Content-Type':'application/octet-stream'}).status_code,429)
        self.assertEqual(self.transport.stt.call_count,3);self.transport.tts.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],4)
    def test_upstream_429_and_stop_are_not_refunded(self):
        self.prepare();self.transport.stt.side_effect=SpeechFailure(429)
        self.assertEqual(self.a.post(ROUTE+'transcribe',content=waveform(),headers=self.headers()).status_code,429)
        self.transport.stt.assert_called_once();self.transport.tts.assert_not_called()
        started=Event();res=Queue();rid=uuid.uuid4().hex
        def blocking(pcm,language,turn):
            started.set();self.assertTrue(turn.stopped.wait(4));turn.check()
        self.transport.stt.side_effect=blocking
        worker=Thread(target=lambda:res.put(self.a.post(ROUTE+'transcribe',content=waveform(),headers=self.headers(rid))))
        worker.start()
        try:
            self.assertTrue(started.wait(4))
            self.assertFalse(self.b.post(ROUTE+'cancel',headers={'X-Shared-Voice-Request':rid}).json()['stopped'])
            self.assertTrue(self.a.post(ROUTE+'cancel',headers={'X-Shared-Voice-Request':rid}).json()['stopped'])
            worker.join(5);self.assertFalse(worker.is_alive());self.assertEqual(res.get_nowait().status_code,409)
        finally:worker.join(5)
        with sqlite3.connect(self.accounts.db) as db:self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],2)

    def test_own_key_selected_during_shared_request_revokes_before_dispatch_and_publication(self):
        from backend import personal_audio, providers
        self.prepare()
        self.server.hosted_verified_text_api=providers.HostedVerifiedTextAPI(self.accounts.origin)
        flags={"OXYGEN_HOSTED_AUDIO_BYOK":"1","OXYGEN_HOSTED_AUDIO_BYOK_REVIEWED":"1"}
        with patch.dict("os.environ",flags):
            def pending(slot,model):
                with patch.object(personal_audio,"catalog",return_value=(model,)):
                    r=self.a.post("/api/provider/audio",json={"action":"discover","slot":slot,"activeRevision":"","provider":"gemini",
                        "key":"synthetic-own-speech-fixture-"+slot,"consent":True,"version":personal_audio.VERSION})
                self.assertEqual(r.status_code,200,r.text)
                return r.json()["pending"]["revision"]
            def connect(slot,model,voice,revision):
                r=self.a.post("/api/provider/audio",json={"action":"connect","slot":slot,"activeRevision":"","revision":revision,
                    "model":model,"voice":voice,"consent":True,"version":personal_audio.VERSION})
                self.assertEqual(r.status_code,200,r.text)
                return r.json()["personalSpeech"][slot]["revision"]

            # STT: the actual separately authenticated connection is installed
            # after request admission but before durable charge / inference.
            stt=pending("stt","gemini-transcribe-1")
            entered=Event();release=Event();out=Queue();read=self.speech.read
            def blocked_read(*args):
                raw=read(*args);entered.set();self.assertTrue(release.wait(5));return raw
            with patch.object(self.speech,"read",side_effect=blocked_read):
                worker=Thread(target=lambda:out.put(self.a.post(ROUTE+"transcribe",headers=self.headers(),content=waveform())))
                worker.start()
                try:
                    self.assertTrue(entered.wait(5))
                    revision=connect("stt","gemini-transcribe-1","",stt)
                finally:release.set();worker.join(8)
                self.assertFalse(worker.is_alive());self.assertEqual(out.get_nowait().status_code,409)
            self.transport.stt.assert_not_called()
            with sqlite3.connect(self.accounts.db) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM oxygen_shared_voice_reservations_v1").fetchone()[0],0)
            self.assertEqual(self.a.post("/api/provider/audio",json={"action":"disconnect","slot":"stt","activeRevision":revision}).status_code,200)

            # TTS: an own key chosen during already dispatched transport must
            # suppress publication; the earlier reservation is not refunded.
            tts=pending("tts","gemini-3.8-flash-tts");entered=Event();release=Event();out=Queue()
            def blocked_tts(text,language,turn):
                entered.set();self.assertTrue(release.wait(5));return waveform()
            self.transport.tts.side_effect=blocked_tts
            worker=Thread(target=lambda:out.put(self.a.post(ROUTE+"tts",headers=self.headers(**{"Content-Type":"application/json"}),
                json={"text":"Previously approved spoken text","language":"en"})))
            worker.start()
            try:
                self.assertTrue(entered.wait(5))
                connect("tts","gemini-3.8-flash-tts","Charon",tts)
            finally:release.set();worker.join(8)
            self.assertFalse(worker.is_alive());r=out.get_nowait()
            self.assertEqual(r.status_code,409);self.assertNotEqual(r.content,waveform())
            self.transport.tts.assert_called_once()
            with sqlite3.connect(self.accounts.db) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM oxygen_shared_voice_reservations_v1").fetchone()[0],1)

    def test_silence_malformed_and_expired_session(self):
        self.prepare()
        silence=waveform()[:44]+bytes(32000)
        r=self.a.post(ROUTE+'transcribe',content=silence,headers=self.headers());self.assertEqual(r.status_code,200);self.assertEqual(r.json()['outcome'],'no-signal')
        for raw in (waveform(0),waveform()[:-1],waveform()[:44]+bytes(2),b'RIFF'+bytes(44)):
            self.assertEqual(self.a.post(ROUTE+'transcribe',content=raw,headers=self.headers()).status_code,400)
        self.transport.stt.assert_not_called()
        def expire(pcm,language,turn):
            with sqlite3.connect(self.accounts.db) as db:db.execute('UPDATE sessions SET expires=0')
            return 'private late result'
        self.transport.stt.side_effect=expire
        result=self.a.post(ROUTE+'transcribe',content=waveform(),headers=self.headers())
        self.assertEqual(result.status_code,409);self.assertNotIn('private late result',result.text)
        self.assertEqual(self.b.post(ROUTE+'transcribe',content=waveform(),headers=self.headers()).status_code,401)
        self.transport.stt.assert_called_once()
        self.assertNotIn(b'synthetic-fixture-key-only',self.accounts.db.read_bytes())
