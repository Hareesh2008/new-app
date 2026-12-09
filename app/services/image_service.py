"""Secure image upload validation, EXIF stripping, resizing, and controlled retrieval."""

from __future__ import annotations

import io
import json
import uuid
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageOps, UnidentifiedImageError

from app.agents.image_agent import ImageAgent
from app.core.config import ALLOWED_IMAGE_EXTENSIONS, ALLOWED_IMAGE_FORMATS, get_settings

_FORMAT_TO_EXT: dict[str, str] = {
    "JPEG": ".jpg",
    "PNG": ".png",
    "WEBP": ".webp",
}


async def validate_and_store_image(
    upload: UploadFile,
    image_agent: ImageAgent | None = None,
) -> tuple[str, str]:
    """Validate an uploaded image, strip EXIF, resize, cache features, and save outside static."""
    settings = get_settings()
    orig_name = (upload.filename or "").lower()
    ext = Path(orig_name).suffix
    if ext and ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file extension. Allowed types: JPEG, PNG, WEBP.",
        )

    raw_bytes = await upload.read(settings.max_upload_bytes + 1)
    if len(raw_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image file is empty.",
        )
    if len(raw_bytes) > settings.max_upload_bytes:
        max_mb = settings.max_upload_bytes // (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Image exceeds maximum allowed size of {max_mb} MB.",
        )

    try:
        with Image.open(io.BytesIO(raw_bytes)) as probe:
            detected_format = (probe.format or "").upper()
            probe.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image file content.",
        ) from exc

    if detected_format not in ALLOWED_IMAGE_FORMATS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported image format. Allowed formats: JPEG, PNG, WEBP.",
        )

    # Re-encode cleanly to strip EXIF/metadata and enforce bounded dimensions.
    clean_buffer = io.BytesIO()
    with Image.open(io.BytesIO(raw_bytes)) as opened:
        cleaned = ImageOps.exif_transpose(opened).convert("RGB")
        cleaned.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
        cleaned.save(clean_buffer, format=detected_format, quality=88)

    clean_bytes = clean_buffer.getvalue()
    agent = image_agent or ImageAgent()
    features = agent.extract_features(clean_bytes)
    features_json = json.dumps(features)

    settings.upload_path.mkdir(parents=True, exist_ok=True)
    safe_filename = f"{uuid.uuid4().hex}{_FORMAT_TO_EXT[detected_format]}"
    target_path = (settings.upload_path / safe_filename).resolve()
    if target_path.parent != settings.upload_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid upload target path.",
        )
    target_path.write_bytes(clean_bytes)
    return safe_filename, features_json


def resolve_stored_image_path(filename: str) -> Path:
    """Safely resolve a stored upload filename without allowing path traversal."""
    settings = get_settings()
    safe_name = Path(filename).name
    if safe_name != filename:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid image reference.",
        )
    resolved = (settings.upload_path / safe_name).resolve()
    if resolved.parent != settings.upload_path or not resolved.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Item image not found.",
        )
    return resolved
