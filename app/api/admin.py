"""Admin-only API endpoints for reviewing escalated claims and inspecting audit logs."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.orchestrator_agent import OrchestratorAgent
from app.core.database import get_db
from app.core.security import require_admin
from app.models.abuse_report import AbuseReport
from app.models.audit_log import AgentAuditLog
from app.models.claim import Claim
from app.models.item import ItemReport
from app.models.match import Match
from app.models.user import User
from app.schemas.claim import AbuseReportOut, AdminClaimDecision, ClaimOut
from app.schemas.notification import AuditLogOut
from app.services.maintenance_service import run_expiry_and_reminders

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
    agent_name: str | None = Query(default=None),
    action: str | None = Query(default=None),
    item_id: int | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    """Return full system multi-agent audit trail for administrators with optional filters."""
    stmt = select(AgentAuditLog).order_by(
        AgentAuditLog.created_at.desc(), AgentAuditLog.id.desc()
    )
    if agent_name:
        stmt = stmt.where(AgentAuditLog.agent_name == agent_name.strip())
    if action:
        stmt = stmt.where(AgentAuditLog.action == action.strip())
    if item_id is not None:
        stmt = stmt.where(AgentAuditLog.item_id == item_id)
    rows = list(db.scalars(stmt.limit(limit)).all())
    return [AuditLogOut.model_validate(r) for r in rows]


@router.get("/stats")
def get_admin_stats(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return campus recovery metrics and category breakdown for admin SVG charts."""
    lost_count = int(
        db.scalar(
            select(func.count()).select_from(ItemReport).where(ItemReport.report_type == "lost")
        )
        or 0
    )
    found_count = int(
        db.scalar(
            select(func.count()).select_from(ItemReport).where(ItemReport.report_type == "found")
        )
        or 0
    )
    matched_count = int(db.scalar(select(func.count()).select_from(Match)) or 0)
    recovered_count = int(
        db.scalar(
            select(func.count()).select_from(ItemReport).where(ItemReport.status == "RECOVERED")
        )
        or 0
    )
    pending_claims = int(
        db.scalar(
            select(func.count()).select_from(Claim).where(Claim.status == "NEEDS_ADMIN_REVIEW")
        )
        or 0
    )
    flagged_users = int(
        db.scalar(select(func.count()).select_from(User).where(User.is_flagged_abuse.is_(True)))
        or 0
    )
    expiry_flagged = int(
        db.scalar(
            select(func.count())
            .select_from(ItemReport)
            .where(ItemReport.is_expiry_flagged.is_(True))
        )
        or 0
    )
    total_reports = lost_count + found_count
    recovery_rate = round((recovered_count / total_reports) * 100, 1) if total_reports else 0.0

    cat_rows = db.execute(
        select(ItemReport.category, func.count()).group_by(ItemReport.category)
    ).all()
    category_breakdown = [{"category": row[0], "count": int(row[1])} for row in cat_rows]

    return {
        "lost_count": lost_count,
        "found_count": found_count,
        "matched_count": matched_count,
        "recovered_count": recovered_count,
        "recovery_rate": recovery_rate,
        "pending_claims_count": pending_claims,
        "flagged_users_count": flagged_users,
        "expiry_flagged_count": expiry_flagged,
        "category_breakdown": category_breakdown,
    }


def _csv_safe(value: object) -> str:
    text = str(value or "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@router.get("/export-recovered.csv")
def export_recovered_csv(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    """Export recovered items as a formula-injection-safe CSV download."""
    rows = list(
        db.scalars(
            select(ItemReport)
            .where(ItemReport.status == "RECOVERED")
            .order_by(ItemReport.updated_at.desc())
        ).all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "report_type", "name", "category", "colour", "location", "updated_at"])
    for item in rows:
        writer.writerow(
            [
                item.id,
                _csv_safe(item.report_type),
                _csv_safe(item.name),
                _csv_safe(item.category),
                _csv_safe(item.colour),
                _csv_safe(item.location),
                item.updated_at.isoformat(),
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="recovered_items.csv"'},
    )


@router.post("/run-expiry-check")
def trigger_expiry_check(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Run auto-expiry flagging for old found items and reminders for old lost reports."""
    result = run_expiry_and_reminders(db)
    db.commit()
    return result


@router.get("/abuse-reports", response_model=list[AbuseReportOut])
def list_abuse_reports(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[AbuseReportOut]:
    """List submitted abuse reports for administrator moderation."""
    rows = list(db.scalars(select(AbuseReport).order_by(AbuseReport.created_at.desc())).all())
    return [AbuseReportOut.model_validate(r) for r in rows]
