"""只使用内存里生成的测试图片。"""
import base64
from io import BytesIO
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from PIL import Image

from app.server.upload import image_url


def encode(image, fmt, **options):
    data = BytesIO()
    image.save(data, fmt, **options)
    return data.getvalue()


class UploadTest(unittest.TestCase):
    def process(self, data):
        prefix, encoded = image_url(data).split(",", 1)
        self.assertEqual(prefix, "data:image/jpeg;base64")
        result = Image.open(BytesIO(base64.b64decode(encoded)))
        result.load()
        self.assertEqual(result.format, "JPEG")
        return result

    def test_orient_before_removing_gps_and_metadata(self):
        exif = Image.Exif()
        exif[274] = 6
        exif[34853] = {1: "N", 2: (1.0, 2.0, 3.0)}
        image = Image.new("RGB", (80, 40), "black")
        image.paste("white", (0, 0, 40, 40))
        data = encode(image, "JPEG", exif=exif, comment=b"private", icc_profile=b"profile")
        with Image.open(BytesIO(data)) as original:
            self.assertEqual(original.getexif().get_ifd(34853)[1], "N")
        result = self.process(data)
        self.assertEqual(result.size, (40, 80))
        self.assertGreater(result.getpixel((20, 10))[0], 245)
        self.assertFalse(result.getexif())
        self.assertTrue({"exif", "icc_profile", "comment"}.isdisjoint(result.info))

    def test_resize_large_image(self):
        data = encode(Image.new("RGB", (4000, 3000)), "JPEG")
        self.assertEqual(self.process(data).size, (1280, 960))

    def test_transparency_on_white_without_enlarging(self):
        for fmt in ("PNG", "WEBP"):
            with self.subTest(fmt=fmt):
                data = encode(Image.new("RGBA", (12, 24), (0, 0, 0, 0)), fmt)
                result = self.process(data)
                self.assertEqual(result.size, (12, 24))
                self.assertEqual(result.getpixel((0, 0)), (255, 255, 255))

    def test_pixel_limit_before_decode(self):
        data = encode(Image.new("RGB", (20, 20)), "PNG")
        with patch("app.server.upload.MAX_PIXELS", 399), patch.object(
                Image.Image, "load", side_effect=AssertionError), self.assertRaises(HTTPException) as error:
            image_url(data)
        self.assertEqual((error.exception.status_code, error.exception.detail), (415, "图片尺寸过大"))
