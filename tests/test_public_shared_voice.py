"""Actual synthetic public shared speech/call HTTP; no provider or device traffic."""
import sqlite3
import uuid
import unittest
from unittest.mock import patch,Mock
from tests import test_shared_free_speech as fixture
from backend.general_free_text import GeneralFreeText
from backend.shared_free_text import SharedFreeText
from backend.shared_free_speech import SharedFreeSpeech,SpeechFailure
from backend.shared_tod_call import SharedTODCall
from groq_adapter import MODEL

VOICE='/api/shared-free-voice/'
CALL='/api/shared-tod-call/'

class PublicSharedVoiceTests(unittest.TestCase):
    setUp=fixture.SpeechHTTPTests.setUp
    client=fixture.SpeechHTTPTests.client
    signup=fixture.SpeechHTTPTests.signup
    setup_pilot=fixture.SpeechHTTPTests.setup_pilot
    configure=fixture.SpeechHTTPTests.configure
    headers=fixture.SpeechHTTPTests.headers

    def setup_public(self):
        self.configure()
        self.env.update({
           'OXYGEN_SHARED_FREE_TEXT_TEST_EMAILS':'first@example.org',
           'OXYGEN_GENERAL_FREE_TEXT_PILOT':'1','OXYGEN_GENERAL_FREE_TEXT_ABUSE_REVIEWED':'1',
           'OXYGEN_HOSTED_SHARED_DEMO':'1','OXYGEN_HOSTED_SHARED_DEMO_REVIEWED':'1',
           'OXYGEN_PUBLIC_GROQ_DEMO_KEY_DEDICATED':'1','OXYGEN_SHARED_FREE_SPEECH_PILOT':'1',
           'OXYGEN_GROQ_SPEECH_LIMITS_REVIEWED':'1','OXYGEN_PUBLIC_GROQ_KEY':'synthetic-fixture-key-only',
           'OXYGEN_PUBLIC_GROQ_SPEECH_DEMO':'1','OXYGEN_PUBLIC_GROQ_SPEECH_DEMO_REVIEWED':'1',
           'OXYGEN_PUBLIC_GROQ_SPEECH_KEY_DEDICATED':'1','OXYGEN_SHARED_TOD_CALL_PILOT':'1',
           'OXYGEN_PUBLIC_GROQ_CALL_DEMO':'1','OXYGEN_PUBLIC_GROQ_CALL_DEMO_REVIEWED':'1'})
        self.text=self.server.shared_free_text=SharedFreeText.from_env(self.env,self.server.oxygen_unified,self.accounts)
        self.server.general_free_text=GeneralFreeText.from_env(self.env,self.server.oxygen_unified,self.text)
        self.api.state.mic=(9600,1920000,192000,Mock(side_effect=AssertionError('legacy upstream bypass')))
        self.speech=self.server.shared_free_speech=SharedFreeSpeech.from_env(self.env,self.server.oxygen_unified,self.accounts,self.text)
        self.transport=self.speech.transport=Mock(stt=Mock(return_value='Synthetic transcript'),tts=Mock(return_value=fixture.waveform()))
        self.call=self.server.shared_tod_call=SharedTODCall.from_env(self.env,self.speech)
        self.assertTrue(self.speech.public_demo_enabled and self.call.public_demo_enabled)

    def test_distinct_gates_and_no_owner_entitlement(self):
        self.setup_public()
        self.assertEqual(self.b.post('/api/shared-free-text/status').status_code,403)
        self.speech.public_demo_enabled=False
        self.assertEqual(self.b.post(VOICE+'status').status_code,403)
        self.assertEqual(self.b.post(CALL+'start',json={'session':uuid.uuid4().hex,'consent':True}).status_code,403)
        self.assertEqual(self.a.post(VOICE+'status').status_code,200)
        self.speech.public_demo_enabled=True;self.call.public_demo_enabled=False
        self.assertEqual(self.b.post(VOICE+'status').json()['scope'],'verified-demo')
        self.assertEqual(self.b.post(CALL+'start',json={'session':uuid.uuid4().hex,'consent':True}).status_code,403)
        snap=self.b.post('/api/demo/status').json()
        self.assertIn('stt',snap['features']);self.assertNotIn('call',snap['features']);self.assertNotIn('images',snap['features'])
        self.transport.stt.assert_not_called();self.transport.tts.assert_not_called()

    def test_mic_and_call_reserve_subset_and_revocation(self):
        self.setup_public()
        self.assertEqual(self.b.post(VOICE+'transcribe',content=fixture.waveform(),headers=self.headers(**{'X-Shared-Voice-Consent':'0'})).status_code,400)
        r=self.b.post(VOICE+'transcribe',content=fixture.waveform(),headers=self.headers())
        self.assertEqual(r.status_code,200,r.text)
        sid=uuid.uuid4().hex
        self.assertEqual(self.b.post(CALL+'start',json={'session':sid,'consent':True}).status_code,200)
        rid=uuid.uuid4().hex
        headers={'X-Shared-Call-Session':sid,'X-Shared-Call-Request':rid,'X-Speech-Language':'ta','Content-Type':'audio/wav'}
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Synthetic call reply','model':MODEL}) as model:
            r=self.b.post(CALL+'turn',content=fixture.waveform(),headers=headers)
            self.assertEqual(r.status_code,200,r.text);model.assert_called_once()
            self.assertEqual(self.a.post(CALL+'turn',content=fixture.waveform(),headers=headers).status_code,409)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_public_voice_demo_reservations_v1').fetchone()[0],2)
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_public_text_demo_reservations_v1').fetchone()[0],1)
            db.execute("DELETE FROM oxygen_verified_workspace_session WHERE uid='other'")
        self.assertEqual(self.b.post(VOICE+'status').status_code,403)
        self.assertEqual(self.b.post(CALL+'turn',content=fixture.waveform(),headers=headers).status_code,403)
        self.assertEqual(self.transport.stt.call_count,2)

    def test_explicit_call_groq_reply_voice_reserves_tts_once(self):
        self.setup_public()
        self.assertEqual(self.b.post(CALL+'start',json={'session':uuid.uuid4().hex,'consent':True,'replyVoice':'groq-en'}).status_code,403)
        self.env['OXYGEN_PUBLIC_GROQ_CALL_TTS_REVIEWED']='1'
        self.call=self.server.shared_tod_call=SharedTODCall.from_env(self.env,self.speech)
        self.assertTrue(self.b.post(VOICE+'status').json()['publicCallGroqTTS'])
        sid=uuid.uuid4().hex;rid=uuid.uuid4().hex
        self.assertEqual(self.b.post(CALL+'start',json={'session':sid,'consent':True,'replyVoice':'groq-en'}).json()['replyVoice'],'groq-en')
        headers={'X-Shared-Call-Session':sid,'X-Shared-Call-Request':rid,'X-Speech-Language':'en','Content-Type':'audio/wav'}
        self.assertEqual(self.b.post(CALL+'cloud-speech',headers=headers).status_code,409)
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Hello friend','model':MODEL}):
            r=self.b.post(CALL+'turn',content=fixture.waveform(),headers=headers)
            self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.b.post(CALL+'local-speech',headers=headers).status_code,403)
        self.transport.tts.assert_not_called()
        self.assertEqual(self.b.post(CALL+'cloud-speech',headers=headers).status_code,200)
        self.assertEqual(self.transport.tts.call_args.args[:2],('Hello friend','en'))
        self.assertEqual(self.b.post(CALL+'cloud-speech',headers=headers).status_code,409)
        self.transport.tts.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute("SELECT feature,count(*) FROM oxygen_public_voice_demo_reservations_v1 GROUP BY feature ORDER BY feature").fetchall(),[('stt',1),('tts',1)])
            self.assertEqual(db.execute("SELECT count(*) FROM oxygen_public_text_demo_reservations_v1").fetchone()[0],1)

    def test_public_voice_caps_keep_owner_reserve(self):
        self.setup_public();budget=self.speech.budget
        for i in range(6):
            budget.reserve('stt',30,owner=uuid.uuid4().hex,request=uuid.uuid4().hex,public_demo=True)
            with sqlite3.connect(self.accounts.db) as db:
                for table in ('oxygen_shared_voice_reservations_v1','oxygen_public_voice_demo_reservations_v1'):
                    db.execute(f"UPDATE {table} SET at=CAST(strftime('%s','now') AS INTEGER)-3601")
        with self.assertRaises(SpeechFailure) as denied:
            budget.reserve('stt',10,owner=uuid.uuid4().hex,request=uuid.uuid4().hex,public_demo=True)
        self.assertEqual(denied.exception.status,429)
        budget.reserve('stt',10,owner=uuid.uuid4().hex,request=uuid.uuid4().hex)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_public_voice_demo_reservations_v1').fetchone()[0],6)
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],7)
