"""Free-demo HTTP/NDJSON regressions with native fixture auth and synthetic upstreams."""
import json
import sqlite3
import unittest
from email.message import Message
from unittest.mock import Mock, patch
from tests import test_shared_main_chat as main
from backend.shared_demo_capabilities import split_request
from groq_adapter import MODEL, ProviderError, GroqAdapter
from server import Turn

MIXED = ("Explain solar energy in three bullet points, find one current reliable online source with its link, "
         "and generate a simple illustration of a solar panel if supported. Clearly identify any unavailable feature.")

class MixedDemo(unittest.TestCase):
    setUp=main.SharedMainChatTests.setUp
    client=main.SharedMainChatTests.client
    signup=main.SharedMainChatTests.signup
    setup_pilot=main.SharedMainChatTests.setup_pilot
    configure=main.SharedMainChatTests.configure
    setup_general=main.SharedMainChatTests.setup_general
    message=main.SharedMainChatTests.message

    def left(self):return self.b.get('/api/status').json()['sharedMain']['dailyRemaining']
    def events(self, msg):
        response=self.b.post('/api/chat',json=self.message(msg,stream=True))
        self.assertEqual(response.status_code,200,response.text)
        return [json.loads(line) for line in response.text.splitlines()]

    def test_only_unsupported_no_dispatch_or_reservation(self):
        self.setup_general()
        with patch.object(self.api.state.provider,'complete',side_effect=AssertionError('No text request')),patch('app.find_sources',side_effect=AssertionError('No general web')):
            response=self.events('Generate an image of a tree without text.')
            self.assertIn('no image was generated',response[-1]['messages'][-1]['content'])
            response=self.events('Generate an image of a bird.')
            self.assertIn('no image was generated',response[-1]['messages'][-1]['content'])
            self.assertEqual(response[-1]['messages'][-1].get('files',[]),[])
            self.assertEqual(self.left(),4)

    def test_courteous_and_format_only_no_dispatch_mixed_text_only(self):
        self.setup_general()
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Fixture text.','model':MODEL}) as upstream,patch('app.find_sources',side_effect=AssertionError('No lookup')):
            for prompt,kind in (('Can you generate an image of a tree?','image'),
                ('Could you please make a PDF of solar energy?','file'),
                ('Create a PNG of a mountain.','image'),
                ('Would you draw a poster without text?','image')):
                row=self.events(prompt)[-1]['messages'][-1]
                self.assertIn('no '+kind+' was generated',row['content'])
                self.assertFalse(row.get('files'))
                self.assertEqual(self.left(),4)
            upstream.assert_not_called()
            row=self.events('Explain solar energy and can you also make a poster?')[-1]['messages'][-1]
            self.assertIn('Fixture text.',row['content'])
            self.assertIn('no image was generated',row['content'])
            self.assertEqual(upstream.call_args.args[0][1:],[{'role':'user','content':'Explain solar energy'}])
            self.assertEqual((upstream.call_count,self.left()),(1,3))

    def test_full_length_artifact_only_never_reserves_and_mixed_forwards_only_text(self):
        self.setup_general()
        text='Explain solar panels'
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'A verified fixture.','model':MODEL}) as upstream,patch('app.find_sources',side_effect=AssertionError('No lookup for long original input')):
            for size,kind,start in ((301,'image','Generate an image of '),(500,'file','Create a PDF with ')):
                only=(start+'blue clear skies '*40)[:size-1]+'.'
                self.assertEqual(len(only),size)
                row=self.events(only)[-1]['messages'][-1]
                self.assertIn('no '+kind+' was generated',row['content'])
                self.assertFalse(row.get('files'))
                self.assertEqual(self.left(),4)
            upstream.assert_not_called()
            for index,size in enumerate((301,500),1):
                mixed=(text+', and draw an image of '+'bright colorful solar panels '*25)[:size-1]+'.'
                self.assertEqual(len(mixed),size)
                row=self.events(mixed)[-1]['messages'][-1]
                self.assertIn('A verified fixture.',row['content'])
                self.assertIn('no image was generated',row['content'])
                self.assertEqual(upstream.call_args.args[0][1:],[{'role':'user','content':text}])
                self.assertEqual((upstream.call_count,self.left()),(index,4-index))

    def test_local_splitting_never_enables_lookup_for_long_original(self):
        self.setup_general()
        from backend.research import automatic_source_allowed
        prompt=('Find current weather in Chennai, and draw an image of '+'blue skies '*35)[:300]+'.'
        self.assertEqual(len(prompt),301)
        self.assertFalse(automatic_source_allowed(prompt))
        self.assertTrue(automatic_source_allowed('Find current weather in Chennai'))
        with patch.object(self.api.state.provider,'complete',side_effect=AssertionError('No model call')),patch('app.find_sources',side_effect=AssertionError('No source lookup')):
            reply=self.events(prompt)[-1]['messages'][-1]['content']
            self.assertIn('no image was generated',reply)
            self.assertEqual(self.left(),4)

    def test_dispatched_failure_no_automatic_retry_no_refund_or_public_leak(self):
        self.setup_general()
        with patch.object(self.api.state.provider,'complete',side_effect=ProviderError(504,'SENSITIVE fixture')),patch('app.find_sources',side_effect=AssertionError('No general web')):
            events=self.events(MIXED)
            msg=events[-1]['error']
            for word in ('timed out','One attempt was reserved','no reply was saved','no image was generated'):
                self.assertIn(word,msg)
            self.assertNotIn('SENSITIVE',msg)
            self.assertNotIn('messages',events[-1])
            self.assertEqual(self.left(),3)
        with sqlite3.connect(self.accounts.db) as db:
            for table in ('oxygen_public_text_demo_reservations_v1','oxygen_shared_text_reservations_v1'):
                self.assertEqual(db.execute('SELECT COUNT(*) FROM '+table).fetchone()[0],1)

    def test_provider_throttle_and_protocol_are_not_confused(self):
        self.setup_general()
        for status,message in ((429,'provider reached its rate limit'),(502,'valid, complete reply')):
            with patch.object(self.api.state.provider,'complete',side_effect=ProviderError(status,'private fixture')) as upstream:
                self.assertIn(message,self.events('Explain rain')[-1]['error'])
                upstream.assert_called_once()
        with patch.object(self.api.state.provider,'complete',side_effect=AssertionError('Hard quota intact')):
            msg=self.events('Another question')[-1]['error']
            self.assertIn('limit reached',msg)
            self.assertNotIn('One attempt was reserved',msg)
            self.assertEqual(self.left(),2)

    def test_reservation_uncertainty_never_calls_upstream(self):
        self.setup_general()
        with patch.object(self.owner.budget,'charge',side_effect=ProviderError(503,'internal-detail')),patch.object(self.api.state.provider,'complete',side_effect=AssertionError('No upstream')):
            msg=self.events('Explain rain')[-1]['error']
            self.assertIn('No model request was sent',msg)
            self.assertNotIn('internal-detail', msg)

