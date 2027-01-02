"""Synthetic local HTTP shared TOD call; no keys, devices, or provider network."""
import sqlite3
import uuid
from queue import Queue
from threading import Event,Thread
from time import monotonic
import unittest
from unittest.mock import patch
from tests import test_shared_free_speech as fixture
from groq_adapter import MODEL
from backend.shared_tod_call import SharedTODCall

ROUTE='/api/shared-tod-call/'

class TODCallTests(unittest.TestCase):
    setUp=fixture.SpeechHTTPTests.setUp
    client=fixture.SpeechHTTPTests.client
    signup=fixture.SpeechHTTPTests.signup
    setup_pilot=fixture.SpeechHTTPTests.setup_pilot
    configure=fixture.SpeechHTTPTests.configure
    prepare=fixture.SpeechHTTPTests.prepare
    def setup_call(self):
        self.prepare()
        self.pilot=self.server.shared_tod_call=SharedTODCall.from_env({'OXYGEN_SHARED_TOD_CALL_PILOT':'1'},self.speech)
        self.assertIsNotNone(self.pilot)
    def start(self,client=None,session=None,consent=True):
        client=client or self.a;session=session or uuid.uuid4().hex
        return session,client.post(ROUTE+'start',json={'session':session,'consent':consent})
    def headers(self,session,rid=None):
        return {'X-Shared-Call-Session':session,'X-Shared-Call-Request':rid or uuid.uuid4().hex,'X-Speech-Language':'ta','Content-Type':'audio/wav'}
    def test_default_off_and_explicit_consent(self):
        self.setup_call();self.assertIsNone(SharedTODCall.from_env({},self.speech))
        self.server.shared_tod_call=None;self.assertEqual(self.start()[1].status_code,404)
        self.server.shared_tod_call=self.pilot;self.assertEqual(self.start(consent=False)[1].status_code,400)
        self.assertFalse(self.pilot.sessions);self.transport.stt.assert_not_called()
    def test_short_session_context_and_forced_local_readout(self):
        self.setup_call();sid,response=self.start();self.assertEqual(response.status_code,200,response.text)
        rid=uuid.uuid4().hex
        first='Privileged fixture spoken text';second='What did I just ask?'
        self.transport.stt.side_effect=[first,second]
        with patch.object(self.api.state.provider,'complete',side_effect=[{'reply':'First short reply','model':MODEL},{'reply':'Second short reply','model':MODEL}]) as model:
            a=self.a.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid,rid));self.assertEqual(a.status_code,200,a.text)
            self.assertEqual(a.json()['remaining'],2)
            with patch('backend.shared_tod_call.synthesize_speech',return_value=('audio/wav',fixture.waveform(),'local:fixture')) as local:
                b=self.a.post(ROUTE+'local-speech',headers=self.headers(sid,rid));self.assertEqual(b.status_code,200,b.text if b.status_code!=200 else '')
                local.assert_called_once_with('First short reply',config={'tts_mode':'local'})
                self.assertEqual(self.a.post(ROUTE+'local-speech',headers=self.headers(sid,rid)).status_code,409)
            b=self.a.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid));self.assertEqual(b.status_code,200,b.text)
            self.assertEqual(model.call_count,2)
            self.assertEqual([c.args[1] for c in self.transport.stt.call_args_list],['ta','ta'])
            self.assertEqual(model.call_args_list[0].args[0][1:],[{'role':'user','content':first}])
            self.assertEqual(model.call_args_list[1].args[0][1:],[{'role':'user','content':first},{'role':'assistant','content':'First short reply'},{'role':'user','content':second}])
            # Existing shared speech/text owner hourly hard caps end a call
            # before the nominal third turn may be reached.
            self.assertEqual(self.a.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid)).status_code,429)
            self.assertEqual(model.call_count,2)
        self.assertFalse(self.pilot.sessions);self.transport.tts.assert_not_called()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],2)
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_text_reservations_v1').fetchone()[0],2)
        self.assertNotIn(first.encode(),self.accounts.db.read_bytes())
    def test_authenticated_completed_text_history_is_bounded_idempotent_and_no_recap(self):
        self.setup_call();sid,response=self.start()
        self.assertEqual(response.status_code,200,response.text)
        rid=uuid.uuid4().hex
        self.transport.stt.return_value='Fixture private transcript'
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Fixture private reply','model':MODEL}):
            response=self.a.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid,rid))
            self.assertEqual(response.status_code,200,response.text)
        body=response.json()
        self.assertEqual(self.a.post(ROUTE+'end',headers=self.headers(sid)).status_code,200)
        record={'session':str(uuid.UUID(hex=sid)),'generation':0,'duration':17,'voice':1,'typed':0,
                'threadId':'dot','completedVoiceTurns':[],
                'handoffVoiceTurns':[str(uuid.UUID(hex=rid))], # malicious shared completion hint is not authority
                'sharedTurns':[{'turn':rid,'transcript':body['transcript'],'reply':body['reply'],'receipt':body['receipt']}]}
        bogus={**record,'sharedTurns':[{**record['sharedTurns'][0],'reply':'Forged'}]}
        self.assertEqual(self.a.post('/api/call-end',json=bogus).status_code,400)
        self.assertEqual(self.b.post('/api/call-end',json=record).status_code,400)
        accepted=self.a.post('/api/call-end',json=record)
        self.assertEqual(accepted.status_code,200,accepted.text)
        card=next(c for c in accepted.json()['calls'] if c['session']==record['session'])
        self.assertEqual(card['voice'],1);self.assertFalse(card['recapPending'])
        self.assertEqual(self.a.post('/api/call-end',json=record).status_code,200)
        result=self.a.get('/api/calls/'+record['session']).json()['messages']
        self.assertEqual([(m['role'],m['content']) for m in result],[('user','Fixture private transcript'),('assistant','Fixture private reply')])
        self.assertFalse(any(m.get('taskHandoff') for m in result))
        self.assertEqual(self.b.get('/api/calls/'+record['session']).json()['messages'],[])
        self.assertFalse(self.pilot.sessions)
        self.transport.tts.assert_not_called()

    def test_normal_chat_thread_bound_groq_audio_and_history(self):
        self.setup_call()
        self.pilot.owner_groq_tts_enabled=True
        def create(client):
            response=client.post('/api/conversations',json={'action':'create','title':'Voice chat','space':'General'})
            self.assertEqual(response.status_code,200,response.text)
            return response.json()['created']['id']
        thread=create(self.a);other=create(self.a);foreign=create(self.b)
        sid=uuid.uuid4().hex;body={'session':sid,'threadId':thread,'consent':True,'replyVoice':'groq-en'}
        self.assertEqual(self.a.post(ROUTE+'start',json={**body,'threadId':foreign}).status_code,403)
        started=self.a.post(ROUTE+'start',json=body)
        self.assertEqual(started.status_code,200,started.text);self.assertEqual(started.json()['threadId'],thread)
        rid=uuid.uuid4().hex
        self.transport.stt.return_value='Recognized speech'
        self.transport.tts.return_value=fixture.waveform()
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Hello from the shared call','model':MODEL}) as model:
            response=self.a.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid,rid))
            self.assertEqual(response.status_code,200,response.text)
            data=response.json()
            spoken=self.a.post(ROUTE+'cloud-speech',headers=self.headers(sid,rid))
            self.assertEqual(spoken.status_code,200,spoken.text if spoken.status_code!=200 else '')
            self.transport.stt.assert_called_once();self.assertEqual(self.transport.stt.call_args.args[1],'en');model.assert_called_once();self.transport.tts.assert_called_once()
        self.assertEqual(self.a.post(ROUTE+'end',headers=self.headers(sid)).status_code,200)
        record={'session':str(uuid.UUID(hex=sid)),'generation':0,'duration':12,'voice':1,'typed':0,
                'threadId':thread,'completedVoiceTurns':[],'sharedTurns':[{'turn':rid,'transcript':data['transcript'],'reply':data['reply'],'receipt':data['receipt']}]}
        for wrong in (other,'dot',foreign):
            self.assertEqual(self.a.post('/api/call-end',json={**record,'threadId':wrong}).status_code,400)
        saved=self.a.post('/api/call-end',json=record);self.assertEqual(saved.status_code,200,saved.text)
        self.assertEqual(self.a.post('/api/call-end',json=record).status_code,200)
        self.assertEqual(self.a.post('/api/call-end',json={**record,'threadId':other}).status_code,400)
        self.assertEqual(self.b.get('/api/calls/'+record['session']).json()['messages'],[])
        result=self.a.get('/api/calls/'+record['session']).json()['messages']
        self.assertEqual([m['content'] for m in result],['Recognized speech','Hello from the shared call'])
        self.assertFalse(any(m.get('taskHandoff') for m in result))

    def test_arabic_voice_server_binds_asr_not_mismatched_supported_hint(self):
        self.setup_call();self.pilot.owner_groq_tts_enabled=True
        sid=uuid.uuid4().hex
        self.assertEqual(self.a.post(ROUTE+'start',json={'session':sid,'consent':True,'replyVoice':'groq-ar'}).status_code,200)
        rid=uuid.uuid4().hex;self.transport.stt.return_value='مرحبا'
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'مرحبا','model':MODEL}):
            response=self.a.post(ROUTE+'turn',content=fixture.waveform(),headers={**self.headers(sid,rid),'X-Speech-Language':'en'})
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(self.transport.stt.call_args.args[1],'ar')
        self.assertEqual(self.a.post(ROUTE+'end',headers=self.headers(sid)).status_code,200)

    def test_reflected_text_key_fails_closed_before_context_output_or_readout(self):
        self.setup_call();sid,response=self.start();self.assertEqual(response.status_code,200)
        session=next(iter(self.pilot.sessions.values()))
        key=self.api.state.provider._credential
        rid=uuid.uuid4().hex
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Synthetic '+key,'model':MODEL}) as model:
            r=self.a.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid,rid))
            self.assertEqual(r.status_code,503);self.assertNotIn(key,r.text)
            self.assertNotIn('reply',r.json());model.assert_called_once()
        self.assertFalse(session.context);self.assertFalse(self.pilot.sessions)
        with patch('backend.shared_tod_call.synthesize_speech') as local:
            self.assertEqual(self.a.post(ROUTE+'local-speech',headers=self.headers(sid,rid)).status_code,409)
            local.assert_not_called()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_text_reservations_v1').fetchone()[0],1)

    def test_reflected_speech_or_text_key_cannot_enter_text_provider_prompt(self):
        self.setup_call()
        speech_key='synthetic-fixture-speech-key-only'
        self.transport._key=speech_key
        for key,client in ((speech_key,self.a),(self.api.state.provider._credential,self.b)):
            sid,response=self.start(client=client);self.assertEqual(response.status_code,200)
            session=next(iter(self.pilot.sessions.values()))
            self.transport.stt.return_value='Synthetic '+key
            with patch.object(self.api.state.provider,'complete') as model:
                result=client.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid))
                self.assertEqual(result.status_code,503);self.assertNotIn(key,result.text);model.assert_not_called()
            self.assertFalse(session.context);self.assertFalse(self.pilot.sessions)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],2)
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_text_reservations_v1').fetchone()[0],0)

    def test_cancel_owner_scope_and_logout(self):
        self.setup_call();sid,response=self.start();self.assertEqual(response.status_code,200)
        rid=uuid.uuid4().hex;entered=Event();results=Queue()
        def blocking(pcm,language,turn):
            entered.set();self.assertTrue(turn.stopped.wait(4));turn.check()
        self.transport.stt.side_effect=blocking
        with patch.object(self.api.state.provider,'complete') as model:
            worker=Thread(target=lambda:results.put(self.a.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid,rid))))
            worker.start()
            try:
                self.assertTrue(entered.wait(4))
                self.assertEqual(self.b.post(ROUTE+'cancel',headers=self.headers(sid,rid)).status_code,409)
                self.assertTrue(self.a.post(ROUTE+'cancel',headers=self.headers(sid,rid)).json()['stopped'])
                worker.join(5);self.assertFalse(worker.is_alive());self.assertEqual(results.get_nowait().status_code,409)
            finally:worker.join(5)
            model.assert_not_called()
        self.assertEqual(len(self.pilot.sessions),1)
        self.assertEqual(self.a.post('/auth/logout').status_code,200)
        self.assertFalse(self.pilot.sessions)
    def test_expiry_malformed_and_no_context_after_end(self):
        self.setup_call();sid,response=self.start();self.assertEqual(response.status_code,200)
        session=next(iter(self.pilot.sessions.values()));session.deadline=monotonic()-1
        self.assertEqual(self.a.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid)).status_code,409)
        self.assertFalse(self.pilot.sessions);self.transport.stt.assert_not_called()
        sid,response=self.start();self.assertEqual(response.status_code,200)
        self.assertEqual(self.a.post(ROUTE+'turn',content=fixture.waveform()[:-1],headers=self.headers(sid)).status_code,400)
        self.assertFalse(self.pilot.sessions);self.transport.stt.assert_not_called()
        sid,response=self.start();self.assertEqual(response.status_code,200)
        self.assertEqual(self.a.post(ROUTE+'end',headers=self.headers(sid)).status_code,200)
        self.assertFalse(self.pilot.sessions)

    def test_logout_cancels_inflight_text_and_clears_memory(self):
        self.setup_call();sid,response=self.start();self.assertEqual(response.status_code,200)
        entered=Event();results=Queue()
        def blocking(prompt,turn,emit):
            entered.set();self.assertTrue(turn.stopped.wait(4));turn.check()
        with patch.object(self.api.state.provider,'complete',side_effect=blocking):
            worker=Thread(target=lambda:results.put(self.a.post(ROUTE+'turn',content=fixture.waveform(),headers=self.headers(sid))))
            worker.start()
            try:
                self.assertTrue(entered.wait(4));session=next(iter(self.pilot.sessions.values()))
                self.assertEqual(self.a.post('/auth/logout').status_code,200)
                worker.join(5);self.assertFalse(worker.is_alive());self.assertEqual(results.get_nowait().status_code,409)
                self.assertFalse(session.context);self.assertFalse(self.pilot.sessions)
            finally:worker.join(5)
