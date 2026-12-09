"""Tests for Phase 2 features: Detective Bot, filters, context matching, expiry, admin & abuse."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.matching_agent import MatchingAgent
from app.core.config import get_settings
from app.core.security import hash_password
from app.models import ItemReport, User
from app.services.gemini_client import GeminiClient
from app.services.maintenance_service import run_expiry_and_reminders


def _register_and_login(client: TestClient, username: str) -> str:
    reg = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": f"{username}@campus.edu",
            "full_name": username,
            "password": "StrongPassword1!",
        },
    )
    assert reg.status_code == 201
    return reg.json()["access_token"]


def test_detective_bot_local_and_mocked_gemini(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Detective Bot parses natural language into prefill fields in local and AI modes."""
    client.post("/api/demo/load")
    tok = _register_and_login(client, "bot_user")
    hdr = {"Authorization": f"Bearer {tok}"}

    local_resp = client.post(
        "/api/chat/detective",
        headers=hdr,
        json={"message": "I lost my black Boat earphones near the canteen yesterday evening"},
    )
    assert local_resp.status_code == 200
    data = local_resp.json()
    assert data["mode_label"] == "Local mode"
    assert data["prefill"]["category"] == "electronics"
    assert data["prefill"]["colour"] == "black"
    assert data["prefill"]["brand"] == "Boat"
    assert data["prefill"]["location"] == "canteen"

    # Mock Gemini chat response
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    get_settings.cache_clear()
    GeminiClient.clear_cache()

    class _MockChatClient:
        def __init__(self, **_kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def post(self, *_args, **_kwargs):
            return SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: {
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {
                                        "text": json.dumps(
                                            {
                                                "category": "wallet",
                                                "colour": "black",
                                                "brand": "Fossil",
                                                "location": "library",
                                                "time_hint": "yesterday",
                                                "item_name": "Black Fossil wallet",
                                                "reply": "Extracted wallet near library.",
                                            }
                                        )
                                    }
                                ]
                            }
                        }
                    ]
                },
            )

    monkeypatch.setattr(httpx, "Client", _MockChatClient)
    ai_resp = client.post(
        "/api/chat/detective",
        headers=hdr,
        json={"message": "Lost my dark wallet near library"},
    )
    assert ai_resp.status_code == 200
    ai_data = ai_resp.json()
    assert ai_data["mode_label"] == "AI-enhanced"
    assert ai_data["prefill"]["category"] == "wallet"
    assert len(ai_data["candidate_matches"]) >= 1


def test_dashboard_match_search_and_filters(client: TestClient) -> None:
    """Dashboard /api/matches filters by keyword, category, colour, location, status, and sorts."""
    client.post("/api/demo/load")
    login = client.post(
        "/api/auth/login",
        json={"username": "student_a", "password": "StudentA@123"},
    )
    assert login.status_code == 200
    tok = login.json()["access_token"]
    hdr = {"Authorization": f"Bearer {tok}"}

    all_m = client.get("/api/matches?sort_by=score", headers=hdr)
    assert all_m.status_code == 200
    assert len(all_m.json()) == 1
    match_id = all_m.json()[0]["id"]

    filtered = client.get(
        "/api/matches?keyword=Fossil&category=wallet&colour=black&location=library&status=POSSIBLE",
        headers=hdr,
    )
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1

    miss = client.get("/api/matches?colour=neon_green", headers=hdr)
    assert miss.status_code == 200
    assert miss.json() == []

    detail = client.get(f"/api/matches/{match_id}", headers=hdr)
    assert detail.status_code == 200
    assert detail.json()["suggested_pickup_point"] == "Main Library Security Desk"


