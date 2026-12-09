"""NotificationAgent: in-app DB notifications, optional SMTP email, and pluggable channels."""

from __future__ import annotations

import logging
import smtplib
from collections.abc import Callable
from email.message import EmailMessage
from typing import Any

from sqlalchemy.orm import Session

from app.agents.base import AgentResult, BaseAgent
from app.core.config import get_settings
from app.models.notification import Notification
from app.models.user import User

logger = logging.getLogger("lost_found_detective.notification_agent")

ChannelHandler = Callable[[User, str, str], bool]


class NotificationAgent(BaseAgent):
    """Dispatches in-app notifications and optional SMTP/pluggable external channels."""

    agent_name = "NotificationAgent"

    def __init__(self) -> None:
        self._extra_channels: dict[str, ChannelHandler] = {}

    def register_channel(self, channel_name: str, handler: ChannelHandler) -> None:
        """Register an external channel adapter (e.g. 'sms', 'whatsapp')."""
        self._extra_channels[channel_name.lower()] = handler

    def notify(
        self,
        db: Session,
        user: User,
        title: str,
        message: str,
        related_item_id: int | None = None,
        channels: tuple[str, ...] = ("in_app", "email"),
    ) -> list[str]:
        """Persist in-app notification and attempt any configured outbound channels."""
        delivered: list[str] = []

        if "in_app" in channels and getattr(user, "notify_in_app", True):
            record = Notification(
                user_id=user.id,
                title=title[:150],
                message=message,
                channel="in_app",
                is_read=False,
                related_item_id=related_item_id,
            )
            db.add(record)
            db.flush()
            delivered.append("in_app")

        if "email" in channels and getattr(user, "notify_email", True):
            if self._send_smtp_email(user.email, title, message):
                delivered.append("email")
            else:
                logger.info(
                    "Notification console log (SMTP unconfigured) to=%s title=%r msg=%r",
                    user.username,
                    title,
                    message,
                )
                delivered.append("console_log")

        for channel in channels:
            key = channel.lower()
            if key in self._extra_channels and self._extra_channels[key](user, title, message):
                delivered.append(key)

        return delivered

    def _send_smtp_email(self, recipient: str, subject: str, body: str) -> bool:
        """Send email via SMTP only when host and sender are configured."""
        settings = get_settings()
        if not settings.smtp_host or not settings.smtp_from or not recipient:
            return False
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = settings.smtp_from
            msg["To"] = recipient
            msg.set_content(body)
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10) as server:
                if settings.smtp_user and settings.smtp_password:
                    server.starttls()
                    server.login(settings.smtp_user, settings.smtp_password)
                server.send_message(msg)
            return True
        except Exception as exc:  # noqa: BLE001 - never crash workflow on email failure
            logger.warning("SMTP delivery failed for %s: %s", recipient, exc)
            return False

    def run(self, **kwargs: Any) -> AgentResult:
        """Dispatch a notification for the specified user."""
        db: Session = kwargs["db"]
        user: User = kwargs["user"]
        title = str(kwargs["title"])
        message = str(kwargs["message"])
        related_item_id = kwargs.get("related_item_id")
        channels = tuple(kwargs.get("channels", ("in_app", "email")))
        delivered = self.notify(
            db=db,
            user=user,
            title=title,
            message=message,
            related_item_id=related_item_id,
            channels=channels,
        )
        return AgentResult(
            agent_name=self.agent_name,
            success=True,
            data={"delivered_channels": delivered},
            reason=f"Delivered notification to {user.username} via {', '.join(delivered)}.",
        )
