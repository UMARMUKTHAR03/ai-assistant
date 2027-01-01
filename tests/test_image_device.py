"""Native device image asset, privacy and saved-source boundary tests."""
import base64
import hashlib
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from backend import image_device
from tests.test_mithi_assets import Handler
from tests import test_accounts


def png_fixture():
    out=io.BytesIO();Image.new('RGB',(16,10),'red').save(out,'PNG');return out.getvalue()


class ImageWorkerTests(unittest.TestCase):
    def test_exact_asset_and_no_network_policy(self):
        raw=image_device.WORKER.read_bytes()
        self.assertEqual(len(raw),image_device.WORKER_BYTES)
        self.assertEqual(hashlib.sha256(raw).hexdigest(),image_device.WORKER_SHA)
        self.assertIn(image_device.WORKER_SHA[:12],image_device.URL)
        self.assertIn(image_device.URL,(image_device.ROOT/'web/js/image-tools.js').read_text())
        for method in ('GET','HEAD'):
            h=Handler(image_device.URL,method);self.assertTrue(image_device.handle(h));self.assertEqual(h.status,200)
            self.assertIn("connect-src 'none'",h.out['Content-Security-Policy'])
            self.assertIn("script-src 'none'",h.out['Content-Security-Policy'])
            self.assertIn("worker-src 'none'",h.out['Content-Security-Policy'])
            self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
            self.assertEqual(h.wfile.getvalue(),raw if method=='GET' else b'')
    def test_body_origin_unknown_asset_and_tamper_rejection(self):
        for method,path,headers,status in [
            ('POST',image_device.URL,{},405),('GET',image_device.URL+'?image=private',{},404),
            ('GET',image_device.URL,{'Content-Length':'2'},400),('GET',image_device.URL,{'Transfer-Encoding':'chunked'},400),
            ('GET',image_device.URL,{'Origin':'https://untrusted.invalid'},403),
            ('GET',image_device.URL,{'Sec-Fetch-Site':'cross-site'},403),('GET',image_device.PREFIX+'other.js',{},404)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(image_device.handle(h));self.assertEqual(h.status,status)
        with tempfile.TemporaryDirectory() as td:
            f=Path(td)/'worker.js';f.write_bytes(b'x'*image_device.WORKER_BYTES)
            with patch.object(image_device,'WORKER',f):
                h=Handler(image_device.URL);image_device.handle(h);self.assertEqual(h.status,503)


class ImageSourceTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def action(self,c,action,**kw):return c.post('/api/workspace',json={'action':action,**kw})
    def test_owner_bounded_immutable_source(self):
        self.signup(self.a,'ImageOwnerA');self.signup(self.b,'ImageOwnerB');raw=png_fixture()
        r=self.action(self.a,'upload',name='fixture.png',data=base64.b64encode(raw).decode());self.assertEqual(r.status_code,200,r.text);key={'id':r.json()['id'],'source':'generated'}
        self.assertEqual(self.action(self.b,'image-device-source',includeBytes=True,**key).status_code,400)
        with patch('backend.workspace_api.Image.open',side_effect=AssertionError('no server decode')):
            r=self.action(self.a,'image-device-source',includeBytes=True,**key)
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(base64.b64decode(r.json()['data']),raw)
            r=self.action(self.a,'image-device-source',includeBytes=False,**key)
            self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json(),{'name':'fixture.png','size':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
            self.assertEqual(self.action(self.a,'image-device-source',includeBytes=False,unexpected=True,**key).status_code,400)
            self.assertEqual(self.action(self.a,'image-device-source',includeBytes='true',**key).status_code,400)
        self.assertEqual(len(self.action(self.a,'list').json()['files']),1)
        with patch('backend.workspace_api._device_image_cap',return_value=len(raw)-1):
            self.assertEqual(self.action(self.a,'image-device-source',includeBytes=True,**key).status_code,400)
        self.assertEqual(self.action(self.a,'rename',name='new.png',**key).status_code,200)
        self.assertEqual(self.action(self.a,'image-device-source',includeBytes=False,**key).json()['name'],'new.png')
        self.assertEqual(self.action(self.a,'delete',**key).status_code,200)
        self.assertEqual(self.action(self.a,'image-device-source',includeBytes=False,**key).status_code,400)
    def test_exact_persisted_message_slot_never_expands_history(self):
        self.signup(self.a,'MessageImageA');self.signup(self.b,'MessageImageB')
        raws=[];attached=[]
        for color in ('red','blue'):
            out=io.BytesIO();Image.new('RGB',(12,10),color).save(out,'PNG');raw=out.getvalue();raws.append(raw)
            r=self.a.post('/api/attachments',headers={'X-File-Name':'same.png','X-Chat-Upload':'1'},content=raw)
            self.assertEqual(r.status_code,200,r.text);attached.append(r.json())
        sent=self.a.post('/api/chat',json={'threadId':'__draft__','message':'Inspect both synthetic images','attachments':attached})
        self.assertEqual(sent.status_code,200,sent.text);thread=sent.json()['threadId']
        history=self.a.get('/api/history',params={'thread':thread,'route':'1'}).json()['messages'];user=next(m for m in history if m['role']=='user')
        self.assertEqual(user['attachments'],[{'name':'same.png'},{'name':'same.png'}])
        key={'source':'message-image','id':user['id'],'thread':thread,'index':0,'name':'same.png','includeBytes':True}
        for i,raw in enumerate(raws):
            r=self.action(self.a,'image-device-source',**{**key,'index':i});self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(set(r.json()),{'name','size','sha256','data'});self.assertEqual(base64.b64decode(r.json()['data']),raw)
            self.assertEqual(r.json()['sha256'],hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.action(self.b,'image-device-source',**key).status_code,400)
        for change in ({'index':2},{'index':False},{'name':'other.png'},{'thread':'__temp__'},{'id':history[-1]['id']},{'id':str(user['id'])},{'extra':True}):
            self.assertEqual(self.action(self.a,'image-device-source',**{**key,**change}).status_code,400,change)
        # Explicitly standalone legacy/unbound attachment cannot be resolved
        # through a message even if that message references the same blob ID.
        standalone=self.a.post('/api/attachments',headers={'X-File-Name':'same.png'},content=raws[0]).json()
        sent2=self.a.post('/api/chat',json={'threadId':'__draft__','message':'Existing standalone fixture','attachments':[standalone]})
        self.assertEqual(sent2.status_code,200,sent2.text);thread2=sent2.json()['threadId']
        user2=next(m for m in self.a.get('/api/history',params={'thread':thread2}).json()['messages'] if m['role']=='user')
        self.assertEqual(self.action(self.a,'image-device-source',**{**key,'id':user2['id'],'thread':thread2}).status_code,400)
        # Lock, trash and conversation deletion retire the exact reference.
        self.assertEqual(self.a.post('/api/conversations',json={'action':'lock','id':thread,'locked':True}).status_code,200)
        self.assertEqual(self.action(self.a,'image-device-source',**key).status_code,400)
        self.assertEqual(self.a.post('/api/conversations',json={'action':'lock','id':thread,'locked':False}).status_code,200)
        self.assertEqual(self.action(self.a,'delete',source='uploaded',id=attached[0]['blobId']).status_code,200)
        self.assertEqual(self.action(self.a,'image-device-source',**key).status_code,400)
        self.assertEqual(self.action(self.a,'image-device-source',**{**key,'index':1,'includeBytes':False}).status_code,200)
        self.assertEqual(self.a.post('/api/conversations',json={'action':'delete','id':thread}).status_code,200)
        self.assertEqual(self.action(self.a,'image-device-source',**{**key,'index':1}).status_code,400)
    def test_locked_origin_and_unsupported_source(self):
        self.signup(self.a,'ImageOrigin');raw=png_fixture()
        r=self.a.post('/api/attachments',headers={'X-File-Name':'image.png','X-Chat-Upload':'1'},content=raw)
        self.assertEqual(r.status_code,200,r.text);attach=r.json();key={'id':attach['blobId'],'source':'uploaded'}
        sent=self.a.post('/api/chat',json={'threadId':'__draft__','message':'Inspect synthetic fixture','attachments':[attach]})
        self.assertEqual(sent.status_code,200,sent.text);cid=sent.json()['threadId']
        self.assertEqual(self.action(self.a,'image-device-source',includeBytes=False,**key).status_code,200)
        self.assertEqual(self.a.post('/api/conversations',json={'action':'lock','id':cid,'locked':True}).status_code,200)
        self.assertEqual(self.action(self.a,'image-device-source',includeBytes=True,**key).status_code,400)
        r=self.action(self.a,'upload',name='notes.txt',data=base64.b64encode(b'not an image').decode());self.assertEqual(r.status_code,200)
        self.assertEqual(self.action(self.a,'image-device-source',source='generated',id=r.json()['id'],includeBytes=True).status_code,400)
        from backend.workspace_api import _device_image_cap
        with patch('backend.storage.REMOTE_BLOB_MAX',1024*1024),patch('backend.storage.remote_enabled',return_value=True):self.assertEqual(_device_image_cap(),1024*1024)

if __name__=='__main__':unittest.main()
