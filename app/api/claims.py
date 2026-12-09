"""API endpoints for ownership verification claims, handover, and recovery."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.orchestrator_agent import InvalidStateTransitionError, OrchestratorAgent
from app.core.config import MAX_VERIFICATION_ATTEMPTS, get_settings
from app.core.database import get_db
from app.core.rate_limit import ai_rate_limiter, verify_rate_limiter
from app.core.security import get_current_user
from app.models.abuse_report import AbuseReport
from app.models.claim import Claim
from app.models.item import ItemReport
from app.models.match import Match
from app.models.user import User
from app.schemas.claim import (
    AbuseReportCreate,
    ClaimAnswerSubmit,
    ClaimOut,
    ClaimQuestionOut,
    ClaimStartOut,
    HandoverRequest,
    RecoverRequest,
)

router = APIRouter(prefix="/api/claims", tags=["claims"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _load_claim_participants(db: Session, claim: Claim) -> tuple[Match, ItemReport, ItemReport]:
    match = db.scalar(select(Match).where(Match.id == claim.match_id))
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")
    lost = db.scalar(select(ItemReport).where(ItemReport.id == match.lost_item_id))
    found = db.scalar(select(ItemReport).where(ItemReport.id == match.found_item_id))
    if lost is None or found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Related item missing.")
    return match, lost, found


@router.get("/mine", response_model=list[ClaimOut])
def list_my_claims(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ClaimOut]:
    """Return claims initiated by or involving items reported by the current user."""
    my_item_ids = list(
        db.scalars(select(ItemReport.id).where(ItemReport.reporter_id == current_user.id)).all()
    )
    match_ids: list[int] = []
    if my_item_ids:
        match_ids = list(
            db.scalars(
                select(Match.id).where(
                    (Match.lost_item_id.in_(my_item_ids)) | (Match.found_item_id.in_(my_item_ids))
                )
            ).all()
        )
    claims = list(
        db.scalars(
            select(Claim)
            .where((Claim.claimant_id == current_user.id) | (Claim.match_id.in_(match_ids)))
            .order_by(Claim.updated_at.desc())
        ).all()
    )
    return [ClaimOut.model_validate(c) for c in claims]


@router.post("/match/{match_id}", response_model=ClaimStartOut, status_code=status.HTTP_201_CREATED)
def start_claim_for_match(
    match_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClaimStartOut:
    """Initiate a claim on a match and return non-leaking verification questions."""
    match = db.scalar(select(Match).where(Match.id == match_id))
    if match is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Match not found.")

    lost_item = db.scalar(select(ItemReport).where(ItemReport.id == match.lost_item_id))
    if lost_item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lost item not found.")

    if current_user.id != lost_item.reporter_id and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the lost-item reporter may claim this match.",
        )

    claim = OrchestratorAgent().initiate_claim(db, match, current_user)
    db.commit()
    db.refresh(claim)

    questions = [ClaimQuestionOut(**q) for q in json.loads(claim.questions_json)]
    return ClaimStartOut(
        claim_id=claim.id,
        match_id=claim.match_id,
        status=claim.status,
        attempts=claim.attempts,
        max_attempts=MAX_VERIFICATION_ATTEMPTS,
        is_locked=claim.is_locked,
        questions=questions,
    )


@router.post("/{claim_id}/verify")
def submit_verification_answers(
    claim_id: int,
    payload: ClaimAnswerSubmit,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Verify claimant answers with rate limiting and 3-attempt lockout."""
    settings = get_settings()
    verify_rate_limiter.check(
        key=f"verify:{_client_ip(request)}:{current_user.id}",
        max_requests=settings.verify_rate_limit_max,
        window_seconds=settings.verify_rate_limit_window_seconds,
    )
    if settings.gemini_api_key.strip():
        ai_rate_limiter.check(
            key=f"ai:{current_user.id}",
            max_requests=settings.ai_rate_limit_max,
            window_seconds=settings.ai_rate_limit_window_seconds,
        )

    claim = db.scalar(select(Claim).where(Claim.id == claim_id))
    if claim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    if claim.claimant_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the claimant may submit verification answers.",
        )

    result = OrchestratorAgent().process_claim_answers(db, claim, payload.answers)
    db.commit()
    db.refresh(claim)

    return {
        "claim_id": claim.id,
        "claim_status": claim.status,
        "outcome": result["outcome"],
        "attempts": result["attempts"],
        "max_attempts": result["max_attempts"],
        "is_locked": result["is_locked"],
        "similarity_score": result["similarity_score"],
        "reason": result["reason"],
    }


@router.post("/{claim_id}/handover", response_model=ClaimOut)
def mark_claim_handover(
    claim_id: int,
    payload: HandoverRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClaimOut:
    """Transition a verified claim and its items to HANDOVER with a one-time code."""
    claim = db.scalar(select(Claim).where(Claim.id == claim_id))
    if claim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    _match, lost, found = _load_claim_participants(db, claim)
    allowed = (lost.reporter_id, found.reporter_id)
    if current_user.role != "admin" and current_user.id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorised to update handover status for this claim.",
        )

    req = payload or HandoverRequest()
    try:
        OrchestratorAgent().advance_claim_lifecycle(
            db,
            claim,
            "HANDOVER",
            current_user,
            pickup_point=req.pickup_point,
            handover_slot=req.handover_slot,
        )
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    db.commit()
    db.refresh(claim)
    return ClaimOut.model_validate(claim)


@router.post("/{claim_id}/recover", response_model=ClaimOut)
def mark_claim_recovered(
    claim_id: int,
    payload: RecoverRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ClaimOut:
    """Transition a verified/handover claim to RECOVERED (verifying one-time handover code)."""
    claim = db.scalar(select(Claim).where(Claim.id == claim_id))
    if claim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    _match, lost, found = _load_claim_participants(db, claim)
    allowed = (lost.reporter_id, found.reporter_id)
    if current_user.role != "admin" and current_user.id not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorised to mark this claim recovered.",
        )

    code = payload.handover_code if payload else None
    try:
        OrchestratorAgent().advance_claim_lifecycle(
            db, claim, "RECOVERED", current_user, handover_code=code
        )
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    db.commit()
    db.refresh(claim)
    return ClaimOut.model_validate(claim)


@router.post("/{claim_id}/report-abuse", status_code=status.HTTP_201_CREATED)
def report_claim_abuse(
    claim_id: int,
    payload: AbuseReportCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Flag a suspicious claim for administrative anti-abuse review."""
    claim = db.scalar(select(Claim).where(Claim.id == claim_id))
    if claim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    _match, lost, found = _load_claim_participants(db, claim)
    participants = (lost.reporter_id, found.reporter_id)
    if current_user.role != "admin" and current_user.id not in participants:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorised.")

    report = AbuseReport(
        reporter_id=current_user.id,
        claim_id=claim.id,
        item_id=found.id,
        reason=payload.reason.strip(),
        status="OPEN",
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return {"id": report.id, "status": report.status}
