"""API endpoints for viewing ranked lost-and-found matches."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import DEFAULT_PICKUP_POINTS, get_settings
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


def _serialize_item_summary(item: ItemReport | None) -> dict | None:
    if item is None:
        return None
    return {
        "id": item.id,
        "name": item.name,
        "category": item.category,
        "colour": item.colour,
        "brand": item.brand,
        "description": item.description,
        "location": item.location,
        "event_time": item.event_time,
        "status": item.status,
        "has_image": bool(item.image_filename),
    }


def _serialize_match(db: Session, match: Match) -> dict:
    lost = db.scalar(select(ItemReport).where(ItemReport.id == match.lost_item_id))
    found = db.scalar(select(ItemReport).where(ItemReport.id == match.found_item_id))
    claim = db.scalar(
        select(Claim).where(Claim.match_id == match.id).order_by(Claim.created_at.desc())
    )
    reasons = json.loads(match.reasons_json) if match.reasons_json else []
    why_matched, analysis_mode = _build_why_matched(match, lost, found, reasons)
    pickup_point = (
        DEFAULT_PICKUP_POINTS.get(found.location, "Campus Security Desk")
        if found
        else "Campus Security Desk"
    )

    return {
        "id": match.id,
        "lost_item_id": match.lost_item_id,
        "found_item_id": match.found_item_id,
        "lost_item": _serialize_item_summary(lost),
        "found_item": _serialize_item_summary(found),
        "total_score": match.total_score,
        "image_score": match.image_score,
        "description_score": match.description_score,
        "location_score": match.location_score,
        "time_score": match.time_score,
        "category_score": match.category_score,
        "confidence_label": match.confidence_label,
        "why_matched": why_matched,
        "analysis_mode": analysis_mode,
        "suggested_pickup_point": pickup_point,
        "reasons": reasons,
        "status": match.status,
        "claim_id": claim.id if claim else None,
        "claim_status": claim.status if claim else None,
        "created_at": match.created_at,
    }


def _matches_filters(
    row: dict,
    keyword: str | None,
    category: str | None,
    colour: str | None,
    location: str | None,
    status_filter: str | None,
    date_from: datetime | None,
    date_to: datetime | None,
) -> bool:
    lost = row.get("lost_item") or {}
    found = row.get("found_item") or {}
    items = (lost, found)

    if keyword:
        kw = keyword.strip().lower()
        haystack = " ".join(
            str(it.get(k, "")).lower()
            for it in items
            for k in ("name", "brand", "colour", "description", "location")
        )
        if kw not in haystack and kw not in str(row.get("why_matched", "")).lower():
            return False
    if category:
        cat = category.strip().lower()
        if not any(str(it.get("category", "")).lower() == cat for it in items):
            return False
    if colour:
        col = colour.strip().lower()
        if not any(col in str(it.get("colour", "")).lower() for it in items):
            return False
    if location:
        loc = location.strip().lower()
        if not any(str(it.get("location", "")).lower() == loc for it in items):
            return False
    if status_filter:
        st = status_filter.strip().upper()
        if str(row.get("status", "")).upper() != st and not any(
            str(it.get("status", "")).upper() == st for it in items
        ):
            return False
    if date_from or date_to:
        raw_dt = found.get("event_time") or lost.get("event_time") or row.get("created_at")
        if isinstance(raw_dt, datetime):
            dt_utc = raw_dt.replace(tzinfo=UTC) if raw_dt.tzinfo is None else raw_dt.astimezone(UTC)
            if date_from:
                df_utc = (
                    date_from.replace(tzinfo=UTC)
                    if date_from.tzinfo is None
                    else date_from.astimezone(UTC)
                )
                if dt_utc < df_utc:
                    return False
            if date_to:
                dt_to_utc = (
                    date_to.replace(tzinfo=UTC)
                    if date_to.tzinfo is None
                    else date_to.astimezone(UTC)
                )
                if dt_utc > dt_to_utc:
                    return False
    return True


@router.get("")
def list_my_matches(
    response: Response,
    keyword: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None),
    colour: str | None = Query(default=None),
    location: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    sort_by: Literal["score", "date"] = Query(default="score"),
    page: int = Query(default=1, ge=1, le=1000),
    page_size: int = Query(default=20, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict]:
    """Return filtered matches sorted by match score (default) or date."""
    order_clauses = (
        (Match.created_at.desc(), Match.total_score.desc())
        if sort_by == "date"
        else (Match.total_score.desc(), Match.created_at.desc())
    )
    if current_user.role == "admin":
        matches = list(db.scalars(select(Match).order_by(*order_clauses)).all())
    else:
        my_item_ids = list(
            db.scalars(select(ItemReport.id).where(ItemReport.reporter_id == current_user.id)).all()
        )
        if not my_item_ids:
            response.headers["X-Total-Count"] = "0"
            return []
        matches = list(
            db.scalars(
                select(Match)
                .where(
                    (Match.lost_item_id.in_(my_item_ids)) | (Match.found_item_id.in_(my_item_ids))
                )
                .order_by(*order_clauses)
            ).all()
        )

    serialized = [_serialize_match(db, m) for m in matches]
    filtered = [
        row
        for row in serialized
        if _matches_filters(
            row,
            keyword=keyword,
            category=category,
            colour=colour,
            location=location,
            status_filter=status_filter,
            date_from=date_from,
            date_to=date_to,
        )
    ]
    response.headers["X-Total-Count"] = str(len(filtered))
    start = (page - 1) * page_size
    return filtered[start : start + page_size]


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
