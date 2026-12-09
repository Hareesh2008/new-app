"""API endpoints for user notifications and scoped agent activity logs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.audit_log import AgentAuditLog
from app.models.item import ItemReport
from app.models.notification import Notification
from app.models.user import User
from app.schemas.notification import (
    AuditLogOut,
    NotificationOut,
    NotificationPreferencesIn,
    NotificationPreferencesOut,
)

router = APIRouter(prefix="/api", tags=["notifications"])


@router.get("/notifications", response_model=list[NotificationOut])
def list_my_notifications(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[NotificationOut]:
    """Return the authenticated user's notifications, newest first."""
    rows = list(
        db.scalars(
            select(Notification)
            .where(Notification.user_id == current_user.id)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .limit(limit)
        ).all()
    )
    return [NotificationOut.model_validate(r) for r in rows]


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def mark_notification_read(
    notification_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationOut:
    """Mark one of the current user's notifications as read."""
    notif = db.scalar(select(Notification).where(Notification.id == notification_id))
    if notif is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    if notif.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorised to update another user's notification.",
        )
    notif.is_read = True
    db.commit()
    db.refresh(notif)
    return NotificationOut.model_validate(notif)


@router.get("/notifications/unread-count")
def get_unread_count(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Return count of unread notifications for the authenticated user."""
    count = (
        db.scalar(
            select(func.count())
            .select_from(Notification)
            .where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
        )
        or 0
    )
    return {"unread": int(count)}


@router.get("/notifications/preferences", response_model=NotificationPreferencesOut)
def get_notification_preferences(
    current_user: User = Depends(get_current_user),
) -> NotificationPreferencesOut:
    """Return the user's in-app and email notification preferences."""
    return NotificationPreferencesOut(
        notify_in_app=current_user.notify_in_app,
        notify_email=current_user.notify_email,
    )


@router.put("/notifications/preferences", response_model=NotificationPreferencesOut)
def update_notification_preferences(
    payload: NotificationPreferencesIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationPreferencesOut:
    """Update the user's in-app and email notification preferences."""
    current_user.notify_in_app = payload.notify_in_app
    current_user.notify_email = payload.notify_email
    db.commit()
    db.refresh(current_user)
    return NotificationPreferencesOut(
        notify_in_app=current_user.notify_in_app,
        notify_email=current_user.notify_email,
    )


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_agent_activity(
    limit: int = Query(default=40, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    """Return multi-agent audit trail entries scoped to the current user (or all for admin)."""
    if current_user.role == "admin":
        rows = list(
            db.scalars(
                select(AgentAuditLog)
                .order_by(AgentAuditLog.created_at.desc(), AgentAuditLog.id.desc())
                .limit(limit)
            ).all()
        )
    else:
        my_item_ids = list(
            db.scalars(select(ItemReport.id).where(ItemReport.reporter_id == current_user.id)).all()
        )
        rows = list(
            db.scalars(
                select(AgentAuditLog)
                .where(
                    (AgentAuditLog.actor_user_id == current_user.id)
                    | (AgentAuditLog.item_id.in_(my_item_ids) if my_item_ids else False)
                )
                .order_by(AgentAuditLog.created_at.desc(), AgentAuditLog.id.desc())
                .limit(limit)
            ).all()
        )
    return [AuditLogOut.model_validate(r) for r in rows]
