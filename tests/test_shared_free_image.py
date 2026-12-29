"""Owner and guest quota, exact provider contract, no actual provider traffic."""
import base64
from email.message import Message
import io
import json
import sqlite3
import sys
import threading
import unittest
import uuid
from pathlib import Path
from queue import Queue
from unittest.mock import patch

from PIL import Image, PngImagePlugin
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'guest/public-text-backend'))
from guest_api import GuestAPI
from guest_images import CloudflareImages, MODEL
from backend.shared_free_image import SharedFreeImage, ImageTransport, ImageFailure, ImageBudget, Turn, TABLE, MAX_JSON
from tests import test_hosted_byok
from tests.test_shared_free_text import seed_verified_registry

ROUTE='/api/shared-free-image/'
KEY='fixture-image-secret-key'
ACCOUNT='1'*32

def raster(metadata=None, size=(8,6), compressed=False):
    out=io.BytesIO()
    info=PngImagePlugin.PngInfo()
    if metadata:info.add_text('fixture',metadata,zip=compressed)
    Image.new('RGB',size,'purple').save(out,format='PNG',pnginfo=info)
    return out.getvalue()

def response_body(raw=None):
    return json.dumps({'success':True,'result':{'image':base64.b64encode(raw or raster()).decode()}}).encode()

class FakeResponse:
    def __init__(self,raw,status=200,headers=None):
        self.raw=raw;self.status=status
        self.headers=Message()
        for k,v in (headers if headers is not None else [('Content-Type','application/json'),('Content-Length',str(len(raw)))]):
            self.headers[k]=v
    def read(self,n):return self.raw[:n]

class FakeConnection:
    def __init__(self,res):
        self.res=res;self.sock=None;self.calls=[]
    def connect(self):pass
    def request(self,*args):self.calls.append(args)
    def getresponse(self):return self.res
    def close(self):pass

class TransportTests(unittest.TestCase):
    def make(self,res):
        conn=FakeConnection(res)
        def connect(host,port,**kwargs):
            self.assertEqual((host,port),('api.cloudflare.com',443))
            self.assertEqual(kwargs['timeout'],30)
            self.assertIsNotNone(kwargs['context'])
            return conn
        return ImageTransport(ACCOUNT,KEY,connect=connect),conn

    def test_exact_contract_and_metadata_stripping(self):
        transport,conn=self.make(FakeResponse(response_body(raster('private-provider-metadata'))))
        clean=transport.generate('green hill',Turn())
        self.assertNotIn(b'private-provider-metadata',clean)
        with Image.open(io.BytesIO(clean)) as im:
            self.assertEqual((im.format,im.size,im.getpixel((0,0))),('PNG',(8,6),(128,0,128)))
            self.assertFalse(im.info)
        method,path,body,headers=conn.calls[0]
        self.assertEqual((method,path),('POST',f'/client/v4/accounts/{ACCOUNT}/ai/run/{MODEL}'))
        self.assertEqual(json.loads(body),{'prompt':'green hill','steps':4})
        self.assertEqual(headers['Authorization'],'Bearer '+KEY)
        self.assertNotIn('Cookie',headers)
        self.assertNotIn(KEY,body.decode())

    def test_reflection_and_malformed_envelopes_fail_closed(self):
        for raw in [response_body(raster(KEY)), response_body(raster()+KEY.encode()),
                    response_body(raster(size=(1025,1))), response_body(raster('compressed-metadata',compressed=True)), response_body(b'<svg/>'),
                    response_body(raster()[:35]), b'{"result":{"image":"AA=="},"result":{}}',
                    response_body()+KEY.encode(), b'{"success":false}', b'x'*(MAX_JSON+1)]:
            with self.subTest(length=len(raw)):
                transport,_=self.make(FakeResponse(raw))
                with self.assertRaises(ImageFailure) as exc:transport.generate('fixture',Turn())
                self.assertEqual(exc.exception.status,503)
                self.assertFalse(exc.exception.terminal)
                self.assertNotIn(KEY,str(exc.exception))

    def test_redirect_large_and_invalid_encoding_never_accepted(self):
        for res,status,terminal in [
            (FakeResponse(b'',302),503,False),(FakeResponse(b'',429),429,True),
            (FakeResponse(response_body(),headers=[('Content-Type','application/json'),('Content-Encoding','gzip')]),503,False),
            (FakeResponse(response_body(),headers=[('Content-Type','application/json'),('Content-Length','1'),('Content-Length','2')]),503,False)]:
            transport,conn=self.make(res)
            with self.assertRaises(ImageFailure) as exc:transport.generate('fixture',Turn())
            self.assertEqual((exc.exception.status,exc.exception.terminal),(status,terminal))
            self.assertEqual(len(conn.calls),1)

