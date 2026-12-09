"""Regression and smoke tests for Issue 1 (SQLite migration, /health DB check, 500 handler)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.database import _migrate_sqlite_columns
from app.main import create_app


def test_stale_sqlite_schema_auto_migrates(tmp_path: Path) -> None:
    """Existing SQLite DB missing Phase 2 columns is healed cleanly without 500 errors."""
    db_file = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{db_file}", future=True)
    with engine.begin() as conn:
        conn.execute(
            text(
                "CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(50), "
                "email VARCHAR(255), full_name VARCHAR(100), hashed_password VARCHAR(255), "
                "role VARCHAR(20), is_active BOOLEAN, created_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE item_reports (id INTEGER PRIMARY KEY, reporter_id INTEGER, "
                "report_type VARCHAR(10), name VARCHAR(120), category VARCHAR(50), "
                "description TEXT, colour VARCHAR(40), brand VARCHAR(80), location VARCHAR(80), "
                "event_time DATETIME, contact_preference VARCHAR(120), "
                "private_details_normalized TEXT, image_filename VARCHAR(128), "
                "image_features_json TEXT, status VARCHAR(30), created_at DATETIME, "
                "updated_at DATETIME)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE claims (id INTEGER PRIMARY KEY, match_id INTEGER, "
                "claimant_id INTEGER, questions_json TEXT, attempts INTEGER, "
                "is_locked BOOLEAN, status VARCHAR(30), last_similarity_score FLOAT, "
                "admin_notes TEXT, reviewed_by_id INTEGER, created_at DATETIME, "
                "updated_at DATETIME)"
            )
        )

    _migrate_sqlite_columns(engine)

    with engine.connect() as conn:
        user_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(users)"))}
        item_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(item_reports)"))}
        claim_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(claims)"))}
        assert "notify_in_app" in user_cols
        assert "is_flagged_abuse" in user_cols
        assert "is_expiry_flagged" in item_cols
        assert "handover_code" in claim_cols
    engine.dispose()


def test_health_checks_database_and_global_500_hides_tracebacks(client: TestClient) -> None:
    """Health checks DB; global exception handler hides stack traces and paths."""
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["database"] == "ok"

    app = create_app()

    @app.get("/api/boom-test")
    def _boom_api():
        raise RuntimeError("secret-db-path-C:/sensitive/trace")

    @app.get("/boom-html-test")
    def _boom_html():
        raise RuntimeError("secret-html-trace")

    with TestClient(app, raise_server_exceptions=False) as boom_client:
        api_err = boom_client.get("/api/boom-test")
        assert api_err.status_code == 500
        assert "secret-db-path" not in api_err.text
        assert "Traceback" not in api_err.text

        html_err = boom_client.get("/boom-html-test")
        assert html_err.status_code == 500
        assert "secret-html-trace" not in html_err.text
        assert "Something went wrong" in html_err.text


def test_smoke_every_route_never_returns_500(client: TestClient) -> None:
    """Smoke test across all pages and API endpoints with no .env or Gemini key."""
    # Seed demo users/items
    assert client.post("/api/demo/load").status_code == 200

    # Public routes (unauthenticated)
    for method, path in (
        ("GET", "/"),
        ("GET", "/health"),
        ("GET", "/api/meta"),
        ("GET", "/api/stats/public"),
        ("GET", "/api/items/public"),
        ("GET", "/static/css/tokens.css"),
        ("GET", "/static/js/app.js"),
    ):
        resp = client.request(method, path)
        assert resp.status_code < 500, f"{method} {path} returned {resp.status_code}"

    # Authenticated student routes
    login_stu = client.post(
        "/api/auth/login",
        json={"username": "student_a", "password": "StudentA@123"},
    )
    assert login_stu.status_code == 200
    hdr_stu = {"Authorization": f"Bearer {login_stu.json()['access_token']}"}
    for method, path in (
        ("GET", "/api/auth/me"),
        ("GET", "/api/items/mine"),
        ("GET", "/api/items/reminders"),
        ("GET", "/api/matches"),
        ("GET", "/api/claims/mine"),
        ("GET", "/api/notifications"),
        ("GET", "/api/notifications/unread-count"),
        ("GET", "/api/notifications/preferences"),
        ("GET", "/api/audit-logs"),
    ):
        resp = client.request(method, path, headers=hdr_stu)
        assert resp.status_code < 500, f"{method} {path} returned {resp.status_code}"

    # Authenticated admin routes
    login_adm = client.post(
        "/api/auth/login",
        json={"username": "admin", "password": "AdminPass@123"},
    )
    assert login_adm.status_code == 200
    hdr_adm = {"Authorization": f"Bearer {login_adm.json()['access_token']}"}
    for method, path in (
        ("GET", "/api/admin/stats"),
        ("GET", "/api/admin/claims"),
        ("GET", "/api/admin/audit-logs"),
        ("GET", "/api/admin/abuse-reports"),
        ("GET", "/api/admin/export-recovered.csv"),
    ):
        resp = client.request(method, path, headers=hdr_adm)
        assert resp.status_code < 500, f"{method} {path} returned {resp.status_code}"
