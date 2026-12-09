"""Candidate match ORM model connecting lost and found reports."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Match(Base):
    """Scored candidate match between one lost report and one found report."""

    __tablename__ = "matches"
    __table_args__ = (
        UniqueConstraint("lost_item_id", "found_item_id", name="uq_match_lost_found"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    lost_item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("item_reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    found_item_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("item_reports.id", ondelete="CASCADE"), nullable=False, index=True
    )
    total_score: Mapped[float] = mapped_column(Float, nullable=False, index=True)
    image_score: Mapped[float] = mapped_column(Float, nullable=False)
    description_score: Mapped[float] = mapped_column(Float, nullable=False)
    location_score: Mapped[float] = mapped_column(Float, nullable=False)
    time_score: Mapped[float] = mapped_column(Float, nullable=False)
    category_score: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_label: Mapped[str] = mapped_column(String(20), nullable=False)
    reasons_json: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="POSSIBLE", index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )

    lost_item = relationship("ItemReport", foreign_keys=[lost_item_id])
    found_item = relationship("ItemReport", foreign_keys=[found_item_id])
