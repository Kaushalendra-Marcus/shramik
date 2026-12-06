"""Upload validation: allowlist, magic bytes, image re-encoding and hashing."""

from __future__ import annotations

import hashlib
import io
import logging
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ValidatedUpload:
    data: bytes
    suffix: str
    mime_type: str
    sha256: str
    scan_status: str
    reencoded: bool


def _detect(raw: bytes) -> tuple[str, str] | None:
    if raw.startswith(b"%PDF-"):
        return ".pdf", "application/pdf"
    if raw.startswith(b"\xff\xd8\xff"):
        return ".jpg", "image/jpeg"
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "image/png"
    if raw.startswith(b"RIFF") and raw[8:12] == b"WEBP":
        return ".webp", "image/webp"
    if raw.startswith((b"II*\x00", b"MM\x00*")):
        return ".tif", "image/tiff"
    return None


def _reencode_image(raw: bytes, detected_suffix: str) -> tuple[bytes, str, str]:
    try:
        image = Image.open(io.BytesIO(raw))
        image.verify()
        image = Image.open(io.BytesIO(raw))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=415, detail="invalid image file") from exc
    if image.width * image.height > 40_000_000:
        raise HTTPException(status_code=413, detail="image dimensions are too large")
    image.thumbnail((3200, 3200))
    output = io.BytesIO()
    if detected_suffix in {".jpg", ".tif"}:
        image.convert("RGB").save(output, format="JPEG", quality=88, optimize=True)
        return output.getvalue(), ".jpg", "image/jpeg"
    if detected_suffix == ".webp":
        image.convert("RGB").save(output, format="WEBP", quality=88, method=4)
        return output.getvalue(), ".webp", "image/webp"
    image.save(output, format="PNG", optimize=True)
    return output.getvalue(), ".png", "image/png"


def validate_upload(filename: str | None, content_type: str | None, raw: bytes) -> ValidatedUpload:
    if not raw:
        raise HTTPException(status_code=400, detail="empty file")
    detected = _detect(raw)
    if detected is None:
        suffix = Path(filename or "").suffix.lower()
        raise HTTPException(
            status_code=415,
            detail=f"unsupported file type{suffix or ''}; upload a PDF, JPEG, PNG or WebP file",
        )
    suffix, mime_type = detected
    reencoded = False
    data = raw
    if mime_type.startswith("image/"):
        data, suffix, mime_type = _reencode_image(raw, suffix)
        reencoded = True
    elif mime_type == "application/pdf":
        if len(raw) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="PDF is too large")
    digest = hashlib.sha256(data).hexdigest()
    return ValidatedUpload(
        data=data,
        suffix=suffix,
        mime_type=mime_type,
        sha256=digest,
        scan_status="not_configured",
        reencoded=reencoded,
    )
