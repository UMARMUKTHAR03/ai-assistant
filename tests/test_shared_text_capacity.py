"""Exact synthetic authenticated app quota snapshots; no upstream calls."""
import sqlite3,time,uuid,unittest
from unittest.mock import patch
from tests import test_general_free_text as prior
from backend.accounts import digest
from backend.providers import HostedPersonalAPI
from backend.shared_text_capacity import ledger_projection, status_label, VERSION, HEADER
from groq_adapter import MODEL

TABLES=('oxygen_shared_text_reservations_v1','oxygen_public_text_demo_reservations_v1')

def seed_rows(accounts, owner, ages, *, public=True):
    """Real fixture ledger rows, deliberately no model request or charge."""
    from backend.shared_free_budget import _id
    from server import bucket
    now=int(time.time())
    peer=_id('peer',bucket('127.0.0.1')); who=_id('owner',owner)
    with sqlite3.connect(accounts.db) as db:
        for table in TABLES:
            if table==TABLES[1] and not public:continue
            for age in ages:
                db.execute(f'INSERT INTO {table}(at,peer,owner,request) VALUES(?,?,?,?)',
                           (now-age,peer,who,_id('request',owner+':'+uuid.uuid4().hex)))

class SharedTextCapacityTests(unittest.TestCase):
    setUp=prior.GeneralTextTests.setUp
    client=prior.GeneralTextTests.client
    signup=prior.GeneralTextTests.signup
    setup_pilot=prior.GeneralTextTests.setup_pilot
    configure=prior.GeneralTextTests.configure
    setup_general=prior.GeneralTextTests.setup_general
    def manual(self,mode='recheck-v1',client=None,revision='',**options):
        return (client or self.b).get('/api/status',headers={HEADER:mode,'X-Oxygen-Provider':revision,**options})
    def owner_id(self,email):
        with sqlite3.connect(self.accounts.db) as db:return db.execute('SELECT id FROM accounts WHERE email=?',(email,)).fetchone()[0]
    def projection(self,state,remaining):
        with patch.object(self.api.state.provider,'complete',side_effect=AssertionError('no upstream')) as upstream,patch('backend.model.MockAdapter.status',side_effect=AssertionError('no adapter status')) as adapter,patch.object(self.general.budget,'charge',side_effect=AssertionError('no reservation')) as charge:
            response=self.manual();self.assertEqual(response.status_code,200,response.text)
            data=response.json();self.assertEqual(set(data),{'version','personalRevision','configured','sharedMain'});self.assertEqual(data['version'],VERSION)
            snap=data['sharedMain'];self.assertEqual(snap['appQuotaStatus'],state);self.assertIs(snap['providerQuotaKnown'],False)
            self.assertEqual(snap['dailyRemaining'],remaining);self.assertEqual(snap['model'],MODEL)
            self.assertEqual(snap['available'],state=='available')
            self.assertEqual(snap['resetAt'] is not None,state in ('cooldown','daily_limit'))
            with patch.object(self.general,'main_status',side_effect=AssertionError('no quota ledger on confirm')) as ledger:
                confirmation=self.manual('confirm-v1')
                self.assertEqual(confirmation.status_code,200,confirmation.text)
                self.assertEqual(confirmation.json(),{'version':VERSION,'current':True,'eligible':True});ledger.assert_not_called()
            upstream.assert_not_called();adapter.assert_not_called();charge.assert_not_called()
        ordinary=self.b.get('/api/status').json();self.assertIs(ordinary['ready'],True);self.assertEqual(ordinary['sharedMain'],snap)
        self.assertEqual(ordinary['message'],status_label(snap))
        return snap
    def test_real_rows_available_cooldown_daily_unknown_and_no_reservation(self):
        self.setup_general();owner=self.owner_id('other@example.org')
        self.projection('available',4)
        seed_rows(self.accounts,owner,[0,0]);self.projection('cooldown',2)
        with sqlite3.connect(self.accounts.db) as db:
            for table in TABLES:db.execute(f'UPDATE {table} SET at=at-3700')
        self.projection('available',2)
        seed_rows(self.accounts,owner,[0,0]);self.projection('daily_limit',0)
        with sqlite3.connect(self.accounts.db) as db:
            for table in TABLES:
                self.assertEqual(db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0],4)
            db.execute(f'UPDATE {TABLES[0]} SET at=at+99999 WHERE id=1')
        self.projection('unknown',None)
    def test_context_session_native_eligibility_and_explicit_marker(self):
        self.setup_general()
        guest=self.client();guest.headers.update({k:self.b.headers[k] for k in ('Origin','Host','X-Forwarded-Proto','Sec-Fetch-Site')})
        self.assertEqual(guest.get('/api/status',headers={HEADER:'recheck-v1','X-Oxygen-Provider':''}).status_code,401)
        self.assertEqual(self.manual('invalid').status_code,400)
        self.assertEqual(self.manual(revision='arbitrary').status_code,400)
        self.assertEqual(self.manual(revision='a'*24).status_code,409)
        self.assertEqual(self.manual(**{'X-Oxygen-Workspace-Context':'wrong-cookie'}).status_code,401)
        self.assertEqual(self.manual(**{'Content-Encoding':'gzip'}).status_code,400)
        self.assertEqual(self.b.request('GET','/api/status',headers={HEADER:'recheck-v1','X-Oxygen-Provider':''},content=b'x').status_code,400)
        self.assertEqual(self.b.get('/api/status',headers=[(HEADER,'recheck-v1'),(HEADER,'confirm-v1'),('X-Oxygen-Provider','')]).status_code,400)
        self.assertEqual(self.b.get('/api/status',headers=[(HEADER,'recheck-v1'),('X-Oxygen-Provider',''),('X-Oxygen-Provider','')]).status_code,400)
        no_context=self.client()
        no_context.headers.update({k:self.b.headers[k] for k in ('Cookie','Origin','Host','X-Forwarded-Proto','Sec-Fetch-Site')})
        self.assertEqual(self.manual(client=no_context).status_code,403)
        self.assertEqual(self.b.get('/api/status?scope=other',headers={HEADER:'recheck-v1','X-Oxygen-Provider':''}).status_code,400)
        with patch('backend.storage.production_ready',return_value=False):
            self.assertIsNone(self.manual().json()['sharedMain'])
            self.assertEqual(self.manual('confirm-v1').json(),{'version':VERSION,'current':True,'eligible':False})
        self.assertIsNotNone(self.manual().json()['sharedMain'])
        with sqlite3.connect(self.accounts.db) as db:db.execute("DELETE FROM oxygen_verified_workspace_session WHERE uid='other'")
        self.assertIsNone(self.manual().json()['sharedMain'])
        self.assertEqual(self.manual('confirm-v1').json()['eligible'],False)
        token=self.b.headers['Cookie'].split('=',1)[1]
        with sqlite3.connect(self.accounts.db) as db:db.execute('DELETE FROM sessions WHERE digest=?',(digest(token),))
        self.assertEqual(self.manual('confirm-v1').status_code,401)
    def test_late_native_mapping_revocations_never_publish_positive(self):
        self.setup_general()
        session=digest(self.b.headers['Cookie'].split('=',1)[1])
        with sqlite3.connect(self.accounts.db) as db:
            row=db.execute('SELECT * FROM oxygen_verified_workspace_session WHERE digest=?',(session,)).fetchone()
        def revoke_after(real):
            def revoked(*args,**kwargs):
                result=real(*args,**kwargs)
                self.assertTrue(result)
                with sqlite3.connect(self.accounts.db) as db:
                    db.execute('DELETE FROM oxygen_verified_workspace_session WHERE digest=?',(session,))
                return result
            return revoked
        with patch.object(self.api.state.provider,'complete',side_effect=AssertionError('no provider')),patch('backend.model.MockAdapter.status',side_effect=AssertionError('no adapter')),patch.object(self.general.budget,'charge',side_effect=AssertionError('no charge')):
            # Actual main_status obtained real eligible ledger evidence; the
            # native binding disappears before our publication fence.
            real_status=self.general.main_status
            with patch.object(self.general,'main_status',side_effect=revoke_after(real_status)):
                response=self.manual()
                self.assertEqual(response.status_code,409,response.text)
                self.assertNotIn('sharedMain',response.json())
            with sqlite3.connect(self.accounts.db) as db:db.execute('INSERT INTO oxygen_verified_workspace_session VALUES(?,?,?,?,?)',row)
            self.assertEqual(self.manual().json()['sharedMain']['appQuotaStatus'],'available')
            # Actual final eligibility read returned an email, followed by
            # the same-owner durable revoke. Basic cookie remains valid.
            real_authorize=self.general._authorize
            with patch.object(self.general,'_authorize',side_effect=revoke_after(real_authorize)),patch.object(self.general,'main_status',side_effect=AssertionError('no ledger on confirm')):
                response=self.manual('confirm-v1')
                self.assertEqual(response.status_code,409,response.text)
                self.assertNotIn('eligible',response.json())
            self.assertTrue(self.accounts.session_current(session,self.owner_id('other@example.org')))
            self.assertIsNone(self.manual().json()['sharedMain'])
            self.assertFalse(self.manual('confirm-v1').json()['eligible'])

    def test_retained_connection_revision_and_no_discovery(self):
        self.setup_general();self.server.hosted_personal_api=HostedPersonalAPI(self.owner.origin,'first@example.org')
        with patch('backend.providers.discover',return_value=('fixture-model',)):
            r=self.a.post('/api/provider',json={'action':'discover','provider':'openai','key':'synthetic-fixture-key','activeRevision':'','consent':True});self.assertEqual(r.status_code,200,r.text)
            r=self.a.post('/api/provider',json={'action':'connect','activeRevision':'','revision':r.json()['pending']['revision'],'model':'fixture-model','search':'off','speech':'','consent':True});self.assertEqual(r.status_code,200,r.text)
        rev=r.json()['personal']['revision']
        with patch('backend.providers.discover',side_effect=AssertionError('no discovery')),patch('backend.providers.Connection.status',side_effect=AssertionError('no status adapter')),patch.object(self.api.state.provider,'complete',side_effect=AssertionError('no model')):
            self.assertEqual(self.manual(client=self.a).status_code,409)
            snapshot=self.manual(client=self.a,revision=rev);self.assertEqual(snapshot.status_code,200,snapshot.text)
            self.assertEqual(snapshot.json()['personalRevision'],rev);self.assertNotIn('synthetic-fixture-key',snapshot.text)
            self.assertEqual(self.manual('confirm-v1',client=self.a,revision=rev).status_code,200)
            self.assertEqual(self.manual('confirm-v1',client=self.b,revision=rev).status_code,409)
            self.accounts.providers.revoke(digest(self.a.headers['Cookie'].split('=',1)[1]))
            self.assertEqual(self.manual('confirm-v1',client=self.a,revision=rev).status_code,409)
    def test_projection_unknown_on_impossible_or_missing_ledger(self):
        for bad in (None,{}, {'providerQuotaKnown':True},
                    {'providerQuotaKnown':False,'available':True,'sharedDailyRemaining':0,'resetAt':None},
                    {'providerQuotaKnown':False,'available':False,'sharedDailyRemaining':2,'resetAt':None},
                    {'providerQuotaKnown':False,'available':False,'sharedDailyRemaining':True,'resetAt':1},
                    {'providerQuotaKnown':False,'available':True,'sharedDailyRemaining':5,'personalDailyRemaining':-1,'resetAt':None}):
            result=ledger_projection(MODEL,bad);self.assertEqual(result['appQuotaStatus'],'unknown')
            self.assertIsNone(result['dailyRemaining']);self.assertIs(result['available'],False)

if __name__=='__main__':unittest.main()
