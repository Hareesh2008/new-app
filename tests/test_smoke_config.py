"""Smoke tests for Phase (a) configuration and FastAPI app skeleton."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import CAMPUS_LOCATIONS, ITEM_CATEGORIES, Settings
from app.main import create_app


def test_health_endpoint_and_security_headers() -> None:
    """Health check returns 200 OK with security headers."""
    client = TestClient(create_app())
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_settings_weights_validation() -> None:
    """Matching weights must sum to 1.0."""
    settings = Settings()
    assert abs(sum(settings.matching_weights.values()) - 1.0) < 1e-6
    assert "library" in CAMPUS_LOCATIONS
    assert "wallet" in ITEM_CATEGORIES

    with pytest.raises(ValidationError):
        Settings(weight_image=0.9)
