"""Tests for Phase (b) ORM models, password hashing, JWT auth, and rate limiting."""

from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import inspect
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password, require_admin, verify_password
from app.models import AgentAuditLog, Claim, ItemReport, Match, Notification, User
from app.schemas.item import ItemOwnerOut, ItemPublicOut


def test_all_tables_and_indexes_created(db_session: Session) -> None:
    """All core ORM tables exist and private details are omitted from output schemas."""
    inspector = inspect(db_session.bind)
    tables = set(inspector.get_table_names())
    assert {
        "users",
        "item_reports",
        "matches",
        "claims",
        "notifications",
        "agent_audit_logs",
    }.issubset(tables)

    assert "private_details_normalized" not in ItemPublicOut.model_fields
    assert "private_details_normalized" not in ItemOwnerOut.model_fields
    assert hasattr(ItemReport, "private_details_normalized")
    assert all(
        model is not None for model in (Match, Claim, Notification, AgentAuditLog)
    )


def test_password_hash_and_verify() -> None:
    """Password hashing produces non-plaintext bcrypt hash and verifies accurately."""
    hashed = hash_password("CampusPass123!")
    assert hashed != "CampusPass123!"
    assert verify_password("CampusPass123!", hashed) is True
    assert verify_password("WrongPassword", hashed) is False


def test_register_login_me_and_logout_flow(client: TestClient) -> None:
    """Registration defaults to student role, login sets cookie + token, logout clears it."""
    reg = client.post(
        "/api/auth/register",
        json={
            "username": "student_a",
            "email": "student_a@campus.edu",
            "full_name": "Student Alpha",
            "password": "StrongPassword1!",
            "role": "admin",  # extra field must be ignored; user remains student
        },
    )
    assert reg.status_code == 201
    reg_data = reg.json()
    assert reg_data["user"]["role"] == "student"
    assert "hashed_password" not in reg_data["user"]
    assert reg_data["access_token"]

    # Duplicate registration fails with 409
    dup = client.post(
        "/api/auth/register",
        json={
            "username": "student_a",
            "email": "other@campus.edu",
            "full_name": "Duplicate",
            "password": "StrongPassword1!",
        },
    )
    assert dup.status_code == 409

    # /me works via cookie
    me_cookie = client.get("/api/auth/me")
    assert me_cookie.status_code == 200
    assert me_cookie.json()["username"] == "student_a"

    # Logout clears cookie
    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    me_after = client.get("/api/auth/me")
    assert me_after.status_code == 401

    # Login via credentials and use Bearer token
    login = client.post(
        "/api/auth/login",
        json={"username": "student_a", "password": "StrongPassword1!"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    me_bearer = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_bearer.status_code == 200
    assert me_bearer.json()["email"] == "student_a@campus.edu"


def test_login_invalid_credentials_and_rate_limit(client: TestClient) -> None:
    """Repeated failed logins trigger HTTP 429 rate limiting."""
    client.post(
        "/api/auth/register",
        json={
            "username": "student_b",
            "email": "student_b@campus.edu",
            "full_name": "Student Beta",
            "password": "StrongPassword2!",
        },
    )
    max_attempts = get_settings().login_rate_limit_max
    for _ in range(max_attempts):
        resp = client.post(
            "/api/auth/login",
            json={"username": "student_b", "password": "WrongPassword!"},
        )
        assert resp.status_code == 401

    blocked = client.post(
        "/api/auth/login",
        json={"username": "student_b", "password": "StrongPassword2!"},
    )
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_require_admin_guard(db_session: Session) -> None:
    """Admin guard allows admin role and rejects student role with 403."""
    student = User(
        username="stu1",
        email="stu1@campus.edu",
        full_name="Student One",
        hashed_password=hash_password("Pass1234!"),
        role="student",
    )
    admin = User(
        username="adm1",
        email="adm1@campus.edu",
        full_name="Campus Admin",
        hashed_password=hash_password("Admin1234!"),
        role="admin",
    )
    db_session.add_all([student, admin])
    db_session.commit()

    assert require_admin(admin).username == "adm1"
    with pytest.raises(HTTPException) as exc_info:
        require_admin(student)
    assert exc_info.value.status_code == 403
