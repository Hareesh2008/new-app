"""Demo seeding script and service for the campus black-wallet scenario."""

from __future__ import annotations

import io
import json
import os
import uuid
from datetime import UTC, datetime, timedelta

from PIL import Image, ImageDraw
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.image_agent import ImageAgent
from app.agents.orchestrator_agent import OrchestratorAgent
from app.agents.verification_agent import VerificationAgent
from app.core.config import get_settings
from app.core.database import SessionLocal, init_db
from app.core.security import hash_password
from app.models.item import ItemReport
from app.models.user import User


def _demo_password(env_name: str, fallback: str) -> str:
    return os.getenv(env_name, fallback)


def _create_sample_image(
    bg: tuple[int, int, int],
    accent: tuple[int, int, int],
    size: tuple[int, int] = (180, 120),
) -> tuple[str, str]:
    """Generate a tiny (<5 KB) sample image in upload_dir and cache its visual features."""
    settings = get_settings()
    settings.upload_path.mkdir(parents=True, exist_ok=True)

    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    draw.rectangle([14, 14, size[0] - 14, size[1] - 14], outline=accent, width=3)
    draw.line([14, size[1] // 2, size[0] - 14, size[1] // 2], fill=accent, width=2)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    raw_bytes = buf.getvalue()

    filename = f"demo_{uuid.uuid4().hex[:12]}.jpg"
    (settings.upload_path / filename).write_bytes(raw_bytes)
    features = ImageAgent().extract_features(raw_bytes)
    return filename, json.dumps(features)


def seed_demo_users(db: Session) -> dict[str, User]:
    """Ensure demo users student_a, student_b, and admin exist idempotently."""
    specs = [
        (
            "student_a",
            "student_a@campus.edu",
            "Aarav Sharma (Student A)",
            _demo_password("DEMO_STUDENT_A_PASSWORD", "StudentA@123"),
            "student",
        ),
        (
            "student_b",
            "student_b@campus.edu",
            "Maya Verma (Student B)",
            _demo_password("DEMO_STUDENT_B_PASSWORD", "StudentB@123"),
            "student",
        ),
        (
            "admin",
            "admin@campus.edu",
            "Campus Lost & Found Admin",
            _demo_password("DEMO_ADMIN_PASSWORD", "AdminPass@123"),
            "admin",
        ),
    ]
    users: dict[str, User] = {}
    for username, email, full_name, raw_pwd, role in specs:
        existing = db.scalar(select(User).where(User.username == username))
        if existing is None:
            existing = User(
                username=username,
                email=email,
                full_name=full_name,
                hashed_password=hash_password(raw_pwd),
                role=role,
                is_active=True,
            )
            db.add(existing)
            db.flush()
        users[username] = existing
    return users


def seed_black_wallet_demo(db: Session) -> dict[str, object]:
    """Idempotently seed demo users and the black-wallet lost/found match scenario."""
    users = seed_demo_users(db)
    student_a = users["student_a"]
    student_b = users["student_b"]

    existing_lost = db.scalar(
        select(ItemReport).where(
            ItemReport.reporter_id == student_a.id,
            ItemReport.name == "Black leather wallet",
        )
    )
    if existing_lost is not None:
        db.commit()
        return {
            "seeded": False,
            "message": "Demo scenario already loaded. Sign in as student_a, student_b, or admin.",
            "users": ["student_a", "student_b", "admin"],
        }

    now = datetime.now(UTC)
    lost_file, lost_feats = _create_sample_image((22, 22, 26), (70, 70, 80))
    found_file, found_feats = _create_sample_image((26, 26, 30), (74, 74, 84))
    keys_file, keys_feats = _create_sample_image((185, 188, 195), (110, 115, 125), (140, 140))

    lost_wallet = ItemReport(
        reporter_id=student_a.id,
        report_type="lost",
        name="Black leather wallet",
        category="wallet",
        description="Black bifold leather wallet lost near library second floor reading tables.",
        colour="black",
        brand="Fossil",
        location="library",
        event_time=now - timedelta(hours=3),
        contact_preference="student_a@campus.edu",
        image_filename=lost_file,
        image_features_json=lost_feats,
        status="REPORTED",
    )
    found_wallet = ItemReport(
        reporter_id=student_b.id,
        report_type="found",
        name="Black Fossil purse",
        category="wallet",
        description="Black leather wallet found near library entrance stairs.",
        colour="black",
        brand="Fossil",
        location="library",
        event_time=now - timedelta(hours=2),
        contact_preference="Main Library Help Desk",
        private_details_normalized=VerificationAgent.normalize_private_details(
            "Student ID 2024CS09, blue metro card, silver guitar sticker inside"
        ),
        image_filename=found_file,
        image_features_json=found_feats,
        status="REPORTED",
    )
    extra_keys = ItemReport(
        reporter_id=student_b.id,
        report_type="found",
        name="Silver hostel keyring",
        category="keys",
        description="Set of two silver keys on a blue lanyard found near canteen.",
        colour="silver",
        brand="",
        location="canteen",
        event_time=now - timedelta(hours=5),
        contact_preference="Canteen Security Counter",
        private_details_normalized=VerificationAgent.normalize_private_details(
            "Room tag H4-208 and small brass padlock key"
        ),
        image_filename=keys_file,
        image_features_json=keys_feats,
        status="REPORTED",
    )

    db.add_all([lost_wallet, found_wallet, extra_keys])
    db.flush()

    orchestrator = OrchestratorAgent()
    matches = orchestrator.process_new_report(db, found_wallet)
    orchestrator.process_new_report(db, extra_keys)
    db.commit()

    return {
        "seeded": True,
        "message": (
            f"Demo loaded ({len(matches)} match(es) created for the black wallet). "
            "Sign in as student_a, student_b, or admin."
        ),
        "users": ["student_a", "student_b", "admin"],
        "matches_created": len(matches),
    }


def main() -> None:
    """CLI entrypoint (`python -m app.services.demo_seed`)."""
    init_db()
    with SessionLocal() as db:
        result = seed_black_wallet_demo(db)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
