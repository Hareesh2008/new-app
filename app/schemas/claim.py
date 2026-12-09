"""Pydantic schemas for ownership verification claims and admin review."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ClaimQuestionOut(BaseModel):
    """Safe verification question shown to a claimant (no answers included)."""

    id: str
    prompt: str


class ClaimStartOut(BaseModel):
    """Claim state and verification questions returned to the claimant."""

    claim_id: int
    match_id: int
    status: str
    attempts: int
    max_attempts: int
    is_locked: bool
    questions: list[ClaimQuestionOut]


class ClaimAnswerSubmit(BaseModel):
    """Claimant's answers keyed by question ID."""

    answers: dict[str, str] = Field(min_length=1, max_length=10)


class ClaimOut(BaseModel):
    """Claim status summary (never includes private details or expected answers)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    match_id: int
    claimant_id: int
    attempts: int
    is_locked: bool
    status: str
    last_similarity_score: float | None
    admin_notes: str | None
    pickup_point: str | None = None
    handover_slot: str | None = None
    handover_code: str | None = None
    created_at: datetime
    updated_at: datetime


class HandoverRequest(BaseModel):
    """Pickup point and time slot selected for safe handover."""

    pickup_point: str = Field(default="", max_length=120)
    handover_slot: str = Field(default="Campus Desk Hours (10:00-17:00)", max_length=80)


class RecoverRequest(BaseModel):
    """One-time handover code required to confirm final recovery."""

    handover_code: str = Field(min_length=4, max_length=16)


class AbuseReportCreate(BaseModel):
    """User-submitted abuse report payload."""

    reason: str = Field(min_length=5, max_length=500)


class AbuseReportOut(BaseModel):
    """Abuse report output for admin review."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    reporter_id: int
    item_id: int | None
    claim_id: int | None
    reason: str
    status: str
    created_at: datetime


class AdminClaimDecision(BaseModel):
    """Admin review decision for an escalated claim."""

    decision: Literal["approve", "reject"]
    notes: str = Field(default="", max_length=500)
