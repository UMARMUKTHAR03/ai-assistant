"""Actual synthetic native-account HTTP, current-message shared main composer."""
import sqlite3
import unittest
import uuid
from unittest.mock import patch
from tests.test_general_free_text import GeneralTextTests
from backend.providers import HostedPersonalAPI
from groq_adapter import MODEL

class SharedMainChatTests(unittest.TestCase):
    setUp=GeneralTextTests.setUp
    client=GeneralTextTests.client
    signup=GeneralTextTests.signup
    setup_pilot=GeneralTextTests.setup_pilot
    configure=GeneralTextTests.configure
    setup_general=GeneralTextTests.setup_general

    def message(self,text='Known fixture',thread='__draft__',**extra):
        return {'message':text,'threadId':thread,'requestId':str(uuid.uuid4()),'generation':0,'sharedDemoCurrentTurn':True,**extra}

    def test_verified_main_current_only_and_foreign_thread(self):
        self.setup_general()
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Verified fixture reply','model':MODEL}) as upstream:
            status=self.b.get('/api/status').json()
            self.assertEqual(status['sharedMain']['model'],MODEL)
            self.assertEqual(status['provider'],'groq-shared')
            self.assertEqual(status['sharedMain']['dailyRemaining'],4)
            self.assertEqual(upstream.call_count,0)
            first=self.b.post('/api/chat',json=self.message('Private first message'))
            self.assertEqual(first.status_code,200,first.text)
            thread=first.json()['threadId'];self.assertNotEqual(thread,'__draft__')
            second=self.b.post('/api/chat',json=self.message('Second message',thread=thread))
            self.assertEqual(second.status_code,200,second.text)
            self.assertEqual(second.json()['threadId'],thread)
            self.assertEqual(upstream.call_args_list[-1].args[0][1:],[{'role':'user','content':'Second message'}])
            self.assertEqual(self.a.post('/api/chat',json=self.message(thread=thread)).status_code,409)
            self.assertEqual(self.b.post('/api/chat',json=self.message(thread=thread,attachments=[{'name':'secret'}])).status_code,400)
            self.assertEqual(self.b.post('/api/chat',json=self.message(thread=thread,temporaryContext=[{'role':'user','content':'secret'}])).status_code,400)
            self.assertEqual(self.b.post('/api/chat',json=self.message(thread=thread,sharedDemoCurrentTurn=False)).status_code,400)
            denied=self.b.post("/api/chat",json=self.message("Third attempt",thread=thread))
            self.assertEqual(denied.status_code,502,denied.text)
            self.assertIn("limit reached",denied.text.lower())
            self.assertEqual(upstream.call_count,2)
            self.assertEqual(self.b.get('/api/status').json()['sharedMain']['dailyRemaining'],2)
            with sqlite3.connect(self.accounts.db) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM oxygen_public_text_demo_reservations_v1').fetchone()[0],2)
        self.assertIn(self.client().post('/api/chat',json=self.message()).status_code,(401,403))

    def test_retained_key_explicit_revision_and_no_fallback(self):
        self.setup_general()
        self.server.hosted_personal_api=HostedPersonalAPI(self.owner.origin,'first@example.org')
        with patch('backend.providers.discover',return_value=('gpt-fixture',)):
            r=self.a.post('/api/provider',json={'action':'discover','provider':'openai','key':'synthetic-key-not-shared','activeRevision':'','consent':True});self.assertEqual(r.status_code,200,r.text)
            pending=r.json()['pending']
            r=self.a.post('/api/provider',json={'action':'connect','activeRevision':'','revision':pending['revision'],'model':'gpt-fixture','search':'off','speech':'','consent':True});self.assertEqual(r.status_code,200,r.text)
        revision=r.json()['personal']['revision']
        headers={'X-Oxygen-Provider':revision}
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Shared fixture','model':MODEL}) as upstream,patch('backend.providers.PersonalAdapter.reply',side_effect=AssertionError('Never personal for shared')):
            self.assertEqual(self.a.post('/api/chat',json=self.message()).status_code,409)
            for text in ('synthetic-key-not-shared','AIza1234567890abcdefghijklmn'):
                denied=self.a.post('/api/chat',json=self.message(text),headers=headers)
                self.assertEqual(denied.status_code,502,denied.text)
                self.assertNotIn(text,denied.text)
            self.assertEqual(upstream.call_count,0)
            good=self.a.post('/api/chat',json=self.message(),headers=headers);self.assertEqual(good.status_code,200,good.text)
            self.assertEqual(upstream.call_count,1)
            self.assertNotIn('synthetic-key-not-shared',str(upstream.call_args.args[0]))
            self.assertEqual(self.a.get('/api/status').json()['personal']['revision'],revision)
            self.assertEqual(self.a.post('/api/general-free-text/status',headers=headers).status_code,403)
            upstream.return_value={'reply':'bad','model':'wrong-model'}
            failure=self.a.post('/api/chat',json=self.message(thread=good.json()['threadId']),headers=headers)
            self.assertEqual(failure.status_code,502,failure.text)
            self.assertEqual(self.a.get('/api/status').json()['personal']['revision'],revision)

    def test_revoked_native_session_cannot_publish_after_reservation(self):
        self.setup_general()
        def revoked(prompt,turn,progress):
            from backend.accounts import digest
            token=self.b.headers['Cookie'].split('=',1)[1]
            with sqlite3.connect(self.accounts.db) as db:
                db.execute('DELETE FROM oxygen_verified_workspace_session WHERE digest=?',(digest(token),))
            return {'reply':'Never publish revoked reply','model':MODEL}
        with patch.object(self.api.state.provider,'complete',side_effect=revoked) as upstream:
            r=self.b.post('/api/chat',json=self.message('Revoked attempt'))
            self.assertEqual(r.status_code,409,r.text)
            self.assertNotIn('Never publish revoked reply',r.text)
            self.assertEqual(upstream.call_count,1)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM oxygen_public_text_demo_reservations_v1').fetchone()[0],1)

    def test_missing_intent_and_disabled_gate_never_fall_back(self):
        self.setup_general()
        import os
        with patch.object(self.api.state.provider,'complete') as upstream,patch('backend.model.MockAdapter.reply',side_effect=AssertionError('No CPU fallback')):
            payload=self.message();payload.pop('sharedDemoCurrentTurn')
            self.assertEqual(self.b.post('/api/chat',json=payload).status_code,400)
            self.assertEqual(self.b.post('/api/chat',json={**payload,'voice':{'session':str(uuid.uuid4()),'turn':str(uuid.uuid4())}}).status_code,400)
            with patch('backend.storage.production_ready',return_value=False):
                self.assertGreaterEqual(self.b.post('/api/chat',json=self.message()).status_code,400)
            self.server.general_free_text=None
            with patch.dict(os.environ,self.env):
                status=self.b.get('/api/status').json()
                self.assertTrue(status['sharedMainConfigured'])
                self.assertFalse(status['ready'])
                self.assertEqual(self.b.post('/api/chat',json=payload).status_code,400)
                self.assertEqual(self.b.post('/api/chat',json=self.message()).status_code,403)
            self.assertEqual(upstream.call_count,0)
