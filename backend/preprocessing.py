"""Image variants used to improve invoice OCR on low-quality scans."""

from pathlib import Path
from typing import Any, List, Tuple

import cv2


def prepare_ocr_variants(image_path: str) -> List[Tuple[str, Any]]:
    """Create contrast-enhanced and thresholded image variants for OCR retries."""
    image = cv2.imread(str(Path(image_path)), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Unable to read image at {image_path}")

    height, width = image.shape[:2]
    max_dimension = max(height, width)
    scale = min(2.0, 1600.0 / max_dimension) if max_dimension else 1.0
    if scale != 1.0:
        interpolation = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
        image = cv2.resize(
            image,
            None,
            fx=scale,
            fy=scale,
            interpolation=interpolation,
        )

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    enhanced = cv2.createCLAHE(
        clipLimit=2.0,
        tileGridSize=(8, 8),
    ).apply(gray)
    thresholded = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        10,
    )

    return [
        ("enhanced", cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)),
        ("thresholded", cv2.cvtColor(thresholded, cv2.COLOR_GRAY2BGR)),
    ]
