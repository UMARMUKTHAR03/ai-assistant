"""Shared owner authorization: cached native validation is not a registry grant.

Local fixture accounts, local SQLite and mock provider responses only. No
credentials, live provider, actual device or production registry changes.
"""
import sqlite3
import time
import unittest
import uuid
from unittest.mock import patch

from tests import test_shared_free_text as text
from groq_adapter import MODEL
from tests import test_shared_free_speech as speech
from tests import test_shared_tod_call as tod
from tests import test_shared_free_image as image


def registry_row(accounts):
    with sqlite3.connect(accounts.db) as db:
        return db.execute("""SELECT v.digest,v.project,v.uid,v.issued,v.qr_until
            FROM oxygen_verified_workspace_session v JOIN sessions s ON s.digest=v.digest
            JOIN accounts a ON a.id=s.owner WHERE a.email='first@example.org'""").fetchone()


def remove_row(accounts):
    row=registry_row(accounts)
    with sqlite3.connect(accounts.db) as db:
        db.execute('DELETE FROM oxygen_verified_workspace_session WHERE digest=?',(row[0],))
    return row


def replace_row(accounts,row):
    with sqlite3.connect(accounts.db) as db:
        db.execute('INSERT OR REPLACE INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)',row)


class OwnerRegistryTests(unittest.TestCase):
    setUp=tod.TODCallTests.setUp
    client=tod.TODCallTests.client
    signup=tod.TODCallTests.signup
    setup_pilot=tod.TODCallTests.setup_pilot
    configure=tod.TODCallTests.configure
    prepare=tod.TODCallTests.prepare
    setup_call=tod.TODCallTests.setup_call
    start=tod.TODCallTests.start
    headers=tod.TODCallTests.headers
    payload=text.SharedFreeTests.payload

    def denied_routes(self):
        self.assertEqual(self.a.post(text.ROUTE,json=self.payload()).status_code,403)
        self.assertEqual(self.a.post(speech.ROUTE+'status').status_code,403)
        self.assertEqual(self.a.post(speech.ROUTE+'transcribe',content=speech.waveform(),
            headers=speech.SpeechHTTPTests.headers(self)).status_code,403)
        self.assertEqual(self.start()[1].status_code,403)

    def test_initial_missing_wrong_uid_project_and_issued_all_shared_routes(self):
        self.setup_call()
        with patch.object(self.api.state.provider,'complete') as model:
            original=remove_row(self.accounts)
            self.denied_routes()
            d,p,u,issued,qr=original
            for row in [(d,p,'other',issued,qr),(d,'wrong-project',u,issued,qr),
                        (d,p,u,int(time.time())+60,qr),(d,p,u,0,qr)]:
                replace_row(self.accounts,row)
                self.denied_routes()
            # Registry unavailability is not a grant, even for cached sign-ins.
            with sqlite3.connect(self.accounts.db) as db:
                db.execute('DROP TABLE oxygen_verified_workspace_session')
            self.denied_routes()
            model.assert_not_called()
            self.transport.stt.assert_not_called();self.transport.tts.assert_not_called()
        self.assertFalse(self.pilot.sessions)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_text_reservations_v1').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],0)

    def test_text_verified_row_removed_after_upstream_does_not_publish(self):
        self.setup_call()
        def late(*_):
            remove_row(self.accounts)
            return {'reply':'Late private fixture reply','model':MODEL}
        with patch.object(self.api.state.provider,'complete',side_effect=late) as model:
            r=self.a.post(text.ROUTE,json=self.payload())
            self.assertEqual(r.status_code,409,r.text)
            self.assertNotIn('Late private fixture reply',r.text)
            model.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_text_reservations_v1').fetchone()[0],1)

    def test_speech_verified_row_remap_suppresses_late_transcript(self):
        self.setup_call()
        def late(*_):
            row=registry_row(self.accounts)
            replace_row(self.accounts,(row[0],row[1],'other',row[3],row[4]))
            return 'Late private fixture transcript'
        self.transport.stt.side_effect=late
        r=self.a.post(speech.ROUTE+'transcribe',content=speech.waveform(),
            headers=speech.SpeechHTTPTests.headers(self))
        self.assertEqual(r.status_code,409,r.text)
        self.assertNotIn('Late private fixture transcript',r.text)
        self.transport.stt.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],1)

    def test_tod_verified_row_removed_after_stt_prevents_second_provider(self):
        self.setup_call();sid,r=self.start();self.assertEqual(r.status_code,200)
        def late(*_):
            remove_row(self.accounts)
            return 'Late private fixture speech'
        self.transport.stt.side_effect=late
        with patch.object(self.api.state.provider,'complete') as model:
            r=self.a.post(tod.ROUTE+'turn',content=speech.waveform(),headers=self.headers(sid))
            self.assertEqual(r.status_code,409,r.text)
            self.assertNotIn('Late private fixture speech',r.text)
            model.assert_not_called()
        self.assertFalse(self.pilot.sessions)
        self.transport.stt.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_voice_reservations_v1').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT count(*) FROM oxygen_shared_text_reservations_v1').fetchone()[0],0)

    def test_idle_auth_loss_clears_only_exact_owner_and_login(self):
        from backend.accounts import digest,workspace_context
        self.setup_call();sid,r=self.start();self.assertEqual(r.status_code,200)
        prior=next(iter(self.pilot.sessions.values()))
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'Short fixture reply','model':MODEL}) as model:
            self.assertEqual(self.a.post(tod.ROUTE+'turn',content=speech.waveform(),headers=self.headers(sid)).status_code,200)
            self.assertTrue(prior.context)
            # Different still-valid ordinary session for the *same* owner,
            # without an exact verified registry row, may not detach prior.
            second=self.client();token='v2.'+uuid.uuid4().hex+uuid.uuid4().hex
            with sqlite3.connect(self.accounts.db) as db:
                db.execute('INSERT INTO sessions VALUES(?,?,?)',(digest(token),prior.owner,int(time.time())+120))
            second.headers.update({'Origin':self.a.headers['Origin'],'Host':self.a.headers['Host'],
                'Cookie':'bot_session='+token,'X-Forwarded-Proto':'https','Sec-Fetch-Site':'same-origin',
                'X-Oxygen-Workspace-Context':workspace_context(token)})
            self.assertEqual(self.start(client=second)[1].status_code,403)
            self.assertIs(self.pilot.sessions.get(prior.owner),prior);self.assertTrue(prior.context)
            # Exact active login loses its verification while idle.
            remove_row(self.accounts)
            self.assertEqual(self.a.post(tod.ROUTE+'turn',content=speech.waveform(),headers=self.headers(sid)).status_code,403)
            self.assertFalse(prior.context);self.assertFalse(self.pilot.sessions)
            model.assert_called_once()
        self.transport.stt.assert_called_once()

    def test_idle_same_login_email_change_detaches_previous_context(self):
        self.setup_call();sid,r=self.start();self.assertEqual(r.status_code,200)
        prior=next(iter(self.pilot.sessions.values()))
        with patch.object(self.api.state.provider,'complete',return_value={'reply':'First fixture reply','model':MODEL}) as model:
            self.assertEqual(self.a.post(tod.ROUTE+'turn',content=speech.waveform(),headers=self.headers(sid)).status_code,200)
            self.assertTrue(prior.context)
            # Simulate a cached validator with an updated email that is also
            # in the existing exact owner allowlist. No permission is widened.
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("UPDATE accounts SET email='unused-fixture@example.org' WHERE email='other@example.org'")
                db.execute("UPDATE accounts SET email='other@example.org' WHERE id=?",(prior.owner,))
            self.assertEqual(self.a.post(tod.ROUTE+'turn',content=speech.waveform(),headers=self.headers(sid)).status_code,409)
            self.assertFalse(prior.context);self.assertFalse(self.pilot.sessions)
            model.assert_called_once()
        self.transport.stt.assert_called_once()

    def test_owner_text_rechecks_after_reservation_before_dispatch(self):
        self.setup_call()
        budget=self.server.shared_free_text.budget
        charge=budget.charge
        def after(*args,**kwargs):
            wait=charge(*args,**kwargs)
            remove_row(self.accounts)
            return wait
        with patch.object(budget,'charge',side_effect=after),patch.object(self.api.state.provider,'complete') as model:
            r=self.a.post(text.ROUTE,json=self.payload())
            self.assertEqual(r.status_code,409,r.text)
            model.assert_not_called()


