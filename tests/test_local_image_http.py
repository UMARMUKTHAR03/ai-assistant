"""Actual authenticated conversion upload/download; no model provider."""
import io
import os
import unittest
from unittest.mock import patch
from PIL import Image
from backend import local_image_http as api,deepseek_byok as bounds
from tests import test_unified_provider_keys as base
from tests import test_public_personal_byok as public

def image_bytes():
    out=io.BytesIO();Image.new("RGBA",(64,32),(255,0,40,128)).save(out,format="PNG");return out.getvalue()

def headers(target="webp"):
    return {"Content-Type":"application/octet-stream","X-Oxygen-Image-Consent":"1",
        "X-Oxygen-Image-Target":target,"X-Oxygen-Image-Width":"16","X-Oxygen-Image-Height":"16"}

class ImagePrivate(unittest.TestCase):
    setUp=base.UnifiedHTTP.setUp
    client=base.UnifiedHTTP.client
    signup=base.UnifiedHTTP.signup
    configure=base.UnifiedHTTP.configure
    setup_pilot=base.UnifiedHTTP.setup_pilot
    def exercise(self,hosted):
        self.configure(hosted)
        with patch.object(bounds,"_client") as upstream,patch.object(self.accounts,"allow",return_value=True):
            if hosted:
                r=self.b.post("/api/image/convert",headers=headers(),content=image_bytes());self.assertEqual(r.status_code,403)
            for target,fmt in (("png","PNG"),("jpeg","JPEG"),("webp","WEBP")):
                r=self.a.post("/api/image/convert",headers=headers(target),content=image_bytes())
                self.assertEqual(r.status_code,200,r.text if r.status_code!=200 else "")
                self.assertEqual(r.headers["cache-control"],"no-store")
                self.assertTrue(r.headers["content-disposition"].startswith('attachment; filename="converted-image.'))
                with Image.open(io.BytesIO(r.content)) as out:
                    self.assertEqual(out.format,fmt);self.assertEqual(out.size,(16,8))
            r=self.a.post("/api/image/convert",headers={**headers(),"X-Oxygen-Image-Consent":"0"},content=image_bytes())
            self.assertEqual(r.status_code,400)
            r=self.a.post("/api/image/convert",headers={**headers(),"X-Oxygen-Image-Target":"http://bad.example"},content=image_bytes())
            self.assertEqual(r.status_code,400)
            r=self.a.post("/api/image/convert",headers={**headers(),"X-Oxygen-Image-Width":"9999"},content=image_bytes())
            self.assertEqual(r.status_code,400)
            r=self.a.post("/api/image/convert",headers=headers(),content=b"not an image")
            self.assertEqual(r.status_code,400)
            with patch.object(api.image,"convert_image") as convert:
                self.assertTrue(api.UPLOAD_SLOT.acquire(False))
                try:self.assertEqual(self.a.post("/api/image/convert",headers=headers(),content=image_bytes()).status_code,429)
                finally:api.UPLOAD_SLOT.release()
                convert.assert_not_called()
            upstream.assert_not_called()
        self.assertEqual(self.a.get("/api/space/files").json().get("files"),[])
    def test_local_conversion_download(self):self.exercise(False)
    def test_owner_conversion_download(self):self.exercise(True)

class ImagePublic(unittest.TestCase):
    setUp=public.PublicHTTP.setUp
    client=public.PublicHTTP.client
    signup=public.PublicHTTP.signup
    setup_pilot=public.PublicHTTP.setup_pilot
    configure=public.PublicHTTP.configure
    def test_reviewed_gate_default_off_two_accounts(self):
        self.configure()
        with patch.dict(os.environ,{"CHATTPG_PUBLIC_LOCAL_IMAGE_TOOLS_REVIEWED":"0"}),patch.object(api.image,"convert_image") as convert:
            self.assertIn('"publicLocalImageTools": false',self.a.get("/account.js").text)
            self.assertEqual(self.a.post("/api/image/convert",headers=headers(),content=image_bytes()).status_code,403)
            convert.assert_not_called()
        with patch.dict(os.environ,{"CHATTPG_PUBLIC_LOCAL_IMAGE_TOOLS_REVIEWED":"1"}):
            for c in (self.a,self.b):
                self.assertIn('"publicLocalImageTools": true',c.get("/account.js").text)
                self.assertEqual(c.post("/api/image/convert",headers=headers(),content=image_bytes()).status_code,200)
            self.server.hosted_verified_text_api.public_personal=False
            self.assertEqual(self.a.post("/api/image/convert",headers=headers(),content=image_bytes()).status_code,403)
if __name__=="__main__":unittest.main()
