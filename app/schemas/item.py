"""Pydantic schemas for lost and found item reports."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import CAMPUS_LOCATIONS, ITEM_CATEGORIES


class ItemCreate(BaseModel):
    """Validated payload for creating a lost or found item report."""

    report_type: Literal["lost", "found"]
    name: str = Field(min_length=2, max_length=120)
    category: str
    description: str = Field(min_length=5, max_length=2000)
    colour: str = Field(min_length=2, max_length=40)
    brand: str = Field(default="", max_length=80)
    location: str
    event_time: datetime
    contact_preference: str = Field(min_length=3, max_length=120)
    private_details: str | None = Field(default=None, max_length=1000)

    @field_validator(
        "name",
        "category",
        "description",
        "colour",
        "brand",
        "location",
        "contact_preference",
        "private_details",
        mode="before",
    )
    @classmethod
    def clean_whitespace(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped
        return value

    @field_validator("category")
    @classmethod
    def validate_category(cls, value: str) -> str:
        lowered = value.lower()
        if lowered not in ITEM_CATEGORIES:
            raise ValueError(f"Category must be one of: {', '.join(ITEM_CATEGORIES)}")
        return lowered

    @field_validator("location")
    @classmethod
    def validate_location(cls, value: str) -> str:
        lowered = value.lower()
        if lowered not in CAMPUS_LOCATIONS:
            raise ValueError(f"Location must be one of: {', '.join(CAMPUS_LOCATIONS)}")
        return lowered


class ItemPublicOut(BaseModel):
    """Public item view omitting private details and reporter contact info."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    report_type: str
    name: str
    category: str
    description: str
    colour: str
    brand: str
    location: str
    event_time: datetime
    status: str
    has_image: bool
    created_at: datetime


class ItemOwnerOut(ItemPublicOut):
    """Owner/admin item view including contact preference (never raw private details)."""

    reporter_id: int
    contact_preference: str
    has_private_details: bool
    is_expiry_flagged: bool = False
    duplicate_warning: str | None = None
    context_hints: list[str] = Field(default_factory=list)
    updated_at: datetime


class PaginatedItemsOut(BaseModel):
    """Paginated list of public item reports."""

    items: list[ItemPublicOut]
    total: int
    page: int
    page_size: int
