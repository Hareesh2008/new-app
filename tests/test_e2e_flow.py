"""End-to-end API tests: authorisation, matching, claim verification, and admin escalation."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.models.user import User


def _wallet_png_bytes(bg: tuple[int, int, int]) -> bytes:
    img = Image.new("RGB", (180, 120), bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([12, 12, 168, 108], outline=(60, 60, 65), width=3)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _register(client: TestClient, username: str) -> str:
    resp = client.post(
        "/api/auth/register",
        json={
            "username": username,
            "email": f"{username}@campus.edu",
            "full_name": username,
            "password": "StrongPassword1!",
        },
    )
    assert resp.status_code == 201
    return resp.json()["access_token"]


def test_full_end_to_end_lost_to_recovered_and_authorisation(
    client: TestClient,
    db_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Full flow: lost -> found -> match -> claim verify -> handover -> recovered."""
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    get_settings.cache_clear()
    try:
        tok_a = _register(client, "student_a")
        tok_b = _register(client, "student_b")
        admin_user = User(
            username="admin_e2e",
            email="admin@campus.edu",
            full_name="Campus Admin",
            hashed_password=hash_password("AdminPass123!"),
            role="admin",
        )
        db_session.add(admin_user)
        db_session.commit()

        admin_login = client.post(
            "/api/auth/login",
            json={"username": "admin_e2e", "password": "AdminPass123!"},
        )
        assert admin_login.status_code == 200
        tok_admin = admin_login.json()["access_token"]

        hdr_a = {"Authorization": f"Bearer {tok_a}"}
        hdr_b = {"Authorization": f"Bearer {tok_b}"}
        hdr_admin = {"Authorization": f"Bearer {tok_admin}"}

        # 1. Student A reports lost black wallet with photo
        lost_resp = client.post(
            "/api/items",
            headers=hdr_a,
            data={
                "report_type": "lost",
                "name": "Black leather wallet",
                "category": "wallet",
                "description": "Black bifold leather wallet lost near library reading room",
                "colour": "black",
                "brand": "Fossil",
                "location": "library",
                "event_time": "2026-12-09T09:30:00Z",
                "contact_preference": "student_a@campus.edu",
            },
            files={"photo": ("lost_wallet.png", _wallet_png_bytes((20, 20, 24)), "image/png")},
        )
        assert lost_resp.status_code == 201
        lost_id = lost_resp.json()["id"]

        # 2. Student B reports found black wallet with private identifying details
        found_resp = client.post(
            "/api/items",
            headers=hdr_b,
            data={
                "report_type": "found",
                "name": "Black Fossil purse",
                "category": "wallet",
                "description": "Black leather wallet found near library entrance stairs",
                "colour": "black",
                "brand": "Fossil",
                "location": "library",
                "event_time": "2026-12-09T10:15:00Z",
                "contact_preference": "library help desk",
                "private_details": "Student ID 2024CS09, blue metro card, silver guitar sticker",
            },
            files={"photo": ("found_wallet.png", _wallet_png_bytes((24, 24, 28)), "image/png")},
        )
        assert found_resp.status_code == 201
        found_json = found_resp.json()
        assert "private_details" not in found_json
        assert "private_details_normalized" not in found_json
        assert found_json["has_private_details"] is True

        # 3. Public listing never leaks private details or contact preference
        pub_resp = client.get("/api/items/public?report_type=found")
        assert pub_resp.status_code == 200
        pub_items = pub_resp.json()["items"]
        assert len(pub_items) == 1
        assert "private_details_normalized" not in pub_items[0]
        assert "contact_preference" not in pub_items[0]
        assert "2024cs09" not in str(pub_items).lower()

        # 4. Authorisation checks: student_b cannot read student_a's lost report or admin routes
        client.cookies.clear()
        assert client.get(f"/api/items/{lost_id}", headers=hdr_b).status_code == 403
        assert client.get("/api/admin/claims", headers=hdr_a).status_code == 403

        # 5. Student A checks matches and sees ranked match with reasons
        matches_resp = client.get("/api/matches", headers=hdr_a)
        assert matches_resp.status_code == 200
        matches = matches_resp.json()
        assert len(matches) == 1
        match_id = matches[0]["id"]
        assert matches[0]["total_score"] >= 0.60
        assert len(matches[0]["reasons"]) == 5

        # Student B cannot initiate claim on student A's lost item
        assert client.post(f"/api/claims/match/{match_id}", headers=hdr_b).status_code == 403

        # 6. Student A initiates claim -> gets safe questions without leaked answers
        claim_start = client.post(f"/api/claims/match/{match_id}", headers=hdr_a)
        assert claim_start.status_code == 201
        claim_data = claim_start.json()
        claim_id = claim_data["claim_id"]
        assert "2024cs09" not in str(claim_data["questions"]).lower()

        # 7. Student A verifies ownership
        verify_resp = client.post(
            f"/api/claims/{claim_id}/verify",
            headers=hdr_a,
            json={
                "answers": {
                    "q1": "Student ID 2024CS09 and blue metro card",
                    "q2": "Silver guitar sticker inside",
                }
            },
        )
        assert verify_resp.status_code == 200
        assert verify_resp.json()["outcome"] == "verified"

        # 8. Handover & recovery transitions (requires one-time handover code)
        handover_resp = client.post(f"/api/claims/{claim_id}/handover", headers=hdr_b)
        assert handover_resp.status_code == 200
        assert handover_resp.json()["status"] == "HANDOVER"
        handover_code = handover_resp.json()["handover_code"]
        assert handover_code

        # Missing or wrong handover code is rejected
        assert client.post(f"/api/claims/{claim_id}/recover", headers=hdr_a).status_code == 400
        assert (
            client.post(
                f"/api/claims/{claim_id}/recover",
                headers=hdr_a,
                json={"handover_code": "WRONG1"},
            ).status_code
            == 400
        )

        recover_resp = client.post(
            f"/api/claims/{claim_id}/recover",
            headers=hdr_a,
            json={"handover_code": handover_code},
        )
        assert recover_resp.status_code == 200
        assert recover_resp.json()["status"] == "RECOVERED"

        # 9. Notifications & Agent Activity audit logs populated
        notif_resp = client.get("/api/notifications", headers=hdr_a)
        assert notif_resp.status_code == 200
        notifs = notif_resp.json()
        assert len(notifs) >= 1
        mark_read = client.post(f"/api/notifications/{notifs[0]['id']}/read", headers=hdr_a)
        assert mark_read.status_code == 200
        assert mark_read.json()["is_read"] is True

        audit_resp = client.get("/api/admin/audit-logs", headers=hdr_admin)
        assert audit_resp.status_code == 200
        assert len(audit_resp.json()) >= 5
    finally:
        get_settings.cache_clear()
