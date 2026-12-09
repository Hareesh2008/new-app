"""Pydantic schemas for authentication and user profiles."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class UserRegister(BaseModel):
    """Registration payload for a new student account."""

    username: str | None = Field(
        default=None, min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_.-]+$"
    )
    email: str = Field(min_length=5, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = Field(min_length=2, max_length=100)
    password: str = Field(min_length=8, max_length=72)
    terms_accepted: bool = Field(default=True)

    @field_validator("username", "email", "full_name", mode="before")
    @classmethod
    def strip_text(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned if cleaned else None
        return value

    @field_validator("email")
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        return value.lower()

    @field_validator("terms_accepted")
    @classmethod
    def require_terms(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Please accept the campus terms and privacy guidelines.")
        return value


class UserLogin(BaseModel):
    """Login credentials payload accepting email or username."""

    username: str | None = Field(default=None, min_length=1, max_length=255)
    email: str | None = Field(default=None, min_length=1, max_length=255)
    password: str = Field(min_length=1, max_length=72)
    remember_me: bool = False

    @field_validator("username", "email", mode="before")
    @classmethod
    def strip_identifier(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned if cleaned else None
        return value

    @model_validator(mode="after")
    def validate_identifier_present(self) -> UserLogin:
        if not self.username and not self.email:
            raise ValueError("Email or username is required.")
        return self

    @property
    def login_identifier(self) -> str:
        """Return whichever identifier (email or username) was provided."""
        return (self.email or self.username or "").strip()


class UserOut(BaseModel):
    """Safe public representation of a user (never includes password hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    full_name: str
    role: str
    created_at: datetime


class AuthTokenResponse(BaseModel):
    """Response returned on successful login or registration."""

    access_token: str
    token_type: str = "bearer"
    redirect_to: str = "/dashboard"
    user: UserOut
