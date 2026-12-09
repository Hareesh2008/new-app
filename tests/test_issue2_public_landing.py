"""Tests for Issue 2: public landing page, protected redirects, and open-redirect defence."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.security import is_safe_redirect_target, sanitize_redirect_target


def test_public_routes_accessible_without_login(client: TestClient) -> None:
    """Anonymous visitor gets 200 on /, /about, /login, /register, /gallery & found photos."""
    assert client.post("/api/demo/load").status_code == 200

    for path in ("/", "/about", "/how-it-works", "/login", "/register", "/gallery"):
        resp = client.get(path)
        assert resp.status_code == 200, f"Expected 200 on {path}, got {resp.status_code}"

    landing_html = client.get("/").text
    assert "Lost something? Let our AI detective find it" in landing_html
    assert "Report Lost" in landing_html
    assert "Report Found" in landing_html
    assert "How it works" in landing_html
    assert "Meet the AI agents" in landing_html
    assert "Login" in landing_html
    assert "Register" in landing_html
    assert "Login as Student A" in landing_html

    pub_gallery = client.get("/api/items/public?report_type=found")
    assert pub_gallery.status_code == 200
    items = pub_gallery.json()["items"]
    assert len(items) >= 1
    assert "private_details_normalized" not in items[0]
    assert "contact_preference" not in items[0]

    # Found item image is viewable in public gallery without login
    if items[0]["has_image"]:
        img_resp = client.get(f"/api/items/{items[0]['id']}/image")
        assert img_resp.status_code == 200


def test_protected_routes_redirect_or_401_when_anonymous(client: TestClient) -> None:
    """Protected pages redirect (303) to /login; protected APIs return 401."""
    protected_pages = (
        "/dashboard",
        "/report/lost",
        "/report/found",
        "/matches",
        "/notifications",
        "/admin",
    )
    for path in protected_pages:
        resp = client.get(path, follow_redirects=False)
        assert resp.status_code == 303
        location = resp.headers["location"]
        assert location.startswith("/login?next=")
        assert "Please%20log%20in" in location

    protected_apis = (
        "/api/items/mine",
        "/api/matches",
        "/api/claims/mine",
        "/api/notifications",
        "/api/admin/stats",
    )
    for api_path in protected_apis:
        resp = client.get(api_path)
        assert resp.status_code == 401


def test_post_login_redirect_and_open_redirect_rejection(client: TestClient) -> None:
    """Valid internal ?next= redirects work; external/open-redirect targets are rejected."""
    assert client.post("/api/demo/load").status_code == 200

    # Safe internal post-login redirect works
    ok_login = client.post(
        "/api/auth/login?next=/report/lost",
        json={"username": "student_a", "password": "StudentA@123"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["redirect_to"] == "/report/lost"

    # Authenticated user can now access protected page and is forbidden from /admin
    assert client.get("/report/lost").status_code == 200
    assert client.get("/dashboard").status_code == 200
    assert client.get("/admin").status_code == 403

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
