"""Authentication API endpoints (register, login, logout, current user)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import login_rate_limiter
from app.core.security import (
    clear_auth_cookie,
    create_access_token,
    get_current_user,
    hash_password,
    sanitize_redirect_target,
    set_auth_cookie,
    verify_password,
)
from app.models.user import User
from app.schemas.auth import AuthTokenResponse, UserLogin, UserOut, UserRegister

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(
    payload: UserRegister,
    response: Response,
    next_url: str | None = Query(default=None, alias="next"),
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Register a new student account and issue a session cookie + JWT."""
    existing = db.scalar(
        select(User).where(or_(User.username == payload.username, User.email == payload.email))
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username or email is already registered.",
        )

    user = User(
        username=payload.username,
        email=payload.email,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role="student",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, username=user.username, role=user.role)
    set_auth_cookie(response, token)
    return AuthTokenResponse(
        access_token=token,
        redirect_to=sanitize_redirect_target(next_url),
        user=UserOut.model_validate(user),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login_user(
    payload: UserLogin,
    request: Request,
    response: Response,
    next_url: str | None = Query(default=None, alias="next"),
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    """Authenticate an existing user with rate limiting."""
    settings = get_settings()
    rate_key = f"login:{_client_ip(request)}:{payload.username.lower()}"
    login_rate_limiter.check(
        key=rate_key,
        max_requests=settings.login_rate_limit_max,
        window_seconds=settings.login_rate_limit_window_seconds,
    )

    user = db.scalar(select(User).where(User.username == payload.username))
    if (
        user is None
        or not user.is_active
        or not verify_password(payload.password, user.hashed_password)
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    token = create_access_token(user_id=user.id, username=user.username, role=user.role)
    set_auth_cookie(response, token)
    default_target = "/admin" if user.role == "admin" else "/dashboard"
    return AuthTokenResponse(
        access_token=token,
        redirect_to=sanitize_redirect_target(next_url, default=default_target),
        user=UserOut.model_validate(user),
    )


@router.post("/logout")
def logout_user(response: Response) -> dict[str, str]:
    """Clear the authenticated session cookie."""
    clear_auth_cookie(response)
    return {"message": "Logged out successfully."}


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """Return the currently authenticated user's profile."""
    return UserOut.model_validate(current_user)
