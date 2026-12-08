from io import BytesIO
import unittest

from fastapi import HTTPException
from PIL import Image

from backend.image_validation import validate_image_upload


image_buffer = BytesIO()
Image.new("RGB", (1, 1), color="white").save(image_buffer, format="PNG")
ONE_PIXEL_PNG = image_buffer.getvalue()


class ImageValidationTests(unittest.TestCase):
    def test_accepts_valid_image_bytes_matching_declared_type(self):
        validate_image_upload(ONE_PIXEL_PNG, "image/png", 1024)

    def test_rejects_text_disguised_as_an_image(self):
        with self.assertRaises(HTTPException) as raised:
            validate_image_upload(b"not an image", "image/png", 1024)
        self.assertEqual(raised.exception.status_code, 415)

    def test_rejects_mime_type_that_does_not_match_image_bytes(self):
        with self.assertRaises(HTTPException) as raised:
            validate_image_upload(ONE_PIXEL_PNG, "image/jpeg", 1024)
        self.assertEqual(raised.exception.status_code, 415)

    def test_rejects_uploads_over_the_size_limit(self):
        with self.assertRaises(HTTPException) as raised:
            validate_image_upload(ONE_PIXEL_PNG, "image/png", len(ONE_PIXEL_PNG) - 1)
        self.assertEqual(raised.exception.status_code, 413)
