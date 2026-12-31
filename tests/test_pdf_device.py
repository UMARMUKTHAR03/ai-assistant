"""Private PDF device assets and saved source boundaries; benign fixtures only."""
import base64
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pypdf import PdfWriter
from pypdf.generic import NameObject,DictionaryObject,DecodedStreamObject
from backend import pdf_device
from tests.test_mithi_assets import Handler
from tests import test_accounts


def pdf_blank():
    writer=PdfWriter();page=writer.add_blank_page(220,220)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 20 100 Td (Private PDF fixture) Tj ET')
    page[NameObject('/Contents')]=writer._add_object(stream);out=io.BytesIO();writer.write(out);return out.getvalue()


class AssetGateTests(unittest.TestCase):
    def test_pinned_manifest_and_controller(self):
        lock=pdf_device.LOCK
        self.assertEqual(lock['version'],'6.5.438');self.assertEqual(lock['license'],'Apache-2.0')
        self.assertEqual(len(lock['files']),183);self.assertEqual(sum(i['bytes'] for i in lock['files'].values()),3245449)
        self.assertEqual(lock['resource_bundle']['entries'],178)
        self.assertEqual(hashlib.sha256(pdf_device.WORKER.read_bytes()).hexdigest(),pdf_device.WORKER_SHA)
        self.assertEqual(pdf_device.WORKER.stat().st_size,pdf_device.WORKER_BYTES)
        self.assertIn(pdf_device.PREFIX,(pdf_device.ROOT/'web/js/pdf-tools.js').read_text())
        self.assertIn(pdf_device.WORKER_SHA[:12],pdf_device.REVISION)
        self.assertFalse(any(k.endswith('.ttf') or 'LIBERATION' in k for k in lock['files']))
        self.assertEqual(len(lock['excluded_liberation_1_07_4']['members']),5)
        self.assertTrue({'LICENSE','cmaps/LICENSE','standard_fonts/LICENSE_FOXIT'}.issubset(lock['files']))
    def test_exact_csp_and_reject_requests(self):
        with patch.object(pdf_device,'available',return_value=True),patch.object(pdf_device,'snapshot',return_value=b'fixture'):
            for name in ('extract-worker.mjs','pdf.worker.min.mjs','resources.bin'):
                h=Handler(pdf_device.PREFIX+name);self.assertTrue(pdf_device.handle(h));self.assertEqual(h.status,200)
                csp=h.out['Content-Security-Policy'];self.assertNotIn('unsafe-eval',csp);self.assertNotIn('https://',csp)
                if name=='extract-worker.mjs':
                    self.assertIn('connect-src http://127.0.0.1:3000'+pdf_device.PREFIX+'resources.bin',csp)
                    self.assertIn('pdf.min.mjs',csp);self.assertIn('pdf.worker.min.mjs',csp)
                elif name=='pdf.worker.min.mjs':self.assertIn("connect-src 'none'",csp);self.assertIn("worker-src 'none'",csp)
                self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')
            for method,path,extra,status in [('POST',pdf_device.PREFIX+'resources.bin',{},405),('GET',pdf_device.PREFIX+'resources.bin?doc=X',{},404),
                ('GET',pdf_device.PREFIX+'resources.bin',{'Content-Length':'1'},400),('GET',pdf_device.PREFIX+'resources.bin',{'Origin':'https://untrusted.invalid'},403),
                ('GET',pdf_device.PREFIX+'cmaps/SomeFile.bcmap',{},404),('GET',pdf_device.PREFIX+'pdf.sandbox.mjs',{},404),
                ('GET',pdf_device.PREFIX+'../secrets',{},404)]:
                h=Handler(path,method)
                for k,v in extra.items():h.headers[k]=v
                pdf_device.handle(h);self.assertEqual(h.status,status)
    def test_pinned_bytes_tamper_or_missing_pack(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory).resolve();name='resources.bin';raw=b'pinned example'
            (root/name).write_bytes(raw);(root/'.verified').write_bytes((hashlib.sha256(pdf_device.LOCK_BYTES).hexdigest()+'\n').encode('ascii'))
            lock={**pdf_device.LOCK,'resource_bundle':{'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}}
            with patch.multiple(pdf_device,PACK=root,LOCK=lock):
                h=Handler(pdf_device.PREFIX+name);pdf_device.handle(h);self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),raw)
                (root/name).write_bytes(b'X'+raw[1:]);h=Handler(pdf_device.PREFIX+name);pdf_device.handle(h);self.assertEqual(h.status,503)
                (root/'.verified').write_bytes(b'x'*1000);h=Handler(pdf_device.PREFIX+name);pdf_device.handle(h);self.assertEqual(h.status,404)
                (root/'.verified').unlink();h=Handler(pdf_device.PREFIX+name);pdf_device.handle(h);self.assertEqual(h.status,404)


