"""Synthetic upload/download verification. No providers or external calls."""
import base64
import io
import unittest
import zipfile
from unittest.mock import patch
from PIL import Image
import docx
import openpyxl
import pypdf
from pptx import Presentation
from backend import storage
from backend.attachments import MAX_UPLOAD_BYTES
from backend.workspace_api import validate
from tests import test_accounts
from tests.test_attachments import make_simple_pdf, make_docx_bytes, make_xlsx_bytes, make_pptx_bytes


def archive_bytes(entries):
    dest=io.BytesIO()
    with zipfile.ZipFile(dest,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,raw in entries:
            archive.writestr(name,raw)
    return dest.getvalue()


class SpaceFileValidation(unittest.TestCase):
    setUp=test_accounts.HostedTests.setUp
    client=test_accounts.HostedTests.client
    signup=test_accounts.HostedTests.signup

    def space(self,client,action,**data):
        return client.post('/api/workspace',json={'action':action,**data})

    def upload(self,name,raw):
        return self.space(self.a,'upload',name=name,data=base64.b64encode(raw).decode())

    def test_reject_malformed_before_storage(self):
        self.signup(self.a,'Malformed')
        good=make_docx_bytes(['fixture'])
        with zipfile.ZipFile(io.BytesIO(good)) as source:
            entries=[(e.filename,source.read(e)) for e in source.infolist() if not e.is_dir()]
        cases=[('magic.pdf',b'%PDF-1.7\nnot a document'),
               ('bad.docx',archive_bytes([('readme.txt',b'not an Office document')])),
               ('wrong.xlsx',good),
               ('bad.docx',archive_bytes(entries+[('../outside.txt',b'fixture')])),
               ('bad.docx',archive_bytes([(n,b'<bad/>') if n=='[Content_Types].xml' else (n,b) for n,b in entries])),
               ('bad.docx',archive_bytes([(n,b'<bad/>') if n=='word/document.xml' else (n,b) for n,b in entries])),
               ('bad.docx',archive_bytes([(n,b'<bad/>') if n=='_rels/.rels' else (n,b) for n,b in entries])),
               ('bad.docx',archive_bytes([(n,b'<!DOCTYPE bad><bad/>') if n=='word/document.xml' else (n,b) for n,b in entries])),
               ('bad.docx',archive_bytes(entries+[(f'extra{i}',b'x') for i in range(2501)]))]
        for name,raw in cases:
            with self.subTest(name=name,bytes=len(raw)):
                result=self.upload(name,raw)
                self.assertEqual(result.status_code,400,result.text)
                self.assertRegex(result.json()['error'],r'PDF|Office')
        self.assertEqual(self.space(self.a,'list').json()['files'],[])
        # Existing uncompressed ZIP limit blocks compressed payloads irrespective
        # of uploaded byte size; the fixture contains harmless repeated bytes.
        big=io.BytesIO()
        with zipfile.ZipFile(big,'w',compression=zipfile.ZIP_DEFLATED) as z:
            with z.open('large.xml','w') as stream:
                for _ in range(65): stream.write(b'x'*1024*1024)
        result=self.upload('expanded.docx',big.getvalue())
        self.assertEqual(result.status_code,400)
        self.assertIn('too large',result.json()['error'])
        self.assertEqual(self.space(self.a,'list').json()['files'],[])

    def test_upload_limits(self):
        self.signup(self.a,'FileLimits')
        # Actual local attachment HTTP endpoint rejects before extraction.
        payload=b'x'*(MAX_UPLOAD_BYTES+1)
        result=self.a.post('/api/attachments',content=payload,headers={'X-File-Name':'oversize.txt'})
        self.assertEqual(result.status_code,413)
        self.assertIn('25 MiB',result.json()['error'])
        with self.assertRaisesRegex(ValueError,'25 MiB'):
            validate('oversize.txt',payload)
        # Emulate durable policy only; no remote connection or credentials.
        with patch.object(storage,'remote_enabled',return_value=True):
            result=self.a.post('/api/attachments',content=b'x'*(storage.REMOTE_BLOB_MAX+1),headers={'X-File-Name':'oversize.txt'})
            self.assertEqual(result.status_code,413)
            self.assertIn('1 MiB',result.json()['error'])
        self.assertEqual(self.space(self.a,'list').json()['files'],[])

    def test_real_roundtrip_generation_and_tenant_scope(self):
        self.signup(self.a,'AliceFiles')
        self.signup(self.b,'BobFiles')
        png=io.BytesIO(); Image.new('RGB',(32,16),'red').save(png,format='PNG')
        fixtures={'valid.pdf':make_simple_pdf('PDF fixture'),
                  'valid.docx':make_docx_bytes(['Word fixture']),
                  'valid.xlsx':make_xlsx_bytes([['Name','Value'],['Fixture',42]]),
                  'valid.pptx':make_pptx_bytes([('Slide','Fixture')]),
                  'valid.png':png.getvalue(),'valid.txt':b'Text fixture'}
        for name,raw in fixtures.items():
            with self.subTest(name=name):
                up=self.upload(name,raw); self.assertEqual(up.status_code,200,up.text)
                fid=up.json()['id']
                own=self.a.get('/api/files/'+fid); self.assertEqual(own.content,raw)
                self.assertEqual(own.headers['X-Content-Type-Options'],'nosniff')
                self.assertEqual(self.b.get('/api/files/'+fid).status_code,404)
                self.assertEqual(self.space(self.b,'download',id=fid).status_code,400)
        for name,source in [('export.pdf','English fixture'),('export.docx','Word fixture'),('export.xlsx','Name,Value\nFixture,42'),('export.pptx','## Slide\n- Fixture')]:
            with self.subTest(generated=name):
                created=self.space(self.a,'create',name=name,text=source);self.assertEqual(created.status_code,200,created.text)
                fid=created.json()['id']; out=self.a.get('/api/files/'+fid); self.assertEqual(out.status_code,200)
                raw=io.BytesIO(out.content)
                if name.endswith('.pdf'): self.assertIn('English fixture',pypdf.PdfReader(raw).pages[0].extract_text())
                elif name.endswith('.docx'): self.assertEqual(docx.Document(raw).paragraphs[0].text,'Word fixture')
                elif name.endswith('.xlsx'):
                    book=openpyxl.load_workbook(raw);self.assertEqual(book.active['B2'].value,42);book.close()
                else: self.assertEqual(Presentation(raw).slides[0].shapes.title.text,'Slide')
                self.assertEqual(self.b.get('/api/files/'+fid).status_code,404)
        self.assertEqual(self.space(self.b,'list').json()['files'],[])

if __name__=='__main__': unittest.main()
