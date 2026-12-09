"""Admin-only API endpoints for reviewing escalated claims and inspecting audit logs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.orchestrator_agent import OrchestratorAgent
from app.core.database import get_db
from app.core.security import require_admin
from app.models.audit_log import AgentAuditLog
from app.models.claim import Claim
from app.models.user import User
from app.schemas.claim import AdminClaimDecision, ClaimOut
from app.schemas.notification import AuditLogOut

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/claims", response_model=list[ClaimOut])
def list_claims_for_admin(
    status_filter: str | None = Query(default=None, alias="status"),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[ClaimOut]:
    """List claims for administrative review (optionally filtered by status)."""
    stmt = select(Claim).order_by(Claim.updated_at.desc())
    if status_filter:
        stmt = stmt.where(Claim.status == status_filter.strip().upper())
    rows = list(db.scalars(stmt.limit(100)).all())
    return [ClaimOut.model_validate(r) for r in rows]


@router.post("/claims/{claim_id}/review", response_model=ClaimOut)
def review_escalated_claim(
    claim_id: int,
    payload: AdminClaimDecision,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ClaimOut:
    """Approve or reject an escalated claim as an administrator."""
    claim = db.scalar(select(Claim).where(Claim.id == claim_id))
    if claim is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    OrchestratorAgent().admin_review_claim(
        db=db,
        claim=claim,
        admin_user=admin_user,
        decision=payload.decision,
        notes=payload.notes,
    )
    db.commit()
    db.refresh(claim)
    return ClaimOut.model_validate(claim)


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_all_audit_logs(
    limit: int = Query(default=100, ge=1, le=200),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    """Return full system multi-agent audit trail for administrators."""
    rows = list(
        db.scalars(
            select(AgentAuditLog)
            .order_by(AgentAuditLog.created_at.desc(), AgentAuditLog.id.desc())
            .limit(limit)
        ).all()
    )
    return [AuditLogOut.model_validate(r) for r in rows]
