"""Tests for Login/Register-first flow, protected routes, RBAC, and open-redirect defence."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.security import is_safe_redirect_target, sanitize_redirect_target


def test_root_shows_login_register_first_without_public_landing(client: TestClient) -> None:
    """Logged-out visitor opening /, /login, or /register sees Login/Register first."""
    for path in ("/", "/login", "/register"):
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 200, f"Expected 200 on {path}, got {resp.status_code}"
        html = resp.text
        assert "Welcome back" in html
        assert "Create Account" in html
        assert "Email or Username" in html
        assert "College Email" in html
        assert "Confirm Password" in html
        assert "Lost something? Let our AI detective find it" not in html


def test_protected_routes_redirect_or_401_when_anonymous(client: TestClient) -> None:
    """Protected pages redirect (303) to /login; protected APIs return 401."""
    protected_pages = (
        "/dashboard",
        "/report/lost",
        "/report/found",
        "/matches",
        "/notifications",
        "/gallery",
        "/about",
        "/how-it-works",
        "/admin",
    )
    for path in protected_pages:
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 303, f"Expected 303 redirect on {path}, got {resp.status_code}"
        location = resp.headers["location"]
        assert location.startswith("/login?next=")
        assert "Please%20log%20in" in location

    protected_apis = (
        "/api/auth/me",
        "/api/items/mine",
        "/api/matches",
        "/api/claims/mine",
        "/api/notifications",
        "/api/audit-logs",
        "/api/admin/stats",
    )
    for api_path in protected_apis:
        resp = client.get(api_path)
        assert resp.status_code == 401


def test_registration_auto_authenticates_and_logged_in_redirects_from_auth_pages(
    client: TestClient,
) -> None:
    """Email-first registration sets session cookie, points to /dashboard, and gates /login."""
    reg = client.post(
        "/api/auth/register",
        json={
            "full_name": "Priya Nair",
            "email": "priya.nair@campus.edu",
            "password": "CampusStrong9!",
            "terms_accepted": True,
        },
    )
    assert reg.status_code == 201
    data = reg.json()
    assert data["redirect_to"] == "/dashboard"
    assert data["user"]["email"] == "priya.nair@campus.edu"
    assert data["user"]["username"] == "priya.nair"

    # Logged-in users hitting /, /login, /register redirect straight to dashboard
    for auth_page in ("/", "/login", "/register"):
        r = client.get(auth_page, follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == "/dashboard"

    # Protected student routes work; admin route rejects student
    assert client.get("/dashboard").status_code == 200
    assert client.get("/gallery").status_code == 200
    assert client.get("/admin").status_code == 403
    assert client.get("/api/admin/stats").status_code == 403

    # Logout clears cookie and returns / to Login/Register
    logout = client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert client.get("/dashboard", follow_redirects=False).status_code == 303
    assert client.get("/", follow_redirects=False).status_code == 200


def test_email_login_remember_me_and_open_redirect_rejection(client: TestClient) -> None:
    """Users can log in by email or username; open-redirect targets are safely rejected."""
    assert client.post("/api/demo/load").status_code == 200

    # Invalid password returns 401 without leaking sensitive details
    bad_login = client.post(
        "/api/auth/login",
        json={"username": "student_a@campus.edu", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401
    assert "traceback" not in bad_login.text.lower()

    # Valid email login with remember_me & safe ?next= redirect
    ok_login = client.post(
        "/api/auth/login?next=/report/lost",
        json={
            "username": "student_a@campus.edu",
            "password": "StudentA@123",
            "remember_me": True,
        },
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["redirect_to"] == "/report/lost"
    assert client.get("/report/lost").status_code == 200

    # Open-redirect attempts are rejected
    bad_targets = (
        "https://evil.com",
        "http://evil.com/phish",
        "//evil.com",
        "/\\evil.com",
        "javascript:alert(1)",
        "/dashboard@evil.com",
    )
    for bad in bad_targets:
        assert is_safe_redirect_target(bad) is False
        assert sanitize_redirect_target(bad) == "/dashboard"
        resp = client.post(
            f"/api/auth/login?next={bad}",
            json={"username": "student_a", "password": "StudentA@123"},
        )
        assert resp.status_code == 200
        assert resp.json()["redirect_to"] == "/dashboard"