class SavedSourceTests(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup
    def action(self,client,action,**kw):return client.post('/api/workspace',json={'action':action,**kw})
    def test_owner_fetch_metadata_and_immutable_original(self):
        self.signup(self.a,'AlicePDF');self.signup(self.b,'BobPDF');raw=pdf_blank()
        uploaded=self.action(self.a,'upload',name='sample.pdf',data=base64.b64encode(raw).decode())
        self.assertEqual(uploaded.status_code,200,uploaded.text);key={'source':'generated','id':uploaded.json()['id']}
        with patch('backend.workspace_pdf.text',side_effect=AssertionError('never server parse')):
            self.assertEqual(self.action(self.b,'pdf-device-source',includeBytes=True,**key).status_code,400)
            first=self.action(self.a,'pdf-device-source',includeBytes=True,**key);self.assertEqual(first.status_code,200,first.text)
            self.assertEqual(base64.b64decode(first.json()['data']),raw)
            meta=self.action(self.a,'pdf-device-source',includeBytes=False,**key);self.assertEqual(meta.status_code,200);self.assertNotIn('data',meta.json());self.assertEqual(meta.json()['sha256'],hashlib.sha256(raw).hexdigest())
            self.assertEqual(self.action(self.a,'pdf-device-source',includeBytes='true',**key).status_code,400)
            self.assertEqual(len(self.action(self.a,'list').json()['files']),1)
            self.assertEqual(self.action(self.a,'rename',name='new.pdf',**key).status_code,200)
            self.assertEqual(self.action(self.a,'pdf-device-source',includeBytes=False,**key).json()['name'],'new.pdf')
            self.assertEqual(self.action(self.a,'delete',**key).status_code,200)
            self.assertEqual(self.action(self.a,'pdf-device-source',includeBytes=False,**key).status_code,400)
    def test_non_pdf_or_oversize_rejected(self):
        self.signup(self.a,'BoundsPDF')
        other=self.action(self.a,'upload',name='data.txt',data=base64.b64encode(b'text').decode()).json()['id']
        self.assertEqual(self.action(self.a,'pdf-device-source',source='generated',id=other,includeBytes=True).status_code,400)
        raw=pdf_blank();fid=self.action(self.a,'upload',name='budget.pdf',data=base64.b64encode(raw).decode()).json()['id']
        from backend.workspace_api import _device_pdf_cap
        with patch('backend.storage.REMOTE_BLOB_MAX',1024*1024),patch('backend.storage.remote_enabled',return_value=True):
            self.assertEqual(_device_pdf_cap(),1024*1024)
        with patch('backend.workspace_api._device_pdf_cap',return_value=len(raw)-1):
            self.assertEqual(self.action(self.a,'pdf-device-source',source='generated',id=fid,includeBytes=True).status_code,400)
        chat=next(iter(self.accounts.workspaces.values()))
        with sqlite3.connect(chat.database) as db:db.execute('UPDATE generated_files SET data=? WHERE id=?',(b'x'*(5*1024*1024+1),fid))
        self.assertEqual(self.action(self.a,'pdf-device-source',source='generated',id=fid,includeBytes=True).status_code,400)
    def test_saved_origin_lock(self):
        self.signup(self.a,'LockedPDF');raw=pdf_blank()
        # Chat attachment route binds uploaded bytes to its exact origin.
        attached=self.a.post('/api/attachments',headers={'X-File-Name':'secret.pdf','X-Chat-Upload':'1'},content=raw)
        self.assertEqual(attached.status_code,200,attached.text)
        attach=attached.json();self.assertIn('blobId',attach);fid=attach['blobId']
        sent=self.a.post('/api/chat',json={'threadId':'__draft__','message':'Read this sample','attachments':[attach]})
        self.assertEqual(sent.status_code,200,sent.text);cid=sent.json()['threadId']
        self.assertEqual(self.action(self.a,'pdf-device-source',source='uploaded',id=fid,includeBytes=False).status_code,200)
        self.assertEqual(self.a.post('/api/conversations',json={'action':'lock','id':cid,'locked':True}).status_code,200)
        self.assertEqual(self.action(self.a,'pdf-device-source',source='uploaded',id=fid,includeBytes=True).status_code,400)

if __name__=='__main__':unittest.main()