class TransportAndRouting(unittest.TestCase):
    def test_mixed_request_only_text_is_forwardable(self):
        self.assertEqual(split_request(MIXED),('Explain solar energy in three bullet points',('source','image')))
        for unchanged in ('Explain how to generate an image.', 'Do not search the web. Explain rain.', 'Translate "generate an image".',
                          'Can you explain how to create a PDF?', 'Could you write an explanation about PDF?',
                          'Quote the example "can you generate an image?"', 'Could you make an argument about PNG format?',
                          'Can you not create an image?', 'Suppose I ask you to generate a poster.'):
            self.assertEqual(split_request(unchanged),(unchanged,()))

    def test_socket_timeout_reports_deadline_not_generic_503(self):
        conn=Mock()
        conn.getresponse.side_effect=TimeoutError()
        adapter=GroqAdapter('fixture-key-test',conn_factory=lambda **kw:conn)
        with self.assertRaises(ProviderError) as exc:
            adapter.complete([{'role':'system','content':'System'},{'role':'user','content':'Hello'}],Turn(),lambda _:None)
        self.assertEqual(exc.exception.status,504)
        conn.request.assert_called_once();conn.close.assert_called_once()

    def test_deadline_during_blocking_read_reports_timeout_not_incomplete_stream(self):
        import groq_adapter
        deadlines=[];seconds_used=[]
        class Deadline:
            daemon=True
            def __init__(self,seconds,callback):deadlines.append(callback);seconds_used.append(seconds)
            def start(self):pass
            def cancel(self):pass
        conn=Mock();r=conn.getresponse.return_value
        r.status=200;r.headers=Message();r.headers['Content-Type']='text/event-stream'
        def eof(_):deadlines[0]();return b''
        r.readline.side_effect=eof
        turn=Turn();turn.provider_deadline=20
        with patch.object(groq_adapter.threading,'Timer',Deadline), self.assertRaises(ProviderError) as exc:
            GroqAdapter('fixture-only-key',conn_factory=lambda **kw:conn).complete(
                [{'role':'system','content':'System'},{'role':'user','content':'Hello'}],turn,lambda _:None)
        self.assertEqual(seconds_used,[20])
        self.assertEqual(exc.exception.status,504)
        conn.request.assert_called_once();conn.close.assert_called_once()
