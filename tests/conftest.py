"""Shared pytest fixtures for isolated DB and FastAPI TestClient."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401
from app.core.config import get_settings
from app.core.database import Base, get_db
from app.core.rate_limit import (
    ai_rate_limiter,
    chat_rate_limiter,
    login_rate_limiter,
    verify_rate_limiter,
)
from app.main import create_app
from app.services.gemini_client import GeminiClient


@pytest.fixture(autouse=True)
def reset_env_and_caches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Generator[None, None, None]:
    """Ensure tests run in deterministic Local mode with isolated upload dir."""
    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setenv("SECRET_KEY", "test-deterministic-jwt-key-not-for-prod")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AUTO_SEED_EMPTY_DB", "false")
    get_settings.cache_clear()
    GeminiClient.clear_cache()
    login_rate_limiter.reset()
    verify_rate_limiter.reset()
    ai_rate_limiter.reset()
    chat_rate_limiter.reset()
    yield
    get_settings.cache_clear()
    GeminiClient.clear_cache()


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    """Provide an isolated SQLite database session per test."""
    db_file = tmp_path / "test_lost_found.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _enable_fk(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient wired to the isolated test DB."""
    login_rate_limiter.reset()
    verify_rate_limiter.reset()

    app = create_app()

    def _override_get_db() -> Generator[Session, None, None]:
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
