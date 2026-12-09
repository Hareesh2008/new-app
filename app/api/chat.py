"""Detective Bot conversational assistant API endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import chat_rate_limiter
from app.core.security import get_current_user
from app.models.user import User
from app.services.detective_bot import DetectiveBotService

router = APIRouter(prefix="/api/chat", tags=["chat"])


class DetectiveChatRequest(BaseModel):
    """Natural-language lost item query from student."""

    message: str = Field(min_length=3, max_length=600)


@router.post("/detective")
def chat_with_detective(
    payload: DetectiveChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Parse natural-language lost item description and suggest matching found items."""
    settings = get_settings()
    ip = request.client.host if request.client else "unknown"
    chat_rate_limiter.check(
        key=f"chat:{ip}:{current_user.id}",
        max_requests=settings.chat_rate_limit_max,
        window_seconds=settings.chat_rate_limit_window_seconds,
    )
    return DetectiveBotService().analyze_chat(db, payload.message)
