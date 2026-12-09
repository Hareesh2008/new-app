"""SQLAlchemy database engine, session factory, and declarative base."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base class for all ORM models."""


def _build_engine(database_url: str):
    """Create SQLAlchemy engine with SQLite directory creation and FK enforcement."""
    if database_url.startswith("sqlite:///") and ":memory:" not in database_url:
        raw_path = database_url.removeprefix("sqlite:///")
        if raw_path:
            Path(raw_path).parent.mkdir(parents=True, exist_ok=True)
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    eng = create_engine(database_url, connect_args=connect_args, future=True)
    if database_url.startswith("sqlite"):

        @event.listens_for(eng, "connect")
        def _enable_sqlite_fk(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return eng


settings = get_settings()
engine = _build_engine(settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def get_db() -> Generator[Session, None, None]:
    """Yield a scoped database session and ensure closure."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _migrate_sqlite_columns(target_engine) -> None:
    """Safely add newly introduced columns to existing SQLite tables if missing."""
    if not str(target_engine.url).startswith("sqlite"):
        return

    expected_columns: dict[str, list[tuple[str, str]]] = {
        "users": [
            ("notify_in_app", "BOOLEAN NOT NULL DEFAULT 1"),
            ("notify_email", "BOOLEAN NOT NULL DEFAULT 1"),
            ("failed_verifications_count", "INTEGER NOT NULL DEFAULT 0"),
            ("is_flagged_abuse", "BOOLEAN NOT NULL DEFAULT 0"),
        ],
        "item_reports": [
            ("is_expiry_flagged", "BOOLEAN NOT NULL DEFAULT 0"),
            ("reminder_sent_at", "DATETIME"),
            ("last_confirmed_active_at", "DATETIME"),
        ],
        "claims": [
            ("pickup_point", "VARCHAR(120)"),
            ("handover_slot", "VARCHAR(80)"),
            ("handover_code", "VARCHAR(16)"),
        ],
    }

    insp = inspect(target_engine)
    with target_engine.begin() as conn:
        for table_name, columns in expected_columns.items():
            if not insp.has_table(table_name):
                continue
            existing = {col["name"] for col in insp.get_columns(table_name)}
            for col_name, col_def in columns:
                if col_name not in existing:
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")
                    )


def init_db(target_engine=None) -> None:
    """Create all database tables and migrate missing columns on existing SQLite DBs."""
    import app.models  # noqa: F401 - register ORM models before create_all

    active_engine = target_engine or engine
    Base.metadata.create_all(bind=active_engine)
    _migrate_sqlite_columns(active_engine)
