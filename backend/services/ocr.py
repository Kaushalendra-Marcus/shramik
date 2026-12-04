"""Optional OCR for uploaded documents.

Tesseract is a nice-to-have; the upload flow works without it and simply stores
the file for staff verification.
"""

from __future__ import annotations

import logging
from pathlib import Path

from backend.config import TESSERACT_CMD

logger = logging.getLogger(__name__)


def extract_text(path: Path, content_type: str | None) -> str | None:
    if not content_type or not content_type.startswith("image/"):
        return None
    try:
        import pytesseract
        from PIL import Image

        if TESSERACT_CMD:
            pytesseract.pytesseract.tesseract_cmd = TESSERACT_CMD
        with Image.open(path) as image:
            text = pytesseract.image_to_string(image, lang="hin+eng")
        cleaned = " ".join(text.split())
        return cleaned[:4000] or None
    except Exception as exc:  # pragma: no cover - depends on host binaries
        logger.info("OCR unavailable for %s: %s", path.name, exc)
        return None
