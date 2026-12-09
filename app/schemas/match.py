"""Pydantic schemas for match scoring results and factor breakdowns."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class FactorReason(BaseModel):
    """Human-readable explanation for a single scoring factor."""

    factor: str
    score: float
    weight: float
    reason: str


class MatchOut(BaseModel):
    """Match candidate output with weighted score and factor reasons."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    lost_item_id: int
    found_item_id: int
    total_score: float
    image_score: float
    description_score: float
    location_score: float
    time_score: float
    category_score: float
    confidence_label: str
    reasons: list[FactorReason]
    status: str
    created_at: datetime
