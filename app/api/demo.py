"""Demo scenario API endpoint for 1-click judge walkthrough setup."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.services.demo_seed import seed_black_wallet_demo

router = APIRouter(prefix="/api/demo", tags=["demo"])


@router.post("/load")
def load_demo_scenario(db: Session = Depends(get_db)) -> dict[str, object]:
    """Idempotently seed demo users and the campus black-wallet scenario."""
    return seed_black_wallet_demo(db)
