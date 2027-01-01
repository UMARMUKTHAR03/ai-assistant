"""Exact generated-only PDF suffix and unchanged image worker boundary."""
import base64
import hashlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from backend import image_device as im
from tests.test_mithi_assets import Handler


class ImagePdfAssetTests(unittest.TestCase):
    def test_exact_composition_bundle_and_old_editor_bytes(self):
        old=im.WORKER.read_bytes();suffix=im.PDF_SUFFIX.read_bytes()
        self.assertEqual((len(old),hashlib.sha256(old).hexdigest()),(im.WORKER_BYTES,im.WORKER_SHA))
        self.assertEqual((len(suffix),hashlib.sha256(suffix).hexdigest()),(im.PDF_SUFFIX_BYTES,im.PDF_SUFFIX_SHA))
        self.assertIn(im.PDF_URL,(im.ROOT/'web/js/image-pdf-tools.js').read_text())
        self.assertIn('web/image_pdf_worker.js -text',(im.ROOT/'.gitattributes').read_text().splitlines())
        for path,expected in [(im.URL,old),(im.PDF_URL,old+b'\n;\n'+suffix)]:
            for method in ('GET','HEAD'):
                h=Handler(path,method);self.assertTrue(im.handle(h));self.assertEqual(h.status,200)
                self.assertEqual(h.wfile.getvalue(),expected if method=='GET' else b'')
                for policy in ("connect-src 'none'","script-src 'none'","worker-src 'none'"):
                    self.assertIn(policy,h.out['Content-Security-Policy'])
                self.assertEqual(h.out['Cache-Control'],'public, max-age=31536000, immutable')

    def test_fixed_writer_offsets_and_serialized_output_cap(self):
        # Test-only VM access to the private writer, never a production worker
        # message/action. Actual native generated-image semantics are covered
        # by the real browser suite; here isolate the final byte-budget guard.
        stream=io.BytesIO();Image.new("RGB",(40,30),"red").save(stream,"JPEG")
        payload=base64.b64encode(stream.getvalue()).decode()
        script=r"""
const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict');
const ctx={TextEncoder,Uint8Array,ArrayBuffer,DataView,Blob,postMessage(){}};ctx.self=ctx;vm.createContext(ctx);
const source=fs.readFileSync('web/image_pdf_worker.js','utf8');
const anchor='self.onmessage=async event=>{';assert.equal(source.split(anchor).length,2);
vm.runInContext(fs.readFileSync('web/image_device_worker.js','utf8')+'\n;\n'+source.replace(anchor,'self.testOnlyWriter=makePDF;\n'+anchor),ctx);
const bytes=Uint8Array.from(Buffer.from(process.argv[1],'base64'));
const page={bytes:bytes.buffer,w:40,h:30,color:3,pageW:841.89,pageH:595.28,drawW:745.707,drawH:559.28,x:48.092,y:18};
const result=ctx.testOnlyWriter([page,page]),pdf=Buffer.from(result.buffer);
assert.equal(result.objects,8);assert.equal(result.ranges.length,2);
for(const r of result.ranges)assert(Buffer.from(pdf.subarray(r.offset,r.offset+r.length)).equals(Buffer.from(bytes)));
assert.equal(pdf.subarray(result.xref,result.xref+5).toString(),'xref\n');
const xref=pdf.subarray(result.xref).toString().split('\n');
for(let i=1;i<=result.objects;i++){const offset=Number(xref[i+2].slice(0,10));assert.equal(pdf.subarray(offset,offset+String(i).length+7).toString(),i+' 0 obj\n');}
// The internal image stream budget alone fits, but PDF overhead exceeds
// 8 MiB: the writer refuses before allocating/publishing a larger PDF.
const oversized={...page,bytes:new ArrayBuffer(8*1024*1024-50)};
assert.throws(()=>ctx.testOnlyWriter([oversized]),e=>e?.code==='pdf-size');
console.log('Fixed generated-only writer real JPEG offsets and overflow guard passed.');
"""
        result=subprocess.run(['node','-e',script,payload],cwd=im.ROOT,text=True,capture_output=True,timeout=20)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)

    def test_denials_and_each_exact_component_tamper(self):
        for method,path,headers,status in [
            ('POST',im.PDF_URL,{},405),('GET',im.PDF_URL+'?image=secret',{},404),
            ('GET',im.PDF_URL,{'Content-Length':'2'},400),
            ('GET',im.PDF_URL,{'Transfer-Encoding':'chunked'},400),
            ('GET',im.PDF_URL,{'Content-Encoding':'gzip'},400),
            ('GET',im.PDF_URL,{'Origin':'https://untrusted.invalid'},403),
            ('GET',im.PDF_URL,{'Sec-Fetch-Site':'cross-site'},403),('GET',im.PREFIX+'unlisted.js',{},404)]:
            h=Handler(path,method)
            for k,v in headers.items():h.headers[k]=v
            self.assertTrue(im.handle(h));self.assertEqual(h.status,status)
        with tempfile.TemporaryDirectory() as tmp:
            for attr in ('WORKER','PDF_SUFFIX'):
                original=getattr(im,attr);raw=original.read_bytes();changed=Path(tmp)/attr
                changed.write_bytes(bytes([raw[0]^1])+raw[1:])
                with patch.object(im,attr,changed):
                    h=Handler(im.PDF_URL);im.handle(h);self.assertEqual(h.status,503)
                    if attr=='PDF_SUFFIX':
                        old=Handler(im.URL);im.handle(old);self.assertEqual(old.status,200)