class OwnerImageRegistryTests(unittest.TestCase):
    setUp=image.PilotTests.setUp
    client=image.PilotTests.client
    signup=image.PilotTests.signup
    setup_pilot=image.PilotTests.setup_pilot
    configure=image.PilotTests.configure
    install=image.PilotTests.install
    request=image.PilotTests.request

    def denied(self):
        self.assertEqual(self.a.post(image.ROUTE+'status').status_code,403)
        self.assertEqual(self.a.post(image.ROUTE+'generate',json=self.request()).status_code,403)

    def test_image_initial_missing_and_wrong_native_row_denied_guest_unchanged(self):
        self.configure(guest=True)
        with patch.object(self.pilot.transport,'generate',return_value=image.raster()) as model:
            original=remove_row(self.accounts)
            self.denied()
            d,p,u,issued,qr=original
            for row in [(d,p,'other',issued,qr),(d,'wrong-project',u,issued,qr),
                        (d,p,u,int(time.time())+60,qr)]:
                replace_row(self.accounts,row);self.denied()
            model.assert_not_called()
            # Legacy anonymous image route has its own guarded budget. No
            # authenticated capability is granted by the signed-in cookie.
            self.assertEqual(self.b.post('/v1/images',json={'prompt':'synthetic guest image'}).status_code,200)
            model.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute(f'SELECT COUNT(*),SUM(pending) FROM {image.TABLE}').fetchone(),(1,0))

    def test_image_verified_row_removed_after_provider_suppresses_raster(self):
        self.configure(guest=False)
        def late(*_):
            remove_row(self.accounts)
            return image.raster()
        with patch.object(self.pilot.transport,'generate',side_effect=late) as model:
            r=self.a.post(image.ROUTE+'generate',json=self.request())
            self.assertEqual(r.status_code,409,r.text)
            self.assertNotEqual(r.headers['Content-Type'],'image/png')
            model.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute(f'SELECT COUNT(*),SUM(pending) FROM {image.TABLE}').fetchone(),(1,0))

    def test_image_rechecks_after_durable_reservation_before_dispatch(self):
        self.configure(guest=False)
        reserve=self.pilot.budget.reserve
        def after(*args,**kwargs):
            ticket=reserve(*args,**kwargs)
            remove_row(self.accounts)
            return ticket
        with patch.object(self.pilot.budget,'reserve',side_effect=after),patch.object(self.pilot.transport,'generate') as model:
            r=self.a.post(image.ROUTE+'generate',json=self.request())
            self.assertEqual(r.status_code,409,r.text)
            model.assert_not_called()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute(f'SELECT COUNT(*),SUM(pending) FROM {image.TABLE}').fetchone(),(1,0))
