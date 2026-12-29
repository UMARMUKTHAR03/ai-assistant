import io
import unittest
from unittest.mock import patch

from PIL import Image, PngImagePlugin
from backend import local_image_tools as tools


def raster(fmt="PNG", size=(400, 200), **kwargs):
    out = io.BytesIO()
    mode = "RGB" if fmt == "JPEG" else "RGBA"
    Image.new(mode, size, (20, 100, 40) if mode=="RGB" else (20, 100, 40, 0)).save(out, format=fmt, **kwargs)
    return out.getvalue()


class ImageToolsTests(unittest.TestCase):
    def test_all_six_cross_format_paths_and_aspect(self):
        for source in ("PNG", "JPEG", "WEBP"):
            for dest, fmt in (("png", "PNG"), ("jpeg", "JPEG"), ("webp", "WEBP")):
                name, mime, data = tools.convert_image(raster(source), target=dest, max_width=100, max_height=100)
                with Image.open(io.BytesIO(data)) as im:
                    self.assertEqual((im.format, im.size, mime), (fmt, (100, 50), "image/"+dest))
                    self.assertTrue(name.startswith("converted-image."))
                    if fmt=="JPEG" and source != "JPEG":
                        self.assertTrue(all(c >= 247 for c in im.getpixel((0, 0))))

    def test_no_upscale_exif_orientation_and_no_metadata(self):
        exif = Image.Exif(); exif[274]=6; exif[270]="sensitive fixture"
        raw = raster("JPEG", (30, 10), exif=exif)
        _,_,data = tools.convert_image(raw,target="png")
        with Image.open(io.BytesIO(data)) as im:
            self.assertEqual(im.size,(10,30))
            self.assertFalse(im.getexif())
        self.assertNotIn(b"sensitive fixture",data)

    def test_compressed_png_metadata_removed_before_decode(self):
        info = PngImagePlugin.PngInfo()
        info.add_text("note","secret",zip=True)
        _,_,data=tools.convert_image(raster(pnginfo=info),target="png")
        self.assertNotIn(b"zTXt",data)
        self.assertNotIn(b"secret",data)

    def test_reject_other_formats_corruption_trailing_and_multiframe(self):
        gif=io.BytesIO(); Image.new("RGB",(2,2)).save(gif,"GIF")
        apng=io.BytesIO(); Image.new("RGBA",(2,2),"red").save(apng,"PNG",save_all=True,append_images=[Image.new("RGBA",(2,2),"blue")])
        webp=io.BytesIO(); Image.new("RGBA",(2,2),"red").save(webp,"WEBP",save_all=True,append_images=[Image.new("RGBA",(2,2),"blue")])
        for raw in (gif.getvalue(),apng.getvalue(),webp.getvalue(),raster()[:-1],raster()+b"x",raster("WEBP")+b"x",b"not image"):
            with self.subTest(raw=raw[:16]), self.assertRaises(tools.ImageToolError):
                tools.convert_image(raw,target="png")

    def test_limits_and_cancellation(self):
        for kwargs in ({"target":"gif"}, {"target":[]}, {"target":"png","max_width":False}, {"target":"png","max_height":2049}):
            with self.assertRaises(tools.ImageToolError):
                tools.convert_image(raster(),**kwargs)
        with patch.object(tools,"MAX_INPUT_BYTES",16),self.assertRaises(tools.ImageToolError):
            tools.convert_image(raster(),target="png")
        with patch.object(tools,"MAX_PIXELS",100),self.assertRaises(tools.ImageToolError):
            tools.convert_image(raster(),target="png")
        with patch.object(tools,"MAX_OUTPUT_BYTES",16),self.assertRaises(tools.ImageToolError):
            tools.convert_image(raster(),target="png")
        with self.assertRaises(tools.ImageToolError):
            tools.convert_image(raster(),target="png",cancelled=lambda:True)
        self.assertTrue(tools.SLOT.acquire(blocking=False))
        try:
            with self.assertRaises(tools.ImageToolError):
                tools.convert_image(raster(),target="png")
        finally:
            tools.SLOT.release()


if __name__=="__main__":
    unittest.main()
