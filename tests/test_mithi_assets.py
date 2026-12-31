"""No real model downloads or data. Fail-closed checks for optional public assets."""
import hashlib, io, os, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from email.message import Message
from unittest.mock import patch
from backend import mithi_assets as m

class Handler:
    def __init__(self,path,method='GET'):
        self.path=path;self.command=method;self.server=SimpleNamespace(server_address=('127.0.0.1',3000),server_port=3000)
        self.headers=Message();self.headers['Host']='127.0.0.1:3000';self.wfile=io.BytesIO();self.out={};self.close_connection=False
    def send_response(self,status):self.status=status
    def send_header(self,k,v):self.out[k]=v
    def end_headers(self):pass

class MithiAssetsTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.pack=Path(self.temp.name).resolve();self.path=self.pack/'worker.mjs';self.data=b'fixture pinned bytes';self.path.write_bytes(self.data)
        (self.pack/'.verified').write_text(m.VERSION+'\n')
        locks={'worker.mjs':(self.path,{'bytes':len(self.data),'sha256':hashlib.sha256(self.data).hexdigest()})}
        reset=patch.multiple(m,PACK=self.pack,RUNTIME=locks,_IDENTITIES=None,_VALID=True);reset.start();self.addCleanup(reset.stop)
    def test_exact_asset_and_worker_csp(self):
        self.assertTrue(m.available());h=Handler('/mithi/worker.mjs');self.assertTrue(m.handle(h));self.assertEqual(h.status,200);self.assertEqual(h.wfile.getvalue(),self.data)
        self.assertEqual(h.out['Cache-Control'],'no-store');self.assertIn("'wasm-unsafe-eval'",h.out['Content-Security-Policy']);self.assertNotIn("'unsafe-eval'",h.out['Content-Security-Policy']);self.assertIn('connect-src http://127.0.0.1:3000/mithi/',h.out['Content-Security-Policy'])
        self.assertEqual(h.out['Content-Length'],str(len(self.data)))
        self.assertTrue(m.handle(Handler('/mithi/worker.mjs','HEAD')))
    def test_modified_same_length_disable(self):
        self.assertTrue(m.available());self.path.write_bytes(b'X'+self.data[1:]);h=Handler('/mithi/worker.mjs');m.handle(h);self.assertEqual(h.status,404);self.assertNotIn(self.data,h.wfile.getvalue());self.assertFalse(m.available())
    def test_modified_before_first_request(self):
        self.path.write_bytes(b'X'+self.data[1:]);self.assertFalse(m.available())
    def test_oversize_and_late_change(self):
        self.assertTrue(m.available());self.path.write_bytes(self.data+b'X');self.assertIsNone(m.snapshot('worker.mjs'));self.assertFalse(m.available())
    def test_untrusted_or_body_or_query_no_service(self):
        for method,path,extra,status in [('POST','/mithi/worker.mjs',{},405),('GET','/mithi/worker.mjs?x=1',{},404),('GET','/mithi/worker.mjs',{'Content-Length':'1'},400),('GET','/mithi/worker.mjs',{'Origin':'https://bad.invalid'},403),('GET','/mithi/unknown',{},404)]:
            h=Handler(path,method)
            for k,v in extra.items():h.headers[k]=v
            m.handle(h);self.assertEqual(h.status,status)
    def test_marker_missing(self):
        (self.pack/'.verified').unlink();self.assertFalse(m.available())

if __name__=='__main__':unittest.main()