class PilotTests(unittest.TestCase):
    setUp=test_hosted_byok.HostedBYOK.setUp
    client=test_hosted_byok.HostedBYOK.client
    signup=test_hosted_byok.HostedBYOK.signup
    setup_pilot=test_hosted_byok.HostedBYOK.setup_pilot

    def configure(self,guest=True):
        ready=patch('backend.storage.production_ready',return_value=True)
        ready.start();self.addCleanup(ready.stop)
        self.setup_pilot();seed_verified_registry(self.accounts);self.server.hosted_personal_api=None
        unified=self.server.oxygen_unified
        self.api=unified.guest_api=GuestAPI(unified.origin,images=CloudflareImages(ACCOUNT,KEY) if guest else None,trusted_https_proxy=True)
        unified.handle=self.api.handle
        self.env={'BOT_ORIGIN':unified.origin,'OXYGEN_SHARED_FREE_IMAGE_PILOT':'1',
            'OXYGEN_SHARED_FREE_IMAGE_TEST_EMAILS':'first@example.org,other@example.org',
            'OXYGEN_CF_FREE_PLAN_REVIEWED':'1','OXYGEN_CF_NO_SPEND_CONFIRMED':'1','OXYGEN_CF_IMAGE_TERMS_REVIEWED':'1',
            'OXYGEN_CF_ACCOUNT_ID':ACCOUNT,'OXYGEN_CF_AI_TOKEN':KEY}
        self.install()
    def install(self):
        self.pilot=self.server.shared_free_image=SharedFreeImage.from_env(self.env,self.server.oxygen_unified,self.accounts)
        if self.pilot:
            self.pilot.transport._connect=lambda *a,**k:self.fail('Provider transport must be mocked')
    def request(self,**extra):
        return {'requestId':uuid.uuid4().hex,'prompt':'A green hill','consent':True,**extra}
    def age(self,seconds=61):
        with sqlite3.connect(self.accounts.db) as db:db.execute(f'UPDATE {TABLE} SET at=at-?',(seconds,))

    def test_default_off_and_unsafe_attempt_disables_legacy_guest(self):
        self.configure()
        self.assertIsNotNone(self.pilot)
        self.server.shared_free_image=None
        self.assertEqual(self.a.post(ROUTE+'generate',json=self.request()).status_code,404)
        for flag in ('OXYGEN_CF_FREE_PLAN_REVIEWED','OXYGEN_CF_NO_SPEND_CONFIRMED','OXYGEN_CF_IMAGE_TERMS_REVIEWED'):
            with patch.object(self.pilot.transport,'generate') as call:
                self.assertIsNone(SharedFreeImage.from_env({**self.env,flag:'0'},self.server.oxygen_unified,self.accounts))
                self.assertEqual(self.a.post('/v1/images',json={'prompt':'fixture'}).status_code,503)
                call.assert_not_called()

    def test_consent_owner_context_only_and_private_raster(self):
        self.configure(guest=False)
        self.assertIsNone(self.api.images)
        self.assertEqual(self.a.post(ROUTE+'status').status_code,200)
        self.assertEqual(self.a.post('/v1/images',json={'prompt':'fixture'}).status_code,503)
        with patch.object(self.pilot.transport,'generate',return_value=raster()) as call:
            for extra in ({'consent':False},{'url':'https://invalid.example'},{'history':[]},{'image':'fixture'},{'steps':8}):
                self.assertEqual(self.a.post(ROUTE+'generate',json=self.request(**extra)).status_code,400)
            self.assertEqual(self.a.post(ROUTE+'generate',json=self.request(),headers={'Origin':'https://invalid.example'}).status_code,403)
            self.assertEqual(self.a.post(ROUTE+'generate',json=self.request(),headers={'X-Oxygen-Workspace-Context':'stale'}).status_code,401)
            call.assert_not_called()
            data=self.request()
            res=self.a.post(ROUTE+'generate',json=data)
            self.assertEqual(res.status_code,200,res.content[:100])
            self.assertEqual(res.headers['Content-Type'],'image/png')
            self.assertEqual(res.headers['Cache-Control'],'no-store')
            self.assertEqual(res.headers['X-Content-Type-Options'],'nosniff')
            self.assertNotIn(KEY.encode(),res.content)
            self.assertEqual(call.call_args.args[0],'A green hill')
            self.assertEqual(self.a.post(ROUTE+'generate',json=data).status_code,409)
            call.assert_called_once()

    def test_reviewed_owner_image_with_current_chat_revision(self):
        from backend.providers import HostedPersonalAPI
        self.configure(guest=False)
        self.env['OXYGEN_SHARED_FREE_IMAGE_TEST_EMAILS']='first@example.org'
        self.install()
        self.server.hosted_personal_api=HostedPersonalAPI(self.accounts.origin,"first@example.org,other@example.org")
        def connect(client):
            with patch("backend.providers.discover",return_value=("gpt-fixture",)):
                r=client.post('/api/provider',json=dict(action="discover",provider="openai",key="synthetic-fixture-key",activeRevision="",consent=True))
                self.assertEqual(r.status_code,200,r.text)
                r=client.post('/api/provider',json=dict(action="connect",activeRevision="",revision=r.json()["pending"]["revision"],model="gpt-fixture",search="off",speech="",consent=True))
                self.assertEqual(r.status_code,200,r.text)
                return r.json()["personal"]["revision"]
        revision=connect(self.a)
        other_revision=connect(self.b)
        headers={"X-Oxygen-Provider":revision}
        self.pilot.public_demo_enabled=True
        self.assertEqual(self.b.post(ROUTE+'status',headers={"X-Oxygen-Provider":other_revision}).status_code,403)
        self.assertEqual(self.a.post(ROUTE+'status').status_code,403)
        self.assertEqual(self.a.post(ROUTE+'status',headers={"X-Oxygen-Provider":other_revision}).status_code,403)
        with patch.object(self.pilot.transport,'generate',return_value=raster()) as call:
            self.assertEqual(self.a.post(ROUTE+'status',headers=headers).status_code,200)
            snapshot=self.a.post('/api/demo/status',headers=headers)
            self.assertEqual(snapshot.status_code,200,snapshot.text)
            self.assertEqual(snapshot.json()["scope"],"owner")
            self.assertEqual(set(snapshot.json()["features"]),{"images"})
            self.assertEqual(self.a.post(ROUTE+'generate',headers=headers,json=self.request(consent=False)).status_code,400)
            call.assert_not_called()
            r=self.a.post(ROUTE+'generate',headers=headers,json=self.request())
            self.assertEqual(r.status_code,200,r.text[:100])
            self.assertEqual(r.content,raster())
            call.assert_called_once()
        self.assertEqual(self.a.post('/api/provider',json={"action":"disconnect","activeRevision":revision}).status_code,200)
        self.assertEqual(self.a.post(ROUTE+'status',headers=headers).status_code,403)
        self.assertEqual(self.a.post(ROUTE+'status').status_code,200)

    def test_guest_and_owner_one_durable_ledger_and_restart(self):
        self.configure()
        with patch.object(self.pilot.transport,'generate',return_value=raster()) as call:
            res=self.a.post('/v1/images',json={'prompt':'fixture'})
            self.assertEqual(res.status_code,200,res.text)
            self.assertEqual(res.json()['mimeType'],'image/png')
            self.assertEqual(self.b.post(ROUTE+'generate',json=self.request()).status_code,429)
            self.assertEqual(call.call_count,1)
        self.age()
        data=self.request()
        with patch.object(self.pilot.transport,'generate',return_value=raster()):
            self.assertEqual(self.b.post(ROUTE+'generate',json=data).status_code,200)
        self.install(); self.age()
        with patch.object(self.pilot.transport,'generate',return_value=raster()) as call:
            self.assertEqual(self.b.post(ROUTE+'generate',json=data).status_code,409)
            self.assertEqual(self.a.post('/v1/images',json={'prompt':'second'}).status_code,200)
            self.age()
            self.assertEqual(self.a.post(ROUTE+'generate',json=self.request()).status_code,429)
            call.assert_called_once()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute(f'SELECT COUNT(*),SUM(pending) FROM {TABLE}').fetchone(),(3,0))

    def test_ambiguous_provider_outcome_preserved_across_restart_and_day(self):
        self.configure()
        with patch.object(self.pilot.transport,'generate',side_effect=ImageFailure(503)) as call:
            self.assertEqual(self.a.post(ROUTE+'generate',json=self.request()).status_code,503)
            call.assert_called_once()
        self.age(90000); self.install()
        with patch.object(self.pilot.transport,'generate') as call:
            status=self.a.post(ROUTE+'status')
            self.assertEqual(status.status_code,503)
            self.assertEqual(status.json()['reason'],'pending-review')
            self.assertEqual(self.b.post('/v1/images',json={'prompt':'fixture'}).status_code,503)
            self.assertEqual(self.b.post(ROUTE+'generate',json=self.request()).status_code,503)
            call.assert_not_called()
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute(f'SELECT COUNT(*),SUM(pending) FROM {TABLE}').fetchone(),(1,1))

    def test_cancel_cross_session_and_no_late_result(self):
        self.configure()
        entered=threading.Event();release=threading.Event();responses=Queue()
        data=self.request()
        def provider(prompt,turn):
            entered.set();self.assertTrue(release.wait(5))
            # Simulate successful provider completion after cancel.
            return raster()
        with patch.object(self.pilot.transport,'generate',side_effect=provider):
            worker=threading.Thread(target=lambda:responses.put(self.a.post(ROUTE+'generate',json=data)))
            worker.start()
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(self.b.post(ROUTE+'cancel',json={'requestId':data['requestId']}).json(),{'stopped':False})
                self.assertEqual(self.a.post(ROUTE+'cancel',json={'requestId':data['requestId']}).json(),{'stopped':True})
                release.set();worker.join(5);self.assertFalse(worker.is_alive())
                self.assertEqual(responses.get_nowait().status_code,409)
                self.assertEqual(self.a.post(ROUTE+'cancel',json={'requestId':data['requestId']}).json(),{'stopped':False})
            finally:release.set();worker.join(5)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute(f'SELECT COUNT(*),SUM(pending) FROM {TABLE}').fetchone(),(1,0))

    def test_revoked_session_suppresses_late_raster(self):
        self.configure()
        def revoke(prompt,turn):
            with sqlite3.connect(self.accounts.db) as db:
                db.execute("DELETE FROM sessions WHERE owner=(SELECT id FROM accounts WHERE email='first@example.org')")
            return raster()
        with patch.object(self.pilot.transport,'generate',side_effect=revoke):
            res=self.a.post(ROUTE+'generate',json=self.request())
            self.assertEqual(res.status_code,409)
            self.assertNotEqual(res.headers['Content-Type'],'image/png')

    def test_independent_budget_single_pending_and_terminal_charge(self):
        from server import bucket
        self.configure()
        other=ImageBudget(self.accounts.db)
        ticket=self.pilot.budget.reserve(bucket('127.0.0.1'))
        with self.assertRaises(ImageFailure) as exc:other.reserve(bucket('127.0.0.2'))
        self.assertEqual(exc.exception.status,503)
        self.pilot.budget.finish(ticket)
        with self.assertRaises(ImageFailure) as exc:other.reserve(bucket('127.0.0.2'))
        self.assertEqual(exc.exception.status,429)
        self.assertGreater(exc.exception.retry_after,0)
        self.age()
        with patch.object(self.pilot.transport,'generate',side_effect=ImageFailure(429,terminal=True)):
            self.assertEqual(self.a.post(ROUTE+'generate',json=self.request()).status_code,429)
        with sqlite3.connect(self.accounts.db) as db:
            self.assertEqual(db.execute(f'SELECT COUNT(*),SUM(pending) FROM {TABLE}').fetchone(),(2,0))

    def test_uncertain_finish_blocks_output_and_future_dispatch(self):
        self.configure()
        with patch.object(self.pilot.transport,'generate',return_value=raster()) as call, patch.object(self.pilot.budget,'finish',side_effect=ImageFailure(503)):
            self.assertEqual(self.a.post(ROUTE+'generate',json=self.request()).status_code,503)
            call.assert_called_once()
        self.install()
        with patch.object(self.pilot.transport,'generate') as call:
            self.assertEqual(self.b.post(ROUTE+'generate',json=self.request()).status_code,503)
            call.assert_not_called()

    def test_registry_failure_or_unallowlisted_owner_never_dispatches(self):
        self.configure()
        self.env['OXYGEN_SHARED_FREE_IMAGE_TEST_EMAILS']='other@example.org'
        self.install()
        with patch.object(self.pilot.transport,'generate') as call:
            self.assertEqual(self.a.post(ROUTE+'generate',json=self.request()).status_code,403)
            with sqlite3.connect(self.accounts.db) as db:db.execute(f'DROP TABLE {TABLE}')
            self.assertEqual(self.b.post(ROUTE+'generate',json=self.request()).status_code,503)
            self.assertEqual(self.b.post('/v1/images',json={'prompt':'fixture'}).status_code,503)
            call.assert_not_called()
