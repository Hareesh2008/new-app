"""Pydantic schemas for notifications and agent audit logs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class NotificationOut(BaseModel):
    """In-app notification record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    message: str
    channel: str
    is_read: bool
    related_item_id: int | None
    created_at: datetime


class AuditLogOut(BaseModel):
    """Multi-agent audit trail entry for the Agent Activity panel."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    agent_name: str
    action: str
    item_id: int | None
    match_id: int | None
    claim_id: int | None
    details: str
    created_at: datetime


class NotificationPreferencesOut(BaseModel):
    """User notification channel preferences."""

    notify_in_app: bool
    notify_email: bool


class NotificationPreferencesIn(BaseModel):
    """Update payload for notification channel preferences."""

    notify_in_app: bool
    notify_email: bool
