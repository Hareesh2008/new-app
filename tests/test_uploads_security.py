"""API tests for upload validation, EXIF stripping, path safety, and image access control."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.item import ItemReport
from app.services.image_service import resolve_stored_image_path


def _jpeg_with_exif_bytes(size: tuple[int, int] = (120, 90)) -> bytes:
    img = Image.new("RGB", size, (22, 22, 26))
    exif = Image.Exif()
    exif[271] = "FakeCameraMake"
    exif[272] = "SecretGPSModel"
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    return buf.getvalue()


def _register_and_get_token(client: TestClient, username: str) -> str:
    resp = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": f"{username}@campus.edu",
            "full_name": username.title(),
            "password": "StrongPassword1!",
        },
    )
    assert resp.status_code == 201
    return resp.json()["access_token"]


def test_upload_rejects_non_image_and_oversized_file(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Non-image files and files larger than max_upload_bytes are rejected."""
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "2048")
    get_settings.cache_clear()
    try:
        token = _register_and_get_token(client, "uploader1")
        headers = {"Authorization": f"Bearer {token}"}

        # 1. Fake jpg containing plain text -> 400
        bad_resp = client.post(
            "/api/items",
            headers=headers,
            data={
                "report_type": "found",
                "name": "Black wallet",
                "category": "wallet",
                "description": "Black wallet found at library",
                "colour": "black",
                "brand": "Fossil",
                "location": "library",
                "event_time": "2026-12-09T10:00:00Z",
                "contact_preference": "library desk",
            },
            files={"photo": ("evil.jpg", b"not-a-real-image", "image/jpeg")},
        )
        assert bad_resp.status_code == 400

        # 2. Disallowed extension (.txt) -> 400
        ext_resp = client.post(
            "/api/items",
            headers=headers,
            data={
                "report_type": "found",
                "name": "Black wallet",
                "category": "wallet",
                "description": "Black wallet found at library",
                "colour": "black",
                "brand": "Fossil",
                "location": "library",
                "event_time": "2026-12-09T10:00:00Z",
                "contact_preference": "library desk",
            },
            files={"photo": ("notes.txt", b"hello", "text/plain")},
        )
        assert ext_resp.status_code == 400

        # 3. Oversized valid PNG (> 2048 bytes) -> 413
        big_img = Image.new("RGB", (600, 600))
        # Add noise so compressed PNG exceeds 2048 bytes
        big_img.putdata([(i % 255, (i * 3) % 255, (i * 7) % 255) for i in range(600 * 600)])
        buf = io.BytesIO()
        big_img.save(buf, format="PNG")
        assert len(buf.getvalue()) > 2048

        big_resp = client.post(
            "/api/items",
            headers=headers,
            data={
                "report_type": "found",
                "name": "Black wallet",
                "category": "wallet",
                "description": "Black wallet found at library",
                "colour": "black",
                "brand": "Fossil",
                "location": "library",
                "event_time": "2026-12-09T10:00:00Z",
                "contact_preference": "library desk",
            },
            files={"photo": ("big.png", buf.getvalue(), "image/png")},
        )
        assert big_resp.status_code == 413
    finally:
        get_settings.cache_clear()


def test_upload_strips_exif_caches_features_and_enforces_access(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Valid JPEG is re-encoded without EXIF, cached, and served securely."""
    upload_dir = tmp_path / "uploads"
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    get_settings.cache_clear()
    try:
        tok_a = _register_and_get_token(client, "owner_a")
        tok_b = _register_and_get_token(client, "other_b")

        resp = client.post(
            "/api/items",
            headers={"Authorization": f"Bearer {tok_a}"},
            data={
                "report_type": "lost",
                "name": "Black leather wallet",
                "category": "wallet",
                "description": "Lost near main library counter",
                "colour": "black",
                "brand": "Fossil",
                "location": "library",
                "event_time": "2026-12-09T10:00:00Z",
                "contact_preference": "owner_a@campus.edu",
            },
            files={"photo": ("wallet.jpg", _jpeg_with_exif_bytes(), "image/jpeg")},
        )
        assert resp.status_code == 201
        item_id = resp.json()["id"]

        item = db_session.scalar(select(ItemReport).where(ItemReport.id == item_id))
        assert item is not None and item.image_filename is not None
        assert item.image_filename != "wallet.jpg"
        assert item.image_features_json is not None

        # Verify EXIF metadata was stripped on disk
        stored_path = upload_dir / item.image_filename
        with Image.open(stored_path) as saved_img:
            assert len(saved_img.getexif()) == 0

        # Other student cannot fetch private lost item photo
        client.cookies.clear()
        forbidden = client.get(
            f"/api/items/{item_id}/image",
            headers={"Authorization": f"Bearer {tok_b}"},
        )
        assert forbidden.status_code == 403

        # Owner can fetch image
        ok_img = client.get(
            f"/api/items/{item_id}/image",
            headers={"Authorization": f"Bearer {tok_a}"},
        )
        assert ok_img.status_code == 200
        assert ok_img.headers["X-Content-Type-Options"] == "nosniff"

        # Path traversal blocked
        with pytest.raises(HTTPException) as exc:
            resolve_stored_image_path("../secret.jpg")
        assert exc.value.status_code == 400
    finally:
        get_settings.cache_clear()
