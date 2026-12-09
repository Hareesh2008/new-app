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
    created_at: datetime
    updated_at: datetime


class AdminClaimDecision(BaseModel):
    """Admin review decision for an escalated claim."""

    decision: Literal["approve", "reject"]
    notes: str = Field(default="", max_length=500)
