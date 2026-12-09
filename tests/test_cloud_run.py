"""Tests for Cloud Run deployment readiness: Dockerfile, ignores, /tmp defaults, auto-seed."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.core.config import Settings, get_settings
from app.core.database import Base
from app.models import ItemReport, User


def test_dockerfile_and_ignore_files_present() -> None:
    """Dockerfile, .dockerignore, and .gcloudignore match Cloud Run requirements."""
    dockerfile = Path("Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.11-slim" in dockerfile
    assert "--no-cache-dir" in dockerfile
    assert "USER appuser" in dockerfile
    assert "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}" in dockerfile

    required_ignores = (
        ".git",
        ".venv",
        "__pycache__",
        "tests",
        "docs/screenshots",
        "*.db",
        "uploads",
        ".env",
    )
    for ignore_name in (".dockerignore", ".gcloudignore"):
        text = Path(ignore_name).read_text(encoding="utf-8")
        for entry in required_ignores:
            assert entry in text


def test_production_defaults_use_tmp_and_read_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """In production, SQLite DB and uploads default under /tmp unless overridden."""
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("PORT", "9090")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("UPLOAD_DIR", raising=False)

    s = Settings()
    assert s.port == 9090
    assert s.database_url == "sqlite:////tmp/lost_found.db"
    assert s.upload_dir == "/tmp/uploads"


def test_startup_auto_seeds_empty_db_and_creates_folders(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """On empty DB with auto-seed enabled, lifespan creates folder, tables, and demo scenario."""
    db_file = tmp_path / "cloudrun_tmp.db"
    upload_dir = tmp_path / "cloud_uploads"

    test_engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine, class_=Session
    )

    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("UPLOAD_DIR", str(upload_dir))
    monkeypatch.setenv("AUTO_SEED_EMPTY_DB", "true")
    monkeypatch.setenv("GEMINI_API_KEY", "")
    get_settings.cache_clear()

    monkeypatch.setattr(main_module, "SessionLocal", TestSessionLocal)
    monkeypatch.setattr(main_module, "init_db", lambda: Base.metadata.create_all(bind=test_engine))

    try:
        with TestClient(main_module.create_app()) as client:
            assert upload_dir.is_dir()
            assert client.get("/health").status_code == 200
            assert client.get("/").status_code == 200
            pub = client.get("/api/items/public")
            assert pub.status_code == 200

        with TestSessionLocal() as verify_db:
            users = {u.username for u in verify_db.scalars(select(User)).all()}
            assert {"student_a", "student_b", "admin"}.issubset(users)
            items = list(verify_db.scalars(select(ItemReport)).all())
            assert len(items) >= 2
    finally:
        test_engine.dispose()
        get_settings.cache_clear()