def test_context_aware_boost_duplicate_warning_and_prefs(client: TestClient) -> None:
    """Context boost applies on same building; duplicate report triggers warning; prefs work."""
    saturday = datetime(2026, 12, 12, 14, 0, tzinfo=UTC)
    matcher = MatchingAgent(context_aware=True)
    pair = matcher.score_pair(
        {
            "id": 1,
            "name": "Black leather wallet",
            "category": "wallet",
            "description": "Black wallet",
            "colour": "black",
            "brand": "Fossil",
            "location": "library",
            "event_time": saturday,
            "image_features": None,
        },
        {
            "id": 2,
            "name": "Black leather wallet",
            "category": "wallet",
            "description": "Black wallet",
            "colour": "black",
            "brand": "Fossil",
            "location": "library",
            "event_time": saturday + timedelta(hours=24),
            "image_features": None,
        },
    )
    reasons_text = " ".join(r["reason"] for r in pair["reasons"])
    assert "Same-building" in reasons_text
    assert "Weekend" in reasons_text

    tok = _register_and_login(client, "dup_user")
    hdr = {"Authorization": f"Bearer {tok}"}
    form_data = {
        "report_type": "lost",
        "name": "Silver laptop charger",
        "category": "electronics",
        "description": "USB-C silver charger lost near labs",
        "colour": "silver",
        "brand": "",
        "location": "labs",
        "event_time": "2026-12-09T10:00:00Z",
        "contact_preference": "dup_user@campus.edu",
    }
    first = client.post("/api/items", headers=hdr, data=form_data)
    assert first.status_code == 201
    assert first.json()["duplicate_warning"] is None
    assert len(first.json()["context_hints"]) >= 1

    second = client.post("/api/items", headers=hdr, data=form_data)
    assert second.status_code == 201
    assert second.json()["duplicate_warning"] is not None

    prefs = client.put(
        "/api/notifications/preferences",
        headers=hdr,
        json={"notify_in_app": False, "notify_email": True},
    )
    assert prefs.status_code == 200
    assert prefs.json()["notify_in_app"] is False


def test_expiry_reminders_admin_stats_csv_and_abuse(
    client: TestClient,
    db_session: Session,
) -> None:
    """Old reports trigger reminders/expiry flags; admin stats, CSV export & abuse reports work."""
    client.post("/api/demo/load")
    admin_login = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "AdminPass@123"},
    )
    tok_admin = admin_login.json()["access_token"]
    hdr_admin = {"Authorization": f"Bearer {tok_admin}"}

    stu_a = db_session.scalar(select(User).where(User.username == "student_a"))
    stu_b = db_session.scalar(select(User).where(User.username == "student_b"))
    assert stu_a is not None and stu_b is not None

    old_time = datetime.now(UTC) - timedelta(days=40)
    old_lost = ItemReport(
        reporter_id=stu_a.id,
        report_type="lost",
        name="Old textbook",
        category="book",
        description="Calculus textbook left in auditorium",
        colour="blue",
        brand="",
        location="auditorium",
        event_time=old_time,
        contact_preference="student_a@campus.edu",
        status="REPORTED",
        created_at=old_time,
    )
    old_found = ItemReport(
        reporter_id=stu_b.id,
        report_type="found",
        name="Unclaimed umbrella",
        category="accessories",
        description="Green umbrella left in parking",
        colour="green",
        brand="",
        location="parking",
        event_time=old_time,
        contact_preference="Main Gate",
        status="REPORTED",
        created_at=old_time,
    )
    db_session.add_all([old_lost, old_found])
    db_session.commit()

    expiry_res = run_expiry_and_reminders(db_session)
    db_session.commit()
    assert expiry_res["reminders_sent"] >= 1
    assert expiry_res["found_flagged"] >= 1

    # Confirm still active as student_a
    login_a = client.post(
        "/api/auth/login",
        json={"username": "student_a", "password": "StudentA@123"},
    )
    hdr_a = {"Authorization": f"Bearer {login_a.json()['access_token']}"}
    rems = client.get("/api/items/reminders", headers=hdr_a)
    assert rems.status_code == 200
    assert any(r["id"] == old_lost.id for r in rems.json())

    confirm = client.post(f"/api/items/{old_lost.id}/confirm-active", headers=hdr_a)
    assert confirm.status_code == 200

    # Report abuse and verify admin endpoints
    abuse = client.post(
        f"/api/items/{old_found.id}/report-abuse",
        headers=hdr_a,
        json={"reason": "Suspicious duplicate spam listing"},
    )
    assert abuse.status_code == 201

    stats = client.get("/api/admin/stats", headers=hdr_admin)
    assert stats.status_code == 200
    assert stats.json()["lost_count"] >= 2
    assert stats.json()["expiry_flagged_count"] >= 1

    csv_resp = client.get("/api/admin/export-recovered.csv", headers=hdr_admin)
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]

    abuse_list = client.get("/api/admin/abuse-reports", headers=hdr_admin)
    assert abuse_list.status_code == 200
    assert len(abuse_list.json()) >= 1
    assert hash_password("check") != "check"
