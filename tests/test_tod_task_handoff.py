"""Server-derived future private TOD handoff, not voice or task authority."""
import json
import sqlite3
from contextlib import closing
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import httpx
from app import Chat, ThreadingHTTPServer
from backend import storage
from backend.accounts import Accounts
from backend.model import MockAdapter
from backend.transcribe import TestTranscriptionAdapter, TranscriptionJobs
from tests.browser_workspace_entry import Quiet

VOICE='Solve 2x+5=13'


def uid():
    return str(uuid4())


def end(sid, hints=None, *, voice=1, **kw):
    return dict(session=sid,generation=0,duration=8,voice=voice,typed=0,threadId='dot',
                **({} if hints is None else {'handoffVoiceTurns':hints}),**kw)


def selected(state,sid,allowed=True):
    data=state.call_transcript(sid,allow_task_handoff=allowed)
    return [m for m in data['messages'] if m.get('taskHandoff') is True]


def voice_pair(chat,sid,turn,text=VOICE):
    chat.turn(text,voice=(sid,turn),thread_id='dot')


def marker(chat,sid):
    with closing(storage.connect(chat.database)) as db:
        return db.execute('SELECT task_handoff_turns FROM call_ends WHERE session=?',(sid,)).fetchone()[0]


class TODHandoffTests(TestCase):
    def setUp(self):
        folder=self.enterContext(TemporaryDirectory())
        self.chat=Chat(Path(folder)/'workspace.sqlite3',MockAdapter())

    def test_exact_saved_selected_user_only_interrupted_and_duplicate_end(self):
        c=self.chat;s=uid();valid,omitted,interrupted,ghost=[uid() for _ in range(4)]
        voice_pair(c,s,valid);voice_pair(c,s,omitted,'Solve 3x=12');voice_pair(c,s,interrupted,'Solve 4x=20')
        live=c.state.call_transcript(s,allow_task_handoff=True)
        self.assertFalse(live['ended']);self.assertIsNone(live['threadId']);self.assertFalse(selected(c.state,s))
        # This is the private own-voice save shape: recap deliberately empty.
        c.state.record_call_end(end(s,[valid,interrupted,ghost],voice=3,completedVoiceTurns=[],
                                    interrupted={'turn':interrupted,'user':'Interrupted final receipt','assistant':'Partial output'}))
        saved=c.state.call_transcript(s,allow_task_handoff=True)
        self.assertTrue(saved['ended']);self.assertEqual(saved['threadId'],'dot')
        self.assertEqual(saved['generation'],c.state.generation)
        self.assertEqual([m['content'] for m in selected(c.state,s)],[VOICE])
        self.assertNotIn('task_handoff_turns',json.dumps(saved));self.assertNotIn(valid,json.dumps(saved))
        self.assertTrue(all(m['role']=='user' for m in selected(c.state,s)))
        self.assertEqual(json.loads(marker(c,s)),[valid]);self.assertFalse(selected(c.state,s,False))
        self.assertFalse(any(m.get('taskHandoff') for m in saved['messages'] if m['role']=='assistant'))
        self.assertIsNone(c.state.next_call_recap()) # no own-key recap side effect
        c.state.record_call_end(end(s,[omitted,interrupted],voice=3))
        self.assertEqual(json.loads(marker(c,s)),[valid]);self.assertEqual([m['content'] for m in selected(c.state,s)],[VOICE])
        with closing(storage.connect(c.database)) as db,db:
            db.execute("UPDATE conversations SET locked=1 WHERE id='dot'")
        self.assertFalse(selected(c.state,s))
        with closing(storage.connect(c.database)) as db,db:
            db.execute("UPDATE conversations SET locked=0 WHERE id='dot'")
            db.execute("DELETE FROM messages WHERE voice_session=? AND voice_turn=? AND role='assistant'",(s,valid))
        self.assertFalse(selected(c.state,s)) # persisted pair rechecked

    def test_shared_legacy_and_invalid_hint_never_promoted(self):
        c=self.chat
        s,t=uid(),uid()
        c.state.record_call_end(end(s,[t]),verified_shared_turns=[(t,VOICE,'Shared reply')])
        self.assertEqual(len(c.state.call_transcript(s)['messages']),2)
        self.assertIsNone(marker(c,s));self.assertFalse(selected(c.state,s))
        c.state.record_call_end(end(s,[t]))
        self.assertIsNone(marker(c,s));self.assertFalse(selected(c.state,s))
        s,t=uid(),uid();voice_pair(c,s,t);c.state.record_call_end(end(s,completedVoiceTurns=[t]))
        self.assertIsNone(marker(c,s));c.state.record_call_end(end(s,[t]));self.assertFalse(selected(c.state,s))
        for invalid in ("bad",[uid(),uid()],['not-a-uuid'],[False],[]):
            with self.subTest(invalid=invalid):
                s,t=uid(),uid();voice_pair(c,s,t)
                c.state.record_call_end(end(s,invalid));self.assertIsNone(marker(c,s));self.assertFalse(selected(c.state,s))
        for invalid in ('duplicate','uppercase','over-cap'):
            s,t=uid(),uid();voice_pair(c,s,t)
            hints=[t,t] if invalid=='duplicate' else [t.upper()] if invalid=='uppercase' else [t]*1001
            c.state.record_call_end(end(s,hints,voice=1001))
            self.assertIsNone(marker(c,s));self.assertFalse(selected(c.state,s))

    def test_unpaired_duplicate_blank_control_and_ordinary_source_refused(self):
        c=self.chat;s=uid()
        one,duplicate,long,control,blank,attached,reverse=[uid() for _ in range(7)]
        with closing(storage.connect(c.database)) as db,db:
            def put(turn,role,text,attachments='[]',files='[]'):
                db.execute("""INSERT INTO messages(role,content,voice_session,voice_turn,thread_id,
                   created_at,attachments,files) VALUES(?,?,?,?, 'dot','2027-01-02T00:00:00Z',?,?)""",
                   (role,text,s,turn,attachments,files))
            put(one,'user',VOICE)
            put(duplicate,'user',VOICE);put(duplicate,'user','Other');put(duplicate,'assistant','Reply')
            put(long,'user','x'*181);put(long,'assistant','Reply')
            put(control,'user','Solve x\n=2');put(control,'assistant','Reply')
            put(blank,'user',VOICE);put(blank,'assistant',' \n\t ')
            put(attached,'user',VOICE,'[{"name":"other"}]');put(attached,'assistant','Reply')
            put(reverse,'assistant','Reply');put(reverse,'user',VOICE)
        hints=[one,duplicate,long,control,blank,attached,reverse]
        c.state.record_call_end(end(s,hints,voice=len(hints)))
        self.assertIsNone(marker(c,s));self.assertFalse(selected(c.state,s))
        # Existing private ordinary calls remain transcript-only.
        tid=uid();s,t=uid(),uid()
        with closing(storage.connect(c.database)) as db,db:
            db.execute("""INSERT INTO conversations(id,title,mode,created_at,updated_at) VALUES(?,?,'chat','x','x')""",(tid,'Other'))
            for role,text in [('user',VOICE),('assistant','Reply')]:
                db.execute("INSERT INTO messages(role,content,voice_session,voice_turn,thread_id) VALUES(?,?,?,?,?)",(role,text,s,t,tid))
        c.state.record_call_end(dict(end(s,[t]),threadId=tid))
        self.assertEqual(c.state.call_transcript(s)['threadId'],tid);self.assertFalse(selected(c.state,s))

    def test_existing_schema_migration_idempotent_sqlite_and_staged_local_libsql(self):
        import libsql
        for name,connector in [('sqlite',lambda path:sqlite3.connect(path)),('libsql',lambda path:storage.Connection(libsql.connect(database=str(path))))]:
            with self.subTest(dialect=name),TemporaryDirectory() as tmp:
                path=Path(tmp)/'legacy.sqlite3';legacy=uid();oldturn=uid()
                with closing(connector(path)) as db,db:
                    db.execute("""CREATE TABLE call_ends(id INTEGER PRIMARY KEY,session TEXT NOT NULL UNIQUE,
                      after_messages INTEGER NOT NULL,duration INTEGER NOT NULL,voice_turns INTEGER NOT NULL,
                      typed_turns INTEGER NOT NULL,recap TEXT,recap_turns TEXT,thread_id TEXT NOT NULL DEFAULT 'dot',
                      interrupted TEXT)""")
                    db.execute("INSERT INTO call_ends(session,after_messages,duration,voice_turns,typed_turns,recap) VALUES(?,0,4,1,0,'old recap')",(legacy,))
                # Same existing SQLite-compatible SQL runs through the staged
                # local libSQL Connection adapter. Never attach actual remote storage.
                with patch('backend.storage.connect',side_effect=connector):
                    c=Chat(path,MockAdapter())
                    with closing(connector(path)) as db,db:
                        for role,text in [('user',VOICE),('assistant','Reply')]:
                            db.execute("INSERT INTO messages(role,content,voice_session,voice_turn,thread_id) VALUES(?,?,?,?,'dot')",(role,text,legacy,oldturn))
                    self.assertIsNone(marker(c,legacy));self.assertFalse(selected(c.state,legacy))
                    self.assertEqual(c.state.call_transcript(legacy)['recap'],'old recap')
                    sid,t=uid(),uid();voice_pair(c,sid,t);c.state.record_call_end(end(sid,[t]))
                    self.assertEqual(json.loads(marker(c,sid)),[t])
                    restored=Chat(path,MockAdapter());self.assertEqual([v['content'] for v in selected(restored.state,sid)],[VOICE])
                    self.assertIsNone(marker(restored,legacy));self.assertFalse(selected(restored.state,legacy))
                    with closing(connector(path)) as db:
                        self.assertEqual(len([r for r in db.execute('PRAGMA table_info(call_ends)').fetchall() if r[1]=='task_handoff_turns']),1)
        self.assertFalse(storage.production_ready())

    def test_real_http_signed_in_context_cross_owner_and_uncredentialed(self):
        with TemporaryDirectory() as folder:
            server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,chat=None,transcriber=TranscriptionJobs(TestTranscriptionAdapter())))
            server.accounts=Accounts(Path(folder),lambda p:Chat(p,MockAdapter()));server.local_personal_keys=False
            origin=f'http://127.0.0.1:{server.server_port}';Thread(target=server.serve_forever,daemon=True).start()
            try:
                with httpx.Client(base_url=origin,headers={'Origin':origin},trust_env=False) as a,httpx.Client(base_url=origin,headers={'Origin':origin},trust_env=False) as b:
                    sid,t=uid(),uid();path='/api/calls/'+sid
                    self.assertNotEqual(a.get(path).status_code,200)
                    def login(client,name):
                        r=client.post('/auth/register',json={'name':name,'email':name+'@example.test','password':'Synthetic-password-123456'})
                        self.assertEqual(r.status_code,200,r.text)
                        account=json.loads(client.get('/account.js').text.removeprefix('window.account=').removesuffix(';'))
                        client.headers['X-Oxygen-Workspace-Context']=account['sessionContext']
                        client.get('/api/status')
                    login(a,'handoff-first')
                    _,workspace=server.accounts.workspaces_snapshot()[0]
                    voice_pair(workspace,sid,t)
                    self.assertFalse(a.get(path).json()['ended'])
                    r=a.post('/api/call-end',json=end(sid,[t]))
                    self.assertEqual(r.status_code,200,r.text)
                    saved=a.get(path).json();self.assertTrue(saved['ended'])
                    self.assertEqual([m['content'] for m in saved['messages'] if m.get('taskHandoff')],[VOICE])
                    login(b,'handoff-second')
                    hidden=b.get(path).json();self.assertFalse(hidden['ended']);self.assertEqual(hidden['messages'],[])
                    self.assertNotEqual(b.get(path,headers={'X-Oxygen-Workspace-Context':a.headers['X-Oxygen-Workspace-Context']}).status_code,200)
                    self.assertEqual(a.get('/api/calls/not-a-uuid').status_code,400)
                    self.assertFalse(workspace.delegated_tasks.status('dot'))
            finally:
                server.shutdown();server.server_close()
