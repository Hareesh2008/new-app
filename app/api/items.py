"""API endpoints for creating, listing, and viewing lost/found item reports."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.agents.description_agent import DescriptionAgent
from app.agents.orchestrator_agent import OrchestratorAgent
from app.agents.verification_agent import VerificationAgent
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import ai_rate_limiter
from app.core.security import get_current_user, get_optional_user
from app.models.abuse_report import AbuseReport
from app.models.item import ItemReport
from app.models.user import User
from app.schemas.claim import AbuseReportCreate
from app.schemas.item import ItemCreate, ItemOwnerOut, ItemPublicOut, PaginatedItemsOut
from app.services.image_service import resolve_stored_image_path, validate_and_store_image
from app.services.maintenance_service import check_context_hints, detect_duplicate_report

router = APIRouter(prefix="/api/items", tags=["items"])


def _to_public_out(item: ItemReport) -> ItemPublicOut:
    return ItemPublicOut(
        id=item.id,
        report_type=item.report_type,
        name=item.name,
        category=item.category,
        description=item.description,
        colour=item.colour,
        brand=item.brand,
        location=item.location,
        event_time=item.event_time,
        status=item.status,
        has_image=bool(item.image_filename),
        created_at=item.created_at,
    )


def _to_owner_out(
    item: ItemReport,
    duplicate_warning: str | None = None,
    context_hints: list[str] | None = None,
) -> ItemOwnerOut:
    return ItemOwnerOut(
        id=item.id,
        reporter_id=item.reporter_id,
        report_type=item.report_type,
        name=item.name,
        category=item.category,
        description=item.description,
        colour=item.colour,
        brand=item.brand,
        location=item.location,
        event_time=item.event_time,
        contact_preference=item.contact_preference,
        status=item.status,
        has_image=bool(item.image_filename),
        has_private_details=bool(item.private_details_normalized),
        is_expiry_flagged=item.is_expiry_flagged,
        duplicate_warning=duplicate_warning,
        context_hints=context_hints or [],
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


@router.get("/public", response_model=PaginatedItemsOut)
def list_public_items(
    report_type: Literal["lost", "found"] | None = Query(default="found"),
    category: str | None = Query(default=None),
    colour: str | None = Query(default=None),
    location: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    date_from: datetime | None = Query(default=None),
    date_to: datetime | None = Query(default=None),
    search: str | None = Query(default=None, max_length=100),
    sort_by: Literal["date", "name"] = Query(default="date"),
    page: int = Query(default=1, ge=1, le=1000),
    page_size: int = Query(default=12, ge=1, le=50),
    db: Session = Depends(get_db),
) -> PaginatedItemsOut:
    """Return paginated non-sensitive public listings with smart filters."""
    filters = [ItemReport.status != "ARCHIVED"]
    if report_type:
        filters.append(ItemReport.report_type == report_type)
    if category:
        filters.append(ItemReport.category == category.strip().lower())
    if colour:
        filters.append(ItemReport.colour.ilike(f"%{colour.strip()}%"))
    if location:
        filters.append(ItemReport.location == location.strip().lower())
    if status_filter:
        filters.append(ItemReport.status == status_filter.strip().upper())
    if date_from:
        filters.append(ItemReport.event_time >= date_from)
    if date_to:
        filters.append(ItemReport.event_time <= date_to)
    if search:
        term = f"%{search.strip()}%"
        filters.append(
            or_(
                ItemReport.name.ilike(term),
                ItemReport.description.ilike(term),
                ItemReport.colour.ilike(term),
                ItemReport.brand.ilike(term),
            )
        )

    order_col = ItemReport.name.asc() if sort_by == "name" else ItemReport.created_at.desc()
    total = db.scalar(select(func.count()).select_from(ItemReport).where(*filters)) or 0
    rows = list(
        db.scalars(
            select(ItemReport)
            .where(*filters)
            .order_by(order_col)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return PaginatedItemsOut(
        items=[_to_public_out(r) for r in rows],
        total=int(total),
        page=page,
        page_size=page_size,
    )


@router.get("/mine", response_model=list[ItemOwnerOut])
def list_my_items(
    page: int = Query(default=1, ge=1, le=1000),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ItemOwnerOut]:
    """Return reports submitted by the currently authenticated user."""
    rows = list(
        db.scalars(
            select(ItemReport)
            .where(ItemReport.reporter_id == current_user.id)
            .order_by(ItemReport.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
    )
    return [_to_owner_out(r) for r in rows]


class ImproveDescriptionRequest(BaseModel):
    """Input payload for the 'Improve my description' assistant."""

    report_type: str = Field(default="lost", max_length=16)
    name: str = Field(default="", max_length=120)
    category: str = Field(default="", max_length=50)
    colour: str = Field(default="", max_length=40)
    brand: str = Field(default="", max_length=80)
    description: str = Field(min_length=3, max_length=2000)


def _run_background_matching(bind, item_id: int) -> None:
    """Run orchestrator matching in a background task with its own scoped DB session."""
    with Session(bind=bind) as bg_db:
        item = bg_db.scalar(select(ItemReport).where(ItemReport.id == item_id))
        if item is None:
            return
        OrchestratorAgent().process_new_report(bg_db, item)
        bg_db.commit()


@router.post("/improve-description")
def improve_item_description(
    payload: ImproveDescriptionRequest,
    current_user: User = Depends(get_current_user),
) -> dict:
    """Suggest clearer description wording and missing details with AI rate limiting."""
    settings = get_settings()
    ai_rate_limiter.check(
        key=f"ai:{current_user.id}",
        max_requests=settings.ai_rate_limit_max,
        window_seconds=settings.ai_rate_limit_window_seconds,
    )
    return DescriptionAgent().suggest_improvement(payload.model_dump())


@router.post("", response_model=ItemOwnerOut, status_code=status.HTTP_201_CREATED)
async def create_item_report(
    background_tasks: BackgroundTasks,
    report_type: str = Form(...),
    name: str = Form(...),
    category: str = Form(...),
    description: str = Form(...),
    colour: str = Form(...),
    brand: str = Form(""),
    location: str = Form(...),
    event_time: datetime = Form(...),
    contact_preference: str = Form(...),
    private_details: str | None = Form(None),
    photo: UploadFile | None = File(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ItemOwnerOut:
    """Create a lost or found report, cache image features, and queue background matching."""
    settings = get_settings()
    if settings.gemini_api_key.strip() and photo is not None and photo.filename:
        ai_rate_limiter.check(
            key=f"ai:{current_user.id}",
            max_requests=settings.ai_rate_limit_max,
            window_seconds=settings.ai_rate_limit_window_seconds,
        )

    try:
        validated = ItemCreate(
            report_type=report_type,  # type: ignore[arg-type]
            name=name,
            category=category,
            description=description,
            colour=colour,
            brand=brand,
            location=location,
            event_time=event_time,
            contact_preference=contact_preference,
            private_details=private_details,
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(),
        ) from exc

    image_filename: str | None = None
    image_features_json: str | None = None
    if photo is not None and photo.filename:
        image_filename, image_features_json = await validate_and_store_image(photo)

    normalized_private = (
        VerificationAgent.normalize_private_details(validated.private_details)
        if validated.report_type == "found" and validated.private_details
        else None
    )

    dup_warning = detect_duplicate_report(
        db=db,
        user_id=current_user.id,
        report_type=validated.report_type,
        category=validated.category,
        name=validated.name,
        description=validated.description,
        location=validated.location,
    )
    context_hints = check_context_hints(
        name=validated.name,
        brand=validated.brand,
        colour=validated.colour,
        description=validated.description,
    )

    item = ItemReport(
        reporter_id=current_user.id,
        report_type=validated.report_type,
        name=validated.name,
        category=validated.category,
        description=validated.description,
        colour=validated.colour,
        brand=validated.brand,
        location=validated.location,
        event_time=validated.event_time,
        contact_preference=validated.contact_preference,
        private_details_normalized=normalized_private or None,
        image_filename=image_filename,
        image_features_json=image_features_json,
        status="REPORTED",
    )
    db.add(item)
    db.commit()
    db.refresh(item)

    background_tasks.add_task(_run_background_matching, db.get_bind(), item.id)
    return _to_owner_out(item, duplicate_warning=dup_warning, context_hints=context_hints)


@router.get("/reminders", response_model=list[ItemOwnerOut])
def list_my_reminders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ItemOwnerOut]:
    """Return active lost reports needing 'still looking?' confirmation."""
    rows = list(
        db.scalars(
            select(ItemReport).where(
                ItemReport.reporter_id == current_user.id,
                ItemReport.report_type == "lost",
                ItemReport.reminder_sent_at.is_not(None),
                ItemReport.status.in_(("REPORTED", "MATCHED")),
            )
        ).all()
    )
    return [_to_owner_out(r) for r in rows]


@router.post("/{item_id}/confirm-active", response_model=ItemOwnerOut)
def confirm_item_still_active(
    item_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ItemOwnerOut:
    """Confirm a lost report is still actively sought after an expiry reminder."""
    item = db.scalar(select(ItemReport).where(ItemReport.id == item_id))
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    if item.reporter_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorised.")
    item.last_confirmed_active_at = datetime.now(UTC)
    item.reminder_sent_at = None
    db.commit()
    db.refresh(item)
    return _to_owner_out(item)


@router.post("/{item_id}/report-abuse", status_code=status.HTTP_201_CREATED)
def report_item_abuse(
    item_id: int,
    payload: AbuseReportCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Submit an abuse or spam report on an item listing."""
    item = db.scalar(select(ItemReport).where(ItemReport.id == item_id))
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")
    report = AbuseReport(
        reporter_id=current_user.id,
        item_id=item.id,
        reason=payload.reason.strip(),
        status="OPEN",
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return {"id": report.id, "status": report.status}


@router.get("/{item_id}", response_model=ItemOwnerOut | ItemPublicOut)
def get_item_detail(
    item_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ItemOwnerOut | ItemPublicOut:
    """Return item details; owner/admin receive contact preference, others receive public view."""
    item = db.scalar(select(ItemReport).where(ItemReport.id == item_id))
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found.")

    if item.reporter_id == current_user.id or current_user.role == "admin":
        return _to_owner_out(item)
    if item.report_type == "found":
        return _to_public_out(item)
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Not authorised to view another student's private lost report.",
    )


@router.get("/{item_id}/image")
def get_item_image(
    item_id: int,
    current_user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Serve uploaded photos: found items publicly for gallery, lost items to owner/admin."""
    item = db.scalar(select(ItemReport).where(ItemReport.id == item_id))
    if item is None or not item.image_filename:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Image not found.")

    if item.report_type == "lost":
        if current_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required to view lost item photo.",
            )
        if item.reporter_id != current_user.id and current_user.role != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not authorised to view this item image.",
            )

    path = resolve_stored_image_path(item.image_filename)
    return FileResponse(
        path=path,
        headers={"Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"},
    )
