"""Maintenance helpers: duplicate detection, context hints, and auto-expiry reminders."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.description_agent import DescriptionAgent
from app.agents.notification_agent import NotificationAgent
from app.core.config import get_settings
from app.models.item import ItemReport
from app.models.user import User


def check_context_hints(name: str, brand: str, colour: str, description: str) -> list[str]:
    """Prompt user for missing key details when a report is too vague to match well."""
    hints: list[str] = []
    if not brand.strip():
        hints.append("Add brand or model name to improve match accuracy.")
    if not colour.strip() or colour.strip().lower() in ("unknown", "other"):
        hints.append("Specify the primary colour of the item.")
    if len(description.split()) < 6:
        hints.append("Add more descriptive details (material, size, scratches, or contents).")
    if len(name.strip()) < 4:
        hints.append("Use a specific item name (e.g. 'Black leather wallet').")
    return hints


def detect_duplicate_report(
    db: Session,
    user_id: int,
    report_type: str,
    category: str,
    name: str,
    description: str,
    location: str,
) -> str | None:
    """Warn if the same user already has an active near-identical report."""
    recent_items = list(
        db.scalars(
            select(ItemReport).where(
                ItemReport.reporter_id == user_id,
                ItemReport.report_type == report_type,
                ItemReport.category == category,
                ItemReport.status.in_(("REPORTED", "MATCHED", "CLAIM_PENDING")),
            )
        ).all()
    )
    if not recent_items:
        return None

    desc_agent = DescriptionAgent()
    draft = {"name": name, "colour": "", "brand": "", "description": description}
    for existing in recent_items:
        if existing.name.strip().lower() == name.strip().lower() and existing.location == location:
            return (
                f"Possible duplicate: you already have an active {report_type} report "
                f"(#{existing.id}: '{existing.name}') at {location.replace('_', ' ')}."
            )
        sim, _, _ = desc_agent.compare(
            draft,
            {
                "name": existing.name,
                "colour": existing.colour,
                "brand": existing.brand,
                "description": existing.description,
            },
        )
        if sim >= 0.85:
            return (
                f"Possible duplicate: similar to your active report "
                f"(#{existing.id}: '{existing.name}')."
            )
    return None


def run_expiry_and_reminders(
    db: Session,
    now: datetime | None = None,
) -> dict[str, int]:
    """Send 'still looking?' reminders for old lost items and flag expired found items."""
    settings = get_settings()
    ref_now = now or datetime.now(UTC)
    lost_cutoff = ref_now - timedelta(days=settings.lost_reminder_days)
    found_cutoff = ref_now - timedelta(days=settings.found_expiry_days)

    notifier = NotificationAgent()
    reminders_sent = 0
    found_flagged = 0

    old_lost = list(
        db.scalars(
            select(ItemReport).where(
                ItemReport.report_type == "lost",
                ItemReport.status.in_(("REPORTED", "MATCHED")),
                ItemReport.created_at <= lost_cutoff,
                ItemReport.reminder_sent_at.is_(None),
            )
        ).all()
    )
    for item in old_lost:
        owner = db.scalar(select(User).where(User.id == item.reporter_id))
        if owner is not None:
            notifier.notify(
                db=db,
                user=owner,
                title=f"Still looking for '{item.name}'?",
                message=(
                    f"Your lost report #{item.id} is over {settings.lost_reminder_days} days old. "
                    "Please confirm if you are still searching or archive it."
                ),
                related_item_id=item.id,
            )
        item.reminder_sent_at = ref_now
        reminders_sent += 1

    old_found = list(
        db.scalars(
            select(ItemReport).where(
                ItemReport.report_type == "found",
                ItemReport.status.in_(("REPORTED", "MATCHED")),
                ItemReport.created_at <= found_cutoff,
                ItemReport.is_expiry_flagged.is_(False),
            )
        ).all()
    )
    admins = list(db.scalars(select(User).where(User.role == "admin")).all())
    for item in old_found:
        item.is_expiry_flagged = True
        found_flagged += 1
        for admin_user in admins:
            notifier.notify(
                db=db,
                user=admin_user,
                title=f"Unclaimed Found Item Flagged (#{item.id})",
                message=(
                    f"Found item '{item.name}' has been unclaimed for over "
                    f"{settings.found_expiry_days} days and needs disposal/storage review."
                ),
                related_item_id=item.id,
            )

    db.flush()
    return {"reminders_sent": reminders_sent, "found_flagged": found_flagged}
