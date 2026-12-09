"""Tests for Phase (f) demo seed endpoint and idempotency."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings


def test_demo_load_idempotent_and_safe(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Loading demo scenario twice seeds users, creates wallet match, and leaks no secrets."""
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    try:
        first = client.post("/api/demo/load")
        assert first.status_code == 200
        assert first.json()["seeded"] is True
        assert first.json()["matches_created"] >= 1

        second = client.post("/api/demo/load")
        assert second.status_code == 200
        assert second.json()["seeded"] is False

        # Verify demo accounts can sign in and student_a sees the wallet match
        login_a = client.post(
            "/api/auth/login",
            json={"username": "student_a", "password": "StudentA@123"},
        )
        assert login_a.status_code == 200
        tok_a = login_a.json()["access_token"]

        matches = client.get("/api/matches", headers={"Authorization": f"Bearer {tok_a}"})
        assert matches.status_code == 200
        assert len(matches.json()) == 1
        assert matches.json()[0]["total_score"] >= 0.60

        # Public listing never reveals private_details
        pub = client.get("/api/items/public?report_type=found")
        assert pub.status_code == 200
        assert "2024cs09" not in pub.text.lower()
        assert "guitar" not in pub.text.lower()
    finally:
        get_settings.cache_clear()
