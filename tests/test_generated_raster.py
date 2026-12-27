"""Synthetic PNG/JPEG fixtures only. No real inference, keys, or provider calls."""
import base64
import io
import json
import os
import struct
import unittest
import zlib
from PIL import Image, PngImagePlugin
from unittest.mock import patch
from backend.generated_raster import normalized_png, parse_provider_image, RasterRejected
from backend.files_gen import build_generated_image, FileGenerationBlocked


def fixture(fmt="PNG",size=(8,5),mode="RGB",metadata=False):
    buf=io.BytesIO()
    color=(37,71,103,44) if mode=="RGBA" else (37,71,103)
    image=Image.new(mode,size,color=color)
    options={}
    if metadata and fmt=="PNG":
        info=PngImagePlugin.PngInfo()
        info.add_text("Synthetic-private-metadata","fixture")
        options["pnginfo"]=info
    image.save(buf,format=fmt,**options)
    return buf.getvalue()


def envelope(raw,provider="openai",**extra):
    key,field=("data","b64_json") if provider=="openai" else ("predictions","bytesBase64Encoded")
    return json.dumps({key:[{field:base64.b64encode(raw).decode(),**extra}]}).encode()


class RasterTests(unittest.TestCase):
    def test_real_small_rasters_normalize_and_strip_payload_metadata(self):
        for provider in ("openai","gemini"):
            for fmt in ("PNG","JPEG"):
                with self.subTest(provider=provider,fmt=fmt):
                    out=parse_provider_image(envelope(fixture(fmt,metadata=True)+b"ignored-trailing-data",provider),provider)
                    self.assertTrue(out.startswith(b"\x89PNG"))
                    self.assertNotIn(b"Synthetic-private-metadata",out)
                    self.assertNotIn(b"ignored-trailing-data",out)
                    with Image.open(io.BytesIO(out)) as image:
                        image.load()
                        self.assertEqual((image.format,image.size),("PNG",(8,5)))
                        self.assertFalse(image.info)
        with Image.open(io.BytesIO(parse_provider_image(envelope(fixture(mode="RGBA")),"openai"))) as im:
            self.assertEqual(im.getpixel((0,0)),(37,71,103,44))

    def test_wrong_envelope_invalid_base64_wrong_type_and_duplicate_fields(self):
        cases=[
            b'{"data":[{"b64_json":"!!!"}]}',b'{"data":[{"b64_json":"UE5H"}]}',
            b'{"data":[{"b64_json":12}]}',b'{"data":[{"url":"https://private.invalid"}]}',
            b'{"data":[{},{}]}',b'{"data":[]}',b'{"error":"synthetic-private-error"}',
            b'{"data":[],"data":[]}',b'{"data":[{"b64_json":"UE5H","b64_json":"UE5H"}]}',
            envelope(fixture("JPEG"),mimeType="image/png"),envelope(fixture(),mimeType="image/svg+xml"),
            envelope(b"<svg xmlns='http://www.w3.org/2000/svg'/>"),
        ]
        for body in cases:
            with self.subTest(body=body[:55]):
                with self.assertRaises(RasterRejected) as e:
                    parse_provider_image(body,"openai")
                self.assertNotIn("synthetic-private-error",str(e.exception))

    def test_dimensions_animation_corruption_and_size_caps(self):
        def chunk(kind,data):
            return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data))
        # Tiny on-wire fixture declares huge dimensions; no large allocation.
        header=struct.pack(">IIBBBBB",100000,100000,8,2,0,0,0)
        bomb=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",header)+chunk(b"IDAT",b"")+chunk(b"IEND",b"")
        animated=io.BytesIO()
        first=Image.new("RGB",(8,5),"red")
        first.save(animated,format="PNG",save_all=True,append_images=[Image.new("RGB",(8,5),"green")],duration=100)
        for raw in (bomb,fixture(size=(2049,1)),fixture()[:35],animated.getvalue()):
            with self.subTest(length=len(raw)),self.assertRaises(RasterRejected):
                normalized_png(raw)
        with patch("backend.generated_raster.MAX_RASTER_BYTES",32),self.assertRaises(RasterRejected):
            normalized_png(fixture())
        with patch("backend.generated_raster.MAX_JSON_BYTES",32),self.assertRaises(RasterRejected):
            parse_provider_image(envelope(fixture()),"openai")
        with patch("backend.generated_raster.MAX_B64_BYTES",32),self.assertRaises(RasterRejected):
            parse_provider_image(envelope(fixture()),"openai")

    def test_cancel_before_and_after_decode_no_output(self):
        raw=fixture()
        with self.assertRaisesRegex(RasterRejected,"cancelled"):
            parse_provider_image(envelope(raw),"openai",cancelled=lambda:True)
        calls=iter([False,False,False,False,True])
        with self.assertRaisesRegex(RasterRejected,"cancelled"):
            parse_provider_image(envelope(raw),"openai",cancelled=lambda:next(calls,True))

    def test_retired_cloud_routes_never_send_keys_or_fallback(self):
        cfg={"provider":"openai","openai_api_key":"synthetic-only","gemini_api_key":"synthetic-other",
             "openai_base_url":"https://not-official.invalid"}
        with patch.dict(os.environ,{"BOT_HOSTED":"0","OXYGEN_LOCAL_IMAGES":"off"}),patch("httpx.Client.send",side_effect=AssertionError("no provider call")) as network:
            for provider in ("openai","gemini","ollama"):
                with self.assertRaisesRegex(FileGenerationBlocked,"retired") as e:
                    build_generated_image("Generate an image of a hill.",{**cfg,"provider":provider})
                self.assertNotIn("synthetic",str(e.exception))
            with self.assertRaisesRegex(FileGenerationBlocked,"retired"):
                build_generated_image("Generate a poster with OpenAI.",cfg)
            with patch.dict(os.environ,{"BOT_HOSTED":"1","OPENAI_API_KEY":"synthetic-only","GEMINI_API_KEY":"synthetic-other"}):
                with self.assertRaisesRegex(FileGenerationBlocked,"retired"):
                    build_generated_image("Generate an image of a hill.",cfg)
            name,mime,raw,note=build_generated_image("Create an offline text poster about hills",cfg)
            self.assertEqual(mime,"image/png")
            self.assertIn("not an AI-generated scene",note)
            with Image.open(io.BytesIO(raw)) as im:
                self.assertEqual(im.format,"PNG")
            with self.assertRaisesRegex(FileGenerationBlocked,"cancelled"):
                build_generated_image("Create an offline text poster",cfg,cancelled=lambda:True)
            network.assert_not_called()
