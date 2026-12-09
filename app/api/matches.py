"""API endpoints for viewing ranked lost-and-found matches."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user
from app.models.claim import Claim
from app.models.item import ItemReport
from app.models.match import Match
from app.models.user import User
from app.services.gemini_client import GeminiClient

router = APIRouter(prefix="/api/matches", tags=["matches"])


def _build_why_matched(
    match: Match,
    lost: ItemReport | None,
    found: ItemReport | None,
    reasons: list[dict],
) -> tuple[str, str]:
    """Generate a 2-sentence plain-English explanation and return (summary, mode_label)."""
    strong_parts: list[str] = []
    if match.category_score >= 0.9:
        cat = lost.category if lost else "item"
        strong_parts.append(f"same category ({cat})")
    if match.location_score >= 0.7:
        loc = (found.location if found else "campus").replace("_", " ")
        strong_parts.append(f"nearby location ({loc})")
    if match.image_score >= 0.7:
        strong_parts.append("similar visual features")
    if match.description_score >= 0.55:
        strong_parts.append("matching description keywords")
    if match.time_score >= 0.75:
        strong_parts.append("close timing")

    factor_phrase = ", ".join(strong_parts) if strong_parts else "combined multi-factor similarity"
    local_summary = (
        f"These reports scored {round(match.total_score * 100)}% overall due to {factor_phrase}. "
        f"Verify private identifying details before confirming handover."
    )

    settings = get_settings()
    if settings.gemini_api_key.strip():
        client = GeminiClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model,
        )
        ai_summary = client.explain_match(
            {
                "total_score": match.total_score,
                "lost_name": lost.name if lost else "",
                "found_name": found.name if found else "",
                "factors": [{"factor": r.get("factor"), "score": r.get("score")} for r in reasons],
            }
        )
        if ai_summary:
            return ai_summary, "AI-enhanced"
    return local_summary, "Local mode"


def _serialize_match(db: Session, match: Match) -> dict:
    lost = db.scalar(select(ItemReport).where(ItemReport.id == match.lost_item_id))
    found = db.scalar(select(ItemReport).where(ItemReport.id == match.found_item_id))
    claim = db.scalar(
        select(Claim).where(Claim.match_id == match.id).order_by(Claim.created_at.desc())
    )
    reasons = json.loads(match.reasons_json) if match.reasons_json else []
    why_matched, analysis_mode = _build_why_matched(match, lost, found, reasons)

    return {
        "id": match.id,
        "lost_item_id": match.lost_item_id,
        "found_item_id": match.found_item_id,
        "lost_item": (
            {
                "id": lost.id,
                "name": lost.name,
                "category": lost.category,
                "colour": lost.colour,
                "location": lost.location,
                "status": lost.status,
                "has_image": bool(lost.image_filename),
            }
            if lost
            else None
        ),
        "found_item": (
            {
                "id": found.id,
                "name": found.name,
                "category": found.category,
                "colour": found.colour,
                "location": found.location,
                "status": found.status,
                "has_image": bool(found.image_filename),
            }
            if found
            else None
        ),
        "total_score": match.total_score,
        "image_score": match.image_score,
        "description_score": match.description_score,
        "location_score": match.location_score,
        "time_score": match.time_score,
        "category_score": match.category_score,
        "confidence_label": match.confidence_label,
        "why_matched": why_matched,
        "analysis_mode": analysis_mode,
        "reasons": reasons,
        "status": match.status,
        "claim_id": claim.id if claim else None,
        "claim_status": claim.status if claim else None,
        "created_at": match.created_at,
    }


@router.get("")
def list_my_matches(
    page: int = Query(default=1, ge=1, le=1000),
    page_size: int = Query(default=20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Return matches for items reported by the current user (or all for admin)."""
    if current_user.role == "admin":
        matches = list(
            db.scalars(
                select(Match)
                .order_by(Match.total_score.desc(), Match.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
    else:
        my_item_ids = list(
            db.scalars(select(ItemReport.id).where(ItemReport.reporter_id == current_user.id)).all()
        )
        if not my_item_ids:
            return []
        matches = list(
            db.scalars(
                select(Match)
                .where(
                    (Match.lost_item_id.in_(my_item_ids)) | (Match.found_item_id.in_(my_item_ids))
                )
                .order_by(Match.total_score.desc(), Match.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
    return [_serialize_match(db, m) for m in matches]


@router.get("/{match_id}")
def get_match_detail(
    match_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Return a single match if the caller is involved in it or is an admin."""
    match = db.scalar(select(Match).where(Match.id == match_id))
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    lost = db.scalar(select(ItemReport).where(ItemReport.id == match.lost_item_id))
    found = db.scalar(select(ItemReport).where(ItemReport.id == match.found_item_id))
    allowed_users = {x.reporter_id for x in (lost, found) if x is not None}
    if current_user.role != "admin" and current_user.id not in allowed_users:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorised to view this match.",
        )
    return _serialize_match(db, match)
