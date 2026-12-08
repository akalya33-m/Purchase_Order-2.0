"""Validate uploaded image bytes before OCR processing."""

import warnings
from io import BytesIO
from typing import Optional

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

MAX_IMAGE_PIXELS = 40_000_000
IMAGE_MIME_TYPES = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


def validate_image_upload(
    contents: bytes,
    content_type: Optional[str],
    max_bytes: int,
) -> None:
    """Reject oversized, malformed, unsupported, or MIME-mismatched uploads."""
    if not contents:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(contents) > max_bytes:
        raise HTTPException(status_code=413, detail="Image exceeds the upload size limit.")
    if content_type and content_type.lower() not in set(IMAGE_MIME_TYPES.values()):
        raise HTTPException(status_code=415, detail="Only JPEG, PNG, or WebP images are supported.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(contents)) as image:
                expected_mime_type = IMAGE_MIME_TYPES.get(image.format or "")
                if expected_mime_type is None:
                    raise HTTPException(
                        status_code=415,
                        detail="Only JPEG, PNG, or WebP images are supported.",
                    )
                if content_type and content_type.lower() != expected_mime_type:
                    raise HTTPException(
                        status_code=415,
                        detail="Uploaded file content does not match its image type.",
                    )
                if image.width * image.height > MAX_IMAGE_PIXELS:
                    raise HTTPException(status_code=413, detail="Image dimensions are too large.")
                image.verify()
    except HTTPException:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        SyntaxError,
        UnidentifiedImageError,
        ValueError,
    ):
        raise HTTPException(status_code=415, detail="Uploaded file is not a valid supported image.")
